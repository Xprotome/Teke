# -*- coding: utf-8 -*-
"""Internal module-profile registry shared by the two Teke translators."""
from __future__ import annotations

import json
import inspect
from pathlib import Path
from typing import Any, Mapping

from module_ir import factions as factions_profile
from module_ir import generic as generic_profile
from module_ir import info_pages as info_pages_profile
from module_ir import items as items_profile
from module_ir import parties as parties_profile
from module_ir import party_templates as party_templates_profile
from module_ir import quests as quests_profile
from module_ir import sounds as sounds_profile
from module_ir import strings as strings_profile
from module_ir import troops as troops_profile
from module_ir import operands as operands_profile
from module_ir import triggers as triggers_profile

ROOT = Path(__file__).resolve().parents[3]
IR_DIR = ROOT / "ir" / "build" / "txt_to_ir_v1_all"
SCHEMA_DIR = ROOT / "ir" / "schemas" / "v1"

PROFILES = {
    "factions": factions_profile,
    "info_pages": info_pages_profile,
    "items": items_profile,
    "parties": parties_profile,
    "party_templates": party_templates_profile,
    "quests": quests_profile,
    "strings": strings_profile,
    "triggers": triggers_profile,
    "troops": troops_profile,
    "sounds": sounds_profile,
}
HAND_MODULES = frozenset(PROFILES)
_CODEC_SUPPORT_CACHE = {}


def _profile_accepts_codec(profile) -> bool:
    function = getattr(profile.parse_document, "__func__", profile.parse_document)
    if function not in _CODEC_SUPPORT_CACHE:
        _CODEC_SUPPORT_CACHE[function] = "codec" in inspect.signature(function).parameters
    return _CODEC_SUPPORT_CACHE[function]

for _module in (
    "animations", "dialogs", "game_menus", "map_icons", "meshes",
    "mission_templates", "particle_systems", "postfx_params", "presentations",
    "scene_props", "scenes", "scripts", "simple_triggers", "skills", "skins",
    "tableaus", "tracks",
):
    PROFILES[_module] = generic_profile.GenericProfile(_module)


def load_ir(module: str, ir_dir: Path | str | None = None) -> dict:
    base = Path(ir_dir) if ir_dir is not None else IR_DIR
    tirb_path = base / ("%s.tirb" % module)
    if tirb_path.is_file():
        from tirb.io import load_document
        return load_document(tirb_path)
    return json.loads((base / ("%s.ir.json" % module)).read_text(encoding="utf-8"))


def factions(module: str, ir_dir: Path | str | None = None):
    if module != "items":
        return {}, {}
    return items_profile.load_faction_map(Path(ir_dir) if ir_dir is not None else IR_DIR)


def emit_document(module: str, document: Mapping[str, Any], *, ir_dir=None) -> str:
    profile = PROFILES[module]
    base = Path(ir_dir) if ir_dir is not None else IR_DIR
    function = getattr(profile.emit_document, "__func__", profile.emit_document)
    parameters = inspect.signature(function).parameters
    kwargs: dict = {}
    if "codec" in parameters:
        kwargs["codec"] = operands_profile.OperandCodec(base)
    if module == "items":
        names, _index = factions(module, base)
        kwargs["faction_names"] = names
    return profile.emit_document(dict(document), **kwargs)


def parse_document(
    module: str,
    text: str,
    *,
    ir_dir=None,
    schema_dir=None,
) -> dict:
    profile = PROFILES[module]
    kwargs: dict = {
        "schema_dir": str(Path(schema_dir) if schema_dir is not None else SCHEMA_DIR)
    }
    if _profile_accepts_codec(profile):
        codec_ir_dir = Path(ir_dir) if ir_dir is not None else IR_DIR
        kwargs["codec"] = operands_profile.OperandCodec(codec_ir_dir)
    if module == "items":
        _names, index = factions(module, ir_dir)
        kwargs["faction_index"] = index
    return profile.parse_document(text, **kwargs)


__all__ = [
    "PROFILES", "HAND_MODULES", "IR_DIR", "SCHEMA_DIR", "ROOT",
    "load_ir", "factions", "emit_document", "parse_document",
]
