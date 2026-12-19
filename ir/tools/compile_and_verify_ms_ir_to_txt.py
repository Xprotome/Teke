#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compile all MS-origin IR modules and compare outputs with Native TXT references."""
from __future__ import annotations
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ir_v1.ms_ir_to_native_txt import NativeBuildContext, _iter_operation_blocks, compile_ms_directory
from ir_v1.ir_v1_to_native_txt import _operation_raw_code

MS_DIR = ROOT / 'build' / 'ms_to_ir_v1_all'
TXT_IR_DIR = ROOT / 'build' / 'txt_to_ir_v1_all'
NATIVE_DIR = ROOT / 'recovered' / 'native_inputs'
OUTPUT_DIR = ROOT / 'build' / 'ms_ir_to_native_txt_v1'
REPORT_DIR = ROOT / 'build' / 'ms_ir_to_native_txt_roundtrip'
REPORT_PATH = REPORT_DIR / 'run_report.json'
REGISTRY_PATH = ROOT / 'schemas' / 'v1' / 'module_registry.json'


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _txt_operation_blocks(module_id, document):
    for record in document.get('records', []):
        semantic = record.get('semantic') or {}
        payload = semantic.get('payload') if isinstance(semantic.get('payload'), dict) else semantic
        if module_id == 'map_icons':
            for trigger in payload.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'items':
            for trigger in semantic.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'scene_props':
            for trigger in payload.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'presentations':
            for trigger in semantic.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'scripts':
            yield payload.get('operations', [])
        elif module_id == 'mission_templates':
            for trigger in semantic.get('triggers', []):
                yield trigger.get('conditions', [])
                yield trigger.get('consequences', [])
        elif module_id == 'game_menus':
            yield semantic.get('operations', [])
            for option in semantic.get('options', []):
                yield option.get('conditions', [])
                yield option.get('consequences', [])
        elif module_id == 'simple_triggers':
            yield semantic.get('operations', [])
        elif module_id in ('triggers', 'dialogs'):
            yield semantic.get('conditions', [])
            yield semantic.get('consequences', [])


def _raw_opcode(operation):
    return _operation_raw_code(operation['opcode'])


def compare_operation_blocks(ms_docs, txt_docs):
    context = NativeBuildContext(ms_docs)
    order = ['map_icons', 'items', 'scene_props', 'tableaus', 'presentations', 'scripts',
             'mission_templates', 'game_menus', 'simple_triggers', 'triggers', 'dialogs']
    total_ms_operations = 0
    compared_operations = 0
    compared_blocks = 0
    mismatches = []
    for module_id in order:
        if module_id not in ms_docs:
            continue
        ms_blocks = list(_iter_operation_blocks(module_id, ms_docs[module_id]))
        txt_blocks = list(_txt_operation_blocks(module_id, txt_docs[module_id])) if module_id in txt_docs else []
        for block_index, block in enumerate(ms_blocks):
            compiled = context.bind_block(block, '%s[%d]' % (module_id, block_index))
            total_ms_operations += len(compiled)
            if block_index >= len(txt_blocks):
                continue
            expected = txt_blocks[block_index]
            if len(compiled) != len(expected):
                mismatches.append({'module_id': module_id, 'block_index': block_index,
                                   'kind': 'operation_count', 'ms': len(compiled), 'txt': len(expected)})
                continue
            compared_blocks += 1
            for operation_index, (actual, target) in enumerate(zip(compiled, expected)):
                compared_operations += 1
                if _raw_opcode(actual) != _raw_opcode(target) or actual['parameters'] != target['parameters']:
                    mismatches.append({'module_id': module_id, 'block_index': block_index,
                                       'operation_index': operation_index, 'actual': actual, 'expected': target})
                    break
    return {
        'total_ms_operations': total_ms_operations,
        'compared_operations': compared_operations,
        'compared_blocks': compared_blocks,
        'unparsed_tableau_operations': total_ms_operations - compared_operations,
        'quick_string_count': len(context.quick_strings),
        'global_variable_slot_count': len(context.global_variables),
        'mismatch_count': len(mismatches),
        'mismatches': mismatches[:20],
    }


def main():
    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    ms_docs = {p.name[:-8]: json.loads(p.read_text(encoding='utf-8'))
               for p in MS_DIR.glob('*.ir.json')}
    txt_docs = {p.name[:-8]: json.loads(p.read_text(encoding='utf-8'))
                for p in TXT_IR_DIR.glob('*.ir.json')}
    operation_report = compare_operation_blocks(ms_docs, txt_docs)

    compile_report = compile_ms_directory(MS_DIR, OUTPUT_DIR, REGISTRY_PATH)
    registry = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    modules = []
    string_differences = []
    for entry in registry['modules']:
        module_id, filename = entry['module_id'], entry['txt_file']
        expected = (NATIVE_DIR / filename).read_bytes()
        actual = (OUTPUT_DIR / filename).read_bytes()
        exact = expected == actual
        row = {'module_id': module_id, 'txt_file': filename, 'exact_byte_match': exact,
               'expected_bytes': len(expected), 'actual_bytes': len(actual),
               'expected_sha256': sha256(expected), 'actual_sha256': sha256(actual)}
        if not exact:
            limit = min(len(expected), len(actual))
            first = next((i for i in range(limit) if expected[i] != actual[i]), limit)
            row['first_difference_offset'] = first
            row['expected_context_hex'] = expected[max(0, first-32):first+64].hex()
            row['actual_context_hex'] = actual[max(0, first-32):first+64].hex()
        modules.append(row)

    # Report semantic source discrepancies for strings without borrowing the TXT value.
    ms_strings = ms_docs['strings']['records']
    txt_strings = txt_docs['strings']['records']
    for i, (ms_record, txt_record) in enumerate(zip(ms_strings, txt_strings)):
        ms_name, ms_text = ms_record['semantic']['payload']
        txt_name = (txt_record.get('identity') or {})['name'].removeprefix('str_')
        txt_text = txt_record['semantic']['payload']['text_encoded']
        if NativeBuildContext._identifier(ms_name) != txt_name or NativeBuildContext._replace_spaces(ms_text) != txt_text:
            string_differences.append({'record_index': i, 'string_id': ms_name,
                                       'txt_string_id': txt_name, 'ms_text_length': len(ms_text),
                                       'txt_text_length': len(txt_text),
                                       'ms_text': ms_text, 'txt_text': txt_text})

    exact_count = sum(1 for x in modules if x['exact_byte_match'])
    target_context = json.loads((ROOT / 'build' / 'native_target_context_v1.json').read_text(encoding='utf-8'))
    report = {
        'report_version': '1.0.0',
        'input_policy': 'Module data input is MS-origin Canonical IR only. Native TXT files are read only for post-compile byte/hash acceptance; target slot bindings and operation metadata are explicit compiler context.',
        'ms_ir_module_count': len(ms_docs),
        'compiled_module_count': len(compile_report['modules']),
        'exact_byte_match_count': exact_count,
        'module_count': len(modules),
        'status': 'exact' if exact_count == len(modules) else 'source_discrepancy' if exact_count == len(modules)-1 and string_differences else 'mismatch',
        'target_context': {'profile_id': target_context['profile_id'],
                           'global_variable_count': target_context['global_variable_count'],
                           'source_artifact_sha256': target_context['source_artifact_sha256']},
        'operation_binding': operation_report,
        'string_semantic_differences': string_differences,
        'modules': modules,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (ROOT / 'audit' / 'ms_origin_ir_to_native_txt_hash_acceptance.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    print('MS-origin compile:', report['compiled_module_count'], '/', report['module_count'])
    print('Exact TXT hashes:', exact_count, '/', len(modules))
    print('Operation binding:', operation_report['compared_operations'], 'compared /',
          operation_report['total_ms_operations'], 'total; mismatches', operation_report['mismatch_count'])
    print('Quick strings:', operation_report['quick_string_count'],
          'Global variable slots:', operation_report['global_variable_slot_count'])
    print('String semantic differences:', len(string_differences))
    for item in string_differences:
        print('  ', item['string_id'], item['ms_text_length'], '->', item['txt_text_length'])
    print('Report:', REPORT_PATH.relative_to(ROOT))


if __name__ == '__main__':
    main()
