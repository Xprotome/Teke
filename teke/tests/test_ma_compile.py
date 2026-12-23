# -*- coding: utf-8 -*-
"""MA tree -> Native TXT: the first multi-module compile bridge.

The test builds a split MA tree from the canonical emitters (several ``.teke``
files per module folder), compiles it back through ``ma_compile`` and compares
the result with the Native baseline.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

import ma_compile  # noqa: E402
from module_ir import (  # noqa: E402
    factions,
    info_pages,
    items,
    parties,
    party_templates,
    quests,
    strings,
    triggers,
    troops,
)

IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
NATIVE = ROOT / "vendor" / "Native"

PROFILES = {
    "factions": factions,
    "info_pages": info_pages,
    "items": items,
    "parties": parties,
    "party_templates": party_templates,
    "quests": quests,
    "strings": strings,
    "triggers": triggers,
    "troops": troops,
}


def _split_records(text, per_file, module):
    lines = text.splitlines()
    root_index = next(index for index, line in enumerate(lines) if line.rstrip() == module + ":")
    root = "\n".join(lines[: root_index + 1])
    blocks = []
    current = []
    for line in lines[root_index + 1:]:
        if line.startswith("    ") and not line.startswith("        "):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append(current)
    chunks = []
    for start in range(0, len(blocks), per_file):
        body = "\n".join(line for block in blocks[start:start + per_file] for line in block)
        chunks.append(root + "\n" + body + "\n")
    return chunks


class MATreeCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ma = Path(cls.tmp.name) / "ma"
        cls.out = Path(cls.tmp.name) / "txt"
        names, index = items.load_faction_map(IR_DIR)
        for module, profile in PROFILES.items():
            document = json.loads((IR_DIR / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
            if module == "items":
                text = profile.emit_document(document, faction_names=names)
            elif module == "troops":
                face_text = profile.emit_face_keys(document)
                text = profile.emit_records(document)
            else:
                text = profile.emit_document(document)
            chunks = _split_records(text, 40, module)
            if module == "troops":
                chunks = [face_text + "\n" + chunk for chunk in chunks]
            module_dir = cls.ma / module
            module_dir.mkdir(parents=True)
            for position, chunk in enumerate(chunks, 1):
                (module_dir / ("part_%03d.teke" % position)).write_text(chunk, encoding="utf-8")
        cls.report = ma_compile.compile_ma_tree(cls.ma, cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_module_compiled_from_split_files(self):
        modules = [entry["module"] for entry in self.report["modules"]]
        self.assertEqual(sorted(modules), sorted(PROFILES))

    def test_split_tree_outputs_match_native(self):
        txt = ma_compile._registry()
        exact, token_equal = [], []
        for module in PROFILES:
            expected = (NATIVE / txt[module]).read_bytes()
            actual = (self.out / txt[module]).read_bytes()
            if actual == expected:
                exact.append(module)
            elif [" ".join(line.split()) for line in actual.decode("utf-8", "replace").splitlines()] == [
                " ".join(line.split()) for line in expected.decode("utf-8", "replace").splitlines()
            ]:
                token_equal.append(module)
            else:
                self.fail("module %s differs beyond whitespace" % module)
        # items keeps one preserved source space in its Native TXT.
        self.assertEqual(sorted(token_equal), ["items"])
        self.assertEqual(len(exact), len(PROFILES) - 1)


if __name__ == "__main__":
    unittest.main()
