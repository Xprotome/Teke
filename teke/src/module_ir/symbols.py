# -*- coding: utf-8 -*-
"""Canonical Teke symbol domains for integer flag fields.

The Native item tuple carries three independent integer domains:

* ``flags``           -> ``itp_*``   (low 5 bits are a *type enum*, not bits)
* ``capabilities``    -> ``itc_*``   (presets that are OR-combined)
* ``modifier_flags``  -> ``imodbits_*`` (presets that are OR-combined)

Decoding is deliberately conservative: a value is expressed as a set of named
symbols whose bitwise OR equals the original integer.  Bits that have no
audited name are preserved as a hexadecimal residual token, never dropped.
The reverse direction always ORs the tokens back, so
``decode(encode(v)) == v`` holds for every value, named or not.

Canonical *names* are a presentation choice (several Native aliases share one
bit).  Alias selection is type-aware where the Native header gives a clear
context, and otherwise falls back to the first declared name.  This does not
claim runtime-behaviour verification; see Draft 0.3 §1.5.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from ms.work.native_flag_tables import SYMBOLS
except ImportError:  # pragma: no cover - direct package import fallback
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ms.work.native_flag_tables import SYMBOLS

from . import constants


def _table(prefix: str) -> Dict[str, int]:
    """Native header constants win; the historical snapshot is the fallback."""
    merged = {name: value for name, value in SYMBOLS.items() if name.startswith(prefix)}
    merged.update(constants.by_prefix(prefix))
    return merged


# --------------------------------------------------------------------------
# generic helpers
# --------------------------------------------------------------------------

_HEX = re.compile(r"^0[xX][0-9a-fA-F]+$")
_DEC = re.compile(r"^[0-9]+$")


def _pairs(prefix: str) -> List[Tuple[str, int]]:
    return sorted(_table(prefix).items(), key=lambda item: (item[1], item[0]))


def _dedupe_by_value(pairs: Iterable[Tuple[str, int]]) -> List[Tuple[str, int]]:
    seen = set()
    out = []
    for name, value in pairs:
        if value in seen or value == 0:
            continue
        seen.add(value)
        out.append((name, value))
    return out


def _or_decode(value: int, presets: Sequence[Tuple[str, int]]) -> List[str]:
    """Greedy exact-cover by OR; returns names plus an optional hex residual."""
    names, remaining = _greedy_cover(value, presets)
    if remaining:
        names.append("0x%x" % remaining)
    return names


def _greedy_cover(value: int, presets: Sequence[Tuple[str, int]]) -> Tuple[List[str], int]:
    remaining = value
    names: List[str] = []
    for name, bits in sorted(presets, key=lambda item: (-item[1], item[0])):
        if bits and (remaining & bits) == bits:
            names.append(name)
            remaining &= ~bits
            if not remaining:
                break
    return names, remaining


def _tokens_to_int(tokens: Iterable[str], value_of, path: str) -> int:
    total = 0
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if _HEX.match(token):
            total |= int(token, 16)
        elif _DEC.match(token):
            total |= int(token, 10)
        else:
            try:
                total |= value_of(token)
            except KeyError:
                raise ValueError("%s: unknown Teke symbol %r" % (path, token))
    return total


# --------------------------------------------------------------------------
# items.flags  (itp_*)
# --------------------------------------------------------------------------

_TYPE_FIELD = 0x1F
_ATTACH_FIELD = 0x0F00
_TYPE_BY_VALUE = {value: name for name, value in _pairs("itp_") if name.startswith("itp_type_")}

# Native aliases sharing one bit.  Canonical choice is contextual:
#   (item type that prefers the alias, alias name)
_ALIAS_CONTEXT = {
    0x0000000001000000: (
        ("itp_type_body_armor", "itp_covers_legs"),
        ("itp_type_foot_armor", "itp_covers_legs"),
        ("itp_type_head_armor", "itp_doesnt_cover_hair"),
    ),
    0x0000000020000000: (
        ("itp_type_one_handed_wpn", "itp_next_item_as_melee"),
        ("itp_type_two_handed_wpn", "itp_next_item_as_melee"),
    ),
    0x0000000040000000: (
        ("itp_type_head_armor", "itp_fit_to_head"),
    ),
    0x0000000080000000: (
        ("itp_type_head_armor", "itp_covers_head"),
        ("itp_type_one_handed_wpn", "itp_couchable"),
        ("itp_type_polearm", "itp_couchable"),
    ),
}

_ATTACH_NAMES = {
    0x100: "itp_force_attach_left_hand",
    0x200: "itp_force_attach_right_hand",
    0x300: "itp_force_attach_left_forearm",
    0xF00: "itp_attach_armature",
}

_FLAG_BIT_NAMES: Dict[int, List[str]] = {}
for _name, _value in _pairs("itp_"):
    if _value == 0 or _value < 0x20:
        continue
    if _value & 0x0F00 == _value and _value in _ATTACH_NAMES:
        continue
    if _value & (_value - 1):
        continue  # not a single bit (mask / packed field)
    _FLAG_BIT_NAMES.setdefault(_value, []).append(_name)


def _flag_alias(value: int, type_name: Optional[str]) -> str:
    names = _FLAG_BIT_NAMES[value]
    for required_type, alias in _ALIAS_CONTEXT.get(value, ()):
        if type_name == required_type and alias in names:
            return alias
    return names[0]


def encode_item_flags(value: int) -> List[str]:
    """Return canonical Teke tokens for an ``items.flags`` integer."""
    if value < 0:
        raise ValueError("items.flags: negative value")
    tokens: List[str] = []
    if value == 0:
        return tokens

    type_value = value & _TYPE_FIELD
    type_name = _TYPE_BY_VALUE.get(type_value)
    if type_name is None:
        tokens.append("0x%x" % value)
        return tokens
    tokens.append(type_name)
    rest = value & ~_TYPE_FIELD

    attachment = rest & _ATTACH_FIELD
    if attachment:
        name = _ATTACH_NAMES.get(attachment)
        if name:
            tokens.append(name)
        else:
            tokens.append("0x%x" % attachment)
        rest &= ~_ATTACH_FIELD

    for bit in sorted(_FLAG_BIT_NAMES):
        if rest & bit == bit:
            tokens.append(_flag_alias(bit, type_name))
            rest &= ~bit

    if rest:
        tokens.append("0x%x" % rest)
    return tokens


def decode_item_flags(tokens: Iterable[str]) -> int:
    return _tokens_to_int(tokens, _table("itp_").__getitem__, "items.flags")


# --------------------------------------------------------------------------
# items.capabilities  (itc_*)
# --------------------------------------------------------------------------

_CAPABILITY_PRESETS = _dedupe_by_value(_pairs("itc_"))
_CAPABILITY_NAMES = {**_table("itcf_"), **_table("itc_")}
_CAPABILITY_BITS: Dict[int, str] = {}
for _name, _value in sorted(_pairs("itcf_"), key=lambda item: item[1]):
    if _value and (_value & (_value - 1)) == 0:
        _CAPABILITY_BITS.setdefault(_value, _name)


def encode_item_capabilities(value: int) -> List[str]:
    if value < 0:
        raise ValueError("items.capabilities: negative value")
    if value == 0:
        return []
    names, remaining = _greedy_cover(value, _CAPABILITY_PRESETS)
    for bit in sorted(_CAPABILITY_BITS):
        if remaining & bit == bit:
            names.append(_CAPABILITY_BITS[bit])
            remaining &= ~bit
    if remaining:
        names.append("0x%x" % remaining)
    return names


def decode_item_capabilities(tokens: Iterable[str]) -> int:
    return _tokens_to_int(tokens, _CAPABILITY_NAMES.__getitem__, "items.capabilities")


# --------------------------------------------------------------------------
# items.modifier_flags  (imodbits_*)
# --------------------------------------------------------------------------

_MODIFIER_PRESETS = _dedupe_by_value(_pairs("imodbits_"))
_MODIFIER_NAMES = _table("imodbits_")


def encode_item_modifiers(value: int) -> List[str]:
    if value < 0:
        raise ValueError("items.modifier_flags: negative value")
    return _or_decode(value, _MODIFIER_PRESETS)


def decode_item_modifiers(tokens: Iterable[str]) -> int:
    return _tokens_to_int(tokens, _MODIFIER_NAMES.__getitem__, "items.modifier_flags")

# --------------------------------------------------------------------------
# items.mesh_variations[].flags  (ixmesh_* + imodbit_*)
# --------------------------------------------------------------------------

_IXMESH = dict(constants.by_prefix("ixmesh_"))
_IXMESH_BY_VALUE = {value: name for name, value in sorted(_IXMESH.items())}
_IMODBIT = {name: value for name, value in constants.by_prefix("imodbit_").items()}
_IMODBIT_BITS = {value: name for name, value in sorted(_IMODBIT.items())}
_IXMESH_FIELD = 0xF << 60


def encode_mesh_flags(value: int) -> List[str]:
    """Return canonical tokens for an item mesh-variation flags integer."""
    if value < 0:
        raise ValueError("items.mesh_variations.flags: negative value")
    if value == 0:
        return []
    exact = _IXMESH_BY_VALUE.get(value)
    if exact:
        return [exact]
    tokens: List[str] = []
    remaining = value
    head = value & _IXMESH_FIELD
    if head in _IXMESH_BY_VALUE:
        name = _IXMESH_BY_VALUE[head]
        tokens.append(name)
        remaining &= ~_IXMESH_FIELD
    for bit in sorted(_IMODBIT_BITS):
        if remaining & bit == bit:
            tokens.append(_IMODBIT_BITS[bit])
            remaining &= ~bit
    if remaining:
        tokens.append("0x%x" % remaining)
    return tokens


def decode_mesh_flags(tokens: Iterable[str]) -> int:
    return _tokens_to_int(
        tokens,
        lambda name: _IXMESH[name] if name in _IXMESH else _IMODBIT[name],
        "items.mesh_variations.flags",
    )
