# -*- coding: utf-8 -*-
"""Factions canonical Teke surface (Draft 0.3 §3.1.3).

``factions`` is an Items dependency (``merchandise_factions`` resolves through
the faction build order).  Canonical form follows the draft::

    factions:
        fac_outlaws:
            name = "Outlaws"
            flag |= ff_always_hide_label
            coherence = 0.5
            relations:
                fac_commoners = -0.6
                fac_player_faction = -0.15
            ranks = []
            color = 0x888888

* ``coherence`` is the faction's relation to itself (``relations[self]`` in the
  TXT expansion); ``relations`` lists only the non-self, non-zero entries.
* ``relations`` order follows faction declaration order, so the rebuild is
  positional and lossless.
* ``ranks = []`` is written explicitly (Native data has no ranks yet).
* ``flag`` uses ``ff_*`` symbols for named bits, numeric residual otherwise.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import constants

MODULE_ID = "factions"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FF = constants.by_prefix("ff_")


class FactionsSurfaceError(ValueError):
    """Raised for invalid factions Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> FactionsSurfaceError:
    return FactionsSurfaceError("factions line %d: %s" % (line, message))


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _format_number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FactionsSurfaceError("expected a number, got %r" % (value,))
    return repr(float(value)) if isinstance(value, float) else str(value)


def encode_flags(value: int) -> List[str]:
    tokens: List[str] = []
    remaining = value
    if remaining & 0x0000FF00:
        rating = 100 - ((remaining >> 8) & 0xFF)
        tokens.append("max_player_rating(%d)" % rating)
        remaining &= ~0x0000FF00
    for name, bits in sorted(_FF.items()):
        if bits and bits not in (0x0000FF00,) and (remaining & bits) == bits:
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
        elif token.startswith("max_player_rating(") and token.endswith(")"):
            rating = int(token[len("max_player_rating("):-1])
            total |= ((100 - rating) & 0xFF) << 8
        elif token in _FF:
            total |= _FF[token]
        else:
            raise FactionsSurfaceError("unknown faction flag %r" % token)
    return total


def emit_record(record: Mapping[str, Any], faction_names: Sequence[str], position: int) -> List[str]:
    identity = record.get("identity") or {}
    semantic = record.get("semantic") or {}
    payload = semantic.get("payload")
    if not isinstance(payload, Mapping):
        raise FactionsSurfaceError("faction record needs semantic.payload")
    name = identity.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise FactionsSurfaceError("invalid faction resource name %r" % (name,))

    lines = ["    %s:" % name]
    lines.append("        name = " + _quote(str(payload.get("display_name_encoded", ""))))
    flags = encode_flags(int(payload.get("flags") or 0))
    lines.append("        flag = 0" if not flags else "        flag |= " + " ".join(flags))

    relations = payload.get("relations")
    if not isinstance(relations, list) or len(relations) != len(faction_names):
        raise FactionsSurfaceError("faction relations must cover every faction")
    lines.append("        coherence = %s" % _format_number(relations[position]))
    sparse = [
        (faction_names[index], relations[index])
        for index in range(len(relations))
        if index != position and relations[index] != 0
    ]
    if sparse:
        lines.append("        relations:")
        for relation_name, value in sparse:
            lines.append("            %s = %s" % (relation_name, _format_number(value)))

    ranks = payload.get("ranks_encoded")
    lines.append("        ranks = " + json.dumps(ranks or [], ensure_ascii=False, separators=(",", ":")))
    color = int(payload.get("color") or 0)
    lines.append(
        "        color = [%d %d %d]"
        % ((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)
    )
    return lines


def emit_document(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != MODULE_ID:
        raise FactionsSurfaceError("expected a factions IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise FactionsSurfaceError("factions IR document has no records list")
    names = []
    for record in records:
        identity = record.get("identity") or {}
        name = identity.get("name")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise FactionsSurfaceError("invalid faction resource name %r" % (name,))
        names.append(name)
    lines = ["factions:"]
    for position, record in enumerate(records):
        lines.extend(emit_record(record, names, position))
    return "\n".join(lines) + "\n"


def parse_document(text: str, *, schema_dir: Optional[str] = None) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise FactionsSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "factions:":
        raise _fail(lines[0][2], "expected `factions:` section at column 0")

    order: List[str] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected faction resource ID followed by ':'")
        name = line_text[:-1].strip()
        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid faction resource ID %r" % name)
        order.append(name)
        index += 1
        while index < len(lines) and lines[index][0] > 4:
            index += 1
    if not order:
        raise FactionsSurfaceError("factions section has no records")
    index_of = {name: position for position, name in enumerate(order)}

    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        name = line_text[:-1].strip()
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        record = _parse_record(
            lines, body_start, index, name, line_no, index_of, len(order), len(records)
        )
        records.append(record)

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/factions.teke",
            "source_filename": "factions.teke",
            "source_sha256": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-factions-0.1",
            "sidecar_files": [],
            "diagnostics": [
                "Factions Teke imports semantic fields only; Preservation is not reconstructed from source.",
                "coherence is relations[self]; the sparse relation array is rebuilt positionally.",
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
            "notes": ["Created from canonical Factions Teke; no MS/TXT source snapshot is implied."],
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
    lines: Sequence[Tuple[int, str, int]],
    start: int,
    end: int,
    name: str,
    line: int,
    index_of: Mapping[str, int],
    count: int,
    position: int,
) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    relations: Dict[int, float] = {}
    ranks: Any = []
    index = start
    while index < end:
        indent, text, field_line = lines[index]
        if indent != 8:
            raise _fail(field_line, "faction field must be indented 8 spaces")
        if text == "relations:":
            index += 1
            while index < end and lines[index][0] > indent:
                rindent, rtext, rline = lines[index]
                if rindent != 12:
                    raise _fail(rline, "relation must be indented 12 spaces")
                key, separator, raw = rtext.partition("=")
                key = key.strip()
                if not separator or key not in index_of:
                    raise _fail(rline, "unknown relation faction %r" % key)
                target = index_of[key]
                if target == position:
                    raise _fail(rline, "self relation belongs in `coherence`, not `relations`")
                if target in relations:
                    raise _fail(rline, "duplicate relation %r" % key)
                relations[target] = float(raw.strip())
                index += 1
            continue
        if " |= " in text:
            key, raw = text.split(" |= ", 1)
            key = key.strip()
            if key != "flag" or key in fields:
                raise _fail(field_line, "unexpected `|=` field %r" % key)
            fields[key] = decode_flags(raw.split())
            index += 1
            continue
        key, separator, raw = text.partition("=")
        key = key.strip()
        if not separator:
            raise _fail(field_line, "expected `field = value` or `relations:`")
        if key in fields:
            raise _fail(field_line, "duplicate faction field %r" % key)
        if key == "name":
            fields[key] = json.loads(raw.strip())
        elif key == "flag":
            fields[key] = decode_flags(raw.split())
        elif key == "coherence":
            fields[key] = float(raw.strip())
        elif key == "ranks":
            ranks = json.loads(raw.strip())
        elif key == "color":
            raw = raw.strip()
            if raw.startswith("["):
                parts = [int(x) for x in raw[1:-1].split()]
                if len(parts) != 3:
                    raise _fail(field_line, "color needs [r g b]")
                fields[key] = (parts[0] << 16) | (parts[1] << 8) | parts[2]
            else:
                fields[key] = int(raw, 0)
        else:
            raise _fail(field_line, "unknown faction field %r" % key)
        index += 1

    if "name" not in fields:
        raise _fail(line, "faction %s is missing `name`" % name)
    if "coherence" not in fields:
        raise _fail(line, "faction %s is missing `coherence`" % name)
    array = [0.0] * count
    array[position] = fields["coherence"]
    for target, value in relations.items():
        array[target] = value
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
                "color": fields.get("color", 0),
                "relations": array,
                "ranks_encoded": ranks,
            }
        },
    }
