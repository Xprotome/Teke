# -*- coding: utf-8 -*-
"""Single-module compile: canonical Teke -> Canonical IR -> Native TXT.

Covers every module that already has a canonical Teke surface.  Six of them are
byte exact against the Native baseline; ``items`` is token-equal but differs on
one line by a preserved source space (the original TXT had two spaces before a
mesh flag, recorded in IR ``preservation.format_hints`` and not carried by the
canonical Teke form).
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from module_ir import factions, info_pages, items, parties, party_templates, quests, strings, triggers, troops  # noqa: E402
from ir_v1.ir_to_txt import compile_document  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")
NATIVE = ROOT / "vendor" / "Native"


def _registry():
    data = json.loads((ROOT / "ir" / "schemas" / "v1" / "module_registry.json").read_text(encoding="utf-8"))
    return {entry["module_id"]: entry["txt_file"] for entry in data["modules"]}


class ModuleCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.txt = _registry()
        cls.profiles = {
            "items": items,
            "strings": strings,
            "factions": factions,
            "quests": quests,
            "info_pages": info_pages,
            "parties": parties,
            "party_templates": party_templates,
            "triggers": triggers,
            "troops": troops,
        }
        names, index = items.load_faction_map(IR_DIR)
        cls.faction_names, cls.faction_index = names, index

    def _compile(self, module):
        profile = self.profiles[module]
        document = json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
        kwargs = {"schema_dir": SCHEMA_DIR}
        if module == "items":
            text = profile.emit_document(document, faction_names=self.faction_names)
            kwargs["faction_index"] = self.faction_index
        else:
            text = profile.emit_document(document)
        parsed = profile.parse_document(text, **kwargs)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / self.txt[module]
        compile_document(parsed, target)
        return target.read_bytes()

    def test_six_modules_compile_byte_exact(self):
        for module in ("strings", "factions", "quests", "info_pages", "triggers", "troops",
                       "parties", "party_templates"):
            with self.subTest(module=module):
                expected = (NATIVE / self.txt[module]).read_bytes()
                self.assertEqual(self._compile(module), expected)

    def test_items_compile_is_token_equal(self):
        expected = (NATIVE / self.txt["items"]).read_bytes()
        actual = self._compile("items")
        self.assertNotEqual(actual, expected, "a preserved source space makes byte equality impossible")
        self.assertEqual(
            [" ".join(line.split()) for line in actual.decode("utf-8").splitlines()],
            [" ".join(line.split()) for line in expected.decode("utf-8").splitlines()],
        )


if __name__ == "__main__":
    unittest.main()
