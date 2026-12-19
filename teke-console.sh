#!/usr/bin/env bash
# Teke 项目控制台 v5 - 薄启动脚本。
# 所有逻辑在 teke-console.py 中。本脚本只负责找 Python 3 并 exec。
set -euo pipefail

CONSOLE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="${TEKE_ROOT:-$CONSOLE_DIR}"

if [[ ! -d "$ROOT" ]]; then
  printf '[错误] 项目目录不存在：%s\n' "$ROOT" >&2
  exit 2
fi

# 探测一个可用的 Python 3
PY=""
for cand in "python" "python3" "py -3"; do
  read -r -a _arr <<< "$cand"
  if "${_arr[@]}" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    PY="$cand"
    break
  fi
done
if [[ -z "$PY" ]]; then
  printf '[错误] 未找到可正常启动的 Python 3。请安装 Python 3，或设置 TEKE_PYTHON。\n' >&2
  exit 2
fi

read -r -a PY_ARR <<< "$PY"
TEKE_ROOT="$ROOT" exec "${PY_ARR[@]}" "$CONSOLE_DIR/teke-console.py" "$@"
