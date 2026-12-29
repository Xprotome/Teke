# Teke parallel work branches

Base snapshot: `f2bd521` (source archive supplied for this work session).
Mainline repair commit: restores the FST public-header smoke source and normalizes
`lib/fst/build.sh` to LF so it runs under MSYS/Git Bash and POSIX shells.

## Branches

- `main`: integration baseline and acceptance owner. No broad feature work.
- `VICE`: ABCIR contract audit/repair and FST format/layout work.
- `ARCH`: directory migration plan, import/path compatibility, Console/Doctor.
- `TEKE`: Teke grammar, module surfaces, closure, dependency resolution, and Mod composition.

## Isolation and merge rules

1. Work only on the assigned branch/worktree. Do not share a mutable checkout between agents.
2. Do not edit the same files across branches without coordinating first.
3. `VICE` owns `ir/schemas/**` only for ABCIR contract changes and `lib/fst/**` for FST work.
4. `ARCH` owns Console/config/path entry points and migration scaffolding. Do not move IR/TEKE trees until a path map and compatibility plan are reviewed on `main`.
5. `TEKE` owns `teke/src/lang/**`, `teke/src/module_ir/**`, `teke/src/closure/**`, `teke/src/delta/**`, `teke/src/modpatch/**`, and related tests. Do not change Canonical IR schema or FST ABI.
6. Any public contract change must include a compatibility note and focused tests.
7. Report exact commands, pass/fail/skip counts, and missing prerequisites. Do not treat missing generated fixtures as code regressions.
8. Do not commit generated `ir/build/**`, native binaries, or vendor source trees.

## Known baseline blockers

- The supplied `vendor.zip` contains `NVsource/` and `DRsource/`, but not `Native/`.
  Therefore Native TXT-origin builds and the Native-backed Items normalization
  acceptance step cannot be run from this package yet.
- `ir/build/**` generated fixtures are intentionally absent from the source archive.
  Run the documented build steps after the required Native source is supplied.
- `teke/tests/test_items_profile.py` and data-driven Items surface tests require
  those generated fixtures; their setup errors in a clean archive are prerequisite
  failures, not evidence that the semantic checks themselves failed.

## Focused FST verification

From repository root:

```bash
bash lib/fst/build.sh
python -m pytest -q teke/tests/test_fst_c_header.py
```
