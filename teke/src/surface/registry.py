# -*- coding: utf-8 -*-
"""Confirmed surface forms loaded from catalogue/teke_surface_registry.json."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REGISTRY: Optional[List[dict]] = None
_BY_SOURCE: Dict[str, dict] = {}
_BY_METHOD: Dict[Tuple[str, str], dict] = {}
_BY_ATTR_ASSIGN: Dict[Tuple[str, str], dict] = {}
_BY_ATTR_GET: Dict[Tuple[str, str], dict] = {}
_BY_PREDICATE: Dict[Tuple[str, str], dict] = {}


def _paths():
    here = Path(__file__).resolve()
    roots = [
        here.parents[2] / "catalogue" / "teke_surface_registry.json",
        here.parents[1] / "out" / "teke_surface_registry.json",
        here.parents[2] / "out" / "teke_surface_registry.json",
        Path("out/teke_surface_registry.json"),
    ]
    return roots


def load_registry(force: bool = False) -> List[dict]:
    global _REGISTRY, _BY_SOURCE, _BY_METHOD, _BY_ATTR_ASSIGN, _BY_ATTR_GET, _BY_PREDICATE
    if _REGISTRY is not None and not force:
        return _REGISTRY
    data: List[dict] = []
    for p in _paths():
        if p.is_file():
            payload = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                data = payload.get("rows") or []
            else:
                data = payload
            break
    _REGISTRY = data
    _BY_SOURCE = {}
    _BY_METHOD = {}
    _BY_ATTR_ASSIGN = {}
    _BY_ATTR_GET = {}
    _BY_PREDICATE = {}
    for r in data:
        src = r.get("source_name")
        if src:
            _BY_SOURCE[src] = r
        status = r.get("decision_status") or ""
        form = r.get("form")
        # Index any row with a classified sugar form so lowering can resolve
        # rewrite_required attr/method shapes (e.g. agent.set_x = v) too.
        if form not in ("method", "attr_assign", "attr_get", "slot", "predicate"):
            if status not in ("confirmed_syntax", "normalize_then_confirm"):
                continue
        recv = (r.get("recv") or "").lower()
        if form == "predicate" and recv and r.get("attr"):
            _BY_PREDICATE.setdefault((recv, r["attr"]), r)
        if form == "method" and recv and r.get("method"):
            key = (recv, r["method"])
            # first wins; prefer exact confirmed
            _BY_METHOD.setdefault(key, r)
        if form == "attr_assign" and recv and r.get("attr"):
            attr = r["attr"]
            _BY_ATTR_ASSIGN.setdefault((recv, attr), r)
            # Alias: accept legacy .set_attr = v as well as .attr = v
            if not attr.startswith("set_"):
                _BY_ATTR_ASSIGN.setdefault((recv, "set_" + attr), r)
        if form == "attr_get" and recv and r.get("attr"):
            _BY_ATTR_GET.setdefault((recv, r["attr"]), r)
    return _REGISTRY


def by_source(name: str) -> Optional[dict]:
    load_registry()
    return _BY_SOURCE.get(name)


def resolve_method(recv: str, method: str) -> Optional[dict]:
    load_registry()
    recv = (recv or "").lower()
    method = method or ""
    hit = _BY_METHOD.get((recv, method))
    if hit:
        return hit
    # fuzzy: any concrete receiver with the same method name when unique.
    # Rows whose receiver is the generic ``obj`` placeholder are not concrete
    # receivers and must not shadow a real one (e.g. presentation.is_active
    # must not win over agent.is_active).
    cands = [r for (rv, m), r in _BY_METHOD.items() if m == method and rv != "obj"]
    if len(cands) == 1:
        return cands[0]
    exact = [r for (rv, m), r in _BY_METHOD.items() if m == method and rv == recv]
    return exact[0] if exact else None


def resolve_predicate(recv: str, attr: str) -> Optional[dict]:
    load_registry()
    return _BY_PREDICATE.get(((recv or "").lower(), attr or ""))


def resolve_attr_assign(recv: str, attr: str) -> Optional[dict]:
    load_registry()
    recv = (recv or "").lower()
    attr = attr or ""
    hit = _BY_ATTR_ASSIGN.get((recv, attr))
    if hit:
        return hit
    # Legacy .set_foo = v → foo
    if attr.startswith("set_"):
        return _BY_ATTR_ASSIGN.get((recv, attr[4:]))
    return None


def resolve_attr_get(recv: str, attr: str) -> Optional[dict]:
    load_registry()
    return _BY_ATTR_GET.get(((recv or "").lower(), attr))


def stats() -> Dict[str, int]:
    load_registry()
    return {
        "rows": len(_REGISTRY or []),
        "methods": len(_BY_METHOD),
        "attr_assign": len(_BY_ATTR_ASSIGN),
        "attr_get": len(_BY_ATTR_GET),
        "predicates": len(_BY_PREDICATE),
        "by_source": len(_BY_SOURCE),
    }


# Patterns for free-string probing (tests / tooling)
_RE_METHOD = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\.(?P<method>[A-Za-z_]\w*)\((?P<args>.*)\)$"
)
_RE_ATTR_ASSIGN = re.compile(
    r"^result\s*=\s*(?P<recv>[A-Za-z_]\w*)\.(?P<attr>[A-Za-z_]\w*)(?:\((?P<args>.*)\))?$"
)
_RE_SLOT = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\.slot\[(?P<idx>.+)\](?:\s*(?P<op>==|!=|>=|<=|>|<|=)\s*(?P<val>.+))?$"
)


def parse_method_expr(expr: str):
    expr = (expr or "").strip()
    m = _RE_METHOD.match(expr)
    if not m:
        return None
    args = [a for a in re.split(r"\s+", m.group("args").strip()) if a] if m.group("args").strip() else []
    return m.group("recv"), m.group("method"), args


def parse_attr_get(expr: str):
    expr = (expr or "").strip()
    m = _RE_ATTR_ASSIGN.match(expr)
    if not m:
        return None
    args = []
    if m.group("args") is not None and m.group("args").strip():
        args = [a for a in re.split(r"\s+", m.group("args").strip()) if a]
    return m.group("recv"), m.group("attr"), args
