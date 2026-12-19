# -*- coding: utf-8 -*-
"""Inspect and validate the explicit tekemod application order."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def _load_manifest(mod_dir: Path) -> Dict[str, Any]:
    path = mod_dir / "manifest.json"
    if not path.is_file():
        raise SystemExit("missing manifest: %s" % path)
    return json.loads(path.read_text(encoding="utf-8"))


def load_mods(mods_dir: Path) -> Dict[str, Dict[str, Any]]:
    mods = {}
    for child in sorted(Path(mods_dir).iterdir()):
        if child.is_dir() and (child / "manifest.json").is_file():
            manifest = _load_manifest(child)
            mod_id = str(manifest.get("id") or child.name)
            mods[mod_id] = manifest
    return mods


def load_order(mods_dir: Path, order_path: Path | None = None) -> List[str]:
    path = Path(order_path) if order_path else Path(mods_dir) / "order.json"
    if not path.is_file():
        return sorted(load_mods(mods_dir))
    data = json.loads(path.read_text(encoding="utf-8"))
    order = data.get("order") if isinstance(data, dict) else data
    if not isinstance(order, list):
        raise SystemExit("order file must contain an `order` list")
    return [str(item) for item in order]


def validate(mods_dir: Path, order_path: Path | None = None) -> Dict[str, Any]:
    mods = load_mods(mods_dir)
    order = load_order(mods_dir, order_path)
    errors: List[str] = []
    warnings: List[str] = []
    if len(order) != len(set(order)):
        errors.append("duplicate ids in order")
    for mod_id in order:
        if mod_id not in mods:
            errors.append("order references missing mod: %s" % mod_id)
    for mod_id in sorted(set(mods) - set(order)):
        warnings.append("mod is not in order: %s" % mod_id)
    unknown = set()
    for mod_id in order:
        if mod_id not in mods:
            continue
        requires = mods[mod_id].get("requires") or []
        for requirement in requires:
            if requirement in ("native", "warband_native"):
                continue
            if requirement not in mods:
                errors.append("%s requires unknown mod %s" % (mod_id, requirement))
            elif order.index(requirement) > order.index(mod_id):
                errors.append("%s requires %s, but is ordered before it" % (mod_id, requirement))
    return {"ok": not errors, "order": order, "mods": sorted(mods), "errors": errors,
            "warnings": warnings, "unknown": sorted(unknown)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mods_dir", nargs="?", type=Path, default=Path("mods"))
    parser.add_argument("--order", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    result = validate(args.mods_dir, args.order)
    report_path = args.report or (Path("build") / "reports" / "mod-order.fst")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib" / "fst"))
    from report import write_report
    write_report(report_path, "mod.order", "success" if result["ok"] else "failed",
                 input={"mods_dir": str(args.mods_dir), "order_file": str(args.order) if args.order else None},
                 summary={"mods": len(result["mods"]), "ordered": len(result["order"]),
                          "errors": len(result["errors"]), "warnings": len(result["warnings"])},
                 details=result, exit_code=0 if result["ok"] else 1)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
