# -*- coding: utf-8 -*-
"""IR/FST reference graph."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Iterator, List, Mapping, Tuple


def node_key(module: str, name: str) -> str:
    return "%s:%s" % (module, name)


def iter_references(value: Any) -> Iterator[Tuple[str, str]]:
    if isinstance(value, Mapping):
        if {"domain", "namespace", "name"}.issubset(value):
            yield str(value["namespace"]), str(value["name"])
        for item in value.values():
            yield from iter_references(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_references(item)



# Packed operation parameter tags (header_operations.py / OperandCodec).
_TAG_NAMESPACE = {
    3: "strings", 4: "items", 5: "troops", 6: "factions", 7: "quests",
    8: "party_templates", 9: "parties", 10: "scenes", 11: "mission_templates",
    12: "game_menus", 13: "scripts", 14: "particle_systems", 15: "scene_props",
    16: "sounds", 18: "map_icons", 19: "skills", 20: "meshes",
    21: "presentations", 23: "tracks", 24: "tableaus", 25: "animations",
}
_PACKED_BITS = 56
_PACKED_MASK = (1 << _PACKED_BITS) - 1


def iter_operation_references(value: Any) -> Iterator[Tuple[str, int]]:
    """Yield (namespace, build_index) from packed operation parameters."""
    if isinstance(value, Mapping):
        opcode = value.get("opcode")
        params = value.get("parameters")
        if isinstance(opcode, str) and isinstance(params, list):
            for param in params:
                if isinstance(param, bool) or not isinstance(param, int):
                    continue
                tag = param >> _PACKED_BITS
                namespace = _TAG_NAMESPACE.get(tag)
                if namespace is not None:
                    yield namespace, param & _PACKED_MASK
        for child in value.values():
            yield from iter_operation_references(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from iter_operation_references(child)



_SEMANTIC_INT_REFS = {
    "item_index": 4,
    "troop_index": 5,
    "faction": 6,
    "quest": 7,
    "party_template": 8,
    "party": 9,
    "ai_target": 9,
    "scene": 10,
    "mission_template": 11,
    "menu": 12,
    "script": 13,
}


def iter_semantic_int_references(value: Any) -> Iterator[Tuple[int, int]]:
    """Yield (tag, build_index) for semantic fields that embed resource ids.

    Most cross-resource references live in operation parameters, but records
    such as troops inventory entries and party fields also carry integer build
    indices directly in their semantic payload.
    """
    if isinstance(value, Mapping):
        for key, child in value.items():
            tag = _SEMANTIC_INT_REFS.get(key)
            if tag is not None and isinstance(child, int) and not isinstance(child, bool):
                yield tag, child
            yield from iter_semantic_int_references(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from iter_semantic_int_references(child)


def _documents(documents: Any) -> List[Mapping[str, Any]]:
    if isinstance(documents, Mapping):
        return [doc for doc in documents.values() if isinstance(doc, Mapping)]
    return [doc for doc in documents if isinstance(doc, Mapping)]


def build_graph(documents: Any, *, fst: Any = None) -> Dict[str, Any]:
    docs = _documents(documents)
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, str]] = []
    seen_edges = set()
    by_index: Dict[Tuple[str, int], str] = {}
    for doc in docs:
        module = str(doc.get("module_id") or "")
        for index, record in enumerate(doc.get("records") or []):
            identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
            name = identity.get("name") if isinstance(identity, Mapping) else None
            if not name:
                continue
            build_index = identity.get("build_index") if isinstance(identity, Mapping) else index
            if not isinstance(build_index, int):
                build_index = index
            by_index[(module, build_index)] = node_key(module, str(name))
    for doc in docs:
        module = str(doc.get("module_id") or "")
        for record in doc.get("records") or []:
            identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
            name = identity.get("name") if isinstance(identity, Mapping) else None
            if not name:
                continue
            key = node_key(module, str(name))
            nodes.setdefault(
                key,
                {
                    "key": key,
                    "module": module,
                    "name": str(name),
                    "build_index": identity.get("build_index")
                    if isinstance(identity, Mapping)
                    else None,
                },
            )
            referenced = list(iter_references(record.get("semantic")))
            for namespace, target_name in referenced:
                target = node_key(namespace, target_name)
                nodes.setdefault(
                    target,
                    {"key": target, "module": namespace, "name": target_name, "build_index": None},
                )
                edge = (key, target)
                if edge not in seen_edges:
                    seen_edges.add(edge)
                    edges.append({"source": key, "target": target})
            for namespace, target_index in iter_operation_references(record.get("semantic")):
                target = by_index.get((namespace, target_index))
                if target is None:
                    continue
                edge = (key, target)
                if edge not in seen_edges:
                    seen_edges.add(edge)
                    edges.append({"source": key, "target": target})
            for tag, target_index in iter_semantic_int_references(record.get("semantic")):
                namespace = _TAG_NAMESPACE.get(tag)
                if namespace is None:
                    continue
                target = by_index.get((namespace, target_index))
                if target is None:
                    continue
                edge = (key, target)
                if edge not in seen_edges:
                    seen_edges.add(edge)
                    edges.append({"source": key, "target": target})
    return {
        "nodes": sorted(nodes.values(), key=lambda item: item["key"]),
        "edges": sorted(edges, key=lambda item: (item["source"], item["target"])),
    }


def load_documents(ir_dir) -> List[Dict[str, Any]]:
    from pathlib import Path

    base = Path(ir_dir)
    tirb_files = sorted(base.glob("*.tirb"))
    if tirb_files:
        from tirb.io import load_document
        return [load_document(path) for path in tirb_files]
    import json
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(base.glob("*.ir.json"))]


__all__ = ["node_key", "iter_references", "build_graph", "load_documents"]
