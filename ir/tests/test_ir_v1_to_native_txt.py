import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ir_v1.ir_v1_to_native_txt import compile_document, IRCompileError, SEMANTIC_WRITERS

EXPECTED_MODULES = {
    'animations', 'dialogs', 'factions', 'game_menus', 'info_pages', 'items',
    'map_icons', 'meshes', 'mission_templates', 'parties', 'party_templates',
    'particle_systems', 'postfx_params', 'presentations', 'quests', 'scenes',
    'scene_props', 'scripts', 'simple_triggers', 'skills', 'skins', 'sounds',
    'strings', 'tableaus', 'tracks', 'troops', 'triggers',
}


class SemanticWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads((ROOT / 'schemas/v1/module_registry.json').read_text(encoding='utf-8'))
        cls.entries = {x['module_id']: x for x in cls.registry['modules']}

    def _load(self, module_id):
        return json.loads((ROOT / 'build/txt_to_ir_v1_all' / 'json_compat' / (module_id + '.ir.json')).read_text(encoding='utf-8'))

    def test_writer_inventory_covers_all_27_modules(self):
        self.assertEqual(set(SEMANTIC_WRITERS), EXPECTED_MODULES)

    def test_all_writers_are_snapshot_independent_and_hash_exact(self):
        self.assertEqual(set(self.entries), EXPECTED_MODULES)
        with tempfile.TemporaryDirectory() as tmp:
            for module_id in sorted(EXPECTED_MODULES):
                with self.subTest(module_id=module_id):
                    doc = self._load(module_id)
                    expected = (ROOT.parent / 'vendor' / 'Native' / self.entries[module_id]['txt_file']).read_bytes()
                    # The compiler must not need the embedded source TXT snapshot.
                    doc.get('preservation', {}).pop('source_bytes_base64', None)
                    output = pathlib.Path(tmp) / self.entries[module_id]['txt_file']
                    result = compile_document(doc, output)
                    self.assertEqual(result['backend'], 'semantic_writer_v1')
                    self.assertEqual(output.read_bytes(), expected)

    def test_semantic_mutations_change_output(self):
        mutations = {
            'skills': lambda d: d['records'][0]['semantic']['payload'].__setitem__('max_level', 11),
            'strings': lambda d: d['records'][0]['semantic']['payload'].__setitem__('text_encoded', 'MUTATED_TEXT'),
            'quests': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'info_pages': lambda d: d['records'][0]['semantic']['payload'].__setitem__('title_encoded', 'MUTATED_TITLE'),
            'tracks': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'meshes': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'postfx_params': lambda d: d['records'][0]['semantic']['payload']['parameter_groups'][0].__setitem__(0, 42.0),
            'factions': lambda d: d['records'][0]['semantic']['payload'].__setitem__('color', d['records'][0]['semantic']['payload']['color'] + 1),
            'party_templates': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'map_icons': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'simple_triggers': lambda d: d['records'][0]['semantic'].__setitem__('interval', d['records'][0]['semantic']['interval'] - 1),
            'triggers': lambda d: d['records'][0]['semantic'].__setitem__('delay', d['records'][0]['semantic']['delay'] + 1),
            'sounds': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'animations': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'particle_systems': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'skins': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'scenes': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'scene_props': lambda d: d['records'][0]['semantic']['payload'].__setitem__('flags', d['records'][0]['semantic']['payload']['flags'] + 1),
            'presentations': lambda d: d['records'][0]['semantic'].__setitem__('flags', d['records'][0]['semantic']['flags'] + 1),
            'tableaus': lambda d: d['records'][0]['semantic']['payload'].__setitem__('compiled_tokens', d['records'][0]['semantic']['payload']['compiled_tokens'] + ['999']),
            'scripts': lambda d: d['records'][0]['semantic']['payload']['operations'][0]['parameters'].__setitem__(0, 123),
            'dialogs': lambda d: d['records'][0]['semantic'].__setitem__('partner', d['records'][0]['semantic']['partner'] + 1),
            'items': lambda d: d['records'][0]['semantic'].__setitem__('value', d['records'][0]['semantic']['value'] + 1),
            'troops': lambda d: d['records'][0]['semantic'].__setitem__('flags', d['records'][0]['semantic']['flags'] + 1),
            'game_menus': lambda d: d['records'][0]['semantic'].__setitem__('flags', d['records'][0]['semantic']['flags'] + 1),
            'mission_templates': lambda d: d['records'][0]['semantic'].__setitem__('flags', d['records'][0]['semantic']['flags'] + 1),
            'parties': lambda d: d['records'][0]['semantic'].__setitem__('flags', d['records'][0]['semantic']['flags'] + 1),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for module_id, mutate in mutations.items():
                with self.subTest(module_id=module_id):
                    doc = self._load(module_id)
                    mutate(doc)
                    doc.get('preservation', {}).pop('source_bytes_base64', None)
                    out = pathlib.Path(tmp) / self.entries[module_id]['txt_file']
                    compile_document(doc, out)
                    baseline = (ROOT.parent / 'vendor' / 'Native' / self.entries[module_id]['txt_file']).read_bytes()
                    self.assertNotEqual(out.read_bytes(), baseline)

    def test_invalid_semantic_field_rejected(self):
        doc = self._load('meshes')
        doc['records'][0]['semantic']['payload']['transform_values'] = [1.0]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(IRCompileError, 'transform_values must contain 9'):
                compile_document(doc, pathlib.Path(tmp) / 'meshes.txt')


if __name__ == '__main__':
    unittest.main(verbosity=2)
