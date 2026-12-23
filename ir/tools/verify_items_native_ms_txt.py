# -*- coding: utf-8 -*-
"""Rebuild and verify the Native Items MS/TXT -> IR acceptance slice."""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ir_v1.txt_to_ir_v1 import txt_to_ir
from ir_v1.ms_to_ir_v1 import build_document, decode
from ir_v1.ms_ir_to_native_txt import NativeBuildContext, normalize_ms_document
from ir_v1.ir_v1_to_native_txt import compile_document



def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _resource_name_document(module_id):
    """Build only the name registry needed for Items' typed operation operands."""
    capture_path = ROOT / "build" / "ms_source_capture" / (module_id + ".json.gz")
    with gzip.open(capture_path, "rt", encoding="utf-8") as stream:
        capture = json.load(stream)
    rows = decode(capture["data"])
    return {
        "records": [
            {"identity": {"name": str(row[0])}}
            for row in rows
            if isinstance(row, (list, tuple)) and row
        ]
    }


def _txt_operation_names_to_codes(document, name_to_code):
    result = copy.deepcopy(document)
    for record in result["records"]:
        semantic = record.get("semantic") or {}
        for trigger in semantic.get("triggers", []):
            operations = []
            for operation in trigger.get("operations", []):
                name = operation["opcode"]
                if name not in name_to_code:
                    raise ValueError("Items TXT operation missing from Catalogue: " + name)
                operations.append({
                    "opcode": "opcode_%d" % name_to_code[name],
                    "parameters": operation.get("parameters", []),
                    "source_order": operation.get("source_order", len(operations)),
                })
            trigger["operations"] = operations
    return result


def run():
    registry = _load_json(ROOT / "schemas" / "v1" / "module_registry.json")
    entry = next(item for item in registry["modules"] if item["module_id"] == "items")
    native_txt = ROOT.parent / "vendor" / "Native" / entry["txt_file"]

    txt_document = txt_to_ir(native_txt.parent, "items")
    ms_document = build_document(entry)

    # Items' operations refer to scripts, tableaus, sounds and particle systems.
    # These registries are built from their captured Native source containers;
    # their operation bodies are intentionally not loaded into the Items context.
    documents = {"items": ms_document}
    for module_id in ("scripts", "tableaus", "sounds", "particle_systems"):
        documents[module_id] = _resource_name_document(module_id)
    context = NativeBuildContext(documents)
    ms_normalized = normalize_ms_document("items", ms_document, context)

    # Schema validation for raw MS IR, normalized MS IR and TXT-origin IR.
    import fastjsonschema
    schema = _load_json(ROOT / "schemas" / "v1" / "items.schema.json")
    validator = fastjsonschema.compile(schema)
    validator(txt_document)
    validator(ms_document)
    validator(ms_normalized)

    # Persist the three rebuilt Items IR artifacts so this acceptance slice can
    # be consumed directly by the Teke bridge and inspected independently.
    (ROOT / "build" / "txt_to_ir_v1_all" / "json_compat").mkdir(parents=True, exist_ok=True)
    (ROOT / "build" / "ms_to_ir_v1_all" / "json_compat").mkdir(parents=True, exist_ok=True)
    (ROOT / "build" / "ms_to_ir_v1_normalized").mkdir(parents=True, exist_ok=True)
    (ROOT / "build" / "txt_to_ir_v1_all" / "json_compat" / "items.ir.json").write_text(
        json.dumps(txt_document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (ROOT / "build" / "ms_to_ir_v1_all" / "json_compat" / "items.ir.json").write_text(
        json.dumps(ms_document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (ROOT / "build" / "ms_to_ir_v1_normalized" / "items.ir.json").write_text(
        json.dumps(ms_normalized, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    # Normalize TXT's catalogue names to the same numeric opcode labels emitted
    # by the MS NativeBuildContext. Operands remain exact compiled Native values.
    catalogue_candidates = (
        ROOT / "recovered" / "v0.4_workspace" / "source_project" / "teke" / "src" / "ms" / "data" / "operations.json.gz",
        ROOT.parent / "teke" / "src" / "ms" / "data" / "operations.json.gz",
        ROOT.parent / "teke" / "catalogue" / "operations.json.gz",
    )
    catalogue_path = next((p for p in catalogue_candidates if p.is_file()), None)
    if catalogue_path is None:
        raise FileNotFoundError("authoritative operations.json.gz not found; checked: " + ", ".join(map(str, catalogue_candidates)))
    with gzip.open(catalogue_path, "rt", encoding="utf-8") as stream:
        catalogue = json.load(stream)
    name_to_code = {}
    for name, metadata in catalogue.items():
        for raw_code in metadata.get("opcode_csv", []):
            try:
                code = int(raw_code)
                name_to_code[name] = code
                if metadata.get("teke_name"):
                    name_to_code[str(metadata["teke_name"])] = code
            except (TypeError, ValueError):
                pass
    txt_comparable = _txt_operation_names_to_codes(txt_document, name_to_code)

    mismatches = []
    for index, (ms_record, txt_record) in enumerate(zip(ms_normalized["records"], txt_comparable["records"])):
        if ms_record.get("semantic") != txt_record.get("semantic"):
            mismatches.append(index)

    output_dir = ROOT / "build" / "items_roundtrip"
    output_dir.mkdir(parents=True, exist_ok=True)
    txt_output = output_dir / "items_from_txt_ir.txt"
    ms_output = output_dir / "items_from_ms_ir.txt"
    txt_result = compile_document(txt_document, txt_output)
    ms_result = compile_document(ms_normalized, ms_output)
    native_bytes = native_txt.read_bytes()
    native_hash = hashlib.sha256(native_bytes).hexdigest()

    # Prove the compiler does not use the embedded TXT byte snapshot.
    txt_without_snapshot = copy.deepcopy(txt_document)
    for key in ("source_bytes_base64", "source_bytes_length"):
        txt_without_snapshot["preservation"].pop(key, None)
    txt_no_snapshot_output = output_dir / "items_from_txt_ir_without_source_bytes.txt"
    txt_no_snapshot_result = compile_document(txt_without_snapshot, txt_no_snapshot_output)

    # Prove the MS writer does not use source_record payloads; the required
    # Preservation shape remains present but contains no raw source payload.
    ms_without_raw = copy.deepcopy(ms_normalized)
    for record in ms_without_raw["records"]:
        preservation = record.setdefault("preservation", {})
        preservation.update({
            "source_record": None,
            "source_line": None,
            "source_record_index": None,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": [],
        })
    ms_no_raw_output = output_dir / "items_from_ms_ir_without_raw_source_record.txt"
    ms_no_raw_result = compile_document(ms_without_raw, ms_no_raw_output)

    report = {
        "module_id": "items",
        "record_count_txt": len(txt_document["records"]),
        "record_count_ms": len(ms_document["records"]),
        "schema_validated": {
            "txt_origin": True,
            "ms_raw": True,
            "ms_normalized": True,
        },
        "semantic_equal_records": len(ms_normalized["records"]) - len(mismatches),
        "semantic_mismatch_indices": mismatches,
        "native_txt": {
            "path": str(native_txt.relative_to(ROOT.parent)),
            "bytes": len(native_bytes),
            "sha256": native_hash,
        },
        "compilation": {
            "txt_origin": {"sha256": txt_result["sha256"], "byte_exact": txt_output.read_bytes() == native_bytes},
            "ms_origin": {"sha256": ms_result["sha256"], "byte_exact": ms_output.read_bytes() == native_bytes},
            "txt_without_source_bytes": {"sha256": txt_no_snapshot_result["sha256"], "byte_exact": txt_no_snapshot_output.read_bytes() == native_bytes},
            "ms_without_raw_source_record": {"sha256": ms_no_raw_result["sha256"], "byte_exact": ms_no_raw_output.read_bytes() == native_bytes},
        },
        "notes": [
            "MS item_stats packed integer was decoded using the Native header_items bit layout.",
            "MS mesh pair values were normalized to named mesh/flags objects.",
            "MS operation operands were bound using the captured Native resource name registries and NativeBuildContext.",
            "TXT operation names were compared against the existing Operations Catalogue; no replacement Catalogue was generated.",
            "MS mesh token edge whitespace is represented by mesh_flag_gap_spaces; original source_record remains in Preservation.",
        ],
    }
    report_path = ROOT / "build" / "items_ms_txt_semantic_acceptance.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if mismatches:
        raise AssertionError("Items semantic mismatch at records: %r" % mismatches)
    if not all(item["byte_exact"] for item in report["compilation"].values()):
        raise AssertionError("Items compiled TXT does not match Native input byte-for-byte")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    run()
