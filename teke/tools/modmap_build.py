#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build and validate Mod contribution maps, then compose item modifications."""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'teke'/'src'), str(ROOT/'teke'/'tools'), str(ROOT/'ir'/'src')]
from translate import profiles
from ma import layout

class ModMapError(ValueError): pass


def _strip_comment(s: str) -> str:
    quote = None; esc = False
    for i, c in enumerate(s):
        if esc: esc=False; continue
        if c == '\\': esc=True; continue
        if quote:
            if c == quote: quote=None
        elif c in ('"', "'"): quote=c
        elif s.startswith('//', i) or c == '#': return s[:i].rstrip()
    return s.rstrip()


def parse_manifest(path: Path) -> dict:
    """Small indentation parser for the deliberately narrow manifest v0.1."""
    lines=[]
    for no, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        raw=_strip_comment(raw)
        if not raw.strip(): continue
        if '\t' in raw[:len(raw)-len(raw.lstrip())]: raise ModMapError('%s:%d: tabs are not valid indentation' % (path,no))
        lines.append((len(raw)-len(raw.lstrip()), raw.strip(), no))
    if not lines or lines[0][1] != 'mod:': raise ModMapError('%s: expected mod: root' % path)
    result={'requires':[], 'before':[], 'after':[], 'category':[]}
    section=None
    for indent, text, no in lines[1:]:
        if indent == 4 and text.endswith(':'):
            section=text[:-1]; continue
        if indent == 4:
            m=re.match(r'([A-Za-z_][\w]*)\s*=\s*(.+)$',text)
            if not m: raise ModMapError('%s:%d: invalid manifest field %r' % (path,no,text))
            k,v=m.groups()
            if k not in ('id','name','version','description'): raise ModMapError('%s:%d: unsupported field %s' % (path,no,k))
            result[k]=_literal(v)
            continue
        if indent == 8 and section in ('requires','category'):
            result[section].append(text.strip('"\''))
            continue
        if indent == 8 and section == 'offset_order' and text in ('before:','after:'):
            section=text[:-1]
            continue
        if indent == 12 and section in ('before','after'):
            result[section].append(text.strip("\"'"))
            continue
        raise ModMapError('%s:%d: unsupported manifest structure at indent %d: %s' % (path,no,indent,text))
    for key in ('id','name','version'):
        if not result.get(key): raise ModMapError('%s: missing %s' % (path,key))
    return result


def _literal(s):
    s=s.strip()
    if len(s)>=2 and s[0]==s[-1] and s[0] in ('"',"'"): return s[1:-1]
    return s


def parse_modifications(path: Path) -> list[dict]:
    """Extract `from ... modify:` blocks; unrelated Teke declarations are ignored."""
    if not path.exists(): return []
    lines=[]
    for no, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
        raw=_strip_comment(raw)
        if raw.strip(): lines.append((len(raw)-len(raw.lstrip()),raw.strip(),no))
    out=[]; current=None
    def flush():
        if current:
            if not current['operations']:
                raise ModMapError('%s:%d: empty modify block' % (path,current['line']))
            current['source_file']=path.name
            out.append(dict(current))
    for indent,text,no in lines:
        if indent==0:
            m=re.fullmatch(r'from\s+([A-Za-z_][\w]*)\.(?:items\.)?([A-Za-z_][\w]*)\s+modify:',text)
            if m:
                flush()
                current={'source':m.group(1),'module':'items','target':m.group(2),'operations':[],'line':no}
            else:
                flush(); current=None
            continue
        if current is None: continue
        if indent != 4:
            # A nested resource body or another unrelated Teke section ends
            # the modify block; the current v0.1 grammar is intentionally flat.
            flush(); current=None; continue
        m=re.fullmatch(r'([A-Za-z_][\w.]*)\s*(\+=|-=|=)\s*(-?\d+(?:\.\d+)?)',text)
        if not m: raise ModMapError('%s:%d: invalid modification expression %r' % (path,no,text))
        field,op,value=m.groups(); number=float(value) if '.' in value else int(value)
        current['operations'].append({'field':field,'operator':op,'value':number,'line':no})
    flush()
    return out


def _item_name(record):
    name=record.get('semantic',{}).get('id',{}).get('name')
    return name[4:] if isinstance(name,str) and name.startswith('itm_') else name


def _apply_operation(record, op, mod_id):
    sem=record['semantic']; field=op['field']; operator=op['operator']; value=op['value']
    # `attack` is a deliberate shorthand for both swing and thrust damage.
    targets=['stats.swing_damage','stats.thrust_damage'] if field=='attack' else [field]
    for target in targets:
        parts=target.split('.')
        if len(parts)==1:
            parent=sem; key=parts[0]
        elif len(parts)==2 and parts[0]=='stats':
            parent=sem.get('stats',{}); key=parts[1]
        else: raise ModMapError('unsupported item field path %r' % field)
        if key not in parent: raise ModMapError('%s cannot modify absent/unknown field %s' % (mod_id,target))
        old=parent[key]
        if isinstance(old,bool) or not isinstance(old,(int,float)): raise ModMapError('%s is not numeric: %s' % (mod_id,target))
        # Native item damage packs damage type in the high byte. Increment only
        # the low-byte damage magnitude and preserve the damage-type bits.
        if target in ('stats.swing_damage','stats.thrust_damage'):
            magnitude=old & 0xff; damage_type=old & ~0xff
            if operator=='+=': magnitude += value
            elif operator=='-=': magnitude -= value
            else: magnitude=value
            if magnitude < 0 or magnitude > 255 or int(magnitude)!=magnitude: raise ModMapError('damage magnitude out of range for %s' % target)
            parent[key]=damage_type | int(magnitude)
        else:
            if operator=='+=': parent[key]=old+value
            elif operator=='-=': parent[key]=old-value
            else: parent[key]=value


def _toposort(mods: dict[str,dict]) -> list[str]:
    edges={mid:set() for mid in mods}
    dependency_edges={mid:set() for mid in mods}
    for mid,m in mods.items():
        for dep in m['manifest']['requires']:
            if dep not in ('native','warband_native') and dep not in mods:
                raise ModMapError('%s requires missing Mod %s' % (mid,dep))
            if dep in mods: dependency_edges[mid].add(dep)
            # `requires` is availability/dependency, not an implicit insertion
            # order. Only explicit offset_order constraints create ordering DAG edges.
        for before in m['manifest']['before']:
            if before not in mods: raise ModMapError('%s has unknown before target %s' % (mid,before))
            edges[mid].add(before)
        for after in m['manifest']['after']:
            if after not in mods: raise ModMapError('%s has unknown after target %s' % (mid,after))
            edges[after].add(mid)
    # Dependency cycles are invalid independently of insertion-order cycles.
    visiting=set(); visited=set()
    def visit_dependency(node):
        if node in visiting: raise ModMapError('Mod dependency cycle detected at '+node)
        if node in visited: return
        visiting.add(node)
        for dep in dependency_edges[node]: visit_dependency(dep)
        visiting.remove(node); visited.add(node)
    for node in sorted(mods): visit_dependency(node)
    indegree={x:0 for x in mods}
    for a,bs in edges.items():
        for b in bs: indegree[b]+=1
    ready=sorted(x for x,n in indegree.items() if n==0); order=[]
    while ready:
        node=ready.pop(0); order.append(node)
        for nxt in sorted(edges[node]):
            indegree[nxt]-=1
            if indegree[nxt]==0: ready.append(nxt); ready.sort()
    if len(order)!=len(mods):
        cycle=sorted(x for x,n in indegree.items() if n)
        raise ModMapError('Mod order cycle detected among: '+', '.join(cycle))
    return order


def _validate_noncommutative_modifications(mods: dict[str,dict]) -> None:
    """Require explicit offset order when two Mods write the same field non-commutatively."""
    edges={mid:set() for mid in mods}
    for mid,mod in mods.items():
        for target in mod['manifest']['before']:
            edges[mid].add(target)
        for target in mod['manifest']['after']:
            edges[target].add(mid)
    def precedes(a,b):
        seen=set(); stack=[a]
        while stack:
            node=stack.pop()
            if node==b: return True
            if node in seen: continue
            seen.add(node); stack.extend(edges.get(node,()))
        return False
    writes={}
    for mid,mod in mods.items():
        for change in mod['modifications']:
            target=change['target']
            if target.startswith('item_'): target=target[5:]
            if target.startswith('itm_'): target=target[4:]
            for op in change['operations']:
                fields=('stats.swing_damage','stats.thrust_damage') if op['field']=='attack' else (op['field'],)
                for field in fields:
                    writes.setdefault((target,field),[]).append((mid,op['operator']))
    for (target,field),entries in writes.items():
        for i,(left,left_op) in enumerate(entries):
            for right,right_op in entries[i+1:]:
                if left==right or (left_op!='=' and right_op!='='): continue
                if not (precedes(left,right) or precedes(right,left)):
                    raise ModMapError('non-commutative Mod writes need explicit offset_order: %s.%s (%s, %s)' % (target,field,left,right))


def build(args) -> dict:
    mods={}
    for folder in sorted(p for p in args.mods.iterdir() if p.is_dir()):
        manifest_path=folder/'mod_manifest.fst'
        if not manifest_path.exists(): continue
        manifest=parse_manifest(manifest_path)
        if manifest['id'] in mods: raise ModMapError('duplicate Mod id '+manifest['id'])
        mods[manifest['id']]={'folder':folder,'manifest':manifest,'modifications':[entry for source_file in ([folder/'modify.teke'] + sorted(folder.glob('*.modify.teke'))) for entry in parse_modifications(source_file)]}
    if not mods: raise ModMapError('no mod_manifest.fst found under '+str(args.mods))
    order=_toposort(mods)
    _validate_noncommutative_modifications(mods)
    doc=json.loads((args.ir_dir/'items.ir.json').read_text(encoding='utf-8'))
    by_name={}
    for record in doc['records']:
        by_name.setdefault(_item_name(record),[]).append(record)
    contributions=[]
    for mid in order:
        mod=mods[mid]
        for change in mod['modifications']:
            if change['source'] not in ('native','warband_native'):
                if change['source'] not in mods:
                    raise ModMapError('%s references unknown source Mod %s' % (mid,change['source']))
                raise ModMapError('cross-Mod resource modification is not implemented yet: %s -> %s' % (mid,change['source']))
            target=change['target']
            if target.startswith('item_'): target=target[5:]
            if target.startswith('itm_'): target=target[4:]
            if target not in by_name: raise ModMapError('%s target item %s not found in base IR' % (mid,target))
            targets=by_name[target]
            before=hashlib.sha256(json.dumps([r['semantic'] for r in targets],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            for target_record in targets:
                for op in change['operations']: _apply_operation(target_record,op,mid)
            after=hashlib.sha256(json.dumps([r['semantic'] for r in targets],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            contributions.append({'mod_id':mid,'source':change['source'],'resource':'items.'+target,'matched_occurrences':len(targets),'operations':change['operations'],'base_or_previous_hash':before,'result_hash':after,'source_file':change['source_file'],'source_line':change['line'],'status':'validated'})
    args.out.mkdir(parents=True,exist_ok=True)
    # Generated per-Mod map is intentionally human-readable FST, not JSON.
    for mid,mod in mods.items():
        rows=[x for x in contributions if x['mod_id']==mid]
        text=['modmap 1','mod '+mid,'    composition_order = '+str(order.index(mid)+1),'    contributions:']
        for row in rows:
            text += ['        '+row['resource']+':','            source = '+row['source'],'            source_file = '+row['source_file'],'            source_line = '+str(row['source_line'])]
            for op in row['operations']:
                text.append('            %s %s %s' % (op['field'],op['operator'],op['value']))
            text.append('            base_or_previous_hash = '+row['base_or_previous_hash'])
            text.append('            result_hash = '+row['result_hash'])
        (mod['folder']/'modify_build_map.fst').write_text('\n'.join(text)+'\n',encoding='utf-8')
    surface_doc=json.loads(json.dumps(doc))
    # Preserve already-integrated additive item records from the MA tree.
    for mod_file in sorted((args.ma/'mods').glob('*/items.teke')):
        parsed=profiles.PROFILES['items'].parse_document(mod_file.read_text(encoding='utf-8'), faction_index=profiles.factions('items',args.ir_dir)[1])
        surface_doc['records'].extend(parsed['records'])
    for record in surface_doc['records']:
        ident=record.get('semantic',{}).get('id',{})
        if ident.get('name','').startswith('itm_'): ident['name']=ident['name'][4:]
    composed_text=profiles.PROFILES['items'].emit_document(surface_doc, faction_names=profiles.factions('items',args.ir_dir)[0])
    composed_items=args.out/'items_composed.teke'; composed_items.write_text(composed_text,encoding='utf-8')
    fst_doc=layout.read(args.ma/'module_architecture.fst')
    modules_with_mod_routes={m['module'] for m in fst_doc['modules'] if any(r['path'].startswith('mods/') for r in m['records'])}
    composed_route=Path(os.path.relpath(composed_items,args.ma)).as_posix()
    for module in fst_doc['modules']:
        if module['module']=='items':
            for route in module['records']:
                route['path']=composed_route
    composed_fst=args.out/'module_architecture.fst'; layout.write(composed_fst,fst_doc)
    report={'format':'modmap_build_v1','mods':order,'mod_count':len(mods),'modifications':len(contributions),'contributions':contributions,'generated_items':str(composed_items),'generated_fst':str(composed_fst),'result':'PASS'}
    (args.out/'modmap_build_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.compile:
        import ma_compile
        compile_out=args.out/'compiled_txt'
        compile_report=ma_compile.compile_ma_tree(args.ma,compile_out,fst_path=composed_fst)
        report['compile']={'modules':len(compile_report['modules']),'records':sum(x['records'] for x in compile_report['modules']),'result':'PASS'}
        from ir_v1.txt_to_ir import txt_to_ir
        compiled_items=txt_to_ir(compile_out,'items')
        compiled_by_name={}
        for record in compiled_items['records']:
            name=record.get('semantic',{}).get('id',{}).get('name','')
            name=name[4:] if name.startswith('itm_') else name
            compiled_by_name.setdefault(name,[]).append(record['semantic'])
        target_checks=[]
        for target in sorted({x['resource'].split('.',1)[1] for x in contributions}):
            expected_records=by_name[target]
            actual_records=compiled_by_name.get(target,[])
            if len(actual_records)!=len(expected_records):
                raise ModMapError('compiled target occurrence count mismatch for %s: %d != %d' % (target,len(actual_records),len(expected_records)))
            for expected_sem,actual_sem in zip([x['semantic'] for x in expected_records],actual_records):
                for field in ('value','stats'):
                    if expected_sem[field]!=actual_sem[field]:
                        raise ModMapError('compiled semantic mismatch for %s.%s' % (target,field))
            target_checks.append({'resource':'items.'+target,'occurrences':len(actual_records),'semantic_check':'PASS'})
        report['compiled_target_checks']=target_checks
        baseline=ROOT/'build'/'native_txt_from_ma'
        if baseline.is_dir():
            changed=[]; untouched=[]
            for module,filename in ma_compile._registry().items():
                if module in modules_with_mod_routes: continue
                if (baseline/filename).read_bytes() != (compile_out/filename).read_bytes(): changed.append(module)
                else: untouched.append(module)
            if changed: raise ModMapError('unmodified modules changed unexpectedly: '+', '.join(changed))
            report['base_preservation']={'untouched_modules':len(untouched),'result':'PASS'}
        (args.out/'modmap_build_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--mods',type=Path,default=ROOT/'mods')
    ap.add_argument('--ir-dir',type=Path,default=ROOT/'ir'/'build'/'txt_to_ir_v1_all')
    ap.add_argument('--ma',type=Path,default=ROOT/'MAteketree')
    ap.add_argument('--out',type=Path,default=ROOT/'build'/'modmap_context')
    ap.add_argument('--compile',action='store_true')
    args=ap.parse_args()
    try: print(json.dumps(build(args),ensure_ascii=False,indent=2))
    except Exception as exc: print('modmap_build: ERROR: '+str(exc),file=sys.stderr); return 2
    return 0
if __name__=='__main__': raise SystemExit(main())
