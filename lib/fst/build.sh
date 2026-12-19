
#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$HERE/fstc.exe"

# Prefer Mono compiler when available.
if command -v mcs >/dev/null 2>&1; then
    mcs -optimize+ -out:"$OUT" \
        -r:System.Web.Extensions.dll \
        "$HERE/Program.cs"
    echo "Built: $OUT"
    exit 0
fi

# Native Windows C# compiler.
CSC=""

if [[ -n "${WINDIR:-}" ]]; then
    for candidate in \
        "$WINDIR/Microsoft.NET/Framework64/v4.0.30319/csc.exe" \
        "$WINDIR/Microsoft.NET/Framework/v4.0.30319/csc.exe"
    do
        if [[ -f "$candidate" ]]; then
            CSC="$candidate"
            break
        fi
    done
fi

if [[ -n "$CSC" ]]; then
    OUT_WIN="$(cygpath -w "$OUT")"
    SOURCE_WIN="$(cygpath -w "$HERE/Program.cs")"

    MSYS_NO_PATHCONV=1 "$CSC" \
        /nologo \
        /optimize+ \
        /target:exe \
        "/out:$OUT_WIN" \
        /r:System.Web.Extensions.dll \
        "$SOURCE_WIN"

    echo "Built: $OUT"
    exit 0
fi

if command -v csc >/dev/null 2>&1; then
    csc -nologo -optimize+ -target:exe \
        -out:"$OUT" \
        -r:System.Web.Extensions.dll \
        "$HERE/Program.cs"
    echo "Built: $OUT"
    exit 0
fi

echo "ERROR: No supported C# compiler found."
echo "Install Mono (mcs) or .NET Framework C# compiler (csc.exe)."
exit 1
