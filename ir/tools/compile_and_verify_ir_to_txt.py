#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compile 27 IR v1 documents and compare output with the Native TXT baseline."""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ir_v1.ir_v1_to_native_txt import compile_directory


def main():
    registry = json.loads((ROOT / "schemas/v1/module_registry.json").read_text(encoding="utf-8"))
    source_dir = ROOT / "recovered/native_inputs"
    ir_dir = ROOT / "build/txt_to_ir_v1_all"
    output_dir = ROOT / "build/ir_to_native_txt_roundtrip"
    expected_hashes = {
        entry["module_id"]: hashlib.sha256((source_dir / entry["txt_file"]).read_bytes()).hexdigest()
        for entry in registry["modules"]
    }
    # Prevent stale outputs from earlier source-faithful runs from being
    # counted as products of the current semantic compiler invocation.
    output_dir.mkdir(parents=True, exist_ok=True)
    for entry in registry["modules"]:
        stale = output_dir / entry["txt_file"]
        if stale.exists():
            stale.unlink()
    compile_report = compile_directory(ir_dir, output_dir, expected_hashes=expected_hashes)
    byte_checks = []
    for entry in registry["modules"]:
        module_id = entry["module_id"]
        source_path = source_dir / entry["txt_file"]
        output_path = output_dir / entry["txt_file"]
        source_bytes = source_path.read_bytes()
        output_bytes = output_path.read_bytes() if output_path.exists() else b""
        byte_checks.append({
            "module_id": module_id,
            "txt_file": entry["txt_file"],
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
            "output_sha256": hashlib.sha256(output_bytes).hexdigest() if output_path.exists() else None,
            "byte_length_source": len(source_bytes),
            "byte_length_output": len(output_bytes) if output_path.exists() else None,
            "byte_identical": source_bytes == output_bytes,
        })
    report = {
        "pipeline": "Native TXT -> Canonical IR v1 -> Native TXT",
        "input_ir_directory": str(ir_dir.relative_to(ROOT)),
        "compiler": compile_report,
        "independent_byte_comparison": {
            "total": len(byte_checks),
            "passed": sum(x["byte_identical"] for x in byte_checks),
            "failed": sum(not x["byte_identical"] for x in byte_checks),
            "modules": byte_checks,
        },
    }
    report_path = output_dir / "run_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "compiler": "%d/%d" % (compile_report["compiled"], compile_report["total_modules"]),
        "sha256_and_bytes": "%d/%d" % (report["independent_byte_comparison"]["passed"], report["independent_byte_comparison"]["total"]),
        "report": str(report_path),
    }, ensure_ascii=False, indent=2))
    return 0 if compile_report["compiled"] == 27 and report["independent_byte_comparison"]["passed"] == 27 else 1


if __name__ == "__main__":
    raise SystemExit(main())
