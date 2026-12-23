# -*- coding: utf-8 -*-
import json
import unittest
from pathlib import Path

from teke.src.module_ir.items_profile import emit_document, normalize_record

ROOT = Path(__file__).resolve().parents[2]


class ItemsProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = ROOT / "ir" / "build"
        cls.txt = json.loads((build / "txt_to_ir_v1_all" / "json_compat" / "items.ir.json").read_text(encoding="utf-8"))
        cls.ms = json.loads((build / "ms_to_ir_v1_normalized" / "items.ir.json").read_text(encoding="utf-8"))
        cls.ms_raw = json.loads((build / "ms_to_ir_v1_all" / "json_compat" / "items.ir.json").read_text(encoding="utf-8"))

    def test_all_txt_records_emit(self):
        output = emit_document(self.txt)
        self.assertEqual(output.count("\n    itm_"), 620)
        self.assertIn("flag = 0x", output)
        self.assertIn("stats:\n", output)
        self.assertIn("weight = 1.5", output)

    def test_all_normalized_ms_records_emit(self):
        output = emit_document(self.ms)
        self.assertEqual(output.count("\n    itm_"), 620)
        self.assertIn("merchandise_factions =", output)
        self.assertIn("triggers =", output)

    def test_txt_and_normalized_ms_semantics_match(self):
        self.assertEqual(len(self.txt["records"]), len(self.ms["records"]))
        trigger_deltas = 0
        for left, right in zip(self.txt["records"], self.ms["records"]):
            a, b = normalize_record(left), normalize_record(right)
            for key in a:
                if key == "triggers":
                    if a[key] != b[key]:
                        trigger_deltas += 1
                else:
                    self.assertEqual(a[key], b[key], "semantic field %s" % key)
        # The 32 known trigger-bearing source records still have different
        # opcode spellings in MS-origin IR (opcode_NNNN vs canonical names).
        self.assertEqual(trigger_deltas, 32)

    def test_raw_ms_packed_stats_are_not_silently_interpreted(self):
        with self.assertRaisesRegex(ValueError, "packed MS stats"):
            normalize_record(self.ms_raw["records"][0])

    def test_mesh_tuple_compatibility(self):
        record = self.ms_raw["records"][0]
        # A raw record is rejected first on packed stats; isolate mesh normalization.
        sem = dict(record["semantic"])
        sem["stats"] = dict(self.txt["records"][0]["semantic"]["stats"])
        normalized = normalize_record({"semantic": sem})
        self.assertEqual(normalized["mesh_variations"][0], {"mesh": "invalid_item", "flags": 0})


if __name__ == "__main__":
    unittest.main()
