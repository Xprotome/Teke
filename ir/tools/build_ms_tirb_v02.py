#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build TIRB 0.2 storage files from MSpy/MS-origin Canonical IR v1 documents."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'teke'/'src'))
from tirb.io import save_document,load_document
from tirb.v02 import compare_json

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ir-dir',type=Path,default=ROOT/'ir'/'build'/'ms_to_ir_v1_all')
    ap.add_argument('--out-dir',type=Path,default=ROOT/'ir'/'build'/'ms_tirb')
    args=ap.parse_args(argv)
    args.out_dir.mkdir(parents=True,exist_ok=True)
    rows=[]
    for source in sorted(args.ir_dir.glob('*.ir.json')):
        doc=json.loads(source.read_text(encoding='utf-8'))
        target=args.out_dir/(doc['module_id']+'.tirb')
        info=save_document(doc,target,root=ROOT)
        decoded=load_document(target,root=ROOT)
        if not compare_json(doc,decoded):
            raise SystemExit('strict typed TIRB roundtrip mismatch: '+source.name)
        rows.append({'module':doc['module_id'],'records':len(doc['records']),'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'roundtrip':'PASS'})
        print('%s: %d records, %d bytes, PASS'%(doc['module_id'],len(doc['records']),target.stat().st_size),flush=True)
    report={'pipeline':'MSpy/MS capture -> Canonical IR v1 -> TIRB 0.2','modules':len(rows),'records':sum(x['records'] for x in rows),'bytes':sum(x['bytes'] for x in rows),'roundtrip':'%d/%d PASS'%(sum(x['roundtrip']=='PASS' for x in rows),len(rows)),'items':rows}
    (args.out_dir/'build_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='items'},ensure_ascii=False,indent=2))
    return 0 if rows else 1
if __name__=='__main__': raise SystemExit(main())
