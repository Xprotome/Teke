#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Freeze the Native global-variable slot table from the supplied Native TXT set."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('native_dir',type=Path)
    ap.add_argument('--out',type=Path,default=ROOT/'ir'/'build'/'native_target_context_v1.json')
    a=ap.parse_args(); source=a.native_dir/'variables.txt'
    if not source.is_file(): raise SystemExit('Native variables.txt missing: '+str(source))
    raw=source.read_bytes()
    text=raw.decode('utf-8-sig')
    names=[line.strip() for line in text.splitlines() if line.strip()]
    if len(names)!=len(set(names)): raise SystemExit('variables.txt contains duplicate names; refusing to freeze ambiguous slots')
    document={'profile_id':'warband-native-variable-slots-v1','source_file':str(source),
              'source_artifact_sha256':hashlib.sha256(raw).hexdigest(),
              'global_variable_count':len(names),'global_variables':names}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(document,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(a.out),'global_variable_count':len(names),'sha256':document['source_artifact_sha256']},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
