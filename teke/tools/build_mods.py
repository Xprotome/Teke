# -*- coding: utf-8 -*-
"""Build test tekemods from IR diffs, closures, and source TXT."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "teke" / "tools"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from closure.graph import build_graph, load_documents  # noqa: E402
from closure.query import closure as closure_query  # noqa: E402
from delta.diff import diff_ir_dirs  # noqa: E402
import module_surface  # noqa: E402
from ir_v1.txt_to_ir import txt_to_ir  # noqa: E402


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _module_profile(module: str):
    return module_surface.PROFILES[module]


def _make_codec(codec_dir: Path, global_variables: Path | None = None) -> Any:
    from module_ir.operands import OperandCodec

    codec = OperandCodec(codec_dir)
    if global_variables and Path(global_variables).is_file():
        codec.globals = Path(global_variables).read_text(encoding="utf-8").splitlines()
    return codec


def emit_section(module: str, records: Sequence[Mapping[str, Any]], *, source_preservation: Mapping[str, Any] | None = None,
                 codec_dir: Path | None = None, global_variables: Path | None = None) -> str:
    profile = _module_profile(module)
    codec_dir = Path(codec_dir) if codec_dir else (ROOT / "ir" / "build" / "txt_to_ir_v1_all")
    document = {
        "ir_version": "1.0.0",
        "module_id": module,
        "records": list(records),
        "preservation": dict(source_preservation or {}),
    }
    if module in ("troops", "sounds"):
        from module_ir.operands import OperandCodec

        return profile.emit_records(document, codec=_make_codec(codec_dir, global_variables))
    if module == "items":
        names, _index = module_surface._factions("items", codec_dir)
        return profile.emit_document(document, faction_names=names, codec=_make_codec(codec_dir, global_variables))
    import inspect
    if "codec" in inspect.signature(profile.emit_document).parameters:
        return profile.emit_document(document, codec=_make_codec(codec_dir, global_variables))
    return profile.emit_document(document)


def _load_dir(path: Path) -> Dict[str, Dict[str, Any]]:
    result = {}
    for file in sorted(Path(path).glob("*.ir.json")):
        doc = json.loads(file.read_text(encoding="utf-8"))
        result[str(doc.get("module_id"))] = doc
    return result


def _manifest(mod_id: str, name: str, *, sections: Mapping[str, int], apply: Mapping[str, str],
              meta: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    result = {
        "format": "teke_mod_pack_v1",
        "id": mod_id,
        "name": name,
        "version": "0.1",
        "requires": ["native"],
        "sections": list(sections),
        "apply": dict(apply),
        "records": dict(sections),
    }
    if meta:
        result.update(meta)
    return result


def _write_mod_pack(out: Path, manifest: Mapping[str, Any], sections: Mapping[str, str],
                    txt_sections: Mapping[str, str] | None = None) -> None:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for module, text in sections.items():
        (out / (module + ".teke")).write_text(text, encoding="utf-8")
    for module, text in (txt_sections or {}).items():
        target = out / "txt" / (module + ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    _write_json(out / "manifest.json", manifest)


def build_delta(left: Path, right: Path, out: Path, mod_id: str, right_source: Path | None = None) -> Dict[str, Any]:
    diff = diff_ir_dirs(left, right)
    left_docs = _load_dir(left)
    right_docs = _load_dir(right)
    import ma_compile

    sections = {}
    txt_sections = {}
    records = {}
    removed = {}
    full_modules = []
    txt_modules = []
    apply_modes = {}
    registry = ma_compile._registry() if right_source else {}
    for module, changes in diff.get("modules", {}).items():
        right_records = []
        for item in changes.get("added") or []:
            right_records.append(item["record"])
        for item in changes.get("changed") or []:
            right_records.append(item["record"])
        if not right_records:
            continue
        source = right_docs.get(module) or {}
        try:
            text = emit_section(module, right_records, source_preservation=source.get("preservation"), codec_dir=right)
            apply_modes[module] = "upsert"
            records[module] = len(right_records)
        except Exception:
            # Some module surfaces need the complete module context (for
            # example factions store a full N x N relations matrix).
            try:
                text = emit_section(module, source.get("records") or [], source_preservation=source.get("preservation"), codec_dir=right)
                apply_modes[module] = "replace"
                records[module] = len(source.get("records") or [])
                full_modules.append(module)
            except Exception:
                # The current surface cannot represent the module at all
                # (for example DR troop inventory modifiers).  Keep the
                # original TXT as an explicit fallback section.
                if right_source is None:
                    raise
                filename = registry.get(module)
                if not filename:
                    raise
                source_path = Path(right_source) / filename
                if not source_path.is_file():
                    raise
                txt_sections[module] = source_path.read_text(encoding="utf-8", errors="replace")
                apply_modes[module] = "replace_txt"
                txt_modules.append(module)
                records[module] = len(source.get("records") or [])
        if module not in txt_modules:
            sections[module] = text
        names = [item["key"][0] for item in (changes.get("removed") or [])]
        if names:
            removed[module] = names
    txt_section_info = {
        module: {"path": "txt/%s.txt" % module, "records": records.pop(module)}
        for module in txt_modules
    }
    manifest = _manifest(
        mod_id, "DR delta from Native",
        sections=records, apply=apply_modes,
        meta={"removed": removed, "full_modules": full_modules, "txt_modules": txt_modules,
              "txt_sections": txt_section_info, "left": str(left), "right": str(right)},
    )
    _write_mod_pack(out, manifest, sections, txt_sections=txt_sections)
    _write_json(Path(out) / "delta_report.json", {
        "modules": {
            module: {
                "added": len(changes.get("added") or []),
                "removed": len(changes.get("removed") or []),
                "changed": len(changes.get("changed") or []),
            }
            for module, changes in diff.get("modules", {}).items()
        }
    })
    return {"mod_id": mod_id, "sections": records,
            "removed": {k: len(v) for k, v in removed.items()},
            "full_modules": full_modules, "txt_modules": txt_modules, "out": str(out)}


def build_closure(ir_dir: Path, target: str, out: Path, mod_id: str, source_dir: Path | None = None) -> Dict[str, Any]:
    docs = load_documents(ir_dir)
    doc_by_module = {str(doc.get("module_id")): doc for doc in docs}
    graph = build_graph(docs)
    selected = set(closure_query(graph, target))
    selected.add(target)
    by_module: Dict[str, List[Mapping[str, Any]]] = {}
    for module, doc in doc_by_module.items():
        records = []
        for record in doc.get("records") or []:
            identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
            name = identity.get("name")
            if not name:
                continue
            if ("%s:%s" % (module, name)) in selected:
                records.append(record)
        if records:
            by_module[module] = records
    import ma_compile

    sections = {}
    txt_sections = {}
    counts = {}
    full_modules = []
    txt_modules = []
    apply_modes = {}
    registry = ma_compile._registry() if source_dir else {}
    global_variables = (ROOT / "vendor" / "DR" / "variables.txt") if "dr" in str(ir_dir).lower() else (ROOT / "vendor" / "Native" / "variables.txt")
    for module, records in by_module.items():
        source = doc_by_module[module]
        try:
            sections[module] = emit_section(module, records, source_preservation=source.get("preservation"), codec_dir=ir_dir, global_variables=global_variables)
            counts[module] = len(records)
            apply_modes[module] = "upsert"
        except Exception:
            try:
                sections[module] = emit_section(module, source.get("records") or [], source_preservation=source.get("preservation"), codec_dir=ir_dir)
                counts[module] = len(source.get("records") or [])
                apply_modes[module] = "replace"
                full_modules.append(module)
            except Exception:
                if source_dir is None:
                    raise
                filename = registry.get(module)
                if not filename:
                    raise
                path = Path(source_dir) / filename
                if not path.is_file():
                    raise
                txt_sections[module] = path.read_text(encoding="utf-8", errors="replace")
                counts[module] = len(source.get("records") or [])
                apply_modes[module] = "replace_txt"
                txt_modules.append(module)
    txt_section_info = {
        module: {"path": "txt/%s.txt" % module, "records": counts.pop(module)}
        for module in txt_modules
    }
    manifest = _manifest(
        mod_id, "Closure of %s" % target,
        sections=counts, apply=apply_modes,
        meta={"closure_target": target, "nodes": len(selected), "source_ir": str(ir_dir),
              "full_modules": full_modules, "txt_modules": txt_modules,
              "txt_sections": txt_section_info},
    )
    _write_mod_pack(out, manifest, sections, txt_sections=txt_sections)
    return {"mod_id": mod_id, "target": target, "nodes": len(selected), "sections": counts,
            "full_modules": full_modules, "txt_modules": txt_modules, "out": str(out)}


def _skins_text(base: str, fragment: str) -> str:
    marker = "woman 1"
    index = base.find(marker)
    if index < 0:
        raise ValueError("base skins has no `woman 1` section")
    return base[:index] + fragment


def _write_skins_teke(fragment: str, out: Path) -> str:
    native = (ROOT / "vendor" / "Native" / "skins.txt").read_text(encoding="utf-8", errors="replace")
    full = _skins_text(native, fragment)
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        (temp / "skins.txt").write_text(full, encoding="utf-8")
        doc = txt_to_ir(temp, "skins")
    out.write_text(module_surface.PROFILES["skins"].emit_document(doc), encoding="utf-8")
    return out.read_text(encoding="utf-8")


def build_xxhead(zip_path: Path, out: Path, mod_id: str) -> Dict[str, Any]:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with zipfile.ZipFile(zip_path, metadata_encoding="gbk") as archive:
        names = archive.namelist()
        variants = {}
        assets = []
        for name in names:
            data = archive.read(name)
            if name.endswith(".txt") and name.startswith("修改skins"):
                key = "without_elf_ears" if "没有精灵" in name else "with_elf_ears"
                variants[key] = data.decode("utf-8", errors="replace")
            elif name in ("Resource/", "Textures/"):
                continue
            elif name.endswith("/"):
                continue
            else:
                target = out / "assets" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                assets.append("assets/" + name)
    if "with_elf_ears" not in variants:
        raise ValueError("XXHead zip has no elf-ear skins variant")
    (out / "skins.teke").write_text("", encoding="utf-8")
    skins_text = _write_skins_teke(variants["with_elf_ears"], out / "skins.teke")
    if "without_elf_ears" in variants:
        variants_dir = out / "variants"
        variants_dir.mkdir()
        _write_skins_teke(variants["without_elf_ears"], variants_dir / "skins_without_elf_ears.teke")
    (out / "module.ini.append").write_text(
        "# xxHead mod resources\n"
        "load_mod_resource = hair_XX\n"
        "load_mod_resource = materials_face_XX\n"
        "load_mod_resource = meshes_face_XX\n",
        encoding="utf-8",
    )
    record_count = sum(
        1 for line in skins_text.splitlines()
        if line.startswith("    ") and line.endswith(":") and not line.startswith("        ")
    )
    manifest = _manifest(
        mod_id, "XXHeadWarband V2",
        sections={"skins": record_count}, apply={"skins": "upsert"},
        meta={"source": str(zip_path), "assets": assets, "variants": sorted(variants),
              "module_ini": "module.ini.append"},
    )
    _write_json(out / "manifest.json", manifest)
    return {"mod_id": mod_id, "out": str(out), "assets": len(assets), "variants": sorted(variants)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("delta")
    p.add_argument("--left", type=Path, required=True)
    p.add_argument("--right", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--right-source", type=Path, default=None)
    p = sub.add_parser("closure")
    p.add_argument("--ir-dir", type=Path, required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--source-dir", type=Path, default=None)
    p = sub.add_parser("xxhead")
    p.add_argument("--zip", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--id", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "delta":
        result = build_delta(args.left, args.right, args.out, args.id, right_source=args.right_source)
    elif args.cmd == "closure":
        result = build_closure(args.ir_dir, args.target, args.out, args.id, source_dir=args.source_dir)
    else:
        result = build_xxhead(args.zip, args.out, args.id)
    out_dir = Path(getattr(args, "out", ROOT / "build" / "mods"))
    out_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / "lib" / "fst"))
    from report import write_report
    summary = {k: result[k] for k in ("mod_id", "records", "files", "assets") if k in result}
    write_report(out_dir / "run_report.fst", "mod." + args.cmd, "success",
                 input={"command": args.cmd}, output={"directory": str(out_dir)},
                 summary=summary, details=result, exit_code=0)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
