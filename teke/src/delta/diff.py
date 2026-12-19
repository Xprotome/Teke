# -*- coding: utf-8 -*-
"""Semantic diff for Canonical IR directories."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from collections import Counter
from typing import Any, Dict, List, Mapping, Tuple


def _load_dir(path: Path) -> Dict[str, Dict[str, Any]]:
    docs = {}
    for file in sorted(Path(path).glob("*.ir.json")):
        doc = json.loads(file.read_text(encoding="utf-8"))
        docs[str(doc.get("module_id"))] = doc
    return docs


def _record_name(record: Mapping[str, Any], index: int) -> str:
    identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
    name = identity.get("name") if isinstance(identity, Mapping) else None
    return str(name if name is not None else "record_%06d" % index)


def _record_key(record: Mapping[str, Any], index: int, seen: Counter) -> Tuple[str, int]:
    name = _record_name(record, index)
    seen[name] += 1
    return name, seen[name]


def _hash(record: Mapping[str, Any]) -> str:
    payload = json.dumps(
        {"identity": record.get("identity"), "semantic": record.get("semantic")},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _records(doc: Mapping[str, Any]) -> Tuple[Dict[Tuple[str, int], Mapping[str, Any]], List[List[Any]]]:
    seen = Counter()
    result = {}
    order = []
    for i, record in enumerate(doc.get("records") or []):
        key = _record_key(record, i, seen)
        result[key] = record
        order.append(list(key))
    return result, order


def diff_documents(left: Mapping[str, Any], right: Mapping[str, Any]) -> Dict[str, Any]:
    old, _left_order = _records(left)
    new, right_order = _records(right)
    added = []
    removed = []
    changed = []
    for key, record in new.items():
        if key not in old:
            added.append({"key": list(key), "record": record})
        elif _hash(old[key]) != _hash(record):
            changed.append(
                {
                    "key": list(key),
                    "left_hash": _hash(old[key]),
                    "right_hash": _hash(record),
                    "record": record,
                }
            )
    for key in old:
        if key not in new:
            removed.append({"key": list(key)})
    return {
        "module_id": str(right.get("module_id") or left.get("module_id")),
        "left_present": bool(left),
        "right_present": bool(right),
        "added": added,
        "removed": removed,
        "changed": changed,
        "right_order": right_order,
        "right_preservation": right.get("preservation") or {},
    }


def diff_ir_dirs(left_dir: Path, right_dir: Path) -> Dict[str, Any]:
    left = _load_dir(Path(left_dir))
    right = _load_dir(Path(right_dir))
    modules = {}
    for module in sorted(set(left) | set(right)):
        modules[module] = diff_documents(left.get(module, {}), right.get(module, {}))
    return {"modules": modules}


__all__ = ["diff_ir_dirs", "diff_documents"]
