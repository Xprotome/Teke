# -*- coding: utf-8 -*-
"""MS-origin Canonical IR -> Native TXT semantic input adapter.

This module binds symbolic Module System operation operands against the complete
MS-origin IR resource registries. It never reads Native TXT source bytes.
"""
from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IR_ROOT = ROOT / 'ir' if (ROOT / 'ir' / 'schemas' / 'v1' / 'module_registry.json').is_file() else ROOT
PROFILE_PATH = IR_ROOT / 'build' / 'operation_profile_v0.4.json.gz'
if not PROFILE_PATH.is_file(): PROFILE_PATH = IR_ROOT.parent / 'teke' / 'catalogue' / 'operation_profile_v0.4.json.gz'
TARGET_CONTEXT_PATH = IR_ROOT / 'build' / 'native_target_context_v1.json'
MS_IR_DIR = IR_ROOT / 'build' / 'ms_to_ir_v1_all'

TAG_MODULES = {
    'str': ('strings', 3), 'itm': ('items', 4), 'trp': ('troops', 5),
    'fac': ('factions', 6), 'qst': ('quests', 7), 'pt': ('party_templates', 8),
    'p': ('parties', 9), 'scn': ('scenes', 10), 'mt': ('mission_templates', 11),
    'mnu': ('game_menus', 12), 'script': ('scripts', 13), 'psys': ('particle_systems', 14),
    'spr': ('scene_props', 15), 'snd': ('sounds', 16), 'icon': ('map_icons', 18),
    'skl': ('skills', 19), 'mesh': ('meshes', 20), 'prsnt': ('presentations', 21),
    'track': ('tracks', 23), 'tableau': ('tableaus', 24), 'anim': ('animations', 25),
}
TAG_VARIABLE = 2
TAG_LOCAL_VARIABLE = 17
TAG_QUICK_STRING = 22
TAG_SHIFT = 56
NEG_BIT = 0x80000000
THIS_OR_NEXT_BIT = 0x40000000


def _record_name(record):
    identity = record.get('identity') or (record.get('semantic') or {}).get('id') or {}
    return identity.get('name')


def _iter_operation_blocks(module_id, document):
    """Yield blocks in the exact order used by Native processors for a module."""
    for record in document.get('records', []):
        sem = record.get('semantic') or {}
        payload = sem.get('payload') if isinstance(sem.get('payload'), dict) else sem
        if module_id == 'map_icons':
            if isinstance(payload, list):
                triggers = payload[5] if len(payload) == 6 else (payload[8] if len(payload) == 9 else [])
            else:
                triggers = payload.get('triggers', [])
            for trigger in triggers:
                if isinstance(trigger, list):
                    from ir_v1.ms_to_ir import op_block
                    yield op_block(trigger[1] if len(trigger) > 1 else [])
                else:
                    yield trigger.get('operations', [])
        elif module_id == 'items':
            for trigger in sem.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'scene_props':
            for trigger in payload.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'tableaus':
            body = payload.get('body') or {}
            yield body.get('operations', [])
        elif module_id == 'presentations':
            for trigger in sem.get('triggers', []):
                yield trigger.get('operations', [])
        elif module_id == 'scripts':
            body = payload.get('body') or {}
            yield body.get('operations', [])
        elif module_id == 'mission_templates':
            for trigger in sem.get('triggers', []):
                yield trigger.get('conditions', [])
                yield trigger.get('consequences', [])
        elif module_id == 'game_menus':
            yield sem.get('operations', [])
            for option in sem.get('options', []):
                yield option.get('conditions', [])
                yield option.get('consequences', [])
        elif module_id == 'simple_triggers':
            yield sem.get('operations', [])
        elif module_id == 'triggers':
            yield sem.get('conditions', [])
            yield sem.get('consequences', [])
        elif module_id == 'dialogs':
            yield sem.get('conditions', [])
            yield sem.get('consequences', [])


class NativeBuildContext:
    def __init__(self, documents):
        self.documents = documents
        profile = json.loads(gzip.open(PROFILE_PATH, 'rt', encoding='utf-8').read())
        self.opcodes = {}
        self.opcode_canonical = {}
        self.lhs_operations = set()
        self.global_lhs_operations = set()
        for definition in profile.get('operation_definitions', []):
            numeric = definition.get('binding', {}).get('numeric_code')
            if numeric is None:
                continue
            policy = definition.get('processor_policy') or {}
            canonical = definition.get('canonical_name')
            if canonical:
                self.opcodes[canonical] = (int(numeric), False, False)
                self.opcode_canonical[canonical] = canonical
            if policy.get('lhs_operations_member'):
                self.lhs_operations.add(canonical)
            if policy.get('global_lhs_operations_member'):
                self.global_lhs_operations.add(canonical)
            for alias in definition.get('intrinsic_modifiers_by_source', []):
                source_name = alias.get('source_name')
                mods = alias.get('modifiers') or {}
                entry = (int(numeric), bool(mods.get('negated')), bool(mods.get('this_or_next')))
                old = self.opcodes.get(source_name)
                if old is not None and old != entry:
                    raise ValueError('ambiguous operation alias in profile: %s' % source_name)
                self.opcodes[source_name] = entry
                self.opcode_canonical[source_name] = canonical

        self.resources = {}
        for module_id, doc in documents.items():
            names = []
            for i, record in enumerate(doc.get('records', [])):
                name = _record_name(record)
                if name is None:
                    name = 'record_%06d' % i
                names.append(str(name).lower())
            resource_index = {}
            for i, name in enumerate(names):
                # header_common.find_object returns the first case-insensitive match.
                resource_index.setdefault(name, i)
            self.resources[module_id] = resource_index

        # Global variable slot order is part of the target ABI/build context.
        # Load the versioned profile, never the Native TXT source snapshot.
        target_context = json.loads(TARGET_CONTEXT_PATH.read_text(encoding='utf-8'))
        self.global_variables = list(target_context['global_variables'])
        self.quick_strings = []
        self.quick_string_indices = {}
        self.quick_key_to_text = {}
        self._prescanned_variables = []
        self._prescan_global_variables()
        # The frozen Native build context is authoritative for slot numbers;
        # pre-scan is retained as a coverage check, not an ordering source.
        missing = [name for name in self._prescanned_variables if name not in self.global_variables]
        if missing:
            raise ValueError('MS IR references globals absent from target context: %s' % ', '.join(missing[:10]))

    def _opcode_info(self, name):
        if not isinstance(name, str):
            raise ValueError('operation name must be string: %r' % (name,))
        neg = False
        this_or_next = False
        parts = name.split('|')
        while len(parts) > 1 and parts[0] in ('neg', 'this_or_next'):
            if parts.pop(0) == 'neg':
                neg = True
            else:
                this_or_next = True
        base_name = parts[0]
        if base_name not in self.opcodes:
            raise ValueError('operation alias not found in Native Operation Profile: %s' % name)
        code, alias_neg, alias_ton = self.opcodes[base_name]
        neg = neg or alias_neg
        this_or_next = this_or_next or alias_ton
        raw = code | (NEG_BIT if neg else 0) | (THIS_OR_NEXT_BIT if this_or_next else 0)
        return raw, self.opcode_canonical.get(base_name, base_name)

    def _prescan_global_variables(self):
        order = ('triggers', 'scene_props', 'dialogs', 'game_menus', 'mission_templates', 'presentations', 'scripts', 'simple_triggers')
        for module_id in order:
            doc = self.documents.get(module_id)
            if not doc:
                continue
            for block in _iter_operation_blocks(module_id, doc):
                for operation in block:
                    raw, base = self._opcode_info(operation.get('opcode'))
                    # Native process_global_variables uses lhs_operations plus
                    # global_lhs_operations; raw opcode modifiers do not change this.
                    if base in self.lhs_operations or base in self.global_lhs_operations:
                        params = operation.get('parameters') or []
                        if params and isinstance(params[0], str) and params[0].startswith('$'):
                            name = params[0][1:]
                            if name not in self._prescanned_variables:
                                self._prescanned_variables.append(name)

    @staticmethod
    def _identifier(s):
        return (s.replace(' ', '_').replace("'", '_').replace('`', '_')
                 .replace('(', '_').replace(')', '_').replace('-', '_')
                 .replace(',', '').replace('|', '').replace('\t', '_').lower())

    @staticmethod
    def _replace_spaces(s):
        return s.replace('\t', '_').replace(' ', '_')

    def _quick_string_index(self, text):
        encoded = self._replace_spaces(text)
        if text in self.quick_string_indices:
            return self.quick_string_indices[text]
        key_text = (text.replace(' ', '_').replace("'", '_').replace('`', '_')
                    .replace('(', '_').replace(')', '_').replace('-', '_')
                    .replace(',', '').replace('|', '').replace('\t', '_'))
        i = min(20, len(key_text))
        chosen = None
        while i <= len(key_text):
            candidate = 'qstr_' + key_text[:i]
            if candidate not in self.quick_key_to_text:
                chosen = candidate
                break
            if self.quick_key_to_text[candidate] == encoded:
                chosen = candidate
                break
            i += 1
        if chosen is None:
            suffix = 1
            base = 'qstr_' + key_text
            while '%s%d' % (base, suffix) in self.quick_key_to_text:
                suffix += 1
            chosen = '%s%d' % (base, suffix)
        index = len(self.quick_strings)
        self.quick_strings.append((chosen, encoded))
        self.quick_string_indices[text] = index
        self.quick_key_to_text[chosen] = encoded
        return index

    def _resource_value(self, token):
        if '_' not in token:
            raise ValueError('unrecognized non-resource operation parameter: %r' % token)
        prefix, identifier = token.split('_', 1)
        if prefix not in TAG_MODULES:
            raise ValueError('unknown Native resource tag %r in %r' % (prefix, token))
        module_id, tag_type = TAG_MODULES[prefix]
        index = self.resources.get(module_id, {}).get(identifier.lower())
        if index is None:
            raise ValueError('unresolved Native resource reference: %s' % token)
        return (tag_type << TAG_SHIFT) | index

    def _parameter_value(self, value, local_variables):
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            if not value.is_integer():
                raise ValueError('Native operation parameter is non-integral float: %r' % value)
            return int(value)
        if isinstance(value, list):
            # MS source uses one-element Python tuples for several constants;
            # Canonical JSON arrays preserve the payload value but not tuple arity.
            # The Native Processor's ``%d`` formatter unwraps a singleton tuple.
            if len(value) == 1:
                return self._parameter_value(value[0], local_variables)
            raise ValueError('unsupported multi-value operation parameter container: %r' % (value,))
        if not isinstance(value, str):
            raise ValueError('unsupported Native operation parameter: %r' % (value,))
        if value.startswith('$'):
            name = value[1:]
            if name not in self.global_variables:
                raise ValueError('global variable absent from target context: %s' % value)
            return (TAG_VARIABLE << TAG_SHIFT) | self.global_variables.index(name)
        if value.startswith(':'):
            name = value[1:]
            if name not in local_variables:
                # Native process_operations.get_variable returns -1 for an
                # undeclared local; OR with opmask_local_variable remains -1.
                return -1
            return (TAG_LOCAL_VARIABLE << TAG_SHIFT) | local_variables.index(name)
        if value.startswith('@'):
            return (TAG_QUICK_STRING << TAG_SHIFT) | self._quick_string_index(value[1:])
        return self._resource_value(value.lower())

    def bind_block(self, block, where='operation block'):
        local_variables = []
        result = []
        for i, operation in enumerate(block):
            raw_opcode, base_name = self._opcode_info(operation.get('opcode'))
            params = operation.get('parameters') or []
            if base_name in self.lhs_operations and params and isinstance(params[0], str) and params[0].startswith(':'):
                local_name = params[0][1:]
                if local_name not in local_variables:
                    local_variables.append(local_name)
            numeric_params = [self._parameter_value(p, local_variables) for p in params]
            result.append({'opcode': 'opcode_%d' % raw_opcode, 'parameters': numeric_params, 'source_order': i})
        return result

# ---- MS tuple/typed IR -> the canonical semantic field shapes consumed by the writers ----

def _encoded(s):
    return NativeBuildContext._replace_spaces(str(s))


def _identifier(s):
    return NativeBuildContext._identifier(str(s))


def _ref(domain, namespace, name, index):
    return {'domain': 'native', 'namespace': namespace, 'name': name, 'build_index': index}


def _record(module_id, name, index, semantic, old_record=None, format_hints=None):
    preservation = {}
    if old_record:
        preservation = dict(old_record.get('preservation') or {})
    preservation.pop('source_bytes_base64', None)
    if format_hints is not None:
        preservation['format_hints'] = format_hints
    record = {'semantic': semantic, 'preservation': preservation}
    if module_id not in {'items', 'troops', 'parties', 'game_menus', 'mission_templates', 'presentations'}:
        record['identity'] = _ref('native', module_id, name, index)
    return record


def _payload_record(module_id, name, index, payload, old_record=None, format_hints=None):
    return _record(module_id, name, index, {'payload': payload}, old_record, format_hints)


def _decode_item_stats(value):
    mask8 = 0xff
    mask10 = 0x3ff
    return {
        'weight': 0.25 * ((value >> 24) & mask8),
        'abundance': ((value >> 110) & mask8) or 100,
        'head_armor': (value >> 0) & mask8,
        'body_armor': (value >> 8) & mask8,
        'leg_armor': (value >> 16) & mask8,
        'difficulty': (value >> 32) & mask8,
        'hit_points': (value >> 40) & 0xffff,
        'speed_rating': (value >> 80) & mask8,
        'missile_speed': (value >> 90) & mask10,
        'weapon_length': (value >> 70) & mask10,
        'max_ammo': (value >> 100) & mask8,
        'thrust_damage': (value >> 60) & mask10,
        'swing_damage': (value >> 50) & mask10,
    }


def _operation_records(block, context, where):
    return context.bind_block(block or [], where)


def normalize_ms_document(module_id, document, context):
    """Create a compiler-facing Canonical IR document from one MS-origin IR module."""
    records = []
    old_records = document.get('records', [])

    if module_id in ('strings', 'skills', 'quests', 'info_pages', 'tracks', 'factions', 'meshes', 'postfx_params', 'party_templates', 'map_icons', 'animations', 'particle_systems', 'skins', 'sounds', 'scenes'):
        if module_id == 'strings':
            for i, r in enumerate(old_records):
                name, text = r['semantic']['payload']
                records.append(_payload_record(module_id, 'str_' + _identifier(name), i, {'text_encoded': _encoded(text)}, r))
        elif module_id == 'skills':
            for i, r in enumerate(old_records):
                name, display, attribute, max_level, description = r['semantic']['payload']
                records.append(_payload_record(module_id, 'skl_' + _identifier(name), i, {'display_name_encoded': _encoded(display), 'attribute_code': int(attribute), 'max_level': int(max_level), 'description_encoded': _encoded(description)}, r))
        elif module_id == 'quests':
            for i, r in enumerate(old_records):
                name, title, flags, description = r['semantic']['payload']
                records.append(_payload_record(module_id, 'qst_' + _identifier(name), i, {'display_name_encoded': _encoded(title), 'flags': int(flags), 'description_encoded': _encoded(description) + ' '}, r))
        elif module_id == 'info_pages':
            for i, r in enumerate(old_records):
                name, title, body = r['semantic']['payload']
                records.append(_payload_record(module_id, 'ip_' + _identifier(name), i, {'title_encoded': _encoded(title), 'text_encoded': _encoded(body)}, r))
        elif module_id == 'tracks':
            for i, r in enumerate(old_records):
                name, filename, flags, track_flags = r['semantic']['payload']
                compiled = int(flags) | int(track_flags)
                records.append(_payload_record(module_id, str(filename), i, {'filename': str(filename), 'flags': int(flags), 'compiled_flags': compiled}, r))
        elif module_id == 'factions':
            raw = [r['semantic']['payload'] for r in old_records]
            relations = [[0.0 for _ in raw] for _ in raw]
            for i, faction in enumerate(raw):
                relations[i][i] = float(faction[3])
                for other_name, relation in faction[4]:
                    j = next((j for j, other in enumerate(raw) if other[0] == other_name), None)
                    if j is None:
                        raise ValueError('faction relation references unknown faction: %s' % other_name)
                    relations[j][i] = float(relation)
                    relations[i][j] = float(relation)
            for i, faction in enumerate(raw):
                name, display, flags = faction[:3]
                color = int(faction[6]) if len(faction) == 7 else 0xAAAAAA
                ranks = faction[5] if len(faction) > 5 else []
                records.append(_payload_record(module_id, 'fac_' + _identifier(name), i, {'display_name_encoded': _encoded(display), 'flags': int(flags), 'color': color, 'relations': relations[i], 'ranks_encoded': [_encoded(x) for x in ranks]}, old_records[i]))
        elif module_id == 'meshes':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, resource = p[:3]
                records.append(_payload_record(module_id, 'mesh_' + _identifier(name), i, {'flags': int(flags), 'resource_name': _encoded(resource), 'transform_values': [float(x) for x in p[3:12]]}, r))
        elif module_id == 'postfx_params':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                records.append(_payload_record(module_id, 'pfx_' + _identifier(p[0]), i, {'flags': int(p[1]), 'tonemap_operator': int(p[2]), 'parameter_groups': p[3:6]}, r))
        elif module_id == 'party_templates':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, display, flags, menu, faction, personality, members = p
                slots = []
                for member in members[:6]:
                    slots.append({'troop_index': int(member[0]), 'number': int(member[1]), 'flags': int(member[2]), 'upgrade_troop_index': int(member[3]) if len(member) > 3 else 0})
                while len(slots) < 6:
                    slots.append({'troop_index': -1, 'number': 0, 'flags': 0, 'upgrade_troop_index': 0})
                records.append(_payload_record(module_id, 'pt_' + _identifier(name), i, {'display_name_encoded': _encoded(display), 'flags': int(flags), 'menu': int(menu), 'faction_index': int(faction), 'personality': int(personality), 'members': slots}, r))
        elif module_id == 'map_icons':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, mesh, scale, frame = p[:5]
                if len(p) >= 8:
                    offset = [float(x) for x in p[5:8]]
                    trigger_source = p[8] if len(p) == 9 else []
                    styles = ['decimal', 'decimal', 'decimal']
                else:
                    offset = [0.0, 0.0, 0.0]
                    trigger_source = p[5] if len(p) == 6 else []
                    styles = ['integer', 'integer', 'integer']
                triggers = [{'interval': float(t[0]), 'operations': _operation_records(__import__('ir_v1.ms_to_ir', fromlist=['op_block']).op_block(t[1]), context, 'map_icons[%d]' % i)} for t in trigger_source]
                records.append(_payload_record(module_id, str(name), i, {'flags': int(flags), 'mesh': str(mesh), 'scale': float(scale), 'frame': int(frame), 'offset': offset, 'triggers': triggers}, r, {'offset_zero_style': styles}))
        elif module_id == 'animations':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, priority = p[:3]
                frames = []
                styles = []
                for frame in p[3:]:
                    frames.append({'duration': float(frame[0]), 'animation_name': str(frame[1]), 'start_frame': int(frame[2]), 'end_frame': int(frame[3]), 'flags': int(frame[4]), 'blend_in': int(frame[5]) if len(frame) > 5 else 0, 'offset': [float(x) for x in frame[6]] if len(frame) > 6 else [0.0, 0.0, 0.0], 'weight': float(frame[7]) if len(frame) > 7 else 0.0})
                    styles.append({'offset_style': 'fixed6' if len(frame) > 6 else 'compact', 'weight_style': 'fixed6' if len(frame) > 7 else 'compact'})
                records.append(_payload_record(module_id, str(name), i, {'flags': int(flags), 'priority': int(priority), 'frames': frames}, r, {'frame_styles': styles}))
        elif module_id == 'particle_systems':
            keys = ('alpha', 'red', 'green', 'blue', 'scale')
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, mesh, count, life, damping, gravity, turbulence_size, turbulence_weight = p[:9]
                groups = {k: [list(p[9 + j * 2]), list(p[10 + j * 2])] for j, k in enumerate(keys)}
                angular_style = 'fixed6' if len(p) > 22 else 'compact'
                records.append(_payload_record(module_id, 'psys_' + _identifier(name), i, {'flags': int(flags), 'mesh': str(mesh), 'particle_count': int(count), 'lifetime': float(life), 'damping': float(damping), 'gravity': float(gravity), 'turbulence_size': float(turbulence_size), 'turbulence_weight': float(turbulence_weight), 'color_scale_keys': groups, 'emission_box_size': p[19], 'emission_velocity': p[20], 'emission_randomness': float(p[21]), 'angular_speed': float(p[22]) if len(p) > 22 else 0.0, 'angular_damping': float(p[23]) if len(p) > 23 else 0.0}, r, {'angular_style': angular_style}))
        elif module_id == 'skins':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, body, calf, hand, head, face_keys, hair, beard, hair_tex, beard_tex, face_tex, voices, skeleton, scale = p[:15]
                normalized_face = []
                for fk in face_keys:
                    label = _encoded(fk[4])
                    normalized_face.append({'id': 'skinkey_' + _identifier(fk[4]), 'min': int(fk[0]), 'max': int(fk[1]), 'min_value': float(fk[2]), 'max_value': float(fk[3]), 'label_encoded': label})
                nface = []
                for ft in face_tex:
                    nface.append({'texture': ft[0], 'color': int(ft[1]), 'hair_materials': [_encoded(x) for x in ft[2]], 'hair_colors': ft[3] if len(ft) > 3 else []})
                normalized_voices = [{'id': int(v[0]), 'name': str(v[1])} for v in voices]
                records.append(_payload_record(module_id, str(name), i, {'flags': int(flags), 'body_meshes': [body, calf, hand], 'head_mesh': head, 'face_keys': normalized_face, 'hair_meshes': hair, 'beard_meshes': beard, 'hair_textures': hair_tex, 'beard_textures': beard_tex, 'face_textures': nface, 'voices': normalized_voices, 'skeleton': skeleton, 'scale': float(scale), 'blood_particles': [int(p[15]) if len(p)>15 else 0, int(p[16]) if len(p)>16 else 0], 'constraints': [{'duration': float(c[0]), 'type': int(c[1]), 'pairs': [[float(x[0]), int(x[1])] for x in c[2:]]} for c in (p[17] if len(p)>17 else [])]}, r))
        elif module_id == 'sounds':
            sample_map = {}
            sample_table = []
            sound_rows = []
            for r in old_records:
                name, flags, samples = r['semantic']['payload']
                pairs = []
                for sample in samples:
                    filename, sample_flags = (sample[0], int(sample[1])) if isinstance(sample, list) else (sample, 0)
                    if filename not in sample_map:
                        sample_map[filename] = len(sample_table)
                        sample_table.append({'filename': filename, 'flags': int(flags)})
                    pairs.append({'sample_index': sample_map[filename], 'sample_flags': sample_flags})
                sound_rows.append((name, int(flags), pairs, r))
            for i, (name, flags, pairs, old) in enumerate(sound_rows):
                records.append(_payload_record(module_id, 'snd_' + _identifier(name), i, {'flags': flags, 'samples': pairs}, old))
        elif module_id == 'scenes':
            for i, r in enumerate(old_records):
                p = r['semantic']['payload']
                name, flags, terrain, wall, b1, b2, water, hexdata, passages, chests = p[:10]
                scene_indices = context.resources.get('scenes', {})
                passage_ids = []
                for passage in passages:
                    if passage == 'exit': passage_ids.append(100000)
                    elif passage == '': passage_ids.append(0)
                    else:
                        idx = scene_indices.get(str(passage).lower())
                        if idx is None: raise ValueError('unknown scene passage: %s' % passage)
                        passage_ids.append(idx)
                troop_indices = context.resources.get('troops', {})
                chest_ids = []
                for troop in chests:
                    idx = troop_indices.get(str(troop).lower())
                    if idx is None: raise ValueError('unknown chest troop: %s' % troop)
                    chest_ids.append(idx)
                outer = p[10] if len(p) > 10 else '0'
                records.append(_payload_record(module_id, 'scn_' + _identifier(name), i, {'display_name_encoded': _encoded(name), 'flags': int(flags), 'terrain': str(terrain), 'wall_mesh': str(wall), 'bounds': [float(b1[0]), float(b1[1]), float(b2[0]), float(b2[1])], 'water_level': float(water), 'compiled_hex_data': str(hexdata), 'passages': passage_ids, 'chest_troop_indices': chest_ids, 'outer_terrain': str(outer)}, r))

    elif module_id == 'items':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident = s['id']; stats = _decode_item_stats(int(s['stats']))
            triggers = [{'interval': float(t['interval']), 'operations': _operation_records(t['operations'], context, 'items[%d]' % i)} for t in s.get('triggers', [])]
            records.append(_record(module_id, 'itm_' + _identifier(ident['name']), i, {'id': _ref('native', module_id, 'itm_' + _identifier(ident['name']), i), 'name': _encoded(s['name']), 'mesh_variations': [{'mesh': str(m[0]).rstrip(), 'flags': int(m[1])} for m in s['mesh_variations']], 'flags': int(s['flags']), 'capabilities': int(s['capabilities']), 'value': int(s['value']), 'stats': stats, 'modifier_flags': int(s['modifier_flags']), 'triggers': triggers, 'merchandise_factions': [int(x) for x in s.get('merchandise_factions', [])]}, r, {'mesh_flag_gap_spaces': [1 + (len(str(m[0])) - len(str(m[0]).rstrip())) for m in s['mesh_variations']]}))

    elif module_id == 'troops':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident = s['id']; inventory = []
            for item in s['inventory']:
                if isinstance(item, list): item_index = int(item[0])
                else: item_index = int(item)
                inventory.append({'item_index': item_index, 'modifier_flags': 0})
            while len(inventory) < 64: inventory.append({'item_index': -1, 'modifier_flags': 0})
            face_words = []
            for key in (int(s.get('face_key_1') or 0), int(s.get('face_key_2') or 0)):
                face_words.extend([(key >> shift) & 0xffffffffffffffff for shift in (192, 128, 64, 0)])
            name = 'trp_' + _identifier(ident['name'])
            records.append(_record(module_id, name, i, {'id': _ref('native', module_id, name, i), 'name': _encoded(s['name']), 'plural_name': _encoded(s['plural_name']), 'flags': int(s['flags']), 'scene': int(s['scene']), 'reserved': int(s['reserved']), 'faction': int(s['faction']), 'aux1': int(s.get('aux1', 0)), 'aux2': int(s.get('aux2', 0)), 'inventory': inventory, 'attributes': int(s['attributes']), 'weapon_proficiencies': int(s['weapon_proficiencies']), 'skills': int(s['skills']), 'face_key_1': face_words, 'face_key_2': None, 'face_key_3': None, 'face_key_4': None, 'face_key_5': None, 'face_key_6': None, 'image': str(s.get('image', 0))}, r))

    elif module_id == 'scene_props':
        for i, r in enumerate(old_records):
            p = r['semantic']['payload']; name = 'spr_' + str(p['id']['name'])
            triggers = [{'interval': float(t['interval']), 'operations': _operation_records(t['operations'], context, 'scene_props[%d]' % i)} for t in p.get('triggers', [])]
            records.append(_payload_record(module_id, name, i, {'flags': int(p['flags']), 'hitpoints': (int(p['flags']) >> 20) & 0xff, 'name': str(p['mesh']), 'mesh': str(p['physics_object']), 'triggers': triggers}, r))

    elif module_id == 'tableaus':
        for i, r in enumerate(old_records):
            p = r['semantic']['payload']; name = 'tab_' + _identifier(p['id']['name'])
            body = _operation_records(p['body']['operations'], context, 'tableaus[%d]' % i)
            records.append(_payload_record(module_id, name, i, {'header_fields': [str(x) for x in p['header_fields'][1:]], 'operations': body}, r))

    elif module_id == 'presentations':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident = s['id']; name = 'prsnt_' + _identifier(ident['name'])
            triggers = [{'interval': float(t['interval']), 'operations': _operation_records(t['operations'], context, 'presentations[%d]' % i)} for t in s['triggers']]
            mesh = s['background_mesh']
            records.append(_record(module_id, name, i, {'id': _ref('native', module_id, name, i), 'flags': int(s['flags']), 'background_mesh': _ref('native', 'meshes', 'mesh_' + _identifier(mesh['name']), int(mesh['build_index'])), 'triggers': triggers}, r))

    elif module_id == 'scripts':
        for i, r in enumerate(old_records):
            p = r['semantic']['payload']; name = str(p['id']['name'])
            operations = _operation_records(p['body']['operations'], context, 'scripts[%d]' % i)
            records.append(_payload_record(module_id, name, i, {'operations': operations}, r))

    elif module_id == 'mission_templates':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident = s['id']; name = 'mst_' + _identifier(ident['name'])
            groups = []
            for g in s['groups']:
                groups.append({'fields': [int(x) for x in g[:5]], 'item_override_indices': [int(x) for x in g[5]]})
            triggers = [{'check_interval': float(t['check_interval']), 'delay': float(t['delay']), 'rearm_interval': float(t['rearm_interval']), 'conditions': _operation_records(t['conditions'], context, 'mission_templates[%d].conditions' % i), 'consequences': _operation_records(t['consequences'], context, 'mission_templates[%d].consequences' % i)} for t in s['triggers']]
            records.append(_record(module_id, name, i, {'id': _ref('native', module_id, name, i), 'flags': int(s['flags']), 'mission_types': int(s['mission_types']), 'description': _encoded(s['description']), 'groups': groups, 'triggers': triggers}, r))

    elif module_id == 'game_menus':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident = s['id']; name = 'menu_' + _identifier(ident['name'])
            mesh = s['mesh']; mesh_token = 'none' if mesh in ('none', -1, None) else str(mesh)
            operations = _operation_records(s['operations'], context, 'game_menus[%d]' % i)
            options = []
            for j, o in enumerate(s['options']):
                options.append({'id': 'mno_' + _identifier(o['id']), 'conditions': _operation_records(o['conditions'], context, 'game_menus[%d].option[%d].conditions' % (i, j)), 'text': _encoded(o['text']), 'consequences': _operation_records(o['consequences'], context, 'game_menus[%d].option[%d].consequences' % (i, j)), 'door': str(o.get('door', '.'))})
            records.append(_record(module_id, name, i, {'id': _ref('native', module_id, name, i), 'flags': int(s['flags']), 'text': _encoded(s['text']), 'mesh': mesh_token, 'operations': operations, 'options': options}, r))

    elif module_id == 'simple_triggers':
        for i, r in enumerate(old_records):
            s = r['semantic']; records.append(_record(module_id, 'simple_trigger_%04d' % i, i, {'interval': float(s['interval']), 'operations': _operation_records(s['operations'], context, 'simple_triggers[%d]' % i)}, r))

    elif module_id == 'triggers':
        for i, r in enumerate(old_records):
            s = r['semantic']; records.append(_record(module_id, 'trigger_%04d' % i, i, {'check_interval': float(s['check_interval']), 'delay': float(s['delay']), 'rearm_interval': float(s['rearm_interval']), 'conditions': _operation_records(s['conditions'], context, 'triggers[%d].conditions' % i), 'consequences': _operation_records(s['consequences'], context, 'triggers[%d].consequences' % i)}, r))

    elif module_id == 'dialogs':
        # Native process_dialogs builds state IDs and dialog IDs from the source
        # input/output state names, in first-seen order.
        initial_states = ['start', 'party_encounter', 'prisoner_liberated', 'enemy_defeated', 'party_relieved', 'event_triggered', 'close_window', 'trade', 'exchange_members', 'trade_prisoners', 'buy_mercenaries', 'view_char', 'training', 'member_chat', 'prisoner_chat']
        states = list(initial_states)
        for r in old_records:
            s = r['semantic']; out = s['output_state']['name']
            if out not in states: states.append(out)
        for r in old_records:
            s = r['semantic']; inp = s['input_state']['name']
            if inp not in states: raise ValueError('dialog input state not registered: %s' % inp)
        ids = {}
        for i, r in enumerate(old_records):
            s = r['semantic']; input_name=s['input_state']['name']; output_name=s['output_state']['name']
            base='dlga_'+_identifier(input_name)+':'+_identifier(output_name)
            raw_dialog_text = str(s['text'])
            text_value = _encoded(raw_dialog_text) if raw_dialog_text else 'NO_TEXT'
            candidate=base
            if candidate in ids and ids[candidate] != raw_dialog_text:
                suffix=1
                candidate=base+'.%d' % suffix
                while candidate in ids:
                    suffix+=1
                    candidate=base+'.%d' % suffix
            ids[candidate]=raw_dialog_text
            voice = s.get('voice_over') or {}
            raw_voice = voice.get('name') if isinstance(voice, dict) else None
            voice_name = ('snd_' + _identifier(raw_voice)) if raw_voice else 'NO_VOICEOVER'
            voice_index = context.resources.get('sounds', {}).get(str(raw_voice).lower()) if raw_voice else None
            voice_ref = _ref('native', 'sounds', voice_name, voice_index)
            records.append(_record(module_id, candidate, i, {'partner': int(s['partner']), 'input_state': _ref('native','dialog_states',input_name,states.index(input_name)), 'conditions': _operation_records(s['conditions'], context, 'dialogs[%d].conditions' % i), 'text': text_value, 'output_state': _ref('native','dialog_states',output_name,states.index(output_name)), 'consequences': _operation_records(s['consequences'], context, 'dialogs[%d].consequences' % i), 'voice_over': voice_ref}, r))

    elif module_id == 'parties':
        for i, r in enumerate(old_records):
            s = r['semantic']; ident=s['id']; name='p_'+_identifier(ident['name'])
            pt=s['party_template']; fac=s['faction']; target=s['ai_target']
            stacks=[]
            for st in s['stacks']:
                stacks.append({'troop_index': int(st[0]), 'number': int(st[1]), 'flags': int(st[2])})
            records.append(_record(module_id, name, i, {'id': _ref('native',module_id,name,i), 'name': _encoded(s['name']), 'flags': int(s['flags']), 'menu': int(s['menu']), 'party_template': _ref('native','party_templates','pt_'+_identifier(pt['name']),int(pt['build_index'])), 'faction': _ref('native','factions','fac_'+_identifier(fac['name']),int(fac['build_index'])), 'personality': int(s['personality']), 'ai_behavior': int(s['ai_behavior']), 'ai_target': _ref('native','parties','p_'+_identifier(target['name']),int(target['build_index'])), 'position': [float(x) for x in s['position']], 'stacks': stacks, 'direction': (3.1415926 / 180.0) * float(s['direction'])}, r))

    else:
        raise ValueError('MS-origin adapter not implemented for module: %s' % module_id)

    # Sound sample table is module-level build context, not raw TXT bytes.
    result = {'ir_version': document['ir_version'], 'module_id': module_id, 'records': records, 'preservation': dict(document.get('preservation') or {})}
    if module_id == 'sounds':
        result['preservation']['sound_samples'] = sample_table
    return result


def compile_ms_directory(ir_dir, output_dir, registry_path=None):
    """Compile MS-origin IR documents in Native build order using one shared context."""
    ir_dir = Path(ir_dir)
    output_dir = Path(output_dir)
    tirb_files = sorted(ir_dir.glob('*.tirb'))
    if tirb_files:
        from tirb.io import load_document
        documents = {p.stem: load_document(p) for p in tirb_files}
    else:
        documents = {p.stem.replace('.ir', ''): json.loads(p.read_text(encoding='utf-8')) for p in ir_dir.glob('*.ir.json')}
    context = NativeBuildContext(documents)
    registry = json.loads((registry_path or ROOT / 'schemas' / 'v1' / 'module_registry.json').read_text(encoding='utf-8'))
    entries = {x['module_id']: x for x in registry['modules']}
    build_order = ['strings','skills','tracks','animations','meshes','sounds','skins','map_icons','factions','items','scenes','troops','particle_systems','scene_props','tableaus','presentations','party_templates','parties','quests','info_pages','scripts','mission_templates','game_menus','simple_triggers','triggers','dialogs','postfx_params']
    report = {'source': str(ir_dir), 'output_dir': str(output_dir), 'modules': [], 'global_variable_slots': len(context.global_variables), 'quick_strings': None}
    for module_id in build_order:
        if module_id not in documents:
            continue
        normalized = normalize_ms_document(module_id, documents[module_id], context)
        output = output_dir / entries[module_id]['txt_file']
        from ir_v1.ir_to_txt import compile_document
        result = compile_document(normalized, output)
        report['modules'].append(result)
    report['quick_strings'] = len(context.quick_strings)
    report['status'] = 'compiled' if len(report['modules']) == len(entries) else 'incomplete'
    return report
