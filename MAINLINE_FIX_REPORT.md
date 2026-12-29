# Mainline baseline repair report

## Source baseline

- Supplied source archive: `Teke-f2bd521.zip`
- Archive snapshot label: `f2bd521`
- Supplied vendor archive: `vendor.zip`
- Environment used for verification: Linux x86_64, Python 3.13.5, pytest 9.0.2, GCC

## Repairs

1. Added `lib/fst/tests/header_smoke.c`, matching the existing test's expected path.
   It compile-checks the public FST header's types and declared API surface.
2. Normalized `lib/fst/build.sh` from CRLF to LF; the original script failed in Bash
   with `$'\\r': command not found` before executing any build steps.
3. Added `.gitattributes` rules to preserve LF for shell scripts and C headers/sources.
4. Added `PARALLEL_WORK.md` with branch ownership, isolation rules, and known prerequisites.

## Verification

- `python -m pytest -q teke/tests/test_fst_c_header.py`: **1 passed**.
- `bash lib/fst/build.sh`: **passed**; builds the Linux FST shared library and CLI,
  then reports `FST C tests: PASS` and `FST Python ABI tests: PASS`.
- The imported source archive contains widespread CRLF files; `git diff --check` reports those existing CR characters as trailing whitespace unless Git is configured with `core.whitespace cr-at-eol`. The newly added C smoke source and normalized shell script themselves are clean.

## Not resolved / blocked

- `vendor.zip` contains `NVsource/` and `DRsource/`, but no `Native/` directory.
- Native TXT parsing, Native-backed Items normalization, and full IR-to-Native-TXT
  equivalence remain blocked by the missing Native source tree.
- The packed MS stats rejection in `items_profile.py` remains intentional and fail-closed;
  no unsafe relaxation was made.
- Generated `ir/build/**` fixtures are absent from the archive. Data-driven Items tests
  need their prerequisite build products and must not be interpreted as code failures
  when those products are unavailable.

## Parallel branch handoff

- Created local Git branches: `main`, `VICE`, `ARCH`, and `TEKE`.
- All four branches start from the same clean handoff baseline; no agent-specific
  changes have been made yet.
- The supplied ZIP did not contain `.git/`. To make the branches reproducible, this
  handoff initializes a new Git repository from the `f2bd521` source snapshot. The
  original commit graph and original commit IDs cannot be preserved from a source ZIP
  alone. The original log supplied in chat is recorded as context, not reconstructed
  as fabricated commits.
- `Teke-parallel-f2bd521.bundle` contains all four branch refs. The workspace ZIP
  includes the Git metadata and the supplied vendor inputs for local parallel work.
