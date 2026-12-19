from __future__ import annotations
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
from ir_bridge import emit_ir_document, parse_teke_document, _default_schema_dir


class ItemsIRBridgeTests(unittest.TestCase):
    def test_default_schema_path_resolves_in_distributed_layout(self):
        self.assertTrue((_default_schema_dir() / "items.schema.json").is_file())

    def _roundtrip(self, relative):
        source = json.loads((ROOT / relative).read_text(encoding="utf-8"))
        text = emit_ir_document(source)
        rebuilt = parse_teke_document(text, schema_dir=_default_schema_dir())
        self.assertEqual(source["module_id"], rebuilt["module_id"])
        self.assertEqual(len(source["records"]), len(rebuilt["records"]))
        for index, (left, right) in enumerate(zip(source["records"], rebuilt["records"])):
            self.assertEqual(left.get("identity"), right.get("identity"), index)
            self.assertEqual(left["semantic"], right["semantic"], index)
        self.assertNotIn("source_record", text)
        self.assertNotIn("source_bytes_base64", text)

    def test_txt_origin_items_roundtrip(self):
        self._roundtrip("ir/build/txt_to_ir_v1_all/items.ir.json")

    def test_ms_origin_normalized_items_roundtrip(self):
        self._roundtrip("ir/build/ms_to_ir_v1_normalized/items.ir.json")


if __name__ == "__main__":
    unittest.main()
