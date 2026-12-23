# -*- coding: utf-8 -*-
"""All 27 modules: IR -> Teke -> IR and Teke -> IR -> TXT.

Modules with a hand profile and the schema-driven generic tier are both covered.
TXT comparison is numeric-aware: some writers intentionally re-format floats
(``0.0`` -> ``0.000000``), so byte equality is not required for every module.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

import module_surface as surface  # noqa: E402
from ir_v1.ir_to_txt import compile_document  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
NATIVE = ROOT / "vendor" / "Native"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")


@unittest.skipUnless(os.environ.get("TEKE_RUN_SLOW_TESTS") == "1", "slow full 27-module surface integration; use tk test --run-slow")
class AllModulesSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = surface._registry()
        cls.faction_names, cls.faction_index = surface._factions("items", IR_DIR)
        cls.results = {}
        for module, profile in surface.PROFILES.items():
            document = json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
            emit_kwargs = {"faction_names": cls.faction_names} if module == "items" else {}
            text = profile.emit_document(document, **emit_kwargs)
            parse_kwargs = {"schema_dir": SCHEMA_DIR}
            if module == "items":
                parse_kwargs["faction_index"] = cls.faction_index
            rebuilt = profile.parse_document(text, **parse_kwargs)
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / cls.registry[module]
                compile_document(rebuilt, target)
                expected = (NATIVE / cls.registry[module]).read_bytes()
                actual = target.read_bytes()
            cls.results[module] = (document, rebuilt, actual, expected)

    def test_roundtrip_for_every_module(self):
        self.assertEqual(len(surface.PROFILES), 27)
        for module, (original, rebuilt, _actual, _expected) in self.results.items():
            with self.subTest(module=module):
                self.assertEqual(len(original["records"]), len(rebuilt["records"]))
                for before, after in zip(original["records"], rebuilt["records"]):
                    oi, osem = surface._norm(before)
                    ri, rsem = surface._norm(after)
                    self.assertEqual(osem, rsem, module)
                    self.assertEqual(oi, ri, module)

    def test_compile_matches_native_tokens(self):
        for module, (_original, _rebuilt, actual, expected) in self.results.items():
            with self.subTest(module=module):
                self.assertTrue(surface._numeric_lines_equal(actual, expected), module)


if __name__ == "__main__":
    unittest.main()
