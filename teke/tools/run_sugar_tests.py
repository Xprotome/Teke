#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse + lower teke sugar samples; print native op lists."""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from surface.registry import load_registry, stats
from surface.lower import lower_source, LoweringError
from lang.parse import parse
from lang.tokens import TekeSyntaxError


def main():
    st = stats()
    print("registry", st)
    load_registry(force=True)
    st = stats()
    print("registry after load", st)
    tests = sorted((ROOT / "tests" / "sugar").glob("*.teke"))
    ok = 0
    fail = 0
    for path in tests:
        src = path.read_text(encoding="utf-8")
        print("=" * 60)
        print(path.name)
        try:
            ops = lower_source(src)
            for op in ops:
                print(" ", op)
            print("OK", path.name, "ops", len(ops))
            ok += 1
        except (LoweringError, TekeSyntaxError, Exception) as e:
            print("FAIL", type(e).__name__, e)
            fail += 1
    print("=" * 60)
    print("summary ok", ok, "fail", fail)
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
