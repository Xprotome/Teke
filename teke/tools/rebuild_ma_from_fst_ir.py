#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild a routed MA tree from Canonical TXT-origin IR and an existing FST v3."""
from __future__ import annotations
import argparse, json, shutil, sys
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'teke'/'src'),str(ROOT/'teke'/'tools'),str(ROOT/'ir'/'src')]
import ma_compile
from ma import layout as ma_fst
from translate import profiles
from ir_bridge import load_ir_document

def split_blocks(text,module):
    lines=text.splitlines()
    ri=next(i for i,x in enumerate(lines) if x.rstrip()==module+':')
    root='\n'.join(lines[:ri+1]); blocks=[]; cur=[]
    for line in lines[ri+1:]:
        if line.startswith('    ') and not line.startswith('        '):
            if cur: blocks.append('\n'.join(cur))
            cur=[line]
        elif cur: cur.append(line)
    if cur: blocks.append('\n'.join(cur))
    return root,blocks

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--ir-dir',type=Path,default=ROOT/'ir'/'build'/'txt_to_ir_v1_all')
    ap.add_argument('--fst',type=Path,default=ROOT/'MAteketree'/'module_architecture.fst')
    ap.add_argument('--out',type=Path,default=ROOT/'MAteketree')
    args=ap.parse_args()
    fst=ma_fst.read(args.fst)
    def load_doc(module):
        tirb_path=args.ir_dir/(module+'.tirb')
        json_path=args.ir_dir/(module+'.ir.json')
        source=tirb_path if tirb_path.is_file() else json_path
        return load_ir_document(source,project_root=ROOT)
    report=[]
    for entry in fst['modules']:
        module=entry['module']; doc=load_doc(module)
        profile=profiles.PROFILES[module]
        text=profiles.emit_document(module,doc,ir_dir=args.ir_dir)
        root,blocks=split_blocks(text,module)
        if module=='sounds':
            # The sound sample table is a shared FST definition, not a sound record.
            blocks=[b for b in blocks if not b.lstrip().startswith('sound_samples:')]
        routes=entry['records']
        if len(routes)<len(blocks):
            raise SystemExit('%s FST has fewer routes than Native IR records: Teke=%d FST=%d'%(module,len(blocks),len(routes)))
        # Routes after the Native IR record range belong to independent Mod Packs.
        # Preserve those external files and only rewrite the Native base paths.
        by_path=defaultdict(list)
        for block,route in zip(blocks,routes[:len(blocks)]): by_path[route['path']].append(block)
        for rel,items in by_path.items():
            target=args.out/rel; target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(root+'\n'+'\n'.join(items)+'\n',encoding='utf-8',newline='\n')
        report.append({'module':module,'records':len(blocks),'files':len(by_path)})
    for definition in fst.get('definitions') or []:
        module=definition['module']; kind=definition['kind']; doc=load_doc(module)
        profile=profiles.PROFILES[module]
        if module=='troops' and kind=='face_keys': txt=profile.emit_face_keys(doc)
        elif module=='sounds' and kind=='sound_samples': txt=profile.emit_sound_samples(doc)
        else: raise SystemExit('unsupported definition %r'%definition)
        target=args.out/definition['path']; target.parent.mkdir(parents=True,exist_ok=True); target.write_text(txt,encoding='utf-8',newline='\n')
    result={'out':str(args.out),'modules':report,'module_count':len(report),'records':sum(x['records'] for x in report),'files':sum(x['files'] for x in report)}
    sys.path.insert(0, str(ROOT / 'lib' / 'fst'))
    from report import write_report
    write_report(args.out / 'run_report.fst', 'ma.rebuild', 'success',
                 input={'ir_dir':str(args.ir_dir), 'fst':str(args.fst)}, output={'directory':str(args.out)},
                 summary={'modules':result['module_count'], 'records':result['records'], 'files':result['files']},
                 details=result, exit_code=0)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
