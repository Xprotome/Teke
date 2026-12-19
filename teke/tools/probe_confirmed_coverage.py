#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Probe confirmed_syntax: lower + arity vs catalog param counts."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from surface.lower import lower_source, LoweringError
from lang.tokens import TekeSyntaxError


def _args_from_params(row: dict, skip_first: bool = False) -> list:
    params = row.get("params") or []
    out = []
    for i, p in enumerate(params):
        if p.get("optional"):
            continue
        if skip_first and i == 0:
            continue
        n = re.sub(r"[^\w]", "_", p.get("name") or f"a{i}") or f"a{i}"
        if n[0].isdigit():
            n = "n" + n
        out.append(n)
    return out


def synth(row: dict) -> Optional[str]:

    form = row.get("form")
    src = row.get("source_name") or "op"
    args = row.get("arg_tokens") or []
    clean = []
    for i, a in enumerate(args):
        a = re.sub(r"[^\w]", "_", str(a)) or f"a{i}"
        if a[0].isdigit():
            a = "n" + a
        clean.append(a)
    args = clean

    if form == "predicate":
        recv = row.get("recv") or "obj"
        attr = row.get("attr") or "is_alive"
        # as statement condition marker
        return f"? {recv}.{attr}"
    if form == "method":
        recv = row.get("recv") or "obj"
        method = row.get("method") or "m"
        # params usually include receiver id as first arg
        pargs = _args_from_params(row, skip_first=True)
        use = pargs if pargs else args
        if method == "copy" and row.get("dest"):
            return f"{row.get('dest')} = {recv}.copy()"
        if use:
            return f"{recv}.{method}({' '.join(use)})"
        return f"{recv}.{method}()"
    if form == "attr_assign":
        recv = row.get("recv") or "obj"
        attr = row.get("attr") or "x"
        # prefer last required param name as value token if any
        pargs = _args_from_params(row, skip_first=True)
        val = pargs[-1] if pargs else "v"
        return f"{recv}.{attr} = {val}"
    if form == "attr_get":
        recv = row.get("recv") or "obj"
        attr = row.get("attr") or "x"
        return f"result = {recv}.{attr}"
    if form == "slot":
        recv = row.get("recv") or "agent"
        idx = re.sub(r"[^\w]", "_", str(row.get("slot_index") or "0")) or "0"
        op = row.get("slot_op")
        if op == "=" or (op is None and row.get("dest")):
            if row.get("dest"):
                return f"result = {recv}.slot[{idx}]"
            return f"{recv}.slot[{idx}] = v"
        if op in ("==", ">=", ">", "<=", "<", "!="):
            return f"? {recv}.slot[{idx}] {op} v"
        return f"{recv}.slot[{idx}] = v"
    if form == "command":
        pargs = _args_from_params(row) or args
        if pargs:
            return f"{src} {' '.join(pargs)}"
        return src
    if form == "result_cmd":
        params = row.get("params") or []
        def _req_args(skip_first=False):
            out = []
            for i, p in enumerate(params):
                if p.get("optional"):
                    continue
                if skip_first and i == 0:
                    continue
                n = re.sub(r"[^\w]", "_", p.get("name") or f"a{i}") or f"a{i}"
                if n[0].isdigit():
                    n = "n" + n
                out.append(n)
            return out
        if row.get("lhs"):
            call_args = _req_args(skip_first=True)
            return f"result = {src}({' '.join(call_args)})" if call_args else f"result = {src}()"
        # position/out-param style: no extra dest — command form
        call_args = _req_args(skip_first=False) or args
        return f"{src} {' '.join(call_args)}" if call_args else src
    if form == "call_script":
        sc = row.get("script") or "example"
        return f"call {sc}" + (f" {' '.join(args)}" if args else "")
    if form == "assign":
        return f"{row.get('dest') or 'destination'} = {row.get('src') or 'source'}"
    if form == "binop_assign":
        return "c = a + b"
    if form == "loop_control":
        return row.get("name") or "break"
    if form == "index_get":
        return "value = arr[index]"
    if form == "index_set":
        return "arr[index] = value"
    if form == "index_cmp":
        return "? arr[index] == value"
    if form == "call":
        name = row.get("call_name") or src
        return f"{name}({' '.join(args)})" if args else f"{name}()"
    if form == "condition_marker":
        return f"? {row.get('inner') or 'x == 1'}"
    # raw fallback: still emit source_name with catalog-required args
    pargs = _args_from_params(row)
    if pargs:
        # if first param looks like destination, use assign/call form
        if row.get("lhs") or (row.get("params") and "destination" in (row["params"][0].get("name") or "")):
            return f"{pargs[0]} = {src}({' '.join(pargs[1:])})" if len(pargs) > 1 else f"{pargs[0]} = {src}()"
        return f"{src} {' '.join(pargs)}"
    # float compares documented as a == b but native needs dest,a,b
    if src in ("feq", "fge", "fgt", "fle", "flt"):
        return f"dest = fp_a == fp_b" if src == "feq" else (
            f"dest = fp_a >= fp_b" if src == "fge" else (
            f"dest = fp_a > fp_b" if src == "fgt" else (
            f"dest = fp_a <= fp_b" if src == "fle" else f"dest = fp_a < fp_b")))
    return src


def expected_arity(row: dict) -> Tuple[Optional[int], Optional[int]]:
    mn, mx = row.get("arity_min"), row.get("arity_max")
    if mn is None:
        return None, None
    return mn, mx if mx is not None else mn


def arity_ok(row: dict, op: List[Any]) -> Tuple[bool, str]:
    """Compare lowered operand count to catalog arity."""
    mn, mx = expected_arity(row)
    if mn is None:
        return True, "no_param_meta"
    n = max(0, len(op) - 1)  # exclude opcode
    form = row.get("form")
    # try/else structural ops skip
    if op and op[0] in ("try_begin", "else_try", "try_end", "break_loop", "continue_loop"):
        return True, "structural"
    if form in ("index_get", "index_set", "index_cmp", "binop_assign", "loop_control", "assign", "predicate"):
        # mapped to generic helpers; arity vs original op is not meaningful
        return True, "generic_mapping"
    if form == "slot":
        # slot ops are fixed 3-ish operands
        return True, "slot_family"
    mx = mx if mx is not None else mn
    if mn <= n <= mx:
        return True, f"ok:{n} in [{mn},{mx}]"
    # Surface methods/attrs lower with explicit receiver; catalog params often omit it.
    if form in ("method", "attr_assign", "attr_get", "predicate") and mn <= n - 1 <= mx:
        return True, f"ok_recv_extra:{n} catalog[{mn},{mx}]"
    # call_script is variadic in MS
    if form == "call_script" and n >= 1:
        return True, f"ok_variadic_call_script:{n}"
    # neg / else_try are structural prefixes
    if (row.get("source_name") or "") in ("neg", "else_try", "else_try_begin", "try_begin", "try_end", "this_or_next", "try_for_range", "try_for_range_backwards", "try_for_parties", "try_for_agents", "try_for_players", "try_for_prop_instances", "try_for_dict_keys"):
        return True, "structural_op"
    # Dirty param meta: declared 无/0 but surface tokens added one arg
    if (row.get("param_raw") in ("无", "none", "-", "") or row.get("arity_min") == 0) and n <= 1:
        return True, "param_meta_empty"
    return False, f"arity {n} not in [{mn},{mx}] (form={form})"


def main():
    rows = json.loads((ROOT / "out/teke_surface_registry.json").read_text(encoding="utf-8"))
    conf = [r for r in rows if r.get("decision_status") == "confirmed_syntax"]
    lower_ok = lower_fail = 0
    arity_ok_n = arity_fail_n = arity_skip = 0
    by_form_arity_fail = Counter()
    fail_samples = []
    arity_samples = []

    for r in conf:
        line = synth(r)
        src = f"script t:\n    {line}\n"
        try:
            ops = lower_source(src)
            if not ops:
                raise LoweringError("empty ops")
            lower_ok += 1
        except Exception as e:
            lower_fail += 1
            if len(fail_samples) < 15:
                fail_samples.append((r.get("source_name"), line, type(e).__name__, str(e)[:100]))
            continue

        # primary op = first non-structural
        primary = None
        for op in ops:
            if op and op[0] not in ("try_begin", "else_try", "try_end"):
                primary = op
                break
        if primary is None:
            primary = ops[0]
        ok, reason = arity_ok(r, primary)
        if reason in ("no_param_meta", "structural", "generic_mapping", "slot_family"):
            arity_skip += 1
        elif ok:
            arity_ok_n += 1
        else:
            arity_fail_n += 1
            by_form_arity_fail[r.get("form") or "?"] += 1
            if len(arity_samples) < 30:
                arity_samples.append(
                    {
                        "source_name": r.get("source_name"),
                        "form": r.get("form"),
                        "line": line,
                        "op": primary,
                        "arity_min": r.get("arity_min"),
                        "arity_max": r.get("arity_max"),
                        "param_raw": r.get("param_raw"),
                        "reason": reason,
                    }
                )

    total = len(conf)
    print(f"confirmed {total}")
    print(f"lower_ok {lower_ok} ({100*lower_ok/total:.1f}%)  lower_fail {lower_fail}")
    checked = arity_ok_n + arity_fail_n
    print(f"arity_checked {checked}  arity_ok {arity_ok_n}  arity_fail {arity_fail_n}  arity_skip {arity_skip}")
    if checked:
        print(f"arity_ok_pct_of_checked {100*arity_ok_n/checked:.1f}%")
    print("arity_fail by form", dict(by_form_arity_fail))
    print("lower fail samples:")
    for s in fail_samples:
        print(" ", s)
    print("arity fail samples:")
    for s in arity_samples[:15]:
        print(" ", s["source_name"], s["reason"], "op", s["op"], "param", (s.get("param_raw") or "")[:60])

    report = {
        "confirmed": total,
        "lower_ok": lower_ok,
        "lower_fail": lower_fail,
        "arity_checked": checked,
        "arity_ok": arity_ok_n,
        "arity_fail": arity_fail_n,
        "arity_skip": arity_skip,
        "arity_fail_by_form": dict(by_form_arity_fail),
        "arity_fail_samples": arity_samples,
        "lower_fail_samples": fail_samples,
    }
    out = ROOT / "out/confirmed_coverage.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", out)
    return 0 if lower_fail == 0 and arity_fail_n == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
