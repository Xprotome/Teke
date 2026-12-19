# -*- coding: utf-8 -*-
"""Troops canonical Teke surface (Draft 0.3 §3.1.2).

The IR stores five packed integers (the TXT encoding), not fields.  This
profile decodes them with the Native layout from ``process_troops.py``:

* ``attributes``  : strength / agility / intelligence / charisma bytes + level
                    at bit 32 (``level_bits`` / ``level_mask``)
* ``weapon_proficiencies`` : seven 10-bit fields
* ``skills``      : 4-bit level per skill id (``knows_<skill>_<level>``)
* ``face_key_1``  : 8 words (face code 1 words then face code 2 words)
* ``inventory``   : (item index, modifier) pairs; only items are written

Surface::

    troops:
        trp_player:
            name = "Player"
            plural_name = "Player"
            flag |= tf_hero
            scene = scn_town_center|entry(1)
            reserved = 0
            faction = fac_player_supporters_faction
            inventory:
                itm_iron_sword
            attributes:
                strength = 5
                agility = 5
                intelligence = 4
                charisma = 4
                level = 1
            proficiencies:
                one_handed = 10
                ...
            skills |= knows_riding_4
            face_code_1:
                words = [0x1 0x2 0x3 0x4]
            face_code_2:
                words = [0x0 0x0 0x0 0x0]
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import constants, operands

MODULE_ID = "troops"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_TF = constants.by_prefix("tf_")
_TF_TYPE = {value: name for name, value in _TF.items() if name in ("tf_male", "tf_female", "tf_undead")}
_TF_TYPE_MASK = constants.value_of("troop_type_mask", 0x0F)

_LEVEL_BITS = constants.value_of("level_bits", 32)
_LEVEL_MASK = constants.value_of("level_mask", 0xFF)

_WP_FIELDS = (
    ("one_handed", 0),
    ("two_handed", 10),
    ("polearm", 20),
    ("archery", 30),
    ("crossbow", 40),
    ("throwing", 50),
    ("firearm", 60),
)
_WP_MASK = 0x3FF

_FACE_WORDS = 4
_FACE_CONSTANTS = None


def _face_constants():
    global _FACE_CONSTANTS
    if _FACE_CONSTANTS is not None:
        return _FACE_CONSTANTS
    path = Path(__file__).resolve().parents[3] / "vendor" / "NVsource" / "module_troops.py"
    value_to_name = {}
    name_to_value = {}
    pattern = re.compile(r"^(\w+)\s*=\s*(0x[0-9a-fA-F]{64})\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if not match:
            continue
        value = int(match.group(2), 16)
        name_to_value[match.group(1)] = value
        value_to_name.setdefault(value, match.group(1))
    _FACE_CONSTANTS = (value_to_name, name_to_value)
    return _FACE_CONSTANTS


def _face_value(words):
    total = 0
    for word in words:
        total = (total << 64) | (int(word) & ((1 << 64) - 1))
    return total


def _face_words(value):
    return [(value >> shift) & ((1 << 64) - 1) for shift in (192, 128, 64, 0)]


def _face_pair(record: Mapping[str, Any], name: str):
    words = list(record.get("semantic", {}).get("face_key_1") or [])
    if len(words) == 2 * _FACE_WORDS:
        first, second = words[:_FACE_WORDS], words[_FACE_WORDS:]
    elif len(words) == _FACE_WORDS:
        first, second = words, [0] * _FACE_WORDS
    else:
        raise TroopsSurfaceError("troop %s face_key_1 must have 4 or 8 words" % name)
    return first, second


def _collect_face_defs(records):
    value_to_name, _name_to_value = _face_constants()
    definitions = {}
    order = []
    for record in records:
        semantic = record.get("semantic") or {}
        name = (semantic.get("id") or {}).get("name") or "<record>"
        first, second = _face_pair(record, name)
        for words in (first, second):
            value = _face_value(words)
            if value == 0 or value in definitions:
                continue
            definition_name = value_to_name.get(value)
            if not definition_name:
                definition_name = "face_key_%04d" % (len(order) + 1)
            definitions[value] = definition_name
            order.append(value)
    return definitions, order

_SKILL_NAMES = {value: name[4:] for name, value in constants.by_prefix("skl_").items()}
_SKILL_MASK = 0xF


class TroopsSurfaceError(ValueError):
    """Raised for invalid Troops Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> TroopsSurfaceError:
    return TroopsSurfaceError("troops line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TroopsSurfaceError("expected a number, got %r" % (value,))
    return repr(value) if isinstance(value, float) else str(value)


# --------------------------------------------------------------------------
# packed field helpers
# --------------------------------------------------------------------------

def decode_attributes(value: int) -> Dict[str, int]:
    return {
        "strength": value & 0xFF,
        "agility": (value >> 8) & 0xFF,
        "intelligence": (value >> 16) & 0xFF,
        "charisma": (value >> 24) & 0xFF,
        "level": (value >> _LEVEL_BITS) & _LEVEL_MASK,
    }


def encode_attributes(fields: Mapping[str, Any]) -> int:
    return (
        (int(fields["strength"]) & 0xFF)
        | (int(fields["agility"]) & 0xFF) << 8
        | (int(fields["intelligence"]) & 0xFF) << 16
        | (int(fields["charisma"]) & 0xFF) << 24
        | (int(fields["level"]) & _LEVEL_MASK) << _LEVEL_BITS
    )


def decode_proficiencies(value: int) -> Dict[str, int]:
    return {name: (value >> shift) & _WP_MASK for name, shift in _WP_FIELDS}


def encode_proficiencies(fields: Mapping[str, Any]) -> int:
    total = 0
    for name, shift in _WP_FIELDS:
        total |= (int(fields.get(name, 0)) & _WP_MASK) << shift
    return total


def decode_skills(value: int) -> Dict[int, int]:
    return {skill_id: (value >> (skill_id * 4)) & _SKILL_MASK for skill_id in _SKILL_NAMES}


def encode_skills(levels: Mapping[int, int]) -> int:
    total = 0
    for skill_id, level in levels.items():
        total |= (int(level) & _SKILL_MASK) << (skill_id * 4)
    return total


# --------------------------------------------------------------------------
# reference helpers
# --------------------------------------------------------------------------

class _Refs:
    def __init__(self, codec: operands.OperandCodec) -> None:
        self.codec = codec

    def name(self, tag: int, index: int) -> Tuple[str, Optional[str]]:
        display, note = self.codec.decode(index | (tag << self.codec.bits))
        if not note and self.codec.is_ambiguous(display):
            # duplicate resource ids (e.g. two itm_tutorial_club) cannot be
            # referenced by name; keep the numeric index, which is unambiguous.
            return str(index), None
        return display, note

    def index(self, token: str) -> int:
        return self.codec.encode(token) & self.codec.mask


# --------------------------------------------------------------------------
# emit
# --------------------------------------------------------------------------

def _emit_flags(flags: int) -> List[str]:
    tokens: List[str] = []
    type_value = flags & _TF_TYPE_MASK
    if type_value:
        name = _TF_TYPE.get(type_value)
        if name is None:
            tokens.append("0x%x" % type_value)
        else:
            tokens.append(name)
    remaining = flags & ~_TF_TYPE_MASK
    for name, value in sorted(_TF.items(), key=lambda item: item[1]):
        if value == 0 or value & _TF_TYPE_MASK and value <= _TF_TYPE_MASK:
            continue
        if value and (remaining & value) == value and (value & (value - 1)) == 0:
            tokens.append(name)
            remaining &= ~value
    if remaining:
        tokens.append("0x%x" % remaining)
    return tokens


def _emit_skills(value: int) -> List[str]:
    tokens: List[str] = []
    for skill_id, level in sorted(decode_skills(value).items()):
        if not level:
            continue
        name = _SKILL_NAMES.get(skill_id)
        token = "knows_%s_%d" % (name, level) if name else None
        if token and constants.value_of(token) is not None:
            tokens.append(token)
        else:
            tokens.append("0x%x" % ((level & _SKILL_MASK) << (skill_id * 4)))
    return tokens


def _emit_scene(value: int, refs: _Refs) -> str:
    if not value:
        return "0"
    scene_index = value & 0xFFFF
    entry = (value >> 16) & 0xFF
    name, note = refs.name(10, scene_index)
    if note:
        return "0x%x" % value
    return "%s|entry(%d)" % (name, entry) if entry else name


def _emit_record(record: Mapping[str, Any], position: int, refs: _Refs, face_defs) -> List[str]:
    semantic = record.get("semantic")
    if not isinstance(semantic, Mapping):
        raise TroopsSurfaceError("troop record needs semantic")
    ident = semantic.get("id") or {}
    name = ident.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise TroopsSurfaceError("invalid troop resource name %r" % (name,))

    lines = ["    %s:" % name]
    pad = "        "
    lines.append(pad + "name = " + _quote(str(semantic.get("name", ""))))
    lines.append(pad + "plural_name = " + _quote(str(semantic.get("plural_name", ""))))

    flags = _emit_flags(int(semantic.get("flags") or 0))
    lines.append(pad + "flag = 0" if not flags else pad + "flag |= " + " ".join(flags))

    lines.append(pad + "scene = " + _emit_scene(int(semantic.get("scene") or 0), refs))
    lines.append(pad + "reserved = " + _number(semantic.get("reserved", 0)))

    faction = int(semantic.get("faction") or 0)
    faction_name, note = refs.name(6, faction)
    lines.append(pad + "faction = " + (faction_name if not note else str(faction)))

    aux1, aux2 = int(semantic.get("aux1") or 0), int(semantic.get("aux2") or 0)
    if aux1:
        lines.append(pad + "aux1 = " + _number(aux1))
    if aux2:
        lines.append(pad + "aux2 = " + _number(aux2))

    inventory = semantic.get("inventory") or []
    items: List[str] = []
    for entry in inventory:
        index = int(entry.get("item_index", -1))
        if index == -1:
            continue
        if int(entry.get("modifier_flags") or 0):
            raise TroopsSurfaceError(
                "troop %s inventory modifier %r is not representable yet"
                % (name, entry.get("modifier_flags"))
            )
        item_name, item_note = refs.name(4, index)
        if item_note:
            raise TroopsSurfaceError("troop %s item #%d cannot be resolved" % (name, index))
        items.append(item_name)
    if items:
        lines.append(pad + "inventory:")
        for item in items:
            lines.append(pad + "    " + item)

    attributes = decode_attributes(int(semantic.get("attributes") or 0))
    lines.append(pad + "attributes:")
    for key in ("strength", "agility", "intelligence", "charisma", "level"):
        lines.append(pad + "    %s = %d" % (key, attributes[key]))

    profs = decode_proficiencies(int(semantic.get("weapon_proficiencies") or 0))
    lines.append(pad + "proficiencies:")
    for key, _shift in _WP_FIELDS:
        lines.append(pad + "    %s = %d" % (key, profs[key]))

    skills = _emit_skills(int(semantic.get("skills") or 0))
    if skills:
        lines.append(pad + "skills |= " + " ".join(skills))

    words = list(semantic.get("face_key_1") or [])
    if len(words) == 2 * _FACE_WORDS:
        first, second = words[:_FACE_WORDS], words[_FACE_WORDS:]
    elif len(words) == _FACE_WORDS:
        first, second = words, [0] * _FACE_WORDS
    else:
        raise TroopsSurfaceError("troop %s face_key_1 must have 4 or 8 words" % name)
    first_value = _face_value(first)
    second_value = _face_value(second)
    if first_value:
        lines.append(pad + "face_code_1 = " + face_defs[first_value])
    else:
        lines.append(pad + "face_code_1 = 0")
    if second_value:
        lines.append(pad + "face_code_2 = " + face_defs[second_value])
    else:
        lines.append(pad + "face_code_2 = 0")

    image = str(semantic.get("image") or "0")
    if image != "0":
        lines.append(pad + "image = " + _quote(image))
    return lines


def emit_face_keys(
    document: Mapping[str, Any],
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise TroopsSurfaceError("expected a troops IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise TroopsSurfaceError("troops IR document has no records list")
    face_defs, face_order = _collect_face_defs(records)
    if not face_order:
        return ""
    lines = ["face_keys:"]
    for value in face_order:
        words = _face_words(value)
        lines.append("    %s:" % face_defs[value])
        lines.append("        words = [" + " ".join("0x%x" % word for word in words) + "]")
    return "\n".join(lines) + "\n"


def emit_records(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise TroopsSurfaceError("expected a troops IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise TroopsSurfaceError("troops IR document has no records list")
    refs = _Refs(codec or operands.OperandCodec())
    face_defs, _face_order = _collect_face_defs(records)
    lines = ["troops:"]
    for position, record in enumerate(records):
        lines.extend(_emit_record(record, position, refs, face_defs))
    return "\n".join(lines) + "\n"


def emit_document(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    face = emit_face_keys(document)
    records = emit_records(document, codec=codec)
    return (face + "\n" + records) if face else records


# --------------------------------------------------------------------------
# parse
# --------------------------------------------------------------------------

def _split_field(text: str, line: int) -> Tuple[str, str, str]:
    for op in ("=", "|="):
        marker = " %s " % op
        if marker in text:
            key, value = text.split(marker, 1)
            return key.strip(), op, value.strip()
    raise _fail(line, "expected `field = value` or `field |= symbols`")


def _parse_scene(value: str, refs: _Refs, line: int) -> int:
    value = value.strip()
    if value == "0":
        return 0
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\|entry\((\d+)\))?$", value)
    if not match:
        raise _fail(line, "invalid scene expression %r" % value)
    index = refs.index(match.group(1))
    entry = int(match.group(2) or 0)
    return index | (entry << 16)


def _parse_words(value: str, line: int) -> List[int]:
    value = value.strip()
    if not (value.startswith("[") and value.endswith("]")):
        raise _fail(line, "words must be a [...] list")
    words = []
    for token in value[1:-1].split():
        try:
            words.append(int(token, 0))
        except ValueError as exc:
            raise _fail(line, "invalid face word %r" % token) from exc
    if len(words) != _FACE_WORDS:
        raise _fail(line, "expected %d face words" % _FACE_WORDS)
    return words


def _parse_record(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    name: str,
    line: int,
    position: int,
    refs: _Refs,
    face_table=None,
) -> Dict[str, Any]:
    index = start
    fields: Dict[str, Any] = {}
    attributes: Dict[str, int] = {}
    proficiencies: Dict[str, int] = {}
    items: List[Any] = []
    words1: Optional[List[int]] = None
    words2: Optional[List[int]] = None

    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "troop field must be indented 8 spaces")

        if text == "inventory:":
            index += 1
            while index < end and lines[index][0] > indent:
                iindent, itext, iline = lines[index]
                if iindent != 12:
                    raise _fail(iline, "inventory item must be indented 12 spaces")
                items.append(refs.index(itext.strip()))
                index += 1
            continue

        if text == "attributes:":
            index += 1
            while index < end and lines[index][0] > indent:
                aindent, atext, aline = lines[index]
                if aindent != 12:
                    raise _fail(aline, "attribute must be indented 12 spaces")
                key, op, value = _split_field(atext, aline)
                if op != "=" or key not in ("strength", "agility", "intelligence", "charisma", "level"):
                    raise _fail(aline, "invalid attribute %r" % atext)
                attributes[key] = int(value)
                index += 1
            continue

        if text == "proficiencies:":
            index += 1
            while index < end and lines[index][0] > indent:
                pindent, ptext, pline = lines[index]
                if pindent != 12:
                    raise _fail(pline, "proficiency must be indented 12 spaces")
                key, op, value = _split_field(ptext, pline)
                if op != "=" or key not in dict(_WP_FIELDS):
                    raise _fail(pline, "invalid proficiency %r" % ptext)
                proficiencies[key] = int(value)
                index += 1
            continue

        if text == "face_code_1:":
            if index + 1 >= end or lines[index + 1][0] <= indent:
                raise _fail(field_line, "face_code_1 needs a words line")
            windex, wtext, wline = lines[index + 1]
            if windex != 12 or not wtext.startswith("words"):
                raise _fail(wline, "face_code_1 needs `words = [...]`")
            _, op, value = _split_field(wtext, wline)
            words1 = _parse_words(value, wline)
            index += 2
            continue

        if text == "face_code_2:":
            if index + 1 >= end or lines[index + 1][0] <= indent:
                raise _fail(field_line, "face_code_2 needs a words line")
            windex, wtext, wline = lines[index + 1]
            if windex != 12 or not wtext.startswith("words"):
                raise _fail(wline, "face_code_2 needs `words = [...]`")
            _, op, value = _split_field(wtext, wline)
            words2 = _parse_words(value, wline)
            index += 2
            continue

        key, op, value = _split_field(text, field_line)
        if key in fields:
            raise _fail(field_line, "duplicate troop field %r" % key)
        if key in ("face_code_1", "face_code_2"):
            if op != "=":
                raise _fail(field_line, "%s uses `=` for a named code" % key)
            if value == "0":
                words = [0, 0, 0, 0]
            elif value.startswith("@"):
                definition = value[1:]
                if not face_table or definition not in face_table:
                    raise _fail(field_line, "unknown face key definition %r" % definition)
                words = _face_words(face_table[definition])
            elif face_table and value in face_table:
                words = _face_words(face_table[value])
            else:
                _value_to_name, name_to_value = _face_constants()
                if value not in name_to_value:
                    raise _fail(field_line, "unknown face code name %r" % value)
                words = _face_words(name_to_value[value])
            if key == "face_code_1":
                words1 = words
            else:
                words2 = words
            index += 1
            continue
        if key in ("name", "plural_name"):
            if op != "=":
                raise _fail(field_line, "%s uses `=`" % key)
            fields[key] = json.loads(value)
        elif key == "flag":
            if op == "=":
                fields[key] = int(value, 0)
            else:
                fields[key] = _decode_flags(value.split(), field_line)
        elif key == "scene":
            fields[key] = _parse_scene(value, refs, field_line)
        elif key == "reserved":
            try:
                fields[key] = int(value, 0)
            except ValueError:
                fields[key] = value
        elif key == "faction":
            fields[key] = refs.index(value)
        elif key in ("aux1", "aux2"):
            fields[key] = int(value)
        elif key == "skills":
            if op == "=":
                fields[key] = int(value, 0)
            else:
                total = 0
                for token in value.split():
                    constant = constants.value_of(token)
                    if constant is None:
                        try:
                            total |= int(token, 0)
                            continue
                        except ValueError as exc:
                            raise _fail(field_line, "unknown skill token %r" % token) from exc
                    total |= int(constant)
                fields[key] = total
        elif key == "image":
            fields[key] = json.loads(value)
        else:
            raise _fail(field_line, "unknown troop field %r" % key)
        index += 1

    for required in ("name", "plural_name"):
        if required not in fields:
            raise _fail(line, "troop %s is missing %r" % (name, required))
    if not attributes:
        raise _fail(line, "troop %s is missing attributes" % name)
    if not proficiencies:
        raise _fail(line, "troop %s is missing proficiencies" % name)
    if words1 is None or words2 is None:
        raise _fail(line, "troop %s is missing face codes" % name)

    semantic = {
        "id": {"domain": "native", "namespace": MODULE_ID, "name": name, "build_index": position},
        "name": fields["name"],
        "plural_name": fields["plural_name"],
        "flags": fields.get("flag", 0),
        "scene": fields.get("scene", 0),
        "reserved": fields.get("reserved", 0),
        "faction": fields.get("faction", 0),
        "aux1": fields.get("aux1", 0),
        "aux2": fields.get("aux2", 0),
        "inventory": [{"item_index": item, "modifier_flags": 0} for item in items]
        + [{"item_index": -1, "modifier_flags": 0}] * (64 - len(items)),
        "attributes": encode_attributes(attributes),
        "weapon_proficiencies": encode_proficiencies(proficiencies),
        "skills": fields.get("skills", 0),
        "face_key_1": words1 + words2,
        "face_key_2": None,
        "face_key_3": None,
        "face_key_4": None,
        "face_key_5": None,
        "face_key_6": None,
        "image": fields.get("image", "0"),
    }
    return {"semantic": semantic}


def _decode_flags(tokens: Sequence[str], line: int) -> int:
    total = 0
    for token in tokens:
        if token.lower().startswith("0x"):
            total |= int(token, 16)
        elif token.isdigit():
            total |= int(token)
        elif token in _TF:
            total |= _TF[token]
        else:
            raise _fail(line, "unknown troop flag %r" % token)
    return total


def parse_face_keys(text: str) -> Dict[str, int]:
    lines = Parser(text).lines
    if not lines or lines[0][0] != 0 or lines[0][1] != "face_keys:":
        raise TroopsSurfaceError("expected `face_keys:` section at column 0")
    table: Dict[str, int] = {}
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected face key definition name followed by ':'")
        definition = line_text[:-1].strip()
        index += 1
        if index >= len(lines) or lines[index][0] != 8:
            raise _fail(line_no, "face key %s needs a words line" % definition)
        _, wtext, wline = lines[index]
        key, op, value = _split_field(wtext, wline)
        if key != "words" or op != "=":
            raise _fail(wline, "face key %s needs `words = [...]`" % definition)
        if definition in table:
            raise _fail(line_no, "duplicate face key %r" % definition)
        table[definition] = _face_value(_parse_words(value, wline))
        index += 1
    return table


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
    face_table: Optional[Mapping[str, int]] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise TroopsSurfaceError("empty Teke source")

    def _parse_face_table(start: int):
        table: Dict[str, int] = {}
        cursor = start + 1
        while cursor < len(lines) and lines[cursor][0] > 0:
            findent, ftext, fline = lines[cursor]
            if findent != 4 or not ftext.endswith(":"):
                raise _fail(fline, "expected face key definition name followed by ':'")
            definition = ftext[:-1].strip()
            cursor += 1
            if cursor >= len(lines) or lines[cursor][0] != 8:
                raise _fail(fline, "face key %s needs a words line" % definition)
            _, wtext, wline = lines[cursor]
            key, op, value = _split_field(wtext, wline)
            if key != "words" or op != "=":
                raise _fail(wline, "face key %s needs `words = [...]`" % definition)
            table[definition] = _face_value(_parse_words(value, wline))
            cursor += 1
        return table, cursor

    parsed_face_table: Dict[str, int] = {}
    start = 0
    if lines[0][0] == 0 and lines[0][1] == "face_keys:":
        parsed_face_table, start = _parse_face_table(0)
    face_table = dict(face_table or {})
    face_table.update(parsed_face_table)
    while start < len(lines) and not (lines[start][0] == 0 and lines[start][1] == "troops:"):
        start += 1
    if start >= len(lines):
        raise _fail(lines[0][2], "expected `troops:` section at column 0")
    refs = _Refs(codec or operands.OperandCodec())

    records: List[Dict[str, Any]] = []
    index = start + 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected troop resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid troop resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(
            _parse_record(lines, body_start, index, name, line_no, len(records), refs, face_table)
        )

    if not records:
        raise TroopsSurfaceError("troops section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/troops.teke",
            "source_filename": "troops.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-troops-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Troops Teke imports semantic fields only; Preservation is not reconstructed from source.",
                "Packed attributes/proficiencies/skills/face codes follow process_troops.py layout.",
            ],
        },
    }
    for position, record in enumerate(records):
        record["preservation"] = {
            "source_record": None,
            "source_line": None,
            "source_record_index": position,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": ["Created from canonical Troops Teke; no MS/TXT source snapshot is implied."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document
