# Teke FST — C11 / GCC implementation

This directory replaces the previous C# / .NET / NativeAOT implementation.
The parser, serializer, JSON bridge, CLI and shared-library ABI are implemented
in C11. There is no C# compiler, .NET runtime, NativeAOT or CMD dependency.

## Layout

```text
lib/fst/
├── include/fst.h             Public C ABI
├── src/fst.c                 Parser, DOM, JSON/FST writers, JSON importer, CLI
├── tests/
│   ├── abi_smoke.c
│   ├── test_fst.py
│   ├── test_python_api.py
│   └── fixtures...
├── native/
│   ├── linux-x64/libfstc.so  Built on Linux
│   └── win-x64/fstc.dll      Built on Windows/MSYS2 UCRT64
├── fst_api.py                Python ctypes adapter
├── fst_cli.py                Python CLI frontend
└── build.sh                  GCC build and tests
```

## Build

### Linux x64

```bash
bash lib/fst/build.sh
```

Produces `native/linux-x64/libfstc.so` and `native/linux-x64/fstc`.

### Windows x64 — MSYS2 UCRT64 / Git Bash

Install the MinGW-w64 UCRT64 GCC toolchain and Python 3, then run **inside the
existing Git Bash / UCRT64 shell**:

```bash
bash lib/fst/build.sh
```

Produces `native/win-x64/fstc.dll` and `native/win-x64/fstc.exe`.
The build script invokes GCC directly. It does not invoke `cmd.exe`, `.bat`,
PowerShell, or open another terminal.

The same script runs the C CLI tests, the C ABI smoke test and the Python
ctypes integration tests. It uses `-Wall -Wextra -Werror`.

## CLI

```bash
fstc check file.fst [--var name=value] [--pathbase exe|file]
fstc json file.fst [--var name=value] [--pathbase exe|file] [--pretty]
fstc dump file.fst [--var name=value] [--pathbase exe|file]
fstc from-json input.json output.fst
```

`fst_cli.py` exposes the same commands through `fst_api.py` and the shared
library. Existing Python calls `check`, `json_text`, `dump`, and `from_json`
remain available.

## Preserved FST behavior

- Reads `FST/1.x` version headers and writes `FST/1.1.2`.
- `!indent`, `!var`, `${name}` substitution, command-line variable overrides.
- `pathbase=exe|file` and `Include`; included values are defaults, local values
  take precedence, included `item` entries are prepended.
- Nested blocks, anonymous maps (`_:`), object arrays (`item:`), scalar lists,
  empty lists (`[]`), repeated scalar keys (promoted to lists).
- Duplicate block names and duplicate map keys are errors.
- Boolean aliases, integers, decimal/exponent floats, `d` float suffix, and
  fixed-point `fint` values (`1f = 1000`, `2.5f = 2500`, up to 3 decimal places).
- `#` and whitespace-delimited `//` comments outside quoted strings.
- JSON output and JSON-object-to-FST conversion, including UTF-8 and `\\uXXXX`
  escapes.

## C ABI

`include/fst.h` exposes ABI version `0x00010000`, document parsing from memory
or file, DOM accessors, JSON/FST serialization and buffer/document release.
It also exports the compatibility entry points consumed by the existing
Python adapter:

- `fstc_check`
- `fstc_json`
- `fstc_dump`
- `fstc_from_json`
- `fstc_free`

All strings crossing the ABI are UTF-8. Buffers returned by `fstc_*` must be
released with `fstc_free`; buffers returned by `fst_write_*` use
`fst_buffer_free`.

## Compatibility notes

The old C# parser's grammar is retained as the target. In particular, a block
header is `name:`; a bare line such as `console_event` followed by indented
fields is not a valid FST block. Historical logs using that legacy shape need
migration to `console_event:` before `fst check` can validate them.

`from-json` requires a JSON object at the root. Arrays must be homogeneous:
scalar arrays become FST lists; arrays of objects become repeated `item:`
blocks. Mixed scalar/object arrays are rejected.

The Linux build and tests are exercised in this package. The Windows build
path is GCC/MinGW-specific and must be run once in the target MSYS2 UCRT64
installation before replacing the user's existing Windows binaries.
