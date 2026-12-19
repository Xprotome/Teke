# -*- coding: utf-8 -*-
"""Shared party/party-template helpers: flags, enums and build-index references."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import constants, operands

ICON_TAG = 18
PARTY_TEMPLATE_TAG = 8
FACTION_TAG = 6
PARTY_TAG = 9

_PF = constants.by_prefix("pf_")
_PF_BITS = {
    value: name
    for name, value in sorted(_PF.items())
    if value and (value & (value - 1)) == 0 and value not in (0x0F, 0xFF, 0x00FF000000000000, 0xFF00000000000000)
}
_CARRY_GOODS_SHIFT = 48
_CARRY_GOLD_SHIFT = 56
_CARRY_GOLD_MULTIPLIER = 20
_ICON_MASK = 0xFF

_AI_BEHAVIOR = {}
for _name, _value in sorted(constants.by_prefix("ai_bhvr_").items()):
    _AI_BEHAVIOR.setdefault(_value, _name)
_AI_BEHAVIOR_NAMES = dict(constants.by_prefix("ai_bhvr_"))

_PERSONALITY = {
    value: name
    for name, value in sorted(constants.load().items())
    if name.endswith("_personality") and isinstance(value, int)
}
_PERSONALITY_NAMES = {name: value for value, name in _PERSONALITY.items()}


def decode_flags(value: int, codec: operands.OperandCodec) -> Tuple[List[str], List[str]]:
    """Return (tokens, notes) for a party/template flags integer."""
    if value == 0:
        return [], []
    tokens: List[str] = []
    notes: List[str] = []
    remaining = value

    icon = remaining & _ICON_MASK
    if icon:
        name, note = codec.decode(icon | (ICON_TAG << codec.bits))
        if note:
            tokens.append("0x%x" % icon)
        else:
            tokens.append(name)
        remaining &= ~_ICON_MASK

    goods = (remaining >> _CARRY_GOODS_SHIFT) & 0xFF
    if goods:
        tokens.append("carries_goods(%d)" % goods)
        remaining &= ~(0xFF << _CARRY_GOODS_SHIFT)
    gold = (remaining >> _CARRY_GOLD_SHIFT) & 0xFF
    if gold:
        tokens.append("carries_gold(%d)" % (gold * _CARRY_GOLD_MULTIPLIER))
        remaining &= ~(0xFF << _CARRY_GOLD_SHIFT)

    for bit, name in sorted(_PF_BITS.items()):
        if remaining & bit == bit:
            tokens.append(name)
            remaining &= ~bit
    if remaining:
        tokens.append("0x%x" % remaining)
    return tokens, notes


def encode_flags(tokens: Sequence[str], codec: operands.OperandCodec) -> int:
    total = 0
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        match = re.fullmatch(r"carries_goods\((\d+)\)", token)
        if match:
            total |= (int(match.group(1)) & 0xFF) << _CARRY_GOODS_SHIFT
            continue
        match = re.fullmatch(r"carries_gold\((\d+)\)", token)
        if match:
            total |= ((int(match.group(1)) // _CARRY_GOLD_MULTIPLIER) & 0xFF) << _CARRY_GOLD_SHIFT
            continue
        if token.lower().startswith("0x"):
            total |= int(token, 16)
            continue
        if token in _PF:
            total |= _PF[token]
            continue
        total |= codec.encode(token) & codec.mask
    return total


def decode_personality(value: int) -> str:
    return _PERSONALITY.get(value, str(value))


def encode_personality(token: str) -> int:
    token = token.strip()
    if token in _PERSONALITY_NAMES:
        return _PERSONALITY_NAMES[token]
    return int(token)


def decode_ai_behavior(value: int) -> str:
    return _AI_BEHAVIOR.get(value, str(value))


def encode_ai_behavior(token: str) -> int:
    token = token.strip()
    if token in _AI_BEHAVIOR_NAMES:
        return _AI_BEHAVIOR_NAMES[token]
    return int(token)


def decode_ref(value: int, tag: int, codec: operands.OperandCodec, namespace: str) -> Dict[str, Any]:
    name, note = codec.decode(value | (tag << codec.bits))
    if note:
        name = "compiled-index-%d" % value
    return {"domain": "native", "namespace": namespace, "name": name, "build_index": value}


def encode_ref(token: str, codec: operands.OperandCodec) -> int:
    return codec.encode(token) & codec.mask


def format_float(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a number, got %r" % (value,))
    return repr(float(value))
