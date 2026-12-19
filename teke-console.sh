#!/usr/bin/env bash
# Teke 项目控制台 v3 - 面向 Bash / Git 状态 Bash / MSYS2 的安全工作流。
set -Eeuo pipefail

CONSOLE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="${TEKE_ROOT:-$CONSOLE_DIR}"
if [[ ! -d "$ROOT" ]]; then
  printf '[错误] 项目目录不存在：%s\n' "$ROOT" >&2
  exit 2
fi
ROOT="$(cd -- "$ROOT" && pwd -P)"
cd "$ROOT"

if [[ -n "${TEKE_PYTHON:-}" ]]; then
  PY=()
  # TEKE_PYTHON may contain an executable only; arguments belong in TEKE_PYTHON_ARGS.
  read -r -a PY <<< "$TEKE_PYTHON"
  if [[ -n "${TEKE_PYTHON_ARGS:-}" ]]; then read -r -a _PYARGS <<< "$TEKE_PYTHON_ARGS"; PY+=("${_PYARGS[@]}"); fi
elif command -v python3 >/dev/null 2>&1; then PY=(python3)
elif command -v python >/dev/null 2>&1; then PY=(python)
elif command -v py >/dev/null 2>&1; then PY=(py -3)
else echo "[错误] 未找到 Python 环境 3。请安装 Python 环境 3，或设置 TEKE_PYTHON。" >&2; exit 2
fi

say() { printf '\n[执行] %s\n' "$*"; }
trap 'rc=$?; failed_command=$BASH_COMMAND; printf "[错误] 命令执行失败（退出码 %s）。\n[错误] 失败命令：%s\n" "$rc" "$failed_command" >&2; exit "$rc"' ERR
die() { echo "[错误] $*" >&2; exit 2; }
need_file() { [[ -f "$1" ]] || die "找不到文件：$1"; }
need_dir() { [[ -d "$1" ]] || die "找不到目录：$1"; }
abs_from_root() { case "$1" in /*) printf '%s\n' "$1";; *) printf '%s/%s\n' "$ROOT" "$1";; esac; }

usage() {
cat <<'HELP'
Teke 项目控制台 v3

用法：
  tk <命令> [参数...]

常用命令：
  tk help                         显示帮助
  tk doctor                       检查项目目录、Python 环境和 Git 状态
  tk map                          查看项目功能分区与文件归属
  tk status                       查看项目目录和 Git 状态
  tk test                         运行 IR 与 Teke 测试
  tk fst <check|json|dump|from-json> ...  调用统一 FST 工具
  tk report <report.fst>           由 Console 解析并展示结构化报告

IR：
  tk ir build <TXT目录> <IR输出目录> [--force]
                                  从 Native TXT 重建 27 个 Canonical IR 模块（兼容旧写法）
  tk ir build-txt <TXT目录> <IR输出目录> [--force]
                                  同上，明确指定 TXT 输入来源
  tk ir build-mspy <NVsource目录> <IR输出目录> [--force]
                                  从 NVsource Python 数据模块重建 27 个 MS-origin IR 模块（DRsource 暂未接入）
  tk ir compile <IR目录> <TXT输出目录> [--force]
                                  将完整的 27 模块 TXT-origin IR 编译为 Native TXT

MA：
  tk ma build <MA压缩包.zip> <IR目录> <MA输出目录>
                                  重建 MA 文件树和 module_architecture.fst
  tk ma rebuild <IR目录> <FST文件> <MA输出目录>
                                  使用现有 FST v3 重新生成 MA 文件树
  tk ma compile <MA目录> <TXT输出目录> [FST文件]
                                  将 MA 文件树编译为 Native TXT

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
    compile) set -- ir-compile "$@";;
    *) die "未知 IR 子命令：$sub（可用：build、build-txt、build-mspy、compile）";;
  esac
elif [[ "${1:-}" == "ma" && $# -ge 2 ]]; then
  sub="$2"; shift 2
  case "$sub" in build) set -- ma-build "$@";; rebuild) set -- ma-rebuild "$@";; compile) set -- ma-compile "$@";; *) die "未知 MA 子命令：$sub（可用：build、rebuild、compile）";; esac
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
  local exe="$ROOT/lib/fst/fstc.exe"
  if [[ ! -f "$exe" ]]; then
    [[ -f "$ROOT/lib/fst/build.sh" ]] || die "缺少 FST 构建脚本：$ROOT/lib/fst/build.sh"
    say "构建统一 FST 工具" >&2
    bash "$ROOT/lib/fst/build.sh" "$exe" >&2
  fi
  [[ -f "$exe" ]] || die "fstc.exe 构建失败：$exe"
  printf '%s\n' "$exe"
}

display_report() {
  local report="$1"
  [[ -f "$report" ]] || return 0
  local fstc
  fstc="$(ensure_fstc)"
  say "结构化报告：$report"
  "$fstc" json "$report" --pretty
}

case "${1:-help}" in
  help|-h|--help) usage ;;
  fst)
    [[ $# -ge 2 ]] || die "用法：tk fst <check|json|dump|from-json> ..."
    cmd="$2"; shift 2
    FSTC="$(ensure_fstc)"
    case "$cmd" in
      check|json|dump|from-json) "$FSTC" "$cmd" "$@" ;;
      *) die "未知 FST 子命令：$cmd" ;;
    esac
    ;;
  report)
    [[ $# -eq 2 ]] || die "用法：tk report <report.fst>"
    REPORT="$(abs_from_root "$2")"; need_file "$REPORT"
    FSTC="$(ensure_fstc)"
    "$FSTC" json "$REPORT" --pretty
    ;;

  map) show_map ;;
  status)
    say "项目根目录： $ROOT"
    for p in teke ir ma_reference/warband_native ma_reference vendor mods build; do [[ -e "$p" ]] && printf '  %-30s 存在\n' "$p" || printf '  %-30s 缺失\n' "$p"; done
    if check_git; then git status --short --branch; else echo "Git 状态：当前项目尚未初始化 ($ROOT)"; fi
    ;;
  doctor)
    say "项目目录检查"
    for p in teke/src teke/tools teke/tests ir/src ir/schemas/v1 ma_reference/warband_native; do
      [[ -d "$p" ]] && echo "存在  $p" || echo "缺失  $p"
    done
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
    else
      echo "缺失  ir/build/operation_profile_v0.4.json.gz（MSpy -> IR 需要此权威 opcode profile）"
    fi
    say "Git 状态"
    if check_git; then git status --short --branch; else echo "项目根目录 $ROOT 中没有 Git 仓库。请确认这是实际项目目录；确认无误后再考虑执行 git init。"; fi
    ;;
  test)
    say "正在运行 IR 与 Teke 测试"
    "${PY[@]}" -m pytest -q ir/tests teke/tests
    ;;
  ir-build)
    [[ $# -ge 3 ]] || die "用法：tk ir build <TXT目录> <IR输出目录> [--force]"
    SRC="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; FORCE="${4:-}"
    need_dir "$SRC"
    [[ ! -e "$OUT" || "$FORCE" == "--force" ]] || die "输出目录已存在：$OUT（如确认替换，请添加 --force）"
    say "从 $SRC 重建 Canonical IR"
    "${PY[@]}" - "$ROOT" "$SRC" "$OUT" "$FORCE" <<'PY'
import json, os, shutil, sys, tempfile, time
from pathlib import Path
root, src, out, force = map(str, sys.argv[1:])
root, src, out = Path(root), Path(src), Path(out)
sys.path[:0] = [str(root/'ir'/'src'), str(root/'lib'/'fst')]
from report import write_report
from ir_v1.txt_to_ir import txt_to_ir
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
    elapsed = time.time()-start
    summary = {'modules_total':len(registry['modules']), 'modules_success':len(rows), 'modules_failed':len(failures),
               'records_total':sum(x['records'] for x in rows), 'elapsed_seconds':round(elapsed,3)}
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
    "${PY[@]}" "${ARGS[@]}"
    display_report "$OUT/mspy_build_report.fst"
    ;;
  ir-compile)
    [[ $# -ge 3 ]] || die "用法：tk ir compile <IR目录> <TXT输出目录> [--force]"
    IR="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; FORCE="${4:-}"
    need_dir "$IR"
    [[ ! -e "$OUT" || "$FORCE" == "--force" ]] || die "输出目录已存在：$OUT（如确认替换，请添加 --force）"
    say "编译目录中的 Canonical IR：$IR"
    "${PY[@]}" - "$ROOT" "$IR" "$OUT" "$FORCE" <<'PY'
import json, sys, time
from pathlib import Path
root, ir_dir, out, force = map(str, sys.argv[1:])
root, ir_dir, out = Path(root), Path(ir_dir), Path(out)
sys.path[:0] = [str(root/'ir'/'src'), str(root/'lib'/'fst')]
from ir_v1.ir_to_txt import compile_directory
from report import write_report
registry=json.loads((root/'ir'/'schemas'/'v1'/'module_registry.json').read_text(encoding='utf-8'))
缺失=[entry['module_id']+'.ir.json' for entry in registry['modules'] if not (ir_dir/(entry['module_id']+'.ir.json')).is_file()]
if 缺失: raise SystemExit('IR 目录不完整，缺少模块文件：'+', '.join(缺失))
if out.exists() and force != '--force': raise SystemExit(f'输出目录已存在： {out}')
if out.exists():
    import shutil
    backup=out.with_name(out.name+'.backup-'+time.strftime('%Y%m%d-%H%M%S'))
    out.rename(backup); print('旧输出已备份至：', backup)
out.mkdir(parents=True, exist_ok=True)
started=time.time()
report=compile_directory(ir_dir, out)
summary={k:report.get(k) for k in ('total_modules','compiled','failed','backend_counts')}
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
    "${PY[@]}" "$ROOT/teke/tools/build_ma_tree.py" --zip "$ZIP" --ir-dir "$IR" --out "$OUT"
    display_report "$OUT/run_report.fst"
    ;;
  ma-rebuild)
    [[ $# -eq 4 ]] || die "用法：tk ma rebuild <IR目录> <FST文件> <MA输出目录>"
    IR="$(abs_from_root "$2")"; FST="$(abs_from_root "$3")"; OUT="$(abs_from_root "$4")"
    need_dir "$IR"; need_file "$FST"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    say "根据 IR 与 FST 重建 MA 路由"
    "${PY[@]}" "$ROOT/teke/tools/rebuild_ma_from_fst_ir.py" --ir-dir "$IR" --fst "$FST" --out "$OUT"
    display_report "$OUT/run_report.fst"
    ;;
  ma-compile)
    [[ $# -ge 3 ]] || die "用法：tk ma compile <MA目录> <TXT输出目录> [FST文件]"
    MA="$(abs_from_root "$2")"; OUT="$(abs_from_root "$3")"; FST="${4:-}"
    need_dir "$MA"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(--ma "$MA" --out "$OUT")
    if [[ -n "$FST" ]]; then FST="$(abs_from_root "$FST")"; need_file "$FST"; ARGS+=(--fst "$FST"); fi
    say "将 MA 文件树编译为 Native TXT"
    "${PY[@]}" "$ROOT/teke/tools/ma_compile.py" "${ARGS[@]}"
    display_report "$OUT/compile_report.fst"
    ;;
  compose)
    shift
    say "调用 Mod 组合器（不修改基底目录）"
    "${PY[@]}" "$ROOT/teke/tools/modcompact.py" "$@"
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
    "${PY[@]}" "$ROOT/teke/tools/build_mods.py" "${ARGS[@]}"
    display_report "$OUT/run_report.fst"
    ;;
  closure)
    [[ $# -ge 5 ]] || die "用法：tk mod closure <IR目录> <模块:记录名> <ModID> <输出目录> [TXT目录]"
    IR="$(abs_from_root "$2")"; TARGET="$3"; ID="$4"; OUT="$(abs_from_root "$5")"
    need_dir "$IR"; [[ ! -e "$OUT" ]] || die "输出目录已存在：$OUT"
    ARGS=(closure --ir-dir "$IR" --target "$TARGET" --id "$ID" --out "$OUT")
    if [[ $# -ge 6 ]]; then SRC="$(abs_from_root "$6")"; need_dir "$SRC"; ARGS+=(--source-dir "$SRC"); fi
    say "生成 Closure Mod"
    "${PY[@]}" "$ROOT/teke/tools/build_mods.py" "${ARGS[@]}"
    display_report "$OUT/run_report.fst"
    ;;
  mod-order)
    MODS="${2:-mods}"; MODS="$(abs_from_root "$MODS")"; need_dir "$MODS"
    say "检查 Mod 应用顺序"
    "${PY[@]}" "$ROOT/teke/tools/mod_order.py" "$MODS"
    display_report "$ROOT/build/reports/mod-order.fst"
    ;;
  pack)
    [[ $# -ge 3 ]] || die "用法：tk pack <输出.zip> <路径> [路径...]"
    ZIP="$(abs_from_root "$2")"; shift 2
    say "打包指定项目路径"
    "${PY[@]}" - "$ROOT" "$ZIP" "$@" <<'PY'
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
    "${PY[@]}" - "$ROOT" "$ZIP" <<'PY'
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
  *) usage; die "未知命令：$1" ;;
esac
