#!/usr/bin/env bash
# fix_abi_smoke_symbol.sh — 给 abi_smoke 加 -DFST_BUILD_SHARED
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

if [[ ! -f lib/fst/build.sh ]]; then
    echo "[错误] lib/fst/build.sh 不存在"
    exit 2
fi

cp -n lib/fst/build.sh lib/fst/build.sh.bak.abismoke2 || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import re

p = Path("lib/fst/build.sh")
text = p.read_text(encoding="utf-8")
changed = False

# 1. abi_smoke 编译行加 -DFST_BUILD_SHARED
old = '"$CC" -std=c11 -Wall -Wextra -Werror -DFST_NO_MAIN -I"$HERE/include" "$HERE/src/fst.c" "$HERE/tests/abi_smoke.c" -lm -o "$SMOKE"'
new = '"$CC" -std=c11 -Wall -Wextra -Werror -DFST_NO_MAIN -DFST_BUILD_SHARED -I"$HERE/include" "$HERE/src/fst.c" "$HERE/tests/abi_smoke.c" -lm -o "$SMOKE"'

if old in text:
    text = text.replace(old, new, 1)
    print("  ok: 已在 abi_smoke 编译行加 -DFST_BUILD_SHARED")
    changed = True
elif "-DFST_BUILD_SHARED" in text and "abi_smoke" in text:
    print("  skip: 已有 -DFST_BUILD_SHARED")
else:
    print("  [警告] 找不到 abi_smoke 编译行（脚本可能与当前 build.sh 不匹配）")

# 2. 删除末尾死代码
pattern = re.compile(r'\n# === FST_ABI_SMOKE_FIX ===.*?# === END FST_ABI_SMOKE_FIX ===\n', re.DOTALL)
if pattern.search(text):
    text = pattern.sub('\n', text, count=1)
    print("  ok: 已删除末尾 FST_ABI_SMOKE_FIX 死代码")
    changed = True

if changed:
    p.write_text(text, encoding="utf-8")
    print("  -> build.sh 已更新")
else:
    print("  [信息] 无改动")
PYEOF

echo ""
echo "===> 语法检查"
bash -n lib/fst/build.sh && echo "  ok"

echo ""
echo "==========================================="
echo "修复完成。请执行："
echo ""
echo "  tk fst build"
echo ""
echo "预期："
echo "  [FST] Built shared library: ...fstc.dll"
echo "  [FST] Built CLI: ...fstc.exe"
echo "  FST C tests: PASS"
echo "  （abi_smoke 编译+运行通过，不再报 __imp_ 错误）"
echo "  命令以退出码 0 结束"
echo "==========================================="
