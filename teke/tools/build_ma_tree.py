#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the canonical Teke MA tree + ``module_architecture.fst``.

The reference ``MA_from_NVsource`` archive still supplies the desired file
organisation and record ids; this tool emits the canonical Teke surface into
those paths (with the new ``sounds/`` grouping and an independent
``troops/face_keys.teke``) and writes a single FST that captures the global
record order, file paths and definition files.

The tree is compiled with::

    python teke/tools/ma_compile.py --ma ma_reference/warband_native \\
        --out out/txt --fst ma_reference/warband_native/module_architecture.fst
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))

import ma_compile  # noqa: E402
from ma import layout as ma_layout  # noqa: E402

MODULES = (
    "factions", "info_pages", "items", "parties", "party_templates", "quests",
    "strings", "triggers", "troops", "sounds", "animations", "dialogs",
    "game_menus", "map_icons", "meshes", "mission_templates",
    "particle_systems", "postfx_params", "presentations", "scene_props",
    "scenes", "scripts", "simple_triggers", "skills", "skins", "tableaus",
    "tracks",
)

DEFINITIONS = {
    "troops": ("face_keys", "troops/face_keys.teke"),
    "sounds": ("sound_samples", "sounds/sound_samples.teke"),
}


def rewrite_path(path: str) -> str:
    if path == "sounds.teke":
        return "sounds/sounds.teke"
    if path == "music.teke":
        return "sounds/music.teke"
    if path == "parties/parties/bands.teke":
        return "parties/parties/bandits.teke"
    return path


def split_blocks(text: str, module: str) -> Tuple[str, List[Tuple[str, str]]]:
    lines = text.splitlines()
    root_index = next(
        index for index, line in enumerate(lines)
        if line.rstrip() == module + ":"
    )
    root = "\n".join(lines[: root_index + 1])
    blocks: List[Tuple[str, str]] = []
    current: List[str] = []
    for line in lines[root_index + 1:]:
        if line.startswith("    ") and not line.startswith("        "):
            if current:
                key = current[0].strip()
                key = key[:-1] if key.endswith(":") else key.split(":", 1)[0].strip()
                if key.startswith('"'):
                    key = json.loads(key)
                blocks.append((key, "\n".join(current)))
            current = [line]
        elif current:
            current.append(line)
    if current:
        key = current[0].strip()
        key = key[:-1] if key.endswith(":") else key.split(":", 1)[0].strip()
        if key.startswith('"'):
            key = json.loads(key)
        blocks.append((key, "\n".join(current)))
    return root, blocks


def read_record_order(zip_path: Path) -> List[Tuple[str, int, str, int, str]]:
    with zipfile.ZipFile(zip_path) as archive:
        text = archive.read("_meta/record_order.tsv").decode("utf-8")
    rows = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        section, source_index, path, local_index, record_id = line.split("\t")
        rows.append((section, int(source_index), path, int(local_index), record_id))
    return rows


def build(zip_path: Path, out_dir: Path, ir_dir: Path) -> Dict[str, object]:
    rows = read_record_order(zip_path)
    by_module: Dict[str, List[Tuple[int, str, str]]] = defaultdict(list)
    for section, source_index, path, local_index, record_id in rows:
        by_module[section].append((source_index, path, record_id))

    files: Dict[str, List[str]] = defaultdict(list)
    report = []
    fst: Dict[str, object] = {
        "format": ma_layout.FORMAT,
        "layout": "warband_native",
        "definitions": [],
        "modules": [],
    }
    definitions = fst["definitions"]

    for module in MODULES:
        if module not in by_module:
            continue
        profile = ma_compile.PROFILES[module]
        document = json.loads((ir_dir / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
        if module == "troops":
            text = profile.emit_records(document)
            definition_text = profile.emit_face_keys(document)
        elif module == "sounds":
            text = profile.emit_records(document)
            definition_text = profile.emit_sound_samples(document)
        else:
            text = profile.emit_document(document)
            definition_text = ""

        root, blocks = split_blocks(text, module)
        pending = sorted(by_module[module])
        if len(blocks) != len(pending):
            raise SystemExit(
                "%s: %d Teke records but reference has %d" % (module, len(blocks), len(pending))
            )

        per_file: Dict[str, List[str]] = defaultdict(list)
        occurrences: Dict[Tuple[str, str], int] = defaultdict(int)
        fst_records = []
        for (source_index, path, record_id), (key, block) in zip(pending, blocks):
            path = rewrite_path(path)
            canonical_id = ma_compile.record_key(module, key)
            per_file[path].append(block)
            occurrences[(path, canonical_id)] += 1
            fst_records.append(
                {
                    "path": path,
                    "id": canonical_id,
                    "occurrence": occurrences[(path, canonical_id)],
                }
            )

        for path, body in per_file.items():
            target = out_dir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(root + "\n" + "\n".join(body) + "\n", encoding="utf-8")
            files[module].append(path)

        if module in DEFINITIONS and definition_text:
            kind, definition_path = DEFINITIONS[module]
            target = out_dir / definition_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(definition_text, encoding="utf-8")
            definitions.append(
                {"module": module, "kind": kind, "path": definition_path}
            )

        fst["modules"].append({"module": module, "records": fst_records})
        report.append({"module": module, "records": len(pending), "files": len(per_file)})

    meta = out_dir / "_meta"
    if meta.is_dir():
        shutil.rmtree(meta)
    ma_layout.write(out_dir / "module_architecture.fst", fst)
    return {
        "out": str(out_dir),
        "modules": report,
        "files": sum(len(v) for v in files.values()),
        "fst": str(out_dir / "module_architecture.fst"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build canonical Teke MA tree + FST")
    ap.add_argument("--zip", type=Path, default=ROOT / "_archive" / "MA_from_NVsource.zip")
    ap.add_argument("--ir-dir", type=Path, default=ROOT / "ir" / "build" / "txt_to_ir_v1_all")
    ap.add_argument("--out", type=Path, default=ROOT / "ma_reference" / "warband_native_reference")
    args = ap.parse_args(argv)
    report = build(args.zip, args.out, args.ir_dir)
    sys.path.insert(0, str(ROOT / "lib" / "fst"))
    from report import write_report
    modules = report.get("modules") or []
    write_report(args.out / "run_report.fst", "ma.build", "success",
                 input={"archive": str(args.zip), "ir_dir": str(args.ir_dir)},
                 output={"directory": str(args.out), "fst": report.get("fst")},
                 summary={"modules": len(modules), "records": sum(x.get("records", 0) for x in modules), "files": report.get("files", 0)},
                 details=report, exit_code=0)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
