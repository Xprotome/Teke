# -*- coding: utf-8 -*-
"""Single loader/converter/recognition layer for ``operator_map.csv``.

The CSV is the syntax-sugar source of truth.  It can produce:

* an emission table (``trgt_syn`` / ``params_meta``) used by Teke emitters;
* lowering/registry rows used by ``surface/registry.py``;
* a small reverse matcher used by the canonical Teke parser.
"""
from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_CANDIDATES = (_PROJECT_ROOT / "operator_map.csv", _PROJECT_ROOT / "teke" / "catalogue" / "operator_map.csv")
DEFAULT_CSV = next((candidate for candidate in _DEFAULT_CANDIDATES if candidate.is_file()), _DEFAULT_CANDIDATES[0])
_TABLE_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
_PATTERN_CACHE: Optional[List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = None
_INDEX_CACHE: Optional[Dict[str, List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]]] = None
_COLLISION_CACHE: Optional[set] = None
_FALLBACK_CACHE: Optional[List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = None
_COND_PATTERN_CACHE: Optional[List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = None
_COND_INDEX_CACHE: Optional[Dict[str, List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]]] = None
_LOOP_PATTERN_CACHE: Optional[List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = None
_PRIORITY_CACHE: Dict[int, Tuple[Any, ...]] = {}
_ENTRY_KEYS_CACHE: Dict[int, frozenset] = {}

# Control-flow operations are represented by blocks/prefixes, not by the
# statement surface matcher.
_NON_SUGAR = {
    "try_begin", "else_try", "try_end", "this_or_next", "neg",
}


def _s(value: Any) -> str:
    return "" if value is None else str(value).strip()


@lru_cache(maxsize=4)
def load_rows(path: Path | str | None = None) -> List[Dict[str, str]]:
    source = Path(path) if path is not None else DEFAULT_CSV
    with source.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


@lru_cache(maxsize=4)
def load_table(path: Path | str | None = None) -> Dict[str, Dict[str, str]]:
    return {row["opcode"]: row for row in load_rows(path) if row.get("opcode")}


def decision_status(row: Mapping[str, Any]) -> str:
    review = _s(row.get("syntax_review_decision"))
    status = _s(row.get("decision_status"))
    if review == "confirmed_syntax":
        return "confirmed_syntax"
    if review == "normalize_then_confirm":
        return "normalize_then_confirm"
    if review == "rewrite_required":
        return "rewrite_required"
    if review == "hold_candidate":
        return "candidate"
    if status in ("confirmed_syntax", "manual_override", "override"):
        return "confirmed_syntax"
    if status == "candidate":
        return "candidate"
    if status == "pending":
        return "pending"
    return status or review or "unknown"


def is_emittable(row: Mapping[str, Any]) -> bool:
    return decision_status(row) in ("confirmed_syntax", "normalize_then_confirm")


def _bool(value: str) -> bool:
    return _s(value).lower() == "true"


def _param_names(param_raw: str) -> List[str]:
    raw = _s(param_raw)
    if not raw or raw in ("无", "未在本行声明；需查对应定义"):
        return []
    names = []
    for part in raw.split(","):
        part = part.strip().strip("<>[] ")
        name = re.sub(r"[^\w]+", "_", part).strip("_") or "arg"
        names.append(name)
    return names


def params_meta(row: Mapping[str, Any]) -> List[Dict[str, Any]]:
    annotated = _s(row.get("prmlist_annotated")) or _s(row.get("prmlist"))
    optional = {token for token in _s(row.get("optional")).split() if token}
    names = _param_names(_s(row.get("param_raw")))
    parts = _s(row.get("param_raw")).split(",") if _s(row.get("param_raw")) else []
    result = []
    for token in annotated.split():
        match = re.fullmatch(r"\[?\s*(prm\d+)\s*\]?", token)
        if not match:
            continue
        prm = match.group(1)
        index = int(prm[3:])
        name = names[index] if index < len(names) else "arg%d" % index
        raw = parts[index].strip() if index < len(parts) else prm
        result.append(
            {
                "index": index,
                "name": name,
                "optional": token.startswith("[") or prm in optional,
                "raw": raw,
                "prm": prm,
            }
        )
    return result


def normalize_template(value: str) -> str:
    text = _s(value)
    # The table may contain two equivalent spellings separated by Chinese
    # "或" / "；"; the first is canonical.
    text = re.split(r"\s*(?:；|或)\s*", text, maxsplit=1)[0].strip()
    # ``<prmN>`` remnants in a few rows are placeholders, not literal angles.
    text = re.sub(r"<prm(\d+)>", r"prm\1", text)
    return text


def _template_for(row: Mapping[str, Any]) -> str:
    return normalize_template(_s(row.get("trgt_syn")))


def _unsafe_template(template: str, table: Mapping[str, Mapping[str, Any]]) -> bool:
    """Reject templates whose literal words/numbers collide with operands."""
    if template in _collision_templates(table):
        return True
    # Literal ``result`` and literal numeric indices are valid operand names;
    # they make a template indistinguishable from a more general one.
    return bool(re.search(r"\bresult\b|\b\d+\b", template))


def _is_non_sugar(opcode: str) -> bool:
    return opcode in _NON_SUGAR or opcode.startswith(("try_", "else_try", "end_try"))


def _is_known_opcode(opcode: str) -> bool:
    """Table-only rows are not IR operations; never emit/parse them as such."""
    try:
        from ms.core import OPERATIONS
    except Exception:
        return True
    return opcode in OPERATIONS


def to_runtime(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    result = {}
    for row in rows:
        opcode = _s(row.get("opcode"))
        if not opcode:
            continue
        full = _template_for(row)
        is_cond = _s(row.get("fail")).lower() == "true"
        trgtsyn = full
        cond_syn = ""
        if is_cond and trgtsyn.startswith("? "):
            cond_syn = trgtsyn
            trgtsyn = trgtsyn[2:].strip()
        result[opcode] = {
            "prmlist": _s(row.get("prmlist")),
            "trgtsyn": trgtsyn,
            "cond_syn": cond_syn,
            "optional": _s(row.get("optional")),
            "receiver": _s(row.get("receiver")),
            "result": _s(row.get("result")),
            "fail": is_cond,
            "params_meta": params_meta(row),
            "decision_status": decision_status(row),
            "n_required": int(_s(row.get("n_required")) or 0),
            "varargs": "..." in _s(row.get("prmlist_annotated")) or "..." in _s(row.get("param_raw")),
            "teke_op": _s(row.get("teke_op")),
            "syntax_review_decision": _s(row.get("syntax_review_decision")),
            "confidence": _s(row.get("confidence")),
            "cate": _s(row.get("cate")),
            "subcate": _s(row.get("subcate")),
            "rule": _s(row.get("rule")),
            "expr_raw": _s(row.get("expr_raw")),
            "param_raw": _s(row.get("param_raw")),
            "n_params": int(_s(row.get("n_params")) or 0),
        }
    return result


def to_registry_rows(rows: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Convert CSV rows to the registry schema consumed by surface/lower."""
    import sys

    tools = Path(__file__).resolve().parents[2] / "tools"
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    from build_surface_registry import classify_form, parse_param_arity  # lazy

    result = []
    for index, row in enumerate(rows):
        expr = _s(row.get("expr_raw")) or _template_for(row)
        arity = parse_param_arity(_s(row.get("param_raw")))
        result.append(
            {
                "source_row": index + 2,
                "verification_status": "unverified",
                "param_source": "operator_map.csv",
                "source_name": _s(row.get("opcode")),
                "teke_op": _s(row.get("teke_op")) or _s(row.get("opcode")),
                "display_name": _s(row.get("teke_op")) or _s(row.get("opcode")),
                "expr": expr,
                "sequence_marker": _template_for(row) if _s(row.get("fail")).lower() == "true" else "",
                "decision_status": decision_status(row),
                "xlsx_decision_status": _s(row.get("decision_status")),
                "syntax_review_decision": _s(row.get("syntax_review_decision")),
                "confidence": _s(row.get("confidence")),
                "fail": _s(row.get("fail")),
                "result": _s(row.get("result")),
                "cate": _s(row.get("cate")),
                "target": _s(row.get("subcate")),
                "lhs": _bool(row.get("lhs", "")),
                **arity,
                **classify_form(expr),
            }
        )
    return result


# ---------------------------------------------------------------------------
# Emission helpers
# ---------------------------------------------------------------------------
def split_prefixes(opcode: str) -> Tuple[bool, bool, str]:
    """Return (negated, this_or_next, base_opcode)."""
    parts = opcode.split("|")
    negated = False
    ton = False
    while len(parts) > 1 and parts[0] in ("neg", "this_or_next"):
        modifier = parts.pop(0)
        if modifier == "neg":
            negated = True
        else:
            ton = True
    return negated, ton, "|".join(parts)


def _format_param(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _render_row(
    row: Mapping[str, Any],
    params: List[str],
    *,
    table: Mapping[str, Mapping[str, Any]],
    allow_ambiguous: bool = False,
) -> Optional[str]:
    opcode = str(row.get("opcode") or "")
    if opcode == "call_script":
        if not params:
            return None
        return "call " + " ".join(params)

    template = _template_for(row)
    if not template or "..." in template:
        return None
    if not allow_ambiguous and _unsafe_template(template, table):
        return None
    if "prm" not in template:
        return template if not params else None

    indices = {int(item) for item in re.findall(r"prm(\d+)", template)}
    optional = {
        int(item[3:])
        for item in _s(row.get("optional")).split()
        if re.fullmatch(r"prm\d+", item)
    }
    for index in indices:
        if index >= len(params) and index not in optional:
            return None
    used = {int(item) for item in re.findall(r"prm(\d+)", template)}
    if any(index >= len(params) for index in used) and any(
        index not in optional for index in used if index >= len(params)
    ):
        return None
    if any(index not in used for index in range(len(params))):
        return None
    declared = int(_s(row.get("n_params")) or 0)
    if declared and declared > max(used, default=-1) + 1:
        return None

    def replace_optional(match: re.Match) -> str:
        index = int(match.group(1))
        if index in optional:
            return params[index] if index < len(params) else ""
        return "[" + (params[index] if index < len(params) else match.group(0)) + "]"

    text = re.sub(r"\[\s*prm(\d+)\s*\]", replace_optional, template)
    text = re.sub(
        r"\bprm(\d+)\b",
        lambda match: params[int(match.group(1))]
        if int(match.group(1)) < len(params)
        else match.group(0),
        text,
    )
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([)\]])", r"\1", text)
    if re.search(r"\bprm\d+\b", text):
        return None
    return text or None


def render_operation(
    opcode: str,
    parameters: Iterable[Any],
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
    condition: Optional[bool] = None,
) -> Optional[str]:
    """Render one operation using the canonical table template, or return None."""
    if not opcode:
        return None
    table = table or load_table()
    negated, ton, base = split_prefixes(opcode)
    if negated or ton:
        if ton:
            return None
        text = render_condition_expression(opcode, parameters, table=table)
        return ("? " + text) if text else None
    if "|" in opcode or _is_non_sugar(opcode) or not _is_known_opcode(opcode):
        return None
    row = table.get(opcode)
    if not row or not is_emittable(row):
        return None
    return _render_row(row, [_format_param(value) for value in parameters], table=table)


def render_condition_expression(
    opcode: str,
    parameters: Iterable[Any],
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Optional[str]:
    """Render a condition opcode as a Teke expression (no leading ``?``)."""
    table = table or load_table()
    negated, _ton, base = split_prefixes(opcode)
    row = table.get(base)
    if not row or not is_emittable(row):
        return None
    text = _render_row(
        row,
        [_format_param(value) for value in parameters],
        table=table,
        allow_ambiguous=True,
    )
    if not text:
        return None
    if text.startswith("? "):
        text = text[2:].strip()
    if negated:
        text = "not (" + text + ")"
    return text


def render_block_header(
    opcode: str,
    parameters: Iterable[Any],
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Optional[str]:
    """Render a ``for ...`` block header for an IR loop marker."""
    table = table or load_table()
    row = table.get(opcode)
    if not row or opcode not in ("try_for_range", "try_for_range_backwards",
                                 "try_for_parties", "try_for_agents",
                                 "try_for_prop_instances", "try_for_players"):
        return None
    return _render_row(
        row,
        [_format_param(value) for value in parameters],
        table=table,
        allow_ambiguous=True,
    )


# ---------------------------------------------------------------------------
# Reverse matching (Teke surface -> opcode + parameter tokens)
# ---------------------------------------------------------------------------
def _tokenize_template(template: str, optional=None) -> Optional[List[Tuple[str, Any]]]:
    tokens: List[Tuple[str, Any]] = []
    index = 0
    while index < len(template):
        if template[index] == "[":
            match = re.match(r"\[prm(\d+)\]", template[index:])
            if not match or (optional is not None and int(match.group(1)) not in optional):
                end = index + 1
                tokens.append(("literal", "["))
                index = end
                continue
            tokens.append(("optional", int(match.group(1))))
            index += len(match.group(0))
            continue
        match = re.match(r"prm(\d+)", template[index:])
        if match:
            tokens.append(("param", int(match.group(1))))
            index += len(match.group(0))
            continue
        end = index
        while end < len(template) and not template.startswith("prm", end) and template[end] != "[":
            end += 1
        if end == index:
            return None
        tokens.append(("literal", template[index:end]))
        index = end
    return tokens


def _compile_template(template: str, optional=None) -> Optional[Tuple[str, List[Tuple[str, Any]]]]:
    tokens = _tokenize_template(template, optional)
    if tokens is None:
        return None
    pattern = ["^"]
    captures: List[Tuple[str, Any]] = []
    pending_literal = ""
    for kind, value in tokens:
        if kind == "literal":
            pending_literal += value
            continue
        if kind == "optional":
            literal = re.sub(r"\s+$", "", pending_literal)
            if pending_literal.endswith(" "):
                pattern.append(re.escape(literal))
                pattern.append(r"(?:\s+(?P<p%d_%d>\S+))?" % (value, len(captures)))
            else:
                pattern.append(re.escape(pending_literal))
                pattern.append(r"(?P<p%d_%d>\S+)?" % (value, len(captures)))
            captures.append(("optional", value))
            pending_literal = ""
            continue
        pattern.append(re.escape(pending_literal))
        pattern.append(r"(?P<p%d_%d>\S+)" % (value, len(captures)))
        captures.append(("param", value))
        pending_literal = ""
    pattern.append(re.escape(pending_literal))
    pattern.append("$")
    return "".join(pattern), captures


def _patterns(table: Mapping[str, Mapping[str, Any]]):
    global _PATTERN_CACHE
    if _PATTERN_CACHE is not None:
        return _PATTERN_CACHE
    rows = []
    for row in table.values():
        if (
            not is_emittable(row)
            or _is_non_sugar(str(row.get("opcode") or ""))
            or not _is_known_opcode(str(row.get("opcode") or ""))
        ):
            continue
        template = _template_for(row)
        if not template or "..." in template:
            continue
        if _unsafe_template(template, table):
            continue
        template = template[2:].strip() if template.startswith("? ") else template
        optional = {
            int(item[3:])
            for item in _s(row.get("optional")).split()
            if re.fullmatch(r"prm\d+", item)
        }
        compiled = _compile_template(template, optional)
        if not compiled:
            continue
        pattern, captures = compiled
        literal_score = len(re.sub(r"prm\d+|\[|\]", "", template))
        rows.append((literal_score, row, pattern, captures))
    rows.sort(key=lambda item: (-item[0], item[1].get("opcode", "")))
    _PATTERN_CACHE = [(row, pattern, captures) for _score, row, pattern, captures in rows]
    return _PATTERN_CACHE


def _collision_templates(table: Mapping[str, Mapping[str, Any]]) -> set:
    """Templates shared by multiple real opcodes cannot be safely reversed."""
    global _COLLISION_CACHE
    if _COLLISION_CACHE is not None:
        return _COLLISION_CACHE
    groups: Dict[str, set] = {}
    for row in table.values():
        opcode = str(row.get("opcode") or "")
        if (
            not opcode
            or not is_emittable(row)
            or _is_non_sugar(opcode)
            or not _is_known_opcode(opcode)
        ):
            continue
        template = _template_for(row)
        if not template or "..." in template:
            continue
        groups.setdefault(template, set()).add(opcode)
    _COLLISION_CACHE = {template for template, opcodes in groups.items() if len(opcodes) > 1}
    return _COLLISION_CACHE


def _repeat_score(template: str) -> int:
    params = re.findall(r"prm(\d+)", template)
    return len(params) - len(set(params))


def _candidate_priority(row: Mapping[str, Any], *, condition: bool = False):
    """Return a precomputed matcher ordering key for a pattern row."""
    marker = id(row)
    cached = _PRIORITY_CACHE.get(marker)
    if cached is None:
        template = _template_for(row)
        literal_score = len(re.sub(r"prm\d+|\[|\]", "", template))
        repeat_score = _repeat_score(template)
        opcode = str(row.get("opcode") or "")
        cached = (literal_score, repeat_score, opcode, 1 if opcode.startswith("f") else 0)
        _PRIORITY_CACHE[marker] = cached
    literal_score, repeat_score, opcode, is_fail = cached
    if condition:
        return (-literal_score, -repeat_score, is_fail, opcode)
    return (-literal_score, -repeat_score, opcode)


def _surface_keys(text: str) -> set:
    """Build cheap inversion keys shared by a template and a concrete line."""
    text = text[2:].strip() if text.startswith("? ") else text.strip()
    text = re.sub(r"\bprm\d+\b", " ", text)
    keys = {
        "id:" + word
        for word in re.findall(r"[A-Za-z_]\w*", text)
        if word not in ("prm",)
    }
    for symbol in ("==", "!=", ">=", "<=", "+=", "-=", "*=", "/=",
                   "=", "+", "-", "*", "/", "%", ">", "<", "?", "[", "]", "(", ")"):
        if symbol in text:
            keys.add("sym:" + symbol)
    return keys


def _pattern_index(table: Mapping[str, Mapping[str, Any]]):
    global _INDEX_CACHE, _FALLBACK_CACHE
    if _INDEX_CACHE is not None:
        return _INDEX_CACHE, _FALLBACK_CACHE
    index: Dict[str, List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = {}
    fallback: List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]] = []
    for row, pattern, captures in _patterns(table):
        template = _template_for(row)
        template = template[2:].strip() if template.startswith("? ") else template
        keys = _surface_keys(template) - {"sym:[", "sym:]"}
        entry = (row, pattern, captures)
        _ENTRY_KEYS_CACHE[id(row)] = frozenset(keys)
        if not keys:
            fallback.append(entry)
        for key in keys:
            index.setdefault(key, []).append(entry)
    _INDEX_CACHE = index
    _FALLBACK_CACHE = fallback
    return index, fallback


def _condition_patterns(table: Mapping[str, Mapping[str, Any]]):
    global _COND_PATTERN_CACHE
    if _COND_PATTERN_CACHE is not None:
        return _COND_PATTERN_CACHE
    rows = []
    for row in table.values():
        opcode = str(row.get("opcode") or "")
        if not is_emittable(row) or not _is_known_opcode(opcode):
            continue
        template = _template_for(row)
        if not template.startswith("? ") or "..." in template:
            continue
        optional = {
            int(item[3:])
            for item in _s(row.get("optional")).split()
            if re.fullmatch(r"prm\d+", item)
        }
        compiled = _compile_template(template[2:].strip(), optional)
        if not compiled:
            continue
        pattern, captures = compiled
        literal_score = len(re.sub(r"prm\d+|\[|\]", "", template))
        rows.append((literal_score, row, pattern, captures))
    rows.sort(
        key=lambda item: (
            -item[0],
            -_repeat_score(_template_for(item[1])),
            1 if str(item[1].get("opcode") or "").startswith("f") else 0,
            str(item[1].get("opcode") or ""),
        )
    )
    _COND_PATTERN_CACHE = [(row, pattern, captures) for _score, row, pattern, captures in rows]
    return _COND_PATTERN_CACHE


def _condition_index(table: Mapping[str, Mapping[str, Any]]):
    global _COND_INDEX_CACHE
    if _COND_INDEX_CACHE is not None:
        return _COND_INDEX_CACHE
    index: Dict[str, List[Tuple[Dict[str, Any], str, List[Tuple[str, Any]]]]] = {}
    for row, pattern, captures in _condition_patterns(table):
        template = _template_for(row)
        template = template[2:].strip() if template.startswith("? ") else template
        entry = (row, pattern, captures)
        required_keys = _surface_keys(template) - {"sym:[", "sym:]"}
        _ENTRY_KEYS_CACHE[id(row)] = frozenset(required_keys)
        for key in required_keys:
            index.setdefault(key, []).append(entry)
    _COND_INDEX_CACHE = index
    return _COND_INDEX_CACHE


def _loop_patterns(table: Mapping[str, Mapping[str, Any]]):
    global _LOOP_PATTERN_CACHE
    if _LOOP_PATTERN_CACHE is not None:
        return _LOOP_PATTERN_CACHE
    rows = []
    for row in table.values():
        opcode = str(row.get("opcode") or "")
        if not opcode.startswith("try_for_") or not is_emittable(row):
            continue
        template = _template_for(row)
        if not template or "..." in template:
            continue
        optional = {
            int(item[3:])
            for item in _s(row.get("optional")).split()
            if re.fullmatch(r"prm\d+", item)
        }
        compiled = _compile_template(template, optional)
        if not compiled:
            continue
        pattern, captures = compiled
        rows.append((
            -len(re.sub(r"prm\d+|\[|\]", "", template)),
            opcode, row, pattern, captures,
        ))
    rows.sort(key=lambda item: (item[0], item[1]))
    _LOOP_PATTERN_CACHE = [(row, pattern, captures) for _score, _op, row, pattern, captures in rows]
    return _LOOP_PATTERN_CACHE


def _match_patterns(text: str, entries):
    for row, pattern, captures in entries:
        match = re.match(pattern, text)
        if not match:
            continue
        params: Dict[int, str] = {}
        ok = True
        for idx, (kind, param_index) in enumerate(captures):
            value = match.group("p%d_%d" % (param_index, idx))
            if value is None:
                if kind == "optional":
                    continue
                ok = False
                break
            if param_index in params and params[param_index] != value:
                ok = False
                break
            params[param_index] = value
        if not ok:
            continue
        return str(row.get("opcode")), [params[key] for key in sorted(params)]
    return None


def match_condition_atom(
    line: str,
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Optional[Tuple[str, List[str]]]:
    """Reverse one atomic condition expression (without ``?``)."""
    text = _s(line)
    if text.startswith("? "):
        text = text[2:].strip()
    table = table or load_table()
    candidates = []
    seen = set()
    keys = _surface_keys(text)
    for key in keys:
        for entry in _condition_index(table).get(key, []):
            marker = id(entry[0])
            if marker not in seen:
                seen.add(marker)
                candidates.append(entry)
    candidates = [
        item for item in candidates
        if _ENTRY_KEYS_CACHE.get(id(item[0]), frozenset()).issubset(keys)
    ]
    candidates.sort(key=lambda item: _candidate_priority(item[0], condition=True))
    return _match_patterns(text, candidates)


def match_loop_header(
    line: str,
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Optional[Tuple[str, List[str]]]:
    return _match_patterns(_s(line), _loop_patterns(table or load_table()))


def match_surface_line(
    line: str,
    *,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Optional[Tuple[str, List[str]]]:
    """Match a Teke surface statement and return (opcode, parameter tokens)."""
    text = _s(line)
    if not text:
        return None
    if text.startswith("? "):
        text = text[2:].strip()
    if text.startswith("call "):
        row = (table or load_table()).get("call_script")
        if row and is_emittable(row):
            parts = text.split()
            if len(parts) >= 2:
                return "call_script", parts[1:]
        return None
    index, fallback = _pattern_index(table or load_table())
    keys = _surface_keys(text)
    candidates = list(fallback)
    seen = set()
    for key in keys:
        for entry in index.get(key, []):
            marker = id(entry[0])
            if marker not in seen:
                seen.add(marker)
                candidates.append(entry)
    # Every literal key in a compiled template must also occur in the
    # concrete expression. The old union index admitted candidates sharing
    # only one key; this subset check safely removes those false candidates.
    candidates = [
        item for item in candidates
        if _ENTRY_KEYS_CACHE.get(id(item[0]), frozenset()).issubset(keys)
    ]
    candidates.sort(key=lambda item: _candidate_priority(item[0]))
    for row, pattern, captures in candidates:
        match = re.match(pattern, text)
        if not match:
            continue
        params: Dict[int, str] = {}
        ok = True
        for idx, (kind, param_index) in enumerate(captures):
            value = match.group("p%d_%d" % (param_index, idx))
            if value is None:
                if kind == "optional":
                    continue
                ok = False
                break
            if param_index in params and params[param_index] != value:
                ok = False
                break
            params[param_index] = value
        if not ok:
            continue
        if params:
            ordered = [params[key] for key in sorted(params)]
        else:
            ordered = []
        return str(row.get("opcode")), ordered
    return None


def write_runtime(path: Path | str, rows: Optional[Iterable[Mapping[str, Any]]] = None) -> None:
    Path(path).write_text(
        json.dumps(to_runtime(rows if rows is not None else load_rows()), ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )


__all__ = [
    "DEFAULT_CSV",
    "load_rows",
    "load_table",
    "decision_status",
    "is_emittable",
    "params_meta",
    "normalize_template",
    "to_runtime",
    "to_registry_rows",
    "render_operation",
    "split_prefixes",
    "render_condition_expression",
    "render_block_header",
    "match_surface_line",
    "match_condition_atom",
    "match_loop_header",
    "write_runtime",
]
