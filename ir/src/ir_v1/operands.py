# -*- coding: utf-8 -*-
"""Packed operation operands: decode to readable Teke symbols and back.

The Native TXT format stores every operand as::

    value = index | (tag << op_num_value_bits)     # bits = 56

with the tag table in ``header_common.py`` and the writer in
``process_operations.process_param``.  This module turns those integers into
Teke-readable forms:

    tag 17  local variable   -> :agent_no      (from operand_names.json)
    tag 2   global variable  -> $g_var         (variables.txt order)
    tag 13  script           -> script_shield_item_set_banner
    tag 24  tableau          -> tableau_heraldic_armor_a
    tag 3   string           -> str_tutorial_map1
    tag 1   register         -> reg12
    tag 22  quick string     -> @qstr_Next_Page

Values that cannot be explained (unknown tag, missing index, or a *bare* small
integer whose meaning depends on the operation signature) are returned as
numbers together with an explicit reason string, so the emitter can mark them
instead of pretending they are readable.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from module_ir import constants

DEFAULT_NAMES_PATH = Path(__file__).resolve().parents[3] / "teke" / "catalogue" / "operand_names.json"
DEFAULT_IR_DIR = Path(__file__).resolve().parents[3] / "ir" / "build" / "txt_to_ir_v1_all"

# tag -> (module_id used to resolve names, display rule)
#   "asis"  : identity name is already the source identifier (str_..., itm_...)
#   "script": source prefix script_ + identity (identity has no prefix)
#   "tableau": source uses tableau_ instead of tab_
#   None    : not verified yet -> unresolved marker
_TAG_MODULE: Dict[int, Tuple[str, str]] = {
    1: ("", "register"),
    2: ("", "global"),
    3: ("strings", "asis"),
    4: ("items", "asis"),
    5: ("troops", "asis"),
    6: ("factions", "asis"),
    7: ("quests", "asis"),
    8: ("party_templates", "asis"),
    9: ("parties", "asis"),
    10: ("scenes", "asis"),
    11: ("mission_templates", "asis"),
    12: ("game_menus", "menu"),
    13: ("scripts", "script"),
    14: ("particle_systems", "asis"),
    15: ("scene_props", "asis"),
    16: ("sounds", "asis"),
    17: ("", "local"),
    18: ("map_icons", "map_icon"),
    19: ("skills", "asis"),
    20: ("meshes", "asis"),
    21: ("presentations", "asis"),
    22: ("", "quick_string"),
    23: ("tracks", "track"),
    24: ("tableaus", "tableau"),
    25: ("animations", "animation"),
}

_TAG_NAMES = {
    1: "register",
    2: "global_variable",
    3: "string",
    4: "item",
    5: "troop",
    6: "faction",
    7: "quest",
    8: "party_template",
    9: "party",
    10: "scene",
    11: "mission_template",
    12: "game_menu",
    13: "script",
    14: "particle_system",
    15: "scene_prop",
    16: "sound",
    17: "local_variable",
    18: "map_icon",
    19: "skill",
    20: "mesh",
    21: "presentation",
    22: "quick_string",
    23: "track",
    24: "tableau",
    25: "animation",
}


def _mask(bits: int) -> int:
    return (1 << bits) - 1


class OperandCodec:
    """Resolve packed operands for one workspace snapshot."""

    def __init__(
        self,
        ir_dir: Optional[Path] = None,
        names_path: Optional[Path] = None,
    ) -> None:
        self.bits = int(constants.value_of("op_num_value_bits", 56) or 56)
        self.mask = _mask(self.bits)
        self.ir_dir = Path(ir_dir) if ir_dir else DEFAULT_IR_DIR
        names_path = Path(names_path) if names_path else DEFAULT_NAMES_PATH
        self.names: Dict[str, Any] = {}
        if names_path.is_file():
            self.names = json.loads(names_path.read_text(encoding="utf-8"))
        self.globals: List[str] = list(self.names.get("global_variables") or [])
        self.quick_strings: List[str] = list(self.names.get("quick_strings") or [])
        self.locals: Dict[str, List[List[List[str]]]] = self.names.get("locals") or {}
        self.locals_by_name: Dict[str, Dict[str, List[List[str]]]] = self.names.get("locals_by_name") or {}
        self._forward: Dict[Tuple[int, str], int] = {}
        self._reverse: Dict[Tuple[int, str], int] = {}
        self._by_display: Dict[str, int] = {}
        self._display_counts: Dict[str, int] = {}
        self.namespaces: Dict[str, Dict[str, int]] = self.names.get("namespaces") or {}
        self._namespace_by_name: Dict[str, Tuple[str, int]] = {}
        ambiguous = set()
        for namespace, table in self.namespaces.items():
            for display, index in table.items():
                if display in self._namespace_by_name:
                    ambiguous.add(display)
                else:
                    self._namespace_by_name[display] = (namespace, index)
        for display in ambiguous:
            self._namespace_by_name.pop(display, None)
        self._loaded_tags: set = set()

    # -- resource tables -------------------------------------------------
    def _load_tag(self, tag: int) -> None:
        if tag in self._loaded_tags:
            return
        self._loaded_tags.add(tag)
        spec = _TAG_MODULE.get(tag)
        if not spec:
            return
        module_id, rule = spec
        if not module_id:
            return
        tirb_path = self.ir_dir / ("%s.tirb" % module_id)
        json_path = self.ir_dir / ("%s.ir.json" % module_id)
        if tirb_path.is_file():
            from tirb.io import load_document
            document = load_document(tirb_path)
        elif json_path.is_file():
            document = json.loads(json_path.read_text(encoding="utf-8"))
        else:
            return
        for record in document.get("records", []):
            identity = record.get("identity")
            if not isinstance(identity, dict):
                identity = (record.get("semantic") or {}).get("id")
            if not isinstance(identity, dict):
                continue
            index = identity.get("build_index")
            name = identity.get("name")
            if not isinstance(index, int) or not isinstance(name, str):
                continue
            display = self._display(tag, name)
            if display:
                self._forward[(tag, display)] = index
                self._reverse.setdefault((tag, index), display)
                self._by_display.setdefault(display, index | (tag << self.bits))
                self._display_counts[display] = self._display_counts.get(display, 0) + 1

    def _display(self, tag: int, identity_name: str) -> Optional[str]:
        rule = _TAG_MODULE.get(tag, ("", ""))[1]
        if rule == "asis":
            return identity_name
        if rule == "script":
            return "script_" + identity_name
        if rule == "tableau":
            body = identity_name[4:] if identity_name.startswith("tab_") else identity_name
            return "tableau_" + body
        if rule == "map_icon":
            return "icon_" + identity_name
        if rule == "animation":
            return "anim_" + identity_name
        if rule == "menu":
            body = identity_name[5:] if identity_name.startswith("menu_") else identity_name
            return "mnu_" + body
        if rule == "track":
            stem = identity_name.rsplit(".", 1)[0] if "." in identity_name else identity_name
            return "track_" + stem
        return identity_name

    # -- decode ----------------------------------------------------------
    def decode(
        self,
        value: int,
        *,
        module: Optional[str] = None,
        record: Optional[int] = None,
        record_name: Optional[str] = None,
        block: int = 0,
    ) -> Tuple[str, Optional[str]]:
        """Return ``(text, unresolved_reason)`` for one packed operand."""
        if not isinstance(value, int) or isinstance(value, bool):
            return str(value), "not an integer"
        if value < 0:
            return str(value), None
        tag = value >> self.bits
        index = value & self.mask
        if tag == 0:
            return str(value), None
        rule = _TAG_MODULE.get(tag, ("", ""))[1]
        if rule == "register":
            return "reg%d" % index, None
        if rule == "global":
            if 0 <= index < len(self.globals):
                return "$" + self.globals[index], None
            return str(value), "global variable #%d missing" % index
        if rule == "quick_string":
            if 0 <= index < len(self.quick_strings):
                return "@" + self.quick_strings[index], None
            return str(value), "quick string #%d missing" % index
        if rule == "local":
            if module is None:
                return str(value), "local variable without record context"
            names = None
            if record_name is not None:
                names = (self.locals_by_name.get(module) or {}).get(record_name, [])[block:block + 1]
                names = names[0] if names else None
            if names is None:
                if record is None:
                    return str(value), "local variable without record context"
                table = self.locals.get(module) or []
                try:
                    names = table[record][block]
                except (IndexError, TypeError):
                    return str(value), "local #%d outside recorded blocks" % index
            if 0 <= index < len(names):
                # Canonical Teke locals are bare names; the ``:name`` form was
                # retired by the language (see lang/parse.py variable_node).
                return names[index], None
            return str(value), "local #%d not recorded" % index
        self._load_tag(tag)
        display = self._reverse.get((tag, index))
        if display:
            return display, None
        return str(value), "unresolved %s #%d" % (_TAG_NAMES.get(tag, "tag %d" % tag), index)

    # -- encode ----------------------------------------------------------
    def namespace_ref(self, token: str) -> Optional[Tuple[str, int]]:
        """Look up a reference name for a namespace without an operand tag."""
        return self._namespace_by_name.get(token)

    def is_ambiguous(self, display: str) -> bool:
        """True when the display name occurs more than once across resource tags."""
        return self._display_counts.get(display, 0) > 1

    def encode(
        self,
        token: str,
        *,
        module: Optional[str] = None,
        record: Optional[int] = None,
        record_name: Optional[str] = None,
        block: int = 0,
    ) -> int:
        """Turn a decoded token back into the packed operand integer."""
        token = str(token)
        # Numeric literals are by far the most common operand: resolve them
        # before touching the resource tables (which would scan every name).
        if re.fullmatch(r"[-+]?0[xX][0-9a-fA-F]+", token) or re.fullmatch(r"[-+]?\d+", token):
            return int(token, 0)
        if token.startswith(":"):
            token = token[1:]
        local_names: List[str] = []
        if record_name is not None:
            blocks = (self.locals_by_name.get(module or "") or {}).get(record_name, [])
            if 0 <= block < len(blocks):
                local_names = blocks[block]
        if not local_names:
            local_table = self.locals.get(module or "")
            if local_table:
                try:
                    local_names = local_table[record][block]
                except (IndexError, TypeError):
                    local_names = []
        if token in local_names:
            return local_names.index(token) | (17 << self.bits)
        if token.startswith("$"):
            name = token[1:]
            if name not in self.globals:
                raise ValueError("unknown global variable %r" % token)
            return self.globals.index(name) | (2 << self.bits)
        if token.startswith("@"):
            name = token[1:]
            if name not in self.quick_strings:
                raise ValueError("unknown quick string %r" % token)
            return self.quick_strings.index(name) | (22 << self.bits)
        if token.startswith("reg") and token[3:].isdigit():
            return int(token[3:]) | (1 << self.bits)
        if token in self._by_display:
            return self._by_display[token]
        # resource tables may not be loaded yet: load them once, then retry.
        for tag in _TAG_MODULE:
            if _TAG_MODULE[tag][0] and _TAG_MODULE[tag][1] not in ("register", "global", "local", "quick_string"):
                self._load_tag(tag)
        if token in self._by_display:
            return self._by_display[token]
        raise ValueError("unknown operand token %r" % token)
