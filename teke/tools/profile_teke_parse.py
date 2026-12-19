#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Function-level timing for Teke -> IR; writes a JSON timing report."""
from __future__ import annotations
import argparse, json, sys, time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from translate.teke_to_ir import parse_teke
from lang.parse import Parser
from module_ir import block_codec, operations, generic
from surface import operator_map
from ir_v1 import operands

STATS = defaultdict(lambda: {"calls": 0, "seconds": 0.0})

def instrument(owner, name, label=None):
    original = getattr(owner, name)
    key = label or name
    def measured(*args, **kwargs):
        start = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            item = STATS[key]
            item["calls"] += 1
            item["seconds"] += time.perf_counter() - start
    setattr(owner, name, measured)

# Inclusive timings: nested rows overlap; do not sum them as independent phases.
instrument(Parser, "__init__", "Parser.__init__")
instrument(generic.GenericProfile, "_parse_mapping", "GenericProfile._parse_mapping")
instrument(generic.GenericProfile, "_finalize_ir", "GenericProfile._finalize_ir")
instrument(block_codec, "parse_operations", "block_codec.parse_operations")
instrument(operations, "parse_operation", "operations.parse_operation")
instrument(operator_map, "match_surface_line", "operator_map.match_surface_line")
instrument(operator_map, "match_condition_atom", "operator_map.match_condition_atom")
instrument(operands.OperandCodec, "encode", "OperandCodec.encode")

parser = argparse.ArgumentParser()
parser.add_argument("--module", required=True)
parser.add_argument("--teke", type=Path, required=True)
parser.add_argument("--ir-dir", type=Path, default=ROOT / "ir" / "build" / "txt_to_ir_v1_all")
parser.add_argument("--schema-dir", type=Path, default=ROOT / "ir" / "schemas" / "v1")
parser.add_argument("--out", type=Path)
args = parser.parse_args()
source = args.teke.read_text(encoding="utf-8")
start = time.perf_counter()
document = parse_teke(args.module, source, ir_dir=args.ir_dir, schema_dir=args.schema_dir)
wall = time.perf_counter() - start
report = {
    "module": args.module,
    "source": str(args.teke),
    "source_bytes": len(source.encode("utf-8")),
    "source_lines": len(source.splitlines()),
    "record_count": len(document.get("records", [])),
    "wall_seconds": wall,
    "timings_inclusive": {k: {**v, "avg_ms": (v["seconds"] / v["calls"] * 1000 if v["calls"] else 0)} for k, v in sorted(STATS.items(), key=lambda kv: -kv[1]["seconds"])},
    "note": "Function timings are inclusive and nested; do not sum them. Instrumentation adds overhead. Compare runs using the same interpreter and environment.",
}
rendered = json.dumps(report, ensure_ascii=False, indent=2)
print(rendered)
if args.out:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered + "\n", encoding="utf-8")
