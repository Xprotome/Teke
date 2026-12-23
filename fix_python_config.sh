#!/usr/bin/env bash
# fix_python_config.sh — 基于 55c7b26
# 1. config.py 加 resolve_python()
# 2. Console 从 teke.config.fst 读 python.executable
# 3. tk fst build 传 TEKE_PYTHON 给 build.sh
# 4. build.sh 用 TEKE_PYTHON，替换 python3
# 5. test_fst.py / test_python_api.py 修 UTF-8 encoding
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
echo "工具 Python: $PY"

echo ""
echo "===> [1/5] config.py 加 resolve_python()"
"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
p = Path("teke/src/config.py")
if not p.is_file(): raise SystemExit("  [错误] teke/src/config.py 不存在")
text = p.read_text(encoding="utf-8")
if "def resolve_python" in text:
    print("  skip: 已存在")
else:
    text = text.rstrip() + '''

def resolve_python(root=None):
    """env > config > 自动探测 顺序解析 Python 可执行文件。"""
    import os, shlex, subprocess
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
    p.write_text(text, encoding="utf-8")
    print("  ok")
PYEOF

echo ""
echo "===> [2/5] Console 从 config 读 python.executable"
cp -n teke-console.sh teke-console.sh.bak.pythonconfig || true
"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
p = Path("teke-console.sh")
text = p.read_text(encoding="utf-8")
if "TEKE_PYTHON_CFG_OVERRIDE" in text:
    print("  skip: 已注入"); raise SystemExit(0)
anchor = 'if [[ -n "${TEKE_PYTHON:-}" ]]; then'
if anchor not in text:
    raise SystemExit("  [错误] 找不到 TEKE_PYTHON 探测锚点")
override = '''# === TEKE_PYTHON_CFG_OVERRIDE ===
if [[ -z "${TEKE_PYTHON:-}" ]]; then
  _cfg_probe_py=""
  for _cand in "python" "python3" "py -3"; do
    read -r -a _arr <<< "$_cand"
    if "${_arr[@]}" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
      _cfg_probe_py="$_cand"; break
    fi
  done
  if [[ -n "$_cfg_probe_py" ]]; then
    read -r -a _arr <<< "$_cfg_probe_py"
    _cfg_py="$("${_arr[@]}" -c "import sys; sys.path.insert(0, r'$CONSOLE_DIR/teke/src'); from config import get_config; print(get_config(r'$CONSOLE_DIR', 'python.executable') or '')" 2>/dev/null || true)"
    if [[ -n "$_cfg_py" ]]; then
      read -r -a _cand_arr <<< "$_cfg_py"
      if "${_cand_arr[@]}" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
        TEKE_PYTHON="$_cfg_py"
      fi
    fi
  fi
fi
# === END TEKE_PYTHON_CFG_OVERRIDE ===

'''
text = text.replace(anchor, override + anchor, 1)
p.write_text(text, encoding="utf-8")
print("  ok")
PYEOF

echo ""
echo "===> [3/5] tk fst build 传递 TEKE_PYTHON"
"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
p = Path("teke-console.sh")
text = p.read_text(encoding="utf-8")
if 'TEKE_PYTHON="${PY[*]}" bash' in text:
    print("  skip: 已注入"); raise SystemExit(0)
old = 'say "使用 GCC 构建 FST C Native 库"\n        bash "$ROOT/lib/fst/build.sh"'
new = 'say "使用 GCC 构建 FST C Native 库"\n        TEKE_PYTHON="${PY[*]}" bash "$ROOT/lib/fst/build.sh"'
if old not in text:
    raise SystemExit("  [错误] 找不到 tk fst build 里的 build.sh 调用")
p.write_text(text.replace(old, new, 1), encoding="utf-8")
print("  ok")
PYEOF

echo ""
echo "===> [4/5] build.sh 支持 TEKE_PYTHON"
cp -n lib/fst/build.sh lib/fst/build.sh.bak.pythonconfig || true
"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import re
p = Path("lib/fst/build.sh")
text = p.read_text(encoding="utf-8")
if "TEKE_PYTHON_PY_ARRAY" not in text:
    lines = text.splitlines(keepends=True)
    pos = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("#"):
            pos = i + 1
        else:
            break
    lines.insert(pos, '''
# === TEKE_PYTHON_PY_ARRAY ===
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
# === END TEKE_PYTHON_PY_ARRAY ===
''')
    text = "".join(lines)
    print("  ok: 已插入 PY 探测")

new_text = re.sub(r'(?m)^(\s*)python3(\s+)', lambda m: m.group(1) + '"${PY[@]}"' + m.group(2), text)
if new_text != text:
    text = new_text
    print("  ok: 已替换行首 python3")

new_text = re.sub(r'(PYTHONPATH=\S+\s+)python3(\s+)', lambda m: m.group(1) + '"${PY[@]}"' + m.group(2), text)
if new_text != text:
    text = new_text
    print("  ok: 已替换 PYTHONPATH=... python3")

p.write_text(text, encoding="utf-8")
print("")
print("  --- build.sh 中 abi_smoke 相关行（供后续参考）---")
for i, line in enumerate(text.splitlines(), 1):
    if "abi_smoke" in line.lower():
        print(f"  L{i}: {line.strip()[:110]}")
PYEOF

echo ""
echo "===> [5/5] 修 UTF-8 encoding"
"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
for f in ("lib/fst/tests/test_fst.py", "lib/fst/tests/test_python_api.py"):
    p = Path(f)
    if not p.is_file():
        print(f"  skip: {f} 不存在"); continue
    text = p.read_text(encoding="utf-8")
    if "_utf8_run" in text:
        print(f"  skip: {f} 已 patch"); continue
    patch = '''
# --- UTF-8 subprocess patch ---
import subprocess as _utf8_sp_mod
_utf8_orig_run = _utf8_sp_mod.run
def _utf8_run(*a, **kw):
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return _utf8_orig_run(*a, **kw)
_utf8_sp_mod.run = _utf8_run
# --- end ---
'''
    lines = text.splitlines(keepends=True)
    last_import = -1
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("import ") or s.startswith("from "):
            last_import = i
    if last_import < 0:
        print(f"  warn: {f} 找不到 import 块"); continue
    lines.insert(last_import + 1, patch)
    p.write_text("".join(lines), encoding="utf-8")
    print(f"  ok: {f}")
PYEOF

echo ""
echo "===> 语法检查"
bash -n teke-console.sh && echo "  ok: teke-console.sh"
bash -n lib/fst/build.sh && echo "  ok: build.sh"
"${PY_ARR[@]}" -m py_compile teke/src/config.py && echo "  ok: config.py"

echo ""
echo "==========================================="
echo "完成。下一步："
echo ""
echo "  tk config show            # 应该看到 python.executable = 'python'"
echo "  tk fst build"
echo ""
echo "如果 tk fst build 通过：python config 生效，收工"
echo "如果仍报 abi_smoke 链接错误：那是独立问题，脚本输出的 abi_smoke 行贴给我"
echo "==========================================="
