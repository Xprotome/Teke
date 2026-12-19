import unittest

from ir_v1.ms_ir_to_native_txt import normalize_ms_document


class _NoopContext:
    def bind_block(self, block, where='operation block'):
        return []


class ItemsMeshWhitespaceNormalizationTests(unittest.TestCase):
    def test_trailing_mesh_whitespace_becomes_explicit_gap_hint(self):
        source_record = [
            'sword_viking_1', 'Sword', [('sword_viking_c_scabbard ', 0)],
            0, 0, 0, 0, 0,
        ]
        document = {
            'ir_version': '1.0.0',
            'module_id': 'items',
            'records': [{
                'semantic': {
                    'id': {
                        'domain': 'warband_native', 'namespace': 'items',
                        'name': 'sword_viking_1', 'build_index': 0,
                    },
                    'name': 'Sword',
                    'mesh_variations': [['sword_viking_c_scabbard ', 0]],
                    'flags': 0,
                    'capabilities': 0,
                    'value': 0,
                    'stats': 0,
                    'modifier_flags': 0,
                },
                'preservation': {'source_record': source_record},
            }],
            'preservation': {},
        }

        normalized = normalize_ms_document('items', document, _NoopContext())
        record = normalized['records'][0]

        self.assertEqual(
            record['semantic']['mesh_variations'],
            [{'mesh': 'sword_viking_c_scabbard', 'flags': 0}],
        )
        self.assertEqual(
            record['preservation']['format_hints']['mesh_flag_gap_spaces'],
            [2],
        )
        self.assertEqual(
            record['preservation']['source_record'],
            source_record,
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
