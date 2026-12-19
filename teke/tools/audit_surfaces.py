#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit all module Teke surfaces and report quality metrics.

For every module in ``module_surface.PROFILES``:

* IR -> Teke -> IR semantic equality (references compared by build index);
* Teke -> IR -> Native TXT (``byte_exact`` and numeric ``token_equal``);
* readability metrics:
  - unresolved operand markers (``# unresolved``),
  - operations still serialized as JSON (``"opcode"`` inside literals),
  - JSON-looking literal lines and their size,
  - raw IR field names (``*_encoded``) and references without a symbol tag.

Tiers: ``A`` byte-exact hand profile, ``B+`` token-equal hand profile,
``B`` generic with no known noise, ``C`` generic with raw fields / literal
references, ``D`` generic with JSON-serialized operations or large literals.

Usage::

    python teke/tools/audit_surfaces.py
    python teke/tools/audit_surfaces.py --json reports/surface_audit.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

import module_surface as surface  # noqa: E402
from ir_v1.ir_to_txt import compile_document  # noqa: E402
from module_ir import generic  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all"
NATIVE = ROOT / "vendor" / "Native"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")

OPERATION_KEYS = {"opcode", "parameters"}
RAW_FIELD = re.compile(r"^\s+[A-Za-z_][\w]*_encoded\s*=")
JSON_LINE = re.compile(r"=\s*[\[{].*,|^[^#]*\":")
BIG_INT = re.compile(r"[-+]?\d{15,}")


def _is_op_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, dict) and OPERATION_KEYS <= set(item) for item in value
    )


def _count_ops(value: Any) -> int:
    if _is_op_list(value):
        return len(value)
    if isinstance(value, list):
        return sum(_count_ops(item) for item in value)
    if isinstance(value, dict):
        if OPERATION_KEYS <= set(value):
            return 1
        return sum(_count_ops(item) for item in value.values())
    return 0


def _count_locals(value: Any) -> int:
    if _is_op_list(value):
        return sum(
            1
            for operation in value
            for parameter in operation.get("parameters") or []
            if isinstance(parameter, int) and parameter >> 56 == 17
        )
    if isinstance(value, list):
        return sum(_count_locals(item) for item in value)
    if isinstance(value, dict):
        if OPERATION_KEYS <= set(value):
            return sum(
                1
                for parameter in value.get("parameters") or []
                if isinstance(parameter, int) and parameter >> 56 == 17
            )
        return sum(_count_locals(item) for item in value.values())
    return 0


def _literal_refs(value: Any) -> int:
    if isinstance(value, dict):
        if {"domain", "namespace", "name"}.issubset(value):
            return 0 if value.get("namespace") in generic.NAMESPACE_TAG else 1
        return sum(_literal_refs(item) for item in value.values())
    if isinstance(value, list):
        return sum(_literal_refs(item) for item in value)
    return 0


def audit_module(module: str) -> Dict[str, Any]:
    profile = surface.PROFILES[module]
    document = json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
    names, faction_index = surface._factions("items", IR_DIR)
    text = profile.emit_document(document, **({"faction_names": names} if module == "items" else {}))

    parse_kwargs = {"schema_dir": SCHEMA_DIR}
    if module == "items":
        parse_kwargs["faction_index"] = faction_index
    rebuilt = profile.parse_document(text, **parse_kwargs)

    mismatches = 0
    for original, after in zip(document["records"], rebuilt["records"]):
        oi, osem = surface._norm(original)
        ri, rsem = surface._norm(after)
        if oi != ri or osem != rsem:
            mismatches += 1

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / surface._registry()[module]
        compile_document(rebuilt, target)
        expected = (NATIVE / surface._registry()[module]).read_bytes()
        actual = target.read_bytes()
    byte_exact = actual == expected
    token_equal = surface._numeric_lines_equal(actual, expected)

    hand = module in surface.HAND_MODULES
    operations = _count_ops([record.get("semantic") or {} for record in document["records"]])
    local_operands = _count_locals([record.get("semantic") or {} for record in document["records"]])
    literal_references = text.count('"domain":"native"')

    lines = text.splitlines()
    unresolved = sum(1 for line in lines if "# unresolved" in line)
    raw_fields = sum(1 for line in lines if RAW_FIELD.match(line))
    json_lines = [line for line in lines if JSON_LINE.search(line)]
    json_kb = round(sum(len(line.encode("utf-8")) for line in json_lines) / 1024.0, 1)
    ops_in_literals = sum(line.count('"opcode"') for line in lines)
    big_numbers = sum(
        1 for line in lines for token in BIG_INT.findall(line.split("#", 1)[0])
    )

    if mismatches or not token_equal:
        grade = "F"
    elif hand:
        grade = "A" if byte_exact else "B+"
    elif ops_in_literals or json_kb > 1.0:
        grade = "D"
    elif unresolved or literal_references or raw_fields:
        grade = "C"
    else:
        grade = "B"

    return {
        "module": module,
        "tier": "hand" if hand else "generic",
        "records": len(document["records"]),
        "mismatches": mismatches,
        "byte_exact": byte_exact,
        "token_equal": token_equal,
        "teke_bytes": len(text.encode("utf-8")),
        "operations": operations,
        "ops_in_literals": ops_in_literals,
        "local_operands": local_operands,
        "unresolved_markers": unresolved,
        "json_lines": len(json_lines),
        "json_kb": json_kb,
        "raw_fields": raw_fields,
        "big_numbers": big_numbers,
        "literal_references": literal_references,
        "grade": grade,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audit Teke module surfaces")
    ap.add_argument("--json", type=Path, help="write the full report as JSON")
    ap.add_argument("--only", default="", help="comma separated module ids")
    args = ap.parse_args(argv)

    only = [name.strip() for name in args.only.split(",") if name.strip()]
    modules = [m for m in surface.PROFILES if not only or m in only]
    rows = [audit_module(module) for module in modules]

    header = "%-18s %-7s %5s %6s %6s %6s %7s %6s %4s"
    print(header % ("module", "tier", "recs", "ops", "opsjson", "unres", "json_kb", "rawfld", "grd"))
    for row in rows:
        print(
            header % (
                row["module"], row["tier"], row["records"], row["operations"],
                row["ops_in_literals"], row["unresolved_markers"],
                row["json_kb"], row["raw_fields"], row["grade"],
            )
        )

    totals = {
        "modules": len(rows),
        "records": sum(row["records"] for row in rows),
        "mismatches": sum(row["mismatches"] for row in rows),
        "byte_exact": sum(1 for row in rows if row["byte_exact"]),
        "token_equal": sum(1 for row in rows if row["token_equal"]),
        "operations": sum(row["operations"] for row in rows),
        "ops_in_literals": sum(row["ops_in_literals"] for row in rows),
        "unresolved_markers": sum(row["unresolved_markers"] for row in rows),
        "local_operands": sum(row["local_operands"] for row in rows),
        "json_kb": round(sum(row["json_kb"] for row in rows), 1),
        "raw_fields": sum(row["raw_fields"] for row in rows),
        "big_numbers": sum(row["big_numbers"] for row in rows),
        "literal_references": sum(row["literal_references"] for row in rows),
        "grades": {g: sum(1 for row in rows if row["grade"] == g) for g in ("A", "B+", "B", "C", "D", "F")},
    }
    print()
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps({"modules": rows, "totals": totals}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("wrote", args.json)
    return 0 if totals["mismatches"] == 0 and totals["token_equal"] == totals["modules"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
