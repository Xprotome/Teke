#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply an FST v3 split plan to a canonical MA tree.

The source tree supplies record block text and definition files; the proposed
FST supplies the new file paths and global order.  Record identity is positional
within each module: source and proposed FST must list the same module records
in the same order, and only paths may change.

Usage::

    python teke/tools/apply_split_plan.py \
        --source ma_reference/warband_native \
        --proposed reports/split/module_architecture.proposed.fst \
        --out ma_reference/warband_native_v2

Use ``--check`` to validate the plan without writing a tree.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Mapping

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))

import build_ma_tree  # noqa: E402
from ma import layout as ma_layout  # noqa: E402


class SplitPlanError(ValueError):
    pass


def _source_blocks(tree: Path, document: Mapping, module: str):
    entry = next((m for m in document["modules"] if m["module"] == module), None)
    if entry is None:
        raise SplitPlanError("source FST has no module %s" % module)
    records = entry["records"]
    by_path: Dict[str, List[Dict]] = defaultdict(list)
    for record in records:
        by_path[record["path"]].append(record)
    blocks_by_index = {}
    index_by_id = {id(record): index for index, record in enumerate(records)}
    for path, path_records in by_path.items():
        text = (tree / path).read_text(encoding="utf-8")
        _root, blocks = build_ma_tree.split_blocks(text, module)
        if len(blocks) != len(path_records):
            raise SplitPlanError(
                "%s: %s has %d blocks but FST lists %d records"
                % (module, path, len(blocks), len(path_records))
            )
        for record, (_key, block) in zip(path_records, blocks):
            blocks_by_index[index_by_id[id(record)]] = block
    if len(blocks_by_index) != len(records):
        raise SplitPlanError("%s: could not align all source blocks" % module)
    return [blocks_by_index[i] for i in range(len(records))]


def apply(source: Path, proposed: Path, out: Path, check: bool = False) -> Dict:
    source_fst_path = source / "module_architecture.fst"
    if not source_fst_path.is_file():
        raise SplitPlanError("source FST missing: %s" % source_fst_path)
    current = ma_layout.read(source_fst_path)
    plan = ma_layout.read(proposed)
    if [m["module"] for m in current["modules"]] != [m["module"] for m in plan["modules"]]:
        raise SplitPlanError("source and proposed FST module order differs")

    source_blocks = {}
    for module_entry in current["modules"]:
        module = module_entry["module"]
        blocks = _source_blocks(source, current, module)
        source_blocks[module] = blocks

    report = []
    for source_entry, plan_entry in zip(current["modules"], plan["modules"]):
        module = source_entry["module"]
        old_records = source_entry["records"]
        new_records = plan_entry["records"]
        if [r["id"] for r in old_records] != [r["id"] for r in new_records]:
            raise SplitPlanError("%s: proposed record order/id differs from current" % module)
        if len(old_records) != len(new_records):
            raise SplitPlanError("%s: record count differs" % module)
        report.append(
            {
                "module": module,
                "records": len(new_records),
                "files": len({r["path"] for r in new_records}),
            }
        )

    if check:
        return {"source": str(source), "proposed": str(proposed), "modules": report}

    if out.exists():
        if out.resolve() == source.resolve():
            raise SplitPlanError("output must differ from source tree")
        shutil.rmtree(out)
    out.mkdir(parents=True)

    targets: Dict[str, List[str]] = defaultdict(list)
    target_module: Dict[str, str] = {}
    for source_entry, plan_entry in zip(current["modules"], plan["modules"]):
        module = source_entry["module"]
        blocks = source_blocks[module]
        for block, record in zip(blocks, plan_entry["records"]):
            targets[record["path"]].append(block)
            target_module[record["path"]] = module

    for path, blocks in targets.items():
        module = target_module[path]
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(module + ":\n" + "\n".join(blocks) + "\n", encoding="utf-8")

    for definition in plan["definitions"]:
        source_path = next(
            (
                d["path"]
                for d in current["definitions"]
                if d["module"] == definition["module"] and d["kind"] == definition["kind"]
            ),
            definition["path"],
        )
        source_file = source / source_path
        target_file = out / definition["path"]
        if not source_file.is_file():
            raise SplitPlanError("definition file missing: %s" % source_file)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_file, target_file)

    ma_layout.write(out / "module_architecture.fst", plan)
    return {
        "source": str(source),
        "proposed": str(proposed),
        "out": str(out),
        "modules": report,
        "files": len(targets),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Apply an FST split plan")
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--proposed", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if not args.check and not args.out:
        ap.error("--out is required unless --check")
    report = apply(args.source, args.proposed, args.out, check=args.check)
    import json

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
