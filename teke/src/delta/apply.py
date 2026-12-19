# -*- coding: utf-8 -*-
"""Apply an IR delta plan to a source IR directory."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, Mapping


def _load(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def apply_plan(plan: Mapping[str, Any], source_dir: Path, out_dir: Path) -> Dict[str, Any]:
    source = Path(source_dir)
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(source, out)
    modules = plan.get("modules") or {}
    for module, changes in modules.items():
        target = out / ("%s.ir.json" % module)
        if target.is_file():
            document = _load(target)
        else:
            document = {
                "ir_version": "1.0.0",
                "module_id": module,
                "records": [],
                "preservation": changes.get("right_preservation") or {},
            }
        removed = {tuple(item["key"]) for item in changes.get("removed") or []}
        replacements = {}
        for item in (changes.get("changed") or []) + (changes.get("added") or []):
            replacements[tuple(item["key"])] = item["record"]
        from collections import Counter

        records = []
        seen = set()
        counts = Counter()
        for i, record in enumerate(document.get("records") or []):
            identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
            name = str(identity.get("name") if isinstance(identity, dict) else "record_%06d" % i)
            counts[name] += 1
            key = (name, counts[name])
            if key in removed:
                continue
            records.append(replacements.get(key, record))
            seen.add(key)
        for key, record in replacements.items():
            if key not in seen:
                records.append(record)
        order = [tuple(item) for item in changes.get("right_order") or []]
        if order:
            by_key = {}
            counts = Counter()
            for i, record in enumerate(records):
                identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
                name = str(identity.get("name") if isinstance(identity, dict) else "record_%06d" % i)
                counts[name] += 1
                by_key[(name, counts[name])] = record
            ordered = [by_key[key] for key in order if key in by_key]
            ordered.extend(record for record in records if record not in ordered)
            records = ordered
        for index, record in enumerate(records):
            for holder in (record.get("identity"), (record.get("semantic") or {}).get("id")):
                if isinstance(holder, dict) and "build_index" in holder:
                    holder["build_index"] = index
        document["records"] = records
        target.write_text(
            json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    return {"source": str(source), "out": str(out), "modules": sorted(modules)}


__all__ = ["apply_plan"]
