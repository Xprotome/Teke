# -*- coding: utf-8 -*-
"""Strict, fail-closed Native TXT -> Canonical IR v1 entry point.

All 27 canonical module IDs have module-specific strict format readers.
Strict syntax/schema validation is deliberately reported separately from
semantic normalization and build-index resolution; a parsed compiled index is
never silently promoted to a stable ResourceRef identity.
"""
from __future__ import annotations
import hashlib, json, base64
from functools import lru_cache
from pathlib import Path
from .native_txt_parsers import PARSERS, TXTFormatError

IR_VERSION = "1.0.0"
_ROOT = Path(__file__).resolve().parents[2]
_IR_ROOT = _ROOT / "ir" if (_ROOT / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else _ROOT
_SCHEMA_DIR = _IR_ROOT / "schemas" / "v1"
REGISTRY = _SCHEMA_DIR / "module_registry.json"
# Explicitly fail closed for legacy implementations whose current parser is known
# to discard semantics or suppress parse failures.
# All 27 module-specific parsers are now registered and pass the current
# Native TXT record-count + IR v1 schema smoke tests.  Semantic limitations
# remain documented in per-record Preservation; malformed input still fails
# closed inside each parser.  Do not reintroduce a blanket module blocklist.
BLOCKED_UNTIL_STRICT = {}

class StrictTXTError(ValueError): pass
class SemanticCoverageError(StrictTXTError): pass

def _load_registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


@lru_cache(maxsize=64)
def _schema_validator(module_id):
    import fastjsonschema
    schema_path=_SCHEMA_DIR / (module_id + ".schema.json")
    schema=json.loads(schema_path.read_text(encoding="utf-8"))
    return fastjsonschema.compile(schema)

def _detect_encoding(raw):
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try: raw.decode(enc); return enc
        except UnicodeDecodeError: pass
    raise StrictTXTError("TXT encoding is not valid UTF-8/CP1252")

def _line_ending(raw):
    crlf=raw.count(b"\r\n"); lf=raw.count(b"\n")-crlf; cr=raw.count(b"\r")-crlf
    kinds=sum(x>0 for x in (crlf,lf,cr))
    return "unknown" if kinds==0 else ("mixed" if kinds>1 else ("CRLF" if crlf else "LF" if lf else "CR"))

def inspect_source(path):
    path=Path(path); raw=path.read_bytes(); enc=_detect_encoding(raw)
    return {"source_path":str(path),"source_filename":path.name,"source_sha256":hashlib.sha256(raw).hexdigest(),"source_encoding":enc,"line_ending":_line_ending(raw),"reader_version":IR_VERSION,"source_format_version":None,"sidecar_files":[],"diagnostics":[]}

def resolve_compiled_index_names(records, name_resolver):
    """把 records 中所有 compiled-index-N 的 ref name 用 resolver 提供的真实名字替换。

    只处理 identity 和 semantic 里的 ref 结构（含 domain/namespace/name/build_index 四个键）。
    name_resolver: callable(namespace: str) -> list[str]，返回该 namespace 按 build_index 排序的名字列表。
    幂等：name 不是 compiled-index- 开头时不改动。
    """
    for record in records:
        for holder_key in ("identity", "semantic"):
            holder = record.get(holder_key)
            if isinstance(holder, dict):
                _resolve_compiled_refs(holder, name_resolver)


def _resolve_compiled_refs(value, name_resolver):
    if isinstance(value, dict):
        if ({"domain", "namespace", "name", "build_index"} <= value.keys()
            and isinstance(value.get("name"), str)
            and value["name"].startswith("compiled-index-")
            and isinstance(value.get("build_index"), int)):
            namespace = value.get("namespace")
            index = value["build_index"]
            names = name_resolver(namespace) if namespace else []
            if 0 <= index < len(names) and names[index]:
                value["name"] = names[index]
        for v in value.values():
            _resolve_compiled_refs(v, name_resolver)
    elif isinstance(value, list):
        for item in value:
            _resolve_compiled_refs(item, name_resolver)


def _semantic_fingerprint(records):
    projection=[{"identity":r.get("identity"),"semantic":r.get("semantic")} for r in records]
    payload=json.dumps(projection,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()

def _default_parser(module_dir, entry):
    module_id = entry["module_id"]
    parser = PARSERS.get(module_id)
    if parser is None:
        raise SemanticCoverageError("No module-specific strict parser registered for %s." % module_id)
    try:
        parsed = parser(module_dir, entry)
    except TXTFormatError as exc:
        raise StrictTXTError(str(exc)) from exc
    extra = {}
    if module_id == "sounds":
        records, version, samples = parsed
        extra["sound_samples"] = samples
    elif len(parsed) == 3:
        records, version, extra = parsed
    else:
        records, version = parsed
    return records, version, extra

def txt_to_ir(module_dir, module_id, *, parser=None, allow_unverified=False, name_resolver=None):
    module_dir=Path(module_dir); reg=_load_registry(); ids=set(reg["canonical_module_ids"])
    module_id=reg.get("module_aliases",{}).get(module_id,module_id)
    if module_id not in ids: raise StrictTXTError("unknown canonical module_id: %s" % module_id)
    entry=next(x for x in reg["modules"] if x["module_id"]==module_id)
    candidates=[entry.get("txt_file")]+entry.get("auxiliary_txt_files",[])
    paths=[module_dir/n for n in candidates if n and (module_dir/n).is_file()]
    if not paths: raise StrictTXTError("required TXT input missing for %s; expected %s" % (module_id, candidates))
    if parser is None:
        records, format_version, extra = _default_parser(module_dir, entry)
    else:
        parsed = parser(module_dir, entry)
        if isinstance(parsed, tuple):
            records, format_version = parsed[:2]
            extra = parsed[2] if len(parsed) > 2 else {}
        else:
            raise StrictTXTError("custom parser must return (records, format_version[, extra])")
    if not isinstance(records, list):
        raise StrictTXTError("parser must return a record list")
    source_meta=[inspect_source(p) for p in paths]
    primary=source_meta[0]
    primary_bytes=paths[0].read_bytes()
    preservation={
        "source_path": primary["source_path"],
        "source_filename": primary["source_filename"],
        "source_sha256": primary["source_sha256"],
        "source_encoding": primary["source_encoding"],
        "line_ending": primary["line_ending"],
        "reader_version": IR_VERSION,
        "source_format_version": str(format_version) if format_version is not None else None,
        "sidecar_files": [p.name for p in paths[1:]],
        "diagnostics": [],
        "source_bytes_base64": base64.b64encode(primary_bytes).decode("ascii"),
        "source_bytes_length": len(primary_bytes),
        "semantic_fingerprint": _semantic_fingerprint(records),
    }
    if extra:
        preservation.update(extra)
    if name_resolver is not None:
        resolve_compiled_index_names(records, name_resolver)
    result={"ir_version":IR_VERSION,"module_id":module_id,"records":records,"preservation":preservation}
    try:
        _schema_validator(module_id)(result)
    except Exception as exc:
        raise StrictTXTError("IR v1 schema validation failed for %s: %s" % (module_id, exc)) from exc
    return result
