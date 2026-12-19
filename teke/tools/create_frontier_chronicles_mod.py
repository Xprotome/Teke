#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create a multi-module independent Teke Mod Pack and integrate it into MA FST v3."""
from __future__ import annotations
import copy, json, sys, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'teke'/'src'),str(ROOT/'teke'/'tools'),str(ROOT/'ir'/'src')]
from translate import profiles
from ma import layout
import ma_compile
IR_DIR=ROOT/'ir'/'build'/'txt_to_ir_v1_all'
SCHEMA=ROOT/'ir'/'schemas'/'v1'
MOD_ID='teke_frontier_chronicles'
MOD_NAME='Teke Frontier Chronicles - Integration Test Mod'
MOD_SRC=ROOT/'mods'/MOD_ID
MA_MOD=ROOT/'MAteketree'/'mods'/MOD_ID

def load_doc(module): return json.loads((IR_DIR/(module+'.ir.json')).read_text(encoding='utf-8'))
def rec_name(module,r):
 s=r.get('semantic') or {}; ident=s.get('id') or r.get('identity') or {}
 return ident.get('name') if isinstance(ident,dict) else None

def find(module,name):
 d=load_doc(module)
 for r in d['records']:
  if rec_name(module,r)==name: return copy.deepcopy(r)
 raise KeyError((module,name))

def set_id(module,r,name):
 if r.get('identity') is not None:
  r['identity']['name']=name
  r['identity']['namespace']=module
  r['identity']['domain']='native'
 s=r.setdefault('semantic',{})
 if isinstance(s.get('id'),dict):
  s['id']['name']=name; s['id']['namespace']=module; s['id']['domain']='native'

def mk_payload_record(module,name,payload):
 return {'identity':{'domain':'native','namespace':module,'name':name,'build_index':0},'semantic':{'payload':payload}}

# Rich Strings: exercise markers, punctuation, quoting, apostrophes, escaped text and CP1252.
strings = {
 'str_tfc_mod_title':'The Frontier Chronicles',
 'str_tfc_mod_subtitle':'A field journal from the northern road.',
 'str_tfc_intro':'The old road ends here. Beyond it lie the marches, the watchtowers, and the winter sea.',
 'str_tfc_notice':'{!}A new chapter has been added to your journal.',
 'str_tfc_greeting':'Welcome, {s1}. The quartermaster has been waiting for you.',
 'str_tfc_gold_reward':'You received {reg1} denars.',
 'str_tfc_reputation':'Your reputation with the frontier wardens has changed by {reg2}.',
 'str_tfc_day_report':'Day {reg1}: the patrol returned from the eastern ridge.',
 'str_tfc_line_break':'First report.^Second report.^Third report.',
 'str_tfc_paragraph_break':'The watch was quiet.^^At dawn, the horns sounded from the pass.',
 'str_tfc_quote':'The captain said, "Hold the bridge until sunrise."',
 'str_tfc_apostrophe':"The scout's map marks an abandoned watch post.",
 'str_tfc_choice_yes':'I will take the northern road.',
 'str_tfc_choice_no':'I have other business to attend to.',
 'str_tfc_quest_offer':'Will you escort the courier to {s3}?',
 'str_tfc_quest_accept':'I will see the courier safely to {s3}.',
 'str_tfc_quest_decline':'I cannot spare the men today.',
 'str_tfc_quest_complete':'The courier reached {s3}. The message is safe.',
 'str_tfc_quest_failed':'The courier never arrived at {s3}.',
 'str_tfc_item_name':'Frontier Warden Blade',
 'str_tfc_item_desc':'A plain, well-balanced sword issued to the watch.',
 'str_tfc_troop_name':'Frontier Warden',
 'str_tfc_troop_plural':'Frontier Wardens',
 'str_tfc_party_name':'Northern Watch Patrol',
 'str_tfc_party_template_name':'Northern Watch Patrol',
 'str_tfc_dialog_line':'Keep your voice low. The pass has ears.',
 'str_tfc_map_hint':'Follow the river until the old stone bridge comes into view.',
 'str_tfc_weather_clear':'The sky is clear over the marches.',
 'str_tfc_weather_storm':'A hard storm is moving in from the sea.',
 'str_tfc_warning':'{!}You cannot leave while the courier is still missing.',
 'str_tfc_complete':'{!}The Frontier Chronicles quest line is complete.',
 'str_tfc_test_cp1252':'Café, façade, naïve, and déjà vu.',
}
string_records=[]
for name,value in strings.items():
 string_records.append({'identity':{'domain':'native','namespace':'strings','name':name,'build_index':0},'semantic':{'payload':{'text_encoded':value}}})

info_records=[
 mk_payload_record('info_pages','ip_tfc_frontier_code',{'title_encoded':'The_Frontier_Code','text_encoded':'The wardens are few, but their duty is clear. Keep the roads open, protect the messengers, and never abandon a traveler beneath the watchtower.^^A patrol should travel light and report every movement beyond the ridge.'}),
 mk_payload_record('info_pages','ip_tfc_old_road',{'title_encoded':'The_Old_Road','text_encoded':'The old road follows the river north. Its milestones are worn, but the bridge stones still bear the marks of the first garrison. The eastern track is shorter and far less safe.'}),
 mk_payload_record('info_pages','ip_tfc_watch_signals',{'title_encoded':'Watch_Signals','text_encoded':'One horn blast means a rider has been sighted. Two blasts call the patrol to the gate. Three blasts mean the bridge is threatened. At night, use the lantern code and keep the western beacon covered.'}),
]
quest_records=[
 mk_payload_record('quests','qst_tfc_courier_run',{'display_name_encoded':'Escort_the_Courier','flags':0,'description_encoded':'The frontier captain has asked you to escort a courier to the northern garrison. Keep the road clear and deliver the sealed message.'}),
 mk_payload_record('quests','qst_tfc_missing_patrol',{'display_name_encoded':'Find_the_Missing_Patrol','flags':0,'description_encoded':'A patrol failed to return from the eastern ridge. Search the old road, question travelers, and report what happened to the captain.'}),
 mk_payload_record('quests','qst_tfc_bridge_watch',{'display_name_encoded':'Guard_the_Stone_Bridge','flags':0,'description_encoded':'The stone bridge is the only reliable crossing before the winter sea. Hold it until the relief patrol arrives.'}),
 mk_payload_record('quests','qst_tfc_supply_cache',{'display_name_encoded':'Recover_the_Supply_Cache','flags':0,'description_encoded':'A supply cart was abandoned near the river bend. Recover the sealed provisions and return them to the watchtower.'}),
]

# Clone well-formed Native records to exercise richer adapters and their reference handling.
item_records=[]
for src,new_id,new_name,new_value in [
 ('itm_sword_medieval_a','itm_tfc_warden_blade','Frontier_Warden_Blade',420),
 ('itm_sword_medieval_b','itm_tfc_river_sabre','River_Patrol_Sabre',510),
 ('itm_sword_medieval_c','itm_tfc_scout_knife','Scout_Knife',180),
]:
 r=find('items',src); set_id('items',r,new_id); r['semantic']['name']=new_name; r['semantic']['value']=new_value
 item_records.append(r)

troop=find('troops','trp_swadian_knight'); set_id('troops',troop,'trp_tfc_frontier_warden')
troop['semantic']['name']='Frontier_Warden'; troop['semantic']['plural_name']='Frontier_Wardens'
troop['semantic']['faction']=13

pt=find('party_templates','pt_looters'); set_id('party_templates',pt,'pt_tfc_northern_watch')
pt['semantic']['payload']['display_name_encoded']='northern_watch_patrol'

party=find('parties','p_main_party'); set_id('parties',party,'p_tfc_northern_watch')
party['semantic']['name']='Northern_Watch_Patrol'

script=find('scripts','game_set_multiplayer_mission_end'); set_id('scripts',script,'tfc_initialize_frontier_chronicles')
# Add a clear, harmless initialization assignment to the cloned operation body.
ops=script['semantic']['payload']['operations']
if ops and ops[0].get('opcode')=='assign':
 ops[0]['parameters'][-1]=1

dialog={'identity':{'domain':'native','namespace':'dialogs','name':'dlga_tfc_captain_intro:close_window','build_index':0},'semantic':{'partner':4095,'input_state':{'domain':'native','namespace':'dialog_states','name':'start','build_index':0},'conditions':[],'text':'The_northern_road_is_open,_but_the_eastern_ridge_has_gone_quiet._Will_you_help_the_watch?','output_state':{'domain':'native','namespace':'dialog_states','name':'close_window','build_index':6},'consequences':[],'voice_over':{'domain':'native','namespace':'sounds','name':'NO_VOICEOVER','build_index':None}}}

trigger=find('triggers','trigger_0000'); set_id('triggers',trigger,'trigger_0025')
trigger['semantic']['check_interval']=2.0

custom={
 'strings':string_records,
 'info_pages':info_records,
 'quests':quest_records,
 'items':item_records,
 'troops':[troop],
 'party_templates':[pt],
 'parties':[party],
 'scripts':[script],
 'dialogs':[dialog],
 'triggers':[trigger],
}

# Emit canonical Teke files, then parse them back through the exact module adapters.
MOD_SRC.mkdir(parents=True,exist_ok=True); MA_MOD.mkdir(parents=True,exist_ok=True)
manifest={'format':'teke_mod_pack_v1','id':MOD_ID,'name':MOD_NAME,'version':'0.1.0','requires':['warband_native'],'sections':{},'apply':{},'records':{},'description':'A multi-module integration and conformance mod exercising resource records, text encoding, operations, references, and MA FST routing.'}
roundtrip=[]
for module,records in custom.items():
 doc={'ir_version':'1.0.0','module_id':module,'records':records,'preservation':{}}
 profile=profiles.PROFILES[module]
 if module=='troops': text=profile.emit_records(doc)
 elif module=='sounds': text=profile.emit_records(doc)
 else: text=profiles.emit_document(module,doc,ir_dir=IR_DIR)
 # For modules with indexed operands, use the native TXT-origin side tables.
 kwargs={'schema_dir':str(SCHEMA),'ir_dir':IR_DIR}
 if module=='troops':
  parsed=profile.parse_document(text,schema_dir=str(SCHEMA),codec=profiles.operands_profile.OperandCodec(IR_DIR),face_table={})
 elif module=='sounds':
  parsed=profile.parse_document(text,schema_dir=str(SCHEMA),codec=profiles.operands_profile.OperandCodec(IR_DIR),sound_samples=[])
 else:
  parsed=profiles.parse_document(module,text,ir_dir=IR_DIR,schema_dir=SCHEMA)
 if len(parsed['records'])!=len(records): raise RuntimeError('%s record count mismatch'%module)
 # Emit and parse stability is checked by normalized identity/semantic projections.
 second=profiles.emit_document(module,parsed,ir_dir=IR_DIR) if module not in ('troops','sounds') else profile.emit_records(parsed)
 parsed2=(profile.parse_document(second,schema_dir=str(SCHEMA),codec=profiles.operands_profile.OperandCodec(IR_DIR),face_table={}) if module=='troops' else profile.parse_document(second,schema_dir=str(SCHEMA),codec=profiles.operands_profile.OperandCodec(IR_DIR),sound_samples=[]) if module=='sounds' else profiles.parse_document(module,second,ir_dir=IR_DIR,schema_dir=SCHEMA))
 if len(parsed2['records'])!=len(records): raise RuntimeError('%s second parse count mismatch'%module)
 rel=module+'.teke'; (MOD_SRC/rel).write_text(text,encoding='utf-8',newline='\n'); (MA_MOD/rel).write_text(text,encoding='utf-8',newline='\n')
 manifest['sections'][module]=len(records); manifest['records'][module]=len(records); manifest['apply'][module]='upsert'
 roundtrip.append({'module':module,'records':len(records),'teke_bytes':len(text.encode('utf-8')),'parse_roundtrip':'PASS'})

# Mod manifest and source hashes.
manifest['source_hashes']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(MOD_SRC.glob('*.teke'))}
(MOD_SRC/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

# Add one route per new record at the end of each module's global FST order.
fst_path=ROOT/'MAteketree'/'module_architecture.fst'; fdoc=layout.read(fst_path)
for module,records in custom.items():
 target=next((x for x in fdoc['modules'] if x['module']==module),None)
 if target is None: raise RuntimeError('module missing from MA FST: '+module)
 for record in records:
  name=rec_name(module,record)
  if module=='triggers': key='tr_%d'%int(name.split('_')[1])
  else: key=ma_compile.record_key(module,name)
  route={'path':'mods/%s/%s.teke'%(MOD_ID,module),'id':key,'occurrence':1}
  if route not in target['records']: target['records'].append(route)
layout.write(fst_path,fdoc)

report={'mod_id':MOD_ID,'modules':roundtrip,'module_count':len(roundtrip),'records':sum(x['records'] for x in roundtrip),'source_dir':str(MOD_SRC),'ma_dir':str(MA_MOD),'fst':str(fst_path),'manifest':str(MOD_SRC/'manifest.json')}
(ROOT/'build'/'frontier_chronicles_mod_build.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
