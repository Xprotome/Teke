#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the compact opcode binding profile from the maintained operation catalogue.

The catalogue remains the metadata source. NVsource/header_operations.py is used
as an independent numeric cross-check; Teke_Operation_Syntax.xlsx supplies the
surface metadata consumed by the TIRB OPCT section.
"""
from __future__ import annotations
import argparse, ast, gzip, hashlib, json, re
from difflib import SequenceMatcher
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def header_values(path):
    tree=ast.parse(path.read_text(encoding='utf-8',errors='replace'))
    out={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,int):
            out[node.targets[0].id]=node.value.value
    return out

def build(catalogue_path, header_path, syntax_path, output):
    catalogue=json.loads(gzip.open(catalogue_path,'rt',encoding='utf-8').read())
    values=header_values(header_path)
    header_text=header_path.read_text(encoding='utf-8',errors='replace')
    deprecated=dict(re.findall(r"(?m)^\s*(\w+)\s*=\s*\d+[^\n]*?deprecated,?\s*use\s+(\w+)\s+instead",header_text))
    grouped=defaultdict(list); compounds=[]; mismatches=[]
    for source_name,row in catalogue.items():
        code=row.get('opcode_header')
        if isinstance(code,int) and 0 <= code < 0x40000000:
            # Only source names actually declared by this NVsource header are
            # bindings. Catalogue-only aliases with stale numeric annotations
            # must not override the source header.
            if source_name not in values:
                same_code_names=[name for name,value in values.items() if value == code]
                if not any(SequenceMatcher(None, source_name, candidate).ratio() >= 0.80 for candidate in same_code_names):
                    continue
            elif values[source_name] != code:
                mismatches.append((source_name,code,values[source_name]))
            grouped[code].append((source_name,row))
        else:
            expr=' '.join(row.get('opcode_csv') or [])
            parts=[x.strip() for x in expr.split('|')]
            mods=[]
            while parts and parts[0] in ('neg','this_or_next'):
                mods.append(parts.pop(0))
            if len(parts)==1 and mods:
                compounds.append((source_name,parts[0],mods))
    if mismatches:
        raise SystemExit('header_operations.py numeric mismatch: '+repr(mismatches[:20]))
    definitions=[]; by_name={}
    for code,rows in sorted(grouped.items()):
        names={str(row.get('teke_name') or name) for name,row in rows}
        preferred=[replacement for name,_row in rows if name in deprecated for replacement in [deprecated[name]] if (catalogue.get(replacement) or {}).get('opcode_header') == code]
        if preferred:
            preferred_names={str((catalogue.get(replacement) or {}).get('teke_name') or replacement) for replacement in preferred}
            if len(preferred_names)==1:
                canonical=next(iter(preferred_names))
            else:
                raise SystemExit('ambiguous deprecated opcode replacement for %d: %r'%(code,sorted(preferred_names)))
        elif len(names)==1:
            canonical=next(iter(names))
        else:
            raise SystemExit('ambiguous canonical Teke name for opcode %d: %r'%(code,sorted(names)))
        aliases=sorted({name for name,_ in rows} | {name for name,value in values.items() if value == code})
        lhs=any(bool(row.get('lhs')) for _,row in rows)
        global_lhs=any(bool(row.get('global_lhs')) for _,row in rows)
        can_fail=any(bool(row.get('can_fail')) for _,row in rows)
        modifier_rows=[]
        for alias in aliases:
            modifier={'source_name':alias,'modifiers':{'negated':False,'this_or_next':False}}
            replacement=deprecated.get(alias)
            replacement_row=catalogue.get(replacement) if replacement else None
            semantic_code=(replacement_row or {}).get('opcode_header') if replacement_row else None
            if isinstance(semantic_code,int) and semantic_code != code:
                modifier['semantic_numeric_code']=semantic_code
            modifier_rows.append(modifier)
        definition={'canonical_name':canonical,'binding':{'numeric_code':code},'aliases':aliases,
                    'source_records':[{'source_name':name} for name in aliases],
                    'intrinsic_modifiers_by_source':modifier_rows,
                    'processor_policy':{'lhs_operations_member':lhs,'global_lhs_operations_member':global_lhs,'can_fail':can_fail}}
        definitions.append(definition); by_name[canonical]=definition
    for source_name,base,mods in compounds:
        target=by_name.get(base)
        if target is None:
            # A catalogue row can spell the base by a source alias rather than canonical name.
            target=next((d for d in definitions if base in d['aliases']),None)
        if target is None:
            continue
        target['intrinsic_modifiers_by_source'].append({'source_name':source_name,'modifiers':{'negated':'neg' in mods,'this_or_next':'this_or_next' in mods}})
    profile={'profile_version':'0.4-derived','provenance':{
        'catalogue':str(catalogue_path),'catalogue_sha256':sha(catalogue_path),
        'header_operations':str(header_path),'header_operations_sha256':sha(header_path),
        'teke_operation_syntax':str(syntax_path),'teke_operation_syntax_sha256':sha(syntax_path),
        'derivation':'numeric opcode groups from operations.json.gz; numeric cross-check against NVsource/header_operations.py; modifier aliases from opcode_csv'},
        'operation_definitions':definitions}
    canonical_names=[d['canonical_name'] for d in definitions]
    if len(canonical_names)!=len(set(canonical_names)):
        duplicates=sorted({name for name in canonical_names if canonical_names.count(name)>1})
        raise SystemExit('canonical Teke opcode names collide across numeric codes: '+repr(duplicates[:30]))
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('wb') as f:
        with gzip.GzipFile(fileobj=f,mode='wb',mtime=0) as gz:
            gz.write((json.dumps(profile,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
    return {'definitions':len(definitions),'source_entries':len(catalogue),'compound_aliases':len(compounds),'output':str(output),'bytes':output.stat().st_size}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--catalogue',type=Path,default=ROOT/'teke'/'catalogue'/'operations.json.gz')
    ap.add_argument('--header',type=Path,default=ROOT/'vendor'/'NVsource'/'header_operations.py')
    ap.add_argument('--syntax',type=Path,default=ROOT/'teke'/'catalogue'/'Teke_Operation_Syntax.xlsx')
    ap.add_argument('--out',type=Path,default=ROOT/'ir'/'build'/'operation_profile_v0.4.json.gz')
    a=ap.parse_args()
    for p in (a.catalogue,a.header,a.syntax):
        if not p.is_file(): raise SystemExit('required source missing: '+str(p))
    print(json.dumps(build(a.catalogue,a.header,a.syntax,a.out),ensure_ascii=False,indent=2))
if __name__=='__main__': main()
