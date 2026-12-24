#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compile a MA tree of canonical Teke files into Native TXT.

The MA tree is the human-maintained directory layout (module folders with
``.teke`` files).  This tool is the first "MA -> TXT" bridge for the modules
that already have a canonical Teke profile:

    ma_tree/
        items/          *.teke  (each file: `items:` + a slice of records)
        parties/        *.teke
        party_templates/...
        strings/ quests/ factions/ info_pages/ triggers/ troops/

Files inside a module folder are concatenated in sorted path order; record
order is the file order, matching the MA layout rule that physical record order
is meaningful.  Each compiled module is written as its Native TXT file name
(``item_kinds1.txt``, ``parties.txt``, ...).

Usage::

    python teke/tools/ma_compile.py --ma ma_tree --out out/txt
    python teke/tools/ma_compile.py --ma ma_tree --out out/txt --against vendor/Native
"""
from __future__ import annotations

import argparse
import json
import inspect
from functools import lru_cache
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "teke" / "src"))
sys.path.insert(0, str(ROOT / "ir" / "src"))

from ma import layout as ma_fst  # noqa: E402
from module_ir import (  # noqa: E402
    factions,
    generic,
    info_pages,
    items,
    operands,
    parties,
    party_templates,
    quests,
    sounds,
    strings,
    triggers,
    troops,
)

PROFILES = {
    "factions": factions,
    "info_pages": info_pages,
    "items": items,
    "parties": parties,
    "party_templates": party_templates,
    "quests": quests,
    "strings": strings,
    "triggers": triggers,
    "troops": troops,
    "sounds": sounds,
}
for _module in (
    "animations", "dialogs", "game_menus", "map_icons", "meshes",
    "mission_templates", "particle_systems", "postfx_params", "presentations",
    "scene_props", "scenes", "scripts", "simple_triggers", "skills", "skins",
    "tableaus", "tracks",
):
    PROFILES[_module] = generic.GenericProfile(_module)

REF_ID_PATHS = ("identity", "semantic")

# FST record ids are module-local (prefix stripped); triggers use tr_N.
PREFIX = {
    "factions": "fac_",
    "info_pages": "ip_",
    "items": "itm_",
    "parties": "p_",
    "party_templates": "pt_",
    "quests": "qst_",
    "strings": "str_",
    "troops": "trp_",
}

def record_key(module: str, record_name: str) -> str:
    if module == "triggers" and record_name.startswith("trigger_"):
        return "tr_%d" % int(record_name.split("_")[1])
    prefix = PREFIX.get(module)
    if prefix and record_name.startswith(prefix):
        return record_name[len(prefix):]
    return record_name

def record_name_for(module: str, key: str) -> str:
    if module == "triggers" and key.startswith("tr_"):
        return "trigger_%04d" % int(key[3:])
    return (PREFIX.get(module) or "") + key

def _record_name(module: str, record) -> str:
    identity = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
    return identity.get("name") or ""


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



def _semantic_txt_equal(actual_path: Path, expected_dir: Path, module: str) -> Tuple[bool, Optional[str]]:
    """Compare two TXT files after parsing them into Canonical IR and normalizing opcode aliases."""
    import tempfile, shutil
    from ir_v1.txt_to_ir import txt_to_ir
    from tirb.io import semantic_projection
    registry_path = ROOT / "ir" / "schemas" / "v1" / "module_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    entry = next(item for item in registry["modules"] if item["module_id"] == module)
    try:
        with tempfile.TemporaryDirectory(prefix="ma_txt_semantic_") as temp:
            temp_dir = Path(temp)
            shutil.copy2(actual_path, temp_dir / entry["txt_file"])
            for sidecar in entry.get("auxiliary_txt_files") or []:
                source = expected_dir / sidecar
                if source.is_file(): shutil.copy2(source, temp_dir / sidecar)
            actual_doc = txt_to_ir(temp_dir, module)
            expected_doc = txt_to_ir(expected_dir, module)
            return semantic_projection(actual_doc) == semantic_projection(expected_doc), None
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)

def _registry() -> Dict[str, str]:
    path = ROOT / "ir" / "schemas" / "v1" / "module_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {entry["module_id"]: entry["txt_file"] for entry in data["modules"]}


def _root_name(text: str, expected: str) -> Optional[str]:
    for line in text.splitlines():
        if line.startswith(" ") or line.startswith("\t"):
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or not stripped.endswith(":"):
            continue
        name = stripped[:-1]
        if name == expected:
            return name
    return None


@lru_cache(maxsize=64)
def _parse_parameters(function):
    return inspect.signature(function).parameters


def _parse_file(
    profile,
    text: str,
    *,
    codec: operands.OperandCodec,
    module: str,
    factions_index=None,
    face_table=None,
    sound_samples=None,
):
    kwargs = {}
    parse_function = getattr(profile.parse_document, "__func__", profile.parse_document)
    parameters = _parse_parameters(parse_function)
    if "codec" in parameters:
        kwargs["codec"] = codec
    if module == "items":
        kwargs["faction_index"] = factions_index or {}
    if module == "troops" and "face_table" in parameters:
        kwargs["face_table"] = face_table or {}
    if module == "sounds" and "sound_samples" in parameters:
        kwargs["sound_samples"] = sound_samples or []
    return profile.parse_document(text, **kwargs)


def _reindex(document: Mapping[str, Any]) -> None:
    for position, record in enumerate(document["records"]):
        for path in REF_ID_PATHS:
            holder = record.get(path)
            if isinstance(holder, dict) and "build_index" in holder:
                holder["build_index"] = position
        semantic = record.get("semantic")
        if isinstance(semantic, dict):
            ident = semantic.get("id")
            if isinstance(ident, dict) and "build_index" in ident:
                ident["build_index"] = position


def load_definitions(fst_document, ma_dir: Path):
    face_table = {}
    sound_samples = []
    for entry in fst_document.get("definitions") or []:
        path = ma_dir / entry["path"]
        if not path.is_file():
            raise SystemExit("definition file missing: %s" % path)
        text = path.read_text(encoding="utf-8")
        if entry["module"] == "troops" and entry["kind"] == "face_keys":
            face_table = troops.parse_face_keys(text)
        elif entry["module"] == "sounds" and entry["kind"] == "sound_samples":
            sound_samples = sounds.parse_sound_samples(text)
    return face_table, sound_samples


def compile_ma_tree(
    ma_dir: Path,
    out_dir: Path,
    *,
    only: Optional[List[str]] = None,
    fst_path: Optional[Path] = None,
    ir_dir: Optional[Path] = None,
    out_format: str = "txt",
) -> Dict[str, Any]:
    from ir_v1.ir_to_txt import compile_document

    fst = None
    if fst_path:
        fst = ma_fst.read(fst_path)

    resource_ir = Path(ir_dir) if ir_dir is not None else ROOT / "ir" / "build" / "txt_to_ir_v1_all"
    codec = operands.OperandCodec(resource_ir)
    _faction_names, faction_index = items.load_faction_map(resource_ir)
    txt_names = _registry()
    results: List[Dict[str, Any]] = []
    selected = [name for name in PROFILES if not only or name in only]
    face_table, sound_samples = (load_definitions(fst, ma_dir) if fst else ({}, []))
    fst_modules = {entry["module"]: entry for entry in (fst or {}).get("modules", [])}

    for module in selected:
        module_dir = ma_dir / module
        if fst is not None:
            if module not in fst_modules:
                continue
            fst_records = fst_modules[module]["records"]
            files = []
            seen = set()
            for record in fst_records:
                if record["path"] not in seen:
                    seen.add(record["path"])
                    files.append(ma_dir / record["path"])
            if not all(path.is_file() for path in files):
                missing = [str(path) for path in files if not path.is_file()]
                raise SystemExit("fst files missing: %s" % ", ".join(missing[:5]))
        else:
            if not module_dir.is_dir():
                continue
            files = sorted(module_dir.rglob("*.teke"))
            if not files:
                continue
        profile = PROFILES[module]
        merged = None
        total = 0
        # In FST mode, build per-file record buckets during the first parse.
        # The old implementation parsed every file again solely to build these
        # buckets, then discarded that second parse's merged representation.
        per_file: Dict[str, Dict[str, List[Any]]] = {}
        for path in files:
            text = path.read_text(encoding="utf-8")
            root = _root_name(text, module)
            if root != module:
                raise SystemExit("%s: expected `%s:` root, found %r" % (path, module, root))
            document = _parse_file(
                profile,
                text,
                codec=codec,
                module=module,
                factions_index=faction_index,
                face_table=face_table,
                sound_samples=sound_samples,
            )
            total += len(document["records"])
            if fst is not None:
                relative_path = path.relative_to(ma_dir).as_posix()
                bucket: Dict[str, List[Any]] = {}
                for item in document["records"]:
                    key = record_key(module, _record_name(module, item))
                    bucket.setdefault(key, []).append(item)
                per_file[relative_path] = bucket
            if merged is None:
                merged = document
            else:
                merged["records"].extend(document["records"])
        assert merged is not None

        if fst is not None:
            ordered = []
            for record in fst_records:
                bucket = per_file[record["path"]].get(record["id"]) or []
                occurrence = int(record.get("occurrence") or 1)
                if len(bucket) < occurrence:
                    raise SystemExit(
                        "%s: FST routes %r occurrence %d in %s but file has %d"
                        % (module, record["id"], occurrence, record["path"], len(bucket))
                    )
                ordered.append(bucket[occurrence - 1])
            merged["records"] = ordered
        _reindex(merged)
        if out_format == "tirb":
            from ir_bridge import save_ir_document
            target = out_dir / (module + ".tirb")
            target.parent.mkdir(parents=True, exist_ok=True)
            save_ir_document(merged, target, project_root=ROOT)
            json_compat = out_dir / "json_compat" / (module + ".ir.json")
            json_compat.parent.mkdir(parents=True, exist_ok=True)
            json_compat.write_text(
                json.dumps(merged, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            results.append(
                {
                    "module": module,
                    "files": len(files),
                    "records": len(merged["records"]),
                    "out": str(target),
                    "bytes": target.stat().st_size,
                    "json_compat": str(json_compat),
                }
            )
        else:
            target = out_dir / txt_names[module]
            target.parent.mkdir(parents=True, exist_ok=True)
            compile_document(merged, target)
            results.append(
                {
                    "module": module,
                    "files": len(files),
                    "records": total,
                    "out": str(target),
                    "bytes": target.stat().st_size,
                }
            )

    return {"ma": str(ma_dir), "out": str(out_dir), "modules": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Compile a canonical Teke MA tree into Native TXT")
    ap.add_argument("--ma", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="", help="comma separated module ids")
    ap.add_argument("--fst", type=Path, help="module_architecture.fst (format 3)")
    ap.add_argument("--ir-dir", type=Path, help="Canonical IR directory used to resolve packed resource operands")
    ap.add_argument("--against", type=Path, help="Native TXT directory for comparison")
    ap.add_argument("--format", choices=("txt", "tirb"), default="txt", help="output format: txt (default) or tirb")
    args = ap.parse_args(argv)

    only = [name.strip() for name in args.only.split(",") if name.strip()] or None
    report = compile_ma_tree(
        args.ma,
        args.out,
        only=only,
        fst_path=args.fst,
        ir_dir=args.ir_dir,
        out_format=args.format,
    )

    if args.against:
        for entry in report["modules"]:
            expected = args.against / Path(entry["out"]).name
            if not expected.is_file():
                entry["against"] = "missing"
                continue
            actual = Path(entry["out"]).read_bytes()
            baseline = expected.read_bytes()
            entry["byte_exact"] = actual == baseline
            entry["token_equal"] = _numeric_lines_equal(actual, baseline)
            entry["semantic_equal"], entry["semantic_compare_error"] = _semantic_txt_equal(Path(entry["out"]), args.against, entry["module"])

    sys.path.insert(0, str(ROOT / "lib" / "fst"))
    from report import write_report
    modules = report.get("modules") or []
    failed = [e for e in modules if not (e.get("byte_exact") or e.get("token_equal") or e.get("semantic_equal") or not args.against)]
    write_report(args.out / "compile_report.fst", "ma.compile", "failed" if failed else "success",
                 input={"ma_dir": str(args.ma), "fst": str(args.fst) if args.fst else None, "format": args.format},
                 output={"directory": str(args.out)},
                 summary={"modules": len(modules), "records": sum(x.get("records", 0) for x in modules), "failed": len(failed)},
                 details=report, exit_code=1 if failed else 0)
    if args.against:
        bad = [e for e in report["modules"] if not (e.get("byte_exact") or e.get("token_equal") or e.get("semantic_equal"))]
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
