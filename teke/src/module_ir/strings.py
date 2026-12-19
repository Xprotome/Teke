# -*- coding: utf-8 -*-
"""Strings canonical Teke surface (Draft 0.3 §3.3.19, implicit-field form).

A string record is a single value, so the canonical export keeps it on the
record line instead of adding a redundant ``text =`` field::

    strings:
        str_no_string: "NO_STRING!"
        "str_num_companion_stacks_=_reg10": "{s4}_unassigned_..."

Warband text markers (``{s1}``, ``^``, ``^^``, ``{!}`` ...) stay verbatim inside
the quoted literal.  The IR projection is ``semantic.payload.text_encoded``.

The explicit block form (``str_x:`` + indented ``text = "..."``) is still
accepted on input for compatibility, but is never emitted.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional

try:
    from lang.parse import Parser
    from lang.tokens import TekeSyntaxError
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser
    from ..lang.tokens import TekeSyntaxError

MODULE_ID = "strings"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class StringsSurfaceError(ValueError):
    """Raised for invalid Strings Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> StringsSurfaceError:
    return StringsSurfaceError("strings line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _text_of(record: Mapping[str, Any]) -> str:
    semantic = record.get("semantic")
    if not isinstance(semantic, Mapping):
        raise StringsSurfaceError("strings record needs semantic")
    payload = semantic.get("payload")
    if not isinstance(payload, Mapping):
        raise StringsSurfaceError("strings record needs semantic.payload")
    text = payload.get("text_encoded")
    if not isinstance(text, str):
        raise StringsSurfaceError("strings payload.text_encoded must be a string")
    return text


def emit_document(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != MODULE_ID:
        raise StringsSurfaceError("expected a strings IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise StringsSurfaceError("strings IR document has no records list")
    lines = ["strings:"]
    for record in records:
        identity = record.get("identity") or {}
        name = identity.get("name")
        if not isinstance(name, str) or not name:
            raise StringsSurfaceError("invalid string resource name %r" % (name,))
        key = name if _NAME_RE.match(name) else _quote(name)
        lines.append("    %s: %s" % (key, _quote(_text_of(record))))
    return "\n".join(lines) + "\n"


def _split_record_line(text: str, line: int):
    """Split ``key: "value"`` at the first colon outside quotes."""
    quote = False
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            quote = not quote
            continue
        if char == ":" and not quote:
            return text[:index].strip(), text[index + 1:].strip()
    raise _fail(line, "expected `resource_id: \"text\"`")


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise StringsSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "strings:":
        raise _fail(lines[0][2], "expected `strings:` section at column 0")

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4:
            raise _fail(line_no, "string record must be indented 4 spaces")
        key_text, inline_value = _split_record_line(line_text, line_no)
        quoted = key_text.startswith('"')
        name = key_text
        if quoted:
            try:
                name = json.loads(key_text)
            except json.JSONDecodeError as exc:
                raise _fail(line_no, "invalid quoted string resource ID: %s" % exc) from exc
        if not isinstance(name, str) or not name:
            raise _fail(line_no, "invalid string resource ID %r" % name)
        if not quoted and not _NAME_RE.match(name):
            raise _fail(line_no, "invalid string resource ID %r" % name)
        index += 1

        value: Optional[str] = None
        if inline_value:
            if not (inline_value[0] == '"' and inline_value[-1] == '"'):
                raise _fail(line_no, "text must be a double-quoted string")
            try:
                value = json.loads(inline_value)
            except json.JSONDecodeError as exc:
                raise _fail(line_no, "invalid string literal: %s" % exc) from exc
        else:
            # Compatibility: explicit block form with a `text = "..."` field.
            while index < len(lines) and lines[index][0] > 4:
                findent, field_text, field_line = lines[index]
                if findent != 8:
                    raise _fail(field_line, "string field must be indented 8 spaces")
                if not field_text.startswith("text"):
                    raise _fail(field_line, "unknown string field %r" % field_text)
                key, separator, raw = field_text.partition("=")
                if not separator or key.strip() != "text":
                    raise _fail(field_line, "expected `text = \"...\"`")
                if value is not None:
                    raise _fail(field_line, "duplicate text field")
                raw = raw.strip()
                if not (len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"'):
                    raise _fail(field_line, "text must be a double-quoted string")
                try:
                    value = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise _fail(field_line, "invalid string literal: %s" % exc) from exc
                index += 1
        if value is None:
            raise _fail(line_no, "string %s is missing a text field" % name)
        records.append(
            {
                "identity": {
                    "domain": "native",
                    "namespace": MODULE_ID,
                    "name": name,
                    "build_index": len(records),
                },
                "semantic": {"payload": {"text_encoded": value}},
            }
        )

    if not records:
        raise StringsSurfaceError("strings section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/strings.teke",
            "source_filename": "strings.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-strings-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Strings Teke imports semantic fields only; Preservation is not reconstructed from source.",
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
            "notes": ["Created from canonical Strings Teke; no MS/TXT source snapshot is implied."],
        }
        document["records"].append(record)

    if schema_dir:
        try:
            from ir_bridge import _validate_document
        except ImportError:  # pragma: no cover
            from ..ir_bridge import _validate_document

        _validate_document(document, __import__("pathlib").Path(schema_dir))
    return document
