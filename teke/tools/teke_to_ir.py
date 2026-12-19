#!/usr/bin/env python3
"""Import structural Teke module documents into Canonical IR v1."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
from ir_bridge import parse_teke_document, save_ir_document


def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument("--teke-dir",type=Path,required=True)
    ap.add_argument("--out-dir",type=Path,required=True)
    ap.add_argument("--schema-dir",type=Path,default=ROOT/"ir"/"schemas"/"v1")
    ap.add_argument("--format",choices=("tirb","json"),default="tirb",help="IR storage format (default: tirb)")
    args=ap.parse_args()
    args.out_dir.mkdir(parents=True,exist_ok=True)
    results=[]
    for path in sorted(args.teke_dir.glob("*.teke")):
        doc=parse_teke_document(path.read_text(encoding="utf-8"),schema_dir=args.schema_dir)
        out=args.out_dir/(doc["module_id"]+(".ir.tirb" if args.format=="tirb" else ".ir.json"))
        save_ir_document(doc,out,project_root=ROOT)
        results.append({"module_id":doc["module_id"],"records":len(doc["records"]),"output":str(out)})
    report={"bridge_version":"0.2.0-tirb","direction":"Teke -> Canonical IR v1","modules":results,"summary":{"total":len(results),"failed":0}}
    (args.out_dir/"run_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
