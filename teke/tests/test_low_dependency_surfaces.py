# -*- coding: utf-8 -*-
"""Low-dependency module surfaces: factions, quests, info_pages, triggers.

These are the modules Items depends on (factions for merchandise resolution)
plus the smallest payload modules, used to grow canonical Teke coverage before
the operation-heavy modules.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from module_ir import factions, info_pages, quests, triggers  # noqa: E402

BUILD = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")


def _load(module_id):
    return json.loads((BUILD / ("%s.ir.json" % module_id)).read_text(encoding="utf-8"))


class LowDependencyRoundtripTests(unittest.TestCase):
    def _roundtrip(self, module_id, profile, expected):
        document = _load(module_id)
        text = profile.emit_document(document)
        parsed = profile.parse_document(text, schema_dir=SCHEMA_DIR)
        self.assertEqual(len(parsed["records"]), expected)
        for original, rebuilt in zip(document["records"], parsed["records"]):
            self.assertEqual(original["identity"], rebuilt["identity"], module_id)
            self.assertEqual(original["semantic"], rebuilt["semantic"], module_id)
        return text

    def test_factions_34_records(self):
        text = self._roundtrip("factions", factions, 34)
        self.assertIn("fac_no_faction:", text)
        self.assertIn("relations:", text)
        self.assertNotIn('"payload"', text)

    def test_quests_91_records(self):
        text = self._roundtrip("quests", quests, 91)
        self.assertIn("qf_random_quest", text)

    def test_info_pages_6_records(self):
        self._roundtrip("info_pages", info_pages, 6)

    def test_triggers_25_records(self):
        self._roundtrip("triggers", triggers, 25)


class TriggerSurfaceFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = triggers.emit_document(_load("triggers"))

    def test_interval_fields_use_canonical_names(self):
        self.assertIn("check_interval = ", self.text)
        self.assertIn("delay_interval = ", self.text)
        self.assertIn("rearm_interval = ti_once", self.text)

    def test_empty_blocks_are_explicit_lists(self):
        self.assertIn("conditions: []", self.text)

    def test_operations_are_native_statements_not_json(self):
        self.assertIn("consequences:\n", self.text)
        self.assertNotIn('"opcode"', self.text)
        self.assertNotIn('{"', self.text)

    def test_interval_symbols_roundtrip(self):
        parsed = triggers.parse_document(self.text, schema_dir=SCHEMA_DIR)
        self.assertEqual(parsed["records"][0]["semantic"]["rearm_interval"], 100000000.0)


class LowDependencyNegativeTests(unittest.TestCase):
    def test_trigger_unknown_interval_symbol_is_rejected(self):
        body = (
            "triggers:\n    trigger_0000:\n"
            "        check_interval = 0.0\n"
            "        delay_interval = 0.0\n"
            "        rearm_interval = ti_not_real\n"
        )
        with self.assertRaisesRegex(Exception, "unknown trigger interval"):
            triggers.parse_document(body)

    def test_trigger_missing_interval_is_rejected(self):
        body = "triggers:\n    trigger_0000:\n        check_interval = 0.0\n"
        with self.assertRaisesRegex(Exception, "missing `delay_interval`"):
            triggers.parse_document(body)

    def test_quest_unknown_flag_is_rejected(self):
        body = (
            "quests:\n    qst_x:\n"
            '        name = "X"\n'
            "        flag |= qf_made_up\n"
            '        description = "d"\n'
        )
        with self.assertRaisesRegex(Exception, "unknown quest flag"):
            quests.parse_document(body)

    def test_faction_missing_coherence_is_rejected(self):
        body = (
            "factions:\n"
            "    fac_a:\n"
            '        name = "A"\n'
            "        flag = 0\n"
            "        color = 0xAAAAAA\n"
        )
        with self.assertRaisesRegex(Exception, "missing `coherence`"):
            factions.parse_document(body)

    def test_faction_self_relation_is_rejected(self):
        body = (
            "factions:\n"
            "    fac_a:\n"
            '        name = "A"\n'
            "        flag = 0\n"
            "        coherence = 0.5\n"
            "        relations:\n"
            "            fac_a = 0.5\n"
            "        ranks = []\n"
            "        color = 0xAAAAAA\n"
        )
        with self.assertRaisesRegex(Exception, "self relation"):
            factions.parse_document(body)


if __name__ == "__main__":
    unittest.main()
