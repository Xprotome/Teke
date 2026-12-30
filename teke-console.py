#!/usr/bin/env python3
"""Teke Console v5 — Python implementation.

逻辑从 teke-console.sh v4.1 迁移。teke-console.sh 现在是薄启动脚本：
探测 Python 后 exec 到本文件。
"""
from __future__ import annotations

import atexit
import contextlib
import io
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

# 强制 stdout/stderr 为 UTF-8（Windows 默认 GBK 会导致中文输出乱码）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

CONSOLE_VERSION = "5.0"
PYTHON_CANDIDATES = [["python"], ["python3"], ["py", "-3"]]

# mainout 下各角色的目录名（slug）
ROLE_DIRS = {
    "mateke": "MAteke",
    "ms_tirb": "ms_tirb",
    "txt_tirb": "txt_tirb",
    "teke_tirb": "teke_tirb",
    "tirb_teke": "tirb_teke",
    "tirb_txt": "tirb_txt",
}

# mainout 的默认值（config 未设置时用）
DEFAULT_MAINOUT = "build/main"


class DieError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.message = message
        self.code = code


class Console:
    def __init__(self, argv=None):
        self.raw_argv = list(argv) if argv is not None else list(sys.argv[1:])
        self.argv = list(self.raw_argv)
        self.root = None
        self.python = None
        self.python_version = "unknown"
        self.print_time = False
        self.verbose = False
        self.trace = False
        self.output_mode = "full"
        self.started_mono = time.monotonic()
        self.exit_code = 0
        self.log_path = None
        self._log_written = False

    # ---- init ----
    def init(self):
        console_dir = Path(__file__).resolve().parent
        root_str = os.environ.get("TEKE_ROOT") or str(console_dir)
        if not Path(root_str).is_dir():
            print(f"[错误] 项目目录不存在：{root_str}", file=sys.stderr)
            sys.exit(2)
        self.root = Path(root_str).resolve()
        os.chdir(self.root)

        sys.path[:0] = [
            str(self.root / "teke/src"),
            str(self.root / "ir/src"),
            str(self.root / "lib/fst"),
            str(self.root / "teke/tools"),
        ]

        self.log_path = self.root / "teke-console.log.fst"
        self._extract_global_flags()
        try:
            from config import get_console_flag
            if not self.trace and get_console_flag(self.root, "trace", False):
                self.trace = True
        except Exception:
            pass
        self.python = self._resolve_python()
        self.python_version = self._probe_version()
        atexit.register(self._write_log)

    def _extract_global_flags(self):
        rest = []
        for a in self.raw_argv:
            if a == "--time":
                self.print_time = True
            elif a == "--verbose":
                self.verbose = True
            elif a == "--trace":
                self.trace = True
            else:
                rest.append(a)
        self.argv = rest

    def _resolve_python(self):
        env = os.environ.get("TEKE_PYTHON")
        if env:
            parts = shlex.split(env)
            extra = os.environ.get("TEKE_PYTHON_ARGS")
            if extra:
                parts += shlex.split(extra)
            if self._is_python3(parts):
                return parts
        try:
            from config import get_config
            cfg = get_config(self.root, "python.executable")
            if cfg:
                parts = shlex.split(cfg)
                if self._is_python3(parts):
                    return parts
        except Exception:
            pass
        for cand in PYTHON_CANDIDATES:
            if self._is_python3(cand):
                return cand
        print("[错误] 未找到可正常启动的 Python 3。请安装 Python 3，或设置 TEKE_PYTHON。", file=sys.stderr)
        sys.exit(2)

    def _is_python3(self, argv):
        try:
            r = subprocess.run(
                list(argv) + ["-c", "import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)"],
                capture_output=True, timeout=5,
            )
            return r.returncode == 0
        except Exception:
            return False

    def _probe_version(self):
        try:
            r = subprocess.run(self.python + ["--version"], capture_output=True, text=True, timeout=5)
            return (r.stdout or r.stderr).strip() or "unknown"
        except Exception:
            return "unknown"

    # ---- 输出 / 错误 ----
    def say(self, msg):
        print(f"\n[执行] {msg}")

    def err(self, msg):
        print(f"[错误] {msg}", file=sys.stderr)

    def die(self, msg, code=2):
        raise DieError(msg, code)

    # ---- 路径 ----
    def abs_from_root(self, p):
        p = Path(p)
        if p.is_absolute():
            return p
        return self.root / p

    def need_dir(self, p):
        if not Path(p).is_dir():
            self.die(f"找不到目录：{p}")

    def need_file(self, p):
        if not Path(p).is_file():
            self.die(f"找不到文件：{p}")

    # ---- py_run ----
    def py_run(self, argv, check=True):
        env = None
        if self.trace:
            wrapper = self.root / "teke-console-trace.py"
            if wrapper.is_file():
                cmd = self.python + [str(wrapper)] + [str(x) for x in argv]
                env = os.environ.copy()
                env["TEKE_ROOT"] = str(self.root)
            else:
                cmd = self.python + [str(x) for x in argv]
        else:
            cmd = self.python + [str(x) for x in argv]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env)
        if proc.returncode != 0 or self.verbose or self.trace:
            if proc.stdout:
                print(proc.stdout, end="")
            if proc.stderr:
                print(proc.stderr, end="", file=sys.stderr)
        if proc.returncode != 0:
            self.exit_code = proc.returncode
            if check:
                sys.exit(proc.returncode)
        return proc.returncode

    # ---- 日志 ----
    def _write_log(self):
        if self._log_written:
            return
        self._log_written = True
        try:
            self._do_write_log()
        except Exception:
            print(f"[警告] Console 日志写入失败：{self.log_path}", file=sys.stderr)

    def _do_write_log(self):
        duration = max(0.0, time.monotonic() - self.started_mono)
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        command = shlex.join(self.argv) if self.argv else "help"
        if self.print_time:
            print(f"[耗时] {duration:.3f} s", file=sys.stderr)
        def q(v):
            return json.dumps(str(v), ensure_ascii=False)
        event = "\n".join([
            "console_event:",
            f"    timestamp = {q(timestamp)}",
            f"    command = {q(command)}",
            f"    arguments_json = {q(json.dumps(self.argv, ensure_ascii=False))}",
            f"    exit_code = {self.exit_code}",
            f"    duration_seconds = {duration:.6f}",
            f"    python = {q(self.python_version)}",
            f"    output_mode = {q(self.output_mode)}",
            "",
        ])
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(event)
            f.flush()

    # ---- FST ----
    def ensure_fstc(self):
        system = sys.platform
        if system.startswith("linux"):
            lib = self.root / "lib/fst/native/linux-x64/libfstc.so"
        elif system in ("win32", "msys", "cygwin"):
            lib = self.root / "lib/fst/native/win-x64/fstc.dll"
        else:
            self.die(f"当前平台暂未提供 FST C/GCC 目标：{system}")
        if not lib.is_file():
            self.die(f"缺少 FST 动态库：{lib}。请运行 bash lib/fst/build.sh。")
        return lib

    # ---- Git ----
    def check_git(self):
        r = subprocess.run(
            ["git", "-C", str(self.root), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
        )
        return r.returncode == 0

    def _git_check(self):
        if not self.check_git():
            self.die(f"项目根目录 {self.root} 中没有 .git。请确认控制台位于真实项目仓库中。")

    # ---- display_report ----
    def display_report(self, report_path, full=False):
        report_path = Path(report_path)
        if not report_path.is_file():
            return
        report_str = str(report_path)
        if len(report_str) > 60:
            self.say("结构化报告：")
            print(f" {report_str}")
        else:
            self.say(f"结构化报告：{report_str}")
        try:
            import fst_api
            data = json.loads(fst_api.json_text(report_path))
        except Exception:
            text = report_path.read_text(encoding="utf-8", errors="replace")
            print(text[:2000])
            return
        if not isinstance(data, dict):
            return
        report = data.get("report", data)

        def s(v):
            return json.dumps(str(v), ensure_ascii=False)

        def dump(obj, indent=0):
            lines = []
            pad = "    " * indent
            scalars, containers = [], []
            for k, v in obj.items():
                if isinstance(v, dict):
                    containers.append((k, v, "dict"))
                elif isinstance(v, list) and v:
                    containers.append((k, v, "list"))
                else:
                    scalars.append((k, v))
            if scalars:
                width = max(len(str(k)) for k, _ in scalars)
                for k, v in scalars:
                    ks = str(k)
                    if v is None:
                        val = "null"
                    elif isinstance(v, bool):
                        val = "true" if v else "false"
                    elif isinstance(v, (int, float)):
                        val = str(v)
                    elif isinstance(v, list) and not v:
                        val = "[]"
                    else:
                        val = s(v)
                    lines.append(f"{pad}{ks:<{width}} = {val}")
            for k, v, kind in containers:
                if kind == "dict":
                    lines.append(f"{pad}{k}:")
                    lines.append(dump(v, indent + 1))
                else:
                    lines.append(f"{pad}{k}:")
                    for item in v:
                        if isinstance(item, dict):
                            lines.append(f"{pad}    item:")
                            lines.append(dump(item, indent + 1))
                        else:
                            lines.append(f"{pad}    {s(item)}")
            return "\n".join(lines)

        if full:
            print(dump(report))
        else:
            keep = ("schema", "tool", "status", "started_at", "finished_at",
                    "duration_ms", "exit_code", "summary")
            filtered = {k: report[k] for k in keep if k in report}
            details = report.get("details")
            if isinstance(details, dict):
                failures = details.get("failures")
                if failures:
                    filtered["failures"] = failures
            print(dump(filtered))
            self._render_against_table(report)

    def _render_against_table(self, report):
        tool = report.get("tool", "")
        details = report.get("details", {})
        if tool != "ma.compile" or not isinstance(details, dict):
            return
        mods_raw = details.get("modules", [])
        if isinstance(mods_raw, list):
            mods = mods_raw
        elif isinstance(mods_raw, dict):
            mods = list(mods_raw.values())
        else:
            mods = []
        if not any(isinstance(m, dict) and "byte_exact" in m for m in mods):
            return
        max_name = max((len(str(m.get("module", ""))) for m in mods), default=20)
        max_name = max(max_name, len("module"))
        header = (f"    {'module':<{max_name}}  {'status':<4}  "
                  f"{'byte':<4}  {'token':<5}  {'semantic':<8}  {'records':>7}")
        sep = (f"    {'-'*max_name}  {'-'*4}  "
               f"{'-'*4}  {'-'*5}  {'-'*8}  {'-'*7}")
        print()
        print("against:")
        print(header)
        print(sep)
        for m in mods:
            name = str(m.get("module", "?"))
            be = m.get("byte_exact")
            te = m.get("token_equal")
            se = m.get("semantic_equal")
            if be is None and te is None and se is None:
                continue
            st = "PASS" if (be and te and se) else "FAIL"
            by = "Y" if be else ("N" if be is not None else "-")
            ty = "Y" if te else ("N" if te is not None else "-")
            sy = "Y" if se else ("N" if se is not None else "-")
            recs = m.get("records", 0)
            print(f"    {name:<{max_name}}  {st:<4}  {by:<4}  {ty:<5}  {sy:<8}  {recs:>7}")

    # ---- usage / map ----
    def usage(self):
        print(USAGE_TEXT)

    def show_map(self):
        print(MAP_TEXT)

    # ---- dispatch ----
    def run(self):
        self.init()
        if not self.argv:
            self.usage()
            return 0
        if self.trace:
            return self._run_with_trace()
        return self.dispatch(self.argv)

    def _run_with_trace(self):
        import cProfile
        import pstats
        prefixes = (
            str(self.root / "teke/src"),
            str(self.root / "ir/src"),
            str(self.root / "lib/fst"),
        )
        prof = cProfile.Profile()
        rc = 0
        prof.enable()
        try:
            result = self.dispatch(self.argv)
            rc = result if isinstance(result, int) else 0
        finally:
            prof.disable()
            try:
                stats = pstats.Stats(prof)
                rows = []
                for (filename, lineno, funcname), (cc, nc, tt, ct, callers) in stats.stats.items():
                    if not filename.startswith(prefixes):
                        continue
                    rows.append((filename, funcname, nc, tt, ct))
                rows.sort(key=lambda x: -x[4])
                print("\n[trace]", file=sys.stderr)
                for filename, funcname, nc, tt, ct in rows[:30]:
                    try:
                        rel = Path(filename).resolve().relative_to(self.root).as_posix()
                    except ValueError:
                        rel = Path(filename).name
                    print(f"    {rel}:{funcname} x {nc} ({ct:.3f}s cum, {tt:.3f}s self)",
                          file=sys.stderr)
                if len(rows) > 30:
                    print(f"    ... total {len(rows)} functions, showing top 30", file=sys.stderr)
            except Exception as e:
                print(f"\n[trace] 输出失败：{e}", file=sys.stderr)
        return rc

    def dispatch(self, args):
        head = args[0]
        groups = {
            "ir": {
                "build": "cmd_ir_build", "build-txt": "cmd_ir_build",
                "build-mspy": "cmd_ir_build_mspy", "build-ms": "cmd_ir_build_mspy",
                "profile-build": "cmd_ir_profile_build",
                "context-build": "cmd_ir_context_build",
                "items-verify": "cmd_ir_items_verify",
                "compare": "cmd_ir_compare",
                "compare-source-txt": "cmd_ir_compare_source_txt",
                "compile": "cmd_ir_compile",
                "tirb-build": "cmd_ir_tirb_build",
                "tirb-roundtrip": "cmd_ir_tirb_roundtrip",
            },
            "ma": {
                "build": "cmd_ma_build", "rebuild": "cmd_ma_rebuild",
                "compile": "cmd_ma_compile", "to-tirb": "cmd_ma_to_tirb",
            },
            "mod": {
                "compose": "cmd_mod_compose", "delta": "cmd_mod_delta",
                "closure": "cmd_mod_closure", "order": "cmd_mod_order",
            },
            "git": {
                "status": "cmd_git_status", "diff": "cmd_git_diff",
                "log": "cmd_git_log", "branch": "cmd_git_branch",
                "new-branch": "cmd_git_new_branch", "switch": "cmd_git_switch",
                "add": "cmd_git_add", "unstage": "cmd_git_unstage",
                "commit": "cmd_git_commit", "checkpoint": "cmd_git_checkpoint",
            },
            "config": {
                "show": "cmd_config_show", "get": "cmd_config_get",
                "set": "cmd_config_set", "unset": "cmd_config_unset",
                "init": "cmd_config_init", "path": "cmd_config_path",
            },
        }
        if head in groups and len(args) >= 2:
            sub = args[1]
            rest = args[2:]
            if sub in groups[head]:
                return getattr(self, groups[head][sub])(rest)
            self.die(f"未知 {head} 子命令：{sub}")

        flat = {
            "help": self.cmd_help, "-h": self.cmd_help, "--help": self.cmd_help,
            "where": self.cmd_where, "change": self.cmd_change,
            "fst": self.cmd_fst, "report": self.cmd_report, "map": self.cmd_map,
            "status": self.cmd_status, "doctor": self.cmd_doctor, "test": self.cmd_test,
            "ir-build": self.cmd_ir_build, "ir-build-mspy": self.cmd_ir_build_mspy,
            "ir-profile-build": self.cmd_ir_profile_build,
            "ir-items-verify": self.cmd_ir_items_verify,
            "ir-context-build": self.cmd_ir_context_build,
            "ir-compare": self.cmd_ir_compare,
            "ir-compare-source-txt": self.cmd_ir_compare_source_txt,
            "ir-tirb-build": self.cmd_ir_tirb_build,
            "ir-tirb-roundtrip": self.cmd_ir_tirb_roundtrip,
            "ir-compile": self.cmd_ir_compile,
            "ma-build": self.cmd_ma_build, "ma-to-tirb": self.cmd_ma_to_tirb,
            "ma-rebuild": self.cmd_ma_rebuild, "ma-compile": self.cmd_ma_compile,
            "compose": self.cmd_mod_compose, "delta": self.cmd_mod_delta,
            "closure": self.cmd_mod_closure, "mod-order": self.cmd_mod_order,
            "pack": self.cmd_pack, "pack-code": self.cmd_pack_code,
            "zstd": self.cmd_zstd, "archive": self.cmd_archive,
            "git-status": self.cmd_git_status, "git-diff": self.cmd_git_diff,
            "git-log": self.cmd_git_log, "git-branch": self.cmd_git_branch,
            "git-new-branch": self.cmd_git_new_branch,
            "git-switch": self.cmd_git_switch, "git-add": self.cmd_git_add,
            "git-unstage": self.cmd_git_unstage, "git-commit": self.cmd_git_commit,
            "git-checkpoint": self.cmd_git_checkpoint,
            "config-show": self.cmd_config_show, "config-get": self.cmd_config_get,
            "config-set": self.cmd_config_set, "config-unset": self.cmd_config_unset,
            "config-init": self.cmd_config_init, "config-path": self.cmd_config_path,
        }
        if head in flat:
            return flat[head](args[1:])
        self.usage()
        self.die(f"未知命令：{head}")

    # ---- 简单命令 ----
    def cmd_help(self, args):
        self.usage()
        return 0

    def cmd_map(self, args):
        self.show_map()
        return 0

    def cmd_status(self, args):
        self.say(f"项目根目录： {self.root}")
        for p in ("teke", "ir", "ma_reference/warband_native", "ma_reference",
                  "vendor", "mods", "build"):
            exists = (self.root / p).exists()
            print(f"  {p:<30} {'存在' if exists else '缺失'}")
        if self.check_git():
            subprocess.run(["git", "status", "--short", "--branch"])
        else:
            print(f"Git 状态：当前项目尚未初始化 ({self.root})")
        return 0

    def cmd_doctor(self, args):
        self.say("项目目录检查")
        for p in ("teke/src", "teke/tools", "teke/tests", "ir/src", "ir/schemas/v1"):
            exists = (self.root / p).is_dir()
            print(f"{'存在' if exists else '缺失'}  {p}")
        if (self.root / "ma_reference/warband_native").is_dir():
            print("存在  ma_reference/warband_native")
        else:
            print("可选输入缺失  ma_reference/warband_native（MA tree 测试/工作流不可用；Native TXT/TIRB 主链路不依赖它）")
        self.say("Python 环境")
        print(self.python_version)
        try:
            import importlib.util
            for name in ("pytest", "fastjsonschema"):
                spec = importlib.util.find_spec(name)
                print(("可用  " if spec else "缺少  ") + name)
        except Exception:
            pass
        self.say("MSpy 构建依赖")
        if (self.root / "ir/build/operation_profile_v0.4.json.gz").is_file():
            print("可用  ir/build/operation_profile_v0.4.json.gz")
        elif (self.root / "teke/catalogue/operation_profile_v0.4.json.gz").is_file():
            print("可用  teke/catalogue/operation_profile_v0.4.json.gz（权威 profile 回退路径）")
        else:
            print("缺失  operation_profile_v0.4.json.gz（ir/build 与 teke/catalogue 均未找到）")
        if (self.root / "ir/build/native_target_context_v1.json").is_file():
            print("可用  ir/build/native_target_context_v1.json")
        elif (self.root / "vendor/Native/variables.txt").is_file():
            print("待生成  native_target_context_v1.json（可运行 tk ir context-build vendor/Native）")
        else:
            print("缺失  Native target context，且未找到 vendor/Native/variables.txt")
        self.say("Git 状态")
        if self.check_git():
            subprocess.run(["git", "status", "--short", "--branch"])
        else:
            print(f"项目根目录 {self.root} 中没有 Git 仓库。请确认这是实际项目目录；确认无误后再考虑执行 git init。")
        return 0

    def cmd_fst(self, args):
        if len(args) < 1:
            self.die("用法：tk fst <build|check|json|dump|from-json> ...")
        cmd = args[0]
        rest = args[1:]
        if cmd == "build":
            build_sh = self.root / "lib/fst/build.sh"
            if not build_sh.is_file():
                self.die(f"找不到 FST GCC 构建脚本：{build_sh}")
            self.say("使用 GCC 构建 FST C Native 库")
            env = os.environ.copy()
            env["TEKE_PYTHON"] = " ".join(self.python)
            rc = subprocess.run(["bash", str(build_sh)], env=env).returncode
            if rc != 0:
                self.exit_code = rc
                sys.exit(rc)
        elif cmd in ("check", "json", "dump", "from-json"):
            self.ensure_fstc()
            cli = self.root / "lib/fst/fst_cli.py"
            rc = self.py_run([str(cli), cmd] + rest)
            if rc != 0:
                sys.exit(rc)
        else:
            self.die(f"未知 FST 子命令：{cmd}")
        return 0

    def cmd_report(self, args):
        full = False
        path = None
        for a in args:
            if a == "--full":
                full = True
            elif path is None:
                path = a
        if path is None:
            self.die("用法：tk report [--full] <report.fst>")
        report_path = self.abs_from_root(path)
        self.need_file(report_path)
        self.display_report(report_path, full=full)
        return 0

    # ---- mainout / 参数解析 helpers ----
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

    # ---- where / change ----
    def _resolve_mainout(self):
        from config import get_config
        raw = get_config(self.root, "mainout") or DEFAULT_MAINOUT
        p = Path(raw)
        return p if p.is_absolute() else (self.root / p)

    def _resolve_warband(self):
        from config import get_config
        raw = get_config(self.root, "warband") or ""
        if not raw:
            return None
        p = Path(raw)
        return p if p.is_absolute() else (self.root / p)

    def cmd_where(self, args):
        from config import get_config
        if not args:
            self.die("用法：tk where <mainout|warband|mainout/<role>>")
        target = args[0]
        if target == "mainout":
            print(self._resolve_mainout())
            return 0
        if target == "warband":
            wb = self._resolve_warband()
            if wb is None:
                print("(未设置 warband；用 tk change warband <path> 设置)")
            else:
                print(wb)
                if not wb.is_dir():
                    print(f"[警告] warband 路径不存在：{wb}", file=sys.stderr)
            return 0
        if target.startswith("mainout/"):
            role = target[len("mainout/"):]
            if role not in ROLE_DIRS:
                self.die(f"未知 mainout 角色：{role}（可用：{', '.join(ROLE_DIRS)}）")
            print(self._resolve_mainout() / ROLE_DIRS[role])
            return 0
        self.die(f"未知 where 目标：{target}（可用：mainout、warband、mainout/<role>）")

    def cmd_change(self, args):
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
        return 0

    # ---- config ----
    def cmd_config_show(self, args):
        self.say("当前 Teke 配置")
        from config import load_config
        cfg = load_config(self.root)
        if not cfg:
            print("(无配置项；teke.config.fst 缺失、为空，或 FST 库不可用)")
        else:
            for k in sorted(cfg):
                print(f"  {k} = {cfg[k]!r}")
        return 0

    def cmd_config_get(self, args):
        if len(args) < 1:
            self.die("用法：tk config get <key>")
        from config import get_config
        v = get_config(self.root, args[0])
        if v is None:
            print(f"(未设置: {args[0]})")
        else:
            print(v)
        return 0

    def cmd_config_set(self, args):
        if len(args) < 2:
            self.die("用法：tk config set <key> <value>")
        from config import set_config
        set_config(self.root, args[0], args[1])
        print(f"OK: {args[0]} = {args[1]}")
        return 0

    def cmd_config_unset(self, args):
        if len(args) < 1:
            self.die("用法：tk config unset <key>")
        from config import unset_config
        unset_config(self.root, args[0])
        print(f"OK: 已删除 {args[0]}")
        return 0

    def cmd_config_init(self, args):
        from config import init_config
        p = init_config(self.root)
        print(f"OK: {p}")
        return 0

    def cmd_config_path(self, args):
        print(self.root / "teke.config.fst")
        return 0

    # ---- test ----
    def cmd_test(self, args):
        self.say("正在运行 IR 与 Teke 测试")
        if (self.root / "vendor/Native").is_dir() and \
           not (self.root / "ir/build/txt_to_ir_v1_all/scripts.tirb").is_file():
            self.say("默认 TIRB 测试夹具不存在，先从 vendor/Native 构建")
            self.cmd_ir_build(["vendor/Native", "ir/build/txt_to_ir_v1_all"])
        if (self.root / "vendor/NVsource").is_dir() and \
           not (self.root / "ir/build/ms_to_ir_v1_all/scripts.tirb").is_file():
            self.say("默认 MSpy TIRB 测试夹具不存在，先从 vendor/NVsource 构建")
            self.cmd_ir_build_mspy(["vendor/NVsource", "ir/build/ms_to_ir_v1_all", "--force"])
        # MS -> Native compiler tests and Items verification both consume the
        # frozen Native global-variable slot table.
        if (self.root / "vendor/Native").is_dir() and \
           not (self.root / "ir/build/native_target_context_v1.json").is_file():
            if (self.root / "vendor/Native/variables.txt").is_file():
                self.cmd_ir_context_build(["vendor/Native"])
            else:
                self.die("测试需要 ir/build/native_target_context_v1.json；且 vendor/Native/variables.txt 不存在，无法自动构建。")
        if (self.root / "vendor/Native").is_dir() and \
           (self.root / "vendor/NVsource").is_dir() and \
           not (self.root / "ir/build/ms_to_ir_v1_normalized/items.ir.json").is_file():
            self.cmd_ir_items_verify([])

        pythonpath = ":".join([
            str(self.root / "teke/src"), str(self.root / "ir/src"),
            str(self.root / "lib/fst"), str(self.root / "teke/tools"),
        ])
        existing = os.environ.get("PYTHONPATH")
        if existing:
            pythonpath += ":" + existing
        os.environ["PYTHONPATH"] = pythonpath

        run_all = False
        run_extended = False
        args = list(args)
        if args and args[0] == "--run-slow":
            os.environ["TEKE_RUN_SLOW_TESTS"] = "1"
            run_all = True
            args = args[1:]
        elif args and args[0] == "--all":
            run_all = True
            args = args[1:]
        elif args and args[0] == "--extended":
            run_extended = True
            args = args[1:]

        if args:
            return self.py_run(["-m", "pytest"] + args)
        if run_all:
            test_files = []
            for sub in ("ir/tests", "teke/tests"):
                d = self.root / sub
                if d.is_dir():
                    test_files.extend(sorted(d.glob("test_*.py")))
            total = len(test_files)
            for i, tf in enumerate(test_files, 1):
                rel = tf.relative_to(self.root).as_posix()
                self.say(f"[{i}/{total}] {rel}")
                rc = self.py_run(["-m", "pytest", "-q", str(tf)], check=False)
                if rc != 0:
                    self.die(f"测试文件失败：{rel}", code=rc)
            return 0

        group_a = [
            self.root / "ir/tests/test_ir_v1_schema_contract.py",
            self.root / "ir/tests/test_ir_v1_to_native_txt.py",
            self.root / "ir/tests/test_items_mesh_whitespace_normalization.py",
            self.root / "ir/tests/test_ms_ir_to_native_txt.py",
            self.root / "ir/tests/test_txt_to_ir_v1_strict.py",
            self.root / "teke/tests/test_ir_bridge.py",
        ]
        group_b1 = [
            self.root / "teke/tests/test_items_ir_bridge.py",
            self.root / "teke/tests/test_items_profile.py",
            self.root / "teke/tests/test_items_surface.py",
        ]
        group_b2 = [
            self.root / "teke/tests/test_ma_fst.py",
            self.root / "teke/tests/test_operand_profile.py",
            self.root / "teke/tests/test_target_architecture.py",
        ]
        self.say("Smoke group A/3: schema、IR 编译器、严格 TXT reader、Teke bridge")
        rc = self.py_run(["-m", "pytest", "-q"] + [str(p) for p in group_a], check=False)
        if rc != 0:
            self.die("Smoke group A failed", code=rc)
        self.say("Smoke group B1/3: Items bridge 与 Items surface")
        rc = self.py_run(["-m", "pytest", "-q"] + [str(p) for p in group_b1], check=False)
        if rc != 0:
            self.die("Smoke group B1 failed", code=rc)
        if run_extended:
            self.say("Extended group: MA FST、Operand、Closure/Delta 基础回归")
            rc = self.py_run(["-m", "pytest", "-q"] + [str(p) for p in group_b2], check=False)
            if rc != 0:
                self.die("Extended smoke group failed", code=rc)
        return 0

    # ---- IR ----
    def cmd_ir_build(self, args):
        positionals, bools, _ = self._parse_args(args, bool_flags=("--force",))
        if positionals:
            src = self.abs_from_root(positionals[0])
        else:
            from config import get_native_path
            src = get_native_path(self.root)
            self.say(f"使用默认 Native 目录：{src}")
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
        return 0

    def _ir_build_impl(self, src, out, force):
        buf = io.StringIO()
        rc = 0
        try:
            with contextlib.redirect_stdout(buf):
                self._ir_build_impl_inner(src, out, force)
        except SystemExit as e:
            if isinstance(e.code, int):
                rc = e.code
            elif e.code is None:
                rc = 0
            else:
                print(e.code, file=buf)
                rc = 1
        except Exception:
            traceback.print_exc(file=buf)
            rc = 1
        if rc != 0 or self.verbose:
            sys.stdout.write(buf.getvalue())
        return rc

    def _build_abc(self, ir_dir):
        """在 IR 目录生成 abc.tirb（如果 build_abc.py 存在）。失败不阻断主流程。"""
        tool = self.root / "teke/tools/build_abc.py"
        if not tool.is_file():
            return
        try:
            rc = self.py_run(
                [str(tool), "--ir-dir", str(ir_dir), "--out-dir", str(ir_dir)],
                check=False,
            )
            if rc != 0:
                print(f"[警告] ABC 生成失败（rc={rc}），但主流程已成功", file=sys.stderr)
        except Exception as e:
            print(f"[警告] ABC 生成异常：{e}", file=sys.stderr)

    def _ir_build_impl_inner(self, src, out, force):
        import json as _json
        import tempfile as _tempfile
        import time as _time
        root = self.root
        src_p, out_p = Path(src), Path(out)
        from report import write_report
        from ir_v1.txt_to_ir import txt_to_ir, resolve_compiled_index_names
        registry = _json.loads((root / "ir/schemas/v1/module_registry.json").read_text(encoding="utf-8"))
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(_tempfile.mkdtemp(prefix=out_p.name + ".tmp-", dir=out_p.parent))
        rows, failures = [], []
        start = _time.time()
        try:
            for entry in registry["modules"]:
                module = entry["module_id"]
                try:
                    doc = txt_to_ir(src_p, module)
                    target = tmp / (module + ".ir.json")
                    target.write_text(_json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n",
                                      encoding="utf-8")
                    rows.append({"module_id": module, "records": len(doc["records"]), "file": target.name})
                    print("成功", module, len(doc["records"]), "条记录", flush=True)
                except SystemExit as exc:
                    detail = exc.code if exc.code is not None else "无退出信息"
                    failures.append({"module_id": module, "error": f"SystemExit: {detail}"})
                    print("失败", module, failures[-1]["error"], flush=True)
                except Exception as exc:
                    failures.append({"module_id": module, "error": f"{type(exc).__name__}: {exc}"})
                    print("失败", module, failures[-1]["error"], flush=True)
            from ir_bridge import save_ir_document
            json_compat = tmp / "json_compat"
            json_compat.mkdir()
            # refname 回填
            _name_table = {}
            for _row in rows:
                _module = _row["module_id"]
                _path = tmp / (_module + ".ir.json")
                _doc = _json.loads(_path.read_text(encoding="utf-8"))
                _names = [None] * len(_doc["records"])
                for _pos, _rec in enumerate(_doc["records"]):
                    _ident = _rec.get("identity") or _rec.get("semantic", {}).get("id") or {}
                    _n = _ident.get("name")
                    _bi = _ident.get("build_index")
                    _idx = _bi if isinstance(_bi, int) else _pos
                    if 0 <= _idx < len(_names) and _n:
                        _names[_idx] = _n
                _name_table[_module] = _names
            def _resolver(namespace):
                return _name_table.get(namespace, [])
            for _row in rows:
                _module = _row["module_id"]
                _path = tmp / (_module + ".ir.json")
                _doc = _json.loads(_path.read_text(encoding="utf-8"))
                resolve_compiled_index_names(_doc["records"], _resolver)
                _path.write_text(_json.dumps(_doc, ensure_ascii=False, separators=(",", ":")) + "\n",
                                 encoding="utf-8")
            for row in rows:
                module = row["module_id"]
                json_path = tmp / (module + ".ir.json")
                document = _json.loads(json_path.read_text(encoding="utf-8"))
                tirb_path = tmp / (module + ".tirb")
                save_ir_document(document, tirb_path, project_root=root, tirb_backend="auto")
                json_path.rename(json_compat / json_path.name)
                row["json_compat"] = "json_compat/" + json_path.name
                row["tirb_file"] = tirb_path.name
                row["tirb_bytes"] = tirb_path.stat().st_size
            elapsed = _time.time() - start
            summary = {
                "modules_total": len(registry["modules"]),
                "modules_success": len(rows),
                "modules_failed": len(failures),
                "tirb_modules": len(rows),
                "records_total": sum(x["records"] for x in rows),
                "elapsed_seconds": round(elapsed, 3),
            }
            write_report(
                tmp / "run_report.fst", "ir.build-txt",
                "failed" if failures or len(rows) != len(registry["modules"]) else "success",
                duration_ms=int(elapsed * 1000),
                input={"source_dir": str(src_p)},
                output={"directory": str(out_p)},
                summary=summary,
                details={"modules": rows, "failures": failures},
                exit_code=1 if failures or len(rows) != len(registry["modules"]) else 0,
            )
            if failures or len(rows) != len(registry["modules"]):
                raise SystemExit(f"IR 重建未完成：成功 {len(rows)}/{len(registry['modules'])} 个模块。部分结果保留在：{tmp}")
            if out_p.exists():
                if force != "--force":
                    raise SystemExit(f"输出目录已存在： {out_p}")
                backup = out_p.with_name(out_p.name + ".backup-" + _time.strftime("%Y%m%d-%H%M%S"))
                out_p.rename(backup)
                print("旧输出已备份至：", backup)
            tmp.rename(out_p)
            # 27 模块 tirb 已就位 → 生成 abc.tirb
            try:
                from teke.tools.build_abc import build_abc as _build_abc_fn
                _build_abc_fn(root, out_p, out_p)
            except Exception as e:
                print(f"[警告] ABC 生成失败：{e}", flush=True)
            print(_json.dumps(summary, ensure_ascii=False, indent=2))
        except BaseException:
            if tmp.exists():
                print("部分构建结果保留在：", tmp)
            raise

    def cmd_ir_build_mspy(self, args):
        positionals, bools, _ = self._parse_args(args, bool_flags=("--force",))
        if positionals:
            src = self.abs_from_root(positionals[0])
        else:
            from config import get_nvsource_path
            src = get_nvsource_path(self.root)
            self.say(f"使用默认 NVsource 目录：{src}")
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
        self._build_abc(out)
        self.display_report(out / "mspy_build_report.fst")
        return 0

    def cmd_ir_profile_build(self, args):
        self.say("根据现有 Operation Catalogue 与 NVsource header_operations.py 构建 opcode profile")
        rc = self.py_run([str(self.root / "ir/tools/build_operation_profile.py")] + args)
        if rc != 0:
            sys.exit(rc)
        return 0

    def cmd_ir_items_verify(self, args):
        # Keep the command safe when invoked directly, not only through `tk test`.
        if not (self.root / "ir/build/native_target_context_v1.json").is_file():
            if (self.root / "vendor/Native/variables.txt").is_file():
                self.say("Native target context 不存在，先从 vendor/Native/variables.txt 构建")
                self.cmd_ir_context_build(["vendor/Native"])
            else:
                self.die("缺少 ir/build/native_target_context_v1.json，且 vendor/Native/variables.txt 不存在。请先运行 tk ir context-build <Native目录>。")
        self.say("重建 Items MS/TXT 归一化验收切片")
        rc = self.py_run([str(self.root / "ir/tools/verify_items_native_ms_txt.py")])
        if rc != 0:
            sys.exit(rc)
        return 0

    def cmd_ir_context_build(self, args):
        if len(args) < 1:
            self.die("用法：tk ir context-build <Native目录> [--out 文件]")
        src = self.abs_from_root(args[0])
        rest = args[1:]
        self.need_dir(src)
        self.say("从 Native variables.txt 建立全局变量槽位上下文")
        rc = self.py_run([str(self.root / "ir/tools/build_native_target_context.py"), str(src)] + rest)
        if rc != 0:
            sys.exit(rc)
        return 0

    def cmd_ir_compare(self, args):
        if len(args) < 2:
            self.die("用法：tk ir compare <IR目录A> <IR目录B> [--out 报告.json]")
        left = self.abs_from_root(args[0])
        right = self.abs_from_root(args[1])
        rest = args[2:]
        self.need_dir(left)
        self.need_dir(right)
        self.say("比较两份 Canonical IR 的记录身份与语义")
        cmp_out = None
        for i, a in enumerate(rest):
            if a == "--out" and i + 1 < len(rest):
                cmp_out = self.abs_from_root(rest[i + 1])
                break
        rc = self.py_run(
            [str(self.root / "teke/tools/compare_ir_dirs.py"), str(left), str(right)] + rest,
            check=False,
        )
        if cmp_out and Path(cmp_out).is_file():
            self._render_compare_json(cmp_out)
        if rc != 0:
            self.exit_code = rc
            sys.exit(rc)
        return 0

    def _render_compare_json(self, cmp_out):
        data = json.loads(Path(cmp_out).read_text(encoding="utf-8"))
        def s(v):
            return json.dumps(str(v), ensure_ascii=False)
        def dump_full(obj, indent=0):
            lines = []
            pad = "    " * indent
            for k, v in obj.items():
                if isinstance(v, dict):
                    lines.append(f"{pad}{k}:")
                    if v:
                        lines.append(dump_full(v, indent + 1))
                elif isinstance(v, list):
                    if not v:
                        lines.append(f"{pad}{k}: []")
                    else:
                        lines.append(f"{pad}{k}:")
                        for item in v:
                            if isinstance(item, dict):
                                lines.append(dump_full(item, indent + 1))
                            else:
                                lines.append(f"{pad}    {s(item)}")
                elif isinstance(v, bool):
                    lines.append(f"{pad}{k}={'true' if v else 'false'}")
                elif isinstance(v, (int, float)):
                    lines.append(f"{pad}{k}={v}")
                elif v is None:
                    lines.append(f"{pad}{k}=null")
                else:
                    lines.append(f"{pad}{k}={s(v)}")
            return "\n".join(lines)
        if self.verbose:
            print(dump_full(data))
            return
        summary = data.get("summary", {})
        print("compare:")
        print(f"    left={s(data.get('left'))}")
        print(f"    right={s(data.get('right'))}")
        print("    summary:")
        for k in ("modules", "equal_modules", "different_modules", "added", "removed", "changed"):
            if k in summary:
                print(f"        {k}={summary[k]}")
        print("    modules:")
        for m in data.get("modules", []):
            name = m.get("module", "?")
            status = m.get("status", "?")
            if status == "PASS":
                print(f"        {name}: PASS ({m.get('left_records', 0)} records)")
            else:
                n_added = len(m.get("added", []))
                n_removed = len(m.get("removed", []))
                n_changed = len(m.get("changed", []))
                print(f"        {name}: {status} "
                      f"(left={m.get('left_records', 0)}, right={m.get('right_records', 0)}, "
                      f"added={n_added}, removed={n_removed}, changed={n_changed})")

    def cmd_ir_compare_source_txt(self, args):
        if len(args) < 3:
            self.die("用法：tk ir compare-source-txt <MS IR目录> <TXT IR目录> <输出目录> [--sidecar-dir Native目录]")
        source_ir = self.abs_from_root(args[0])
        txt_ir = self.abs_from_root(args[1])
        out = self.abs_from_root(args[2])
        rest = args[3:]
        self.need_dir(source_ir)
        self.need_dir(txt_ir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [str(source_ir), str(txt_ir), str(out)]
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--sidecar-dir" and i + 1 < len(rest):
                py_argv += ["--sidecar-dir", str(self.abs_from_root(rest[i + 1]))]
                i += 2
            elif a == "--only" and i + 1 < len(rest):
                py_argv += ["--only", rest[i + 1]]
                i += 2
            else:
                self.die(f"未知参数：{a}")
        self.say("将 MS-origin IR 归一化编译为 TXT，再与 TXT-origin IR 比较")
        rc = self.py_run([str(self.root / "teke/tools/compare_source_txt_ir.py")] + py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0

    def cmd_ir_tirb_build(self, args):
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
        return 0

    def cmd_ir_tirb_roundtrip(self, args):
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
        return 0

    def cmd_ir_compile(self, args):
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
        return 0

    def _ir_compile_impl(self, ir_dir, out, force, sidecar):
        buf = io.StringIO()
        rc = 0
        try:
            with contextlib.redirect_stdout(buf):
                self._ir_compile_impl_inner(ir_dir, out, force, sidecar)
        except SystemExit as e:
            if isinstance(e.code, int):
                rc = e.code
            elif e.code is None:
                rc = 0
            else:
                print(e.code, file=buf)
                rc = 1
        except Exception:
            traceback.print_exc(file=buf)
            rc = 1
        if rc != 0 or self.verbose:
            sys.stdout.write(buf.getvalue())
        return rc

    def _ir_compile_impl_inner(self, ir_dir, out, force, sidecar):
        import json as _json
        import time as _time
        import shutil as _shutil
        root = self.root
        ir_p, out_p, sidecar_p = Path(ir_dir), Path(out), Path(sidecar)
        from ir_v1.ir_to_txt import compile_directory
        from report import write_report
        registry = _json.loads((root / "ir/schemas/v1/module_registry.json").read_text(encoding="utf-8"))
        missing = [entry["module_id"] for entry in registry["modules"]
                   if not (ir_p / (entry["module_id"] + ".tirb")).is_file()
                   and not (ir_p / (entry["module_id"] + ".ir.json")).is_file()]
        if missing:
            raise SystemExit("IR 目录不完整，缺少模块文件：" + ", ".join(missing))
        if out_p.exists() and force != "--force":
            raise SystemExit(f"输出目录已存在： {out_p}")
        if out_p.exists():
            backup = out_p.with_name(out_p.name + ".backup-" + _time.strftime("%Y%m%d-%H%M%S"))
            out_p.rename(backup)
            print("旧输出已备份至：", backup)
        out_p.mkdir(parents=True, exist_ok=True)
        started = _time.time()
        report = compile_directory(ir_p, out_p)
        sidecars = ("dialog_states.txt", "variables.txt", "quick_strings.txt",
                    "variable_uses.txt", "tag_uses.txt",
                    "main.bmp", "map.txt")
        sidecar_rows = []
        if sidecar_p.is_dir():
            for name in sidecars:
                source = sidecar_p / name
                if source.is_file():
                    _shutil.copy2(source, out_p / name)
                    sidecar_rows.append({"file": name, "bytes": source.stat().st_size, "source": str(source)})
        # game_variables.txt：teke 拥有权威副本（外部手改输入）
        gv_teke = root / "teke/catalogue/game_variables.txt"
        if gv_teke.is_file():
            _shutil.copy2(gv_teke, out_p / "game_variables.txt")
            sidecar_rows.append({
                "file": "game_variables.txt",
                "bytes": gv_teke.stat().st_size,
                "source": str(gv_teke),
                "note": "teke-owned (external input, not compiler-generated)",
            })
        else:
            # 回退：从 sidecar_dir 复制
            gv_fallback = sidecar_p / "game_variables.txt"
            if gv_fallback.is_file():
                _shutil.copy2(gv_fallback, out_p / "game_variables.txt")
                sidecar_rows.append({
                    "file": "game_variables.txt",
                    "bytes": gv_fallback.stat().st_size,
                    "source": str(gv_fallback),
                    "note": "fallback from sidecar_dir",
                })
        report["sidecars"] = sidecar_rows
        summary = {k: report.get(k) for k in ("total_modules", "compiled", "failed", "backend_counts")}
        summary["sidecars_copied"] = len(sidecar_rows)
        write_report(
            out_p / "compile_report.fst", "ir.compile",
            "failed" if report.get("failed", 0) else "success",
            duration_ms=int((_time.time() - started) * 1000),
            input={"ir_dir": str(ir_p)},
            output={"txt_dir": str(out_p)},
            summary=summary,
            details=report,
            exit_code=1 if report.get("failed", 0) else 0,
        )
        print("构建摘要：")
        print(_json.dumps(summary, ensure_ascii=False, indent=2))
        if report.get("failed", 0):
            raise SystemExit(1)

    # ---- MA ----
    def cmd_ma_build(self, args):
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
        return 0

    def cmd_ma_to_tirb(self, args):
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
        return 0

    def cmd_ma_rebuild(self, args):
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
        return 0

    def cmd_ma_compile(self, args):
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
        return 0

    # ---- Mod ----
    def cmd_mod_compose(self, args):
        self.say("调用 Mod 组合器（不修改基底目录）")
        rc = self.py_run([str(self.root / "teke/tools/modcompact.py")] + args)
        if rc != 0:
            sys.exit(rc)
        mod_report_out = "build/modcompact"
        for i, a in enumerate(args):
            if a == "--out" and i + 1 < len(args):
                mod_report_out = args[i + 1]
                break
        self.display_report(self.abs_from_root(mod_report_out) / "run_report.fst")
        return 0

    def cmd_mod_delta(self, args):
        if len(args) < 4:
            self.die("用法：tk mod delta <基底IR> <目标IR> <ModID> <输出目录> [目标TXT目录]")
        left = self.abs_from_root(args[0]); right = self.abs_from_root(args[1])
        mod_id = args[2]; out = self.abs_from_root(args[3])
        self.need_dir(left); self.need_dir(right)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [str(self.root / "teke/tools/build_mods.py"), "delta",
                   "--left", str(left), "--right", str(right),
                   "--id", mod_id, "--out", str(out)]
        if len(args) >= 5:
            src = self.abs_from_root(args[4])
            self.need_dir(src)
            py_argv += ["--right-source", str(src)]
        self.say("生成 Delta Mod")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0

    def cmd_mod_closure(self, args):
        if len(args) < 4:
            self.die("用法：tk mod closure <IR目录> <模块:记录名> <ModID> <输出目录> [TXT目录]")
        ir_dir = self.abs_from_root(args[0]); target = args[1]
        mod_id = args[2]; out = self.abs_from_root(args[3])
        self.need_dir(ir_dir)
        if out.exists():
            self.die(f"输出目录已存在：{out}")
        py_argv = [str(self.root / "teke/tools/build_mods.py"), "closure",
                   "--ir-dir", str(ir_dir), "--target", target,
                   "--id", mod_id, "--out", str(out)]
        if len(args) >= 5:
            src = self.abs_from_root(args[4])
            self.need_dir(src)
            py_argv += ["--source-dir", str(src)]
        self.say("生成 Closure Mod")
        rc = self.py_run(py_argv)
        if rc != 0:
            sys.exit(rc)
        self.display_report(out / "run_report.fst")
        return 0

    def cmd_mod_order(self, args):
        mods = args[0] if args else "mods"
        mods_path = self.abs_from_root(mods)
        self.need_dir(mods_path)
        self.say("检查 Mod 应用顺序")
        rc = self.py_run([str(self.root / "teke/tools/mod_order.py"), str(mods_path)])
        if rc != 0:
            sys.exit(rc)
        self.display_report(self.root / "build/reports/mod-order.fst")
        return 0

    # ---- zstd ----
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
        items = [p for p in r.stdout.split(b"\0") if p]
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

    # ---- pack ----
    def cmd_pack(self, args):
        if len(args) < 2:
            self.die("用法：tk pack <输出.zip> <路径> [路径...]")
        zip_path = self.abs_from_root(args[0])
        items = args[1:]
        self.say("打包指定项目路径")
        files = []
        for item in items:
            p = Path(item)
            if not p.is_absolute():
                p = self.root / p
            if not p.exists():
                self.die(f"找不到路径： {p}")
            if p.is_file():
                try:
                    arc = p.relative_to(self.root)
                except ValueError:
                    arc = Path(p.name)
                files.append((p, arc))
            else:
                for f in p.rglob("*"):
                    if f.is_file() and not any(x in f.parts for x in (".git", "__pycache__", ".pytest_cache")):
                        try:
                            arc = f.relative_to(self.root)
                        except ValueError:
                            arc = Path(p.name) / f.relative_to(p)
                        files.append((f, arc))
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        seen = set()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f, arc in sorted(files, key=lambda x: str(x[1])):
                if str(arc) not in seen:
                    z.write(f, arcname=str(arc))
                    seen.add(str(arc))
        print(f"已生成压缩包：{zip_path}；文件数：{len(seen)}；大小：{zip_path.stat().st_size:,} 字节")
        return 0

    def cmd_pack_code(self, args):
        if len(args) != 1:
            self.die("用法：tk pack-code <输出.zip>")
        zip_path = self.abs_from_root(args[0])
        self.say("打包 Teke 源码基线（不包含 vendor/build 产物）")
        include = [
            "teke/src", "teke/tools", "teke/tests", "teke/docs",
            "teke/catalogue", "teke/layouts", "ir/src", "ir/tools",
            "ir/tests", "ir/schemas", "ir/docs",
            "ma_reference/warband_native",
            "operator_map.csv", ".gitignore",
            "PATCH_README.md", "PATCH_MANIFEST.json",
            "teke-console.sh", "teke-console.py",
            "tk-install.sh", "PROJECT_CONSOLE_GUIDE.md",
        ]
        files = []
        for rel in include:
            p = self.root / rel
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files += [f for f in p.rglob("*") if f.is_file()]
        files = [f for f in files
                 if not any(x in f.parts for x in (".git", "__pycache__", ".pytest_cache"))
                 and f.suffix not in (".pyc",)]
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(files):
                z.write(f, f.relative_to(self.root))
        print(f"已生成压缩包：{zip_path}；文件数：{len(files)}；大小：{zip_path.stat().st_size:,} 字节")
        return 0

    # ---- git ----
    def cmd_git_status(self, args):
        self._git_check()
        subprocess.run(["git", "status", "--short", "--branch"])
        return 0

    def cmd_git_diff(self, args):
        self._git_check()
        subprocess.run(["git", "diff"] + args)
        return 0

    def cmd_git_log(self, args):
        self._git_check()
        n = args[0] if args else "10"
        subprocess.run(["git", "log", "--oneline", "--decorate", "-n", n])
        return 0

    def cmd_git_branch(self, args):
        self._git_check()
        subprocess.run(["git", "branch", "-vv"])
        return 0

    def cmd_git_new_branch(self, args):
        self._git_check()
        if len(args) < 1:
            self.die("用法：tk git new-branch <名称>")
        subprocess.run(["git", "switch", "-c", args[0]])
        return 0

    def cmd_git_switch(self, args):
        self._git_check()
        if len(args) < 1:
            self.die("用法：tk git switch <名称>")
        subprocess.run(["git", "switch", args[0]])
        return 0

    def cmd_git_add(self, args):
        self._git_check()
        if args:
            subprocess.run(["git", "add", "--"] + args)
        else:
            print("即将暂存全部改动（新增、修改和删除）。请先检查下面的列表：")
            subprocess.run(["git", "status", "--short"])
            answer = input("确定暂存全部改动？请输入 yes：")
            if answer != "yes":
                self.die("操作已取消")
            subprocess.run(["git", "add", "-A"])
        subprocess.run(["git", "status", "--short"])
        return 0

    def cmd_git_unstage(self, args):
        self._git_check()
        if not args:
            self.die("用法：tk git unstage <路径...>")
        subprocess.run(["git", "restore", "--staged", "--"] + args)
        subprocess.run(["git", "status", "--short"])
        return 0

    def cmd_git_commit(self, args):
        self._git_check()
        if len(args) < 1:
            self.die('用法： git-commit "MESSAGE"')
        subprocess.run(["git", "diff", "--cached", "--stat"])
        subprocess.run(["git", "commit", "-m", args[0]])
        return 0

    def cmd_git_checkpoint(self, args):
        self._git_check()
        if len(args) < 1:
            self.die('用法： git-checkpoint "MESSAGE"')
        subprocess.run(["git", "status", "--short"])
        answer = input("确定暂存列表中的全部改动并准备提交？请输入 yes：")
        if answer != "yes":
            self.die("操作已取消")
        subprocess.run(["git", "add", "-A"])
        rc = subprocess.run(["git", "diff", "--cached", "--check"]).returncode
        if rc != 0:
            self.die(f"git diff --check 失败", code=rc)
        subprocess.run(["git", "diff", "--cached", "--stat"])
        answer = input("确定提交这些已暂存的改动？请输入 yes：")
        if answer != "yes":
            print("改动已暂存，但尚未提交。")
            return 0
        subprocess.run(["git", "commit", "-m", args[0]])
        return 0


USAGE_TEXT = """
Teke 项目控制台 v5

用法：
  tk <命令> [参数...]

全局标志（可放在命令前任意位置）：
  --time                          显示命令耗时（stderr）
  --verbose                       显示底层工具的原始输出
  --trace                         cProfile 追踪项目内函数调用（stderr）

常用命令：
  tk help                         显示帮助
  tk doctor                       检查项目目录、Python 环境和 Git 状态
  tk map                          查看项目功能分区与文件归属
  tk status                       查看项目目录和 Git 状态
  tk test                         运行 IR 与 Teke 测试
  tk fst <build|check|json|dump|from-json> ...  使用 GCC 构建或调用 FST C 动态库
  tk report [--full] <report.fst> 由 Console 解析并展示结构化报告

IR：
  tk ir build <TXT目录> <IR输出目录> [--force]
  tk ir build-txt <TXT目录> <IR输出目录> [--force]
  tk ir build-mspy <NVsource目录> <IR输出目录> [--force]
  tk ir profile-build [--out 文件]
  tk ir context-build <Native目录> [--out 文件]
  tk ir items-verify
  tk ir compare <IR目录A> <IR目录B> [--out 报告.json]
  tk ir compare-source-txt <MS IR目录> <TXT IR目录> <输出目录> [--sidecar-dir Native目录]
  tk ir tirb-build <IR目录> <TIRB输出目录> [--backend auto|python]
  tk ir tirb-roundtrip <TIRB目录> <输出目录> [--backend auto|python]
  tk ir compile <IR目录> <TXT输出目录> [--force] [--sidecar-dir 目录]

MA：
  tk ma build <MA压缩包.zip> <IR目录> <MA输出目录>
  tk ma rebuild <IR目录> <FST文件> <MA输出目录>
  tk ma compile <MA目录> <TXT输出目录> [--fst FST文件] [--ir-dir IR目录] [--against Native目录]
  tk ma to-tirb <MA目录> <TIRB输出目录> [--fst FST] [--ir-dir IR] [--only mods]

Mod：
  tk mod compose [modcompact.py 参数...]
  tk mod delta <基底IR> <目标IR> <ModID> <输出目录> [目标TXT目录]
  tk mod closure <IR目录> <模块:记录名> <ModID> <输出目录> [TXT目录]
  tk mod order [Mods目录]

打包：
  tk pack <输出.zip> <路径> [路径...]
  tk pack-code <输出.zip>

zstd / 归档：
  tk zstd compress <in> [out] [--level N]    zstd 压缩（省略 out 时输出 <in>.zst）
  tk zstd decompress <in> [out]              zstd 解压（省略 out 时去掉 .zst）
  tk zstd check <in>                         验证完整性并显示压缩率
  tk zstd info <in>                          显示帧大小与 zstd 版本
  tk archive [out.tar.zst] [--roots a,b] [--include-ignored] [--include-git]
                                              按 gitignore 收集项目文件并打为 tar.zst

配置：
  tk config show / get <key> / set <key> <value> / unset <key> / init / path

路径查询：
  tk where mainout               查看主输出目录（默认 <root>/build/main）
  tk where mainout/<role>        查看某角色子目录（role: mateke, ms_tirb, txt_tirb, teke_tirb, tirb_teke, tirb_txt）
  tk where warband               查看骑砍目录
  tk change mainout <path>       设置主输出目录
  tk change warband <path>       设置骑砍目录

Git 状态：
  tk git status / diff / log [数量] / branch / new-branch <名称> / switch <名称>
  tk git add [路径...] / unstage <路径...> / commit "说明" / checkpoint "说明"

旧命令形式仍兼容，例如：ir-build、ma-build、git-status。
"""

MAP_TEXT = """
TEKE 项目功能地图（文件职责归属）

[Canonical IR / 翻译]
  ir/src/ir_v1/             TXT / MSpy <-> Canonical IR 实现与结构契约
  ir/schemas/               IR module registry + JSON schemas
  ir/tools/                 批量构建、校验、编译与往返验证工具
  ir/tests/                 IR parser/compiler tests

[Teke 语言与编写层]
  teke/src/lang/            lexer/parser/runtime language machinery
  teke/src/translate/       Teke <-> IR translation
  teke/src/surface/         operation map, syntax sugar, lowering and registry
  teke/src/module_ir/       module-specific record codecs and semantic surfaces
  teke/catalogue/           generated operand/symbol catalogues (derived data)
  teke/layouts/             MA/FST layout inputs

[MA：文件布局与记录路由]
  teke/src/ma/              MA/FST model and builder
  teke/tools/build_ma_tree.py
  teke/tools/rebuild_ma_from_fst_ir.py
  teke/tools/ma_compile.py
  ma_reference/warband_native/  Native MA 基底树

[Mod 分析与组合]
  teke/src/closure/         dependency graph and closure queries
  teke/src/delta/            IR diff and delta planning/apply
  teke/tools/build_mods.py  delta/closure Mod-pack generation
  teke/tools/modcompact.py  Mod composition
  mods/                     Mod inputs

[二进制格式与原生加速]
  teke/src/tirb/             TIRB format, reader/writer
  lib/fst/                   FST C parser (C11 + GCC)

[外部基线与输入数据]
  vendor/                    Native TXT、NVsource、DRsource 等
  ma_reference/              MA 参考数据根目录

[生成物与可重建输出]
  ir/build/                  generated Canonical IR and TIRB
  build/                     composition, compile, benchmark and report outputs
"""


def main():
    console = Console()
    try:
        rc = console.run()
        if isinstance(rc, int) and rc != 0:
            console.exit_code = rc
            sys.exit(rc)
        sys.exit(0)
    except DieError as e:
        console.err(e.message)
        console.exit_code = e.code
        sys.exit(e.code)
    except KeyboardInterrupt:
        console.exit_code = 130
        sys.exit(130)
    except SystemExit:
        raise
    except Exception:
        console.exit_code = 1
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
