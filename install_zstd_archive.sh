#!/usr/bin/env bash
set -Eeuo pipefail
cd "${TEKE_ROOT:-$(pwd)}"

PY=""
for c in "python" "python3" "py -3"; do
    read -r -a _arr <<< "$c"
    if "${_arr[@]}" -c 'import sys; assert sys.version_info.major==3' >/dev/null 2>&1; then
        PY="$c"; break
    fi
done
if [[ -z "$PY" ]]; then echo "[错误] 找不到 Python 3"; exit 2; fi
read -r -a PY_ARR <<< "$PY"

echo "===> [1/2] 创建 teke/src/zstd.py"
cat > teke/src/zstd.py <<'PYEOF'
"""ctypes 封装 lib/libzstd.dll。一次性接口（compress/decompress/info）。"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Optional

_LIB = None
_DLL_PATH: Optional[Path] = None

_UNKNOWN = 0xFFFFFFFFFFFFFFFF
_ERROR = 0xFFFFFFFFFFFFFFFE


def _find_dll(root: Path) -> Optional[Path]:
    for cand in (
        root / "lib/libzstd.dll",
        root / "libzstd.dll",
        root / "lib/zstd.dll",
        root / "lib/zstd/libzstd.dll",
    ):
        if cand.is_file():
            return cand
    return None


def _setup(lib):
    lib.ZSTD_versionNumber.restype = ctypes.c_uint
    lib.ZSTD_versionString.restype = ctypes.c_char_p
    lib.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
    lib.ZSTD_compressBound.restype = ctypes.c_size_t
    lib.ZSTD_compress.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_int,
    ]
    lib.ZSTD_compress.restype = ctypes.c_size_t
    lib.ZSTD_decompress.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t,
    ]
    lib.ZSTD_decompress.restype = ctypes.c_size_t
    lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
    lib.ZSTD_isError.restype = ctypes.c_uint
    lib.ZSTD_getErrorName.argtypes = [ctypes.c_size_t]
    lib.ZSTD_getErrorName.restype = ctypes.c_char_p
    lib.ZSTD_getFrameContentSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    lib.ZSTD_minCLevel.restype = ctypes.c_int
    lib.ZSTD_maxCLevel.restype = ctypes.c_int


def load(root: Path):
    global _LIB, _DLL_PATH
    if _LIB is not None:
        return _LIB
    dll = _find_dll(root)
    if dll is None:
        raise RuntimeError(
            "找不到 libzstd.dll（候选：lib/libzstd.dll、libzstd.dll、lib/zstd.dll）"
        )
    if os.name == "nt":
        try:
            os.add_dll_directory(str(dll.parent))
        except (AttributeError, FileNotFoundError):
            pass
    lib = ctypes.CDLL(str(dll))
    _setup(lib)
    _DLL_PATH = dll
    _LIB = lib
    return lib


def version(root: Path) -> str:
    lib = load(root)
    s = lib.ZSTD_versionString()
    return s.decode() if s else "unknown"


def _check_error(lib, code):
    if lib.ZSTD_isError(code):
        msg = lib.ZSTD_getErrorName(code)
        raise RuntimeError(msg.decode() if msg else f"zstd error 0x{code:x}")


def compress_bytes(root: Path, data: bytes, level: int = 3) -> bytes:
    lib = load(root)
    bound = lib.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(bound)
    src = ctypes.create_string_buffer(data, len(data))
    n = lib.ZSTD_compress(dst, bound, src, len(data), level)
    _check_error(lib, n)
    return dst.raw[:n]


def info_bytes(root: Path, data: bytes) -> dict:
    lib = load(root)
    src = ctypes.create_string_buffer(data, len(data))
    fsize = lib.ZSTD_getFrameContentSize(src, len(data))
    if fsize == _UNKNOWN:
        decompressed = None
    elif fsize == _ERROR:
        raise RuntimeError("zstd 帧内容大小未知或损坏")
    else:
        decompressed = int(fsize)
    return {"compressed": len(data), "decompressed": decompressed}


def decompress_bytes(root: Path, data: bytes) -> bytes:
    lib = load(root)
    info = info_bytes(root, data)
    fsize = info["decompressed"]
    if fsize is None:
        raise RuntimeError("zstd 帧未记录内容大小，无法一次性解压（可用外部 zstd 工具）")
    src = ctypes.create_string_buffer(data, len(data))
    dst = ctypes.create_string_buffer(fsize)
    n = lib.ZSTD_decompress(dst, fsize, src, len(data))
    _check_error(lib, n)
    return dst.raw[:n]
PYEOF
echo "  ok: teke/src/zstd.py"

echo ""
echo "===> [2/2] 给 teke-console.py 加 cmd_zstd / cmd_archive"
cp -n teke-console.py teke-console.py.bak.zstd || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import sys

p = Path("teke-console.py")
text = p.read_text(encoding="utf-8")

if "cmd_zstd" in text:
    print("  skip: 已改造过")
    sys.exit(0)

anchor = "    # ---- pack ----\n    def cmd_pack(self, args):"
if anchor not in text:
    print("  [错误] 找不到 pack 锚点")
    sys.exit(1)

new_methods = '''    # ---- zstd ----
    def cmd_zstd(self, args):
        if not args:
            self.die("用法：tk zstd <compress|decompress|check|info> <in> [out] [--level N]")
        sub, rest = args[0], args[1:]
        try:
            import zstd as _zstd
        except Exception as e:
            self.die(f"无法导入 zstd 模块：{e}")

        if sub == "compress":
            positionals, _, values = self._parse_args(rest, value_flags=("--level",))
            if not positionals:
                self.die("用法：tk zstd compress <in> [out] [--level N]")
            in_path = self.abs_from_root(positionals[0])
            self.need_file(in_path)
            if len(positionals) >= 2:
                out_path = self.abs_from_root(positionals[1])
            else:
                if in_path.suffix == ".zst":
                    self.die(f"输入已以 .zst 结尾，请显式指定输出路径：{in_path}")
                out_path = in_path.with_name(in_path.name + ".zst")
            try:
                level = int(values.get("--level", "3"))
            except ValueError:
                self.die(f"--level 需要整数：{values.get('--level')}")
            data = in_path.read_bytes()
            try:
                compressed = _zstd.compress_bytes(self.root, data, level=level)
            except Exception as e:
                self.die(f"压缩失败：{e}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(compressed)
            print(f"OK: {in_path.name} → {out_path.name} "
                  f"({len(data)} → {len(compressed)} bytes, level {level})")
            return 0

        if sub == "decompress":
            positionals, _, _ = self._parse_args(rest)
            if not positionals:
                self.die("用法：tk zstd decompress <in> [out]")
            in_path = self.abs_from_root(positionals[0])
            self.need_file(in_path)
            if len(positionals) >= 2:
                out_path = self.abs_from_root(positionals[1])
            else:
                if in_path.suffix == ".zst":
                    out_path = in_path.with_suffix("")
                else:
                    out_path = in_path.with_name(in_path.name + ".out")
            data = in_path.read_bytes()
            try:
                decompressed = _zstd.decompress_bytes(self.root, data)
            except Exception as e:
                self.die(f"解压失败：{e}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(decompressed)
            print(f"OK: {in_path.name} → {out_path.name} "
                  f"({len(data)} → {len(decompressed)} bytes)")
            return 0

        if sub == "check":
            positionals, _, _ = self._parse_args(rest)
            if not positionals:
                self.die("用法：tk zstd check <in>")
            in_path = self.abs_from_root(positionals[0])
            self.need_file(in_path)
            data = in_path.read_bytes()
            try:
                info = _zstd.info_bytes(self.root, data)
                decompressed = _zstd.decompress_bytes(self.root, data)
            except Exception as e:
                print(f"FAIL: {in_path.name} — {e}")
                self.exit_code = 1
                sys.exit(1)
            ratio = (info["compressed"] / info["decompressed"] * 100) if info["decompressed"] else 0.0
            print(f"OK: {in_path.name} ({info['compressed']} bytes compressed, "
                  f"{info['decompressed']} bytes decompressed, ratio {ratio:.1f}%)")
            return 0

        if sub == "info":
            positionals, _, _ = self._parse_args(rest)
            if not positionals:
                self.die("用法：tk zstd info <in>")
            in_path = self.abs_from_root(positionals[0])
            self.need_file(in_path)
            data = in_path.read_bytes()
            try:
                info = _zstd.info_bytes(self.root, data)
            except Exception as e:
                self.die(f"读取帧信息失败：{e}")
            print(f"file    = {in_path}")
            print(f"compressed   = {info['compressed']} bytes")
            if info["decompressed"] is not None:
                print(f"decompressed = {info['decompressed']} bytes")
                if info["decompressed"]:
                    ratio = info["compressed"] / info["decompressed"] * 100
                    print(f"ratio        = {ratio:.1f}%")
            else:
                print("decompressed = (frame 未记录)")
            print(f"zstd_version = {_zstd.version(self.root)}")
            return 0

        self.die(f"未知 zstd 子命令：{sub}（可用：compress、decompress、check、info）")

    # ---- archive ----
    def _git_files(self, include_ignored=False):
        """用 git 引擎拿文件列表；非 git 仓库返回 None。"""
        if not self.check_git():
            return None
        cmd = ["git", "-C", str(self.root), "ls-files", "-z", "--cached", "--others"]
        if not include_ignored:
            cmd.append("--exclude-standard")
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            return None
        items = [p for p in r.stdout.split(b"\\0") if p]
        return [Path(p.decode("utf-8", errors="surrogateescape")) for p in items]

    def _fallback_files(self):
        """非 git 仓库时的 fallback：简单排除。"""
        excluded_dirs = {".git", "__pycache__", ".pytest_cache", ".venv", "venv"}
        excluded_suffix = {".pyc", ".pyo"}
        out = []
        for f in self.root.rglob("*"):
            if not f.is_file():
                continue
            if any(d in f.parts for d in excluded_dirs):
                continue
            if f.suffix in excluded_suffix:
                continue
            if ".bak." in f.name or f.name.endswith(".bak"):
                continue
            out.append(f.relative_to(self.root))
        return out

    def cmd_archive(self, args):
        import tarfile
        import tempfile

        positionals, bools, values = self._parse_args(
            args,
            bool_flags=("--include-git", "--include-ignored"),
            value_flags=("--roots",),
        )
        if positionals:
            out_path = self.abs_from_root(positionals[0])
        else:
            ts = time.strftime("%Y%m%d-%H%M%S")
            out_path = self.root / "build/archive" / f"teke-{ts}.tar.zst"

        roots = None
        if "--roots" in values:
            roots = [r.strip() for r in values["--roots"].split(",") if r.strip()]

        if roots:
            files = []
            for r in roots:
                rp = self.abs_from_root(r)
                if rp.is_file():
                    files.append(rp.relative_to(self.root))
                elif rp.is_dir():
                    for f in rp.rglob("*"):
                        if f.is_file():
                            files.append(f.relative_to(self.root))
                else:
                    self.die(f"--roots 路径不存在：{r}")
        else:
            files = self._git_files(include_ignored="--include-ignored" in bools)
            if files is None:
                files = self._fallback_files()

        if "--include-git" in bools and (self.root / ".git").is_dir():
            for f in (self.root / ".git").rglob("*"):
                if f.is_file():
                    files.append(f.relative_to(self.root))

        files = sorted(set(files))
        existing = [f for f in files if (self.root / f).is_file()]
        skipped = len(files) - len(existing)

        with tempfile.SpooledTemporaryFile(max_size=50 * 1024 * 1024) as tar_buf:
            with tarfile.open(fileobj=tar_buf, mode="w") as tf:
                for rel in existing:
                    try:
                        tf.add(self.root / rel, arcname=str(rel))
                    except Exception as e:
                        print(f"[警告] 跳过 {rel}：{e}", file=sys.stderr)
            tar_buf.seek(0)
            tar_data = tar_buf.read()

        try:
            import zstd as _zstd
            compressed = _zstd.compress_bytes(self.root, tar_data, level=3)
        except Exception as e:
            self.die(f"zstd 压缩失败：{e}")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(compressed)
        print(f"OK: {out_path}")
        print(f"  files   = {len(existing)}")
        print(f"  tar     = {len(tar_data):,} bytes")
        print(f"  zst     = {len(compressed):,} bytes")
        if skipped:
            print(f"  skipped = {skipped} (不存在)")
        return 0

''' + anchor

text = text.replace(anchor, new_methods, 1)
print("  ok: 已加 cmd_zstd / cmd_archive")

dispatch_anchor = '            "pack": self.cmd_pack, "pack-code": self.cmd_pack_code,'
if dispatch_anchor not in text:
    print("  [错误] 找不到 dispatch anchor")
    sys.exit(1)
text = text.replace(
    dispatch_anchor,
    dispatch_anchor + '\n            "zstd": self.cmd_zstd, "archive": self.cmd_archive,',
    1,
)
print("  ok: 已注册 dispatch")

usage_anchor = "打包：\n  tk pack <输出.zip> <路径> [路径...]\n  tk pack-code <输出.zip>"
if usage_anchor in text:
    text = text.replace(
        usage_anchor,
        usage_anchor + '''

zstd / 归档：
  tk zstd compress <in> [out] [--level N]    zstd 压缩（省略 out 时输出 <in>.zst）
  tk zstd decompress <in> [out]              zstd 解压（省略 out 时去掉 .zst）
  tk zstd check <in>                         验证完整性并显示压缩率
  tk zstd info <in>                          显示帧大小与 zstd 版本
  tk archive [out.tar.zst] [--roots a,b] [--include-ignored] [--include-git]
                                              按 gitignore 收集项目文件并打为 tar.zst''',
        1,
    )
    print("  ok: 已更新 USAGE_TEXT")

p.write_text(text, encoding="utf-8")
print("  -> teke-console.py 已更新")
PYEOF

"${PY_ARR[@]}" -m py_compile teke-console.py && echo "  ok: 语法检查"
"${PY_ARR[@]}" -m py_compile teke/src/zstd.py && echo "  ok: zstd.py"

echo ""
echo "=========================================="
echo "完成。验证："
echo ""
echo "  tk zstd info lib/libzstd.dll                       # 显示版本（但 .dll 不是 zst 帧，应报错）"
echo "  tk zstd compress teke.config.fst build/test.zst    # 压缩"
echo "  tk zstd check build/test.zst                       # 验证"
echo "  tk zstd decompress build/test.zst build/test.out   # 解压"
echo "  diff teke.config.fst build/test.out                # 应无差异"
echo ""
echo "  tk zstd info build/test.zst                        # 帧信息"
echo "  tk zstd compress teke.config.fst --level 9         # 省略 out，生成 teke.config.fst.zst"
echo ""
echo "  tk archive                                         # 默认 build/archive/teke-<ts>.tar.zst"
echo "  tk archive build/my-archive.tar.zst                # 指定 out"
echo "  tk archive --roots vendor,teke/src                 # 只打包指定子目录"
echo "  ls build/archive/"
echo ""
echo "解压归档到新目录验证："
echo "  mkdir -p /tmp/verify && cd /tmp/verify"
echo "  tk zstd decompress <archive>.tar.zst <name>.tar"
echo "  tar -xf <name>.tar"
echo "=========================================="
