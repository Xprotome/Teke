# -*- coding: utf-8 -*-
"""MA layout record grouping syntax."""
import tempfile
import unittest
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from ma import layout as ma_layout  # noqa: E402


class MaLayoutGroupedTests(unittest.TestCase):
    def test_grouped_and_one_line_records_roundtrip(self):
        document = {
            "format": 3,
            "layout": "test",
            "definitions": [
                {"module": "troops", "kind": "face_keys", "path": "troops/face_keys.teke"}
            ],
            "modules": [
                {
                    "module": "dialogs",
                    "records": [
                        {"path": "dialogs/misc.teke", "id": "a", "occurrence": 1},
                        {"path": "dialogs/misc.teke", "id": "b", "occurrence": 1},
                        {"path": "dialogs/start.teke", "id": "c", "occurrence": 3},
                        {"path": "dialogs/party_tpl.teke", "id": "d", "occurrence": 1},
                        {"path": "dialogs/party_tpl.teke", "id": "d", "occurrence": 2},
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "module_architecture.fst"
            ma_layout.write(path, document)
            text = path.read_text(encoding="utf-8")
            self.assertIn("    dialogs/misc.teke\n", text)
            self.assertIn("        a\n", text)
            self.assertIn("    dialogs/start.teke\tc\t3\n", text)
            self.assertEqual(ma_layout.read(path), document)

    def test_tab_indented_group_is_accepted(self):
        text = """fst 3
layout test

module dialogs
    dialogs/misc.teke
\tdlga_a:b
\tdlga_b:c

    dialogs/start.teke\tdlga_start:close_window.3
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.fst"
            path.write_text(text, encoding="utf-8")
            document = ma_layout.read(path)
        self.assertEqual(
            document["modules"][0]["records"],
            [
                {"path": "dialogs/misc.teke", "id": "dlga_a:b", "occurrence": 1},
                {"path": "dialogs/misc.teke", "id": "dlga_b:c", "occurrence": 1},
                {"path": "dialogs/start.teke", "id": "dlga_start:close_window.3", "occurrence": 1},
            ],
        )


if __name__ == "__main__":
    unittest.main()
