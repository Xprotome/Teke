# -*- coding: utf-8 -*-
"""Sounds canonical Teke surface.

``sounds.txt`` has two tables: a sample table (``filename flags``) and the
sound-definition table.  Teke mirrors that with a reserved ``sound_samples``
pseudo-record inside the ``sounds:`` section:

    sounds:
        sound_samples:
            [drum_3.ogg 769]
            [tutorial_1.ogg 1793]
        snd_click:
            flags = 769
            samples:
                [0 0]

The pseudo-record maps to the IR document-level ``preservation.sound_samples``
table, which is what the Native TXT writer consumes.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import conformance, operands

MODULE_ID = "sounds"
SAMPLES_RECORD = "sound_samples"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class SoundsSurfaceError(ValueError):
    """Raised for invalid sounds Teke source or unsupported IR shape."""


def _fail(line: int, message: str) -> SoundsSurfaceError:
    return SoundsSurfaceError("sounds line %d: %s" % (line, message))


def _sample_lines(samples: Sequence[Mapping[str, Any]]) -> List[str]:
    lines: List[str] = []
    for sample in samples:
        filename = sample.get("filename")
        if not isinstance(filename, str) or not filename or re.search(r"\s", filename):
            raise SoundsSurfaceError("invalid sound sample filename %r" % (filename,))
        tokens = conformance.decode_flags("sound_flags", int(sample.get("flags") or 0))
        if tokens:
            lines.append("[%s |%s|]" % (filename, " ".join(tokens)))
        else:
            lines.append("[%s]" % filename)
    return lines


def _parse_sample(body: str, line: int) -> Dict[str, Any]:
    if not (body.startswith("[") and body.endswith("]")):
        raise _fail(line, "sound sample must use [filename flags]")
    parts = body[1:-1].split()
    if not parts:
        raise _fail(line, "sound sample needs a filename")
    filename = parts[0]
    flag_text = " ".join(parts[1:]).strip()
    if flag_text.startswith("|") and flag_text.endswith("|"):
        flags_value = conformance.encode_flags("sound_flags", flag_text[1:-1].split())
    else:
        flags_value = int(flag_text) if flag_text else 0
    return {"filename": filename, "flags": flags_value}


def emit_sound_samples(document: Mapping[str, Any]) -> str:
    if document.get("module_id") != MODULE_ID:
        raise SoundsSurfaceError("expected a sounds IR document")
    samples = (document.get("preservation") or {}).get("sound_samples") or []
    if not isinstance(samples, list) or not samples:
        return ""
    lines = ["sound_samples:"]
    for line in _sample_lines(samples):
        lines.append("    " + line)
    return "\n".join(lines) + "\n"


def emit_records(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    if document.get("module_id") != MODULE_ID:
        raise SoundsSurfaceError("expected a sounds IR document")
    records = document.get("records")
    if not isinstance(records, list):
        raise SoundsSurfaceError("sounds IR document has no records list")
    samples = (document.get("preservation") or {}).get("sound_samples") or []
    filename_by_index = {}
    for sample in samples:
        filename = sample.get("filename")
        if not isinstance(filename, str) or not filename or re.search(r"\s", filename):
            raise SoundsSurfaceError("invalid sound sample filename %r" % (filename,))
        filename_by_index[len(filename_by_index)] = filename
    lines = ["sounds:"]
    for record in records:
        identity = record.get("identity") or {}
        name = identity.get("name")
        payload = (record.get("semantic") or {}).get("payload")
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise SoundsSurfaceError("invalid sound resource name %r" % (name,))
        if not isinstance(payload, Mapping):
            raise SoundsSurfaceError("sound %s needs semantic.payload" % name)
        lines.append("    %s:" % name)
        tokens = conformance.decode_flags("sound_flags", int(payload.get("flags") or 0))
        lines.append("        flag |= " + " ".join(tokens) if tokens else "        flag = 0")
        pairs = payload.get("samples") or []
        if not isinstance(pairs, list):
            raise SoundsSurfaceError("sound %s samples must be a list" % name)
        if pairs:
            lines.append("        samples:")
            for pair in pairs:
                if int(pair.get("sample_flags") or 0):
                    raise SoundsSurfaceError("sound %s sample_flags are not representable" % name)
                sample_index = int(pair.get("sample_index") or 0)
                filename = filename_by_index.get(sample_index)
                if filename is None:
                    raise SoundsSurfaceError(
                        "sound %s sample #%d is outside the sample table" % (name, sample_index)
                    )
                lines.append("            " + json.dumps(filename, ensure_ascii=False))
        else:
            lines.append("        samples = []")
    return "\n".join(lines) + "\n"


def emit_document(
    document: Mapping[str, Any],
    *,
    codec: Optional[operands.OperandCodec] = None,
) -> str:
    records_text = emit_records(document, codec=codec)
    samples = (document.get("preservation") or {}).get("sound_samples") or []
    if not samples:
        return records_text
    sample_lines = _sample_lines(samples)
    lines = ["sounds:", "    %s:" % SAMPLES_RECORD]
    lines.extend("        " + line for line in sample_lines)
    body = records_text.splitlines()[1:]
    lines.extend(body)
    return "\n".join(lines) + "\n"

def parse_sound_samples(text: str) -> List[Dict[str, Any]]:
    lines = Parser(text).lines
    if not lines or lines[0][0] != 0 or lines[0][1] != "sound_samples:":
        raise SoundsSurfaceError("expected `sound_samples:` section at column 0")
    samples: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4:
            raise _fail(line_no, "sound sample must be indented 4 spaces")
        samples.append(_parse_sample(line_text.strip(), line_no))
        index += 1
    return samples


def parse_document(
    text: str,
    *,
    schema_dir: Optional[str] = None,
    codec: Optional[operands.OperandCodec] = None,
    sound_samples: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    lines = Parser(text).lines
    if not lines:
        raise SoundsSurfaceError("empty Teke source")
    if lines[0][0] != 0 or lines[0][1] != "sounds:":
        raise _fail(lines[0][2], "expected `sounds:` section at column 0")

    samples: List[Dict[str, Any]] = []
    if sound_samples is not None:
        samples = [dict(sample) for sample in sound_samples]
    records: List[Dict[str, Any]] = []
    index = 1
    while index < len(lines):
        indent, line_text, line_no = lines[index]
        if indent != 4 or not line_text.endswith(":"):
            raise _fail(line_no, "expected sound id or %s followed by ':'" % SAMPLES_RECORD)
        name = line_text[:-1].strip()
        index += 1
        body_start = index
        while index < len(lines) and lines[index][0] > 4:
            index += 1
        if name == SAMPLES_RECORD:
            for body_index in range(body_start, index):
                mindent, mtext, mline = lines[body_index]
                if mindent != 8:
                    raise _fail(mline, "sound sample must be indented 8 spaces")
                body = mtext.strip()
                samples.append(_parse_sample(body, mline))
            continue

        if not _NAME_RE.match(name):
            raise _fail(line_no, "invalid sound resource id %r" % name)
        flags = 0
        pairs: List[Dict[str, int]] = []
        filename_index = {sample["filename"]: i for i, sample in enumerate(samples)}
        cursor = body_start
        while cursor < index:
            findent, ftext, fline = lines[cursor]
            if findent != 8:
                raise _fail(fline, "sound field must be indented 8 spaces")
            if ftext == "samples:":
                cursor += 1
                while cursor < index and lines[cursor][0] > findent:
                    pindent, ptext, pline = lines[cursor]
                    body = ptext.strip()
                    if pindent != 12:
                        raise _fail(pline, "sound sample must be indented 12 spaces")
                    if body.startswith("["):
                        parts = body[1:-1].split()
                        if len(parts) != 2:
                            raise _fail(pline, "sound sample reference needs two integers")
                        pairs.append({"sample_index": int(parts[0]), "sample_flags": int(parts[1])})
                    else:
                        filename = json.loads(body)
                        if filename not in filename_index:
                            raise _fail(pline, "sound sample %r is not in the sample table" % filename)
                        pairs.append({"sample_index": filename_index[filename], "sample_flags": 0})
                    cursor += 1
                continue
            if " |= " in ftext:
                key, raw = ftext.split(" |= ", 1)
                if key.strip() != "flag":
                    raise _fail(fline, "unexpected `|=` field %r" % key.strip())
                flags = conformance.encode_flags("sound_flags", raw.split())
                cursor += 1
                continue
            key, separator, raw = ftext.partition("=")
            key, raw = key.strip(), raw.strip()
            if not separator:
                raise _fail(fline, "expected `field = value`")
            if key == "flag":
                flags = int(raw)
            elif key == "flags":
                flags = int(raw)
            elif key == "samples":
                if raw != "[]":
                    raise _fail(fline, "samples must be `[]` or a block")
            else:
                raise _fail(fline, "unknown sound field %r" % key)
            cursor += 1
        records.append(
            {
                "identity": {
                    "domain": "native",
                    "namespace": MODULE_ID,
                    "name": name,
                    "build_index": len(records),
                },
                "semantic": {"payload": {"flags": flags, "samples": pairs}},
            }
        )

    if not records:
        raise SoundsSurfaceError("sounds section has no records")
    if sound_samples is not None and not samples:
        samples = [dict(sample) for sample in sound_samples]

    document = {
        "ir_version": "1.0.0",
        "module_id": MODULE_ID,
        "records": [],
        "preservation": {
            "source_path": "<teke>/sounds.teke",
            "source_filename": "sounds.teke",
            "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in text else "LF",
            "reader_version": "1.0.0",
            "source_format_version": "teke-sounds-0.1",
            "sidecar_files": [],
            "diagnostics": ["Sounds Teke imports the sample table separately."],
            "sound_samples": samples,
        },
    }
    for position, record in enumerate(records):
        record["preservation"] = {
            "source_record": None,
            "source_line": None,
            "source_record_index": position,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": ["Created from canonical Sounds Teke."],
        }
        document["records"].append(record)

    return document
