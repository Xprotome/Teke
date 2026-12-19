# -*- coding: utf-8 -*-
"""Operation surface registry: loading and surface lowering.

The registry is generated from ``operator_map.csv`` by
``teke/tools/build_surface_registry.py`` into
``teke/catalogue/teke_surface_registry.json``.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from surface import lower, registry  # noqa: E402

REGISTRY_PATH = ROOT / "teke" / "catalogue" / "teke_surface_registry.json"


class RegistryLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry.load_registry(force=True)

    def test_registry_artifact_exists(self):
        self.assertTrue(REGISTRY_PATH.is_file(), "run teke/tools/build_surface_registry.py")

    def test_registry_covers_the_full_catalogue(self):
        stats = registry.stats()
        self.assertEqual(stats["rows"], 1417)
        self.assertEqual(stats["by_source"], 1417)
        self.assertEqual(stats["predicates"], 83)
        self.assertGreater(stats["methods"], 150)

    def test_confirmed_rows_outnumber_rewrites(self):
        rows = registry.load_registry()
        confirmed = [r for r in rows if r["decision_status"] == "confirmed_syntax"]
        rewrites = [r for r in rows if r["decision_status"] == "rewrite_required"]
        self.assertEqual(len(confirmed), 1128)
        self.assertEqual(len(rewrites), 132)

    def test_predicate_lookup_is_exact_by_receiver(self):
        row = registry.resolve_predicate("agent", "is_active")
        self.assertIsNotNone(row)
        self.assertEqual(row["source_name"], "agent_is_active")


class SurfaceLoweringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry.load_registry(force=True)

    def test_predicate_does_not_cross_receiver_types(self):
        # Regression: the generic ``obj`` receiver must not let
        # presentation.is_active shadow agent.is_active.
        self.assertEqual(
            lower.lower_source("? agent.is_active"), [["agent_is_active", "agent"]]
        )

    def test_predicate_attribute(self):
        self.assertEqual(
            lower.lower_source("? agent.is_alive"), [["agent_is_alive", "agent"]]
        )

    def test_object_method_call(self):
        self.assertEqual(
            lower.lower_source("agent.add_note_from_dialog(1 2)"),
            [["agent_add_note_from_dialog", "agent", 1, 2]],
        )

    def test_slot_get_and_set(self):
        self.assertEqual(
            lower.lower_source("value = agent.slot[5]"),
            [["agent_get_slot", "value", "agent", 5]],
        )
        self.assertEqual(
            lower.lower_source("agent.slot[5] = value"),
            [["agent_set_slot", "agent", 5, "value"]],
        )

    def test_slot_comparison_uses_dedicated_op(self):
        self.assertEqual(
            lower.lower_source("? agent.slot[3] == 1"),
            [["agent_slot_eq", "agent", 3, 1]],
        )

    def test_attr_assign_and_get(self):
        self.assertEqual(
            lower.lower_source("agent.set_ai_aggressiveness = 2"),
            [["agent_ai_set_aggressiveness", "agent", 2]],
        )
        self.assertEqual(
            lower.lower_source("result = agent.ai_behavior_target"),
            [["agent_ai_get_behavior_target", "result", "agent"]],
        )

    def test_plain_command(self):
        self.assertEqual(
            lower.lower_source("add_companion_party(trp_player)"),
            [["add_companion_party", "trp_player"]],
        )


if __name__ == "__main__":
    unittest.main()
