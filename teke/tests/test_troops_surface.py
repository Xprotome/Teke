# -*- coding: utf-8 -*-
"""Troops canonical Teke surface: packed fields decode/encode and roundtrip."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from module_ir import troops  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")


def _load():
    return json.loads((IR_DIR / "troops.ir.json").read_text(encoding="utf-8"))


class TroopsSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = _load()
        cls.text = troops.emit_document(cls.document)

    def test_roundtrip_1072_records(self):
        parsed = troops.parse_document(self.text, schema_dir=SCHEMA_DIR)
        self.assertEqual(len(parsed["records"]), 1072)
        for original, rebuilt in zip(self.document["records"], parsed["records"]):
            self.assertEqual(original["semantic"], rebuilt["semantic"],
                             original["semantic"]["id"]["name"])

    def test_attributes_are_decoded(self):
        self.assertIn("attributes:", self.text)
        self.assertIn("strength = 4", self.text)
        self.assertIn("level = 41", self.text)

    def test_proficiencies_are_named(self):
        self.assertIn("proficiencies:", self.text)
        self.assertIn("one_handed = 250", self.text)
        self.assertIn("firearm = 0", self.text)

    def test_skills_use_knows_symbols(self):
        self.assertIn("skills |= knows_leadership_9", self.text)
        self.assertNotIn("skills = 143561", self.text)

    def test_flags_and_refs_are_symbolic(self):
        self.assertIn("flag |= tf_hero", self.text)
        self.assertIn("faction = fac_kingdom_5", self.text)
        self.assertIn("scene = scn_zendar_center|entry(1)", self.text)

    def test_inventory_lists_item_symbols(self):
        self.assertIn("inventory:", self.text)
        self.assertIn("itm_heraldic_mail_with_tabard", self.text)


class TroopsNegativeTests(unittest.TestCase):
    def _parse(self, body):
        return troops.parse_document("troops:\n    trp_x:\n" + body)

    def test_missing_attributes_is_rejected(self):
        body = '        name = "X"\n        plural_name = "X"\n'
        body += "        proficiencies:\n            one_handed = 0\n"
        body += "        face_code_1:\n            words = [0 0 0 0]\n"
        body += "        face_code_2:\n            words = [0 0 0 0]\n"
        with self.assertRaisesRegex(Exception, "missing attributes"):
            self._parse(body)

    def test_unknown_flag_is_rejected(self):
        body = '        name = "X"\n        plural_name = "X"\n        flag |= tf_made_up\n'
        with self.assertRaisesRegex(Exception, "unknown troop flag"):
            self._parse(body)

    def test_bad_scene_expression_is_rejected(self):
        body = '        name = "X"\n        plural_name = "X"\n        scene = town centre\n'
        with self.assertRaisesRegex(Exception, "scene"):
            self._parse(body)

    def test_face_words_must_have_four_values(self):
        body = '        name = "X"\n        plural_name = "X"\n'
        body += "        face_code_1:\n            words = [1 2 3]\n"
        with self.assertRaisesRegex(Exception, "face words"):
            self._parse(body)

    def test_unknown_skill_token_is_rejected(self):
        body = '        name = "X"\n        plural_name = "X"\n        skills |= knows_made_up_3\n'
        with self.assertRaisesRegex(Exception, "unknown skill token"):
            self._parse(body)


if __name__ == "__main__":
    unittest.main()
