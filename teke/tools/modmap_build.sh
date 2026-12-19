#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="$ROOT/teke/src:$ROOT/teke/tools:$ROOT/ir/src${PYTHONPATH:+:$PYTHONPATH}"
exec python "$ROOT/teke/tools/modmap_build.py" "$@"
