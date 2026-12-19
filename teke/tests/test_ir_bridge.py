from __future__ import annotations
import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "src"))
from ir_bridge import (
    TekeIRBridgeError,
    emit_ir_document,
    parse_teke_document,
)
from tirb.io import semantic_projection as canonical_semantic_projection
from ir_v1.ms_to_ir import opcode_name
from ir_v1.ir_to_txt import _operation_raw_code

IR_ROOT = ROOT / "ir" if (ROOT / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else ROOT
SCHEMAS = IR_ROOT / "schemas" / "v1"
TXT_IR = IR_ROOT / "build" / "txt_to_ir_v1_all" / "json_compat"
MS_IR = IR_ROOT / "build" / "ms_to_ir_v1_all" / "json_compat"


def semantic_projection(doc):
    return canonical_semantic_projection(doc)["records"]


class CanonicalIRTekeBridgeTests(unittest.TestCase):
    def _roundtrip_one(self, path):
        source = json.loads(path.read_text(encoding="utf-8"))
        teke = emit_ir_document(source, schema_dir=SCHEMAS)
        rebuilt = parse_teke_document(teke, schema_dir=SCHEMAS)
        self.assertEqual(source["module_id"], rebuilt["module_id"])
        self.assertEqual(len(source["records"]), len(rebuilt["records"]))
        for index, (left, right) in enumerate(zip(source["records"], rebuilt["records"])):
            self.assertEqual(left.get("identity"), right.get("identity"), "identity %d" % index)
            self.assertEqual(semantic_projection({"module_id":source["module_id"],"records":[left]})[0],
                             semantic_projection({"module_id":rebuilt["module_id"],"records":[right]})[0],
                             "semantic %d" % index)

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "large scripts Teke roundtrip is covered by tk ir tirb-roundtrip; use tk test --run-slow for the legacy JSON path")
    def test_txt_origin_scripts_roundtrip(self):
        self._roundtrip_one(TXT_IR / "scripts.ir.json")

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "MS-origin script surface roundtrip is covered by tk ir tirb-roundtrip; use tk test --run-slow for the legacy JSON path")
    def test_ms_origin_scripts_roundtrip(self):
        self._roundtrip_one(MS_IR / "scripts.ir.json")

    def test_resource_identity_and_build_binding_are_separate_in_teke(self):
        source = json.loads((TXT_IR / "animations.ir.json").read_text(encoding="utf-8"))
        teke = emit_ir_document(source, schema_dir=SCHEMAS)
        self.assertIn('identity = {"$resource_ref"', teke)
        self.assertIn('binding = {"build_index": 0}', teke)
        rebuilt = parse_teke_document(teke, schema_dir=SCHEMAS)
        self.assertEqual(source["records"][0]["identity"], rebuilt["records"][0]["identity"])

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "large scripts operation-modifier emission is covered by tk ir tirb-roundtrip; use tk test --run-slow")
    def test_operation_modifiers_are_explicit_and_reversible(self):
        source = json.loads((TXT_IR / "scripts.ir.json").read_text(encoding="utf-8"))
        changed = copy.deepcopy(source)
        op = changed["records"][0]["semantic"]["payload"]["operations"][0]
        op["opcode"] = "neg|this_or_next|eq"
        teke = emit_ir_document(changed, schema_dir=SCHEMAS)
        self.assertIn('"$operation"', teke)
        self.assertIn('"modifiers": ["neg", "this_or_next"]', teke)
        rebuilt = parse_teke_document(teke, schema_dir=SCHEMAS)
        self.assertEqual(semantic_projection(changed), semantic_projection(rebuilt))

    def test_opcode_modifiers_are_canonical_and_independent(self):
        self.assertEqual(opcode_name(31), "eq")
        self.assertEqual(opcode_name(31 | 0x80000000), "neg|eq")
        self.assertEqual(opcode_name(31 | 0x40000000), "this_or_next|eq")
        self.assertEqual(opcode_name(31 | 0xC0000000), "neg|this_or_next|eq")
        self.assertEqual(_operation_raw_code("neg|eq"), 31 | 0x80000000)
        self.assertEqual(_operation_raw_code("this_or_next|eq"), 31 | 0x40000000)
        self.assertEqual(_operation_raw_code("neq"), 31 | 0x80000000)

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "large scripts alias emission is covered by tk ir tirb-roundtrip; use tk test --run-slow for the legacy JSON path")
    def test_source_alias_is_emitted_as_canonical_opcode_plus_modifier(self):
        source = json.loads((TXT_IR / "scripts.ir.json").read_text(encoding="utf-8"))
        changed = copy.deepcopy(source)
        changed["records"][0]["semantic"]["payload"]["operations"][0]["opcode"] = "neq"
        teke = emit_ir_document(changed, schema_dir=SCHEMAS)
        self.assertIn('"opcode": "eq"', teke)
        self.assertIn('"modifiers": ["neg"]', teke)
        rebuilt = parse_teke_document(teke, schema_dir=SCHEMAS)
        self.assertEqual(rebuilt["records"][0]["semantic"]["payload"]["operations"][0]["opcode"], "neg|eq")

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "large scripts Teke emission is covered by tk ir tirb-roundtrip; use tk test --run-slow for the legacy JSON path")
    def test_preservation_snapshots_are_not_emitted(self):
        source = json.loads((TXT_IR / "scripts.ir.json").read_text(encoding="utf-8"))
        teke = emit_ir_document(source, schema_dir=SCHEMAS)
        self.assertNotIn("source_bytes_base64", teke)
        self.assertNotIn("source_record", teke)
        self.assertNotIn("raw_tokens", teke)

    def test_teke_string_escapes_roundtrip(self):
        from lang.tokens import tokenize
        from lang.parse import Parser
        source = '"line\\n\\u4e2d\\b"'
        node = Parser("").expr(tokenize(source), 1)
        self.assertEqual(node.value, "line\n中\b")

    def test_unknown_module_rejected(self):
        with self.assertRaises(TekeIRBridgeError):
            emit_ir_document({"module_id": "not_a_module", "records": []}, schema_dir=SCHEMAS)

    def test_duplicate_structural_field_rejected(self):
        source = "scripts:\n    game_start:\n        semantic = {}\n        semantic = {}\n"
        with self.assertRaises(TekeIRBridgeError):
            parse_teke_document(source, schema_dir=SCHEMAS)


if __name__ == "__main__":
    unittest.main()
