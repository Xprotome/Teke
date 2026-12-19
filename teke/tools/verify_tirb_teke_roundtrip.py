#!/usr/bin/env python3
"""Verify TIRB 0.2 -> Teke -> Canonical IR v1 -> TIRB 0.2 semantic roundtrip."""
from __future__ import annotations
import argparse, json, sys, time, gc
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'teke'/'src'))
from ir_bridge import load_ir_document, save_ir_document, emit_ir_document, parse_teke_document
from tirb.io import assert_semantic_equal

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--tirb-dir',type=Path,required=True)
    ap.add_argument('--out-dir',type=Path,required=True)
    ap.add_argument('--schema-dir',type=Path,default=ROOT/'ir'/'schemas'/'v1')
    ap.add_argument('--report',type=Path)
    args=ap.parse_args(); args.out_dir.mkdir(parents=True,exist_ok=True)
    rows=[]; started=time.time()
    for path in sorted(args.tirb_dir.glob('*.tirb')):
        t0=time.time(); doc=load_ir_document(path,project_root=ROOT,schema_dir=args.schema_dir)
        teke=emit_ir_document(doc,schema_dir=args.schema_dir)
        rebuilt=parse_teke_document(teke,schema_dir=args.schema_dir)
        assert_semantic_equal(doc,rebuilt)
        out=args.out_dir/(doc['module_id']+'.ir.tirb'); stats=save_ir_document(rebuilt,out,project_root=ROOT)
        assert_semantic_equal(doc,load_ir_document(out,project_root=ROOT,schema_dir=args.schema_dir))
        row={'module_id':doc['module_id'],'record_count':len(doc['records']),'input_bytes':path.stat().st_size,'teke_bytes':len(teke.encode('utf-8')),'output_tirb_bytes':out.stat().st_size,'status':'PASS','elapsed_sec':round(time.time()-t0,3)}
        rows.append(row); print('%s PASS records=%d'%(row['module_id'],row['record_count']),flush=True)
        del doc, teke, rebuilt
        gc.collect()
    report={'format':'TIRB 0.2','direction':'TIRB -> Canonical IR v1 -> Teke -> Canonical IR v1 -> TIRB','modules':rows,'summary':{'modules':len(rows),'passed':sum(x['status']=='PASS' for x in rows),'failed':sum(x['status']!='PASS' for x in rows),'records':sum(x['record_count'] for x in rows),'elapsed_sec':round(time.time()-started,3)}}
    target=args.report or args.out_dir/'roundtrip_report.json'; target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report['summary'],ensure_ascii=False)); return 0 if report['summary']['failed']==0 else 1
if __name__=='__main__': raise SystemExit(main())
