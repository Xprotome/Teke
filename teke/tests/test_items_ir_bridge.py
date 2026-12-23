from __future__ import annotations
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
from ir_bridge import emit_ir_document, parse_teke_document, _default_schema_dir
from tirb.io import semantic_projection


class ItemsIRBridgeTests(unittest.TestCase):
    def test_default_schema_path_resolves_in_distributed_layout(self):
        self.assertTrue((_default_schema_dir() / "items.schema.json").is_file())

    def _roundtrip(self, relative):
        source = json.loads((ROOT / relative).read_text(encoding="utf-8"))
        text = emit_ir_document(source)
        rebuilt = parse_teke_document(text, schema_dir=_default_schema_dir())
        self.assertEqual(source["module_id"], rebuilt["module_id"])
        self.assertEqual(len(source["records"]), len(rebuilt["records"]))
        left_projection = semantic_projection(source)["records"]
        right_projection = semantic_projection(rebuilt)["records"]
        for index, (left, right) in enumerate(zip(left_projection, right_projection)):
            self.assertEqual(left, right, index)
        self.assertNotIn("source_record", text)
        self.assertNotIn("source_bytes_base64", text)

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "legacy JSON Items bridge is covered by tk ir tirb-roundtrip and items surface tests; use tk test --run-slow")
    def test_txt_origin_items_roundtrip(self):
        self._roundtrip("ir/build/txt_to_ir_v1_all/json_compat/items.ir.json")

    @unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "legacy MS JSON Items bridge is covered by tk ir items-verify and TIRB roundtrip; use tk test --run-slow")
    def test_ms_origin_normalized_items_roundtrip(self):
        self._roundtrip("ir/build/ms_to_ir_v1_normalized/items.ir.json")


if __name__ == "__main__":
    unittest.main()
