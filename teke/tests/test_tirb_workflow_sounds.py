# -*- coding: utf-8 -*-
"""Regression coverage for the document-level Sounds sample table."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "src"))

from ir_bridge import _validate_document
from ir_v1.ir_to_txt import compile_document
from tirb.io import assert_semantic_equal
from tirb_workflow import _emit_roundtrip_teke, _parse_roundtrip_teke


class SoundsTirbRoundtripTests(unittest.TestCase):
    def test_sound_samples_survive_teke_roundtrip_and_compile(self):
        document = {
            "ir_version": "1.0.0",
            "module_id": "sounds",
            "records": [{
                "identity": {
                    "domain": "native", "namespace": "sounds",
                    "name": "snd_test", "build_index": 0,
                },
                "semantic": {"payload": {
                    "flags": 1,
                    "samples": [{"sample_index": 0, "sample_flags": 0}],
                }},
                "preservation": {
                    "source_record": "snd_test 1 1 0 0", "source_line": 1,
                    "source_record_index": 0, "raw_tokens": [],
                    "unavailable_fields": [], "notes": [],
                },
            }],
            "preservation": {
                "source_path": "sounds.txt", "source_filename": "sounds.txt",
                "source_sha256": "0" * 64, "source_encoding": "utf-8",
                "line_ending": "LF", "reader_version": "1.0.0",
                "source_format_version": "3", "sidecar_files": [],
                "diagnostics": [],
                "sound_samples": [{"filename": "test.ogg", "flags": 769}],
            },
        }
        schema_dir = ROOT / "ir" / "schemas" / "v1"
        _validate_document(document, schema_dir)

        teke_source = _emit_roundtrip_teke(document)
        restored = _parse_roundtrip_teke("sounds", teke_source)
        _validate_document(restored, schema_dir)
        assert_semantic_equal(document, restored)
        self.assertEqual(
            document["preservation"]["sound_samples"],
            restored["preservation"]["sound_samples"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "sounds.txt"
            compile_document(restored, output)
            text = output.read_text(encoding="utf-8")
            self.assertIn("test.ogg 769", text)
            self.assertIn("snd_test", text)


if __name__ == "__main__":
    unittest.main()
