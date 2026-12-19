# -*- coding: utf-8 -*-
"""Schema-driven generic module surface (coverage tier).

Modules without a hand-written profile are emitted directly from their IR shape
with a recursive renderer:

* mapping -> nested block;
* list of mappings -> repeated ``item:`` blocks;
* operation lists at any depth -> native operation blocks
  (``opcode dest param ...``), with the block counter matching the compiler's
  per-statement-block local allocation;
* scalar lists -> positional ``[a b c]`` lists;
* references -> resolved symbols when the namespace maps to an operand tag,
  otherwise a lossless literal.

Every value is therefore structurally rendered instead of degrading to a JSON
literal.  Field names remain the raw IR names so the mapping is unambiguous.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from lang.parse import Parser
except ImportError:  # pragma: no cover
    from ..lang.parse import Parser

from . import block_codec, conformance, operands, operations

# namespace -> operand tag (header_common.py)
NAMESPACE_TAG = {
    "strings": 3,
    "items": 4,
    "troops": 5,
    "factions": 6,
    "quests": 7,
    "party_templates": 8,
    "parties": 9,
    "scenes": 10,
    "mission_templates": 11,
    "game_menus": 12,
    "scripts": 13,
    "particle_systems": 14,
    "scene_props": 15,
    "sounds": 16,
    "map_icons": 18,
    "skills": 19,
    "meshes": 20,
    "presentations": 21,
    "tracks": 23,
    "tableaus": 24,
    "animations": 25,
}

DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[3] / "ir" / "schemas" / "v1"
ITEM_KEY = "item"
# These keys always denote a statement block, even when the list is empty; the
# compiler allocates a local block for them and block indices must stay aligned.
OP_BLOCK_KEYS = frozenset(("conditions", "consequences", "operations"))

# Per-module readable aliases for payload keys.  Applied to any nesting depth;
# the inverse mapping keeps parsing lossless.
# Null-index sentinel references: emitted as a bare name, restored on parse.
SENTINELS = {
    "dialogs": {"NO_VOICEOVER": "sounds"},
}

FIELD_ALIASES = {
    "skills": {"display_name_encoded": "name", "description_encoded": "description"},
}


class GenericSurfaceError(ValueError):
    """Raised for invalid generic Teke source or unsupported IR shape."""


def _is_operation_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(item, dict) and "opcode" in item and "parameters" in item for item in value)
    )


def _is_ref(value: Any) -> bool:
    return isinstance(value, dict) and {"domain", "namespace", "name"}.issubset(value)


def _is_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool)) or value is None


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _literal(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _inline_scalar(value: Any) -> str:
    if isinstance(value, str):
        return _quote(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if value is None:
        return "null"
    return _literal(value)


def _split_inline(inner: str) -> List[str]:
    """Split a Teke list body on top-level whitespace, honouring quotes/brackets."""
    parts: List[str] = []
    current: List[str] = []
    quote: Optional[str] = None
    escape = False
    depth = 0
    for char in inner:
        if escape:
            current.append(char)
            escape = False
            continue
        if char == "\\":
            current.append(char)
            escape = True
            continue
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
            current.append(char)
            continue
        if char in "[{(":
            depth += 1
        elif char in "]})":
            depth -= 1
        if char.isspace() and depth == 0:
            if current:
                parts.append("".join(current))
                current = []
            continue
        current.append(char)
    if current:
        parts.append("".join(current))
    return parts


def _view_for(module: str, semantic: Mapping[str, Any], payload_mode: bool) -> Dict[str, Any]:
    builder = conformance.VIEW_FROM_IR.get(module)
    if builder is not None:
        return builder(semantic)
    source = semantic.get("payload") if payload_mode else {
        key: value for key, value in semantic.items() if key != "id"
    }
    view = dict(source or {})
    if (module in conformance.FLAG_FIELDS or module in conformance.RENAME_ONLY) and "flags" in view:
        view["flag"] = view.pop("flags")
    return view


def _ir_for(module: str, fields: Mapping[str, Any], payload_mode: bool, uses_identity: bool, name: str, position: int) -> Dict[str, Any]:
    builder = conformance.IR_FROM_VIEW.get(module)
    if builder is not None:
        data = builder(fields)
        if not uses_identity and "id" not in data:
            data["id"] = {
                "domain": "native",
                "namespace": module,
                "name": name,
                "build_index": position,
            }
        return data
    data = dict(fields)
    if module in conformance.FLAG_FIELDS and "flag" in data:
        domain = conformance.FLAG_FIELDS[module]["flag"]
        data["flags"] = conformance.encode_flags(domain, data.pop("flag"))
    elif module in conformance.RENAME_ONLY and "flag" in data:
        data["flags"] = data.pop("flag")
    if payload_mode:
        return {"payload": data}
    if not uses_identity:
        data["id"] = {
            "domain": "native",
            "namespace": module,
            "name": name,
            "build_index": position,
        }
    return data


RAW_FIELDS = {
    ("animations", "resource"),
    ("meshes", "resource"),
    ("scenes", "indoor_mesh"),
    ("scene_props", "mesh"),
    ("map_icons", "mesh"),
}


class _Context:
    def __init__(
        self,
        module: str,
        codec: operands.OperandCodec,
        record_index: int = 0,
        record_name: str = "",
    ) -> None:
        self.module = module
        self.codec = codec
        self.record_index = record_index
        self.record_name = record_name
        self.block = 0


class GenericProfile:
    """One schema-driven profile instance per module."""

    def __init__(self, module_id: str, schema_dir: Optional[Path] = None) -> None:
        self.module_id = module_id
        self.schema_dir = Path(schema_dir) if schema_dir else DEFAULT_SCHEMA_DIR
        self._schema: Optional[Dict[str, Any]] = None

    # -- schema ----------------------------------------------------------
    def schema(self) -> Dict[str, Any]:
        if self._schema is None:
            path = self.schema_dir / ("%s.schema.json" % self.module_id)
            self._schema = json.loads(path.read_text(encoding="utf-8"))
        return self._schema

    def _layout(self) -> Tuple[bool, bool]:
        record = self.schema()["properties"]["records"]["items"]
        semantic = record["properties"]["semantic"]
        payload_mode = "payload" in (semantic.get("properties") or {})
        uses_identity = "identity" in (record.get("required") or [])
        return payload_mode, uses_identity

    # -- emit ------------------------------------------------------------
    def _ref_text(self, value: Mapping[str, Any], codec: operands.OperandCodec) -> Optional[str]:
        namespace = value.get("namespace") or ""
        index = value.get("build_index")
        tag = NAMESPACE_TAG.get(namespace)
        if tag is None:
            name = value.get("name")
            if (
                namespace in codec.namespaces
                and isinstance(name, str)
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)
                and codec.namespaces[namespace].get(name) == index
            ):
                return name
            return None
        if not isinstance(index, int):
            return None
        display, note = codec.decode(index | (tag << codec.bits))
        return display if not note else None

    def _sentinel_name(self, value: Mapping[str, Any]) -> Optional[str]:
        name = value.get("name")
        if value.get("build_index") is None and name in SENTINELS.get(self.module_id, {}):
            return name
        return None

    def _inline(self, value: Any, ctx: _Context) -> str:
        if isinstance(value, conformance.Raw):
            return str(value)
        if _is_ref(value):
            ref = self._ref_text(value, ctx.codec)
            if ref is None:
                ref = self._sentinel_name(value)
            return ref if ref is not None else _literal(value)
        if isinstance(value, list):
            return "[" + " ".join(self._inline(item, ctx) for item in value) + "]"
        if isinstance(value, dict):
            return _literal(value)
        return _inline_scalar(value)

    def _render_ops(self, name: str, ops: Sequence[Mapping[str, Any]], indent: str, ctx: _Context) -> List[str]:
        lines = [indent + name + ":"]
        block = ctx.block
        ctx.block += 1
        lines.extend(
            block_codec.render_operations(
                ops,
                ctx.codec,
                module=self.module_id,
                record=ctx.record_index,
                record_name=ctx.record_name,
                block=block,
                indent=indent + "    ",
            )
        )
        return lines

    def _render_mapping(
        self,
        mapping: Mapping[str, Any],
        indent: str,
        ctx: _Context,
        *,
        skip_id: bool = False,
    ) -> List[str]:
        lines: List[str] = []
        for key, value in mapping.items():
            if skip_id and key == "id":
                continue
            lines.extend(self._render_field(key, value, indent, ctx))
        return lines

    def _emit_key(self, key: str) -> str:
        return FIELD_ALIASES.get(self.module_id, {}).get(key, key)

    def _original_key(self, key: str) -> str:
        for original, alias in FIELD_ALIASES.get(self.module_id, {}).items():
            if alias == key:
                return original
        return key

    def _troop_name(self, index: int, ctx: _Context) -> str:
        display, note = ctx.codec.decode(index | (5 << ctx.codec.bits))
        if note or ctx.codec.is_ambiguous(display):
            return str(index)
        return display

    def _item_name(self, index: int, ctx: _Context) -> str:
        display, note = ctx.codec.decode(index | (4 << ctx.codec.bits))
        if note or ctx.codec.is_ambiguous(display):
            return str(index)
        return display

    def _render_field(self, key: str, value: Any, indent: str, ctx: _Context) -> List[str]:
        key = self._emit_key(key)
        if isinstance(value, conformance.Rows):
            lines = [indent + key + ":"]
            for row in value:
                lines.append(indent + "    " + self._inline(row, ctx))
            return lines
        if isinstance(value, conformance.FlagTokens):
            return [indent + key + " |= " + " ".join(value)] if value else [indent + key + " = 0"]
        if isinstance(value, conformance.Raw):
            return [indent + key + " = " + str(value)]
        if key in conformance.FLAG_FIELDS.get(self.module_id, {}) and isinstance(value, int):
            tokens = conformance.decode_flags(conformance.FLAG_FIELDS[self.module_id][key], value)
            return [indent + key + " |= " + " ".join(tokens)] if tokens else [indent + key + " = 0"]
        if self.module_id == "dialogs" and key == "speaker" and isinstance(value, int):
            text = conformance.decode_speaker(value, lambda i: self._troop_name(i, ctx))
            return [indent + key + " = " + text]
        if self.module_id == "dialogs" and key == "voice_over" and _is_ref(value):
            if value.get("name") == "NO_VOICEOVER":
                return [indent + key + ' = ""']
        if self.module_id == "scenes" and key == "chest_troops" and isinstance(value, list):
            names = [conformance.Raw(self._troop_name(i, ctx)) if isinstance(i, int) else i for i in value]
            return [indent + key + " = " + self._inline(names, ctx)]
        if self.module_id == "mission_templates" and key == "equipment" and isinstance(value, list):
            names = [conformance.Raw(self._item_name(i, ctx)) if isinstance(i, int) else i for i in value]
            return [indent + key + " = " + self._inline(names, ctx)]
        if _is_ref(value):
            return [indent + key + " = " + self._inline(value, ctx)]
        if isinstance(value, list) and key in OP_BLOCK_KEYS:
            if not value:
                ctx.block += 1
                return [indent + key + " = []"]
            return self._render_ops(key, value, indent, ctx)
        if _is_operation_list(value):
            return self._render_ops(key, value, indent, ctx)
        if isinstance(value, dict):
            if not value:
                return [indent + key + " = {}"]
            return [indent + key + ":"] + self._render_mapping(value, indent + "    ", ctx)
        if isinstance(value, list):
            if not value:
                return [indent + key + " = []"]
            if all(_is_scalar(item) or (isinstance(item, list) and all(_is_scalar(x) for x in item)) for item in value):
                return [indent + key + " = " + self._inline(value, ctx)]
            lines = [indent + key + ":"]
            for item in value:
                if isinstance(item, dict):
                    lines.append(indent + "    " + ITEM_KEY + ":")
                    lines.extend(self._render_mapping(item, indent + "        ", ctx))
                elif isinstance(item, list):
                    lines.append(indent + "    " + ITEM_KEY + " = " + self._inline(item, ctx))
                else:
                    lines.append(indent + "    " + ITEM_KEY + " = " + _inline_scalar(item))
            return lines
        return [indent + key + " = " + _inline_scalar(value)]

    def _finalize_ir(self, semantic: Dict[str, Any], codec: operands.OperandCodec) -> None:
        def _troop_index(value: Any) -> int:
            if isinstance(value, dict) and isinstance(value.get("build_index"), int):
                return value["build_index"]
            if isinstance(value, int):
                return value
            return codec.encode(str(value)) & codec.mask

        def _item_index(value: Any) -> int:
            if isinstance(value, dict) and isinstance(value.get("build_index"), int):
                return value["build_index"]
            if isinstance(value, int):
                return value
            return codec.encode(str(value)) & codec.mask

        if self.module_id == "dialogs":
            speaker = semantic.get("partner")
            if isinstance(speaker, dict):
                index = speaker.get("build_index")
                if isinstance(index, int):
                    semantic["partner"] = index
            elif isinstance(speaker, str):
                semantic["partner"] = conformance.encode_speaker(speaker, _troop_index)
            voice = semantic.get("voice_over")
            if voice == "":
                semantic["voice_over"] = {
                    "domain": "native",
                    "namespace": "sounds",
                    "name": "NO_VOICEOVER",
                    "build_index": None,
                }
        elif self.module_id == "scenes":
            payload = semantic.get("payload") or {}
            chest = payload.get("chest_troop_indices")
            if isinstance(chest, list):
                payload["chest_troop_indices"] = [
                    _troop_index(item) for item in chest
                ]
        elif self.module_id == "mission_templates":
            for group in semantic.get("groups") or []:
                equipment = group.get("item_override_indices")
                if isinstance(equipment, list):
                    group["item_override_indices"] = [
                        _item_index(item) for item in equipment
                    ]

    def emit_document(
        self,
        document: Mapping[str, Any],
        *,
        codec: Optional[operands.OperandCodec] = None,
    ) -> str:
        if document.get("module_id") != self.module_id:
            raise GenericSurfaceError("expected a %s IR document" % self.module_id)
        records = document.get("records")
        if not isinstance(records, list):
            raise GenericSurfaceError("%s IR document has no records" % self.module_id)
        payload_mode, _uses_identity = self._layout()

        lines = ["%s:" % self.module_id]
        for record_index, record in enumerate(records):
            identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
            name = identity.get("name")
            if not isinstance(name, str) or not name:
                raise GenericSurfaceError("%s record %d has no id name" % (self.module_id, record_index))
            semantic = record.get("semantic")
            if not isinstance(semantic, Mapping):
                raise GenericSurfaceError("%s record %s has no semantic" % (self.module_id, name))
            lines.append("    %s:" % name)

            codec = codec or operands.OperandCodec()
            ctx = _Context(self.module_id, codec, len(records), name)
            # record= is only used for local-block lookup, record_name is authoritative.
            source = _view_for(self.module_id, semantic, payload_mode)
            if self.module_id == "scripts" and set(source) == {"operations"} and isinstance(source.get("operations"), list):
                block = ctx.block
                ctx.block += 1
                lines.extend(
                    block_codec.render_operations(
                        source.get("operations") or [],
                        ctx.codec,
                        module=self.module_id,
                        record=record_index,
                        record_name=name,
                        block=block,
                        indent="        ",
                    )
                )
            else:
                lines.extend(self._render_mapping(source, "        ", ctx, skip_id=False))
        return "\n".join(lines) + "\n"

    # -- parse -----------------------------------------------------------
    def _parse_inline(self, expr: str, ctx: _Context) -> Any:
        expr = expr.strip()
        if not expr:
            raise GenericSurfaceError("empty value")
        if expr == "null":
            return None
        if expr == "true":
            return True
        if expr == "false":
            return False
        if expr.startswith("["):
            if not expr.endswith("]"):
                raise GenericSurfaceError("unterminated list %r" % expr)
            inner = expr[1:-1].strip()
            if not inner:
                return []
            return [self._parse_inline(part, ctx) for part in _split_inline(inner)]
        try:
            return json.loads(expr)
        except json.JSONDecodeError:
            pass
        sentinel = SENTINELS.get(self.module_id, {}).get(expr)
        if sentinel is not None and expr in SENTINELS[self.module_id]:
            return {"domain": "native", "namespace": sentinel, "name": expr, "build_index": None}
        namespace_ref = ctx.codec.namespace_ref(expr)
        if namespace_ref is not None:
            namespace, index = namespace_ref
            return {"domain": "native", "namespace": namespace, "name": expr, "build_index": index}
        try:
            value = ctx.codec.encode(expr)
        except ValueError:
            return conformance.Raw(expr)
        tag = value >> ctx.codec.bits
        index = value & ctx.codec.mask
        namespace = next((ns for ns, t in NAMESPACE_TAG.items() if t == tag), None)
        if namespace is None:
            return conformance.Raw(expr)
        return {"domain": "native", "namespace": namespace, "name": expr, "build_index": index}

    def _looks_like_op(self, text: str) -> bool:
        return "=" not in text and not text.endswith(":")

    def _parse_mapping(
        self,
        lines: Sequence[Tuple[int, str, int]],
        start: int,
        end: int,
        indent: int,
        ctx: _Context,
    ) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        index = start
        while index < end:
            line_indent, text, line_no = lines[index]
            if line_indent != indent:
                raise GenericSurfaceError(
                    "%s line %d: expected indent %d, got %d" % (self.module_id, line_no, indent, line_indent)
                )
            if " |= " in text:
                key, raw = text.split(" |= ", 1)
                key = key.strip()
                if key in result:
                    raise GenericSurfaceError(
                        "%s line %d: duplicate field %r" % (self.module_id, line_no, key)
                    )
                result[key] = conformance.FlagTokens(raw.split())
                index += 1
                continue
            if text.endswith(":") and "=" not in text:
                key = text[:-1].strip()
                index += 1
                child_start = index
                while index < end and lines[index][0] > indent:
                    index += 1
                if key == ITEM_KEY:
                    raise GenericSurfaceError(
                        "%s line %d: unexpected item block" % (self.module_id, line_no)
                    )
                if child_start == index:
                    result[key] = []
                    continue
                first_indent, first_text, _ = lines[child_start]
                if first_indent == indent + 4 and first_text.strip().startswith("["):
                    rows = []
                    for row_index in range(child_start, index):
                        row_indent, row_text, row_line = lines[row_index]
                        if row_indent != indent + 4:
                            raise GenericSurfaceError(
                                "%s line %d: row must be indented %d" % (self.module_id, row_line, indent + 4)
                            )
                        rows.append(self._parse_inline(row_text.strip(), ctx))
                    result[key] = conformance.Rows(rows)
                elif first_indent == indent + 4 and first_text.strip() == ITEM_KEY + ":":
                    items: List[Any] = []
                    cursor = child_start
                    while cursor < index:
                        item_indent, item_text, item_line = lines[cursor]
                        if item_indent != indent + 4 or item_text.strip() != ITEM_KEY + ":":
                            raise GenericSurfaceError(
                                "%s line %d: expected item:" % (self.module_id, item_line)
                            )
                        cursor += 1
                        item_start = cursor
                        while cursor < index and lines[cursor][0] > indent + 4:
                            cursor += 1
                        items.append(self._parse_mapping(lines, item_start, cursor, indent + 8, ctx))
                    result[key] = items
                elif key in OP_BLOCK_KEYS or self._looks_like_op(first_text):
                    block = ctx.block
                    ctx.block += 1
                    try:
                        result[key] = block_codec.parse_operations(
                            lines,
                            child_start,
                            index,
                            first_indent,
                            codec=ctx.codec,
                            module=self.module_id,
                            record=ctx.record_index,
                            record_name=ctx.record_name,
                            block=block,
                        )
                    except block_codec.BlockSurfaceError as exc:
                        raise GenericSurfaceError("%s: %s" % (self.module_id, exc)) from exc
                else:
                    result[key] = self._parse_mapping(lines, child_start, index, indent + 4, ctx)
                continue
            key, separator, raw = text.partition("=")
            key, raw = key.strip(), raw.strip()
            if not separator:
                raise GenericSurfaceError(
                    "%s line %d: expected `field = value` or `field:`" % (self.module_id, line_no)
                )
            key = self._original_key(key)
            if (self.module_id, key) in RAW_FIELDS:
                if raw.startswith('"'):
                    value: Any = json.loads(raw)
                else:
                    value = conformance.Raw(raw)
                if key in result:
                    raise GenericSurfaceError(
                        "%s line %d: duplicate field %r" % (self.module_id, line_no, key)
                    )
                result[key] = value
                index += 1
                continue
            if key in result:
                raise GenericSurfaceError(
                    "%s line %d: duplicate field %r" % (self.module_id, line_no, key)
                )
            if key in OP_BLOCK_KEYS and raw == "[]":
                ctx.block += 1
                result[key] = []
            else:
                result[key] = self._parse_inline(raw, ctx)
            index += 1
        return result

    def parse_document(
        self,
        text: str,
        *,
        schema_dir: Optional[str] = None,
        codec: Optional[operands.OperandCodec] = None,
    ) -> Dict[str, Any]:
        if schema_dir:
            self.schema_dir = Path(schema_dir)
            self._schema = None
        lines = Parser(text).lines
        if not lines:
            raise GenericSurfaceError("empty Teke source")
        if lines[0][0] != 0 or lines[0][1] != "%s:" % self.module_id:
            raise GenericSurfaceError(
                "%s line %d: expected `%s:` section" % (self.module_id, lines[0][2], self.module_id)
            )
        codec = codec or operands.OperandCodec()
        payload_mode, uses_identity = self._layout()

        records: List[Dict[str, Any]] = []
        index = 1
        while index < len(lines):
            indent, line_text, line_no = lines[index]
            if indent != 4 or not line_text.endswith(":"):
                raise GenericSurfaceError(
                    "%s line %d: expected record id followed by ':'" % (self.module_id, line_no)
                )
            name = line_text[:-1].strip()
            index += 1
            body_start = index
            while index < len(lines) and lines[index][0] > 4:
                index += 1
            ctx = _Context(self.module_id, codec, len(records), name)
            if self.module_id == "scripts":
                if body_start >= index:
                    fields = {"operations": []}
                elif lines[body_start][1].strip() == "operations:" or lines[body_start][1].startswith("operations ="):
                    fields = self._parse_mapping(lines, body_start, index, 8, ctx)
                else:
                    try:
                        operations = block_codec.parse_operations(
                            lines, body_start, index, 8,
                            codec=ctx.codec, module=self.module_id,
                            record=len(records), record_name=name, block=0,
                        )
                    except block_codec.BlockSurfaceError as exc:
                        raise GenericSurfaceError("%s: %s" % (self.module_id, exc)) from exc
                    fields = {"operations": operations}
            else:
                fields = self._parse_mapping(lines, body_start, index, 8, ctx) if body_start < index else {}
            semantic = _ir_for(
                self.module_id, fields, payload_mode, uses_identity, name, len(records)
            )
            self._finalize_ir(semantic, codec)
            record: Dict[str, Any] = {"semantic": semantic}
            if uses_identity:
                record["identity"] = {
                    "domain": "native",
                    "namespace": self.module_id,
                    "name": name,
                    "build_index": len(records),
                }
            records.append(record)

        if not records:
            raise GenericSurfaceError("%s section has no records" % self.module_id)

        document = {
            "ir_version": "1.0.0",
            "module_id": self.module_id,
            "records": [],
            "preservation": {
                "source_path": "<teke>/%s.teke" % self.module_id,
                "source_filename": "%s.teke" % self.module_id,
                "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "source_encoding": "utf-8",
                "line_ending": "CRLF" if "\r\n" in text else "LF",
                "reader_version": "1.0.0",
                "source_format_version": "teke-generic-0.2",
                "sidecar_files": [],
                "diagnostics": ["Generic schema-driven surface; refine with a module profile."],
            },
        }
        for position, record in enumerate(records):
            record["preservation"] = {
                "source_record": None,
                "source_line": None,
                "source_record_index": position,
                "raw_tokens": [],
                "unavailable_fields": [],
                "notes": ["Created from generic schema-driven Teke."],
            }
            document["records"].append(record)
        return document
