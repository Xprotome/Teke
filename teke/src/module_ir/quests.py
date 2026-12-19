# -*- coding: utf-8 -*-
"""Quests canonical Teke surface (Draft 0.3 §3.1).

    quests:
        qst_deliver_message:
            name = "Deliver_Message_to_{s13}"
            flag |= qf_random_quest
            description = "{!}{s9}_asked_you..."

Quest flags use ``qf_*`` constants; ``0`` is written as ``flag = 0``.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import constants

MODULE_ID = "quests"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_QF = constants.by_prefix("qf_")


class QuestsSurfaceError(ValueError):
    """Raised for invalid quests Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> QuestsSurfaceError:
    return QuestsSurfaceError("quests line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def encode_flags(value: int) -> List[str]:
    tokens: List[str] = []
    remaining = value
    for name, bits in sorted(_QF.items()):
        if bits and (remaining & bits) == bits:
            tokens.append(name)
            remaining &= ~bits
    if remaining:
        tokens.append("0x%x" % remaining)
    return tokens


def decode_flags(tokens: Sequence[str]) -> int:
    total = 0
    for token in tokens:
        if token.lower().startswith("0x"):
            total |= int(token, 16)
        elif token.isdigit():
            total |= int(token, 10)
        elif token in _QF:
            total |= _QF[token]
        else:
            raise QuestsSurfaceError("unknown quest flag %r" % token)
    return total


def emit_document(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != MODULE_ID:
        raise QuestsSurfaceError("expected a quests IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise QuestsSurfaceError("quests IR document has no records list")
    lines = ["quests:"]
    for record in records:
        identity = record.get("identity") or {}
        payload = (record.get("semantic") or {}).get("payload")
        if not isinstance(payload, Mapping):
            raise QuestsSurfaceError("quest record needs semantic.payload")
        name = identity.get("name")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise QuestsSurfaceError("invalid quest resource name %r" % (name,))
        flags = encode_flags(int(payload.get("flags") or 0))
        lines.append("    %s:" % name)
        lines.append("        name = " + _quote(str(payload.get("display_name_encoded", ""))))
        lines.append("        flag = 0" if not flags else "        flag |= " + " ".join(flags))
        lines.append("        description = " + _quote(str(payload.get("description_encoded", ""))))
    return "\n".join(lines) + "\n"


def parse_document(text: str, *, schema_dir: Optional[str] = None) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise QuestsSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "quests:":
        raise _fail(lines[0][2], "expected `quests:` section at column 0")

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected quest resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid quest resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(_parse_record(lines, body_start, index, name, line_no, len(records)))

    if not records:
        raise QuestsSurfaceError("quests section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/quests.teke",
            "source_filename": "quests.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-quests-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Quests Teke imports semantic fields only; Preservation is not reconstructed from source.",
                "Field names follow the audited Native names (display_name_encoded / description_encoded).",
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
            "notes": ["Created from canonical Quests Teke; no MS/TXT source snapshot is implied."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document


def _parse_record(
    lines: Sequence[Any], start: int, end: int, name: str, line: int, position: int
) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    index = start
    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "quest field must be indented 8 spaces")
        if " |= " in text:
            key, raw = text.split(" |= ", 1)
            key = key.strip()
            if key != "flag" or key in fields:
                raise _fail(field_line, "unexpected `|=` field %r" % key)
            fields[key] = decode_flags(raw.split())
        else:
            key, separator, raw = text.partition("=")
            key = key.strip()
            if not separator:
                raise _fail(field_line, "expected `field = value`")
            if key in fields:
                raise _fail(field_line, "duplicate quest field %r" % key)
            if key == "name":
                fields[key] = json.loads(raw.strip())
            elif key == "flag":
                fields[key] = decode_flags([raw.strip()])
            elif key == "description":
                fields[key] = json.loads(raw.strip())
            else:
                raise _fail(field_line, "unknown quest field %r" % key)
        index += 1

    if "name" not in fields:
        raise _fail(line, "quest %s is missing `name`" % name)
    if "description" not in fields:
        raise _fail(line, "quest %s is missing `description`" % name)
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
                "description_encoded": fields["description"],
            }
        },
    }
