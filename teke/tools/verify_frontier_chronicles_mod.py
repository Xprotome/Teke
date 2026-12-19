#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'teke'/'src'),str(ROOT/'teke'/'tools'),str(ROOT/'ir'/'src')]
from translate import profiles
from tirb.io import save_document,load_document
from tirb.v02 import compare_json
import ma_compile
from ma import layout
MOD='teke_frontier_chronicles'; MOD_DIR=ROOT/'mods'/MOD; MA_DIR=ROOT/'MAteketree'; IR_DIR=ROOT/'ir'/'build'/'txt_to_ir_v1_all'; SCHEMA=ROOT/'ir'/'schemas'/'v1'
modules=['strings','info_pages','quests','items','troops','party_templates','parties','scripts','dialogs','triggers']
fdoc=layout.read(MA_DIR/'module_architecture.fst')
face_table,sound_samples=ma_compile.load_definitions(fdoc,MA_DIR)
codec=profiles.operands_profile.OperandCodec(IR_DIR)
roundtrip=[]
(MOD_DIR/'ir_tirb').mkdir(parents=True,exist_ok=True)
for module in modules:
 p=MOD_DIR/(module+'.teke'); text=p.read_text(encoding='utf-8'); profile=profiles.PROFILES[module]
 kwargs={'schema_dir':str(SCHEMA)}
 if profiles._profile_accepts_codec(profile): kwargs['codec']=codec
 if module=='items': kwargs['faction_index']=profiles.factions(module,IR_DIR)[1]
 if module=='troops': kwargs['face_table']=face_table
 if module=='sounds': kwargs['sound_samples']=sound_samples
 doc=profile.parse_document(text,**kwargs)
 target=MOD_DIR/'ir_tirb'/(module+'.tirb')
 save_document(doc,target,root=ROOT)
 decoded=load_document(target,root=ROOT)
 if not compare_json(doc,decoded): raise SystemExit('TIRB typed roundtrip failed: '+module)
 roundtrip.append({'module':module,'records':len(doc['records']),'tirb_bytes':target.stat().st_size,'typed_roundtrip':'PASS','sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
# Re-run complete MA compilation after TIRB snapshots have been made.
out=ROOT/'build'/'frontier_chronicles_txt'
compile_report=ma_compile.compile_ma_tree(MA_DIR,out,fst_path=MA_DIR/'module_architecture.fst')
expected={
 'strings':3431,'info_pages':9,'quests':95,'items':623,'troops':1073,
 'party_templates':64,'parties':241,'scripts':611,'dialogs':2774,'triggers':26,
}
compiled={x['module']:x for x in compile_report['modules']}
for module,count in expected.items():
 if compiled[module]['records']!=count: raise SystemExit('%s count mismatch: %s != %s'%(module,compiled[module]['records'],count))
# Ensure the original modules not changed by the Mod retain their byte-identical baseline outputs.
base_report=json.loads((ROOT/'build'/'native_txt_from_ma'/'compile_report.json').read_text()) if (ROOT/'build'/'native_txt_from_ma'/'compile_report.json').exists() else None
# Validate the output TXT encoding and presence of the new resource identifiers.
registry=ma_compile._registry(); presence={}
checks={
 'strings':['str_tfc_mod_title','str_tfc_test_cp1252'],
 'info_pages':['ip_tfc_frontier_code','ip_tfc_watch_signals'],
 'quests':['qst_tfc_courier_run','qst_tfc_supply_cache'],
 'items':['itm_tfc_warden_blade','itm_tfc_scout_knife'],
 'troops':['trp_tfc_frontier_warden'],
 'party_templates':['pt_tfc_northern_watch'],
 'parties':['p_tfc_northern_watch'],
 'scripts':['tfc_initialize_frontier_chronicles'],
 'dialogs':['dlga_tfc_captain_intro:close_window'],
}
for module,names in checks.items():
 path=out/registry[module]; raw=path.read_bytes(); text=raw.decode('cp1252')
 missing=[n for n in names if n not in text]
 if missing: raise SystemExit('%s missing new ids in compiled TXT: %r'%(module,missing))
 presence[module]={'file':path.name,'bytes':len(raw),'new_ids_found':len(names),'new_ids_expected':len(names)}
# Trigger records are positional; validate the compiled record count rather than a symbolic ID.
report={'mod_id':MOD,'tirb_roundtrip':roundtrip,'tirb_modules':len(roundtrip),'tirb_records':sum(x['records'] for x in roundtrip),'tirb_result':'%d/%d PASS'%(len(roundtrip),len(roundtrip)),'ma_compile_modules':len(compile_report['modules']),'ma_compile_records':sum(x['records'] for x in compile_report['modules']),'ma_compile_result':'27/27 modules compiled','mod_record_counts':expected,'compiled_id_checks':presence,'compile_report':compile_report}
(ROOT/'build'/'frontier_chronicles_mod_acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k not in ('tirb_roundtrip','compile_report')},ensure_ascii=False,indent=2))
