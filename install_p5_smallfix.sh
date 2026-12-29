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

cp -n teke-console.py teke-console.py.bak.p5 || true
cp -n .gitignore .gitignore.bak.p5 || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path.cwd()

print("===> [1/5] 删除 module_architecture 副本")
copy_file = ROOT / "teke/layouts/module_architecture - 副本.txt"
if copy_file.is_file():
    # 检查是否被 git track
    r = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--error-unmatch",
         str(copy_file.relative_to(ROOT))],
        capture_output=True,
    )
    if r.returncode == 0:
        subprocess.run(["git", "-C", str(ROOT), "rm", "--quiet", str(copy_file.relative_to(ROOT))])
        print(f"  ok: git rm {copy_file.relative_to(ROOT)}")
    else:
        copy_file.unlink()
        print(f"  ok: rm {copy_file.relative_to(ROOT)} (untracked)")
else:
    print("  skip: 副本文件不存在")

print("\n===> [2/5] .gitignore 加 /lib/fst/native/*/")
gi = ROOT / ".gitignore"
if gi.is_file():
    text = gi.read_text(encoding="utf-8")
    pat = "/lib/fst/native/*/"
    if pat in text:
        print("  skip: 已存在")
    else:
        if not text.endswith("\n"):
            text += "\n"
        text += "\n# === FST C build artifacts (keep .gitkeep) ===\n"
        text += pat + "\n"
        gi.write_text(text, encoding="utf-8")
        print(f"  ok: 已加 {pat}")
else:
    print("  [警告] .gitignore 不存在")

print("\n===> [3/5] teke-console.py: py_run 的 trace 子进程输出")
cons = ROOT / "teke-console.py"
if not cons.is_file():
    print("  [错误] 找不到 teke-console.py")
    sys.exit(1)
text = cons.read_text(encoding="utf-8")
changed = False

old_trace_check = "if proc.returncode != 0 or self.verbose:"
new_trace_check = "if proc.returncode != 0 or self.verbose or self.trace:"
if old_trace_check in text:
    text = text.replace(old_trace_check, new_trace_check, 1)
    print("  ok: py_run 加 trace 输出（子进程 trace 生效）")
    changed = True
elif new_trace_check in text:
    print("  skip: py_run 已有 trace 输出")
else:
    print("  [信息] 找不到 py_run 的 rc/verbose 检查行（已改过？）")

print("\n===> [4/5] cmd_change 支持空格路径 + warband 路径验证")
old_change = '''    def cmd_change(self, args):
        from config import set_config
        if len(args) < 2:
            self.die("用法：tk change <mainout|warband> <value>")
        target, value = args[0], args[1]
        if target not in ("mainout", "warband"):
            self.die(f"未知 change 目标：{target}（可用：mainout、warband）")
        set_config(self.root, target, value)
        print(f"OK: {target} = {value}")
        return 0'''
new_change = '''    def cmd_change(self, args):
        from config import set_config
        if len(args) < 2:
            self.die("用法：tk change <mainout|warband> <value>（含空格的路径可加引号或直接分多段）")
        target = args[0]
        # 多参数合并，支持含空格路径直接输入
        value = " ".join(args[1:])
        if target not in ("mainout", "warband"):
            self.die(f"未知 change 目标：{target}（可用：mainout、warband）")
        if target == "warband":
            p = Path(value)
            if not p.is_absolute():
                p = self.root / p
            if not p.is_dir():
                print(f"[警告] warband 路径不存在或不是目录：{p}", file=sys.stderr)
        set_config(self.root, target, value)
        print(f"OK: {target} = {value}")
        return 0'''
if old_change in text:
    text = text.replace(old_change, new_change, 1)
    print("  ok: cmd_change 已升级")
    changed = True
else:
    print("  [信息] cmd_change 形态不匹配（已改过？）")

print("\n===> [5/5] cmd_where warband 加路径存在检查")
old_where = '''        if target == "warband":
            wb = self._resolve_warband()
            if wb is None:
                print("(未设置 warband；用 tk change warband <path> 设置)")
            else:
                print(wb)
            return 0'''
new_where = '''        if target == "warband":
            wb = self._resolve_warband()
            if wb is None:
                print("(未设置 warband；用 tk change warband <path> 设置)")
            else:
                print(wb)
                if not wb.is_dir():
                    print(f"[警告] warband 路径不存在：{wb}", file=sys.stderr)
            return 0'''
if old_where in text:
    text = text.replace(old_where, new_where, 1)
    print("  ok: cmd_where warband 已加检查")
    changed = True
else:
    print("  [信息] cmd_where warband 形态不匹配（已改过？）")

if changed:
    cons.write_text(text, encoding="utf-8")

print("\n===> [6/6] 移动散落脚本到 _archive/scripts/")
archive = ROOT / "_archive/scripts"
archive.mkdir(parents=True, exist_ok=True)
moved = []
for name in ("probe_interfaces.py", "probe_zstd.py", "inventory_mainline.py"):
    src = ROOT / name
    if src.is_file():
        dst = archive / name
        if dst.exists():
            print(f"  skip: {name}（_archive/scripts/ 已有同名）")
        else:
            shutil.move(str(src), str(dst))
            moved.append(name)
            print(f"  moved: {name} → _archive/scripts/")
if not moved:
    print("  skip: 无散落脚本可移动（或已移动过）")
PYEOF

echo ""
echo "=== 语法检查 ==="
"${PY_ARR[@]}" -m py_compile teke-console.py && echo "  ok: teke-console.py"

echo ""
echo "=========================================="
echo "完成。验证："
echo ""
echo "1) 副本已删："
echo "   ls 'teke/layouts/module_architecture - 副本.txt' 2>&1 | head -1"
echo ""
echo "2) .gitignore 已加 native 规则："
echo "   tail -3 .gitignore"
echo "   git status --short lib/fst/native/   # 应无 untracked"
echo ""
echo "3) trace 子进程输出（重点）："
echo "   tk --trace ir build-mspy vendor/NVsource build/y2 --force"
echo "   预期末尾看到 [trace:subprocess] 段，含 ms_to_ir.run 等"
echo ""
echo "4) warband 带空格："
echo "   tk change warband D:/Games/MountBlade Warband"
echo "   tk where warband"
echo "   预期：OK: warband = D:/Games/MountBlade Warband"
echo "   若目录不存在会看到 [警告]"
echo ""
echo "5) 散落脚本已归档："
echo "   ls _archive/scripts/"
echo "=========================================="
