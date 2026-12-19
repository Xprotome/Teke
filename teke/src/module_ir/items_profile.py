# -*- coding: utf-8 -*-
"""Items semantic Profile v0.1.

This first vertical slice defines the canonical field projection and a readable
Teke emitter. It deliberately does not claim to decode Native bit masks or
lower trigger operation parameters; those require their own verified symbol
and operand profiles.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, Iterable, List, Mapping


PROFILE_ID = "items"
PROFILE_VERSION = "0.1.0"

# IR semantic field -> canonical Teke field. Keep this explicit: it is the
# contract used by both the emitter and the future semantic parser/lowerer.
FIELD_MAP = (
    ("name", "name"),
    ("mesh_variations", "meshes"),
    ("flags", "flag"),
    ("capabilities", "capabilities"),
    ("value", "value"),
    ("stats", "stats"),
    ("modifier_flags", "modifiers"),
    ("triggers", "triggers"),
    ("merchandise_factions", "merchandise_factions"),
)

# Native TXT/MS readers currently agree on these normalized stat keys.
STAT_FIELDS = (
    "weight", "abundance", "head_armor", "body_armor", "leg_armor",
    "difficulty", "hit_points", "speed_rating", "missile_speed",
    "weapon_length", "max_ammo", "thrust_damage", "swing_damage",
)


def _fail(path: str, message: str) -> ValueError:
    return ValueError("Items Profile: %s: %s" % (path, message))


def _number(value: Any, path: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail(path, "expected a number")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _fail(path, "non-finite number is not supported")
        return repr(value)
    return str(value)


def _string(value: Any, path: str) -> str:
    if not isinstance(value, str):
        raise _fail(path, "expected a string")
    return json.dumps(value, ensure_ascii=False)


def _symbol(value: Any, path: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise _fail(path, "expected a Teke resource symbol")
    return value


def _json_value(value: Any, path: str) -> str:
    """Temporary lossless literal for not-yet-profiled nested structures."""
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise _fail(path, "cannot encode opaque value: %s" % exc)


def normalize_record(record: Mapping[str, Any], *, origin: str = "ir") -> Dict[str, Any]:
    """Return the canonical Items semantic object from TXT/MS-origin IR.

    `ms_to_ir_v1_all` is the pre-normalized capture format (packed stats and
    tuple-like mesh rows). `ms_to_ir_v1_normalized` and TXT-origin IR already
    use the normalized object shape. This adapter accepts both explicitly.
    """
    if not isinstance(record, Mapping):
        raise _fail("record", "expected an object")
    semantic = record.get("semantic", record)
    if not isinstance(semantic, Mapping):
        raise _fail("record.semantic", "expected an object")
    ident = semantic.get("id", {})
    if not isinstance(ident, Mapping) or not isinstance(ident.get("name"), str):
        raise _fail("record.semantic.id", "missing resource name")

    out = dict(semantic)
    # Raw MS capture stores mesh rows as [mesh, flags]; normalized IR stores
    # them as {mesh, flags}. Do not silently coerce malformed rows.
    meshes = out.get("mesh_variations", [])
    if not isinstance(meshes, list):
        raise _fail("mesh_variations", "expected a list")
    normalized_meshes = []
    for i, mesh in enumerate(meshes):
        if isinstance(mesh, (list, tuple)) and len(mesh) == 2:
            mesh = {"mesh": mesh[0], "flags": mesh[1]}
        if not isinstance(mesh, Mapping) or not isinstance(mesh.get("mesh"), str):
            raise _fail("mesh_variations[%d]" % i, "expected {mesh, flags} or [mesh, flags]")
        normalized_meshes.append({"mesh": mesh["mesh"], "flags": mesh.get("flags", 0)})
    out["mesh_variations"] = normalized_meshes

    stats = out.get("stats")
    if isinstance(stats, int) and not isinstance(stats, bool):
        raise _fail("stats", "packed MS stats require ms_to_ir_v1 normalization before Teke emission")
    if not isinstance(stats, Mapping):
        raise _fail("stats", "expected normalized named fields")
    unknown_stats = set(stats) - set(STAT_FIELDS)
    if unknown_stats:
        raise _fail("stats", "unrecognized stat fields: %s" % ", ".join(sorted(unknown_stats)))
    out["stats"] = {key: stats[key] for key in STAT_FIELDS if key in stats}

    # Keep nullable source-reader fields distinct from empty lists. In the
    # canonical semantic surface, both are emitted as an explicit empty list
    # only when the field is absent; explicit null is rejected as ambiguous.
    for key in ("triggers", "merchandise_factions"):
        if key not in out:
            out[key] = []
        if not isinstance(out[key], list):
            raise _fail(key, "expected a list; normalize null to [] only when source semantics prove emptiness")
    for key in ("flags", "capabilities", "value", "modifier_flags"):
        if key not in out or isinstance(out[key], bool) or not isinstance(out[key], int):
            raise _fail(key, "expected an integer")
    if not isinstance(out.get("name"), str):
        raise _fail("name", "expected a string")
    return out


def _emit_stats(stats: Mapping[str, Any], indent: str) -> List[str]:
    lines = [indent + "stats:"]
    for key in STAT_FIELDS:
        if key in stats:
            lines.append(indent + "    %s = %s" % (key, _number(stats[key], "stats." + key)))
    return lines


def emit_record(record: Mapping[str, Any], *, indent: int = 1) -> List[str]:
    sem = normalize_record(record)
    pad = "    " * indent
    lines = [pad + _symbol(sem["id"]["name"], "id.name") + ":"]
    inner = pad + "    "
    lines.append(inner + "name = " + _string(sem["name"], "name"))

    lines.append(inner + "meshes:")
    for i, mesh in enumerate(sem["mesh_variations"]):
        name = mesh["mesh"]
        if not isinstance(name, str) or not name:
            raise _fail("mesh_variations[%d].mesh" % i, "expected a non-empty mesh name")
        flags = mesh.get("flags", 0)
        # Mesh names are asset identifiers, not necessarily Teke symbols;
        # quote names containing punctuation such as hyphens.
        rendered_name = name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else _string(name, "mesh_variations[%d].mesh" % i)
        lines.append(inner + "    [%s %s]" % (rendered_name, _number(flags, "mesh_variations[%d].flags" % i)))

    # Numeric masks are exact and reversible. Symbolic expansion is deliberately
    # deferred until category-specific Native constants have been audited.
    lines.append(inner + "flag = " + hex(sem["flags"]))
    lines.append(inner + "capabilities = " + hex(sem["capabilities"]))
    lines.append(inner + "value = " + str(sem["value"]))
    lines.extend(_emit_stats(sem["stats"], inner))
    lines.append(inner + "modifiers = " + hex(sem["modifier_flags"]))

    # These fields remain explicit JSON-compatible opaque literals in v0.1;
    # a later trigger/faction sub-profile will replace this fallback.
    if sem["triggers"]:
        lines.append(inner + "triggers = " + _json_value(sem["triggers"], "triggers"))
    if sem["merchandise_factions"]:
        lines.append(inner + "merchandise_factions = " + _json_value(sem["merchandise_factions"], "merchandise_factions"))
    return lines


def emit_document(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != "items":
        raise _fail("module_id", "expected 'items'")
    records = document.get("records")
    if not isinstance(records, list):
        raise _fail("records", "expected a list")
    lines = ["items:"]
    for record in records:
        lines.extend(emit_record(record))
    return "\n".join(lines) + "\n"
