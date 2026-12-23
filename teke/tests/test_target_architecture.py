# -*- coding: utf-8 -*-
"""Target architecture smoke tests."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from closure import graph as closure_graph  # noqa: E402
from closure import query as closure_query  # noqa: E402
from delta import diff as delta_diff  # noqa: E402
from ir_v1 import canonical_ir, ir_to_txt, ms_to_ir, operands, txt_to_ir  # noqa: E402
from ma import layout as ma_fst  # noqa: E402
from surface import operator_map  # noqa: E402
from translate import ir_to_teke, teke_to_ir  # noqa: E402


class TargetArchitectureTests(unittest.TestCase):
    def test_five_translator_modules_import(self):
        self.assertEqual(len(canonical_ir.module_ids()), 27)
        self.assertTrue(txt_to_ir.txt_to_ir)
        self.assertTrue(ms_to_ir.build_document)
        self.assertTrue(ir_to_txt.compile_document)
        self.assertTrue(teke_to_ir.parse_teke)
        self.assertTrue(ir_to_teke.emit_teke)
        self.assertTrue(operands.OperandCodec)

    def test_translate_roundtrip_and_operator_map(self):
        document = ir_to_teke.load_ir("factions")
        text = ir_to_teke.emit_teke("factions", document)
        parsed = teke_to_ir.parse_teke("factions", text)
        self.assertEqual(len(parsed["records"]), len(document["records"]))
        rows = operator_map.load_rows()
        self.assertEqual(len(rows), 1417)
        runtime = operator_map.to_runtime(rows)
        self.assertIn("agent_accelerate", runtime)

    def test_closure_graph(self):
        graph = closure_graph.build_graph(closure_graph.load_documents(ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"))
        self.assertTrue(graph["nodes"])
        self.assertTrue(graph["edges"])
        key = graph["edges"][0]["source"]
        self.assertIsInstance(closure_query.references(graph, key), list)

    def test_delta_self_diff(self):
        build = ROOT / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat"
        result = delta_diff.diff_ir_dirs(build, build)
        self.assertEqual(len(result["modules"]), 27)
        for module in result["modules"].values():
            self.assertEqual(module["added"], [])
            self.assertEqual(module["removed"], [])
            self.assertEqual(module["changed"], [])

    def test_ma_fst_module(self):
        self.assertTrue(ma_fst.read)
        self.assertTrue(ma_fst.write)


if __name__ == "__main__":
    unittest.main()
