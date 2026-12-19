#!/usr/bin/env python3
"""Rebuild all 27 Canonical IR v1 modules from Native TXT inputs."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from ir_v1.txt_to_ir_v1 import txt_to_ir

def main():
    registry=json.loads((ROOT/"schemas"/"v1"/"module_registry.json").read_text(encoding="utf-8"))
    source=ROOT/"recovered"/"native_inputs"
    out=ROOT/"build"/"txt_to_ir_v1_all"
    out.mkdir(parents=True,exist_ok=True)
    for p in out.glob("*.ir.json"):
        p.unlink()
    rows=[]; failures=[]; start=time.time()
    for entry in registry["modules"]:
        mid=entry["module_id"]
        try:
            doc=txt_to_ir(source,mid)
            target=out/(mid+".ir.json")
            target.write_text(json.dumps(doc,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
            rows.append({"module_id":mid,"record_count":len(doc["records"]),"output":str(target.relative_to(ROOT))})
            print(mid,"ok",len(doc["records"]),flush=True)
        except Exception as exc:
            failures.append({"module_id":mid,"error":"%s: %s"%(type(exc).__name__,exc)})
            print(mid,"FAILED",failures[-1]["error"],flush=True)
    report={"pipeline":"Native TXT -> Canonical IR v1","modules":rows,"failures":failures,"summary":{"total":len(registry["modules"]),"passed":len(rows),"failed":len(failures),"records":sum(x["record_count"] for x in rows),"elapsed_seconds":round(time.time()-start,3)}}
    (out/"run_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))
    return 0 if len(rows)==27 and not failures else 1
if __name__=="__main__": raise SystemExit(main())
