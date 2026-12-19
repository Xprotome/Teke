#!/usr/bin/env python3
"""Emit Canonical IR v1 module documents as structural Teke files."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
from ir_bridge import emit_ir_document, load_ir_document


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ir-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--schema-dir", type=Path, default=ROOT / "ir" / "schemas" / "v1")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results=[]
    inputs = sorted(args.ir_dir.glob("*.tirb")) + sorted(args.ir_dir.glob("*.ir.json"))
    for path in inputs:
        if path.name == "run_report.json":
            continue
        doc=load_ir_document(path, project_root=ROOT, schema_dir=args.schema_dir)
        text=emit_ir_document(doc, schema_dir=args.schema_dir)
        out=args.out_dir/(doc["module_id"]+".teke")
        out.write_text(text,encoding="utf-8",newline="\n")
        results.append({"module_id":doc["module_id"],"records":len(doc["records"]),"output":str(out),"bytes":len(text.encode("utf-8"))})
    report={"bridge_version":"0.2.0-tirb","direction":"Canonical IR v1 -> Teke","modules":results,"summary":{"total":len(results),"failed":0}}
    (args.out_dir/"run_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
