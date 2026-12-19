# -*- coding: utf-8 -*-
"""Items canonical Teke surface (Draft 0.3 §3.1 / §5).

This module is the Items *module adapter*: it turns Canonical IR v1 into the
module's human-readable Teke form and back.  It deliberately reuses the
language layer for line normalisation (``lang.parse.Parser``) and only owns the
Items field grammar, symbol domains and IR projection.

Surface (canonical output)::

    items:
        itm_iron_sword:
            name = "Iron Sword"
            meshes:
                [iron_sword 0]
            flag |= itp_type_one_handed_wpn itp_primary
            capabilities |= itc_parry_onehanded
            value = 350
            stats:
                weight = 1.5
                abundance = 100
                ...
            modifiers |= imodbits_sword
            triggers:
                interval = -50.0
                operations:
                    store_trigger_param_1 1224979098644774912
            merchandise_factions:
                fac_merchants

`flag = 0` / `capabilities = 0` / `modifiers = 0` are the canonical spellings
for empty domains.  Unknown bits are emitted as ``0x...`` residual tokens and
are OR-ed back on parse, so no integer is lost.
"""
from __future__ import annotations

import json
import re
import shlex
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .items_profile import STAT_FIELDS, normalize_record
from . import block_codec, operations, operands, symbols

try:
    from lang.parse import Parser
    from lang.tokens import TekeSyntaxError
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser
    from ..lang.tokens import TekeSyntaxError

MODULE_ID = "items"

FIELD_ORDER = (
    "name",
    "meshes",
    "flag",
    "capabilities",
    "value",
    "stats",
    "modifiers",
    "triggers",
    "merchandise_factions",
)

_SCALAR_OPS = ("=", "|=")
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ItemsSurfaceError(ValueError):
    """Raised for invalid Items Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> ItemsSurfaceError:
    return ItemsSurfaceError("items line %d: %s" % (line, message))


# --------------------------------------------------------------------------
# IR -> Teke
# --------------------------------------------------------------------------

def _number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ItemsSurfaceError("expected a number, got %r" % (value,))
    return repr(value) if isinstance(value, float) else str(value)


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _emit_flag_domain(indent: str, field: str, tokens: Sequence[str]) -> List[str]:
    if not tokens:
        return [indent + "%s = 0" % field]
    return [indent + "%s |= %s" % (field, " ".join(tokens))]


DAMAGE_TYPES = {0: "cut", 1: "pierce", 2: "blunt"}
_DAMAGE_TYPES_REVERSE = {name: value for value, name in DAMAGE_TYPES.items()}


def _emit_stats(indent: str, stats: Mapping[str, Any]) -> List[str]:
    lines = [indent + "stats:"]
    for key in STAT_FIELDS:
        if key not in stats:
            continue
        value = stats[key]
        if key in ("thrust_damage", "swing_damage") and isinstance(value, int):
            damage = value & 0xFF
            damage_type = (value >> 8) & 0xFF
            lines.append(indent + "    %s = %d" % (key, damage))
            if damage_type:
                lines.append(
                    indent
                    + "    %s_type = %s"
                    % (key, DAMAGE_TYPES.get(damage_type, str(damage_type)))
                )
        else:
            lines.append(indent + "    %s = %s" % (key, _number(value)))
    return lines


def _emit_trigger_block(
    indent: str,
    trigger: Mapping[str, Any],
    *,
    wrapped: bool,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
    block_index: int,
) -> List[str]:
    lines: List[str] = []
    if wrapped:
        lines.append(indent + "trigger:")
        indent = indent + "    "
    lines.append(indent + "interval = %s" % _number(trigger.get("interval")))
    lines.append(indent + "operations:")
    lines.extend(
        block_codec.render_operations(
            trigger.get("operations") or [],
            codec,
            module=MODULE_ID,
            record=record_index,
            record_name=record_name,
            block=block_index,
            indent=indent + "    ",
        )
    )
    return lines


def _emit_record(
    record: Mapping[str, Any],
    faction_names: Mapping[int, str],
    codec: operands.OperandCodec,
    record_index: int,
) -> List[str]:
    semantic = normalize_record(record)
    name = semantic["id"]["name"]
    if not isinstance(name, str) or not name:
        raise ItemsSurfaceError("invalid item resource name %r" % (name,))

    key = name if _NAME_RE.match(name) else _quote(name)
    lines = ["    %s:" % key]
    pad = "        "
    lines.append(pad + "name = " + _quote(semantic["name"]))

    lines.append(pad + "meshes:")
    for mesh in semantic["mesh_variations"]:
        mesh_name = mesh["mesh"]
        rendered = mesh_name if _NAME_RE.match(mesh_name) else _quote(mesh_name)
        mesh_flags = symbols.encode_mesh_flags(int(mesh.get("flags") or 0))
        # Nested positional list: the flag part is delimited with |...|
        # (Draft 0.3: `[mesh |flag_a flag_b|]`), so the mesh name can never be
        # confused with a flag token.
        suffix = (" |%s|" % " ".join(mesh_flags)) if mesh_flags else " 0"
        lines.append(pad + "    [%s%s]" % (rendered, suffix))

    lines.extend(_emit_flag_domain(pad, "flag", symbols.encode_item_flags(semantic["flags"])))
    lines.extend(
        _emit_flag_domain(pad, "capabilities", symbols.encode_item_capabilities(semantic["capabilities"]))
    )
    lines.append(pad + "value = " + _number(semantic["value"]))
    lines.extend(_emit_stats(pad, semantic["stats"]))
    lines.extend(
        _emit_flag_domain(pad, "modifiers", symbols.encode_item_modifiers(semantic["modifier_flags"]))
    )

    triggers = semantic["triggers"]
    if triggers:
        lines.append(pad + "triggers:")
        wrapped = len(triggers) > 1
        for block_index, trigger in enumerate(triggers):
            lines.extend(
                _emit_trigger_block(
                    pad + "    ",
                    trigger,
                    wrapped=wrapped,
                    codec=codec,
                    record_index=record_index,
                    record_name=name,
                    block_index=block_index,
                )
            )

    factions = semantic["merchandise_factions"]
    if factions:
        lines.append(pad + "merchandise_factions:")
        for entry in factions:
            if isinstance(entry, int) and not isinstance(entry, bool):
                lines.append(pad + "    " + (faction_names.get(entry) or str(entry)))
            elif isinstance(entry, str):
                lines.append(pad + "    " + entry)
            else:
                raise ItemsSurfaceError("unsupported merchandise faction entry %r" % (entry,))
    return lines


def emit_document(
    document: Mapping[str, Any],
    *,
    faction_names: Optional[Mapping[int, str]] = None,
    faction_index: Optional[Mapping[str, int]] = None,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise ItemsSurfaceError("expected an items IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise ItemsSurfaceError("items IR document has no records list")
    names = dict(faction_names or {})
    if faction_index:
        names.update({index: name for name, index in faction_index.items()})
    if codec is None:
        codec = operands.OperandCodec()
    lines = ["items:"]
    for record_index, record in enumerate(records):
        lines.extend(_emit_record(record, names, codec, record_index))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Teke -> IR
# --------------------------------------------------------------------------

def _lines(text: str) -> List[Tuple[int, str, int]]:
    return Parser(text).lines


def _read_string(value: str, line: int) -> str:
    value = value.strip()
    if not (len(value) >= 2 and value[0] == '"' and value[-1] == '"'):
        raise _fail(line, "expected a double-quoted string, got %r" % value)
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise _fail(line, "invalid string literal: %s" % exc) from exc


def _read_int(value: str, line: int) -> int:
    text = value.strip()
    try:
        if re.match(r"^[-+]?0[xX][0-9a-fA-F]+$", text):
            return int(text, 16)
        return int(text, 10)
    except ValueError as exc:
        raise _fail(line, "expected an integer, got %r" % text) from exc


def _read_number(value: str, line: int) -> Any:
    text = value.strip()
    try:
        if re.match(r"^[-+]?0[xX][0-9a-fA-F]+$", text):
            return int(text, 16)
        if re.match(r"^[-+]?[0-9]+$", text):
            return int(text, 10)
        return float(text)
    except ValueError as exc:
        raise _fail(line, "expected a number, got %r" % text) from exc


def _tokens(value: str) -> List[str]:
    try:
        return shlex.split(value, posix=True)
    except ValueError as exc:
        raise ItemsSurfaceError("invalid token list %r: %s" % (value, exc)) from exc


def _split_field(text: str, line: int) -> Tuple[str, str, str]:
    for op in _SCALAR_OPS:
        marker = " " + op + " "
        if marker in text:
            key, value = text.split(marker, 1)
            return key.strip(), op, value.strip()
        if text.startswith(op + " "):
            raise _fail(line, "field is missing a name")
    raise _fail(line, "expected `field = value` or `field |= symbols`")


def _parse_trigger_ops(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    indent: int,
    *,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
    block_index: int,
) -> List[Dict[str, Any]]:
    try:
        return block_codec.parse_operations(
            lines,
            start,
            end,
            indent,
            codec=codec,
            module=MODULE_ID,
            record=record_index,
            record_name=record_name,
            block=block_index,
        )
    except block_codec.BlockSurfaceError as exc:
        raise _fail(lines[start][2] if start < end else 0, str(exc)) from exc


def _parse_triggers(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    line: int,
    *,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
) -> List[Dict[str, Any]]:
    """Parse the triggers block body ``lines[start:end]``."""
    triggers: List[Dict[str, Any]] = []
    index = start
    if index < end and lines[index][1] == "trigger:":
        while index < end:
            findent, text, fline = lines[index]
            if text != "trigger:":
                raise _fail(fline, "expected `trigger:` block")
            block_indent = findent + 4
            index += 1
            body_start = index
            while index < end and lines[index][0] >= block_indent:
                index += 1
            triggers.append(
                _parse_single_trigger(
                    lines, body_start, index, block_indent, fline,
                    codec=codec, record_index=record_index, record_name=record_name,
                    block_index=len(triggers),
                )
            )
        return triggers

    triggers.append(
        _parse_single_trigger(
            lines, start, end, lines[start][0] if start < end else 0, line,
            codec=codec, record_index=record_index, record_name=record_name, block_index=0,
        )
    )
    return triggers


def _parse_single_trigger(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    indent: int,
    line: int,
    *,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
    block_index: int,
) -> Dict[str, Any]:
    index = start
    interval: Optional[Any] = None
    operations: Optional[List[Dict[str, Any]]] = None
    while index < end:
        findent, text, fline = lines[index]
        if findent != indent:
            raise _fail(fline, "trigger field must be indented %d spaces" % indent)
        if text.startswith("interval"):
            key, op, value = _split_field(text, fline)
            if op != "=":
                raise _fail(fline, "interval must use `=`")
            interval = _read_number(value, fline)
            index += 1
            continue
        if text == "operations:":
            index += 1
            body_start = index
            while index < end and lines[index][0] > findent:
                index += 1
            operations = _parse_trigger_ops(
                lines, body_start, index, findent + 4,
                codec=codec, record_index=record_index, record_name=record_name,
                block_index=block_index,
            )
            continue
        raise _fail(fline, "unknown trigger field %r" % text)
    if interval is None:
        raise _fail(line, "trigger is missing `interval`")
    if operations is None:
        raise _fail(line, "trigger is missing `operations:`")
    return {"interval": float(interval), "operations": operations}


def _parse_record(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    name: str,
    line: int,
    faction_index: Mapping[str, int],
    position: int,
    codec: operands.OperandCodec,
) -> Dict[str, Any]:
    index = start
    fields: Dict[str, Any] = {}
    while index < end:
        findent, text, fline = lines[index]
        if findent != 8:
            raise _fail(fline, "record field must be indented 8 spaces")
        if text == "meshes:":
            index += 1
            meshes = []
            while index < end and lines[index][0] > findent:
                mendent, mtext, mline = lines[index]
                if mendent != 12:
                    raise _fail(mline, "mesh line must be indented 12 spaces")
                body = mtext.strip()
                if not (body.startswith("[") and body.endswith("]")):
                    raise _fail(mline, "mesh line must look like [mesh |flags|]")
                inner = body[1:-1]
                if "|" in inner:
                    before, _, rest = inner.partition("|")
                    rest = rest.rstrip()
                    if not rest.endswith("|"):
                        raise _fail(mline, "mesh flag set must be closed with |")
                    mesh_tokens = _tokens(before)
                    if len(mesh_tokens) != 1:
                        raise _fail(mline, "mesh line needs exactly one mesh name before |flags|")
                    try:
                        flags = symbols.decode_mesh_flags(_tokens(rest[:-1])) if rest[:-1].strip() else 0
                    except (ValueError, KeyError) as exc:
                        raise _fail(mline, "invalid mesh flags: %s" % exc) from exc
                else:
                    parts = _tokens(inner)
                    if not parts:
                        raise _fail(mline, "mesh line needs a mesh name")
                    try:
                        flags = symbols.decode_mesh_flags(parts[1:]) if len(parts) > 1 else 0
                    except (ValueError, KeyError) as exc:
                        raise _fail(mline, "invalid mesh flags: %s" % exc) from exc
                mesh_tokens = mesh_tokens if "|" in inner else parts
                meshes.append({"mesh": mesh_tokens[0], "flags": flags})
                index += 1
            fields["meshes"] = meshes
            continue
        if text == "stats:":
            index += 1
            stats: Dict[str, Any] = {}
            while index < end and lines[index][0] > findent:
                sindent, stext, sline = lines[index]
                if sindent != 12:
                    raise _fail(sline, "stat line must be indented 12 spaces")
                key, op, value = _split_field(stext, sline)
                if op != "=":
                    raise _fail(sline, "stats use `=`")
                if key not in STAT_FIELDS and key not in (
                    "thrust_damage_type", "swing_damage_type",
                ):
                    raise _fail(sline, "unknown stat field %r" % key)
                if key in stats:
                    raise _fail(sline, "duplicate stat field %r" % key)
                if key.endswith("_damage_type"):
                    raw_type = value.strip()
                    if raw_type in _DAMAGE_TYPES_REVERSE:
                        stats[key] = _DAMAGE_TYPES_REVERSE[raw_type]
                    else:
                        stats[key] = int(raw_type)
                else:
                    stats[key] = _read_number(value, sline)
                index += 1
            for damage_key in ("thrust_damage", "swing_damage"):
                type_key = damage_key + "_type"
                if type_key in stats:
                    damage_type = stats.pop(type_key)
                    stats[damage_key] = (stats.get(damage_key) or 0) | (damage_type << 8)
            fields["stats"] = stats
            continue
        if text == "triggers:":
            index += 1
            body_start = index
            while index < end and lines[index][0] > findent:
                index += 1
            fields["triggers"] = _parse_triggers(
                lines, body_start, index, fline, codec=codec, record_index=position,
                record_name=name,
            )
            continue
        if text == "merchandise_factions:":
            index += 1
            entries: List[Any] = []
            while index < end and lines[index][0] > findent:
                fidents, ftext, fline2 = lines[index]
                if fidents != 12:
                    raise _fail(fline2, "merchandise faction line must be indented 12 spaces")
                for token in _tokens(ftext):
                    if re.match(r"^[0-9]+$", token):
                        entries.append(int(token))
                    elif token in faction_index:
                        entries.append(faction_index[token])
                    else:
                        raise _fail(fline2, "unknown merchandise faction %r" % token)
                index += 1
            fields["merchandise_factions"] = entries
            continue

        key, op, value = _split_field(text, fline)
        if key in fields:
            raise _fail(fline, "duplicate record field %r" % key)
        if key == "name":
            if op != "=":
                raise _fail(fline, "name uses `=`")
            fields["name"] = _read_string(value, fline)
        elif key in ("flag", "capabilities", "modifiers"):
            fields[key] = (op, value, fline)
        elif key == "value":
            if op != "=":
                raise _fail(fline, "value uses `=`")
            fields["value"] = _read_int(value, fline)
        else:
            raise _fail(fline, "unknown item field %r" % key)
        index += 1

    if "name" not in fields:
        raise _fail(line, "item %s is missing `name`" % name)
    if "value" not in fields:
        raise _fail(line, "item %s is missing `value`" % name)
    if "stats" not in fields:
        raise _fail(line, "item %s is missing `stats:`" % name)

    flag_op, flag_value, flag_line = fields.get("flag", ("=", "0", line))
    cap_op, cap_value, cap_line = fields.get("capabilities", ("=", "0", line))
    mod_op, mod_value, mod_line = fields.get("modifiers", ("=", "0", line))

    def _domain(op: str, value: str, decode, fline: int, field: str) -> int:
        if op == "=":
            return _read_int(value, fline)
        return decode(_tokens(value))

    stats = fields["stats"]
    normalized_stats: Dict[str, Any] = {}
    for key in STAT_FIELDS:
        if key in stats:
            normalized_stats[key] = stats[key]
        else:
            normalized_stats[key] = 0.0 if key == "weight" else 0

    semantic = {
        "id": {
            "domain": "native",
            "namespace": MODULE_ID,
            "name": name,
            "build_index": position,
        },
        "name": fields["name"],
        "mesh_variations": fields.get("meshes", []),
        "flags": _domain(flag_op, flag_value, symbols.decode_item_flags, flag_line, "flag"),
        "capabilities": _domain(cap_op, cap_value, symbols.decode_item_capabilities, cap_line, "capabilities"),
        "value": fields["value"],
        "stats": normalized_stats,
        "modifier_flags": _domain(mod_op, mod_value, symbols.decode_item_modifiers, mod_line, "modifiers"),
        "triggers": fields.get("triggers", []),
        "merchandise_factions": fields.get("merchandise_factions", []),
    }
    return {"semantic": semantic}


def parse_document(
    text: str,
    *,
    faction_index: Optional[Mapping[str, int]] = None,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
) -> Dict[str, Any]:
    """Parse canonical Items Teke into a Canonical IR v1 document."""
    lines = _lines(text)
    if not lines:
        raise ItemsSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "items:":
        raise _fail(lines[0][2], "expected `items:` section at column 0")

    codec = codec or operands.OperandCodec()
    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, text_line, line_no = lines[index]
        key_text = text_line[:-1].strip() if text_line.endswith(":") else text_line
        bare_key = not key_text.startswith('"')
        if indent != 4 or not text_line.endswith(":") or (bare_key and "=" in text_line):
            raise _fail(line_no, "expected item resource ID followed by ':'")
        name = key_text
        if not bare_key:
            try:
                name = json.loads(key_text)
            except json.JSONDecodeError as exc:
                raise _fail(line_no, "invalid quoted item resource ID: %s" % exc) from exc
        if not isinstance(name, str) or not name:
            raise _fail(line_no, "invalid item resource ID %r" % name)
        if bare_key and not _NAME_RE.match(name):
            raise _fail(line_no, "invalid item resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(
            _parse_record(
                lines, body_start, index, name, line_no, faction_index or {},
                len(records), codec=codec,
            )
        )

    if not records:
        raise ItemsSurfaceError("items section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/items.teke",
            "source_filename": "items.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-items-0.2",
            "sidecar_files": [],
            "diagnostics": [
                "Items Teke imports semantic fields only; Preservation is not reconstructed from source.",
                "Build binding (resource index) is intentionally not part of the Teke surface.",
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
            "notes": ["Created from canonical Items Teke; no MS/TXT source snapshot is implied."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover - package-relative import
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document


# --------------------------------------------------------------------------
# faction resolution helper
# --------------------------------------------------------------------------

def load_faction_map(ir_dir) -> Tuple[Dict[int, str], Dict[str, int]]:
    """Return (index -> name, name -> index) from a factions IR document."""
    from pathlib import Path

    base = Path(ir_dir)
    tirb_path = base / "factions.tirb"
    json_path = base / "factions.ir.json"
    if tirb_path.is_file():
        from tirb.io import load_document
        document = load_document(tirb_path)
    elif json_path.is_file():
        document = json.loads(json_path.read_text(encoding="utf-8"))
    else:
        return {}, {}
    names: Dict[int, str] = {}
    indexes: Dict[str, int] = {}
    for record in document.get("records", []):
        identity = record.get("identity") or {}
        name = identity.get("name")
        index = identity.get("build_index")
        if isinstance(name, str) and isinstance(index, int):
            names[index] = name
            indexes[name] = index
    return names, indexes
