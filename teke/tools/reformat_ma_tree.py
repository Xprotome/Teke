# -*- coding: utf-8 -*-
"""Reformat an existing MA tree through the canonical IR emitters.

This preserves the FST/file split and record order; only the Teke operator
surface is rewritten (canonical operator-map syntax where safe, native
fallback otherwise).  Modules are parsed and emitted as a whole so that
module-wide state (notably troop face definitions) stays consistent.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

import build_ma_tree  # noqa: E402
import ma_compile  # noqa: E402
from ma import layout as ma_layout  # noqa: E402


def _face_context(fst_document, ma_dir):
    face_table, sound_samples = ma_compile.load_definitions(fst_document, ma_dir)
    if face_table:
        from module_ir import troops as troops_profile

        value_to_name = {value: name for name, value in face_table.items()}
        troops_profile._FACE_CONSTANTS = (value_to_name, dict(face_table))
    return face_table, sound_samples


def build_from_ir(ma_dir: Path, out_dir: Path, ir_dir: Path) -> dict:
    ma_dir = Path(ma_dir)
    out_dir = Path(out_dir)
    ir_dir = Path(ir_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(ma_dir, out_dir)
    fst_document = ma_layout.read(ma_dir / "module_architecture.fst")
    definitions = {entry["path"] for entry in fst_document.get("definitions") or []}
    codec = ma_compile.operands.OperandCodec(ir_dir)
    faction_names, _faction_index = ma_compile.items.load_faction_map(ir_dir)
    _face_table, _sound_samples = _face_context(fst_document, ma_dir)
    report = []
    for entry in fst_document.get("modules") or []:
        module = entry["module"]
        profile = ma_compile.PROFILES[module]
        if not any(record["path"] not in definitions for record in entry.get("records") or []):
            continue
        document = json.loads((ir_dir / ("%s.ir.json" % module)).read_text(encoding="utf-8"))
        if module in ("troops", "sounds"):
            text = profile.emit_records(document, codec=codec)
        else:
            kwargs = {"faction_names": faction_names} if module == "items" else {}
            text = profile.emit_document(document, **kwargs)
        root, blocks = build_ma_tree.split_blocks(text, module)
        from collections import defaultdict, deque

        queues = defaultdict(deque)
        for key, block in blocks:
            queues[ma_compile.record_key(module, key)].append(block)
        per_file = OrderedDict()
        for record in entry.get("records") or []:
            path = record["path"]
            if path in definitions:
                continue
            queue = queues.get(record["id"])
            if not queue:
                raise SystemExit("%s: missing emitted record %s" % (module, record["id"]))
            per_file.setdefault(path, []).append(queue.popleft())
        if any(queue for queue in queues.values()):
            raise SystemExit("%s: emitted blocks were not consumed by the FST" % module)
        for relative, path_blocks in per_file.items():
            target = out_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                root + "\n" + "\n".join(path_blocks) + "\n",
                encoding="utf-8",
            )
            report.append({"module": module, "path": relative, "records": len(path_blocks)})
    return {"out": str(out_dir), "files": len(report), "report": report}


def reformat(ma_dir: Path, out_dir: Path, *, ir_dir: Path | None = None) -> dict:
    ma_dir = Path(ma_dir)
    out_dir = Path(out_dir)
    if ir_dir is not None:
        return build_from_ir(ma_dir, out_dir, Path(ir_dir))
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(ma_dir, out_dir)
    fst_path = ma_dir / "module_architecture.fst"
    fst_document = ma_layout.read(fst_path)
    definitions = {entry["path"] for entry in fst_document.get("definitions") or []}
    codec = ma_compile.operands.OperandCodec(ROOT / "ir" / "build" / "txt_to_ir_v1_all")
    faction_names, faction_index = ma_compile.items.load_faction_map(
        ROOT / "ir" / "build" / "txt_to_ir_v1_all"
    )
    face_table, sound_samples = ma_compile.load_definitions(fst_document, ma_dir)
    if face_table:
        from module_ir import troops as troops_profile

        value_to_name = {value: name for name, value in face_table.items()}
        troops_profile._FACE_CONSTANTS = (value_to_name, dict(face_table))
    report = []
    for entry in fst_document.get("modules") or []:
        module = entry["module"]
        profile = ma_compile.PROFILES[module]
        counts = OrderedDict()
        for record in entry.get("records") or []:
            counts[record["path"]] = counts.get(record["path"], 0) + 1
        counts = OrderedDict((path, count) for path, count in counts.items() if path not in definitions)
        if not counts:
            continue
        merged = None
        for relative in counts:
            source = ma_dir / relative
            document = ma_compile._parse_file(
                profile,
                source.read_text(encoding="utf-8"),
                codec=codec,
                module=module,
                factions_index=faction_index,
                face_table=face_table,
                sound_samples=sound_samples,
            )
            if merged is None:
                merged = document
            else:
                merged["records"].extend(document["records"])
        if merged is None:
            continue
        ma_compile._reindex(merged)
        if module in ("troops", "sounds"):
            text = profile.emit_records(merged, codec=codec)
        else:
            kwargs = {"faction_names": faction_names} if module == "items" else {}
            text = profile.emit_document(merged, **kwargs)
        root, blocks = build_ma_tree.split_blocks(text, module)
        if len(blocks) != sum(counts.values()):
            raise SystemExit(
                "%s: emitted %d records, expected %d"
                % (module, len(blocks), sum(counts.values()))
            )
        cursor = 0
        for relative, count in counts.items():
            target = out_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                root + "\n" + "\n".join(block for _key, block in blocks[cursor:cursor + count]) + "\n",
                encoding="utf-8",
            )
            cursor += count
            report.append({"module": module, "path": relative, "records": count})
    return {"out": str(out_dir), "files": len(report), "report": report}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ma", type=Path, default=ROOT / "ma_reference" / "warband_native")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ir-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    result = reformat(args.ma, args.out, ir_dir=args.ir_dir)
    print(json.dumps({"out": result["out"], "files": result["files"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
