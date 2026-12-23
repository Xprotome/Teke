# -*- coding: utf-8 -*-
"""Items canonical Teke surface: emit, parse and semantic roundtrip."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from module_ir import items, symbols  # noqa: E402
from tirb.io import semantic_projection  # noqa: E402

BUILD = ROOT / "ir" / "build"
SCHEMA_DIR = str(ROOT / "ir" / "schemas" / "v1")


def _load(path):
    source = BUILD / path
    if not source.is_file():
        parts = Path(path).parts
        if len(parts) >= 2:
            compat = BUILD / parts[0] / "json_compat" / Path(*parts[1:])
            if compat.is_file(): source = compat
    return json.loads(source.read_text(encoding="utf-8"))


class ItemsSymbolDomainTests(unittest.TestCase):
    def test_flag_domain_roundtrips_every_distinct_value(self):
        doc = _load("txt_to_ir_v1_all/json_compat/items.ir.json")
        values = {record["semantic"]["flags"] for record in doc["records"]}
        self.assertGreater(len(values), 100)
        for value in values:
            tokens = symbols.encode_item_flags(value)
            self.assertEqual(symbols.decode_item_flags(tokens), value, tokens)

    def test_capability_and_modifier_domains_roundtrip(self):
        doc = _load("txt_to_ir_v1_all/json_compat/items.ir.json")
        for record in doc["records"]:
            semantic = record["semantic"]
            caps = symbols.encode_item_capabilities(semantic["capabilities"])
            self.assertEqual(symbols.decode_item_capabilities(caps), semantic["capabilities"])
            mods = symbols.encode_item_modifiers(semantic["modifier_flags"])
            self.assertEqual(symbols.decode_item_modifiers(mods), semantic["modifier_flags"])

    def test_unknown_bits_are_preserved_as_residual(self):
        value = 0x2 | 0x4000000000000000  # one-handed + a bit with no audited name
        tokens = symbols.encode_item_flags(value)
        self.assertIn("0x4000000000000000", tokens)
        self.assertEqual(symbols.decode_item_flags(tokens), value)

    def test_type_enum_is_not_treated_as_plain_bits(self):
        one_handed = symbols.encode_item_flags(0x00000002)
        two_handed = symbols.encode_item_flags(0x00000003)
        self.assertEqual(one_handed, ["itp_type_one_handed_wpn"])
        self.assertEqual(two_handed, ["itp_type_two_handed_wpn"])


class ItemsSurfaceRoundtripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faction_names, cls.faction_index = items.load_faction_map(BUILD / "txt_to_ir_v1_all")

    def _roundtrip(self, build_subdir):
        document = _load("%s/items.ir.json" % build_subdir)
        text = items.emit_document(document, faction_names=self.faction_names)
        parsed = items.parse_document(
            text, faction_index=self.faction_index, schema_dir=SCHEMA_DIR
        )
        self.assertEqual(len(parsed["records"]), len(document["records"]))
        original_semantics = semantic_projection(document)["records"]
        rebuilt_semantics = semantic_projection(parsed)["records"]
        for original, rebuilt in zip(original_semantics, rebuilt_semantics):
            self.assertEqual(original["semantic"], rebuilt["semantic"],
                             original["identity"])
        return text

    def test_txt_origin_620_records(self):
        text = self._roundtrip("txt_to_ir_v1_all")
        self.assertEqual(text.count("\n    itm_"), 620)
        self.assertNotIn("semantic =", text)
        self.assertNotIn('{"', text)

    def test_ms_origin_620_records(self):
        self._roundtrip("ms_to_ir_v1_normalized")

    def test_trigger_operands_are_decoded_to_source_symbols(self):
        document = _load("txt_to_ir_v1_all/json_compat/items.ir.json")
        text = items.emit_document(document, faction_names=self.faction_names)
        self.assertIn("store_trigger_param_1 agent_no", text)
        self.assertIn(
            "call script_shield_item_set_banner tableau_heraldic_armor_a agent_no troop_no",
            text,
        )
        self.assertNotIn("1224979098644774912", text)
        self.assertIn("interval = -50.0", text)

    def test_mesh_flag_sets_use_nested_pipe_delimiters(self):
        document = _load("txt_to_ir_v1_all/json_compat/items.ir.json")
        text = items.emit_document(document, faction_names=self.faction_names)
        self.assertIn("[bolt_bag_b |ixmesh_carry imodbit_large_bag|]", text)
        parsed = items.parse_document(text, faction_index=self.faction_index, schema_dir=SCHEMA_DIR)
        record = next(r for r in parsed["records"] if r["semantic"]["id"]["name"] == "itm_tutorial_bolts")
        mesh = record["semantic"]["mesh_variations"][3]
        self.assertEqual(mesh["mesh"], "bolt_bag_b")

    def test_legacy_mesh_forms_still_parse(self):
        base = '        name = "X"\n        value = 1\n        stats:\n            weight = 1.0\n'
        for line in ("[m]", "[m 0]", "[m |ixmesh_carry|]"):
            parsed = items.parse_document("items:\n    itm_x:\n" + base + "        meshes:\n            " + line + "\n")
            self.assertEqual(parsed["records"][0]["semantic"]["mesh_variations"][0]["mesh"], "m")

    def test_merchandise_factions_are_resolved_symbols(self):
        document = _load("txt_to_ir_v1_all/json_compat/items.ir.json")
        text = items.emit_document(document, faction_names=self.faction_names)
        self.assertIn("merchandise_factions:", text)
        self.assertIn("fac_kingdom_6", text)
        self.assertNotIn("merchandise_factions:\n            16", text)


class ItemsSurfaceNegativeTests(unittest.TestCase):
    def _parse(self, body):
        return items.parse_document("items:\n    itm_x:\n" + body)

    def test_unknown_symbol_is_rejected(self):
        body = '        name = "X"\n        meshes:\n            [m 0]\n'
        body += "        value = 1\n        stats:\n            weight = 1.0\n"
        body += "        flag |= itp_not_a_symbol\n"
        with self.assertRaisesRegex(Exception, "unknown Teke symbol"):
            self._parse(body)

    def test_unknown_field_is_rejected(self):
        with self.assertRaisesRegex(Exception, "unknown item field"):
            self._parse('        name = "X"\n        colour = 1\n')

    def test_duplicate_field_is_rejected(self):
        with self.assertRaisesRegex(Exception, "duplicate"):
            self._parse('        name = "X"\n        name = "Y"\n')

    def test_missing_value_is_rejected(self):
        with self.assertRaisesRegex(Exception, "missing `value`"):
            self._parse('        name = "X"\n        stats:\n            weight = 1.0\n')

    def test_unknown_stat_is_rejected(self):
        body = '        name = "X"\n        value = 1\n        stats:\n            weight = 1.0\n'
        body += "            armour = 2\n"
        with self.assertRaisesRegex(Exception, "unknown stat field"):
            self._parse(body)

    def test_mesh_unknown_flag_is_rejected(self):
        body = '        name = "X"\n        value = 1\n        stats:\n            weight = 1.0\n'
        body += "        meshes:\n            [m not_a_flag]\n"
        with self.assertRaisesRegex(Exception, "mesh flags"):
            self._parse(body)

    def test_trigger_without_interval_is_rejected(self):
        body = '        name = "X"\n        value = 1\n        stats:\n            weight = 1.0\n'
        body += "        triggers:\n            operations:\n                store_trigger_param_1 1\n"
        with self.assertRaisesRegex(Exception, "interval"):
            self._parse(body)


if __name__ == "__main__":
    unittest.main()
