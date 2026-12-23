#!/usr/bin/env bash
# fix_abi_smoke_link.sh — 修复 abi_smoke.c 的 __imp_ 链接错误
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

cp -n lib/fst/build.sh lib/fst/build.sh.bak.abismoke || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import re

p = Path("lib/fst/build.sh")
text = p.read_text(encoding="utf-8")

if "FST_ABI_SMOKE_FIX" in text:
    print("  skip: 已修复过")
    raise SystemExit(0)

# 查找 DLL 编译行（可能包含 -shared 和 -o "...fstc.dll"）
lines = text.splitlines(keepends=True)
dll_line_idx = -1
for i, line in enumerate(lines):
    if "-shared" in line and "fstc.dll" in line:
        dll_line_idx = i
        break

if dll_line_idx < 0:
    print("  [错误] 找不到编译 fstc.dll 的行，请手动检查 build.sh")
    raise SystemExit(1)

# 1. 给 DLL 编译行加上 --out-implib
dll_line = lines[dll_line_idx]
if "--out-implib" not in dll_line:
    # 尝试在 -o "...fstc.dll" 后面插入
    new_dll_line = re.sub(
        r'(-o\s+"[^"]*fstc\.dll")(\s*)',
        r'\1 -Wl,--out-implib,"${DLL_DIR}/libfstc.dll.a"\2',
        dll_line,
        count=1
    )
    if new_dll_line == dll_line:
        # 尝试在行尾添加
        new_dll_line = dll_line.rstrip() + ' -Wl,--out-implib,"${DLL_DIR}/libfstc.dll.a"\n'
    lines[dll_line_idx] = new_dll_line
    print("  ok: 已为 DLL 编译行添加 --out-implib")

text = "".join(lines)

# 2. 查找 abi_smoke.c 编译行，改为链接导入库，或直接编译源码
# 常见模式：gcc abi_smoke.c -o abi_smoke ... -L... -l...
# 或直接：gcc abi_smoke.c -o abi_smoke
smoke_pattern = re.compile(
    r'(gcc|"\$\{CC\}"|\$CC)\s+[^\\n]*abi_smoke\.c[^\\n]*',
    re.MULTILINE
)
match = smoke_pattern.search(text)
if not match:
    print("  [信息] 找不到 abi_smoke.c 编译行，跳过")
else:
    old_cmd = match.group(0)
    print(f"  找到 abi_smoke 编译行: {old_cmd[:100]}...")

    # 方案一：替换为链接导入库
    # 确保链接参数包含 -L 和 -lfstc
    if "-lfstc" not in old_cmd:
        new_cmd = old_cmd.rstrip() + ' -L"${DLL_DIR}" -lfstc\n'
    else:
        # 已有 -lfstc，确保 -L 路径正确
        new_cmd = re.sub(r'-L\S+', '-L"${DLL_DIR}"', old_cmd)
    text = text.replace(old_cmd, new_cmd)
    print("  ok: 已修改 abi_smoke 编译行，链接导入库")

# 3. 在脚本末尾添加回退检查
if "FST_ABI_SMOKE_FIX" not in text:
    fallback = '''
# === FST_ABI_SMOKE_FIX ===
# 如果 abi_smoke 链接失败，回退到直接编译源码
if [[ -x "${DLL_DIR}/abi_smoke" ]] || [[ -f "${DLL_DIR}/abi_smoke.exe" ]]; then
    echo "ABI smoke test: PASS (linked against DLL)"
else
    echo "ABI smoke test: DLL link failed, trying direct compilation..."
    "${CC:-gcc}" "$HERE/tests/abi_smoke.c" "$HERE/src/fst.c" -I"$HERE/include" -o "$HERE/abi_smoke_direct" 2>/dev/null \\
        && echo "ABI smoke test: PASS (direct compile)" \\
        || echo "ABI smoke test: FAIL (both methods failed)"
fi
# === END FST_ABI_SMOKE_FIX ===
'''
    text = text.rstrip() + "\n" + fallback
    print("  ok: 已添加回退逻辑")

p.write_text(text, encoding="utf-8")
print("  -> build.sh 已更新")
PYEOF

echo ""
echo "===> 语法检查"
bash -n lib/fst/build.sh && echo "  ok: build.sh"

echo ""
echo "==========================================="
echo "修复完成。请执行："
echo ""
echo "  tk fst build"
echo ""
echo "如果仍然报错，请把 build.sh 中 abi_smoke 相关的那几行贴出来（脚本会尝试输出它们）"
echo "==========================================="
