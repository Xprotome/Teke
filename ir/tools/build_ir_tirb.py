#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build TIRB 0.2 storage snapshots for existing Canonical IR JSON directories."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "teke" / "src"), str(ROOT / "ir" / "src")]


def convert_dir(source: Path, target: Path, *, project_root: Path = ROOT) -> list[dict]:
    from ir_bridge import load_ir_document, save_ir_document

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    rows = []
    for path in sorted(Path(source).glob("*.ir.json")):
        doc = load_ir_document(path)
        out = target / (path.name.replace(".ir.json", ".tirb"))
        stats = save_ir_document(doc, out, project_root=project_root)
        restored = load_ir_document(out)
        if restored != doc:
            raise SystemExit("TIRB semantic mismatch: %s" % path.name)
        rows.append({"module": doc["module_id"], "records": len(doc.get("records") or []),
                     "source": str(path), "target": str(out),
                     "bytes": out.stat().st_size})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build-dir", type=Path, default=ROOT / "ir" / "build")
    ap.add_argument("--only", action="append", default=[])
    args = ap.parse_args()
    report = {"format": "ir_tirb_rebuild_v1", "modules": []}
    for source in sorted(args.build_dir.iterdir()):
        if not source.is_dir() or source.name.endswith("_tirb"):
            continue
        if not list(source.glob("*.ir.json")):
            continue
        if args.only and source.name not in args.only:
            continue
        target = args.build_dir / (source.name + "_tirb")
        rows = convert_dir(source, target)
        report["modules"].extend({"directory": source.name, "count": len(rows), "rows": rows})
        print("%s: %d -> %s" % (source.name, len(rows), target))
    (Path(args.build_dir) / "tirb_rebuild_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
