# -*- coding: utf-8 -*-
"""Operand decoding: packed TXT integers -> readable Teke symbols and back."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from module_ir import operands, operations  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
NAMES = ROOT / "teke" / "catalogue" / "operand_names.json"


def _load(module):
    return json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))


def _all_operations(module):
    document = _load(module)
    for record_index, record in enumerate(document["records"]):
        semantic = record["semantic"]
        for key, block in (("conditions", 0), ("consequences", 1), ("operations", 0)):
            for op in semantic.get(key) or []:
                yield record_index, block, op
        for block_index, trigger in enumerate(semantic.get("triggers") or []):
            for op in trigger.get("operations") or []:
                yield record_index, block_index, op


class OperandDecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = operands.OperandCodec(IR_DIR, NAMES)

    def test_names_sidecar_exists(self):
        self.assertTrue(NAMES.is_file(), "run teke/tools/build_operand_names.py")
        data = json.loads(NAMES.read_text(encoding="utf-8"))
        self.assertEqual(len(data["global_variables"]), 1259)
        self.assertEqual(len(data["quick_strings"]), 691)
        self.assertEqual(len(data["locals"]["items"]), 620)
        self.assertEqual(len(data["locals"]["triggers"]), 25)

    def test_tag_layout(self):
        # local #0 of item 290 is :agent_no
        text, note = self.codec.decode(0x11 << 56, module="items", record=290, block=0)
        self.assertEqual((text, note), ("agent_no", None))
        # script #411 = shield_item_set_banner
        text, note = self.codec.decode(411 | (13 << 56), module="items", record=290, block=0)
        self.assertEqual((text, note), ("script_shield_item_set_banner", None))
        # tableau #21 = tab_heraldic_armor_a -> source spelling
        text, note = self.codec.decode(21 | (24 << 56), module="items", record=290, block=0)
        self.assertEqual((text, note), ("tableau_heraldic_armor_a", None))
        # register
        self.assertEqual(self.codec.decode(12 | (1 << 56)), ("reg12", None))
        # global variable #100
        text, note = self.codec.decode(100 | (2 << 56))
        self.assertEqual((text, note), ("$caravan_escort_state", None))

    def test_all_items_and_triggers_operands_roundtrip(self):
        for module in ("items", "triggers"):
            for record_index, block, op in _all_operations(module):
                line = operations.emit_operation(
                    op, self.codec, module=module, record=record_index, block=block
                )
                tokens = line.split("#", 1)[0].split()
                rebuilt = operations.parse_operation(
                    tokens, self.codec, module=module, record=record_index, block=block
                )
                self.assertEqual(rebuilt["parameters"], op["parameters"], line)

    def test_unresolved_operand_is_marked_and_preserved(self):
        op = {"opcode": "store_trigger_param_1", "parameters": [0x11 << 56 | 99], "source_order": 0}
        line = operations.emit_operation(op, self.codec, module="items", record=0, block=0)
        self.assertIn("# unresolved:", line)
        self.assertIn("local", line)
        tokens = line.split("#", 1)[0].split()
        rebuilt = operations.parse_operation(tokens, self.codec, module="items", record=0, block=0)
        self.assertEqual(rebuilt["parameters"], op["parameters"])

    def test_unknown_register_or_literal_stays_numeric_without_marker(self):
        op = {"opcode": "set_position_delta", "parameters": [0, 60, 0], "source_order": 0}
        line = operations.emit_operation(op, self.codec, module="items", record=0, block=0)
        self.assertEqual(line, "set_position_delta 0 60 0")
        self.assertNotIn("unresolved", line)

    def test_item_trigger_matches_native_source_exactly(self):
        codec = operands.OperandCodec(IR_DIR, NAMES)
        document = _load("items")
        record = document["records"][290]
        op = record["semantic"]["triggers"][0]["operations"][2]
        line = operations.emit_operation(op, codec, module="items", record=290, block=0)
        self.assertEqual(
            line,
            "call script_shield_item_set_banner tableau_heraldic_armor_a agent_no troop_no",
        )


if __name__ == "__main__":
    unittest.main()
