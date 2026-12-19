# -*- coding: utf-8 -*-
"""IR + operator catalog."""
from __future__ import annotations

"""Shared intermediate representation for MS→Teke and TXT→Teke.

Both front-ends produce ModuleIR (or list records compatible with emit_teke).
Surface syntax lives only in emit_teke / to_teke — not in parsers.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

# ---------------------------------------------------------------------------
# IR field schema (v1)
# ---------------------------------------------------------------------------
#
# ModuleIR
#   lists: Dict[list_name, List[Record]]
#   meta:  optional source label, paths
#
# list_name: same as native_ast primary_lists / emit_teke EMITTERS keys
#   scripts, dialogs, items, troops, game_menus, strings, …
#
# Record shapes (match emit_* expectations):
#
#   scripts:   [script_id: str, ops: OpList]
#   dialogs:   [speaker, start_state, ops_cond, text, end_state, ops_cons, voice?]
#              (emit_dialogs uses rec[1], rec[4] for auto_id; full tuple as MS)
#   strings:   [id, text] or MS-native tuple
#   simple_triggers: [interval, ops]
#   triggers:  [check_int, delay, rearm, ops_cond, ops_body]  (as emit_triggers)
#
# OpList: Sequence[Op]
# Op:
#   - [head, *args]  head is str | int | SymbolicRef | flag-dict
#   - bare head for try_end / else_try (str | SymbolicRef | int)
#
# head string conventions after normalize_op_head:
#   "eq", "try_begin", "call_script", …
#   this_or_next / neg encoded as _decode_head understands:
#     either head int with flags, or dict {"$or": [...]}, or we expand to
#     keep string "eq" + side channel — see normalize_txt_op().
#
# Args: symbols as str ("$g_x", ":local", "trp_player"), ints, or SymbolicRef
# ---------------------------------------------------------------------------

Op = Any  # list/tuple/str/int/SymbolicRef
OpList = List[Op]
Record = Any


@dataclass
class ModuleIR:
    """Module-level IR: named lists of records for emit_teke.EMITTERS."""

    lists: Dict[str, List[Record]] = field(default_factory=dict)
    source: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)

    def list_names(self) -> List[str]:
        return list(self.lists.keys())


_OP_N_CACHE: Optional[Dict[int, str]] = None


def _op_n_map() -> Dict[int, str]:
    global _OP_N_CACHE
    if _OP_N_CACHE is not None:
        return _OP_N_CACHE
    rev: Dict[int, str] = {}
    try:
        from ms.core import OPERATIONS

        for name, meta in OPERATIONS.items():
            code = meta.get("opcode_header")
            if isinstance(code, int) and code >= 0:
                src = meta.get("source_name") or name
                if code not in rev or src == name:
                    rev[code] = src
    except Exception:
        pass
    _OP_N_CACHE = rev
    return rev


def _resolve_op_n(name: str) -> str:
    """Map residual 'op_1234' → catalog source_name when possible."""
    if not (isinstance(name, str) and name.startswith("op_") and name[3:].isdigit()):
        return name
    return _op_n_map().get(int(name[3:]), name)


def normalize_txt_op(op: Sequence[Any]) -> Op:
    """Convert TXT-decompiler op [name, *args] into emit_teke-friendly op.

    TXT uses 'this_or_next|eq' / 'neg|ge' as a single head string.
    emit_teke prefers head without flags and uses _decode_head on dict/$or
    or int flags; for strings it does not parse '|'.  We expand to a
    {"$or": [...]} head when prefixes are present.

    Also resolves legacy 'op_N' heads left when the reverse opcode map was empty.
    """
    if not op:
        return op
    if isinstance(op, (str, int)):
        return _resolve_op_n(op) if isinstance(op, str) else op
    head = op[0]
    args = list(op[1:])
    if isinstance(head, str) and "|" not in head:
        return [_resolve_op_n(head)] + args
    if not isinstance(head, str) or "|" not in head:
        return [head] + args
    parts = [p for p in head.split("|") if p]
    is_ton = "this_or_next" in parts
    is_neg = "neg" in parts
    core = [p for p in parts if p not in ("this_or_next", "neg")]
    name = _resolve_op_n(core[0] if core else head)
    if not is_ton and not is_neg:
        return [name] + args
    or_parts: List[Any] = []
    if is_ton:
        or_parts.append({"$ref": "this_or_next"})
    if is_neg:
        or_parts.append({"$ref": "neg"})
    or_parts.append({"$ref": name})
    return [{"$or": or_parts}] + args


def normalize_txt_ops(ops: Sequence[Any]) -> OpList:
    return [normalize_txt_op(op) if isinstance(op, (list, tuple)) else op for op in ops]


def script_record(name: str, ops: Sequence[Any]) -> Record:
    """Build scripts list record: [id, OpList]."""
    return [name, normalize_txt_ops(ops)]


def to_payload_lists(ir: ModuleIR) -> Dict[str, List[Record]]:
    return dict(ir.lists)


# --- catalog ---
"""Teke MS operation catalog — thin loader over external data.

The full operator catalog (≈1394 entries) lives in
``data/operations.json.gz`` to keep this module small and avoid
embedding a multi-megabyte string in source control / import cost.

Public API is intentionally stable:
  - OPERATIONS          : dict[str, dict]
  - get_operation(name)
  - get_teke_name(source_name)
  - CATALOG_VERSION
"""


import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

CATALOG_VERSION = "0.1"

_DATA_PATH = Path(__file__).resolve().parent / "data" / "operations.json.gz"


@lru_cache(maxsize=1)
def _load() -> Dict[str, Any]:
    if not _DATA_PATH.is_file():
        # Allow import/emit without catalog data (surface sugar still works).
        return {}
    with gzip.open(_DATA_PATH, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


# Lazy module-level proxy so `from ms.core import OPERATIONS` still works
# and the heavy JSON is only parsed on first real access.
class _OperationsProxy(dict):
    """dict-like that materializes the real catalog on first use."""

    _real: Optional[Dict[str, Any]] = None

    def _ensure(self) -> Dict[str, Any]:
        if self._real is None:
            self._real = _load()
            # copy into self so isinstance / iteration also work after first touch
            dict.clear(self)
            dict.update(self, self._real)
        return self._real

    def __getitem__(self, key):
        return self._ensure()[key]

    def get(self, key, default=None):
        return self._ensure().get(key, default)

    def __contains__(self, key):
        return key in self._ensure()

    def __iter__(self):
        return iter(self._ensure())

    def __len__(self):
        return len(self._ensure())

    def keys(self):
        return self._ensure().keys()

    def values(self):
        return self._ensure().values()

    def items(self):
        return self._ensure().items()

    def __repr__(self):
        n = len(self._ensure()) if self._real is not None else "?"
        return f"<OPERATIONS catalog v{CATALOG_VERSION}, {n} ops>"


OPERATIONS: Dict[str, Any] = _OperationsProxy()  # type: ignore[assignment]


def get_operation(name: str) -> Optional[Dict[str, Any]]:
    """Return the catalog entry for *name*, or None."""
    return OPERATIONS.get(name)


def get_teke_name(source_name: str) -> Optional[str]:
    """Return the Teke-side name for an MS source operation name."""
    item = get_operation(source_name)
    return item["teke_name"] if item else None


@lru_cache(maxsize=1)
def _teke_to_source() -> Dict[str, str]:
    """Build reverse map teke_name -> source_name (first wins on collisions)."""
    m: Dict[str, str] = {}
    for src, item in OPERATIONS.items():
        if not isinstance(item, dict):
            continue
        tn = item.get("teke_name") or src
        m.setdefault(str(tn), str(item.get("source_name") or src))
        m.setdefault(str(src), str(item.get("source_name") or src))
    return m


def get_source_name(teke_or_source: str) -> Optional[str]:
    """Resolve a Teke-side or source name to MS source_name."""
    if not teke_or_source:
        return None
    key = teke_or_source.strip()
    # direct source hit
    item = get_operation(key)
    if item:
        return item.get("source_name") or key
    return _teke_to_source().get(key)


def resolve_name(name: str) -> Dict[str, Optional[str]]:
    """Return both sides: {source_name, teke_name}."""
    src = get_source_name(name)
    if src is None:
        return {"source_name": None, "teke_name": None}
    return {"source_name": src, "teke_name": get_teke_name(src) or src}


def reload() -> None:
    """Force re-read of the on-disk catalog (useful after regeneration)."""
    _load.cache_clear()
    _teke_to_source.cache_clear()
    if isinstance(OPERATIONS, _OperationsProxy):
        OPERATIONS._real = None
        dict.clear(OPERATIONS)
