# -*- coding: utf-8 -*-
"""Parties / Party Templates canonical Teke surface.

Reference fields (`party_template`, `faction`, `ai_target`) are compared by
build index: the TXT-origin IR keeps placeholder names (`compiled-index-N`)
while the Teke side resolves real symbols.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from module_ir import operands, parties, party_templates  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")
REF_KEYS = ("party_template", "faction", "ai_target")


def _load(module):
    return json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))


def _normalize(semantic):
    data = copy.deepcopy(semantic)
    for key in REF_KEYS:
        ref = data.get(key)
        if isinstance(ref, dict):
            data[key] = ref.get("build_index")
    return data


class PartyTemplateSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = operands.OperandCodec(IR_DIR)
        cls.document = _load("party_templates")
        cls.text = party_templates.emit_document(cls.document, codec=cls.codec)

    def test_roundtrip_63_records(self):
        parsed = party_templates.parse_document(self.text, schema_dir=SCHEMA_DIR, codec=self.codec)
        self.assertEqual(len(parsed["records"]), 63)
        for original, rebuilt in zip(self.document["records"], parsed["records"]):
            self.assertEqual(original["semantic"]["payload"], rebuilt["semantic"]["payload"])

    def test_icon_and_carry_goods_are_symbolic(self):
        self.assertIn("icon_gray_knight", self.text)
        self.assertIn("carries_goods(10)", self.text)

    def test_members_use_troop_symbols(self):
        self.assertIn("[trp_cattle 80 120 0]", self.text)
        self.assertIn("[]", self.text)


class PartiesSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = operands.OperandCodec(IR_DIR)
        cls.document = _load("parties")
        cls.text = parties.emit_document(cls.document, codec=cls.codec)

    def test_roundtrip_240_records(self):
        parsed = parties.parse_document(self.text, schema_dir=SCHEMA_DIR, codec=self.codec)
        self.assertEqual(len(parsed["records"]), 240)
        for original, rebuilt in zip(self.document["records"], parsed["records"]):
            self.assertEqual(_normalize(original["semantic"]), _normalize(rebuilt["semantic"]),
                             original["semantic"]["id"]["name"])

    def test_references_are_resolved_symbols(self):
        self.assertIn("party_template = pt_none", self.text)
        self.assertIn("faction = fac_player_faction", self.text)
        self.assertIn("ai_target = p_main_party", self.text)

    def test_flags_enums_and_position(self):
        self.assertIn("pf_limit_members", self.text)
        self.assertIn("ai_behavior = ai_bhvr_hold", self.text)
        self.assertIn("position = [17.0 52.5]", self.text)

    def test_stacks_use_troop_symbols(self):
        self.assertIn("[trp_player 1 0]", self.text)


class PartyNegativeTests(unittest.TestCase):
    def test_party_unknown_field_is_rejected(self):
        body = (
            "parties:\n    p_x:\n"
            '        name = "X"\n'
            "        transport = 1\n"
        )
        with self.assertRaisesRegex(Exception, "unknown party field"):
            parties.parse_document(body)

    def test_party_bad_position_is_rejected(self):
        body = (
            "parties:\n    p_x:\n"
            '        name = "X"\n'
            "        position = [1.0]\n"
        )
        with self.assertRaisesRegex(Exception, "position needs x and y"):
            parties.parse_document(body)

    def test_template_member_slot_arity_is_rejected(self):
        body = (
            "party_templates:\n    pt_x:\n"
            '        name = "X"\n'
            "        members:\n"
            "            [trp_x 1]\n"
        )
        with self.assertRaisesRegex(Exception, "member slot needs 4 values"):
            party_templates.parse_document(body)


if __name__ == "__main__":
    unittest.main()
