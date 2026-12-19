# -*- coding: utf-8 -*-
"""Canonical IR v1 <-> structural Teke bridge.

This bridge serializes only Canonical IR identity + semantic data. Preservation
is deliberately not emitted as Teke source. Resource build indices and
Operation modifiers receive explicit Teke-side representations and are folded
back into the current Canonical IR v1 envelope on import.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    from lang.parse import Parser
    from lang.tokens import (
        Atom, ListExpr, MapExpr, QuickString, GlobalVariable, LocalVariable,
        BuiltinCall, CallExpr, AttrExpr, IndexExpr, UnaryExpr, BinaryExpr,
        RangeExpr, tokenize, TekeSyntaxError,
    )
except ImportError:  # package import when `teke.src` is on sys.path
    from .lang.parse import Parser
    from .lang.tokens import (
        Atom, ListExpr, MapExpr, QuickString, GlobalVariable, LocalVariable,
        BuiltinCall, CallExpr, AttrExpr, IndexExpr, UnaryExpr, BinaryExpr,
        RangeExpr, tokenize, TekeSyntaxError,
    )

IR_VERSION = "1.0.0"
BRIDGE_VERSION = "0.1.0"
MODULES = (
    "animations", "dialogs", "factions", "game_menus", "info_pages", "items",
    "map_icons", "meshes", "mission_templates", "parties", "party_templates",
    "particle_systems", "postfx_params", "presentations", "quests", "scenes",
    "scene_props", "scripts", "simple_triggers", "skills", "skins", "sounds",
    "strings", "tableaus", "tracks", "troops", "triggers",
)

class TekeIRBridgeError(ValueError):
    pass


def _quote(value: str) -> str:
    # Teke's string lexer supports JSON-compatible common escapes. Keep Unicode
    # literal to avoid unnecessary escape expansion in readable source.
    return json.dumps(value, ensure_ascii=False)


@lru_cache(maxsize=1)
def _operation_source_aliases():
    root = Path(__file__).resolve().parents[2]
    ir_root = root / "ir" if (root / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else root
    profile_path = ir_root / "build" / "operation_profile_v0.4.json.gz"
    if not profile_path.is_file(): profile_path = root / "teke" / "catalogue" / "operation_profile_v0.4.json.gz"
    if not profile_path.is_file():
        return {}
    profile = json.loads(gzip.open(profile_path, "rt", encoding="utf-8").read())
    aliases = {}
    for definition in profile.get("operation_definitions", []):
        canonical = definition.get("canonical_name")
        if not canonical:
            continue
        for item in definition.get("intrinsic_modifiers_by_source", []):
            source_name = item.get("source_name")
            mods = item.get("modifiers", {})
            if source_name:
                aliases[source_name] = (canonical, bool(mods.get("negated")), bool(mods.get("this_or_next")))
    return aliases


def _split_modifiers(opcode: str) -> Tuple[str, List[str]]:
    if not isinstance(opcode, str):
        raise TekeIRBridgeError("Operation.opcode must be a string")
    parts = opcode.split("|")
    mods: List[str] = []
    while len(parts) > 1 and parts[0] in ("neg", "this_or_next"):
        mod = parts.pop(0)
        if mod not in mods:
            mods.append(mod)
    core = "|".join(parts)
    # Compatibility with the pre-canonical TXT reader spelling.
    m = re.match(r"^modifier:0x([0-9a-fA-F]+):(.*)$", core)
    if m:
        bits = int(m.group(1), 16)
        if bits & 0x80000000 and "neg" not in mods: mods.append("neg")
        if bits & 0x40000000 and "this_or_next" not in mods: mods.append("this_or_next")
        unknown = bits & ~0xC0000000
        if unknown: mods.append("raw_bits_0x%08x" % bits)
        core = m.group(2)
    alias = _operation_source_aliases().get(core)
    if alias:
        canonical, alias_neg, alias_ton = alias
        if alias_neg and "neg" not in mods: mods.append("neg")
        if alias_ton and "this_or_next" not in mods: mods.append("this_or_next")
        core = canonical
    return core, mods


def _join_modifiers(opcode: str, modifiers: Any) -> str:
    if not isinstance(opcode, str):
        raise TekeIRBridgeError("Teke Operation.opcode must be a string")
    if modifiers is None:
        modifiers = []
    if not isinstance(modifiers, list) or any(not isinstance(x, str) for x in modifiers):
        raise TekeIRBridgeError("Teke Operation.modifiers must be a list of strings")
    prefix = []
    raw_bits = 0
    for mod in modifiers:
        if mod == "neg":
            if mod not in prefix: prefix.append(mod)
        elif mod == "this_or_next":
            if mod not in prefix: prefix.append(mod)
        elif mod.startswith("raw_bits_0x") and re.fullmatch(r"raw_bits_0x[0-9a-f]+", mod):
            raw_bits |= int(mod[len("raw_bits_"):], 16)
        else:
            raise TekeIRBridgeError("unknown Operation modifier: %s" % mod)
    alias = _operation_source_aliases().get(opcode)
    if alias:
        opcode, alias_neg, alias_ton = alias
        if alias_neg and "neg" not in prefix: prefix.append("neg")
        if alias_ton and "this_or_next" not in prefix: prefix.append("this_or_next")
    if raw_bits:
        if "neg" in prefix: raw_bits |= 0x80000000
        if "this_or_next" in prefix: raw_bits |= 0x40000000
        return "modifier:0x%08x:%s" % (raw_bits, opcode)
    return "|".join(prefix + [opcode]) if prefix else opcode


def _is_resource_ref(value: Dict[str, Any]) -> bool:
    keys = set(value)
    return {"domain", "namespace", "name"}.issubset(keys) and keys.issubset(
        {"domain", "namespace", "name", "build_index"}
    )


def _to_teke_value(value: Any) -> Any:
    if isinstance(value, list):
        return [_to_teke_value(x) for x in value]
    if isinstance(value, dict):
        if _is_resource_ref(value):
            stable = {k: value[k] for k in ("domain", "namespace", "name")}
            out = {"$resource_ref": stable}
            if "build_index" in value:
                out["$binding"] = {"build_index": value["build_index"]}
            return out
        if {"opcode", "parameters", "source_order"}.issubset(value) and set(value).issubset(
            {"opcode", "parameters", "source_order"}
        ):
            core, modifiers = _split_modifiers(value["opcode"])
            return {
                "$operation": {
                    "opcode": core,
                    "modifiers": modifiers,
                    "parameters": _to_teke_value(value["parameters"]),
                    "source_order": value["source_order"],
                }
            }
        return {str(k): _to_teke_value(v) for k, v in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        raise TekeIRBridgeError("non-finite numbers are not valid Canonical IR JSON values")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TekeIRBridgeError("unsupported Canonical IR value type: %s" % type(value).__name__)


def _from_teke_value(value: Any) -> Any:
    if isinstance(value, list):
        return [_from_teke_value(x) for x in value]
    if isinstance(value, dict):
        if "$resource_ref" in value:
            if set(value) - {"$resource_ref", "$binding"}:
                raise TekeIRBridgeError("invalid Teke ResourceRef wrapper")
            stable = value["$resource_ref"]
            if not isinstance(stable, dict) or not {"domain", "namespace", "name"}.issubset(stable):
                raise TekeIRBridgeError("Teke ResourceRef requires domain, namespace and name")
            result = dict(stable)
            binding = value.get("$binding")
            if binding is not None:
                if not isinstance(binding, dict) or set(binding) != {"build_index"}:
                    raise TekeIRBridgeError("Teke ResourceRef binding must contain only build_index")
                result["build_index"] = binding["build_index"]
            return result
        if "$operation" in value:
            if set(value) != {"$operation"} or not isinstance(value["$operation"], dict):
                raise TekeIRBridgeError("invalid Teke Operation wrapper")
            op = value["$operation"]
            required = {"opcode", "modifiers", "parameters", "source_order"}
            if set(op) != required:
                raise TekeIRBridgeError("Teke Operation requires opcode, modifiers, parameters, source_order")
            return {
                "opcode": _join_modifiers(op["opcode"], op["modifiers"]),
                "parameters": _from_teke_value(op["parameters"]),
                "source_order": op["source_order"],
            }
        return {k: _from_teke_value(v) for k, v in value.items()}
    return value


def _emit_value(value: Any, depth: int = 0) -> str:
    pad = "    " * depth
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _quote(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TekeIRBridgeError("non-finite float")
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_emit_value(x, depth + 1) for x in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(_quote(str(key)) + ": " + _emit_value(item, depth + 1) for key, item in value.items()) + "}"
    raise TekeIRBridgeError("unsupported Teke value type: %s" % type(value).__name__)


def _record_heading(record: Dict[str, Any], index: int) -> str:
    identity = record.get("identity") or {}
    semantic = record.get("semantic") or {}
    candidate = identity.get("name") if isinstance(identity, dict) else None
    if not candidate and isinstance(semantic, dict):
        ref = semantic.get("id")
        if isinstance(ref, dict):
            candidate = ref.get("name")
    if not candidate:
        candidate = "record_%06d" % index
    return str(candidate)


def _project_root() -> Path:
    # Layout in the distributed source package is <root>/ir/schemas/v1.
    # Some historical working trees used <root>/schemas/v1; support both.
    return Path(__file__).resolve().parents[2]


def _default_schema_dir() -> Path:
    root = _project_root()
    candidates = (root / "ir" / "schemas" / "v1", root / "schemas" / "v1")
    for candidate in candidates:
        if (candidate / "module_registry.json").is_file():
            return candidate
    raise TekeIRBridgeError(
        "Canonical IR schemas not found; checked: " + ", ".join(str(x) for x in candidates)
    )


def emit_ir_document(document: Dict[str, Any], *, schema_dir: str | Path | None = None) -> str:
    _validate_document(document, Path(schema_dir) if schema_dir is not None else _default_schema_dir())
    module_id = document.get("module_id")
    if module_id not in MODULES:
        raise TekeIRBridgeError("unsupported module_id: %r" % module_id)
    records = document.get("records")
    if not isinstance(records, list):
        raise TekeIRBridgeError("IR records must be an array")
    lines = [module_id + ":"]
    seen = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict) or not isinstance(record.get("semantic"), dict):
            raise TekeIRBridgeError("%s record %d must contain semantic object" % (module_id, index))
        heading = _record_heading(record, index)
        if heading in seen:
            heading = "%s__%06d" % (heading, index)
        seen.add(heading)
        lines.append("    " + heading + ":")
        identity = record.get("identity")
        if identity is not None:
            if not isinstance(identity, dict):
                raise TekeIRBridgeError("%s record %d identity must be an object" % (module_id, index))
            stable = {k: identity[k] for k in ("domain", "namespace", "name") if k in identity}
            lines.append("        identity = " + _emit_value(_to_teke_value(stable), 2))
            if "build_index" in identity:
                lines.append("        binding = " + _emit_value({"build_index": identity["build_index"]}, 2))
        lines.append("        semantic = " + _emit_value(_to_teke_value(record["semantic"]), 2))
    return "\n".join(lines) + "\n"


def _ast_to_value(node: Any) -> Any:
    if isinstance(node, Atom):
        if node.kind == "string":
            return node.value
        if node.kind == "number":
            return node.value
        if node.value == "true":
            return True
        if node.value == "false":
            return False
        if node.value in ("null", "None"):
            return None
        return {"$symbol": node.value}
    if isinstance(node, ListExpr):
        return [_ast_to_value(x) for x in node.items]
    if isinstance(node, MapExpr):
        return {str(k): _ast_to_value(v) for k, v in node.items}
    if isinstance(node, QuickString):
        return {"$quick_string": node.value}
    if isinstance(node, GlobalVariable):
        return {"$variable": {"scope": "global", "name": node.name}}
    if isinstance(node, LocalVariable):
        return {"$variable": {"scope": "local", "name": node.name}}
    if isinstance(node, BuiltinCall):
        return {"$call": node.name, "args": [_ast_to_value(x) for x in node.args]}
    if isinstance(node, CallExpr):
        callee = _ast_to_value(node.callee)
        return {"$call": callee, "args": [_ast_to_value(x) for x in node.args]}
    if isinstance(node, AttrExpr):
        return {"$attribute": [_ast_to_value(node.object), node.name]}
    if isinstance(node, IndexExpr):
        return {"$index": [_ast_to_value(node.object), [_ast_to_value(x) for x in node.indices]]}
    if isinstance(node, UnaryExpr):
        inner = _ast_to_value(node.value)
        if node.op in ("-", "+") and isinstance(inner, (int, float)) and not isinstance(inner, bool):
            return -inner if node.op == "-" else inner
        return {"$unary": {"op": node.op, "value": inner}}
    if isinstance(node, BinaryExpr):
        return {"$binary": {"op": node.op, "left": _ast_to_value(node.left), "right": _ast_to_value(node.right)}}
    if isinstance(node, RangeExpr):
        return {"$range": {"lower": _ast_to_value(node.lower), "upper": _ast_to_value(node.upper), "exclusive": node.exclusive}}
    raise TekeIRBridgeError("unsupported Teke AST value: %s" % type(node).__name__)


@lru_cache(maxsize=64)
def _schema_validator(schema_path_text: str):
    import fastjsonschema
    schema = json.loads(Path(schema_path_text).read_text(encoding="utf-8"))
    return fastjsonschema.compile(schema)


def _validate_document(document: Dict[str, Any], schema_dir: Path) -> None:
    try:
        schema_path = schema_dir / (document["module_id"] + ".schema.json")
        _schema_validator(str(schema_path.resolve()))(document)
    except Exception as exc:
        raise TekeIRBridgeError("Canonical IR schema validation failed: %s" % exc) from exc


def parse_teke_document(source: str, *, schema_dir: str | Path) -> Dict[str, Any]:
    parser = Parser(source)
    if not parser.lines:
        raise TekeIRBridgeError("empty Teke module")
    first_indent, first_text, first_line = parser.lines[0]
    module_id = first_text[:-1].strip() if first_text.endswith(":") else ""
    if first_indent != 0 or module_id not in MODULES:
        raise TekeIRBridgeError("line %d: expected a supported module section header" % first_line)
    records: List[Dict[str, Any]] = []
    current = None
    seen_fields = set()
    for indent, text, line in parser.lines[1:]:
        if indent == 0:
            raise TekeIRBridgeError("line %d: multiple top-level sections are not supported in one module document" % line)
        if indent == 4:
            if not text.endswith(":"):
                raise TekeIRBridgeError("line %d: expected record identifier followed by ':'" % line)
            if current is not None:
                records.append(current)
            current = {"_heading": text[:-1].strip(), "_line": line, "_fields": {}}
            seen_fields = set()
            continue
        if indent == 8:
            if current is None:
                raise TekeIRBridgeError("line %d: field outside a record" % line)
            if "=" not in text:
                raise TekeIRBridgeError("line %d: expected field = expression" % line)
            key, expr = text.split("=", 1)
            key, expr = key.strip(), expr.strip()
            if key not in ("identity", "binding", "semantic"):
                raise TekeIRBridgeError("line %d: unsupported structural field %r" % (line, key))
            if key in seen_fields:
                raise TekeIRBridgeError("line %d: duplicate field %r" % (line, key))
            seen_fields.add(key)
            try:
                # The IR emitter writes JSON-compatible Teke value literals.
                # Decode those directly (linear-time C JSON parser) instead of
                # tokenizing enormous nested maps/lists such as troop inventories.
                # Non-JSON Teke expressions still go through the real Teke parser.
                try:
                    current["_fields"][key] = json.loads(expr)
                except (json.JSONDecodeError, TypeError):
                    node = parser.expr(tokenize(expr, line), line)
                    current["_fields"][key] = _ast_to_value(node)
            except Exception as exc:
                raise TekeIRBridgeError("line %d: invalid %s expression: %s" % (line, key, exc)) from exc
            continue
        raise TekeIRBridgeError("line %d: expected indentation 4 (record) or 8 (field), got %d" % (line, indent))
    if current is not None:
        records.append(current)

    ir_records = []
    for index, item in enumerate(records):
        fields = item["_fields"]
        if "semantic" not in fields or not isinstance(fields["semantic"], dict):
            raise TekeIRBridgeError("record %d must contain semantic = {...}" % index)
        rec: Dict[str, Any] = {"semantic": _from_teke_value(fields["semantic"])}
        if "identity" in fields:
            identity = _from_teke_value(fields["identity"])
            if not isinstance(identity, dict):
                raise TekeIRBridgeError("record %d identity must be a map" % index)
            identity = dict(identity)
            binding = fields.get("binding")
            if binding is not None:
                if not isinstance(binding, dict) or set(binding) != {"build_index"}:
                    raise TekeIRBridgeError("record %d binding must contain build_index only" % index)
                identity["build_index"] = binding["build_index"]
            rec["identity"] = identity
        elif "binding" in fields:
            raise TekeIRBridgeError("record %d has binding without identity" % index)
        rec["preservation"] = {
            "source_record": None,
            "source_line": item["_line"],
            "source_record_index": index,
            "raw_tokens": [],
            "unavailable_fields": [],
            "notes": ["Created from structural Teke; no MS/TXT source snapshot is implied."],
        }
        ir_records.append(rec)

    raw = source.encode("utf-8")
    document = {
        "ir_version": IR_VERSION,
        "module_id": module_id,
        "records": ir_records,
        "preservation": {
            "source_path": "<teke>/%s.teke" % module_id,
            "source_filename": module_id + ".teke",
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "source_encoding": "utf-8",
            "line_ending": "CRLF" if "\r\n" in source else "LF",
            "reader_version": IR_VERSION,
            "source_format_version": "teke-structural-%s" % BRIDGE_VERSION,
            "sidecar_files": [],
            "diagnostics": ["Teke bridge imports semantic fields only; source Preservation is not reconstructed."],
        },
    }
    _validate_document(document, Path(schema_dir))
    return document


def parse_teke_documents(source: str, *, schema_dir: str | Path) -> List[Dict[str, Any]]:
    """Parse a physical Teke file containing one or more module sections.

    Compatibility helper for reading a physical file with several module
    sections; retained while this bridge is merged into the translators.
    """
    parser = Parser(source)
    if not parser.lines:
        return []
    source_lines = source.splitlines(keepends=True)
    starts = [line for indent, text, line in parser.lines if indent == 0]
    if not starts:
        raise TekeIRBridgeError("Teke file contains no module section")
    # Any non-comment content before the first root section is invalid.
    prefix = "".join(source_lines[:starts[0] - 1])
    if any(line.strip() and not line.lstrip().startswith("#") for line in prefix.splitlines()):
        raise TekeIRBridgeError("content before first module section")
    documents = []
    for index, start in enumerate(starts):
        end = starts[index + 1] - 1 if index + 1 < len(starts) else len(source_lines)
        chunk = "".join(source_lines[start - 1:end])
        if chunk.strip():
            documents.append(parse_teke_document(chunk, schema_dir=schema_dir))
    module_ids = [doc["module_id"] for doc in documents]
    if len(module_ids) != len(set(module_ids)):
        raise TekeIRBridgeError("a physical Teke file cannot repeat a module section")
    return documents


def roundtrip_semantic(document: Dict[str, Any], *, schema_dir: str | Path) -> Dict[str, Any]:
    """Emit then parse; returns the reconstructed IR document."""
    return parse_teke_document(emit_ir_document(document), schema_dir=schema_dir)


def load_ir_document(path: str | Path, *, project_root: str | Path | None = None, schema_dir: str | Path | None = None) -> Dict[str, Any]:
    """Load Canonical IR v1 from JSON or TIRB 0.2 without exposing storage details upstream."""
    from tirb.io import load_document

    document = load_document(path, root=project_root)
    if schema_dir is not None:
        _validate_document(document, Path(schema_dir))
    return document


def save_ir_document(
    document: Dict[str, Any],
    path: str | Path,
    *,
    project_root: str | Path | None = None,
    tirb_backend: str = "auto",
) -> Dict[str, Any]:
    """Persist Canonical IR v1; TIRB is the preferred binary storage format.

    ``auto`` currently selects the authoritative Python writer. The C11 writer
    has a lower-level ABI but is not yet wired to the Canonical IR object model;
    requesting it explicitly therefore fails rather than silently falling back.
    """
    from tirb.io import save_document

    return save_document(document, path, root=project_root, backend=tirb_backend)


__all__ = [
    "TekeIRBridgeError", "emit_ir_document", "parse_teke_document",
    "parse_teke_documents", "roundtrip_semantic", "load_ir_document",
    "save_ir_document",
]
