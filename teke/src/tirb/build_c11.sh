#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CC="${CC:-cc}"
CFLAGS="${CFLAGS:--std=c11 -O2 -Wall -Wextra -Werror}"
"$CC" $CFLAGS "$HERE/tirb02_reader.c" -lz -o "$HERE/tirb02_reader"
"$CC" $CFLAGS "$HERE/roundtrip_memory.c" "$HERE/tirb02_reader_api.c" "$HERE/tirb02_writer.c" -lz -o "$HERE/tirb02_roundtrip"
"$CC" $CFLAGS -fPIC -shared "$HERE/tirb02_reader_api.c" "$HERE/tirb02_writer.c" -lz -o "$HERE/libtirb02.so"
printf 'Built TIRB 0.2 C11 reader, AST reader/writer, and shared library.\n'
