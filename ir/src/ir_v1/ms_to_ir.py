# -*- coding: utf-8 -*-
"""MS Python-module capture -> Canonical IR v1.

Consumes the lossless typed-container capture produced by capture_ms_sources_py3_compat.py.
This is a data adapter, not an execution of the Python 2.7 Module System runtime or Native
Processor build. Fields not semantically decoded remain explicitly preserved as raw payload.
"""
from __future__ import annotations
import gzip, json, hashlib
from pathlib import Path

IR_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[2]
IR_ROOT = ROOT / "ir" if (ROOT / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else ROOT
CAPTURE_DIR = IR_ROOT / "build" / "ms_source_capture"
SCHEMA_DIR = IR_ROOT / "schemas" / "v1"
OUT_DIR = IR_ROOT / "build" / "ms_to_ir_v1_all"
OP_PROFILE_PATH = IR_ROOT / "build" / "operation_profile_v0.4.json.gz"
if not OP_PROFILE_PATH.is_file(): OP_PROFILE_PATH = IR_ROOT.parent / "teke" / "catalogue" / "operation_profile_v0.4.json.gz"
_NEG_BIT = 0x80000000
_THIS_OR_NEXT_BIT = 0x40000000
_OP_MASK = 0x3fffffff


def load_opcode_profile():
    if not OP_PROFILE_PATH.exists(): return {}
    profile=json.loads(gzip.open(OP_PROFILE_PATH,"rt",encoding="utf-8").read())
    by_code={}
    for definition in profile.get("operation_definitions",[]):
        binding=definition.get("binding",{})
        if binding.get("numeric_code") is None: continue
        code=int(binding["numeric_code"])
        by_code[code]=definition
    return by_code

_OPCODE_PROFILE=load_opcode_profile()

def opcode_name(raw_code):
    code=int(raw_code)
    # First honor exact source aliases whose intrinsic modifier metadata is explicit.
    base=code & _OP_MASK
    definition=_OPCODE_PROFILE.get(base)
    if definition is None:
        return "unknown_opcode_%d" % code
    neg=bool(code & _NEG_BIT); this_or_next=bool(code & _THIS_OR_NEXT_BIT)
    # Always expose the canonical operation plus independent modifiers.
    # Source aliases such as neq/lt/le are merely modifier spellings, not opcodes.
    name=definition.get("canonical_name", "unknown_opcode_%d"%base)
    prefixes=[]
    if neg: prefixes.append("neg")
    if this_or_next: prefixes.append("this_or_next")
    return "|".join(prefixes+[name]) if prefixes else name


def decode(v):
    if isinstance(v, dict) and v.get("$container") in ("list", "tuple", "dict"):
        kind=v["$container"]
        if kind in ("list", "tuple"):
            return [decode(x) for x in v.get("items", [])]
        return {k:decode(x) for k,x in v.get("items", {}).items()}
    if isinstance(v, dict): return {k:decode(x) for k,x in v.items()}
    if isinstance(v, list): return [decode(x) for x in v]
    return v


def ref(module_id, name, index=None):
    name = str(name) if name is not None else "record_%06d" % (index or 0)
    if not name: name = "record_%06d" % (index or 0)
    r={"domain":"warband_native", "namespace":module_id, "name":name}
    if index is not None: r["build_index"]=index
    return r


def op_block(block):
    out=[]
    if not isinstance(block, list): return out
    for i,op in enumerate(block):
        if isinstance(op, (list,tuple)) and op:
            out.append({"opcode":opcode_name(op[0]),"parameters":[decode(x) for x in op[1:]],"source_order":i})
        elif isinstance(op,(int,float,str)):
            out.append({"opcode":opcode_name(op),"parameters":[],"source_order":i})
        else:
            out.append({"opcode":"opaque","parameters":[decode(op)],"source_order":i})
    return out


def _capture_names(module_id):
    p=CAPTURE_DIR/(module_id+".json.gz")
    if not p.exists(): return []
    cap=json.loads(gzip.open(p,"rt",encoding="utf-8").read())
    arr=decode(cap["data"])
    return [str(x[0]) for x in arr if isinstance(x,(list,tuple)) and x]

_NAME_CACHE={}
def indexed_ref(module_id, index):
    if module_id not in _NAME_CACHE: _NAME_CACHE[module_id]=_capture_names(module_id)
    names=_NAME_CACHE[module_id]
    i=int(index)
    if 0 <= i < len(names): return ref(module_id,names[i],i)
    return {"domain":"warband_native","namespace":module_id,"name":"unresolved_index_%d"%i,"build_index":i}

def semantic_record(module_id, row, idx):
    # Most module schemas intentionally expose a generic semantic payload. Keep their
    # normalized tuple/list values intact; tuple-vs-list is preserved separately below.
    if module_id == "scripts":
        r=list(row); name=str(r[0]);
        if len(r)>1 and isinstance(r[1],list):
            body=r[1]; timing=None
        else:
            timing=r[1] if len(r)>1 else None; body=r[2] if len(r)>2 else []
        payload={"id":ref(module_id,name,idx),"body":{"kind":"OperationBlock","operations":op_block(body)}}
        if timing is not None: payload["processor_time"]=timing
        return {"identity":ref(module_id,name,idx),"semantic":{"payload":payload}}

    if module_id == "tableaus":
        r=list(row); name=str(r[0])
        return {"identity":ref(module_id,name,idx),"semantic":{"payload":{
          "id":ref(module_id,name,idx),"header_fields":decode(r[:9]),
          "body":{"kind":"OperationBlock","operations":op_block(r[9] if len(r)>9 else [])}}}}

    if module_id == "scene_props":
        r=list(row); name=str(r[0]); triggers=[]
        for t in (r[4] if len(r)>4 else []):
            triggers.append({"interval":decode(t[0]),"operations":op_block(t[1]) if len(t)>1 else []})
        return {"identity":ref(module_id,name,idx),"semantic":{"payload":{
          "id":ref(module_id,name,idx),"flags":decode(r[1]),"mesh":decode(r[2]),
          "physics_object":decode(r[3]),"triggers":triggers}}}

    if module_id not in {"items","troops","parties","game_menus","mission_templates","presentations","dialogs","triggers","simple_triggers"}:
        name = row[0] if isinstance(row,(list,tuple)) and row and isinstance(row[0],str) else "record_%06d"%idx
        return {"identity":ref(module_id,name,idx),"semantic":{"payload":decode(row)}}

    if module_id == "items":
        r=list(row); name=r[0]
        sem={"id":ref(module_id,name,idx),"name":str(r[1]),"mesh_variations":decode(r[2]),
             "flags":int(r[3]),"capabilities":int(r[4]),"value":int(r[5]),
             "stats":decode(r[6]),"modifier_flags":int(r[7])}
        if len(r)>8: sem["triggers"]=[{"interval":decode(t[0]),"operations":op_block(t[1]) if len(t)>1 else []} for t in r[8]]
        if len(r)>9: sem["merchandise_factions"]=decode(r[9])
        return {"semantic":sem}

    if module_id == "troops":
        r=list(row); sem={"id":ref(module_id,r[0],idx),"name":str(r[1]),"plural_name":str(r[2]),
          "flags":int(r[3]),"scene":int(r[4]),"reserved":int(r[5]),"faction":int(r[6]),
          "aux1":int(r[14]) if len(r)>14 else 0,"aux2":int(r[15]) if len(r)>15 else 0,
          "inventory":decode(r[7]),"attributes":int(r[8]),"weapon_proficiencies":int(r[9]),"skills":int(r[10]),
          "face_key_1":decode(r[11]) if len(r)>11 else None}
        if len(r)>12: sem["face_key_2"]=decode(r[12])
        # Processor expands missing face-key slots in-place. Preserve original arity and packed values;
        # do not synthesize the expanded words as source semantics.
        return {"semantic":sem}

    if module_id == "parties":
        r=list(row); menu_value=r[3]
        if isinstance(menu_value,str):
            if "game_menus" not in _NAME_CACHE: _NAME_CACHE["game_menus"]=_capture_names("game_menus")
            try: menu_value=_NAME_CACHE["game_menus"].index(menu_value)
            except ValueError: menu_value=0
        ai_target=r[8]
        if isinstance(ai_target,str):
            if "parties" not in _NAME_CACHE: _NAME_CACHE["parties"]=_capture_names("parties")
            try: ai_target=_NAME_CACHE["parties"].index(ai_target)
            except ValueError: ai_target=0
        sem={"id":ref(module_id,r[0],idx),"name":str(r[1]),"flags":int(r[2]),
          "menu":int(menu_value),"party_template":indexed_ref("party_templates",r[4]),"faction":indexed_ref("factions",r[5]),"personality":int(r[6]),
          "ai_behavior":decode(r[7]),"ai_target":indexed_ref("parties",ai_target),"position":decode(r[9]),
          "stacks":decode(r[10]),"direction":r[11] if len(r)>11 else 0}
        return {"semantic":sem}

    if module_id == "game_menus":
        r=list(row); return {"semantic":{"id":ref(module_id,r[0],idx),"flags":int(r[1]),"text":str(r[2]),
          "mesh":str(r[3]),"operations":op_block(r[4]),"options":[{"id":str(o[0]),"conditions":op_block(o[1]),"text":str(o[2]),"consequences":op_block(o[3]),"door":str(o[4]) if len(o)>4 else "."} for o in r[5]]}}

    if module_id == "mission_templates":
        r=list(row); groups=decode(r[4]); triggers=decode(r[5])
        return {"semantic":{"id":ref(module_id,r[0],idx),"flags":int(r[1]),"mission_types":int(r[2]),
          "description":str(r[3]),"groups":groups,"triggers":[{"check_interval":float(t[0]),"delay":float(t[1]),"rearm_interval":float(t[2]),"conditions":op_block(t[3]),"consequences":op_block(t[4])} for t in triggers]}}

    if module_id == "presentations":
        r=list(row); return {"semantic":{"id":ref(module_id,r[0],idx),"flags":int(r[1]),"background_mesh":indexed_ref("meshes",r[2]),"triggers":[{"interval":float(t[0]),"operations":op_block(t[1])} for t in r[3]]}}

    if module_id == "dialogs":
        r=list(row); return {"identity":ref(module_id,"dialog_%06d"%idx,idx),"semantic":{
          "partner":decode(r[0]),"input_state":ref("dialog_states",r[1]),"conditions":op_block(r[2]),
          "text":str(r[3]),"output_state":ref("dialog_states",r[4]),"consequences":op_block(r[5]),
          **({"voice_over":ref("sounds",r[6])} if len(r)>6 and isinstance(r[6],str) and r[6] else {})}}

    if module_id == "triggers":
        r=list(row); return {"identity":ref(module_id,"trigger_%06d"%idx,idx),"semantic":{
          "check_interval":float(r[0]),"delay":float(r[1]),"rearm_interval":float(r[2]),
          "conditions":op_block(r[3]),"consequences":op_block(r[4])}}

    if module_id == "simple_triggers":
        r=list(row); return {"identity":ref(module_id,"simple_trigger_%06d"%idx,idx),"semantic":{"interval":float(r[0]),"operations":op_block(r[1])}}


def build_document(entry):
    mid=entry["module_id"]
    cap=json.loads(gzip.open(CAPTURE_DIR/(mid+".json.gz"),"rt",encoding="utf-8").read())
    raw_records=decode(cap["data"])
    if not isinstance(raw_records,list): raise TypeError("capture root is not a list: "+mid)
    records=[]
    for i,row in enumerate(raw_records):
        rec=semantic_record(mid,row,i)
        raw=cap["data"]["items"][i]
        rec["preservation"]={"source_record":raw,"source_line":None,"source_record_index":i,
          "raw_tokens":[],"unavailable_fields":[],"notes":["MS capture preserves original tuple/list/dict container tags; tuple/list normalized to JSON arrays in semantic values."]}
        records.append(rec)
    source_file=cap["source_file"]
    doc={"ir_version":IR_VERSION,"module_id":mid,"records":records,"preservation":{
      "source_path":source_file,"source_filename":source_file,"source_sha256":cap["source_sha256_original"],
      "source_encoding":"python_source","line_ending":"unknown","reader_version":IR_VERSION,
      "source_format_version":None,"sidecar_files":[],"diagnostics":[
       "Input is a Python 3 compatibility import snapshot of MS data containers; full Python 2.7 runtime and Native Processor execution were not performed.",
       "Operation opcode names are resolved through the recovered authoritative Operation Profile; parameter contracts remain independently unverified."]}}
    return doc


def run(on_document=None):
    """Build module IR; optionally visit each document after schema validation.

    The callback runs before the document is serialized and is not included in
    the generated report or output files.
    """
    import fastjsonschema
    reg=json.loads((SCHEMA_DIR/"module_registry.json").read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True,exist_ok=True)
    report={"ir_version":IR_VERSION,"pipeline":"MS capture -> Canonical IR v1 adapter","modules":[],"summary":{}}
    for entry in reg["modules"]:
        mid=entry["module_id"]
        result={"module_id":mid,"status":"failed"}
        try:
            doc=build_document(entry)
            schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8"))
            validator=fastjsonschema.compile(schema)
            validator(doc)
            if on_document is not None:
                on_document(doc)
            path=OUT_DIR/(mid+".ir.json")
            path.write_text(json.dumps(doc,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
            result.update(status="schema_validated",record_count=len(doc["records"]),output=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        except Exception as e:
            result["error"]="%s: %s"%(type(e).__name__,e)
        report["modules"].append(result)
    report["summary"]={"total":len(report["modules"]),"schema_validated":sum(x["status"]=="schema_validated" for x in report["modules"]),"failed":sum(x["status"]!="schema_validated" for x in report["modules"]),"records":sum(x.get("record_count",0) for x in report["modules"])}
    (OUT_DIR/"run_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report

if __name__ == "__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
