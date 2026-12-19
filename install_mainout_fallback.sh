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

cp -n teke-console.py teke-console.py.bak.mainoutfallback || true

"${PY_ARR[@]}" - <<'PYEOF'
from pathlib import Path
import sys

p = Path("teke-console.py")
text = p.read_text(encoding="utf-8")

if "prepare_default_out" in text:
    print("  skip: 已改造过")
    sys.exit(0)


def replace(old, new, label):
    global text
    if old not in text:
        print(f"  [错误] 找不到 {label}")
        sys.exit(1)
    text = text.replace(old, new, 1)
    print(f"  ok: {label}")


helper_anchor = "    # ---- where / change ----\n    def _resolve_mainout(self):"
if helper_anchor not in text:
    print("  [错误] 找不到 where/change 锚点")
    sys.exit(1)

helpers = '''    # ---- mainout / 参数解析 helpers ----
    def _parse_args(self, args, *, bool_flags=(), value_flags=()):
        """解析 args，返回 (positionals, bools, values)。未知 --xxx die。"""
        bool_set = set(bool_flags)
        value_set = set(value_flags)
        positionals, bools, values = [], set(), {}
        i = 0
        while i < len(args):
            a = args[i]
            if a in bool_set:
                bools.add(a); i += 1
            elif a in value_set:
                if i + 1 >= len(args):
                    self.die(f"{a} 缺少值")
                values[a] = args[i + 1]; i += 2
            elif a.startswith("--"):
                self.die(f"未知参数：{a}")
            else:
                positionals.append(a); i += 1
        return positionals, bools, values

    def mainout_role(self, role):
        """返回 mainout/<role> 的 Path，惰性创建 mainout 目录。"""
        if role not in ROLE_DIRS:
            self.die(f"未知 mainout 角色：{role}（可用：{', '.join(ROLE_DIRS)}）")
        out = self._resolve_mainout() / ROLE_DIRS[role]
        out.parent.mkdir(parents=True, exist_ok=True)
        return out

    def prepare_default_out(self, role):
        """省略 out 时使用：返回 mainout/<role>；如已存在先自动备份。"""
        out = self.mainout_role(role)
        if out.exists():
            backup = out.with_name(out.name + ".backup-" + time.strftime("%Y%m%d-%H%M%S"))
            out.rename(backup)
            print(f"默认输出目录已存在，已自动备份至：{backup}")
        return out

''' + helper_anchor

text = text.replace(helper_anchor, helpers, 1)
print("  ok: 已加 _parse_args / mainout_role / prepare_default_out")

replace('''    def cmd_ir_build(self, args):
        if len(args) < 2:
            self.die("用法：tk ir build <TXT目录> <IR输出目录> [--force]")
        src = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        force = args[2] if len(args) > 2 else ""
        self.need_dir(src)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"从 {src} 重建 Canonical IR")
        rc = self._ir_build_impl(src, out, force)
        if rc != 0:
            self.exit_code = rc
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', '''    def cmd_ir_build(self, args):
        positionals, bools, _ = self._parse_args(args, bool_flags=("--force",))
        if not positionals:
            self.die("用法：tk ir build <TXT目录> [IR输出目录] [--force]")
        src = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("txt_tirb")
        force = "--force" if "--force" in bools else ""
        self.need_dir(src)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"从 {src} 重建 Canonical IR")
        rc = self._ir_build_impl(src, out, force)
        if rc != 0:
            self.exit_code = rc
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', "cmd_ir_build")

replace('''    def cmd_ir_build_mspy(self, args):
        if len(args) < 2:
            self.die("用法：tk ir build-mspy <NVsource目录> <IR输出目录> [--force]")
        src = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        force = args[2] if len(args) > 2 else ""
        self.need_dir(src)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"从 MSpy Python 源码 {src} 构建 MS-origin Canonical IR")
        py_argv = [str(self.root / "ir/tools/build_mspy_ir.py"), str(src), str(out)]
        if force == "--force":
            py_argv.append("--force")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "mspy_build_report.fst")
        return 0''', '''    def cmd_ir_build_mspy(self, args):
        positionals, bools, _ = self._parse_args(args, bool_flags=("--force",))
        if not positionals:
            self.die("用法：tk ir build-mspy <NVsource目录> [IR输出目录] [--force]")
        src = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("ms_tirb")
        force = "--force" if "--force" in bools else ""
        self.need_dir(src)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"从 MSpy Python 源码 {src} 构建 MS-origin Canonical IR")
        py_argv = [str(self.root / "ir/tools/build_mspy_ir.py"), str(src), str(out)]
        if force == "--force":
            py_argv.append("--force")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "mspy_build_report.fst")
        return 0''', "cmd_ir_build_mspy")

replace('''    def cmd_ir_tirb_build(self, args):
        if len(args) < 2:
            self.die("用法：tk ir tirb-build <IR目录> <TIRB输出目录> [--backend auto|python]")
        ir_dir = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        rest = args[2:]
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("将 Canonical IR 转换为 TIRB 并执行无损回读")
        rc = self.py_run([str(self.root / "teke/tools/tirb_workflow.py"), "build", str(ir_dir), str(out)] + rest)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', '''    def cmd_ir_tirb_build(self, args):
        positionals, _, values = self._parse_args(args, value_flags=("--backend",))
        if not positionals:
            self.die("用法：tk ir tirb-build <IR目录> [TIRB输出目录] [--backend auto|python]")
        ir_dir = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("teke_tirb")
        rest = []
        if "--backend" in values:
            rest += ["--backend", values["--backend"]]
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("将 Canonical IR 转换为 TIRB 并执行无损回读")
        rc = self.py_run([str(self.root / "teke/tools/tirb_workflow.py"), "build", str(ir_dir), str(out)] + rest)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', "cmd_ir_tirb_build")

replace('''    def cmd_ir_tirb_roundtrip(self, args):
        if len(args) < 2:
            self.die("用法：tk ir tirb-roundtrip <TIRB目录> <输出目录> [--backend auto|python]")
        ir_dir = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        rest = args[2:]
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("执行 TIRB -> Teke -> TIRB 语义往返")
        rc = self.py_run([str(self.root / "teke/tools/tirb_workflow.py"), "roundtrip", str(ir_dir), str(out)] + rest)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', '''    def cmd_ir_tirb_roundtrip(self, args):
        positionals, _, values = self._parse_args(args, value_flags=("--backend",))
        if not positionals:
            self.die("用法：tk ir tirb-roundtrip <TIRB目录> [输出目录] [--backend auto|python]")
        ir_dir = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("tirb_teke")
        rest = []
        if "--backend" in values:
            rest += ["--backend", values["--backend"]]
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("执行 TIRB -> Teke -> TIRB 语义往返")
        rc = self.py_run([str(self.root / "teke/tools/tirb_workflow.py"), "roundtrip", str(ir_dir), str(out)] + rest)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', "cmd_ir_tirb_roundtrip")

replace('''    def cmd_ir_compile(self, args):
        if len(args) < 2:
            self.die("用法：tk ir compile <IR目录> <TXT输出目录> [--force] [--sidecar-dir 目录]")
        ir_dir = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        force = ""
        sidecar = self.root / "vendor/Native"
        i = 2
        while i < len(args):
            a = args[i]
            if a == "--force":
                force = "--force"
                i += 1
            elif a == "--sidecar-dir":
                sidecar = self.abs_from_root(args[i + 1])
                i += 2
            else:
                self.die(f"未知参数：{a}")
        self.need_dir(ir_dir)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"编译目录中的 Canonical IR：{ir_dir}")
        rc = self._ir_compile_impl(ir_dir, out, force, sidecar)
        if rc != 0:
            self.exit_code = rc
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', '''    def cmd_ir_compile(self, args):
        positionals, bools, values = self._parse_args(
            args, bool_flags=("--force",), value_flags=("--sidecar-dir",))
        if not positionals:
            self.die("用法：tk ir compile <IR目录> [TXT输出目录] [--force] [--sidecar-dir 目录]")
        ir_dir = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("tirb_txt")
        force = "--force" if "--force" in bools else ""
        sidecar = self.abs_from_root(values["--sidecar-dir"]) if "--sidecar-dir" in values else self.root / "vendor/Native"
        self.need_dir(ir_dir)
        if out.exists() and force != "--force":
            self.die(f"输出目录已存在：{out}（如确认替换，请添加 --force）")
        self.say(f"编译目录中的 Canonical IR：{ir_dir}")
        rc = self._ir_compile_impl(ir_dir, out, force, sidecar)
        if rc != 0:
            self.exit_code = rc
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', "cmd_ir_compile")

replace('''    def cmd_ma_build(self, args):
        if len(args) != 3:
            self.die("用法：tk ma build <MA压缩包.zip> <IR目录> <MA输出目录>")
        zip_path = self.abs_from_root(args[0])
        ir_dir = self.abs_from_root(args[1])
        out = self.abs_from_root(args[2])
        self.need_file(zip_path)
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("重建 MA 文件树与 FST")
        rc = self.py_run([str(self.root / "teke/tools/build_ma_tree.py"),
                          "--zip", str(zip_path), "--ir-dir", str(ir_dir), "--out", str(out)])
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', '''    def cmd_ma_build(self, args):
        positionals = [a for a in args if not a.startswith("--")]
        if len(positionals) < 2:
            self.die("用法：tk ma build <MA压缩包.zip> <IR目录> [MA输出目录]")
        zip_path = self.abs_from_root(positionals[0])
        ir_dir = self.abs_from_root(positionals[1])
        if len(positionals) >= 3:
            out = self.abs_from_root(positionals[2])
        else:
            out = self.prepare_default_out("mateke")
        self.need_file(zip_path)
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("重建 MA 文件树与 FST")
        rc = self.py_run([str(self.root / "teke/tools/build_ma_tree.py"),
                          "--zip", str(zip_path), "--ir-dir", str(ir_dir), "--out", str(out)])
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', "cmd_ma_build")

replace('''    def cmd_ma_to_tirb(self, args):
        if len(args) < 2:
            self.die("用法：tk ma to-tirb <MA目录> <TIRB输出目录> [--fst FST] [--ir-dir IR] [--only mods]")
        ma = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        fst = self.root / "teke/layouts/module_architecture.fst"
        ir_dir = self.root / "ir/build/txt_to_ir_v1_all"
        only = ""
        i = 2
        while i < len(args):
            a = args[i]
            if a == "--fst":
                fst = self.abs_from_root(args[i + 1]); i += 2
            elif a == "--ir-dir":
                ir_dir = self.abs_from_root(args[i + 1]); i += 2
            elif a == "--only":
                only = args[i + 1]; i += 2
            else:
                self.die(f"未知参数：{a}")
        self.need_dir(ma); self.need_dir(ir_dir); self.need_file(fst)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [
            str(self.root / "teke/tools/ma_compile.py"),
            "--ma", str(ma), "--out", str(out),
            "--ir-dir", str(ir_dir), "--fst", str(fst), "--format", "tirb",
        ]
        if only:
            py_argv += ["--only", only]
        self.say("将 MA 文件树转换为 TIRB")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', '''    def cmd_ma_to_tirb(self, args):
        positionals, _, values = self._parse_args(
            args, value_flags=("--fst", "--ir-dir", "--only"))
        if not positionals:
            self.die("用法：tk ma to-tirb <MA目录> [TIRB输出目录] [--fst FST] [--ir-dir IR] [--only mods]")
        ma = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("teke_tirb")
        fst = self.abs_from_root(values["--fst"]) if "--fst" in values else self.root / "teke/layouts/module_architecture.fst"
        ir_dir = self.abs_from_root(values["--ir-dir"]) if "--ir-dir" in values else self.root / "ir/build/txt_to_ir_v1_all"
        only = values.get("--only", "")
        self.need_dir(ma); self.need_dir(ir_dir); self.need_file(fst)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [
            str(self.root / "teke/tools/ma_compile.py"),
            "--ma", str(ma), "--out", str(out),
            "--ir-dir", str(ir_dir), "--fst", str(fst), "--format", "tirb",
        ]
        if only:
            py_argv += ["--only", only]
        self.say("将 MA 文件树转换为 TIRB")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', "cmd_ma_to_tirb")

replace('''    def cmd_ma_rebuild(self, args):
        if len(args) != 3:
            self.die("用法：tk ma rebuild <IR目录> <FST文件> <MA输出目录>")
        ir_dir = self.abs_from_root(args[0])
        fst = self.abs_from_root(args[1])
        out = self.abs_from_root(args[2])
        self.need_dir(ir_dir); self.need_file(fst)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("根据 IR 与 FST 重建 MA 路由")
        rc = self.py_run([str(self.root / "teke/tools/rebuild_ma_from_fst_ir.py"),
                          "--ir-dir", str(ir_dir), "--fst", str(fst), "--out", str(out)])
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', '''    def cmd_ma_rebuild(self, args):
        positionals = [a for a in args if not a.startswith("--")]
        if len(positionals) < 2:
            self.die("用法：tk ma rebuild <IR目录> <FST文件> [MA输出目录]")
        ir_dir = self.abs_from_root(positionals[0])
        fst = self.abs_from_root(positionals[1])
        if len(positionals) >= 3:
            out = self.abs_from_root(positionals[2])
        else:
            out = self.prepare_default_out("mateke")
        self.need_dir(ir_dir); self.need_file(fst)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        self.say("根据 IR 与 FST 重建 MA 路由")
        rc = self.py_run([str(self.root / "teke/tools/rebuild_ma_from_fst_ir.py"),
                          "--ir-dir", str(ir_dir), "--fst", str(fst), "--out", str(out)])
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0''', "cmd_ma_rebuild")

replace('''    def cmd_ma_compile(self, args):
        if len(args) < 2:
            self.die("用法：tk ma compile <MA目录> <TXT输出目录> [FST文件]")
        ma = self.abs_from_root(args[0])
        out = self.abs_from_root(args[1])
        fst = ""
        ir_dir = self.root / "ir/build/txt_to_ir_v1_all"
        against = ""
        i = 2
        while i < len(args):
            a = args[i]
            if a == "--fst":
                fst = self.abs_from_root(args[i + 1]); i += 2
            elif a == "--ir-dir":
                ir_dir = self.abs_from_root(args[i + 1]); i += 2
            elif a == "--against":
                against = self.abs_from_root(args[i + 1]); i += 2
            else:
                self.die(f"未知参数：{a}")
        self.need_dir(ma); self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [str(self.root / "teke/tools/ma_compile.py"),
                   "--ma", str(ma), "--out", str(out), "--ir-dir", str(ir_dir)]
        if fst:
            self.need_file(fst)
            py_argv += ["--fst", str(fst)]
        if against:
            self.need_dir(against)
            py_argv += ["--against", str(against)]
        self.say("将 MA 文件树编译为 Native TXT")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', '''    def cmd_ma_compile(self, args):
        positionals, _, values = self._parse_args(
            args, value_flags=("--fst", "--ir-dir", "--against"))
        if not positionals:
            self.die("用法：tk ma compile <MA目录> [TXT输出目录] [--fst FST] [--ir-dir IR] [--against Native]")
        ma = self.abs_from_root(positionals[0])
        if len(positionals) >= 2:
            out = self.abs_from_root(positionals[1])
        else:
            out = self.prepare_default_out("tirb_txt")
        fst = self.abs_from_root(values["--fst"]) if "--fst" in values else ""
        ir_dir = self.abs_from_root(values["--ir-dir"]) if "--ir-dir" in values else self.root / "ir/build/txt_to_ir_v1_all"
        against = self.abs_from_root(values["--against"]) if "--against" in values else ""
        self.need_dir(ma); self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [str(self.root / "teke/tools/ma_compile.py"),
                   "--ma", str(ma), "--out", str(out), "--ir-dir", str(ir_dir)]
        if fst:
            self.need_file(fst)
            py_argv += ["--fst", str(fst)]
        if against:
            self.need_dir(against)
            py_argv += ["--against", str(against)]
        self.say("将 MA 文件树编译为 Native TXT")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "compile_report.fst")
        return 0''', "cmd_ma_compile")

p.write_text(text, encoding="utf-8")
print("  -> teke-console.py 已更新")
PYEOF

"${PY_ARR[@]}" -m py_compile teke-console.py && echo "  ok: 语法检查"

echo ""
echo "=========================================="
echo "完成。验证："
echo ""
echo "  # 1. 省略 out：第一次跑，自动创建 build/main/txt_tirb"
echo "  tk ir build-txt vendor/Native --force"
echo "  tk where mainout/txt_tirb"
echo "  ls build/main/txt_tirb/*.tirb | wc -l"
echo ""
echo "  # 2. 再次跑，应自动备份旧目录"
echo "  tk ir build-txt vendor/Native --force"
echo "  ls build/main/ | grep txt_tirb"
echo "  # 预期：txt_tirb 和 txt_tirb.backup-20261227-xxxxxx"
echo ""
echo "  # 3. 显式 out 行为不变"
echo "  tk ir build-txt vendor/Native build/x --force"
echo "=========================================="
