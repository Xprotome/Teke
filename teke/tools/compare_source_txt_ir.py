#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify NVsource-origin IR and Native-TXT-origin IR through one TXT normalization path."""
from __future__ import annotations
import argparse, json, shutil, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'teke'/'src'),str(ROOT/'teke'/'tools'),str(ROOT/'ir'/'src'),str(ROOT/'lib'/'fst')]
from ir_v1.ms_ir_to_native_txt import compile_ms_directory
from ir_v1.txt_to_ir import txt_to_ir
from ir_bridge import load_ir_document, save_ir_document
from tirb.io import semantic_projection
from report import write_report

SIDECARS=('dialog_states.txt','variables.txt','quick_strings.txt','variable_uses.txt','tag_uses.txt','game_variables.txt','main.bmp','map.txt')

def identity(record):
    return record.get('identity') or (record.get('semantic') or {}).get('id') or {}

def compare(left,right):
    result=[]
    lrecords=left.get('records') or []; rrecords=right.get('records') or []
    left_semantics=semantic_projection(left)['records']; right_semantics=semantic_projection(right)['records']
    count=max(len(lrecords),len(rrecords))
    for i in range(count):
        if i>=len(lrecords): result.append({'index':i,'status':'ADDED_RIGHT'}); continue
        if i>=len(rrecords): result.append({'index':i,'status':'MISSING_RIGHT'}); continue
        a,b=lrecords[i],rrecords[i]
        aid,bid=identity(a),identity(b)
        semantic_equal=left_semantics[i]['semantic']==right_semantics[i]['semantic']
        identity_equal=aid==bid
        if not semantic_equal or not identity_equal:
            result.append({'index':i,'left_id':aid,'right_id':bid,'identity_equal':identity_equal,
                           'semantic_equal':semantic_equal,
                           'left_semantic_keys':sorted((a.get('semantic') or {}).keys()),
                           'right_semantic_keys':sorted((b.get('semantic') or {}).keys()),'status':'DIFFERENT'})
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source_ir',type=Path); ap.add_argument('txt_ir',type=Path); ap.add_argument('out',type=Path)
    ap.add_argument('--sidecar-dir',type=Path,default=ROOT/'vendor'/'Native'); ap.add_argument('--only',action='append',default=[])
    args=ap.parse_args()
    if args.out.exists(): raise SystemExit('output directory already exists: '+str(args.out))
    args.out.mkdir(parents=True)
    generated_txt=args.out/'source_compiled_txt'; generated_txt.mkdir()
    normalized_ir=args.out/'source_normalized_ir'; normalized_ir.mkdir()
    started=time.time()
    build=compile_ms_directory(args.source_ir,generated_txt,registry_path=ROOT/'ir'/'schemas'/'v1'/'module_registry.json')
    sidecars=[]
    for name in SIDECARS:
        src=args.sidecar_dir/name
        if src.is_file(): shutil.copy2(src,generated_txt/name); sidecars.append(name)
    registry=json.loads((ROOT/'ir'/'schemas'/'v1'/'module_registry.json').read_text(encoding='utf-8'))
    rows=[]
    selected=set(args.only or [])
    for entry in registry['modules']:
        module=entry['module_id']
        if selected and module not in selected: continue
        source_normalized=txt_to_ir(generated_txt,module)
        save_ir_document(source_normalized,normalized_ir/(module+'.tirb'),project_root=ROOT,tirb_backend='auto')
        txt_doc=load_ir_document(args.txt_ir/(module+'.tirb') if (args.txt_ir/(module+'.tirb')).is_file() else args.txt_ir/(module+'.ir.json'),project_root=ROOT)
        diffs=compare(source_normalized,txt_doc)
        rows.append({'module':module,'source_records':len(source_normalized.get('records') or []),
                     'txt_records':len(txt_doc.get('records') or []),'different_records':len(diffs),
                     'status':'PASS' if not diffs else 'DIFFERENT','differences':diffs[:100]})
        print('%s %s records=%d differences=%d'%(module,rows[-1]['status'],rows[-1]['source_records'],len(diffs)),flush=True)
    summary={'modules':len(rows),'equal_modules':sum(x['status']=='PASS' for x in rows),
             'different_modules':sum(x['status']!='PASS' for x in rows),
             'source_records':sum(x['source_records'] for x in rows),
             'txt_records':sum(x['txt_records'] for x in rows),
             'different_records':sum(x['different_records'] for x in rows),
             'elapsed_seconds':round(time.time()-started,3)}
    report={'source_ir':str(args.source_ir),'txt_ir':str(args.txt_ir),'generated_txt':str(generated_txt),
            'normalized_ir':str(normalized_ir),'sidecars':sidecars,'build':build,'summary':summary,'modules':rows}
    (args.out/'compare_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    write_report(args.out/'run_report.fst','ir.compare-source-txt','success' if summary['different_modules']==0 else 'partial',
                 duration_ms=int(summary['elapsed_seconds']*1000),input={'source_ir':str(args.source_ir),'txt_ir':str(args.txt_ir)},
                 output={'directory':str(args.out)},summary=summary,details={'sidecars':sidecars},exit_code=0 if summary['different_modules']==0 else 1)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return 0 if summary['different_modules']==0 else 1
if __name__=='__main__': raise SystemExit(main())
