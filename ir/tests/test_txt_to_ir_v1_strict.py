import pathlib, tempfile, unittest
from ir_v1 import txt_to_ir_v1 as mod
ROOT=pathlib.Path(__file__).resolve().parents[1]

class StrictReaderTests(unittest.TestCase):
    def test_unknown_module_rejected(self):
        with self.assertRaises(mod.StrictTXTError):
            mod.txt_to_ir(ROOT/'recovered'/'native_inputs','not_a_module')

    def test_missing_input_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(mod.StrictTXTError):
                mod.txt_to_ir(d,'scripts')

    def test_all_registry_modules_have_parser(self):
        reg=mod._load_registry()
        self.assertEqual(len(reg['canonical_module_ids']),27)
        self.assertEqual(set(reg['canonical_module_ids']),set(mod.PARSERS))

    def test_no_legacy_blocklist(self):
        self.assertEqual(mod.BLOCKED_UNTIL_STRICT,{})

if __name__=='__main__': unittest.main(verbosity=2)
