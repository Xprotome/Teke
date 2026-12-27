#!/usr/bin/env bash
# Teke 项目控制台 v4.1 - 单文件 Bash 工作流入口。
# 兼容 Linux Bash、Git Bash / MSYS2；所有项目命令由本文件统一路由。
set -Eeuo pipefail

CONSOLE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="${TEKE_ROOT:-$CONSOLE_DIR}"
if [[ ! -d "$ROOT" ]]; then
  printf '[错误] 项目目录不存在：%s\n' "$ROOT" >&2
  exit 2
fi
ROOT="$(cd -- "$ROOT" && pwd -P)"
cd "$ROOT"

# 保存用户实际输入的命令，必须在后续路由改写参数之前执行。
# --time 支持：在路由改写前摘掉，设置环境变量让 EXIT trap 打印耗时
if [[ "${1:-}" == "--time" ]]; then
  export TEKE_PRINT_TIME=1
  shift
  CONSOLE_ORIGINAL_ARGS=("$@")
fi
CONSOLE_ORIGINAL_ARGS=("$@")
CONSOLE_OUTPUT_MODE="full"

# 处理全局标志 --verbose：不影响日志记录的原始命令
if [[ "${1:-}" == "--verbose" ]]; then
  export TEKE_VERBOSE=1
  shift
  CONSOLE_ORIGINAL_ARGS=("$@")
fi

# === TEKE_PYTHON_CFG_OVERRIDE ===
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

if [[ -n "${TEKE_PYTHON:-}" ]]; then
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
fi

say() { printf '\n[执行] %s\n' "$*"; }

# py_run: 捕获子进程 stdout/stderr，成功时静默（除非 --verbose），失败时原样输出。
py_run() {
  local tmp_out tmp_err rc=0
  tmp_out="$(mktemp)"
  tmp_err="$(mktemp)"
  "${PY[@]}" "$@" >"$tmp_out" 2>"$tmp_err" || rc=$?
  if [[ $rc -ne 0 || "${TEKE_VERBOSE:-0}" == "1" ]]; then
    cat "$tmp_out"
    if [[ -s "$tmp_err" ]]; then cat "$tmp_err" >&2; fi
  fi
  rm -f "$tmp_out" "$tmp_err"
  return $rc
}

# Console v4.1 lifecycle logger.
# Keep the original argv before any command-group routing rewrites "$@".
CONSOLE_LOG="$ROOT/teke-console.log.fst"
CONSOLE_PYTHON_VERSION="$("${PY[@]}" --version 2>&1 || printf 'unknown')"
CONSOLE_STARTED_MONO="$("${PY[@]}" -c 'import time; print(time.monotonic())' 2>/dev/null || true)"

_console_err_trap() {
  local rc=$?
  local failed_command="${BASH_COMMAND:-unknown}"
  printf '[错误] 命令执行失败（退出码 %s）。\n[错误] 失败命令：%s\n' "$rc" "$failed_command" >&2
  return "$rc"
}

_console_write_event() {
  local rc=$?
  # Prevent recursive EXIT handling. Logging is best-effort and must never
  # replace the command's actual exit status.
  trap - EXIT
  trap - ERR

  if ! "${PY[@]}" - \
    "$CONSOLE_LOG" \
    "$rc" \
    "$CONSOLE_STARTED_MONO" \
    "$CONSOLE_PYTHON_VERSION" \
    "$CONSOLE_OUTPUT_MODE" \
    "${CONSOLE_ORIGINAL_ARGS[@]}" <<'PY'
import json
import os
import shlex
import sys
import time
from datetime import datetime
from pathlib import Path

log_path = Path(sys.argv[1])
exit_code = int(sys.argv[2])
started = sys.argv[3]
python_version = sys.argv[4]
output_mode = sys.argv[5]
args = sys.argv[6:]

try:
    duration = max(0.0, time.monotonic() - float(started))
except (TypeError, ValueError):
    duration = 0.0

timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
command = shlex.join(args) if args else "help"

def fst_string(value):
    return json.dumps(str(value), ensure_ascii=False)

if os.environ.get("TEKE_PRINT_TIME") == "1":
    print(f"[耗时] {duration:.3f} s", file=sys.stderr)

event = "\n".join((
    "console_event:",
    f"    timestamp = {fst_string(timestamp)}",
    f"    command = {fst_string(command)}",
    f"    arguments_json = {fst_string(json.dumps(args, ensure_ascii=False))}",
    f"    exit_code = {exit_code}",
    f"    duration_seconds = {duration:.6f}",
    f"    python = {fst_string(python_version)}",
    f"    output_mode = {fst_string(output_mode)}",
    "",
))

log_path.parent.mkdir(parents=True, exist_ok=True)
with log_path.open("a", encoding="utf-8", newline="\n") as stream:
    stream.write(event)
    stream.flush()
PY
  then
    printf '[警告] Console 日志写入失败：%s\n' "$CONSOLE_LOG" >&2
  fi

  exit "$rc"
}

trap '_console_err_trap' ERR
trap '_console_write_event' EXIT

die() { echo "[错误] $*" >&2; exit 2; }
need_file() { [[ -f "$1" ]] || die "找不到文件：$1"; }
need_dir() { [[ -d "$1" ]] || die "找不到目录：$1"; }
abs_from_root() { case "$1" in /*) printf '%s\n' "$1";; *) printf '%s/%s\n' "$ROOT" "$1";; esac; }

usage() {
cat <<'HELP'
Teke 项目控制台 v4

用法：
  tk <命令> [参数...]

常用命令：
  tk help                         显示帮助
  tk doctor                       检查项目目录、Python 环境和 Git 状态
  tk map                          查看项目功能分区与文件归属
  tk status                       查看项目目录和 Git 状态
  tk test                         运行 IR 与 Teke 测试
  tk fst <build|check|json|dump|from-json> ...  使用 GCC 构建或调用 FST C 动态库
  tk report <report.fst>           由 Console 解析并展示结构化报告

IR：
  tk ir build <TXT目录> <IR输出目录> [--force]
                                  从 Native TXT 重建 27 个 Canonical IR 模块（兼容旧写法）
  tk ir build-txt <TXT目录> <IR输出目录> [--force]
                                  同上，明确指定 TXT 输入来源
  tk ir build-mspy <NVsource目录> <IR输出目录> [--force]
                                  从 NVsource Python 数据模块重建 27 个 MS-origin IR 模块（TIRB 主存储，DRsource 暂未接入）
  tk ir profile-build [--out 文件]
                                  从现有操作符 Catalogue 构建并交叉核对 opcode profile（默认写入 ir/build）
  tk ir context-build <Native目录> [--out 文件]
                                  从 Native variables.txt 冻结全局变量槽位上下文
  tk ir items-verify
                                  重建 Items 的 MS/TXT 归一化验收切片
  tk ir compare <IR目录A> <IR目录B> [--out 报告.json]
                                  按模块、记录身份和语义字段比较两份 Canonical IR
  tk ir compare-source-txt <MS IR目录> <TXT IR目录> <输出目录> [--sidecar-dir Native目录]
                                  将 MS IR 编译为 TXT 后重解析，与 TXT-origin IR 对齐比较
  tk ir tirb-build <IR目录> <TIRB输出目录> [--backend auto|python]
                                  将 Canonical IR 持久化为 TIRB，并执行无损回读验证
  tk ir tirb-roundtrip <TIRB目录> <输出目录> [--backend auto|python]
                                  执行 TIRB -> Teke -> TIRB 语义往返
  tk ir compile <IR目录> <TXT输出目录> [--force] [--sidecar-dir 目录]
                                  优先读取 TIRB（无 TIRB 时兼容 JSON IR），编译 Native TXT

MA：
  tk ma build <MA压缩包.zip> <IR目录> <MA输出目录>
                                  重建 MA 文件树和 module_architecture.fst
  tk ma rebuild <IR目录> <FST文件> <MA输出目录>
                                  使用现有 FST v3 重新生成 MA 文件树
  tk ma compile <MA目录> <TXT输出目录> [--fst FST文件] [--ir-dir IR目录] [--against Native目录]
                                  将 MA 文件树编译为 Native TXT；显式指定 IR 资源索引目录

Mod：
  tk mod compose [modcompact.py 参数...]
                                  调用 Mod 组合器
  tk mod delta <基底IR> <目标IR> <ModID> <输出目录> [目标TXT目录]
                                  生成 Delta Mod
  tk mod closure <IR目录> <模块:记录名> <ModID> <输出目录> [TXT目录]
                                  生成依赖闭包 Mod
  tk mod order [Mods目录]
                                  检查 Mod 顺序与依赖关系

打包：
  tk pack <输出.zip> <路径> [路径...]
                                  将指定文件/目录打包
  tk pack-code <输出.zip>        打包源码、文档和测试（排除 vendor/build）

Git 状态：
  tk git status                   查看工作区状态
  tk git diff [--cached]          查看文件差异/暂存区差异
  tk git log [数量]                查看最近提交
  tk git branch                   查看分支
  tk git new-branch <名称>         创建并切换分支
  tk git switch <名称>             切换分支
  tk git add [路径...]             暂存指定路径；不指定路径时会二次确认后暂存全部
  tk git unstage <路径...>         从暂存区移出文件，不会丢弃编辑内容
  tk git commit "说明"             提交已暂存的改动
  tk git checkpoint "说明"         暂存全部改动、检查并在确认后提交

旧命令形式仍兼容，例如：ir-build、ma-build、git-status。

示例：
  tk doctor
  tk ir build-txt vendor/Native build/ir/native_txt_1_171
  tk ir build-mspy vendor/NVsource build/ir/native_mspy_1_171
  tk ir compile build/ir/native_txt_1_171 build/txt/native_txt_1_171
  tk ma compile ma_reference/warband_native build/txt/from_ma ma_reference/warband_native/module_architecture.fst
  tk mod compose --base-ir ir/build/txt_to_ir_v1_all --base-tree ma_reference/warband_native --mods-dir mods --ids mod_a,mod_b --out build/compose_test --compile
  tk mod delta ir/build/txt_to_ir_v1_all build/ir/dr mod_dr_delta build/mods/dr_delta
  tk mod closure ir/build/txt_to_ir_v1_all scripts:script_game_start mod_game_start build/mods/game_start

安全说明：
  - 默认拒绝覆盖已有输出；仅部分命令支持 --force。
  - 路径可使用相对项目根目录的路径或绝对路径。
  - 控制台不提供 git reset --hard、git clean -fd 等高风险命令。
  - 外部工具的原始错误仍会保留，便于定位真正原因。
  - Console 生命周期日志采用追加写入；日志失败不会改变命令退出码。
  - FST C 库由 lib/fst/build.sh 使用 GCC 构建，不调用 CMD、PowerShell 或 C#。
HELP
}

show_map() {
cat <<'MAP'
TEKE 项目功能地图（文件职责归属）

[Canonical IR / 翻译]
  ir/src/ir_v1/             TXT / MSpy <-> Canonical IR 实现与结构契约
  ir/schemas/               IR module registry + JSON schemas
  ir/tools/                 批量构建、校验、编译与往返验证工具
  ir/tests/                 IR parser/compiler tests
  ir/docs/                  IR design, coverage and acceptance records

[Teke 语言与编写层]
  teke/src/lang/            lexer/parser/runtime language machinery
  teke/src/translate/       Teke <-> IR translation
  teke/src/surface/         operation map, syntax sugar, lowering and registry
  teke/src/module_ir/       module-specific record codecs and semantic surfaces
  teke/catalogue/           generated operand/symbol catalogues (derived data)
  teke/layouts/             MA/FST layout inputs
  operator_map.csv          source table for operation/surface mapping

[MA：文件布局与记录路由]
  teke/src/ma/              MA/FST model and builder
  teke/tools/build_ma_tree.py
  teke/tools/rebuild_ma_from_fst_ir.py
  teke/tools/ma_compile.py
  ma_reference/warband_native/  Native MA 基底树（项目约定的 MA tree 位置）
  ma_reference/                  MA 参考数据根目录；基底默认只读

[Mod 分析与组合]
  teke/src/closure/         dependency graph and closure queries
  teke/src/delta/            IR diff and delta planning/apply
  teke/tools/build_mods.py  delta/closure Mod-pack generation
  teke/tools/modcompact.py  Mod composition, IR/TIRB output and optional TXT compile
  mods/                     Mod inputs; manifest.json controls Mod behavior

[二进制格式与原生加速]
  teke/src/tirb/             TIRB format, reader/writer and C backend
  teke/src/composer_core.c  C record merge/reindex core
  teke/tools/build_*         C build helpers (including MSYS2 variants)

[外部基线与输入数据]
  vendor/                    Native TXT、NVsource、DRsource 等外部输入与源码基线
  MBW-source.zip             original project baseline archive (if 存在)
  *_source.zip / mods.zip    imported external source packages

[生成物与可重建输出]
  ir/build/                  generated Canonical IR and TIRB
  build/                     composition, compile, benchmark and report outputs
  .pytest_cache/, __pycache__/ disposable test/runtime caches

基本原则：
  - 源码主要位于 teke/src、teke/tools、ir/src、ir/schemas、tests 和 docs。
  - MA 基底树固定从 ma_reference/warband_native 读取；不要在项目根目录另建 MAteketree。
  - ma_reference 和 vendor 是输入/基线，不要随意原地修改。
  - build/ 和 ir/build/ 是可重建产物，不要把它们当作源数据的唯一副本。
MAP
}

check_git() { git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; }

# v2 命令分组：tk ir build -> ir-build；tk git status -> git-status。
if [[ "${1:-}" == "ir" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in
    build|build-txt) set -- ir-build "$@";;
    build-mspy|build-ms) set -- ir-build-mspy "$@";;
    profile-build) set -- ir-profile-build "$@";;
    context-build) set -- ir-context-build "$@";;
    items-verify) set -- ir-items-verify "$@";;
    compare) set -- ir-compare "$@";;
    compare-source-txt) set -- ir-compare-source-txt "$@";;
    compile) set -- ir-compile "$@";;
    tirb-build) set -- ir-tirb-build "$@";;
    tirb-roundtrip) set -- ir-tirb-roundtrip "$@";;
    *) die "未知 IR 子命令：$sub（可用：build、build-txt、build-mspy、profile-build、context-build、items-verify、compare、compare-source-txt、compile、tirb-build、tirb-roundtrip）";;
  esac
elif [[ "${1:-}" == "ma" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in build) set -- ma-build "$@";; rebuild) set -- ma-rebuild "$@";; compile) set -- ma-compile "$@";; to-tirb) set -- ma-to-tirb "$@";; *) die "未知 MA 子命令：$sub（可用：build、rebuild、compile、to-tirb）";; esac
elif [[ "${1:-}" == "mod" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in compose) set -- compose "$@";; delta) set -- delta "$@";; closure) set -- closure "$@";; order) set -- mod-order "$@";; *) die "未知 Mod 子命令：$sub（可用：compose、delta、closure、order）";; esac
elif [[ "${1:-}" == "git" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in
    status) set -- git-status "$@";; diff) set -- git-diff "$@";; log) set -- git-log "$@";; branch) set -- git-branch "$@";;
    new-branch) set -- git-new-branch "$@";; switch) set -- git-switch "$@";; add) set -- git-add "$@";; unstage) set -- git-unstage "$@";;
    commit) set -- git-commit "$@";; checkpoint) set -- git-checkpoint "$@";;
    *) die "未知 Git 状态 子命令：$sub（可用：status、diff、log、branch、new-branch、switch、add、unstage、commit、checkpoint）";;
  esac
fi

ensure_fstc() {
  local lib
  case "$(uname -s)" in
    Linux*) lib="$ROOT/lib/fst/native/linux-x64/libfstc.so" ;;
    MINGW*|MSYS*|CYGWIN*) lib="$ROOT/lib/fst/native/win-x64/fstc.dll" ;;
    *) die "当前平台暂未提供 FST C/GCC 目标：$(uname -s)" ;;
  esac
  [[ -f "$lib" ]] || die "缺少 FST 动态库：$lib。请运行 bash lib/fst/build.sh。"
  printf '%s\n' "$lib"
}

display_report() {
  local report="$1"
  [[ -f "$report" ]] || return 0
  if [[ ${#report} -gt 60 ]]; then
    say "结构化报告："
    printf ' %s\n' "$report"
  else
    say "结构化报告：$report"
  fi
  "${PY[@]}" - "$ROOT" "$report" "${TEKE_REPORT_FULL:-0}" <<'PY'
import sys, json
from pathlib import Path

root = Path(sys.argv[1])
report_path = Path(sys.argv[2])
full = sys.argv[3] == "1"

sys.path.insert(0, str(root / "lib" / "fst"))
try:
    import fst_api
    data = json.loads(fst_api.json_text(report_path))
except Exception:
    text = report_path.read_text(encoding="utf-8", errors="replace")
    print(text[:2000])
    sys.exit(0)

if not isinstance(data, dict):
    sys.exit(0)

report = data.get("report", data)

def s(v):
    return json.dumps(str(v), ensure_ascii=False)

# === ALIGNED_DUMP_V1 ===
def dump(obj, indent=0):
    lines = []
    pad = "    " * indent
    scalar_items = []
    container_items = []
    for k, v in obj.items():
        if isinstance(v, dict):
            container_items.append((k, v, "dict"))
        elif isinstance(v, list) and v:
            container_items.append((k, v, "list"))
        else:
            scalar_items.append((k, v))
    if scalar_items:
        width = max(len(str(k)) for k, _ in scalar_items)
        for k, v in scalar_items:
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
    for k, v, kind in container_items:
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
    if "details" in report and isinstance(report["details"], dict):
        failures = report["details"].get("failures")
        if failures:
            filtered["failures"] = failures
    print(dump(filtered))
    # === AGAINST_TABLE_RENDERER ===
    # ma.compile 带 --against 时，per-module 对比结果对齐表格显示
    tool = report.get("tool", "")
    details = report.get("details", {})
    if tool == "ma.compile" and isinstance(details, dict):
        mods_raw = details.get("modules", [])
        # === AGAINST_TABLE_DICT_FIX ===
        # write_report 把 list 序列化为 dict（key 为 entry_000001 等），两种都要支持
        if isinstance(mods_raw, list):
            mods = mods_raw
        elif isinstance(mods_raw, dict):
            mods = list(mods_raw.values())
        else:
            mods = []
        if any(isinstance(m, dict) and "byte_exact" in m for m in mods):
            max_name = max((len(str(m.get("module", ""))) for m in mods), default=20)
            max_name = max(max_name, len("module"))
            header = (
                f"    {'module':<{max_name}}  {'status':<4}  "
                f"{'byte':<4}  {'token':<5}  {'semantic':<8}  {'records':>7}"
            )
            sep = (
                f"    {'-'*max_name}  {'-'*4}  "
                f"{'-'*4}  {'-'*5}  {'-'*8}  {'-'*7}"
            )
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
                print(
                    f"    {name:<{max_name}}  {st:<4}  "
                    f"{by:<4}  {ty:<5}  {sy:<8}  {recs:>7}"
                )
PY
}

# === tk config 子命令预路由（由 fix_config_v2.sh 注入）===
if [[ "${1:-}" == "config" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in
    show|get|set|unset|init|path) set -- "config-$sub" "$@";;
    *) die "未知 config 子命令：$sub（可用：show、get、set、unset、init、path）";;
  esac
fi

case "${1:-help}" in
  help|-h|--help) usage ;;
  fst)
    [[ $# -ge 2 ]] || die "用法：tk fst <build|check|json|dump|from-json> ..."
    cmd="$2"; shift 2
    case "$cmd" in
      build)
        [[ -f "$ROOT/lib/fst/build.sh" ]] || die "找不到 FST GCC 构建脚本：$ROOT/lib/fst/build.sh"
        say "使用 GCC 构建 FST C Native 库"
        TEKE_PYTHON="${PY[*]}" bash "$ROOT/lib/fst/build.sh"
        ;;
      check|json|dump|from-json)
        ensure_fstc >/dev/null
        "${PY[@]}" "$ROOT/lib/fst/fst_cli.py" "$cmd" "$@"
        ;;
      *) die "未知 FST 子命令：$cmd";;
    esac
    ;;
  report)
    _full=""; _path=""
    for _arg in "$@"; do
        case "$_arg" in
            --full) _full="1" ;;
            report) ;;
            *) _path="$_arg" ;;
        esac
    done
    [[ -n "$_path" ]] || die "用法：tk report [--full] <report.fst>"
    REPORT="$(abs_from_root "$_path")"; need_file "$REPORT"
    TEKE_REPORT_FULL="${_full:-}" display_report "$REPORT"
    ;;

  map) show_map ;;
  status)
    say "项目根目录： $ROOT"
    for p in teke ir ma_reference/warband_native ma_reference vendor mods build; do [[ -e "$p" ]] && printf '  %-30s 存在\n' "$p" || printf '  %-30s 缺失\n' "$p"; done
    if check_git; then git status --short --branch; else echo "Git 状态：当前项目尚未初始化 ($ROOT)"; fi
    ;;
  doctor)
    say "项目目录检查"
    for p in teke/src teke/tools teke/tests ir/src ir/schemas/v1; do
      [[ -d "$p" ]] && echo "存在  $p" || echo "缺失  $p"
    done
    if [[ -d ma_reference/warband_native ]]; then
      echo "存在  ma_reference/warband_native"
    else
      echo "可选输入缺失  ma_reference/warband_native（MA tree 测试/工作流不可用；Native TXT/TIRB 主链路不依赖它）"
    fi
    say "Python 环境"
    "${PY[@]}" --version
    "${PY[@]}" - <<'PY'
import importlib.util
for name in ("pytest", "fastjsonschema"):
    print(("可用  " if importlib.util.find_spec(name) else "缺少  ") + name)
PY
    say "MSpy 构建依赖"
    if [[ -f ir/build/operation_profile_v0.4.json.gz ]]; then
      echo "可用  ir/build/operation_profile_v0.4.json.gz"
    elif [[ -f teke/catalogue/operation_profile_v0.4.json.gz ]]; then
      echo "可用  teke/catalogue/operation_profile_v0.4.json.gz（权威 profile 回退路径）"
    else
      echo "缺失  operation_profile_v0.4.json.gz（ir/build 与 teke/catalogue 均未找到）"
    fi
    if [[ -f ir/build/native_target_context_v1.json ]]; then
      echo "可用  ir/build/native_target_context_v1.json"
    elif [[ -f vendor/Native/variables.txt ]]; then
      echo "待生成  native_target_context_v1.json（可运行 tk ir context-build vendor/Native）"
    else
      echo "缺失  Native target context，且未找到 vendor/Native/variables.txt"
    fi
    say "Git 状态"
    if check_git; then git status --short --branch; else echo "项目根目录 $ROOT 中没有 Git 仓库。请确认这是实际项目目录；确认无误后再考虑执行 git init。"; fi
    ;;
  test)
    say "正在运行 IR 与 Teke 测试"
    shift
    if [[ -d "$ROOT/vendor/Native" && ! -f "$ROOT/ir/build/txt_to_ir_v1_all/scripts.tirb" ]]; then
      say "默认 TIRB 测试夹具不存在，先从 vendor/Native 构建"
      bash "$ROOT/teke-console.sh" ir build-txt vendor/Native ir/build/txt_to_ir_v1_all
    fi
    if [[ -d "$ROOT/vendor/NVsource" && ! -f "$ROOT/ir/build/ms_to_ir_v1_all/scripts.tirb" ]]; then
      say "默认 MSpy TIRB 测试夹具不存在，先从 vendor/NVsource 构建"
      bash "$ROOT/teke-console.sh" ir build-mspy vendor/NVsource ir/build/ms_to_ir_v1_all --force
    fi
    # MS -> Native compiler tests and Items verification both consume the
    # frozen Native global-variable slot table. Ensure it exists regardless
    # of whether a previous Items acceptance artifact happens to be present.
    if [[ -d "$ROOT/vendor/Native" && ! -f "$ROOT/ir/build/native_target_context_v1.json" ]]; then
      if [[ -f "$ROOT/vendor/Native/variables.txt" ]]; then
        bash "$ROOT/teke-console.sh" ir context-build vendor/Native
      else
        die "测试需要 ir/build/native_target_context_v1.json；且 vendor/Native/variables.txt 不存在，无法自动构建。"
      fi
    fi
    if [[ -d "$ROOT/vendor/Native" && -d "$ROOT/vendor/NVsource" && ! -f "$ROOT/ir/build/ms_to_ir_v1_normalized/items.ir.json" ]]; then
      bash "$ROOT/teke-console.sh" ir items-verify
    fi
    export PYTHONPATH="$ROOT/teke/src:$ROOT/ir/src:$ROOT/lib/fst:$ROOT/teke/tools${PYTHONPATH:+:$PYTHONPATH}"
    RUN_ALL=0; RUN_EXTENDED=0
    if [[ "${1:-}" == "--run-slow" ]]; then export TEKE_RUN_SLOW_TESTS=1; RUN_ALL=1; shift
    elif [[ "${1:-}" == "--all" ]]; then RUN_ALL=1; shift
    elif [[ "${1:-}" == "--extended" ]]; then RUN_EXTENDED=1; shift
    fi
    if [[ $# -gt 0 ]]; then
      "${PY[@]}" -m pytest "$@"
    elif [[ "$RUN_ALL" == "1" ]]; then
      mapfile -t TEST_FILES < <(find "$ROOT/ir/tests" "$ROOT/teke/tests" -maxdepth 1 -type f -name 'test_*.py' | sort)
      index=0; total=${#TEST_FILES[@]}
      for test_file in "${TEST_FILES[@]}"; do
        index=$((index + 1))
        say "[$index/$total] ${test_file#$ROOT/}"
        "${PY[@]}" -m pytest -q "$test_file" || die "测试文件失败：${test_file#$ROOT/}"
      done
    else
      SMOKE_GROUP_A=(
        "$ROOT/ir/tests/test_ir_v1_schema_contract.py"
        "$ROOT/ir/tests/test_ir_v1_to_native_txt.py"
        "$ROOT/ir/tests/test_items_mesh_whitespace_normalization.py"
        "$ROOT/ir/tests/test_ms_ir_to_native_txt.py"
        "$ROOT/ir/tests/test_txt_to_ir_v1_strict.py"
        "$ROOT/teke/tests/test_ir_bridge.py"
      )
      SMOKE_GROUP_B1=(
        "$ROOT/teke/tests/test_items_ir_bridge.py"
        "$ROOT/teke/tests/test_items_profile.py"
        "$ROOT/teke/tests/test_items_surface.py"
      )
      SMOKE_GROUP_B2=(
        "$ROOT/teke/tests/test_ma_fst.py"
        "$ROOT/teke/tests/test_operand_profile.py"
        "$ROOT/teke/tests/test_target_architecture.py"
      )
      say "Smoke group A/3: schema、IR 编译器、严格 TXT reader、Teke bridge"
      "${PY[@]}" -m pytest -q "${SMOKE_GROUP_A[@]}" || die "Smoke group A failed"
      say "Smoke group B1/3: Items bridge 与 Items surface"
      "${PY[@]}" -m pytest -q "${SMOKE_GROUP_B1[@]}" || die "Smoke group B1 failed"
      if [[ "$RUN_EXTENDED" == "1" ]]; then
        say "Extended group: MA FST、Operand、Closure/Delta 基础回归"
        "${PY[@]}" -m pytest -q "${SMOKE_GROUP_B2[@]}" || die "Extended smoke group failed"
      fi
    fi
    ;;
  ir-build)
    [[ $# -ge 3 ]] || die "用法：tk ir build <TXT目录> <IR输出目录> [--force]"
    SRC="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; FORCE="${4:-}"
    need_dir "$SRC"
    [[ ! -e "$OUT" || "$FORCE" == "--force" ]] || die "输出目录已存在：$OUT（如确认替换，请添加 --force）"
    say "从 $SRC 重建 Canonical IR"
    py_run - "$ROOT" "$SRC" "$OUT" "$FORCE" <<'PY'
import json, os, shutil, sys, tempfile, time
from pathlib import Path
root, src, out, force = map(str, sys.argv[1:])
root, src, out = Path(root), Path(src), Path(out)
sys.path[:0] = [str(root/'teke'/'src'), str(root/'ir'/'src'), str(root/'lib'/'fst')]
from report import write_report
from ir_v1.txt_to_ir import txt_to_ir, resolve_compiled_index_names
registry = json.loads((root/'ir'/'schemas'/'v1'/'module_registry.json').read_text(encoding='utf-8'))
out.parent.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix=out.name+'.tmp-', dir=out.parent))
rows, failures = [], []
start = time.time()
try:
    for entry in registry['modules']:
        module = entry['module_id']
        try:
            doc = txt_to_ir(src, module)
            target = tmp/(module+'.ir.json')
            target.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
            rows.append({'module_id':module, 'records':len(doc['records']), 'file':target.name})
            print('成功', module, len(doc['records']), '条记录', flush=True)
        except SystemExit as exc:
            detail = exc.code if exc.code is not None else '无退出信息'
            failures.append({'module_id':module, 'error':f'SystemExit: {detail}'})
            print('失败', module, failures[-1]['error'], flush=True)
        except Exception as exc:
            failures.append({'module_id':module, 'error':f'{type(exc).__name__}: {exc}'})
            print('失败', module, failures[-1]['error'], flush=True)
    # TIRB is the primary persisted Canonical IR format. JSON is retained only
    # under json_compat/ for debugging and migration.
    from ir_bridge import save_ir_document
    json_compat = tmp/'json_compat'
    json_compat.mkdir()
    # --- 回填 compiled-index-N → 真实符号名 ---
    _name_table = {}
    for _row in rows:
        _module = _row['module_id']
        _path = tmp/(_module+'.ir.json')
        _doc = json.loads(_path.read_text(encoding='utf-8'))
        _names = [None] * len(_doc['records'])
        for _pos, _rec in enumerate(_doc['records']):
            _ident = _rec.get('identity') or _rec.get('semantic', {}).get('id') or {}
            _n = _ident.get('name')
            _bi = _ident.get('build_index')
            _idx = _bi if isinstance(_bi, int) else _pos
            if 0 <= _idx < len(_names) and _n:
                _names[_idx] = _n
        _name_table[_module] = _names
    def _resolver(namespace):
        return _name_table.get(namespace, [])
    for _row in rows:
        _module = _row['module_id']
        _path = tmp/(_module+'.ir.json')
        _doc = json.loads(_path.read_text(encoding='utf-8'))
        resolve_compiled_index_names(_doc['records'], _resolver)
        _path.write_text(json.dumps(_doc, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    # --- TIRB 写出（使用回填后的 JSON）---
    for row in rows:
        module = row['module_id']
        json_path = tmp/(module+'.ir.json')
        document = json.loads(json_path.read_text(encoding='utf-8'))
        tirb_path = tmp/(module+'.tirb')
        save_ir_document(document, tirb_path, project_root=root, tirb_backend='auto')
        json_path.rename(json_compat/json_path.name)
        row['json_compat'] = 'json_compat/'+json_path.name
        row['tirb_file'] = tirb_path.name
        row['tirb_bytes'] = tirb_path.stat().st_size
    elapsed = time.time()-start
    summary = {'modules_total':len(registry['modules']), 'modules_success':len(rows), 'modules_failed':len(failures),
               'tirb_modules':len(rows), 'records_total':sum(x['records'] for x in rows), 'elapsed_seconds':round(elapsed,3)}
    write_report(tmp/'run_report.fst', 'ir.build-txt', 'failed' if failures or len(rows) != len(registry['modules']) else 'success',
                 duration_ms=int(elapsed*1000), input={'source_dir':str(src)}, output={'directory':str(out)},
                 summary=summary, details={'modules':rows, 'failures':failures}, exit_code=1 if failures or len(rows) != len(registry['modules']) else 0)
    if failures or len(rows) != len(registry['modules']):
        raise SystemExit(f"IR 重建未完成：成功 {len(rows)}/{len(registry['modules'])} 个模块。部分结果保留在：{tmp}")
    if out.exists():
        if force != '--force': raise SystemExit(f'输出目录已存在： {out}')
        backup = out.with_name(out.name+'.backup-'+time.strftime('%Y%m%d-%H%M%S'))
        out.rename(backup)
        print('旧输出已备份至：', backup)
    tmp.rename(out)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
except BaseException:
    if tmp.exists(): print('部分构建结果保留在：', tmp)
    raise
PY
    display_report "$OUT/run_report.fst"
    ;;
  ir-build-mspy)
    [[ $# -ge 3 ]] || die "用法：tk ir build-mspy <NVsource目录> <IR输出目录> [--force]"
    SRC="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; FORCE="${4:-}"
    need_dir "$SRC"
    [[ ! -e "$OUT" || "$FORCE" == "--force" ]] || die "输出目录已存在：$OUT（如确认替换，请添加 --force）"
    say "从 MSpy Python 源码 $SRC 构建 MS-origin Canonical IR"
    ARGS=("$ROOT/ir/tools/build_mspy_ir.py" "$SRC" "$OUT")
    [[ "$FORCE" == "--force" ]] && ARGS+=(--force)
    py_run "${ARGS[@]}"
    display_report "$OUT/mspy_build_report.fst"
    ;;
  ir-profile-build)
    shift
    say "根据现有 Operation Catalogue 与 NVsource header_operations.py 构建 opcode profile"
    py_run "$ROOT/ir/tools/build_operation_profile.py" "$@"
    ;;
  ir-items-verify)
    shift
    # Keep the command safe when invoked directly, not only through `tk test`.
    if [[ ! -f "$ROOT/ir/build/native_target_context_v1.json" ]]; then
      if [[ -f "$ROOT/vendor/Native/variables.txt" ]]; then
        say "Native target context 不存在，先从 vendor/Native/variables.txt 构建"
        py_run "$ROOT/ir/tools/build_native_target_context.py" "$ROOT/vendor/Native"
      else
        die "缺少 ir/build/native_target_context_v1.json，且 vendor/Native/variables.txt 不存在。请先运行 tk ir context-build <Native目录>。"
      fi
    fi
    say "重建 Items MS/TXT 归一化验收切片"
    py_run "$ROOT/ir/tools/verify_items_native_ms_txt.py"
    ;;
  ir-context-build)
    [[ $# -ge 2 ]] || die "用法：tk ir context-build <Native目录> [--out 文件]"
    SRC="$(abs_from_root "$2")"; shift 2; need_dir "$SRC"
    say "从 Native variables.txt 建立全局变量槽位上下文"
    py_run "$ROOT/ir/tools/build_native_target_context.py" "$SRC" "$@"
    ;;
  ir-compare)
    [[ $# -ge 3 ]] || die "用法：tk ir compare <IR目录A> <IR目录B> [--out 报告.json]"
    LEFT="$(abs_from_root "$2")"; RIGHT="$(abs_from_root "$3")"; shift 3
    need_dir "$LEFT"; need_dir "$RIGHT"
    say "比较两份 Canonical IR 的记录身份与语义"
    # 解析 --out，用于后续渲染简洁 FST 输出
    _cmp_out=""
    _cmp_args=("$@")
    for ((_i=0; _i<${#_cmp_args[@]}; _i++)); do
      if [[ "${_cmp_args[$_i]}" == "--out" && $_i+1 -lt ${#_cmp_args[@]} ]]; then
        _cmp_out="$(abs_from_root "${_cmp_args[$((_i+1))]}")"
        break
      fi
    done
    py_run "$ROOT/teke/tools/compare_ir_dirs.py" "$LEFT" "$RIGHT" "$@"
    if [[ -n "$_cmp_out" && -f "$_cmp_out" ]]; then
      # === COMPARE_FST_RENDERER ===
      "${PY[@]}" - "$_cmp_out" "${TEKE_VERBOSE:-0}" <<'PYC'
import sys, json
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
verbose = sys.argv[2] == "1"

def s(v): return json.dumps(str(v), ensure_ascii=False)

def dump_full(obj, indent=0):
    lines = []
    pad = "    " * indent
    for k, v in obj.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            if v: lines.append(dump_full(v, indent+1))
        elif isinstance(v, list):
            if not v: lines.append(f"{pad}{k}: []")
            else:
                lines.append(f"{pad}{k}:")
                for item in v:
                    if isinstance(item, dict): lines.append(dump_full(item, indent+1))
                    else: lines.append(f"{pad}    {s(item)}")
        elif isinstance(v, bool): lines.append(f"{pad}{k}={'true' if v else 'false'}")
        elif isinstance(v, (int, float)): lines.append(f"{pad}{k}={v}")
        elif v is None: lines.append(f"{pad}{k}=null")
        else: lines.append(f"{pad}{k}={s(v)}")
    return "\n".join(lines)

if verbose:
    print(dump_full(data))
else:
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
PYC
    fi
    ;;
  ir-compare-source-txt)
    [[ $# -ge 4 ]] || die "用法：tk ir compare-source-txt <MS IR目录> <TXT IR目录> <输出目录> [--sidecar-dir Native目录]"
    SOURCE_IR="$(abs_from_root "$2")"; TXT_IR="$(abs_from_root "$3")"; OUT="$(abs_from_root "$4")"; shift 4
    need_dir "$SOURCE_IR"; need_dir "$TXT_IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=("$SOURCE_IR" "$TXT_IR" "$OUT")
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --sidecar-dir) [[ $# -ge 2 ]] || die "--sidecar-dir 缺少目录"; ARGS+=(--sidecar-dir "$(abs_from_root "$2")"); shift 2;;
        --only) [[ $# -ge 2 ]] || die "--only 缺少模块名"; ARGS+=(--only "$2"); shift 2;;
        *) die "未知参数：$1";;
      esac
    done
    say "将 MS-origin IR 归一化编译为 TXT，再与 TXT-origin IR 比较"
    py_run "$ROOT/teke/tools/compare_source_txt_ir.py" "${ARGS[@]}"
    display_report "$OUT/run_report.fst"
    ;;
  ir-tirb-build)
    [[ $# -ge 3 ]] || die "用法：tk ir tirb-build <IR目录> <TIRB输出目录> [--backend auto|python]"
    IR="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; shift 3
    need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    say "将 Canonical IR 转换为 TIRB 并执行无损回读"
    py_run "$ROOT/teke/tools/tirb_workflow.py" build "$IR" "$OUT" "$@"
    display_report "$OUT/run_report.fst"
    ;;
  ir-tirb-roundtrip)
    [[ $# -ge 3 ]] || die "用法：tk ir tirb-roundtrip <TIRB目录> <输出目录> [--backend auto|python]"
    IR="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; shift 3
    need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    say "执行 TIRB -> Teke -> TIRB 语义往返"
    py_run "$ROOT/teke/tools/tirb_workflow.py" roundtrip "$IR" "$OUT" "$@"
    display_report "$OUT/run_report.fst"
    ;;
  ir-compile)
    [[ $# -ge 3 ]] || die "用法：tk ir compile <IR目录> <TXT输出目录> [--force] [--sidecar-dir 目录]"
    IR="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; shift 3
    FORCE=""; SIDECAR="$ROOT/vendor/Native"
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --force) FORCE="--force"; shift;;
        --sidecar-dir) [[ $# -ge 2 ]] || die "--sidecar-dir 缺少目录"; SIDECAR="$(abs_from_root "$2")"; shift 2;;
        *) die "未知参数：$1";;
      esac
    done
    need_dir "$IR"
    [[ ! -e "$OUT" || "$FORCE" == "--force" ]] || die "输出目录已存在：$OUT（如确认替换，请添加 --force）"
    say "编译目录中的 Canonical IR：$IR"
    py_run - "$ROOT" "$IR" "$OUT" "$FORCE" "$SIDECAR" <<'PY'
import json, sys, time
from pathlib import Path
root, ir_dir, out, force = map(str, sys.argv[1:5])
sidecar_dir = Path(sys.argv[5])
root, ir_dir, out = Path(root), Path(ir_dir), Path(out)
sys.path[:0] = [str(root/'teke'/'src'), str(root/'ir'/'src'), str(root/'lib'/'fst')]
from ir_v1.ir_to_txt import compile_directory
from report import write_report
registry=json.loads((root/'ir'/'schemas'/'v1'/'module_registry.json').read_text(encoding='utf-8'))
缺失=[entry['module_id'] for entry in registry['modules'] if not (ir_dir/(entry['module_id']+'.tirb')).is_file() and not (ir_dir/(entry['module_id']+'.ir.json')).is_file()]
if 缺失: raise SystemExit('IR 目录不完整，缺少模块文件：'+', '.join(缺失))
if out.exists() and force != '--force': raise SystemExit(f'输出目录已存在： {out}')
if out.exists():
    import shutil
    backup=out.with_name(out.name+'.backup-'+time.strftime('%Y%m%d-%H%M%S'))
    out.rename(backup); print('旧输出已备份至：', backup)
out.mkdir(parents=True, exist_ok=True)
started=time.time()
report=compile_directory(ir_dir, out)
# Copy runtime sidecars which are not represented by one of the 27 module documents.
sidecars=('dialog_states.txt','variables.txt','quick_strings.txt','variable_uses.txt','tag_uses.txt','game_variables.txt','main.bmp','map.txt')
sidecar_rows=[]
if sidecar_dir.is_dir():
    import shutil
    for name in sidecars:
        source=sidecar_dir/name
        if source.is_file():
            shutil.copy2(source, out/name)
            sidecar_rows.append({'file':name,'bytes':source.stat().st_size,'source':str(source)})
report['sidecars'] = sidecar_rows
summary={k:report.get(k) for k in ('total_modules','compiled','failed','backend_counts')}
summary['sidecars_copied']=len(sidecar_rows)
write_report(out/'compile_report.fst', 'ir.compile', 'failed' if report.get('failed', 0) else 'success',
             duration_ms=int((time.time()-started)*1000), input={'ir_dir':str(ir_dir)}, output={'txt_dir':str(out)},
             summary=summary, details=report, exit_code=1 if report.get('failed', 0) else 0)
print('构建摘要：')
print(json.dumps(summary, ensure_ascii=False, indent=2))
if report.get('failed', 0): raise SystemExit(1)
PY
    display_report "$OUT/compile_report.fst"
    ;;
  ma-build)
    [[ $# -eq 4 ]] || die "用法：tk ma build <MA压缩包.zip> <IR目录> <MA输出目录>"
    ZIP="$(abs_from_root "$2")"; IR="$(abs_from_root "$3")"; OUT="$(abs_from_root "$4")"
    need_file "$ZIP"; need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    say "重建 MA 文件树与 FST"
    py_run "$ROOT/teke/tools/build_ma_tree.py" --zip "$ZIP" --ir-dir "$IR" --out "$OUT"
    display_report "$OUT/run_report.fst"
    ;;
  ma-to-tirb)
    [[ $# -ge 3 ]] || die "用法：tk ma to-tirb <MA目录> <TIRB输出目录> [--fst FST] [--ir-dir IR] [--only mods]"
    MA="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; shift 3
    FST="${ROOT}/teke/layouts/module_architecture.fst"
    IR="${ROOT}/ir/build/txt_to_ir_v1_all"
    ONLY=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --fst) [[ $# -ge 2 ]] || die "--fst 缺少路径"; FST="$(abs_from_root "$2")"; shift 2;;
        --ir-dir) [[ $# -ge 2 ]] || die "--ir-dir 缺少路径"; IR="$(abs_from_root "$2")"; shift 2;;
        --only) [[ $# -ge 2 ]] || die "--only 缺少模块名"; ONLY="$2"; shift 2;;
        *) die "未知参数：$1";;
      esac
    done
    need_dir "$MA"; need_dir "$IR"; need_file "$FST"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(--ma "$MA" --out "$OUT" --ir-dir "$IR" --fst "$FST" --format tirb)
    [[ -n "$ONLY" ]] && ARGS+=(--only "$ONLY")
    say "将 MA 文件树转换为 TIRB"
    py_run "$ROOT/teke/tools/ma_compile.py" "${ARGS[@]}"
    display_report "$OUT/compile_report.fst"
    ;;
  ma-rebuild)
    [[ $# -eq 4 ]] || die "用法：tk ma rebuild <IR目录> <FST文件> <MA输出目录>"
    IR="$(abs_from_root "$2")"; FST="$(abs_from_root "$3")"; OUT="$(abs_from_root "$4")"
    need_dir "$IR"; need_file "$FST"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    say "根据 IR 与 FST 重建 MA 路由"
    py_run "$ROOT/teke/tools/rebuild_ma_from_fst_ir.py" --ir-dir "$IR" --fst "$FST" --out "$OUT"
    display_report "$OUT/run_report.fst"
    ;;
  ma-compile)
    [[ $# -ge 3 ]] || die "用法：tk ma compile <MA目录> <TXT输出目录> [FST文件]"
    MA="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; shift 3
    FST=""; IR="${ROOT}/ir/build/txt_to_ir_v1_all"; AGAINST=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --fst) [[ $# -ge 2 ]] || die "--fst 缺少路径"; FST="$(abs_from_root "$2")"; shift 2;;
        --ir-dir) [[ $# -ge 2 ]] || die "--ir-dir 缺少路径"; IR="$(abs_from_root "$2")"; shift 2;;
        --against) [[ $# -ge 2 ]] || die "--against 缺少目录"; AGAINST="$(abs_from_root "$2")"; shift 2;;
        *) die "未知参数：$1";;
      esac
    done
    need_dir "$MA"; need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(--ma "$MA" --out "$OUT" --ir-dir "$IR")
    if [[ -n "$FST" ]]; then need_file "$FST"; ARGS+=(--fst "$FST"); fi
    if [[ -n "$AGAINST" ]]; then need_dir "$AGAINST"; ARGS+=(--against "$AGAINST"); fi
    say "将 MA 文件树编译为 Native TXT"
    py_run "$ROOT/teke/tools/ma_compile.py" "${ARGS[@]}"
    display_report "$OUT/compile_report.fst"
    ;;
  compose)
    shift
    say "调用 Mod 组合器（不修改基底目录）"
    py_run "$ROOT/teke/tools/modcompact.py" "$@"
    MOD_REPORT_OUT="build/modcompact"
    for ((i=1; i<=$#; i++)); do
      if [[ "${!i}" == "--out" ]]; then j=$((i+1)); MOD_REPORT_OUT="${!j}"; break; fi
    done
    display_report "$(abs_from_root "$MOD_REPORT_OUT")/run_report.fst"
    ;;
  delta)
    [[ $# -ge 5 ]] || die "用法：tk mod delta <基底IR> <目标IR> <ModID> <输出目录> [目标TXT目录]"
    LEFT="$(abs_from_root "$2")"; RIGHT="$(abs_from_root "$3")"; ID="$4"; OUT="$(abs_from_root "$5")"
    need_dir "$LEFT"; need_dir "$RIGHT"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(delta --left "$LEFT" --right "$RIGHT" --id "$ID" --out "$OUT")
    if [[ $# -ge 6 ]]; then SRC="$(abs_from_root "$6")"; need_dir "$SRC"; ARGS+=(--right-source "$SRC"); fi
    say "生成 Delta Mod"
    py_run "$ROOT/teke/tools/build_mods.py" "${ARGS[@]}"
    display_report "$OUT/run_report.fst"
    ;;
  closure)
    [[ $# -ge 5 ]] || die "用法：tk mod closure <IR目录> <模块:记录名> <ModID> <输出目录> [TXT目录]"
    IR="$(abs_from_root "$2")"; TARGET="$3"; ID="$4"; OUT="$(abs_from_root "$5")"
    need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(closure --ir-dir "$IR" --target "$TARGET" --id "$ID" --out "$OUT")
    if [[ $# -ge 6 ]]; then SRC="$(abs_from_root "$6")"; need_dir "$SRC"; ARGS+=(--source-dir "$SRC"); fi
    say "生成 Closure Mod"
    py_run "$ROOT/teke/tools/build_mods.py" "${ARGS[@]}"
    display_report "$OUT/run_report.fst"
    ;;
  mod-order)
    MODS="${2:-mods}"; MODS="$(abs_from_root "$MODS")"; need_dir "$MODS"
    say "检查 Mod 应用顺序"
    py_run "$ROOT/teke/tools/mod_order.py" "$MODS"
    display_report "$ROOT/build/reports/mod-order.fst"
    ;;
  pack)
    [[ $# -ge 3 ]] || die "用法：tk pack <输出.zip> <路径> [路径...]"
    ZIP="$(abs_from_root "$2")"; shift 2
    say "打包指定项目路径"
    py_run - "$ROOT" "$ZIP" "$@" <<'PY'
import sys, zipfile
from pathlib import Path
root, out, *items = map(str, sys.argv[1:])
root, out = Path(root), Path(out)
files=[]
for item in items:
    p=Path(item); p=p if p.is_absolute() else root/p
    if not p.exists(): raise SystemExit(f'找不到路径： {p}')
    if p.is_file(): files.append((p, p.relative_to(root) if p.is_relative_to(root) else Path(p.name)))
    else:
        for f in p.rglob('*'):
            if f.is_file() and not any(x in f.parts for x in ('.git','__pycache__','.pytest_cache')):
                files.append((f, f.relative_to(root) if f.is_relative_to(root) else Path(p.name)/f.relative_to(p)))
out.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    seen=set()
    for f, arc in sorted(files, key=lambda x:str(x[1])):
        if str(arc) not in seen: z.write(f,arcname=str(arc)); seen.add(str(arc))
print(f'已生成压缩包：{out}；文件数：{len(seen)}；大小：{out.stat().st_size:,} 字节')
PY
    ;;
  pack-code)
    [[ $# -eq 2 ]] || die "用法：tk pack-code <输出.zip>"
    ZIP="$(abs_from_root "$2")"
    say "打包 Teke 源码基线（不包含 vendor/build 产物）"
    py_run - "$ROOT" "$ZIP" <<'PY'
import sys, zipfile
from pathlib import Path
root,out=Path(sys.argv[1]),Path(sys.argv[2])
include=['teke/src','teke/tools','teke/tests','teke/docs','teke/catalogue','teke/layouts','ir/src','ir/tools','ir/tests','ir/schemas','ir/docs','ma_reference/warband_native','operator_map.csv','.gitignore','PATCH_README.md','PATCH_MANIFEST.json','teke-console.sh','tk-install.sh','PROJECT_CONSOLE_GUIDE.md']
files=[]
for rel in include:
 p=root/rel
 if p.is_file(): files.append(p)
 elif p.is_dir(): files += [f for f in p.rglob('*') if f.is_file()]
files=[f for f in files if not any(x in f.parts for x in ('.git','__pycache__','.pytest_cache')) and f.suffix not in ('.pyc',)]
out.parent.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
 for f in sorted(files): z.write(f,f.relative_to(root))
print(f'已生成压缩包：{out}；文件数：{len(files)}；大小：{out.stat().st_size:,} 字节')
PY
    ;;
  git-status|git-diff|git-log|git-branch|git-new-branch|git-switch|git-add|git-unstage|git-commit|git-checkpoint)
    check_git || die "项目根目录 $ROOT 中没有 .git。请确认控制台位于真实项目仓库中。"
    case "$1" in
      git-status) git status --short --branch ;;
      git-diff) shift; git diff "$@" ;;
      git-log) N="${2:-10}"; git log --oneline --decorate -n "$N" ;;
      git-branch) git branch -vv ;;
      git-new-branch)
        [[ $# -ge 2 ]] || die "用法：tk git new-branch <名称>"
        git switch -c "$2"
        ;;
      git-switch)
        [[ $# -ge 2 ]] || die "用法：tk git switch <名称>"
        git switch "$2"
        ;;
      git-add)
        shift
        if [[ $# -gt 0 ]]; then git add -- "$@"; else
          echo "即将暂存全部改动（新增、修改和删除）。请先检查下面的列表："; git status --short
          read -r -p "确定暂存全部改动？请输入 yes：" answer
          [[ "$answer" == yes ]] || die "操作已取消"
          git add -A
        fi
        git status --short
        ;;
      git-unstage)
        shift; [[ $# -gt 0 ]] || die "用法：tk git unstage <路径...>"
        git restore --staged -- "$@"; git status --short
        ;;
      git-commit)
        [[ $# -ge 2 ]] || die '用法： git-commit "MESSAGE"'
        git diff --cached --stat
        git commit -m "$2"
        ;;
      git-checkpoint)
        [[ $# -ge 2 ]] || die '用法： git-checkpoint "MESSAGE"'
        git status --short
        read -r -p "确定暂存列表中的全部改动并准备提交？请输入 yes：" answer
        [[ "$answer" == yes ]] || die "操作已取消"
        git add -A
        git diff --cached --check
        git diff --cached --stat
        read -r -p "确定提交这些已暂存的改动？请输入 yes：" answer
        [[ "$answer" == yes ]] || { echo "改动已暂存，但尚未提交。"; exit 0; }
        git commit -m "$2"
        ;;
    esac
    ;;
  config-show)
    say "当前 Teke 配置"
    "${PY[@]}" - "$ROOT" <<'PYC'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "teke" / "src"))
from config import load_config
cfg = load_config(sys.argv[1])
if not cfg:
    print("(无配置项；teke.config.fst 缺失、为空，或 FST 库不可用)")
else:
    for k in sorted(cfg):
        print(f"  {k} = {cfg[k]!r}")
PYC
    ;;
  config-get)
    [[ $# -ge 2 ]] || die "用法：tk config get <key>"
    "${PY[@]}" - "$ROOT" "$2" <<'PYC'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "teke" / "src"))
from config import get_config
v = get_config(sys.argv[1], sys.argv[2])
if v is None:
    print(f"(未设置: {sys.argv[2]})")
else:
    print(v)
PYC
    ;;
  config-set)
    [[ $# -ge 3 ]] || die "用法：tk config set <key> <value>"
    "${PY[@]}" - "$ROOT" "$2" "$3" <<'PYC'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "teke" / "src"))
from config import set_config
set_config(sys.argv[1], sys.argv[2], sys.argv[3])
print(f"OK: {sys.argv[2]} = {sys.argv[3]}")
PYC
    ;;
  config-unset)
    [[ $# -ge 2 ]] || die "用法：tk config unset <key>"
    "${PY[@]}" - "$ROOT" "$2" <<'PYC'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "teke" / "src"))
from config import unset_config
unset_config(sys.argv[1], sys.argv[2])
print(f"OK: 已删除 {sys.argv[2]}")
PYC
    ;;
  config-init)
    "${PY[@]}" - "$ROOT" <<'PYC'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "teke" / "src"))
from config import init_config
p = init_config(sys.argv[1])
print(f"OK: {p}")
PYC
    ;;
  config-path)
    echo "$ROOT/teke.config.fst"
    ;;
  *) usage; die "未知命令：$1" ;;
esac
