#!/usr/bin/env bash
# fix_fst_define_guard.sh — 给 fst.c 的 FST_BUILD_SHARED 套 #ifndef 保护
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

if [[ ! -f lib/fst/src/fst.c ]]; then
    echo "[错误] lib/fst/src/fst.c 不存在"
    exit 2
fi

cp -n lib/fst/src/fst.c lib/fst/src/fst.c.bak.define || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path

p = Path("lib/fst/src/fst.c")
text = p.read_text(encoding="utf-8")

old_line = "#define FST_BUILD_SHARED\n"
guarded = "#ifndef FST_BUILD_SHARED\n#define FST_BUILD_SHARED\n#endif\n"

if guarded in text:
    print("  skip: 已有 #ifndef 保护")
elif old_line in text:
    text = text.replace(old_line, guarded, 1)
    p.write_text(text, encoding="utf-8")
    print("  ok: 已给 FST_BUILD_SHARED 套 #ifndef 保护")
else:
    print("  [警告] 找不到 `#define FST_BUILD_SHARED` 这一行")
    print("  fst.c 前 5 行：")
    for i, line in enumerate(text.splitlines()[:5], 1):
        print(f"    L{i}: {line}")
PYEOF

echo ""
echo "===> 语法检查"
if command -v gcc >/dev/null 2>&1; then
    gcc -fsyntax-only -std=c11 -Ilib/fst/include lib/fst/src/fst.c && echo "  ok: fst.c 语法通过"
else
    echo "  skip: 找不到 gcc（这不影响你 git bash 里的构建）"
fi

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
echo "  (abi_smoke 编译并运行，输出一行 OK 之类的)"
echo "  命令以退出码 0 结束"
echo "==========================================="
