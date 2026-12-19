# -*- coding: utf-8 -*-
"""Closure graph queries."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Mapping, Set


def _key(graph: Mapping[str, Any], key: str) -> str:
    return key


def _adjacency(graph: Mapping[str, Any]):
    forward = defaultdict(list)
    reverse = defaultdict(list)
    for edge in graph.get("edges") or []:
        forward[edge["source"]].append(edge["target"])
        reverse[edge["target"]].append(edge["source"])
    return forward, reverse


def references(graph: Mapping[str, Any], key: str) -> List[str]:
    forward, _reverse = _adjacency(graph)
    return sorted(set(forward.get(key, [])))


def referenced_by(graph: Mapping[str, Any], key: str) -> List[str]:
    _forward, reverse = _adjacency(graph)
    return sorted(set(reverse.get(key, [])))


def closure(graph: Mapping[str, Any], key: str, *, direction: str = "forward") -> List[str]:
    if direction not in ("forward", "reverse"):
        raise ValueError("direction must be forward or reverse")
    forward, reverse = _adjacency(graph)
    adjacency = forward if direction == "forward" else reverse
    seen: Set[str] = set()
    queue = deque([key])
    result: List[str] = []
    while queue:
        current = queue.popleft()
        for item in adjacency.get(current, []):
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
            queue.append(item)
    return sorted(result)


def node_bytes(graph: Mapping[str, Any], key: str) -> Dict[str, Any]:
    for node in graph.get("nodes") or []:
        if node.get("key") == key:
            return dict(node)
    return {}


__all__ = ["references", "referenced_by", "closure", "node_bytes"]
