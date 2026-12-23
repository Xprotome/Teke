# -*- coding: utf-8 -*-
"""Reference MA tree: desired file organisation plus record_order compilation.

``build_ma_tree.py`` reads ``_meta/record_order.tsv`` from the reference
``MA_from_NVsource`` archive and writes canonical Teke at the same relative
paths.  ``ma_compile.py --record-order`` rebuilds the Native TXT from that tree.
"""
import tempfile
import unittest
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

import build_ma_tree  # noqa: E402
import ma_compile  # noqa: E402

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
NATIVE = ROOT / "vendor" / "Native"
ZIP = ROOT / "_archive" / "MA_from_NVsource.zip"


@unittest.skipUnless(ZIP.is_file(), "optional MA_from_NVsource reference archive is not installed")
class ReferenceMATreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.ma = root / "ma"
        cls.build = build_ma_tree.build(ZIP, cls.ma, IR_DIR)
        cls.out = root / "txt"
        cls.report = ma_compile.compile_ma_tree(
            cls.ma,
            cls.out,
            fst_path=cls.ma / "module_architecture.fst",
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_tree_has_reference_organisation(self):
        self.assertTrue((self.ma / "items" / "armor.teke").is_file())
        self.assertTrue((self.ma / "troops" / "swadian.teke").is_file())
        self.assertTrue((self.ma / "parties" / "parties" / "towns.teke").is_file())
        self.assertTrue((self.ma / "triggers" / "simple" / "daily.teke").is_file())
        self.assertTrue((self.ma / "module_architecture.fst").is_file())
        self.assertFalse((self.ma / "_meta").exists())
        self.assertTrue((self.ma / "troops" / "face_keys.teke").is_file())
        self.assertTrue((self.ma / "sounds" / "sounds.teke").is_file())
        self.assertTrue((self.ma / "sounds" / "sound_samples.teke").is_file())
        self.assertTrue((self.ma / "sounds" / "music.teke").is_file())
        self.assertTrue((self.ma / "parties" / "parties" / "bandits.teke").is_file())
        self.assertEqual(len(self.build["modules"]), 27)

    def test_all_modules_compile_token_equal(self):
        registry = ma_compile._registry()
        self.assertEqual(len(self.report["modules"]), 27)
        byte_exact = 0
        for entry in self.report["modules"]:
            actual = Path(entry["out"]).read_bytes()
            expected = (NATIVE / registry[entry["module"]]).read_bytes()
            self.assertTrue(ma_compile._numeric_lines_equal(actual, expected), entry["module"])
            if actual == expected:
                byte_exact += 1
        # Formatting-only differences are expected for the preservation-hint
        # modules (items whitespace, animations/map_icons/particles floats).
        self.assertGreaterEqual(byte_exact, 23)


if __name__ == "__main__":
    unittest.main()
