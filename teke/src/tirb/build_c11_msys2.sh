#!/usr/bin/env bash
# MSYS2 UCRT64 / MinGW-w64 build. Requires gcc and mingw-w64-x86_64-zlib (or UCRT64 zlib).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CC="${CC:-gcc}"
CFLAGS="${CFLAGS:--std=c11 -O2 -Wall -Wextra -Werror}"
"$CC" $CFLAGS "$HERE/tirb02_reader.c" -lz -o "$HERE/tirb02_reader.exe"
"$CC" $CFLAGS "$HERE/roundtrip_memory.c" "$HERE/tirb02_reader_api.c" "$HERE/tirb02_writer.c" -lz -o "$HERE/tirb02_roundtrip.exe"
"$CC" $CFLAGS -shared "$HERE/tirb02_reader_api.c" "$HERE/tirb02_writer.c" -lz -o "$HERE/libtirb02.dll"
printf 'Built TIRB 0.2 MinGW-w64 Reader/Writer.\n'
