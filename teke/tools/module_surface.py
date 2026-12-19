#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Emit / parse / check module-specific canonical Teke surfaces.

Examples::

    python teke/tools/module_surface.py emit  --module items   --out-dir out/surface
    python teke/tools/module_surface.py parse --module items   --teke out/surface/items.teke --out out/surface/items.ir.json
    python teke/tools/module_surface.py check --module strings

``check`` performs IR -> Teke -> IR and compares identity and semantic per
record, then (for strings) is followed by the IR -> TXT compile test in
``teke/tests/test_strings_surface.py``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from translate import profiles as _profiles  # noqa: E402

PROFILES = _profiles.PROFILES
HAND_MODULES = _profiles.HAND_MODULES
IR_DIR = _profiles.IR_DIR
SCHEMA_DIR = _profiles.SCHEMA_DIR


def _load_ir(module: str, ir_dir: Path) -> dict:
    try:
        return _profiles.load_ir(module, ir_dir)
    except FileNotFoundError as exc:
        raise SystemExit("IR document not found: %s" % (ir_dir / ("%s.ir.json" % module))) from exc


def _factions(module: str, ir_dir: Path):
    return _profiles.factions(module, ir_dir)


def _emit(module: str, document: dict, ir_dir: Path) -> str:
    return _profiles.emit_document(module, document, ir_dir=ir_dir)


def _tokens_equal(left, right):
    if left == right:
        return True
    left_tokens, right_tokens = left.split(), right.split()
    if len(left_tokens) != len(right_tokens):
        return False
    for a, b in zip(left_tokens, right_tokens):
        if a == b:
            continue
        try:
            if abs(float(a) - float(b)) > 1e-9:
                return False
        except ValueError:
            return False
    return True


def _numeric_lines_equal(actual, expected):
    left = actual.decode("utf-8", "replace").splitlines()
    right = expected.decode("utf-8", "replace").splitlines()
    return len(left) == len(right) and all(_tokens_equal(a, b) for a, b in zip(left, right))


def _binding_view(value):
    """Compare references by build index: TXT-origin IR keeps placeholder
    names while the Teke side resolves real symbols."""
    if isinstance(value, list):
        return [_binding_view(item) for item in value]
    if isinstance(value, dict):
        if {"domain", "namespace", "name"}.issubset(value) and "build_index" in value:
            return value.get("build_index")
        return {key: _binding_view(item) for key, item in value.items()}
    return value


def _norm(record):
    semantic = _binding_view(dict(record.get("semantic") or {}))
    identity = _binding_view(dict(record.get("identity") or {}))
    return identity, semantic


def cmd_emit(args):
    document = _load_ir(args.module, args.ir_dir)
    text = _emit(args.module, document, args.ir_dir)
    target = args.out_dir / ("%s.teke" % args.module)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"module": args.module, "out": str(target), "records": len(document["records"]),
                      "bytes": len(text.encode("utf-8"))}, ensure_ascii=False))
    return 0


def cmd_parse(args):
    profile = PROFILES[args.module]
    names, index = _factions(args.module, args.ir_dir)
    text = args.teke.read_text(encoding="utf-8")
    kwargs = {"schema_dir": str(args.schema_dir)}
    if args.module == "items":
        kwargs["faction_index"] = index
    document = profile.parse_document(text, **kwargs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"module": args.module, "out": str(args.out), "records": len(document["records"])},
                     ensure_ascii=False))
    return 0


def _registry():
    path = ROOT / "ir" / "schemas" / "v1" / "module_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {entry["module_id"]: entry["txt_file"] for entry in data["modules"]}


def cmd_compile(args):
    """Teke -> IR -> Native TXT for one module (single-module compile)."""
    from ir_v1.ir_to_txt import compile_document

    profile = PROFILES[args.module]
    _, index = _factions(args.module, args.ir_dir)
    if args.teke:
        text = args.teke.read_text(encoding="utf-8")
    else:
        document = _load_ir(args.module, args.ir_dir)
        text = _emit(args.module, document, args.ir_dir)

    kwargs = {"schema_dir": str(args.schema_dir)}
    if args.module == "items":
        kwargs["faction_index"] = index
    ir_document = profile.parse_document(text, **kwargs)

    txt_name = _registry()[args.module]
    target = args.out_dir / txt_name
    target.parent.mkdir(parents=True, exist_ok=True)
    result = compile_document(ir_document, target)

    report = {
        "module": args.module,
        "txt_file": txt_name,
        "out": str(target),
        "backend": result.get("backend"),
        "bytes": target.stat().st_size,
        "records": len(ir_document["records"]),
    }
    if args.against:
        expected = args.against.read_bytes()
        actual = target.read_bytes()
        normalized = actual
        expected_normalized = expected
        report.update(
            {
                "against": str(args.against),
                "byte_exact": actual == expected,
                "token_equal": _numeric_lines_equal(actual, expected),
            }
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.against and not (report["byte_exact"] or report["token_equal"]):
        return 1
    return 0


def cmd_check(args):
    profile = PROFILES[args.module]
    document = _load_ir(args.module, args.ir_dir)
    text = _emit(args.module, document, args.ir_dir)
    _, index = _factions(args.module, args.ir_dir)
    kwargs = {"schema_dir": str(args.schema_dir)}
    if args.module == "items":
        kwargs["faction_index"] = index
    parsed = profile.parse_document(text, **kwargs)

    mismatches = []
    if len(parsed["records"]) != len(document["records"]):
        mismatches.append({"count": [len(document["records"]), len(parsed["records"])]})
    for original, rebuilt in zip(document["records"], parsed["records"]):
        oi, os_ = _norm(original)
        ri, rs = _norm(rebuilt)
        if oi != ri or os_ != rs:
            ident = (original.get("semantic") or {}).get("id") or original.get("identity") or {}
            mismatches.append({"record": ident.get("name"),
                               "identity_equal": oi == ri,
                               "semantic_equal": os_ == rs})
    report = {"module": args.module, "records": len(document["records"]),
              "mismatches": len(mismatches), "details": mismatches[:5],
              "teke_bytes": len(text.encode("utf-8"))}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not mismatches else 1


def build_parser():
    ap = argparse.ArgumentParser(description="Module-specific Teke surface tools")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--module", required=True, choices=sorted(PROFILES))
        p.add_argument("--ir-dir", type=Path, default=IR_DIR)
        p.add_argument("--schema-dir", type=Path, default=SCHEMA_DIR)

    e = sub.add_parser("emit", help="Canonical IR -> module Teke")
    common(e)
    e.add_argument("--out-dir", type=Path, required=True)
    e.set_defaults(func=cmd_emit)

    p = sub.add_parser("parse", help="module Teke -> Canonical IR")
    common(p)
    p.add_argument("--teke", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_parse)

    c = sub.add_parser("check", help="IR -> Teke -> IR semantic roundtrip")
    common(c)
    c.set_defaults(func=cmd_check)

    k = sub.add_parser("compile", help="Teke -> IR -> Native TXT (one module)")
    common(k)
    k.add_argument("--out-dir", type=Path, required=True)
    k.add_argument("--teke", type=Path, help="canonical Teke file (default: emit from IR)")
    k.add_argument("--against", type=Path, help="expected Native TXT for comparison")
    k.set_defaults(func=cmd_compile)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
