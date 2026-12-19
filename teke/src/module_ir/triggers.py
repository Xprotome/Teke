# -*- coding: utf-8 -*-
"""Global triggers canonical Teke surface (Draft 0.3 §3.2).

Each record is a named trigger with three intervals and two operation blocks::

    triggers:
        trigger_0000:
            check_interval = 0.1
            delay_interval = 0.0
            rearm_interval = ti_once
            conditions:
                map_free 0
            consequences:
                tutorial_box 216172782113783828

* Empty blocks are written as ``conditions: []`` / ``consequences: []``.
* Interval values that match a Native ``ti_*`` constant are written as that
  symbol (``ti_once`` = 100000000.0, ``ti_on_init_item`` = -50.0, ...);
  otherwise the numeric value is kept.
* Operations use the Native opcode + raw operand form, matching Items: operand
  signatures and packed register references are not decoded in this layer.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import block_codec, constants, operands, operations

MODULE_ID = "triggers"

_INTERVAL_KEYS = (
    ("check_interval", "check_interval"),
    ("delay_interval", "delay"),
    ("rearm_interval", "rearm_interval"),
)
_ACCEPTED_INTERVAL_NAMES = {
    "check_interval": "check_interval",
    "delay": "delay_interval",
    "delay_interval": "delay_interval",
    "rearm_interval": "rearm_interval",
}
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class TriggersSurfaceError(ValueError):
    """Raised for invalid triggers Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> TriggersSurfaceError:
    return TriggersSurfaceError("triggers line %d: %s" % (line, message))


# --------------------------------------------------------------------------
# Native ti_* interval symbols
# --------------------------------------------------------------------------

def _interval_names() -> Dict[float, str]:
    names: Dict[float, str] = {}
    for name, value in sorted(constants.by_prefix("ti_", integer_only=False).items()):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            names.setdefault(float(value), name)
    # Prefer the canonical spellings when several names share one value.
    prefer = ("ti_once", "ti_on_init_item", "ti_on_weapon_attack", "ti_on_shield_hit")
    for name in prefer:
        value = constants.value_of(name)
        if isinstance(value, (int, float)):
            names[float(value)] = name
    return names


_INTERVAL_NAMES = _interval_names()
_INTERVAL_VALUES = {name: value for value, name in _INTERVAL_NAMES.items()}
# Every ti_* name is also a valid input spelling.
for _name, _value in constants.by_prefix("ti_", integer_only=False).items():
    if isinstance(_value, (int, float)) and not isinstance(_value, bool):
        _INTERVAL_VALUES.setdefault(_name, float(_value))


def _format_number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TriggersSurfaceError("expected a number, got %r" % (value,))
    return repr(float(value)) if isinstance(value, float) else str(value)


def _format_interval(value: Any) -> str:
    number = float(value)
    name = _INTERVAL_NAMES.get(number)
    return name if name else _format_number(number)


def _parse_interval(token: str, line: int) -> float:
    text = token.strip()
    if text in _INTERVAL_VALUES:
        return _INTERVAL_VALUES[text]
    try:
        return float(text)
    except ValueError as exc:
        raise _fail(line, "unknown trigger interval %r" % text) from exc


# --------------------------------------------------------------------------
# IR -> Teke
# --------------------------------------------------------------------------

def _emit_block(
    indent: str,
    name: str,
    ops: Sequence[Mapping[str, Any]],
    *,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
    block_index: int,
) -> List[str]:
    if not ops:
        return [indent + name + ": []"]
    lines = [indent + name + ":"]
    lines.extend(
        block_codec.render_operations(
            ops,
            codec,
            module=MODULE_ID,
            record=record_index,
            record_name=record_name,
            block=block_index,
            indent=indent + "    ",
        )
    )
    return lines


def emit_record(
    record: Mapping[str, Any],
    *,
    codec: operands.OperandCodec,
    record_index: int,
    record_name: str,
) -> List[str]:
    identity = record.get("identity") or {}
    semantic = record.get("semantic")
    if not isinstance(semantic, Mapping):
        raise TriggersSurfaceError("trigger record needs semantic")
    name = identity.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise TriggersSurfaceError("invalid trigger resource name %r" % (name,))

    lines = ["    %s:" % name]
    for field, ir_key in _INTERVAL_KEYS:
        value = semantic.get(ir_key)
        if value is None:
            raise TriggersSurfaceError("trigger %s is missing %s" % (name, ir_key))
        lines.append("        %s = %s" % (field, _format_interval(value)))
    lines.extend(
        _emit_block(
            "        ", "conditions", semantic.get("conditions") or [],
            codec=codec, record_index=record_index, record_name=record_name, block_index=0,
        )
    )
    lines.extend(
        _emit_block(
            "        ", "consequences", semantic.get("consequences") or [],
            codec=codec, record_index=record_index, record_name=record_name, block_index=1,
        )
    )
    return lines


def emit_document(document: Mapping[str, Any], *, codec: Optional[operands.OperandCodec] = None) -> str:
    if document.get("module_id") != MODULE_ID:
        raise TriggersSurfaceError("expected a triggers IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise TriggersSurfaceError("triggers IR document has no records list")
    if codec is None:
        codec = operands.OperandCodec()
    lines = ["triggers:"]
    for record_index, record in enumerate(records):
        identity = record.get("identity") or {}
        lines.extend(
            emit_record(
                record,
                codec=codec,
                record_index=record_index,
                record_name=identity.get("name") or "",
            )
        )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Teke -> IR
# --------------------------------------------------------------------------

def _parse_operations(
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


def _parse_block(
    lines: Sequence[Tuple[int, str, int]], index: int, end: int, field_indent: int, field_name: str, line: int,
    *, codec: operands.OperandCodec, record_index: int, record_name: str, block_index: int,
) -> Tuple[List[Dict[str, Any]], int]:
    """Parse one ``conditions:`` / ``consequences:`` block and return (ops, next index)."""
    text = lines[index][1]
    inline = text[len(field_name) + 1:].strip()
    index += 1
    if inline:
        if inline != "[]":
            raise _fail(line, "only an empty `[]` literal is allowed inline on %s:" % field_name)
        return [], index
    body_start = index
    while index < end and lines[index][0] > field_indent:
        index += 1
    return _parse_operations(
        lines, body_start, index, field_indent + 4,
        codec=codec, record_index=record_index, record_name=record_name, block_index=block_index,
    ), index


def parse_record(
    lines: Sequence[Tuple[int, str, int]], start: int, end: int, line: int,
    *, codec: operands.OperandCodec, record_index: int, record_name: str,
) -> Dict[str, Any]:
    index = start
    values: Dict[str, Any] = {}
    blocks: Dict[str, List[Dict[str, Any]]] = {}
    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "trigger field must be indented 8 spaces")
        if text.startswith("conditions:") or text.startswith("consequences:"):
            field = text.split(":", 1)[0].strip()
            if field in blocks:
                raise _fail(field_line, "duplicate block %r" % field)
            operations, index = _parse_block(
                lines, index, end, indent, field, field_line,
                codec=codec, record_index=record_index, record_name=record_name,
                block_index=0 if field == "conditions" else 1,
            )
            blocks[field] = operations
            continue
        key, separator, raw = text.partition("=")
        key = key.strip()
        if not separator:
            raise _fail(field_line, "expected `field = value`")
        canonical = _ACCEPTED_INTERVAL_NAMES.get(key)
        if canonical is None:
            raise _fail(field_line, "unknown trigger field %r" % key)
        if canonical in values:
            raise _fail(field_line, "duplicate trigger field %r" % key)
        values[canonical] = _parse_interval(raw, field_line)
        index += 1

    for required in ("check_interval", "delay_interval", "rearm_interval"):
        if required not in values:
            raise _fail(line, "trigger is missing `%s`" % required)
    return {
        "check_interval": values["check_interval"],
        "delay": values["delay_interval"],
        "rearm_interval": values["rearm_interval"],
        "conditions": blocks.get("conditions", []),
        "consequences": blocks.get("consequences", []),
    }


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise TriggersSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "triggers:":
        raise _fail(lines[0][2], "expected `triggers:` section at column 0")

    codec = codec or operands.OperandCodec()
    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, text_line, line_no = lines[index]
        if indent != 4 or not text_line.endswith(":"):
            raise _fail(line_no, "expected trigger name followed by ':'")
        name = text_line[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid trigger name %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        semantic = parse_record(
            lines, body_start, index, line_no, codec=codec, record_index=len(records),
            record_name=name,
        )
        records.append(
            {
                "identity": {
                    "domain": "native",
                    "namespace": MODULE_ID,
                    "name": name,
                    "build_index": len(records),
                },
                "semantic": semantic,
            }
        )

    if not records:
        raise TriggersSurfaceError("triggers section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/triggers.teke",
            "source_filename": "triggers.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-triggers-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Triggers Teke imports semantic fields only; Preservation is not reconstructed from source.",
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
            "notes": ["Created from canonical Triggers Teke; no MS/TXT source snapshot is implied."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document
