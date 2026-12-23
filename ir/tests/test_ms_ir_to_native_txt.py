import json
import pathlib
import sys
import tempfile
import unittest
import os

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
from ir_v1.ms_ir_to_native_txt import compile_ms_directory
from compile_and_verify_ms_ir_to_txt import compare_operation_blocks


class MSIRToNativeTXTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads((ROOT / 'schemas/v1/module_registry.json').read_text(encoding='utf-8'))
        cls.ms_docs = {p.name[:-8]: json.loads(p.read_text(encoding='utf-8'))
                       for p in (ROOT / 'build/ms_to_ir_v1_all/json_compat').glob('*.ir.json')}
        cls.txt_docs = {p.name[:-8]: json.loads(p.read_text(encoding='utf-8'))
                        for p in (ROOT / 'build/txt_to_ir_v1_all/json_compat').glob('*.ir.json')}

    def test_operation_binding_matches_txt_ir(self):
        result = compare_operation_blocks(self.ms_docs, self.txt_docs)
        self.assertEqual(result['total_ms_operations'], 85308)
        self.assertEqual(result['compared_operations'], 84745)
        self.assertEqual(result['mismatch_count'], 0)
        self.assertEqual(result['quick_string_count'], 691)
        self.assertEqual(result['global_variable_slot_count'], 1259)

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "full 27-module MS->TXT compile is covered by tk ir compare-source-txt; use tk test --run-slow")
    def test_all_ms_modules_compile_and_only_strings_has_source_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = compile_ms_directory(ROOT / 'build/ms_to_ir_v1_all', tmp)
            self.assertEqual(result['status'], 'compiled')
            self.assertEqual(len(result['modules']), 27)
            self.assertEqual(result['quick_strings'], 691)
            expected_mismatches = []
            for entry in self.registry['modules']:
                filename = entry['txt_file']
                expected = (ROOT.parent / 'vendor' / 'Native' / filename).read_bytes()
                actual = (pathlib.Path(tmp) / filename).read_bytes()
                if expected != actual:
                    expected_mismatches.append(entry['module_id'])
            self.assertEqual(expected_mismatches, ['strings'])

            ms_strings = self.ms_docs['strings']['records']
            txt_strings = self.txt_docs['strings']['records']
            ms_by_name = {r['semantic']['payload'][0]: r['semantic']['payload'][1] for r in ms_strings}
            txt_by_name = {r['identity']['name'].removeprefix('str_'): r['semantic']['payload']['text_encoded'] for r in txt_strings}
            self.assertEqual(len(ms_by_name['credits_3']), 138)
            self.assertEqual(len(txt_by_name['credits_3']), 155)
            self.assertEqual(len(ms_by_name['credits_9']), 2883)
            self.assertEqual(len(txt_by_name['credits_9']), 2971)


if __name__ == '__main__':
    unittest.main(verbosity=2)
