#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare Canonical IR directories by module, record identity and semantic payload."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'teke'/'src'),str(ROOT/'ir'/'src')]
from ir_bridge import load_ir_document
from tirb.io import semantic_projection

def load_dir(path):
    files=sorted(path.glob('*.tirb')) or sorted(path.glob('*.ir.json'))
    if not files: raise SystemExit('no TIRB or JSON IR documents in '+str(path))
    out={}
    for file in files:
        doc=load_ir_document(file,project_root=ROOT)
        out[doc['module_id']]=doc
    return out

def key(record,index):
    ident=record.get('identity') or (record.get('semantic') or {}).get('id') or {}
    return str(ident.get('build_index') if ident.get('build_index') is not None else ident.get('name') or 'index:%d'%index)

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('left',type=Path); ap.add_argument('right',type=Path); ap.add_argument('--out',type=Path)
    a=ap.parse_args(); left,right=load_dir(a.left),load_dir(a.right); rows=[]
    for module in sorted(set(left)|set(right)):
        l=left.get(module); r=right.get(module)
        if l is None or r is None:
            rows.append({'module':module,'status':'MISSING_LEFT' if l is None else 'MISSING_RIGHT','left_records':len((l or {}).get('records',[])),'right_records':len((r or {}).get('records',[]))}); continue
        lp=semantic_projection(l); rp=semantic_projection(r)
        li={key(x,i):(x,lp['records'][i]) for i,x in enumerate(l.get('records',[]))}
        ri={key(x,i):(x,rp['records'][i]) for i,x in enumerate(r.get('records',[]))}
        added=sorted(set(ri)-set(li)); removed=sorted(set(li)-set(ri)); changed=[]
        for name in sorted(set(li)&set(ri)):
            left_record,left_semantic=li[name]; right_record,right_semantic=ri[name]
            if left_semantic != right_semantic or left_record.get('identity') != right_record.get('identity'):
                changed.append({'record':name,'identity_equal':left_record.get('identity')==right_record.get('identity'),'semantic_equal':left_semantic==right_semantic,'semantic_diff_keys':sorted(key for key in set((left_semantic or {}).get('semantic') or {})|set((right_semantic or {}).get('semantic') or {}) if ((left_semantic or {}).get('semantic') or {}).get(key)!=((right_semantic or {}).get('semantic') or {}).get(key))})
        rows.append({'module':module,'left_records':len(li),'right_records':len(ri),'added':added,'removed':removed,'changed':changed,'status':'PASS' if not added and not removed and not changed else 'DIFFERENT'})
    report={'left':str(a.left),'right':str(a.right),'modules':rows,'summary':{'modules':len(rows),'equal_modules':sum(x['status']=='PASS' for x in rows),'different_modules':sum(x['status']!='PASS' for x in rows),'added':sum(len(x.get('added',[])) for x in rows),'removed':sum(len(x.get('removed',[])) for x in rows),'changed':sum(len(x.get('changed',[])) for x in rows)}}
    payload=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
    if a.out: a.out.parent.mkdir(parents=True,exist_ok=True); a.out.write_text(payload,encoding='utf-8')
    print(payload,end=''); return 0 if report['summary']['different_modules']==0 else 1
if __name__=='__main__': raise SystemExit(main())
