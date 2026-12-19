#!/usr/bin/env python3
"""Verify Items IR <-> Teke semantic roundtrips for TXT- and MS-origin data."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parent
sys.path.insert(0, str(PROJECT_ROOT / "teke" / "src"))
from ir_bridge import emit_ir_document, parse_teke_document


def semantic_projection(document):
    return [
        {"identity": record.get("identity"), "semantic": record["semantic"]}
        for record in document["records"]
    ]


def verify(source_path: Path, label: str, schema_dir: Path, out_dir: Path):
    source = json.loads(source_path.read_text(encoding="utf-8"))
    teke_source = emit_ir_document(source, schema_dir=schema_dir)
    rebuilt = parse_teke_document(teke_source, schema_dir=schema_dir)
    expected = semantic_projection(source)
    actual = semantic_projection(rebuilt)
    if expected != actual:
        for index, (a, b) in enumerate(zip(expected, actual)):
            if a != b:
                raise AssertionError("%s Items semantic mismatch at record %d" % (label, index))
        raise AssertionError("%s Items record count mismatch" % label)
    if "source_record" in teke_source or "source_bytes_base64" in teke_source:
        raise AssertionError("Preservation payload leaked into Teke output")
    out_dir.mkdir(parents=True, exist_ok=True)
    teke_path = out_dir / (label + ".teke")
    ir_path = out_dir / (label + ".roundtrip.ir.json")
    teke_path.write_text(teke_source, encoding="utf-8", newline="\n")
    ir_path.write_text(json.dumps(rebuilt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "origin": label,
        "source_ir": str(source_path.relative_to(ROOT)),
        "records": len(source["records"]),
        "teke_bytes": len(teke_source.encode("utf-8")),
        "teke_sha256": hashlib.sha256(teke_source.encode("utf-8")).hexdigest(),
        "semantic_roundtrip": "passed",
        "preservation_emitted": False,
        "teke_output": str(teke_path.relative_to(ROOT)),
        "roundtrip_ir_output": str(ir_path.relative_to(ROOT)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", type=Path, default=ROOT / "build" / "items_ir_teke_roundtrip.json")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "build" / "items_ir_teke_roundtrip")
    args = ap.parse_args()
    schema_dir = ROOT / "schemas" / "v1"
    sources = [
        (ROOT / "build" / "txt_to_ir_v1_all" / "items.ir.json", "txt_origin"),
        (ROOT / "build" / "ms_to_ir_v1_normalized" / "items.ir.json", "ms_origin"),
    ]
    rows = [verify(path, label, schema_dir, args.out_dir) for path, label in sources]
    report = {
        "module_id": "items",
        "bridge": "Canonical IR v1 <-> Teke",
        "modules": rows,
        "summary": {
            "origins": len(rows),
            "passed": sum(row["semantic_roundtrip"] == "passed" for row in rows),
            "records": sum(row["records"] for row in rows),
        },
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0 if report["summary"]["passed"] == 2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
