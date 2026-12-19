# -*- coding: utf-8 -*-
"""Parties canonical Teke surface (Draft 0.3 §3.1.4).

    parties:
        p_main_party:
            name = "Main_Party"
            flag |= pf_limit_members
            menu = 0
            party_template = pt_none
            faction = fac_player_faction
            personality = soldier_personality
            ai_behavior = ai_bhvr_hold
            ai_target = p_main_party
            position = [17.0 52.5]
            stacks:
                [trp_player 1 0]
            direction = 0.0

References (`party_template`, `faction`, `ai_target`) are emitted as source
symbols resolved from the target module's `build_index`; the IR projection keeps
the build index as the identity and the symbol as the name.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import operands, party_common

MODULE_ID = "parties"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class PartiesSurfaceError(ValueError):
    """Raised for invalid parties Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> PartiesSurfaceError:
    return PartiesSurfaceError("parties line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def emit_document(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise PartiesSurfaceError("expected a parties IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise PartiesSurfaceError("parties IR document has no records list")
    codec = codec or operands.OperandCodec()

    lines = ["parties:"]
    for record in records:
        semantic = record.get("semantic")
        if not isinstance(semantic, Mapping):
            raise PartiesSurfaceError("party record needs semantic")
        ident = semantic.get("id") or {}
        name = ident.get("name")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise PartiesSurfaceError("invalid party resource name %r" % (name,))
        lines.append("    %s:" % name)
        pad = "        "
        lines.append(pad + "name = " + _quote(str(semantic.get("name", ""))))

        tokens, _notes = party_common.decode_flags(int(semantic.get("flags") or 0), codec)
        lines.append(pad + "flag = 0" if not tokens else pad + "flag |= " + " ".join(tokens))
        lines.append(pad + "menu = %d" % int(semantic.get("menu") or 0))

        for key, tag, namespace in (
            ("party_template", party_common.PARTY_TEMPLATE_TAG, "party_templates"),
            ("faction", party_common.FACTION_TAG, "factions"),
            ("ai_target", party_common.PARTY_TAG, "parties"),
        ):
            ref = semantic.get(key) or {}
            index = int(ref.get("build_index") or 0)
            display, note = codec.decode(index | (tag << codec.bits))
            lines.append(pad + key + " = " + (display if not note else str(index)))

        lines.append(pad + "personality = " + party_common.decode_personality(int(semantic.get("personality") or 0)))
        lines.append(pad + "ai_behavior = " + party_common.decode_ai_behavior(int(semantic.get("ai_behavior") or 0)))

        position = semantic.get("position")
        if not isinstance(position, list) or len(position) != 2:
            raise PartiesSurfaceError("party %s position must contain x/y" % name)
        lines.append(pad + "position = [%s %s]" % (party_common.format_float(position[0]), party_common.format_float(position[1])))

        stacks = semantic.get("stacks") or []
        if stacks:
            lines.append(pad + "stacks:")
            for stack in stacks:
                troop = int(stack.get("troop_index", -1))
                troop_name, note = codec.decode(troop | (5 << codec.bits))
                if note:
                    raise PartiesSurfaceError("party %s stack troop #%d cannot be resolved" % (name, troop))
                lines.append(pad + "    [%s %d %d]" % (troop_name, int(stack.get("number") or 0), int(stack.get("flags") or 0)))

        lines.append(pad + "direction = " + party_common.format_float(semantic.get("direction") or 0.0))
    return "\n".join(lines) + "\n"


def _parse_record(
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    name: str,
    line: int,
    position: int,
    codec: operands.OperandCodec,
) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    stacks: List[Dict[str, Any]] = []
    index = start
    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "party field must be indented 8 spaces")
        if text == "stacks:":
            index += 1
            while index < end and lines[index][0] > indent:
                sindent, stext, sline = lines[index]
                if sindent != 12:
                    raise _fail(sline, "stack record must be indented 12 spaces")
                body = stext.strip()
                if not (body.startswith("[") and body.endswith("]")):
                    raise _fail(sline, "stack record must use [...]")
                parts = body[1:-1].split()
                if len(parts) != 3:
                    raise _fail(sline, "stack record needs troop, number and flags")
                stacks.append(
                    {
                        "troop_index": party_common.encode_ref(parts[0], codec),
                        "number": int(parts[1]),
                        "reserved": 0,
                        "flags": int(parts[2]),
                    }
                )
                index += 1
            continue

        if " |= " in text:
            key, raw = text.split(" |= ", 1)
            key = key.strip()
            if key != "flag" or key in fields:
                raise _fail(field_line, "unexpected `|=` field %r" % key)
            fields[key] = party_common.encode_flags(raw.split(), codec)
            index += 1
            continue

        key, separator, raw = text.partition("=")
        key, raw = key.strip(), raw.strip()
        if not separator:
            raise _fail(field_line, "expected `field = value`")
        if key in fields:
            raise _fail(field_line, "duplicate party field %r" % key)
        if key == "name":
            fields[key] = json.loads(raw)
        elif key == "flag":
            fields[key] = party_common.encode_flags([raw], codec)
        elif key == "menu":
            fields[key] = int(raw)
        elif key in ("party_template", "faction", "ai_target"):
            fields[key] = party_common.encode_ref(raw, codec)
        elif key == "personality":
            fields[key] = party_common.encode_personality(raw)
        elif key == "ai_behavior":
            fields[key] = party_common.encode_ai_behavior(raw)
        elif key == "direction":
            body = raw.strip()
            if body.startswith("["):
                parts = body[1:-1].split()
                value = float(parts[0])
                unit = parts[1].lower() if len(parts) > 1 else "rad"
                if unit == "deg":
                    value = math.radians(value)
                fields[key] = value
            else:
                fields[key] = float(body)
        elif key == "position":
            body = raw.strip()
            if not (body.startswith("[") and body.endswith("]")):
                raise _fail(field_line, "position must use [x y]")
            parts = body[1:-1].split()
            if len(parts) != 2:
                raise _fail(field_line, "position needs x and y")
            fields[key] = [float(parts[0]), float(parts[1])]
        else:
            raise _fail(field_line, "unknown party field %r" % key)
        index += 1

    if "name" not in fields:
        raise _fail(line, "party %s is missing `name`" % name)
    return {
        "semantic": {
            "id": {"domain": "native", "namespace": MODULE_ID, "name": name, "build_index": position},
            "name": fields["name"],
            "flags": fields.get("flag", 0),
            "menu": fields.get("menu", 0),
            "party_template": party_common.decode_ref(fields.get("party_template", 0), party_common.PARTY_TEMPLATE_TAG, codec, "party_templates"),
            "faction": party_common.decode_ref(fields.get("faction", 0), party_common.FACTION_TAG, codec, "factions"),
            "personality": fields.get("personality", 0),
            "ai_behavior": fields.get("ai_behavior", 0),
            "ai_target": party_common.decode_ref(fields.get("ai_target", 0), party_common.PARTY_TAG, codec, "parties"),
            "position": fields.get("position", [0.0, 0.0]),
            "stacks": stacks,
            "direction": fields.get("direction", 0.0),
        }
    }


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise PartiesSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "parties:":
        raise _fail(lines[0][2], "expected `parties:` section at column 0")
    codec = codec or operands.OperandCodec()

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected party resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid party resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(_parse_record(lines, body_start, index, name, line_no, len(records), codec))

    if not records:
        raise PartiesSurfaceError("parties section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/parties.teke",
            "source_filename": "parties.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-parties-0.1",
            "sidecar_files": [],
            "diagnostics": ["Parties Teke imports semantic fields only."],
        },
    }
    for position, record in enumerate(records):
        record["preservation"] = {
            "source_record": None,
            "source_line": None,
            "source_record_index": position,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": ["Created from canonical Parties Teke."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document
