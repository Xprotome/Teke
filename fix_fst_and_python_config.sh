#!/usr/bin/env bash
# fix_encoding_and_python_config.sh
set -Eeuo pipefail
cd "${TEKE_ROOT:-$(pwd)}"

# 探测工具 Python（绕过 WindowsApps 占位程序）
PY=""
for c in "python" "python3" "py -3"; do
    read -r -a _arr <<< "$c"
    if "${_arr[@]}" -c 'import sys; assert sys.version_info.major==3' >/dev/null 2>&1; then
        PY="$c"; break
    fi
done
if [[ -z "$PY" ]]; then
    echo "[错误] 找不到可用的 Python 3"; exit 2
fi
read -r -a PY_ARR <<< "$PY"
echo "工具 Python: $PY"

echo ""
echo "===> [1/5] 修 test_fst.py 和 test_python_api.py 的 UTF-8 encoding"

"${PY_ARR[@]}" - <<'PY'
from pathlib import Path

for f in ["lib/fst/tests/test_fst.py", "lib/fst/tests/test_python_api.py"]:
    p = Path(f)
    if not p.is_file():
        print(f"  skip: {f} (不存在)"); continue
    text = p.read_text(encoding="utf-8")
    if "_utf8_run" in text:
        print(f"  skip: {f} (已 patch)"); continue

    patch = '''
# --- UTF-8 subprocess patch (Windows GBK 解码问题修复) ---
import subprocess as _utf8_sp_mod
_utf8_orig_run = _utf8_sp_mod.run
def _utf8_run(*a, **kw):
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return _utf8_orig_run(*a, **kw)
_utf8_sp_mod.run = _utf8_run
# --- end UTF-8 patch ---
'''

    lines = text.splitlines(keepends=True)
    last_import = -1
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("import ") or s.startswith("from "):
            last_import = i
    if last_import >= 0:
        lines.insert(last_import + 1, patch)
        p.write_text("".join(lines), encoding="utf-8")
        print(f"  ok: patched {f}")
    else:
        print(f"  warn: {f} 找不到 import 块")
PY

echo ""
echo "===> [2/5] config.py 加 resolve_python()"

"${PY_ARR[@]}" - <<'PY'
from pathlib import Path

p = Path("teke/src/config.py")
text = p.read_text(encoding="utf-8")

if "def resolve_python" in text:
    print("  skip: resolve_python 已存在")
else:
    addition = '''

def resolve_python(root=None):
    """按 env > config > 自动探测 的顺序解析 Python 可执行文件。
    返回字符串列表，可能含参数（如 ["py", "-3"]）。
    """
    import os
    import shlex
    import subprocess

    root = Path(root) if root else Path.cwd()

    env = os.environ.get("TEKE_PYTHON")
    if env:
        return shlex.split(env)

    cfg = load_config(root).get("python.executable")
    if cfg:
        return shlex.split(cfg)

    for cand in (["python"], ["python3"], ["py", "-3"]):
        try:
            r = subprocess.run(
                cand + ["-c", "import sys; assert sys.version_info.major == 3"],
                capture_output=True, timeout=5,
            )
            if r.returncode == 0:
                return cand
        except Exception:
            continue

    return ["python"]
'''
    text = text.rstrip() + addition
    p.write_text(text, encoding="utf-8")
    print("  ok: 已添加 resolve_python")
PY

echo ""
echo "===> [3/5] Console: PY 探测改为 env > config > probe"

cp teke-console.sh teke-console.sh.bak.encoding

"${PY_ARR[@]}" - <<'PY'
from pathlib import Path

p = Path("teke-console.sh")
text = p.read_text(encoding="utf-8")

old_block = '''if [[ -n "${TEKE_PYTHON:-}" ]]; then
  PY=()
  # TEKE_PYTHON may contain an executable only; arguments belong in TEKE_PYTHON_ARGS.
  read -r -a PY <<< "$TEKE_PYTHON"
  if [[ -n "${TEKE_PYTHON_ARGS:-}" ]]; then read -r -a _PYARGS <<< "$TEKE_PYTHON_ARGS"; PY+=("${_PYARGS[@]}"); fi
else
  # Do not trust command -v alone: on Windows, python3 may resolve to the
  # Microsoft Store execution alias and fail at runtime. Probe each candidate
  # by actually starting Python 3 before selecting it.
  PY=()
  if command -v python >/dev/null 2>&1 && python -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    PY=(python)
  elif command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    PY=(python3)
  elif command -v py >/dev/null 2>&1 && py -3 -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    PY=(py -3)
  else
    echo "[错误] 未找到可正常启动的 Python 3。请安装 Python 3，或设置 TEKE_PYTHON。" >&2
    exit 2
  fi
fi'''

new_block = '''# === 探测 Python：TEKE_PYTHON env > teke.config.fst > 自动探测 ===
if [[ -n "${TEKE_PYTHON:-}" ]]; then
  PY=()
  read -r -a PY <<< "$TEKE_PYTHON"
  if [[ -n "${TEKE_PYTHON_ARGS:-}" ]]; then read -r -a _PYARGS <<< "$TEKE_PYTHON_ARGS"; PY+=("${_PYARGS[@]}"); fi
else
  # 探测一个可用的工具 Python（用于读 config）
  _tool_py=""
  for _cand in "python" "python3" "py -3"; do
    read -r -a _arr <<< "$_cand"
    if "${_arr[@]}" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
      _tool_py="$_cand"; break
    fi
  done

  # 尝试从 teke.config.fst 读 python.executable
  PY=()
  if [[ -n "$_tool_py" ]]; then
    read -r -a _arr <<< "$_tool_py"
    _cfg_py="$("${_arr[@]}" -c "import sys; sys.path.insert(0, '$CONSOLE_DIR/teke/src'); from config import get_config; print(get_config('$CONSOLE_DIR', 'python.executable') or '')" 2>/dev/null || true)"
    if [[ -n "$_cfg_py" ]]; then
      read -r -a PY <<< "$_cfg_py"
      if ! "${PY[@]}" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
        PY=()
      fi
    fi
  fi

  # 回退到探测到的 Python
  if [[ ${#PY[@]} -eq 0 ]] && [[ -n "$_tool_py" ]]; then
    read -r -a PY <<< "$_tool_py"
  fi

  if [[ ${#PY[@]} -eq 0 ]]; then
    echo "[错误] 未找到可正常启动的 Python 3。请安装 Python 3，或设置 TEKE_PYTHON。" >&2
    exit 2
  fi
fi'''

if old_block not in text:
    print("  warn: 找不到旧 PY 探测段（可能已被修改过）")
else:
    text = text.replace(old_block, new_block, 1)
    print("  ok: 已替换 PY 探测逻辑")

# tk fst build 传递 TEKE_PYTHON
old_build = '        say "使用 GCC 构建 FST C Native 库"\n        bash "$ROOT/lib/fst/build.sh"'
new_build = '        say "使用 GCC 构建 FST C Native 库"\n        TEKE_PYTHON="${PY[*]}" bash "$ROOT/lib/fst/build.sh"'
if old_build in text:
    text = text.replace(old_build, new_build, 1)
    print("  ok: tk fst build 已传 TEKE_PYTHON")

p.write_text(text, encoding="utf-8")
PY

echo ""
echo "===> [4/5] build.sh 支持 TEKE_PYTHON 并避免 python3 硬编码"

if [[ -f lib/fst/build.sh ]]; then
    cp lib/fst/build.sh lib/fst/build.sh.bak.encoding
    "${PY_ARR[@]}" - <<'PY'
from pathlib import Path
import re

p = Path("lib/fst/build.sh")
text = p.read_text(encoding="utf-8")

# 第一步：只替换 python3 后跟引号的调用（如 python3 "$HERE/..."）
new_text = re.sub(r'(?<=\s)python3(?=\s+["\'])', '"${PY[@]}"', text)

if new_text != text:
    text = new_text
    print("  ok: 已替换测试调用里的 python3")

# 第二步：插入探测逻辑
if "read -r -a PY" not in text:
    lines = text.splitlines(keepends=True)
    insert_pos = 0
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#"):
            insert_pos = i + 1
        else:
            break
    detection = '''
# --- Python 探测：TEKE_PYTHON > 自动探测 ---
if [[ -n "${TEKE_PYTHON:-}" ]]; then
    read -r -a PY <<< "$TEKE_PYTHON"
else
    PY=()
    for _cand in "python" "python3" "py -3"; do
        read -r -a _arr <<< "$_cand"
        if "${_arr[@]}" -c 'import sys; assert sys.version_info.major == 3' >/dev/null 2>&1; then
            PY=("${_arr[@]}")
            break
        fi
    done
fi
# --- end Python 探测 ---
'''
    lines.insert(insert_pos, detection)
    text = "".join(lines)
    print("  ok: 已插入 Python 探测逻辑")

p.write_text(text, encoding="utf-8")
PY
else
    echo "  skip: lib/fst/build.sh 不存在"
fi

echo ""
echo "===> [5/5] 语法检查"
bash -n teke-console.sh && echo "  ok: teke-console.sh"
bash -n lib/fst/build.sh && echo "  ok: build.sh"
"${PY_ARR[@]}" -m py_compile teke/src/config.py && echo "  ok: config.py"
"${PY_ARR[@]}" -m py_compile teke/src/tirb/io.py && echo "  ok: io.py"

echo ""
echo "==========================================="
echo "完成。下一步："
echo ""
echo "  tk config set python.executable python"
echo "  tk config show"
echo "  tk fst build"
echo ""
echo "预期 tk config show 会显示："
echo "  paths.operation_profile = 'build/operation_profile_v0.4.json.gz'"
echo "  python.executable = 'python'"
echo "  version = '1'"
echo "==========================================="
