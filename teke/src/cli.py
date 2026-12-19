# -*- coding: utf-8 -*-
"""Teke orchestration CLI (public entry points)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _ensure_paths():
    for path in (ROOT / "teke" / "src", ROOT / "teke" / "tools", ROOT / "ir" / "src"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def cmd_txt_to_ir(args):
    _ensure_paths()
    from ir_v1.txt_to_ir import txt_to_ir

    document = txt_to_ir(args.txt_dir, args.module)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"module": args.module, "out": str(target), "records": len(document["records"])}, ensure_ascii=False))
    return 0


def cmd_ms_to_ir(args):
    _ensure_paths()
    from ir_v1.ms_to_ir import run

    report = run()
    print(json.dumps(report.get("summary", {}), ensure_ascii=False))
    return 0


def cmd_teke_to_ir(args):
    _ensure_paths()
    from translate.teke_to_ir import parse_teke

    text = Path(args.teke).read_text(encoding="utf-8")
    document = parse_teke(args.module, text, ir_dir=args.ir_dir)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"module": args.module, "out": str(target), "records": len(document["records"])}, ensure_ascii=False))
    return 0


def cmd_ir_to_txt(args):
    _ensure_paths()
    from ir_v1.ir_to_txt import compile_document

    document = json.loads(Path(args.ir).read_text(encoding="utf-8"))
    compile_document(document, Path(args.out))
    print(json.dumps({"module": document.get("module_id"), "out": args.out}, ensure_ascii=False))
    return 0


def cmd_ir_to_teke(args):
    _ensure_paths()
    from translate.ir_to_teke import emit_teke, load_ir

    document = load_ir(args.module, args.ir_dir)
    text = emit_teke(args.module, document, ir_dir=args.ir_dir)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(json.dumps({"module": args.module, "out": str(target), "records": len(document["records"])}, ensure_ascii=False))
    return 0


def cmd_ma_build_reference(args):
    _ensure_paths()
    from ma.builder import build_reference

    report = build_reference(
        args.ir_dir,
        args.out,
        zip_path=args.zip,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_ma_apply_plan(args):
    _ensure_paths()
    from ma.builder import apply_split_plan

    report = apply_split_plan(args.source, args.proposed, args.out, check=args.check)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_ma_compile(args):
    _ensure_paths()
    from ma.builder import compile_tree

    report = compile_tree(args.ma, args.out, fst_path=args.fst)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_closure_graph(args):
    _ensure_paths()
    from closure.graph import build_graph, load_documents

    graph = build_graph(load_documents(args.ir_dir))
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"nodes": len(graph["nodes"]), "edges": len(graph["edges"]), "out": args.out}, ensure_ascii=False))
    return 0


def cmd_closure_query(args):
    _ensure_paths()
    from closure.query import closure, referenced_by, references

    graph = json.loads(Path(args.graph).read_text(encoding="utf-8"))
    if args.direction == "from":
        result = references(graph, args.key)
    elif args.direction == "to":
        result = referenced_by(graph, args.key)
    else:
        result = closure(graph, args.key, direction="forward")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_delta_diff(args):
    _ensure_paths()
    from delta.diff import diff_ir_dirs
    from delta.plan import build_plan, write_plan

    plan = build_plan(diff_ir_dirs(args.left, args.right))
    write_plan(plan, args.out)
    print(json.dumps({"out": args.out, "modules": len(plan["modules"])}, ensure_ascii=False))
    return 0


def cmd_delta_apply(args):
    _ensure_paths()
    from delta.apply import apply_plan

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    report = apply_plan(plan, args.source, args.out)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="teke")
    sub = parser.add_subparsers(dest="command", required=True)

    translate = sub.add_parser("translate")
    tsub = translate.add_subparsers(dest="direction", required=True)

    p = tsub.add_parser("txt-to-ir")
    p.add_argument("--txt-dir", type=Path, required=True)
    p.add_argument("--module", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_txt_to_ir)

    p = tsub.add_parser("ms-to-ir")
    p.set_defaults(func=cmd_ms_to_ir)

    p = tsub.add_parser("teke-to-ir")
    p.add_argument("--teke", type=Path, required=True)
    p.add_argument("--module", required=True)
    p.add_argument("--ir-dir", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_teke_to_ir)

    p = tsub.add_parser("ir-to-txt")
    p.add_argument("--ir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_ir_to_txt)

    p = tsub.add_parser("ir-to-teke")
    p.add_argument("--module", required=True)
    p.add_argument("--ir-dir", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_ir_to_teke)

    ma = sub.add_parser("ma")
    msub = ma.add_subparsers(dest="ma_command", required=True)
    p = msub.add_parser("build-reference")
    p.add_argument("--ir-dir", type=Path, default=ROOT / "ir" / "build" / "txt_to_ir_v1_all")
    p.add_argument("--zip", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_ma_build_reference)
    p = msub.add_parser("apply-plan")
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--proposed", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--check", action="store_true")
    p.set_defaults(func=cmd_ma_apply_plan)
    p = msub.add_parser("compile")
    p.add_argument("--ma", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fst", type=Path)
    p.set_defaults(func=cmd_ma_compile)

    closure = sub.add_parser("closure")
    csub = closure.add_subparsers(dest="closure_command", required=True)
    p = csub.add_parser("graph")
    p.add_argument("--ir-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_closure_graph)
    p = csub.add_parser("query")
    p.add_argument("--graph", type=Path, required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--direction", choices=["from", "to", "closure"], default="closure")
    p.set_defaults(func=cmd_closure_query)

    delta = sub.add_parser("delta")
    dsub = delta.add_subparsers(dest="delta_command", required=True)
    p = dsub.add_parser("diff")
    p.add_argument("--left", type=Path, required=True)
    p.add_argument("--right", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_delta_diff)
    p = dsub.add_parser("apply")
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_delta_apply)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
