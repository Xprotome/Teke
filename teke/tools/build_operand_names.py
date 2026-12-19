#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build ``teke/catalogue/operand_names.json`` from the Native sources.

The TXT module format stores operation operands as packed integers::

    value = index | (tag << 56)          # header_common.op_num_value_bits = 56

Most tags (`script`, `troop`, `string`, ...) can be resolved with the IR
`build_index` tables.  Two kinds cannot:

* ``tag_local_variable`` (17): the compiler allocates locals per operation block
  in order of first *destination* use (``process_operations.add_variable``),
  and the names exist only in the ``module_*.py`` sources;
* ``tag_variable`` (2) / ``tag_quick_string`` (22): names live in
  ``variables.txt`` / ``quick_strings.txt`` next to the compiled TXT.

This tool replays the local allocation over the Module System sources (AST
reader, no execution) and records the resulting per-record tables, so the Teke
emitters can render ``:agent_no`` instead of ``0x1100000000000000``.

Output is deterministic; the script is safe to re-run after a Native update.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))

from ms.convert import native  # noqa: E402


# --------------------------------------------------------------------------
# Module System source layout
# --------------------------------------------------------------------------

def _op_name(node: Any) -> Optional[str]:
    if isinstance(node, dict) and "$ref" in node:
        return node["$ref"]
    return getattr(node, "name", None)


def _is_block(node: Any) -> bool:
    return isinstance(node, (list, tuple))


def _opcode_tables(header_operations: Path):
    """Read opcode integer values and the ``lhs_operations`` list via AST.

    ``lhs_operations`` stores integer opcode *values*, not names: aliases such as
    ``store_faction_of_troop`` share a value with ``store_troop_faction`` and are
    therefore invisible to a name-only comparison.  Resolving names to values is
    required to replay local allocation exactly.
    """
    import ast

    text = header_operations.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(text)
    values = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or not isinstance(node.value, ast.Constant):
            continue
        if isinstance(node.value.value, int) and not isinstance(node.value.value, bool):
            values[target.id] = node.value.value
    lhs_values = set()
    lhs_names = set()
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id != "lhs_operations":
            continue
        if not isinstance(node.value, ast.List):
            continue
        for element in node.value.elts:
            if isinstance(element, ast.Name):
                lhs_names.add(element.id)
                if element.id in values:
                    lhs_values.add(values[element.id])
            elif isinstance(element, ast.Constant) and isinstance(element.value, int):
                lhs_values.add(element.value)
    return values, lhs_values, lhs_names


def _lhs_operation_names(header_operations: Path) -> set:
    _values, _lhs_values, lhs_names = _opcode_tables(header_operations)
    return lhs_names


def allocate_locals(block: Iterable[Any], lhs_operations: Any) -> List[str]:
    """Replay ``process_operations.add_variable`` for one statement block.

    ``lhs_operations`` may be a set of names (legacy) or the tuple
    ``(name_to_value, lhs_values, lhs_names)`` produced by :func:`_opcode_tables`.
    """
    names: List[str] = []
    if isinstance(lhs_operations, tuple):
        name_to_value, lhs_values, lhs_names = lhs_operations
    else:
        name_to_value, lhs_values, lhs_names = {}, set(), set(lhs_operations)
    for op in block:
        if not _is_block(op) or not op:
            continue
        opcode = _op_name(op[0])
        member = opcode in lhs_names
        if not member and opcode in name_to_value:
            member = name_to_value[opcode] in lhs_values
        if not member:
            continue
        if len(op) < 2 or not isinstance(op[1], str) or not op[1].startswith(":"):
            continue
        name = op[1][1:]
        if name not in names:
            names.append(name)
    return names


# module -> (source file, primary list, block extractor)
def _item_blocks(record: Any) -> List[List[Any]]:
    triggers = record[-1] if record else []
    if not _is_block(triggers):
        return []
    blocks = []
    for trigger in triggers:
        blocks.append(list(trigger[1]) if _is_block(trigger) and len(trigger) > 1 else [])
    return blocks


def _trigger_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 5:
        return []
    return [list(record[3]), list(record[4])]


def _script_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 2:
        return []
    return [list(record[1])]


def _dialog_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 6:
        return []
    return [list(record[2]), list(record[5])]


def _game_menu_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 5:
        return []
    blocks = [list(record[4]) if _is_block(record[4]) else []]
    for option in record[5] if len(record) > 5 else []:
        blocks.append(list(option[1]) if len(option) > 1 and _is_block(option[1]) else [])
        blocks.append(list(option[3]) if len(option) > 3 and _is_block(option[3]) else [])
    return blocks


def _mission_template_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 6:
        return []
    blocks: List[List[Any]] = []
    for trigger in record[5] or []:
        if _is_block(trigger) and len(trigger) >= 5:
            blocks.append(list(trigger[3]))
            blocks.append(list(trigger[4]))
    return blocks


def _presentation_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 4:
        return []
    return [
        list(trigger[1]) if _is_block(trigger) and len(trigger) > 1 else []
        for trigger in record[3] or []
    ]


def _simple_trigger_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 2:
        return []
    return [list(record[1])]


def _tableau_blocks(record: Any) -> List[List[Any]]:
    if _is_block(record) and len(record) > 9 and _is_block(record[9]):
        return [list(record[9])]
    return []


def _map_icon_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record):
        return []
    if len(record) == 9:
        triggers = record[8]
    elif len(record) == 6:
        triggers = record[5]
    else:
        return []
    return [
        list(trigger[1]) if _is_block(trigger) and len(trigger) > 1 else []
        for trigger in triggers or []
    ]


def _scene_prop_blocks(record: Any) -> List[List[Any]]:
    if not _is_block(record) or len(record) < 5:
        return []
    return [
        list(trigger[1]) if _is_block(trigger) and len(trigger) > 1 else []
        for trigger in record[4] or []
    ]


KNOWN_NAMESPACES = frozenset((
    "strings", "items", "troops", "factions", "quests", "party_templates",
    "parties", "scenes", "mission_templates", "game_menus", "scripts",
    "particle_systems", "scene_props", "sounds", "map_icons", "skills",
    "meshes", "presentations", "tracks", "tableaus", "animations",
    "register", "global", "local", "quick_string",
))


def _collect_namespaces(ir_dir: Path) -> Dict[str, Dict[str, int]]:
    """Collect non-tag reference namespaces (e.g. dialog_states) from the IR."""
    found: Dict[str, Dict[str, int]] = {}
    for path in sorted(ir_dir.glob("*.ir.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        stack = [record.get("semantic") for record in document.get("records") or []]
        while stack:
            value = stack.pop()
            if isinstance(value, list):
                stack.extend(value)
            elif isinstance(value, dict):
                if {"domain", "namespace", "name"}.issubset(value):
                    namespace = value.get("namespace")
                    index = value.get("build_index")
                    if namespace and namespace not in KNOWN_NAMESPACES and isinstance(index, int):
                        found.setdefault(namespace, {})[value.get("name")] = index
                else:
                    stack.extend(value.values())
    return found


MODULES = {
    "items": ("module_items.py", "items", _item_blocks),
    "triggers": ("module_triggers.py", "triggers", _trigger_blocks),
    "scripts": ("module_scripts.py", "scripts", _script_blocks),
    "dialogs": ("module_dialogs.py", "dialogs", _dialog_blocks),
    "game_menus": ("module_game_menus.py", "game_menus", _game_menu_blocks),
    "mission_templates": ("module_mission_templates.py", "mission_templates", _mission_template_blocks),
    "presentations": ("module_presentations.py", "presentations", _presentation_blocks),
    "simple_triggers": ("module_simple_triggers.py", "simple_triggers", _simple_trigger_blocks),
    "scene_props": ("module_scene_props.py", "scene_props", _scene_prop_blocks),
    "map_icons": ("module_map_icons.py", "map_icons", _map_icon_blocks),
    "tableaus": ("module_tableau_materials.py", "tableaus", _tableau_blocks),
}


def _ir_names(module: str, ir_dir: Path) -> List[str]:
    path = ir_dir / ("%s.ir.json" % module)
    if not path.is_file():
        return []
    document = json.loads(path.read_text(encoding="utf-8"))
    names = []
    for record in document.get("records") or []:
        ident = record.get("identity") or ((record.get("semantic") or {}).get("id") or {})
        names.append(ident.get("name") or "")
    return names


def build(
    source_dir: Path,
    txt_dir: Path,
    profile_path: Optional[Path],
    ir_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    name_to_value, lhs_values, lhs_names = _opcode_tables(source_dir / "header_operations.py")
    if profile_path and profile_path.is_file():
        profile = json.loads(gzip.open(profile_path, "rt", encoding="utf-8").read())
        lhs_names |= {
            x["canonical_name"]
            for x in profile.get("operation_definitions", [])
            if x.get("processor_policy", {}).get("lhs_operations_member")
        }
    lhs_operations = (name_to_value, lhs_values, lhs_names)

    locals_map: Dict[str, List[List[List[str]]]] = {}
    locals_by_name: Dict[str, Dict[str, List[List[str]]]] = {}
    sources: Dict[str, str] = {}
    for module, (filename, list_name, extract) in MODULES.items():
        path = source_dir / filename
        if not path.is_file():
            continue
        payload = native.parse_module(path)
        records = payload.primary_lists.get(list_name) or []
        per_record = [[allocate_locals(block, lhs_operations) for block in extract(record)] for record in records]
        locals_map[module] = per_record
        names = _ir_names(module, ir_dir) if ir_dir else []
        if len(names) == len(per_record) and all(names):
            merged: Dict[str, List[List[str]]] = {}
            for name, blocks in zip(names, per_record):
                previous = merged.get(name)
                if previous is None or sum(len(part) for part in blocks) > sum(len(part) for part in previous):
                    merged[name] = blocks
            locals_by_name[module] = merged
        elif module == "items":
            locals_by_name[module] = {
                "itm_" + str(record[0]): blocks for record, blocks in zip(records, per_record)
            }
        elif module == "triggers":
            locals_by_name[module] = {
                "trigger_%04d" % position: blocks for position, blocks in enumerate(per_record)
            }
        sources[filename] = hashlib.sha256(path.read_bytes()).hexdigest()

    variables = []
    variables_path = txt_dir / "variables.txt"
    if variables_path.is_file():
        variables = [line.strip() for line in variables_path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
        sources["variables.txt"] = hashlib.sha256(variables_path.read_bytes()).hexdigest()

    quick_strings: List[str] = []
    quick_path = txt_dir / "quick_strings.txt"
    if quick_path.is_file():
        raw = quick_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in raw[1:]:  # first line is the count
            line = line.strip()
            if line:
                quick_strings.append(line.split(" ", 1)[0])
        sources["quick_strings.txt"] = hashlib.sha256(quick_path.read_bytes()).hexdigest()

    namespaces = _collect_namespaces(ir_dir) if ir_dir else {}

    return {
        "format": "teke_operand_names_v1",
        "namespaces": namespaces,
        "op_num_value_bits": 56,
        "sources": dict(sorted(sources.items())),
        "global_variables": variables,
        "quick_strings": quick_strings,
        "locals": locals_map,
        "locals_by_name": locals_by_name,
        "notes": [
            "locals are replayed from module_*.py: per block, first destination use wins (process_operations.add_variable).",
            "global_variables is variables.txt order (tag_variable index).",
            "quick_strings is quick_strings.txt order (tag_quick_string index).",
        ],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build operand name tables from Native sources")
    ap.add_argument("--source-dir", type=Path, default=ROOT / "vendor" / "NVsource")
    ap.add_argument("--txt-dir", type=Path, default=ROOT / "vendor" / "Native")
    ap.add_argument(
        "--profile",
        type=Path,
        default=ROOT / "ir" / "build" / "operation_profile_v0.4.json.gz",
    )
    ap.add_argument(
        "--ir-dir",
        type=Path,
        default=ROOT / "ir" / "build" / "txt_to_ir_v1_all",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "teke" / "catalogue" / "operand_names.json",
    )
    args = ap.parse_args(argv)

    data = build(args.source_dir, args.txt_dir, args.profile, args.ir_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    counts = {module: sum(len(block) and 1 for block in blocks) for module, blocks in data["locals"].items()}
    named = {module: sum(len(names) for blocks in rows for names in blocks) for module, rows in data["locals"].items()}
    print(json.dumps({
        "out": str(args.out),
        "globals": len(data["global_variables"]),
        "quick_strings": len(data["quick_strings"]),
        "records": {m: len(rows) for m, rows in data["locals"].items()},
        "local_names": named,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
