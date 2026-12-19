#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build teke/catalogue/teke_surface_registry.json from operator_map.csv (legacy xlsx fallback)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

_RE_METHOD = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\.(?P<method>[A-Za-z_]\w*)\s*\((?P<args>.*)\)\s*$"
)
_RE_ATTR_ASSIGN = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\.(?P<attr>[A-Za-z_]\w*)\s*=\s*(?P<rhs>.+)$"
)
_RE_ATTR_GET = re.compile(
    r"^(?:result\s*=\s*)?(?P<recv>[A-Za-z_]\w*)\.(?P<attr>[A-Za-z_]\w*)\s*(?:\((?P<args>.*)\))?\s*$"
)
_RE_SLOT = re.compile(
    r"^(?:(?P<dest>[A-Za-z_$:]\w*)\s*=\s*)?(?P<recv>[A-Za-z_]\w*)\.slot\[(?P<idx>[^\]]+)\](?:\s*(?P<op>==|!=|>=|<=|>|<|=)\s*(?P<val>.+))?$"
)
_RE_CALL = re.compile(r"^(?P<name>[A-Za-z_]\w*)\s*\((?P<args>.*)\)\s*$")
_RE_BIN_ASSIGN = re.compile(
    r"^(?P<dest>[A-Za-z_$:]\w*)\s*=\s*(?P<left>.+?)\s*(?P<op>\+|\-|\*|/|%)\s*(?P<right>.+)$"
)
_RE_METHOD_ANGLE = re.compile(
    r"^(?:<(?P<recv_b>[^>]+)>|(?P<recv>[A-Za-z_]\w*))\.(?P<method>[A-Za-z_]\w*)\s*(?:\((?P<args>.*)\))?$"
)
_RE_COPY = re.compile(r"^(?P<dest>\w+)\s*=\s*(?P<recv>\w+)\.copy\(\)\s*$")
_RE_RESULT_CMD = re.compile(
    r"^(?P<dest>result|value|destination|size|array)\s*=\s*(?P<cmd>[A-Za-z_]\w*)\b(?P<rest>.*)$"
)
_RE_INDEX_CMP = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\[(?P<idx>[^\]]+)\]\s*(?P<op>==|!=|>=|<=|>|<)\s*(?P<val>.+)$"
)
_RE_INDEX_GET = re.compile(
    r"^(?P<dest>[A-Za-z_$:]\w*)\s*=\s*(?P<recv>[A-Za-z_]\w*)\[(?P<idx>[^\]]+)\]\s*$"
)
_RE_INDEX_SET = re.compile(
    r"^(?P<recv>[A-Za-z_]\w*)\[(?P<idx>[^\]]+)\]\s*=\s*(?P<val>.+)$"
)
_RE_CALL_SCRIPT = re.compile(r"^call\s+(?P<script>[A-Za-z_]\w*)(?P<rest>.*)$")
_RE_SIMPLE_ASSIGN = re.compile(
    r"^(?P<dest>[A-Za-z_$:]\w*)\s*=\s*(?P<src>[A-Za-z_$:]\w+)\s*$"
)
_RE_CMD = re.compile(r"^(?P<cmd>[A-Za-z_]\w+)\b(?P<rest>.*)$")


def _s(x: Any) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    return str(x).strip()


def _pick_canonical_expr(expr: str) -> str:
    expr = _s(expr)
    if not expr:
        return ""
    parts = re.split(r"[\n；;]| 或 | / ", expr)
    for p in parts:
        p = p.strip()
        if not p or re.search(r"[\u4e00-\u9fff]", p):
            continue
        return p
    return parts[0].strip() if parts else expr


def _tokens_from_rest(rest: str) -> List[str]:
    rest = rest.strip()
    if not rest:
        return []
    # drop angle/bracket placeholders but keep order as generic arg holes
    parts = re.findall(r"<[^>]+>|\[[^\]]+\]|[A-Za-z_$:]\w*|-?\d+", rest)
    out = []
    for p in parts:
        if p.startswith("<") or p.startswith("["):
            name = re.sub(r"[<>\[\] ]", "", p) or "arg"
            name = re.sub(r"[^\w]", "_", name)
            out.append(name)
        else:
            out.append(p)
    return out


def classify_form(expr: str) -> Dict[str, Any]:
    e = _pick_canonical_expr(expr)
    out: Dict[str, Any] = {"canonical_expr": e, "form": "unknown"}
    if not e:
        return out

    m = _RE_SLOT.match(e)
    if m:
        out["form"] = "slot"
        out["recv"] = m.group("recv")
        out["slot_index"] = m.group("idx").strip()
        out["slot_op"] = m.group("op")
        out["slot_val"] = m.group("val")
        if m.group("dest"):
            out["dest"] = m.group("dest")
        return out

    m = _RE_INDEX_CMP.match(e)
    if m:
        out["form"] = "index_cmp"
        out["recv"] = m.group("recv")
        out["index"] = m.group("idx").strip()
        out["op"] = m.group("op")
        out["val"] = m.group("val").strip()
        return out

    m = _RE_INDEX_GET.match(e)
    if m:
        out["form"] = "index_get"
        out["dest"] = m.group("dest")
        out["recv"] = m.group("recv")
        out["index"] = m.group("idx").strip()
        return out

    m = _RE_INDEX_SET.match(e)
    if m:
        out["form"] = "index_set"
        out["recv"] = m.group("recv")
        out["index"] = m.group("idx").strip()
        out["val"] = m.group("val").strip()
        return out

    m = _RE_COPY.match(e)
    if m:
        out["form"] = "method"
        out["recv"] = m.group("recv")
        out["method"] = "copy"
        out["dest"] = m.group("dest")
        out["arg_tokens"] = []
        return out

    m = _RE_METHOD.match(e)
    if m:
        out["form"] = "method"
        out["recv"] = m.group("recv")
        out["method"] = m.group("method")
        args = m.group("args").strip()
        out["arg_tokens"] = [a for a in re.split(r"\s+", args) if a] if args else []
        return out

    m = _RE_ATTR_ASSIGN.match(e)
    if m:
        out["form"] = "attr_assign"
        out["recv"] = m.group("recv")
        out["attr"] = m.group("attr")
        out["rhs"] = m.group("rhs").strip()
        return out

    m = _RE_CALL_SCRIPT.match(e)
    if m:
        out["form"] = "call_script"
        out["script"] = m.group("script")
        out["arg_tokens"] = _tokens_from_rest(m.group("rest") or "")
        return out

    m = _RE_RESULT_CMD.match(e)
    if m:
        out["form"] = "result_cmd"
        out["dest"] = m.group("dest")
        out["cmd"] = m.group("cmd")
        out["arg_tokens"] = _tokens_from_rest(m.group("rest") or "")
        return out

    m = _RE_BIN_ASSIGN.match(e)
    if m:
        out["form"] = "binop_assign"
        out["dest"] = m.group("dest")
        out["op"] = m.group("op")
        return out

    m = _RE_SIMPLE_ASSIGN.match(e)
    if m:
        out["form"] = "assign"
        out["dest"] = m.group("dest")
        out["src"] = m.group("src")
        return out

    m = _RE_ATTR_GET.match(e)
    if m and m.group("attr") != "slot":
        attr = m.group("attr")
        # predicates: agent.is_alive / has_x — not value getters
        if attr.startswith("is_") or attr.startswith("has_") or attr.startswith("can_"):
            out["form"] = "predicate"
            out["recv"] = m.group("recv")
            out["attr"] = attr
            out["arg_tokens"] = []
            return out
        # only treat as attr_get when expr is clearly a value read (result = ...)
        if e.strip().startswith("result") or e.strip().startswith("value") or e.strip().startswith("destination"):
            out["form"] = "attr_get"
        else:
            out["form"] = "predicate"
        out["recv"] = m.group("recv")
        out["attr"] = attr
        args = (m.group("args") or "").strip()
        out["arg_tokens"] = [a for a in re.split(r"\s+", args) if a] if args else []
        return out

    m = _RE_METHOD_ANGLE.match(e)
    if m and m.group("method"):
        recv = m.group("recv") or "obj"
        out["form"] = "method"
        out["recv"] = recv
        out["method"] = m.group("method")
        args = (m.group("args") or "").strip()
        out["arg_tokens"] = [a for a in re.split(r"\s+", args) if a] if args else []
        return out

    m = _RE_CALL.match(e)
    if m:
        out["form"] = "call"
        out["call_name"] = m.group("name")
        args = m.group("args").strip()
        out["arg_tokens"] = [a for a in re.split(r"\s+", args) if a] if args else []
        return out

    if e.startswith("?"):
        out["form"] = "condition_marker"
        out["inner"] = e[1:].strip()
        return out

    if e in ("break", "continue"):
        out["form"] = "loop_control"
        out["name"] = e
        return out

    m = _RE_CMD.match(e)
    if m:
        out["form"] = "command"
        out["cmd"] = m.group("cmd")
        out["arg_tokens"] = _tokens_from_rest(m.group("rest") or "")
        return out

    out["form"] = "raw"
    return out



def parse_param_arity(param: str) -> Dict[str, Any]:
    """Parse catalog-style param string into required/optional counts."""
    param = _s(param)
    if not param or param in ("无", "none", "None", "-") or "未在本行" in param or "需查" in param:
        # explicit no-arg or missing meta
        if param in ("无", "none", "None", "-"):
            return {"param_raw": param, "arity_min": 0, "arity_max": 0, "params": []}
        return {"param_raw": param, "arity_min": None, "arity_max": None, "params": []}
    parts = [p.strip() for p in param.split(",") if p.strip()]
    params = []
    req = opt = 0
    for part in parts:
        optional = part.startswith("[") and part.endswith("]")
        # strip brackets/angles
        name = part.strip()
        name = name[1:-1] if (name.startswith("<") and name.endswith(">")) or (name.startswith("[") and name.endswith("]")) else name
        name = re.sub(r"[^\w]", "_", name) or "arg"
        params.append({"name": name, "optional": optional})
        if optional:
            opt += 1
        else:
            req += 1
    return {
        "param_raw": param,
        "arity_min": req,
        "arity_max": req + opt,
        "params": params,
    }

def decision_bucket(row: pd.Series) -> str:
    sr = _s(row.get("syntax_review_decision"))
    ds = _s(row.get("decision_status"))
    if sr == "confirmed_syntax" or ds == "confirmed_syntax":
        return "confirmed_syntax"
    if sr == "normalize_then_confirm":
        return "normalize_then_confirm"
    if sr == "rewrite_required":
        return "rewrite_required"
    if sr == "hold_candidate" or ds == "candidate":
        return "candidate"
    if ds == "pending":
        return "pending"
    return ds or sr or "unknown"


REQUIRED_COLUMNS = (
    "source_name", "teke操作符", "表达式写法", "decision_status",
    "verification_status", "param", "param_source", "lhs",
)
ALLOWED_DECISION = {
    "confirmed_syntax", "candidate", "pending", "manual_override", "override",
    "rewrite_required", "normalize_then_confirm",
}
ALLOWED_VERIFICATION = {"unverified", "verified"}


def validate(rows: List[Dict[str, Any]], catalogue_names: set, *, allow_extra_ops: bool = False):
    """Return (errors, warnings); only errors block the trusted build."""
    errors: List[str] = []
    warnings: List[str] = []
    seen_sources = set()
    seen_teke = set()
    for row in rows:
        source = row.get("source_name") or ""
        if not source:
            errors.append("row %s: empty source_name" % row.get("source_row"))
            continue
        if source in seen_sources:
            errors.append("duplicate source_name %r" % source)
        seen_sources.add(source)
        teke = row.get("teke_op") or ""
        if not teke:
            errors.append("%s: empty teke_op" % source)
        if teke in seen_teke:
            if allow_extra_ops:
                warnings.append("duplicate teke_op %r (CSV alias)" % teke)
            else:
                errors.append("duplicate teke_op %r" % teke)
        seen_teke.add(teke)
        raw_decision = row.get("xlsx_decision_status")
        if raw_decision not in ALLOWED_DECISION:
            errors.append("%s: bad xlsx decision_status %r" % (source, raw_decision))
        if row.get("verification_status") not in ALLOWED_VERIFICATION:
            errors.append("%s: bad verification_status %r" % (source, row.get("verification_status")))
        if row.get("xlsx_decision_status") == "confirmed_syntax" and not row.get("expr"):
            errors.append("%s: confirmed_syntax without expression" % source)
        if row.get("arity_min") is None:
            warnings.append("%s: unparseable param signature %r" % (source, row.get("param_raw")))
        if catalogue_names and source not in catalogue_names:
            if allow_extra_ops:
                warnings.append("%s: not present in operations catalogue (CSV-only op)" % source)
            else:
                errors.append("%s: not present in operations catalogue" % source)
    missing = sorted(catalogue_names - seen_sources)
    if missing:
        errors.append("catalogue operations missing from xlsx: %s" % ", ".join(missing[:5]))
    empty_provenance = sum(1 for row in rows if not row.get("param_source"))
    if empty_provenance:
        warnings.append("%d rows have no param_source provenance" % empty_provenance)
    return errors, warnings


def build(xlsx: Path) -> List[Dict[str, Any]]:
    df = pd.read_excel(xlsx, sheet_name="全量细化映射")
    rows: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        src = _s(r.get("source_name"))
        if not src:
            continue
        expr = _s(r.get("表达式写法"))
        seq = _s(r.get("序列中写法_ConditionMarker"))
        bucket = decision_bucket(r)
        form = classify_form(expr)
        status = bucket
        if bucket == "normalize_then_confirm" and form.get("form") not in ("unknown", "raw", ""):
            status = "confirmed_syntax"
        arity = parse_param_arity(_s(r.get("param")))
        lhs = r.get("lhs")
        if hasattr(lhs, "item"):
            try:
                lhs = bool(lhs)
            except Exception:
                lhs = False
        else:
            lhs = bool(lhs) if lhs == lhs else False
        entry = {
            "source_row": int(r.name) + 2 if hasattr(r, "name") else None,
            "verification_status": _s(r.get("verification_status")),
            "param_source": _s(r.get("param_source")),
            "source_name": src,
            "teke_op": _s(r.get("teke操作符")),
            "display_name": _s(r.get("teke显示名")),
            "expr": expr,
            "sequence_marker": seq,
            "decision_status": status,
            "xlsx_decision_status": _s(r.get("decision_status")),
            "syntax_review_decision": _s(r.get("syntax_review_decision")),
            "confidence": _s(r.get("confidence")),
            "fail": _s(r.get("fail")),
            "result": _s(r.get("result")),
            "cate": _s(r.get("cate")),
            "target": _s(r.get("target")),
            "lhs": lhs,
            **arity,
            **form,
        }
        rows.append(entry)
    return rows


def build_csv(csv_path: Path) -> List[Dict[str, Any]]:
    from surface import operator_map

    return operator_map.to_registry_rows(operator_map.load_rows(csv_path))


def _catalogue_names() -> set:
    import gzip

    path = Path(__file__).resolve().parents[1] / "catalogue" / "operations.json.gz"
    if not path.is_file():
        return set()
    data = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
    return set(data) if isinstance(data, dict) else {str(item.get("name")) for item in data}


def _artifact(source_path: Path, rows: List[Dict[str, Any]], *, source_kind: str = "xlsx") -> Dict[str, Any]:
    import hashlib
    from collections import Counter

    payload = source_path.read_bytes()
    return {
        "schema_version": 1,
        "source": {source_kind: source_path.name, "sha256": hashlib.sha256(payload).hexdigest()},
        "generated_by": "teke/tools/build_surface_registry.py",
        "stats": {
            "rows": len(rows),
            "decision_status": dict(Counter(row["decision_status"] for row in rows)),
            "verification_status": dict(Counter(row["verification_status"] for row in rows)),
            "confidence": dict(Counter(row["confidence"] for row in rows)),
            "expr_empty": sum(1 for row in rows if not row["expr"]),
            "param_source_empty": sum(1 for row in rows if not row["param_source"]),
        },
        "rows": rows,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--csv",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "operator_map.csv",
    )
    ap.add_argument(
        "--xlsx",
        type=Path,
        default=None,
        help="legacy xlsx source; when supplied, CSV is not used",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "catalogue" / "teke_surface_registry.json",
    )
    ap.add_argument("--check", action="store_true", help="validate the xlsx and compare with --out")
    args = ap.parse_args(argv)

    if args.xlsx is not None:
        source_path = args.xlsx
        source_kind = "xlsx"
        rows = build(args.xlsx)
        errors, warnings = validate(rows, _catalogue_names())
    else:
        source_path = args.csv
        source_kind = "csv"
        rows = build_csv(args.csv)
        errors, warnings = validate(rows, _catalogue_names(), allow_extra_ops=True)
    artifact = _artifact(source_path, rows, source_kind=source_kind)
    if args.check:
        if errors:
            print("VALIDATION FAILED")
            for error in errors[:40]:
                print(" -", error)
            return 1
        if not args.out.is_file():
            print("missing registry:", args.out)
            return 1
        existing = json.loads(args.out.read_text(encoding="utf-8"))
        existing_rows = existing.get("rows") if isinstance(existing, dict) else existing
        if existing_rows != rows:
            print("registry is stale: rerun build_surface_registry.py")
            return 1
        print("registry OK: rows=%d sha256=%s" % (len(rows), artifact["source"]["sha256"]))
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    from collections import Counter

    status = Counter(r["decision_status"] for r in rows)
    print("wrote", args.out, "rows", len(rows))
    print("status", dict(status))
    print("verification", artifact["stats"]["verification_status"])
    print("validation errors", len(errors))
    for error in errors[:20]:
        print(" -", error)
    print("warnings", len(warnings))
    for warning in warnings[:5]:
        print(" !", warning)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
