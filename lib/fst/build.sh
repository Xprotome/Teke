#!/usr/bin/env bash

# === TEKE_PYTHON_PY_ARRAY ===
if [[ -n "${TEKE_PYTHON:-}" ]]; then
    read -r -a PY <<< "$TEKE_PYTHON"
else
    PY=()
    for _cand in "python" "python3" "py -3"; do
        read -r -a _arr <<< "$_cand"
        if "${_arr[@]}" -c 'import sys; assert sys.version_info.major == 3' >/dev/null 2>&1; then
            PY=("${_arr[@]}")
            break
        fi
    done
fi
# === END TEKE_PYTHON_PY_ARRAY ===
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
CC="${CC:-gcc}"
command -v "$CC" >/dev/null 2>&1 || { printf '[FST] GCC not found: %s\n' "$CC" >&2; exit 127; }
case "$(uname -s)" in
  Linux*) RID=linux-x64; SHARED="$HERE/native/$RID/libfstc.so"; CLI="$HERE/native/$RID/fstc" ;;
  MINGW*|MSYS*|CYGWIN*) RID=win-x64; SHARED="$HERE/native/$RID/fstc.dll"; CLI="$HERE/native/$RID/fstc.exe" ;;
  *) printf '[FST] Unsupported build host: %s\n' "$(uname -s)" >&2; exit 2 ;;
esac
mkdir -p "$HERE/native/$RID"
COMMON=(-std=c11 -O2 -Wall -Wextra -Werror -I"$HERE/include" "$HERE/src/fst.c" -lm)
if [[ "$RID" == linux-x64 ]]; then
  "$CC" -fPIC -shared "${COMMON[@]}" -o "$SHARED"
else
  "$CC" -shared "${COMMON[@]}" -Wl,--out-implib,"$HERE/native/$RID/libfstc.dll.a" -o "$SHARED"
fi
"$CC" "${COMMON[@]}" -o "$CLI"
printf '[FST] Built shared library: %s\n' "$SHARED"
printf '[FST] Built CLI: %s\n' "$CLI"
"$CLI" --help >/dev/null
"${PY[@]}" "$HERE/tests/test_fst.py" "$CLI"
SMOKE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/fst-abi-smoke.XXXXXX")"
if [[ "$RID" == win-x64 ]]; then SMOKE="$SMOKE_DIR/abi-smoke.exe"; else SMOKE="$SMOKE_DIR/abi-smoke"; fi
trap 'rm -rf "$SMOKE_DIR"' EXIT
"$CC" -std=c11 -Wall -Wextra -Werror -DFST_NO_MAIN -DFST_BUILD_SHARED -I"$HERE/include" "$HERE/src/fst.c" "$HERE/tests/abi_smoke.c" -lm -o "$SMOKE"
"$SMOKE"
rm -rf "$SMOKE_DIR"
trap - EXIT
PYTHONPATH="$HERE" "${PY[@]}" "$HERE/tests/test_python_api.py"

