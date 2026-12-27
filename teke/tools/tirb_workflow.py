#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Console-owned Canonical IR <-> TIRB and Teke round-trip workflows."""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "teke" / "src"), str(ROOT / "ir" / "src"), str(ROOT / "lib" / "fst")]
from ir_bridge import load_ir_document, save_ir_document, emit_ir_document, parse_teke_document, _validate_document
from tirb.io import assert_semantic_equal, semantic_projection
from report import write_report


def documents_in(directory: Path, only=None):
    files = sorted(directory.glob("*.tirb"))
    if not files:
        files = sorted(directory.glob("*.ir.json"))
    if not files:
        raise SystemExit("IR directory contains neither *.tirb nor compatibility *.ir.json: %s" % directory)

    # Canonical IR files are named <module_id>.tirb / <module_id>.ir.json.
    # Filter by that stable filename convention before parsing and schema validation.
    selected = set(only or [])
    if selected:
        files = [path for path in files if (
            path.stem if path.name.endswith(".tirb") else path.name[:-len(".ir.json")]
        ) in selected]

    for path in files:
        yield path, load_ir_document(path, project_root=ROOT, schema_dir=ROOT / "ir" / "schemas" / "v1")


def build(args):
    started = time.time(); rows = []; args.out.mkdir(parents=True, exist_ok=True)
    selected = set(args.only or [])
    for src, doc in documents_in(args.input, selected):
        name = str(doc["module_id"])
        if selected and name not in selected:
            continue
        target = args.out / (name + ".tirb")
        save_ir_document(doc, target, project_root=ROOT, tirb_backend=args.backend)
        restored = load_ir_document(target, project_root=ROOT, schema_dir=ROOT / "ir" / "schemas" / "v1")
        if restored != doc:
            raise SystemExit("lossless TIRB round-trip mismatch: %s" % name)
        rows.append({"module": name, "records": len(doc.get("records") or []), "input": str(src), "output": str(target), "bytes": target.stat().st_size, "status": "PASS"})
        print("%s PASS records=%d" % (name, len(doc.get("records") or [])), flush=True)
    duration = int((time.time() - started) * 1000)
    write_report(args.out / "run_report.fst", "ir.tirb-build", "success", duration_ms=duration,
                 input={"directory": str(args.input)}, output={"directory": str(args.out)},
                 summary={"modules": len(rows), "records": sum(x["records"] for x in rows)}, details={"modules": rows}, exit_code=0)
    print(json.dumps({"modules": len(rows), "records": sum(x["records"] for x in rows), "duration_ms": duration, "output": str(args.out)}, ensure_ascii=False, indent=2))


def _emit_roundtrip_teke(document):
    """Emit a module-specific Teke surface when generic IR omits document data."""
    if document.get("module_id") == "sounds":
        from module_ir import sounds
        return sounds.emit_document(document)
    return emit_ir_document(document, schema_dir=ROOT / "ir" / "schemas" / "v1")


def _parse_roundtrip_teke(module_id, source):
    """Parse the matching module-specific Teke surface."""
    schema_dir = ROOT / "ir" / "schemas" / "v1"
    if module_id == "sounds":
        from module_ir import sounds
        document = sounds.parse_document(source)
        _validate_document(document, schema_dir)
        return document
    return parse_teke_document(source, schema_dir=schema_dir)


def roundtrip(args):
    started = time.time(); rows = []; args.out.mkdir(parents=True, exist_ok=True)
    selected = set(args.only or [])
    for src, doc in documents_in(args.input, selected):
        name = str(doc["module_id"])
        if selected and name not in selected:
            continue
        teke_text = _emit_roundtrip_teke(doc)
        teke_path = args.out / (name + ".teke")
        teke_path.write_text(teke_text, encoding="utf-8")
        parsed = _parse_roundtrip_teke(name, teke_text)
        if name == "sounds":
            source_samples = (doc.get("preservation") or {}).get("sound_samples")
            parsed_samples = (parsed.get("preservation") or {}).get("sound_samples")
            if source_samples != parsed_samples:
                raise SystemExit("sounds Teke round-trip lost sound_samples table")
        try:
            assert_semantic_equal(doc, parsed)
        except Exception as exc:
            mismatches=[]
            left_projection=semantic_projection(doc); right_projection=semantic_projection(parsed)
            for index,(left_record,right_record) in enumerate(zip(doc.get("records") or [],parsed.get("records") or [])):
                if left_record.get("identity") != right_record.get("identity") or left_record.get("semantic") != right_record.get("semantic"):
                    mismatches.append({"index":index,"left_identity":left_record.get("identity"),"right_identity":right_record.get("identity"),
                                       "semantic_differences":{key:{"left":str((left_record.get("semantic") or {}).get(key))[:500],"right":str((right_record.get("semantic") or {}).get(key))[:500]}
                                                               for key in sorted(set(left_record.get("semantic") or {})|set(right_record.get("semantic") or {}))
                                                               if (left_record.get("semantic") or {}).get(key)!=(right_record.get("semantic") or {}).get(key)},
                                       "semantic_equal":left_record.get("semantic")==right_record.get("semantic"),
                                       "normalized_semantic_equal":left_projection["records"][index]["semantic"]==right_projection["records"][index]["semantic"],
                                       "normalized_left":str(left_projection["records"][index]["semantic"])[:600],
                                       "normalized_right":str(right_projection["records"][index]["semantic"])[:600]})
                    if len(mismatches)>=5: break
            raise SystemExit("%s Teke semantic round-trip mismatch: %s; first differences=%s"%(name,exc,json.dumps(mismatches,ensure_ascii=False)))
        target = args.out / (name + ".tirb")
        save_ir_document(parsed, target, project_root=ROOT, tirb_backend=args.backend)
        restored = load_ir_document(target, project_root=ROOT, schema_dir=ROOT / "ir" / "schemas" / "v1")
        assert_semantic_equal(doc, restored)
        if name == "sounds":
            source_samples = (doc.get("preservation") or {}).get("sound_samples")
            restored_samples = (restored.get("preservation") or {}).get("sound_samples")
            if source_samples != restored_samples:
                raise SystemExit("sounds TIRB round-trip lost sound_samples table")
        rows.append({"module": name, "records": len(doc.get("records") or []), "input": str(src), "teke": str(teke_path), "tirb": str(target), "status": "PASS"})
        print("%s PASS records=%d" % (name, len(doc.get("records") or [])), flush=True)
    duration = int((time.time() - started) * 1000)
    write_report(args.out / "run_report.fst", "ir.tirb-teke-roundtrip", "success", duration_ms=duration,
                 input={"directory": str(args.input)}, output={"directory": str(args.out)},
                 summary={"modules": len(rows), "records": sum(x["records"] for x in rows)}, details={"modules": rows}, exit_code=0)
    print(json.dumps({"modules": len(rows), "records": sum(x["records"] for x in rows), "duration_ms": duration, "output": str(args.out)}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__); sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("build", build), ("roundtrip", roundtrip)):
        p = sub.add_parser(name); p.add_argument("input", type=Path); p.add_argument("out", type=Path)
        p.add_argument("--backend", choices=("auto", "python"), default="auto")
        p.add_argument("--only", action="append", default=[], help="module id; repeat to select multiple modules")
        p.set_defaults(func=func)
    args = ap.parse_args(); args.func(args)

if __name__ == "__main__":
    main()
