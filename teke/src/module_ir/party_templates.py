# -*- coding: utf-8 -*-
"""Party templates canonical Teke surface (Draft 0.3 §3.1.5).

    party_templates:
        pt_cattle_herd:
            name = "Cattle Herd"
            flag |= icon_cattle carries_goods(10)
            menu = 0
            faction = fac_neutral
            personality = merchant_personality
            members:
                [trp_cattle 80 120 0]
                []

* ``flags`` carries the map icon index, ``carries_goods`` bits and ``pf_*`` flags.
* ``members`` is a fixed list of six slots; empty slots are ``[]``.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import operands, party_common

MODULE_ID = "party_templates"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SLOTS = 6


class PartyTemplatesSurfaceError(ValueError):
    """Raised for invalid party_templates Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> PartyTemplatesSurfaceError:
    return PartyTemplatesSurfaceError("party_templates line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def emit_document(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise PartyTemplatesSurfaceError("expected a party_templates IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise PartyTemplatesSurfaceError("party_templates IR document has no records list")
    codec = codec or operands.OperandCodec()

    lines = ["party_templates:"]
    for record in records:
        identity = record.get("identity") or {}
        payload = (record.get("semantic") or {}).get("payload")
        if not isinstance(payload, Mapping):
            raise PartyTemplatesSurfaceError("party template record needs semantic.payload")
        name = identity.get("name")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise PartyTemplatesSurfaceError("invalid party template resource name %r" % (name,))
        lines.append("    %s:" % name)
        pad = "        "
        lines.append(pad + "name = " + _quote(str(payload.get("display_name_encoded", ""))))

        tokens, _notes = party_common.decode_flags(int(payload.get("flags") or 0), codec)
        lines.append(pad + "flag = 0" if not tokens else pad + "flag |= " + " ".join(tokens))
        lines.append(pad + "menu = %d" % int(payload.get("menu") or 0))

        faction = int(payload.get("faction_index") or 0)
        faction_name, note = codec.decode(faction | (party_common.FACTION_TAG << codec.bits))
        lines.append(pad + "faction = " + (faction_name if not note else str(faction)))
        lines.append(pad + "personality = " + party_common.decode_personality(int(payload.get("personality") or 0)))

        members = payload.get("members")
        if not isinstance(members, list) or len(members) != _SLOTS:
            raise PartyTemplatesSurfaceError("party template %s needs %d member slots" % (name, _SLOTS))
        last = max((i for i, m in enumerate(members) if int(m.get("troop_index", -1)) != -1), default=-1)
        if last < 0:
            lines.append(pad + "members = []")
            members = []
        else:
            members = members[: last + 1]
            lines.append(pad + "members:")
        for member in members:
            troop = int(member.get("troop_index", -1))
            if troop == -1:
                lines.append(pad + "    []")
                continue
            troop_name, troop_note = codec.decode(troop | (5 << codec.bits))
            if troop_note:
                raise PartyTemplatesSurfaceError("party template %s troop #%d cannot be resolved" % (name, troop))
            lines.append(
                pad
                + "    [%s %d %d %d]"
                % (
                    troop_name,
                    int(member.get("number") or 0),
                    int(member.get("flags") or 0),
                    int(member.get("upgrade_troop_index") if member.get("upgrade_troop_index") is not None else 0),
                )
            )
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
    members: List[Dict[str, Any]] = []
    index = start
    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "party template field must be indented 8 spaces")
        if text == "members:":
            index += 1
            while index < end and lines[index][0] > indent:
                mindent, mtext, mline = lines[index]
                if mindent != 12:
                    raise _fail(mline, "member slot must be indented 12 spaces")
                body = mtext.strip()
                if not (body.startswith("[") and body.endswith("]")):
                    raise _fail(mline, "member slot must use [...]")
                parts = body[1:-1].split()
                if not parts:
                    members.append({"troop_index": -1, "number": 0, "flags": 0, "upgrade_troop_index": -1})
                elif len(parts) == 4:
                    try:
                        members.append(
                            {
                                "troop_index": party_common.encode_ref(parts[0], codec),
                                "number": int(parts[1]),
                                "flags": int(parts[2]),
                                "upgrade_troop_index": int(parts[3]),
                            }
                        )
                    except ValueError as exc:
                        raise _fail(mline, "invalid member slot: %s" % exc) from exc
                else:
                    raise _fail(mline, "member slot needs 4 values or []")
                index += 1
            if len(members) > _SLOTS:
                raise _fail(line, "too many member slots")
            while len(members) < _SLOTS:
                members.append({"troop_index": -1, "number": 0, "flags": 0, "upgrade_troop_index": -1})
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
            raise _fail(field_line, "duplicate field %r" % key)
        if key == "name":
            fields[key] = json.loads(raw)
        elif key == "flag":
            fields[key] = party_common.encode_flags([raw], codec)
        elif key == "menu":
            fields[key] = int(raw)
        elif key == "faction":
            fields[key] = party_common.encode_ref(raw, codec)
        elif key == "personality":
            fields[key] = party_common.encode_personality(raw)
        elif key == "members":
            if raw != "[]":
                raise _fail(field_line, "members must be `[]` or a block")
            members = []
        else:
            raise _fail(field_line, "unknown party template field %r" % key)
        index += 1

    while len(members) < _SLOTS:
        members.append({"troop_index": -1, "number": 0, "flags": 0, "upgrade_troop_index": -1})
    if "name" not in fields:
        raise _fail(line, "party template %s is missing `name`" % name)
    return {
        "identity": {
            "domain": "native",
            "namespace": MODULE_ID,
            "name": name,
            "build_index": position,
        },
        "semantic": {
            "payload": {
                "display_name_encoded": fields["name"],
                "flags": fields.get("flag", 0),
                "menu": fields.get("menu", 0),
                "faction_index": fields.get("faction", 0),
                "personality": fields.get("personality", 0),
                "members": members,
            }
        },
    }


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise PartyTemplatesSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "party_templates:":
        raise _fail(lines[0][2], "expected `party_templates:` section at column 0")
    codec = codec or operands.OperandCodec()

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected party template resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid party template resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(_parse_record(lines, body_start, index, name, line_no, len(records), codec))

    if not records:
        raise PartyTemplatesSurfaceError("party_templates section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/party_templates.teke",
            "source_filename": "party_templates.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-party_templates-0.1",
            "sidecar_files": [],
            "diagnostics": ["Party templates Teke imports semantic fields only."],
        },
    }
    for position, record in enumerate(records):
        record["preservation"] = {
            "source_record": None,
            "source_line": None,
            "source_record_index": position,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": ["Created from canonical Party Templates Teke."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document
