#!/usr/bin/env python3
"""Command-line frontend for the FST C library."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fst_api


def main():
    ap = argparse.ArgumentParser(prog="tk fst")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "json", "dump"):
        p = sub.add_parser(name)
        p.add_argument("file", type=Path)
        if name == "json":
            p.add_argument("--pretty", action="store_true")
    p = sub.add_parser("from-json")
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    a = ap.parse_args()
    try:
        if a.cmd == "check": print(fst_api.check(a.file))
        elif a.cmd == "json": print(fst_api.json_text(a.file, a.pretty))
        elif a.cmd == "dump": print(fst_api.dump(a.file), end="")
        else: print(fst_api.from_json(a.input, a.output))
        return 0
    except Exception as exc:
        print("[FST ERROR] " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
