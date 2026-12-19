#!/usr/bin/env python3
"""Full-module semantic roundtrip acceptance for Canonical IR <-> Teke."""
from __future__ import annotations
import argparse, json, sys, hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"teke"/"src"))
from ir_bridge import emit_ir_document, parse_teke_document


def walk(value):
    if isinstance(value,dict):
        yield value
        for v in value.values(): yield from walk(v)
    elif isinstance(value,list):
        for v in value: yield from walk(v)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--ir-dir",type=Path,required=True)
    ap.add_argument("--schema-dir",type=Path,default=ROOT/"schemas"/"v1")
    ap.add_argument("--source-label",default="unspecified")
    ap.add_argument("--report",type=Path,required=True)
    ap.add_argument("--teke-out-dir",type=Path)
    ap.add_argument("--ir-out-dir",type=Path)
    ap.add_argument("--check-teke-text-roundtrip", action="store_true",
                     help="also re-emit parsed IR and compare canonical Teke text; slower for large MS modules")
    args=ap.parse_args()
    if args.teke_out_dir: args.teke_out_dir.mkdir(parents=True,exist_ok=True)
    if args.ir_out_dir: args.ir_out_dir.mkdir(parents=True,exist_ok=True)
    modules=[]
    for path in sorted(args.ir_dir.glob("*.ir.json")):
        doc=json.loads(path.read_text(encoding="utf-8"))
        text=emit_ir_document(doc,schema_dir=args.schema_dir)
        rebuilt=parse_teke_document(text,schema_dir=args.schema_dir)
        re_emitted=emit_ir_document(rebuilt,schema_dir=args.schema_dir) if args.check_teke_text_roundtrip else None
        diffs=[]
        if doc["module_id"] != rebuilt["module_id"]: diffs.append("module_id")
        if len(doc["records"]) != len(rebuilt["records"]): diffs.append("record_count")
        for i,(a,b) in enumerate(zip(doc["records"],rebuilt["records"])):
            if a.get("identity") != b.get("identity"): diffs.append("records[%d].identity"%i)
            if a.get("semantic") != b.get("semantic"): diffs.append("records[%d].semantic"%i)
        ops=[x for x in walk(doc["records"]) if {"opcode","parameters","source_order"}.issubset(x)]
        resource_refs=[x for x in walk(doc["records"]) if {"domain","namespace","name"}.issubset(x) and set(x).issubset({"domain","namespace","name","build_index"})]
        row={"module_id":doc["module_id"],"record_count":len(doc["records"]),"teke_utf8_bytes":len(text.encode("utf-8")),"teke_sha256":hashlib.sha256(text.encode("utf-8")).hexdigest(),"operation_count":len(ops),"resource_ref_count":len(resource_refs),"semantic_roundtrip":"passed" if not diffs else "failed","differences":diffs[:100]}
        if args.check_teke_text_roundtrip:
            row["teke_text_roundtrip"] = "passed" if re_emitted == text else "failed"
            if re_emitted != text:
                row["teke_text_difference"] = "canonical re-emission differs from source Teke text"
        modules.append(row)
        if args.teke_out_dir:
            (args.teke_out_dir/(doc["module_id"]+".teke")).write_text(text,encoding="utf-8",newline="\n")
        if args.ir_out_dir:
            (args.ir_out_dir/(doc["module_id"]+".ir.json")).write_text(json.dumps(rebuilt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("%s %s records=%d operations=%d refs=%d"%(row["module_id"],row["semantic_roundtrip"],row["record_count"],row["operation_count"],row["resource_ref_count"]),flush=True)
    report={"bridge_version":"0.1.0","source_label":args.source_label,"source_ir_dir":str(args.ir_dir),"modules":modules,"summary":{"total":len(modules),"passed":sum(x["semantic_roundtrip"]=="passed" for x in modules),"failed":sum(x["semantic_roundtrip"]!="passed" or x.get("teke_text_roundtrip", "passed")!="passed" for x in modules),"records":sum(x["record_count"] for x in modules),"operations":sum(x["operation_count"] for x in modules),"resource_refs":sum(x["resource_ref_count"] for x in modules)}}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))
    return 0 if report["summary"]["total"]==27 and report["summary"]["failed"]==0 else 1

if __name__=="__main__": raise SystemExit(main())
