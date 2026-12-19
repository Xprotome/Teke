import gzip, json, pathlib, unittest, os
from ir_v1.ms_to_ir_v1 import ROOT, CAPTURE_DIR, OUT_DIR, SCHEMA_DIR
import fastjsonschema

@unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "full 27-module MSpy schema/preservation audit; use tk test --run-slow")
class MSToIRV1Tests(unittest.TestCase):
    def test_all_27_modules_schema_and_count(self):
        reg=json.loads((SCHEMA_DIR/'module_registry.json').read_text(encoding='utf-8'))
        manifest=json.loads((CAPTURE_DIR/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(reg['modules']),27)
        cap={x['module_id']:x for x in manifest['modules']}
        self.assertEqual(set(cap),{x['module_id'] for x in reg['modules']})
        for e in reg['modules']:
            mid=e['module_id']
            doc=json.loads((OUT_DIR/'json_compat'/(mid+'.ir.json')).read_text(encoding='utf-8'))
            self.assertEqual(doc['module_id'],mid)
            self.assertEqual(len(doc['records']),cap[mid]['record_count'])
            schema=json.loads((SCHEMA_DIR/(mid+'.schema.json')).read_text(encoding='utf-8'))
            fastjsonschema.compile(schema)(doc)


    def test_decoded_operation_blocks_use_catalogue_profile(self):
        import gzip
        from ir_v1.ms_to_ir_v1 import _OPCODE_PROFILE
        operation_count=0
        def walk(value):
            nonlocal operation_count
            if isinstance(value,dict):
                if {"opcode","parameters","source_order"} <= set(value):
                    operation_count += 1
                    self.assertFalse(value["opcode"].startswith("unknown_opcode_"), value)
                for child in value.values(): walk(child)
            elif isinstance(value,list):
                for child in value: walk(child)
        for path in (OUT_DIR/"json_compat").glob("*.ir.json"):
            if path.name == "run_report.json": continue
            doc=json.loads(path.read_text(encoding="utf-8"))
            for record in doc["records"]: walk(record.get("semantic",{}))
        self.assertGreater(operation_count,80000)
        # Definitions are grouped by unique numeric opcode; source aliases are
        # retained inside each definition rather than counted as duplicate codes.
        self.assertGreater(len(_OPCODE_PROFILE),1000)
        alias_count = sum(len(definition.get("aliases", [])) for definition in _OPCODE_PROFILE.values())
        self.assertGreater(alias_count,1000)

    def test_exact_raw_record_preservation_and_order(self):
        reg=json.loads((SCHEMA_DIR/'module_registry.json').read_text(encoding='utf-8'))
        for e in reg['modules']:
            mid=e['module_id']
            cap=json.loads(gzip.open(CAPTURE_DIR/(mid+'.json.gz'),'rt',encoding='utf-8').read())
            doc=json.loads((OUT_DIR/'json_compat'/(mid+'.ir.json')).read_text(encoding='utf-8'))
            raw=cap['data']['items']
            self.assertEqual(len(raw),len(doc['records']))
            for i,rec in enumerate(doc['records']):
                self.assertEqual(rec['preservation']['source_record'],raw[i])
                self.assertEqual(rec['preservation']['source_record_index'],i)

if __name__=='__main__': unittest.main(verbosity=2)
