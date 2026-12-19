import json, pathlib, unittest
from jsonschema import Draft202012Validator
ROOT=pathlib.Path(__file__).resolve().parents[1]
SCHEMA_DIR=ROOT/"schemas"/"v1"
REG=json.loads((SCHEMA_DIR/"module_registry.json").read_text(encoding="utf-8"))
class SchemaContractTests(unittest.TestCase):
 def test_all_27_schemas_compile(self):
  files=list(SCHEMA_DIR.glob("*.schema.json")); self.assertEqual(len(files),27)
  for p in files: Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))
 def test_canonical_registry(self):
  self.assertEqual(REG["canonical_module_count"],27); self.assertEqual(len(set(REG["canonical_module_ids"])),27)
  self.assertEqual(REG["module_aliases"].get("tableau_materials"),"tableaus")
 def test_wrong_module_rejected(self):
  for mid in REG["canonical_module_ids"]:
   schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8")); v=Draft202012Validator(schema)
   doc={"ir_version":"1.0.0","module_id":"wrong","records":[],"preservation":{}}
   self.assertFalse(v.is_valid(doc),mid)
 def test_unknown_root_property_rejected(self):
  for mid in REG["canonical_module_ids"]:
   schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8")); v=Draft202012Validator(schema)
   doc={"ir_version":"1.0.0","module_id":mid,"records":[],"preservation":{},"surprise":1}
   self.assertFalse(v.is_valid(doc),mid)
 def test_unknown_record_property_rejected(self):
  for mid in REG["canonical_module_ids"]:
   schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8")); v=Draft202012Validator(schema)
   doc={"ir_version":"1.0.0","module_id":mid,"records":[{"semantic":{},"preservation":{}}],"preservation":{}}
   # An unknown record key is always forbidden, independently of semantic requirements.
   doc["records"][0]["unexpected"]=True
   self.assertFalse(v.is_valid(doc),mid)
 def test_unknown_semantic_property_rejected(self):
  for mid in REG["canonical_module_ids"]:
   schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8")); v=Draft202012Validator(schema)
   item=schema["properties"]["records"]["items"]
   semantic_props=item["properties"]["semantic"]["properties"]
   sem={}
   # Include minimal required values, then add a forbidden property.
   for key in item["properties"]["semantic"].get("required",[]):
    spec=semantic_props[key]
    if spec.get("type")=="string": sem[key]="x"
    elif spec.get("type")=="integer": sem[key]=0
    elif spec.get("type")=="number": sem[key]=0.0
    elif spec.get("type")=="array": sem[key]=[]
    elif spec.get("type")=="object": sem[key]={}
    else: sem[key]=None
   doc={"ir_version":"1.0.0","module_id":mid,"records":[{"semantic":sem,"preservation":{"source_record":None,"source_line":None,"source_record_index":None,"raw_tokens":[],"unavailable_fields":[],"notes":[]}}],"preservation":{"source_path":"x","source_filename":"x","source_sha256":"0"*64,"source_encoding":"utf-8","line_ending":"LF","reader_version":"1.0.0","source_format_version":None,"sidecar_files":[],"diagnostics":[]}}
   doc["records"][0]["semantic"]["__unknown__"]=1
   self.assertFalse(v.is_valid(doc),mid)
 def test_missing_required_root_property_rejected(self):
  for mid in REG["canonical_module_ids"]:
   schema=json.loads((SCHEMA_DIR/(mid+".schema.json")).read_text(encoding="utf-8")); v=Draft202012Validator(schema)
   doc={"ir_version":"1.0.0","module_id":mid,"records":[]}
   self.assertFalse(v.is_valid(doc),mid)
if __name__=="__main__": unittest.main()
