# -*- coding: utf-8 -*-
"""Strings canonical Teke surface plus the Teke -> IR -> TXT compile check.

Strings is the dependency-free reference module: it has no resource references,
no operation blocks and no flag domains, so it isolates the Teke/IR/TXT seam.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from module_ir import strings  # noqa: E402
from ir_v1.ir_to_txt import compile_document  # noqa: E402

BUILD = ROOT / "ir" / "build"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")
NATIVE_TXT = ROOT / "vendor" / "Native" / "strings.txt"


def _load():
    return json.loads((BUILD / "txt_to_ir_v1_all" / "json_compat" / "strings.ir.json").read_text(encoding="utf-8"))


class StringsSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = _load()
        cls.text = strings.emit_document(cls.document)

    def test_emit_is_readable_and_rejects_ir_wrappers(self):
        self.assertTrue(self.text.startswith("strings:"))
        self.assertIn('str_no_string: "NO_STRING!"', self.text)
        self.assertNotIn("payload", self.text)
        self.assertNotIn("semantic", self.text)

    def test_non_symbol_resource_ids_are_quoted(self):
        self.assertIn('"str_num_companion_stacks_=_reg10":', self.text)

    def test_roundtrip_3399_records(self):
        parsed = strings.parse_document(self.text, schema_dir=SCHEMA_DIR)
        self.assertEqual(len(parsed["records"]), 3399)
        for original, rebuilt in zip(self.document["records"], parsed["records"]):
            self.assertEqual(original["identity"], rebuilt["identity"])
            self.assertEqual(original["semantic"], rebuilt["semantic"])

    def test_warband_text_markers_are_kept_verbatim(self):
        parsed = strings.parse_document(self.text)
        by_name = {r["identity"]["name"]: r["semantic"]["payload"]["text_encoded"] for r in parsed["records"]}
        self.assertIn("{s14}", by_name["str_updating_faction_notes_for_s14_temp_=_reg4"])
        self.assertTrue(any("{!}" in text for text in by_name.values()))
        self.assertTrue(any("{s1}" in text for text in by_name.values()))
        self.assertTrue(any("^^" in text for text in by_name.values()))
        self.assertTrue(any("^" in text for text in by_name.values()))


class StringsCompileTests(unittest.TestCase):
    def test_teke_to_ir_to_txt_is_byte_exact(self):
        document = _load()
        parsed = strings.parse_document(strings.emit_document(document), schema_dir=SCHEMA_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "strings.txt"
            result = compile_document(parsed, output)
            self.assertEqual(result["backend"], "semantic_writer_v1")
            self.assertEqual(output.read_bytes(), NATIVE_TXT.read_bytes())

    def test_compiled_output_changes_when_teke_changes(self):
        document = _load()
        parsed = strings.parse_document(strings.emit_document(document), schema_dir=SCHEMA_DIR)
        parsed["records"][0]["semantic"]["payload"]["text_encoded"] = "MUTATED_TEXT"
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "strings.txt"
            compile_document(parsed, output)
            self.assertNotEqual(output.read_bytes(), NATIVE_TXT.read_bytes())
            self.assertIn(b"MUTATED_TEXT", output.read_bytes())


class StringsNegativeTests(unittest.TestCase):
    def _parse(self, body):
        return strings.parse_document("strings:\n    str_x:\n" + body)

    def test_missing_text_is_rejected(self):
        with self.assertRaisesRegex(Exception, "missing a text field"):
            strings.parse_document("strings:\n    str_x:\n")

    def test_inline_unquoted_value_is_rejected(self):
        with self.assertRaisesRegex(Exception, "double-quoted"):
            strings.parse_document("strings:\n    str_x: hello\n")

    def test_unknown_field_is_rejected(self):
        with self.assertRaisesRegex(Exception, "unknown string field"):
            self._parse("        title = \"x\"\n")

    def test_duplicate_text_is_rejected(self):
        with self.assertRaisesRegex(Exception, "duplicate text"):
            self._parse('        text = "a"\n        text = "b"\n')

    def test_unquoted_text_is_rejected(self):
        with self.assertRaisesRegex(Exception, "double-quoted"):
            self._parse("        text = hello\n")

    def test_bad_root_is_rejected(self):
        with self.assertRaisesRegex(Exception, "expected `strings:`"):
            strings.parse_document("items:\n    x:\n")


if __name__ == "__main__":
    unittest.main()
