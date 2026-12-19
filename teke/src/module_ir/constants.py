# -*- coding: utf-8 -*-
"""Native constant registry (the "constants" dependency).

Modules such as ``items``, ``factions``, ``quests`` and ``triggers`` are written
against symbolic constants from the Module System headers: ``itp_*``, ``itc_*``,
``imodbits_*``, ``ff_*``, ``qf_*``, ``ti_*``, ``slot_*`` and the ID tables.

The shipped ``native_flag_tables.SYMBOLS`` snapshot is incomplete (11 ``itc_``
entries instead of the 20+ presets the header defines), which is why capability
masks previously fell back to hexadecimal residuals.  This module rebuilds the
registry from the authoritative Native sources with a **restricted AST
evaluator**:

* only ``NAME = <literal|name|bitwise arithmetic>`` assignments are evaluated;
* imports, ``def``, ``if`` and anything containing a call are skipped;
* nothing is executed.

Missing vendor sources degrade gracefully to ``{}`` so the Teke layer still
works in a source-only checkout.
"""
from __future__ import annotations

import ast
import functools
import operator
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence

# Order matters: later files reference earlier names.
# ``module_items.py`` only contributes the ``imodbit*`` masks; the item list
# itself is not a constant and is skipped by the name filter.
_HEADER_FILES: Sequence = (
    ("header_common.py", None),
    ("header_items.py", None),
    ("header_item_modifiers.py", None),
    ("header_factions.py", None),
    ("header_quests.py", None),
    ("header_triggers.py", None),
    ("header_skills.py", None),
    ("header_troops.py", None),
    ("header_parties.py", None),
    ("header_animations.py", None),
    ("header_dialogs.py", None),
    ("header_game_menus.py", None),
    ("header_meshes.py", None),
    ("header_map_icons.py", None),
    ("header_scene_props.py", None),
    ("header_particle_systems.py", None),
    ("header_presentations.py", None),
    ("header_music.py", None),
    ("header_sounds.py", None),
    ("header_mission_templates.py", None),
    ("header_scenes.py", None),
    ("header_skins.py", None),
    ("header_postfx.py", None),
    ("header_tableau_materials.py", None),
    ("module_items.py", ("imodbit",)),
    ("ID_factions.py", None),
    ("ID_quests.py", None),
    ("ID_items.py", None),
    ("ID_scripts.py", None),
    ("module_constants.py", None),
)

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
    ast.BitOr: operator.or_,
    ast.BitAnd: operator.and_,
    ast.BitXor: operator.xor,
}

_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}


class _Skip(Exception):
    """Raised when an assignment is outside the supported constant subset."""


def _project_root() -> Path:
    # teke/src/module_ir/constants.py -> workspace root
    return Path(__file__).resolve().parents[3]


def native_source_dir() -> Path:
    return _project_root() / "vendor" / "NVsource"


def _eval(node: ast.AST, env: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, str)):
            return node.value
        raise _Skip()
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise _Skip()
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left = _eval(node.left, env)
        right = _eval(node.right, env)
        if isinstance(left, str) or isinstance(right, str):
            raise _Skip()
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand, env))
    if isinstance(node, ast.Tuple):
        return tuple(_eval(item, env) for item in node.elts)
    if isinstance(node, ast.List):
        return [_eval(item, env) for item in node.elts]
    raise _Skip()


def _read_file(path: Path, env: Dict[str, Any], prefixes: Iterable[str] | None = None) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        # Native headers are Python 2; the only Py3 blocker in practice is a
        # bare ``print`` statement (e.g. header_troops.py). Static analysis
        # only, nothing is executed.
        import re as _re

        sanitized = _re.sub(
            r"(?m)^(\s*)print\s+(?![(\s])(.*)$",
            lambda m: "%sprint(%s)" % (m.group(1), m.group(2)),
            text,
        )
        try:
            tree = ast.parse(sanitized, filename=str(path))
        except SyntaxError:
            return
    if not prefixes:
        prefixes = ()
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if prefixes and not target.id.startswith(tuple(prefixes)):
            continue
        try:
            value = _eval(node.value, env)
        except _Skip:
            continue
        if isinstance(value, (list, tuple)) and len(value) > 8:
            continue
        env[target.id] = value


@functools.lru_cache(maxsize=1)
def load() -> Mapping[str, Any]:
    """Return ``name -> value`` for every evaluable Native constant."""
    directory = native_source_dir()
    env: Dict[str, Any] = {}
    if not directory.is_dir():
        return {}
    for name, prefixes in _HEADER_FILES:
        path = directory / name
        if path.is_file():
            _read_file(path, env, prefixes)
    return env


def values() -> Mapping[str, Any]:
    return load()


def value_of(name: str, default: Any = None) -> Any:
    return load().get(name, default)


def by_prefix(prefix: str, *, integer_only: bool = True) -> Dict[str, Any]:
    result = {}
    for name, value in load().items():
        if not name.startswith(prefix):
            continue
        if integer_only and (isinstance(value, bool) or not isinstance(value, int)):
            continue
        result[name] = value
    return result


def name_for(value: Any, prefix: str, *, prefer: Iterable[str] = ()) -> Any:
    """Return a canonical constant name for ``value`` within ``prefix``."""
    candidates = by_prefix(prefix)
    for name in prefer:
        if candidates.get(name) == value:
            return name
    for name in sorted(candidates):
        if candidates[name] == value:
            return name
    return None
