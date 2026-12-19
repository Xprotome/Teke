# -*- coding: utf-8 -*-
"""Info pages canonical Teke surface (Draft 0.3 §3.3).

    info_pages:
        ip_morale:
            name = "Morale"
            text = "Morale_represents_..."

Two encoded text fields, no resource references — the second reference module
after ``strings`` for low-dependency coverage.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

MODULE_ID = "info_pages"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class InfoPagesSurfaceError(ValueError):
    """Raised for invalid info_pages Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> InfoPagesSurfaceError:
    return InfoPagesSurfaceError("info_pages line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def emit_document(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != MODULE_ID:
        raise InfoPagesSurfaceError("expected an info_pages IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise InfoPagesSurfaceError("info_pages IR document has no records list")
    lines = ["info_pages:"]
    for record in records:
        identity = record.get("identity") or {}
        payload = (record.get("semantic") or {}).get("payload")
        if not isinstance(payload, Mapping):
            raise InfoPagesSurfaceError("info page record needs semantic.payload")
        name = identity.get("name")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise InfoPagesSurfaceError("invalid info page resource name %r" % (name,))
        lines.append("    %s:" % name)
        lines.append("        name = " + _quote(str(payload.get("title_encoded", ""))))
        lines.append("        text = " + _quote(str(payload.get("text_encoded", ""))))
    return "\n".join(lines) + "\n"


def parse_document(text: str, *, schema_dir: Optional[str] = None) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise InfoPagesSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "info_pages:":
        raise _fail(lines[0][2], "expected `info_pages:` section at column 0")

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected info page resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid info page resource ID %r" % name)
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        records.append(_parse_record(lines, body_start, index, name, line_no, len(records)))

    if not records:
        raise InfoPagesSurfaceError("info_pages section has no records")

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/info_pages.teke",
            "source_filename": "info_pages.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-info_pages-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Info pages Teke imports semantic fields only; Preservation is not reconstructed from source.",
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
            "notes": ["Created from canonical Info Pages Teke; no MS/TXT source snapshot is implied."],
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
            raise _fail(field_line, "info page field must be indented 8 spaces")
        key, separator, raw = text.partition("=")
        key = key.strip()
        if not separator:
            raise _fail(field_line, "expected `field = value`")
        if key in fields:
            raise _fail(field_line, "duplicate info page field %r" % key)
        if key not in ("name", "text"):
            raise _fail(field_line, "unknown info page field %r" % key)
        fields[key] = json.loads(raw.strip())
        index += 1

    if "name" not in fields:
        raise _fail(line, "info page %s is missing `name`" % name)
    if "text" not in fields:
        raise _fail(line, "info page %s is missing `text`" % name)
    return {
        "identity": {
            "domain": "native",
            "namespace": MODULE_ID,
            "name": name,
            "build_index": position,
        },
        "semantic": {
            "payload": {
                "title_encoded": fields["name"],
                "text_encoded": fields["text"],
            }
        },
    }
