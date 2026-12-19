#!/usr/bin/env python3
"""Convert a legacy JSON report or captured command log into teke.report.v1."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from report import json_to_report, write_report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tool", required=True)
    ap.add_argument("--status", choices=("success", "failed", "partial", "cancelled"), required=True)
    ap.add_argument("--exit-code", type=int, default=0)
    args = ap.parse_args()
    if args.json:
        json_to_report(args.json, args.out, tool=args.tool, status=args.status, exit_code=args.exit_code)
    else:
        lines = args.log.read_text(encoding="utf-8", errors="replace").splitlines() if args.log else []
        items = [{"level": "info", "code": "tool_output", "message": line[:2000]} for line in lines[-200:]]
        write_report(args.out, args.tool, args.status, exit_code=args.exit_code,
                     summary={"output_lines": len(lines)}, items=items)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
