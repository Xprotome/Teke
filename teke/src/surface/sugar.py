# -*- coding: utf-8 -*-
"""Frozen surface-syntax helpers (Teke_Operation_Mapping_Frozen).

Parse recognition + emit sugar. Not a full semantic lowering implementation.
"""
from __future__ import annotations

# MS source_name -> preferred surface emit template kinds
# Used by emit_teke when SURFACE_EMIT is on.

STORE_BINOP = {
    "store_add": "+",
    "store_sub": "-",
    "store_mul": "*",
    "store_div": "/",
    "store_mod": "%",
    "store_and": "&",
    "store_or": "|",
    "store_xor": "^",
    "store_shl": "<<",
    "store_shr": ">>",
    "store_lshr": ">>>",
}

VAL_BINOP = {
    "val_add": "+=",
    "val_sub": "-=",
    "val_mul": "*=",
    "val_div": "/=",
    "val_mod": "%=",
    "val_min": None,  # special
    "val_max": None,
    "val_clamp": None,
}

STORE_UNARY_FUNC = {
    "store_sqrt": "sqrt",
    "store_sin": "sin",
    "store_cos": "cos",
    "store_tan": "tan",
    "store_asin": "asin",
    "store_acos": "acos",
    "store_atan": "atan",
    "store_abs": "abs",
}

STORE_QUERY_FUNC = {
    "store_current_day": "current_day",
    "store_current_hours": "current_hours",
    "store_time_of_day": "time_of_day",
    "store_attacker_count": "attacker_count",
    "store_defender_count": "defender_count",
    "store_enemy_count": "enemy_count",
    "store_friend_count": "friend_count",
}

KEYWORDS = {
    "try", "etry", "eltry", "for", "in", "reverse", "or", "and", "not",
    "call", "break", "continue", "true", "false",
}
