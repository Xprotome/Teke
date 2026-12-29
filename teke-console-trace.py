#!/usr/bin/env python3
"""子进程 trace wrapper：runpy 执行 target 脚本，cProfile 追踪项目内函数。"""
import cProfile
import os
import pstats
import runpy
import sys
from pathlib import Path


def main():
    if len(sys.argv) < 2:
        print("用法：teke-console-trace.py <target.py> [args...]", file=sys.stderr)
        return 2
    target = sys.argv[1]
    sys.argv = [target] + sys.argv[2:]

    project_root = Path(os.environ.get("TEKE_ROOT", os.getcwd())).resolve()
    prefixes = (
        str(project_root / "teke/src"),
        str(project_root / "ir/src"),
        str(project_root / "lib/fst"),
    )

    def print_stats(prof):
        try:
            stats = pstats.Stats(prof)
        except Exception:
            return
        rows = []
        for (filename, lineno, funcname), (cc, nc, tt, ct, callers) in stats.stats.items():
            if not filename.startswith(prefixes):
                continue
            rows.append((filename, funcname, nc, tt, ct))
        rows.sort(key=lambda x: -x[4])
        print("\n[trace:subprocess]", file=sys.stderr)
        for filename, funcname, nc, tt, ct in rows[:20]:
            try:
                rel = Path(filename).resolve().relative_to(project_root).as_posix()
            except ValueError:
                rel = Path(filename).name
            print(f"    {rel}:{funcname} x {nc} ({ct:.3f}s cum, {tt:.3f}s self)",
                  file=sys.stderr)
        if len(rows) > 20:
            print(f"    ... total {len(rows)} functions, showing top 20", file=sys.stderr)

    prof = cProfile.Profile()
    exit_code = 0
    prof.enable()
    try:
        runpy.run_path(target, run_name="__main__")
    except SystemExit as e:
        exit_code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        prof.disable()
        print_stats(prof)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
