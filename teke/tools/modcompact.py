#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compose selected tekemods into a new IR context and compile Native TXT.

This is deliberately an *out-of-tree* composer: it never edits the base MA or
Teke tree.  It loads the base Canonical IR, merges mod sections by resource
name, applies explicit `modify.teke` resource patches, and emits the composed
IR/TIRB and TXT into the requested output directory.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "teke" / "src"), str(ROOT / "teke" / "tools"), str(ROOT / "ir" / "src")]

import ma_compile  # noqa: E402
try:
    import modcompact_core as _modcompact_core  # noqa: E402
except ImportError:  # Python reference fallback
    _modcompact_core = None
from ma import layout as ma_fst  # noqa: E402
from module_ir import troops as troops_profile  # noqa: E402
from module_ir.operands import OperandCodec  # noqa: E402
from translate import profiles  # noqa: E402


_RESOURCE_PREFIXES = (
    "trp_", "itm_", "scn_", "mst_", "str_", "snd_", "fac_", "qst_", "pt_",
    "p_", "mnu_", "icon_", "tab_", "anim_", "track_", "psys_", "mesh_",
    "spr_", "script_", "ip_", "mno_", "smpl_", "sf_", "skl_", "imod_",
    "itcp_", "itc_", "itp_", "slot_", "spt_", "spai_", "sfs_", "cmenu_",
    "pf_", "ff_", "ai_", "mst_", "dialog_", "dlga_", "tab_", "icon_",
    "knows_", "tf_", "prsnt_", "spr_", "psys_", "track_", "mesh_",
)


class ModContextCodec(OperandCodec):
    """Operand codec that can bind local names absent from the Native table.

    Mod sections generated from a DR-derived context may contain local names
    such as `answer` and `reduce_campaign_ai` that do not exist in the Native
    operand-name table.  The old Native local-name table is also not a subset of
    the DR local layout: it can occupy all 32 slots with different names.  For
    records coming from a mod section, this codec therefore starts a fresh
    per-block local table and assigns local names in first-use order.  Local
    names are not stored in compiled TXT; only their per-record consistency is
    semantically relevant.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fresh_records = set()
        self.fresh_locals = {}

    def mark_fresh(self, module, names):
        for name in names:
            self.fresh_records.add((module, name))
            self.fresh_locals[(module, name)] = {}

    def _fresh_local(self, token, module, record_name, block):
        blocks = self.fresh_locals.setdefault((module, record_name), {})
        names = blocks.setdefault(block, [])
        if token in names:
            return names.index(token) | (17 << self.bits)
        for index in range(len(names), 256):
            if index >= len(names) or not names[index]:
                while len(names) <= index:
                    names.append("")
                names[index] = token
                return index | (17 << self.bits)
        raise ValueError("local variable table exhausted for %s" % record_name)

    def encode(self, token, **kwargs):
        token_text = str(token)
        module = kwargs.get("module")
        record_name = kwargs.get("record_name")
        if (module, record_name) in self.fresh_records:
            if re.fullmatch(r"[-+]?0[xX][0-9a-fA-F]+", token_text) or re.fullmatch(r"[-+]?\d+", token_text):
                return int(token_text, 0)
            if token_text.startswith("$") or token_text.startswith("@") or re.fullmatch(r"reg\d+", token_text):
                return super().encode(token_text, **kwargs)
            if token_text.startswith(_RESOURCE_PREFIXES):
                return super().encode(token_text, **kwargs)
            if token_text.startswith(("|", "[", "(")):
                return super().encode(token_text, **kwargs)
            local = token_text[1:] if token_text.startswith(":") else token_text
            return self._fresh_local(local, module, record_name, int(kwargs.get("block") or 0))
        return super().encode(token_text, **kwargs)


def _record_name(record: Mapping[str, Any]) -> str:
    ident = record.get("identity") or (record.get("semantic") or {}).get("id") or {}
    return str(ident.get("name") or "")


def _set_build_index(record: Mapping[str, Any], index: int) -> None:
    for holder in (record.get("identity"), (record.get("semantic") or {}).get("id")):
        if isinstance(holder, dict) and "build_index" in holder:
            holder["build_index"] = index


def _load_ir_dir(path: Path) -> Dict[str, Dict[str, Any]]:
    """Load a Canonical IR directory, preferring TIRB over JSON compatibility files."""
    from ir_bridge import load_ir_document
    docs = {}
    files = sorted(Path(path).glob("*.tirb"))
    if not files:
        files = sorted(Path(path).glob("*.ir.json"))
    for file in files:
        doc = load_ir_document(file, project_root=ROOT)
        docs[str(doc.get("module_id"))] = doc
    return docs


def _load_manifest(mod_dir: Path) -> Dict[str, Any]:
    path = mod_dir / "manifest.json"
    if not path.is_file():
        raise SystemExit("mod manifest missing: %s" % path)
    pack = json.loads(path.read_text(encoding="utf-8"))
    author_path = mod_dir / "mod_manifest.fst"
    if author_path.is_file():
        # mod_manifest.fst is author intent; manifest.json is generated pack
        # metadata.  Keep both instead of treating one as a substitute for
        # the other.
        from modmap_build import parse_manifest
        author = parse_manifest(author_path)
        if pack.get("id") and author.get("id") != pack.get("id"):
            raise SystemExit("%s: author manifest id %r does not match pack id %r" % (
                mod_dir, author.get("id"), pack.get("id")))
        pack["author_manifest"] = author
        pack["pack_kind"] = "authored_mod"
    elif pack.get("closure_target"):
        # Generated closure is a build artifact, not an author-authored Mod.
        # Its closure metadata must drive composition explicitly.
        pack["pack_kind"] = "closure"
    elif pack.get("left") or pack.get("right"):
        pack["pack_kind"] = "generated_delta"
    else:
        pack["pack_kind"] = "generated_pack"
    return pack


def _closure_upsert(target_records: List[Dict[str, Any]], incoming: List[Dict[str, Any]]) -> Dict[str, int]:
    """Apply only actual closure differences; identical Native context stays base-owned."""
    index = {_record_name(record): i for i, record in enumerate(target_records)}
    counts = {"added": 0, "changed": 0, "unchanged": 0}
    for record in incoming:
        name = _record_name(record)
        if name in index:
            current = target_records[index[name]]
            if current.get("semantic") == record.get("semantic"):
                counts["unchanged"] += 1
                continue
            target_records[index[name]] = record
            counts["changed"] += 1
        else:
            index[name] = len(target_records)
            target_records.append(record)
            counts["added"] += 1
    return counts


def _read_native_face_table(base_tree: Optional[Path], fallback_tree: Optional[Path] = None) -> dict:
    def read_one(tree: Optional[Path]) -> Dict[str, int]:
        if tree is None:
            return {}
        fst_path = Path(tree) / "module_architecture.fst"
        if not fst_path.is_file():
            return {}
        document = ma_fst.read(fst_path)
        face_table, _samples = ma_compile.load_definitions(document, Path(tree))
        return face_table

    primary = read_one(Path(base_tree) if base_tree else None)
    fallback = read_one(Path(fallback_tree) if fallback_tree else None)
    # The uploaded raw Native tree and the reconstructed MAteketree contain
    # complementary named face-key definitions.  Merge only missing names;
    # the explicitly selected base_tree remains authoritative on conflicts.
    for name, value in fallback.items():
        primary.setdefault(name, value)
    return primary


def _infer_face_table(text: str, base_troops: Mapping[str, Any], known: Mapping[str, int]) -> Dict[str, int]:
    """Resolve labels like face_key_0002 from the corresponding base troop.

    The closure/frontier mod sections use the troops surface's fallback labels
    when the source face value is not one of the Native named constants.  The
    original value is still present on the matching base troop, so a label can
    be resolved by record name without inventing any face data.
    """
    import re

    table = dict(known)
    by_name = {}
    for record in base_troops.get("records") or []:
        name = _record_name(record)
        if name:
            by_name[name] = record
    current = None
    labels = {}
    for raw in text.splitlines():
        m = re.match(r"^    ([A-Za-z_]\w*):\s*$", raw)
        if m:
            current = m.group(1)
            continue
        m = re.match(r"^        face_code_([12]) = (\S+)\s*$", raw)
        if m and current:
            labels.setdefault(current, {})[m.group(1)] = m.group(2)
    import module_ir.troops as tp

    for name, entries in labels.items():
        record = by_name.get(name)
        if record is None:
            continue
        # union_docs contains fresh-name placeholders so references can be
        # resolved while parsing.  They are not Native face sources and must
        # not be fed into _face_pair as if they were complete troop records.
        semantic = record.get("semantic") or {}
        if not isinstance(semantic.get("face_key_1"), list):
            continue
        first, second = tp._face_pair(record, name)
        values = {"1": tp._face_value(first), "2": tp._face_value(second)}
        for slot, label in entries.items():
            if label == "0":
                continue
            value = values[slot]
            if not value:
                continue
            old = table.get(label)
            if old is not None and old != value:
                # A fallback label in a mod can legitimately shadow a Native
                # label with the same spelling; the per-record base value is
                # authoritative for this mod's fields.
                table[label] = value
            else:
                table[label] = value
    return table


def _record_names_in_section(text: str) -> List[str]:
    names = []
    for raw in text.splitlines():
        # Record declarations normally use `name:`.  String resources use a
        # mapping surface (`str_name: "text"`) on the same indentation level,
        # so requiring the line to end in ':' silently omitted every string
        # record from the fresh-name/operand context.
        if not raw.startswith("    ") or raw.startswith("        "):
            continue
        head, separator, _tail = raw.strip().partition(":")
        if separator and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head):
            names.append(head)
    return names


def _parse_section(module: str, text: str, *, base_ir: Path, codec: OperandCodec,
                   faction_index: Mapping[str, int], face_table: Mapping[str, int],
                   sound_samples: List[Mapping[str, Any]]) -> Dict[str, Any]:
    profile = profiles.PROFILES[module]
    return ma_compile._parse_file(
        profile,
        text,
        codec=codec,
        module=module,
        factions_index=faction_index,
        face_table=face_table,
        sound_samples=sound_samples,
    )


def _apply_resource_patches(module: str, document: Dict[str, Any], mod_dir: Path,
                            mod_id: str) -> List[Dict[str, Any]]:
    if module != "items":
        return []
    from modmap_build import parse_modifications, _apply_operation, _item_name

    paths = [mod_dir / "modify.teke"] + sorted(mod_dir.glob("*.modify.teke"))
    changes = []
    for path in paths:
        if path.is_file():
            changes.extend(parse_modifications(path))
    if not changes:
        return []
    by_name = {}
    for record in document.get("records") or []:
        by_name.setdefault(_item_name(record), []).append(record)
    applied = []
    for change in changes:
        target = change["target"]
        if target.startswith("item_"):
            target = target[5:]
        if target.startswith("itm_"):
            target = target[4:]
        records = by_name.get(target)
        if not records:
            raise SystemExit("%s: modify target item %s not found" % (mod_id, target))
        for record in records:
            for op in change["operations"]:
                _apply_operation(record, op, mod_id)
        applied.append({"mod_id": mod_id, "resource": "items." + target,
                        "operations": change["operations"]})
    return applied


def _ordered_mod_ids(mods_dir: Path, requested: Optional[List[str]]) -> List[str]:
    order_path = mods_dir / "order.json"
    order = []
    if order_path.is_file():
        data = json.loads(order_path.read_text(encoding="utf-8"))
        order = list(data.get("order") or [])
    available = [p.name for p in sorted(mods_dir.iterdir()) if p.is_dir() and (p / "manifest.json").is_file()]
    if requested:
        missing = [x for x in requested if x not in available]
        if missing:
            raise SystemExit("requested mods not found: " + ", ".join(missing))
        selected = set(requested)
        return [x for x in order if x in selected] + [x for x in requested if x not in order]
    return [x for x in order if x in available] + [x for x in available if x not in order]


def _merge_supplement(docs: Dict[str, Dict[str, Any]], supplement: Dict[str, Dict[str, Any]], core=None) -> None:
    for module, source in supplement.items():
        target = docs.setdefault(module, {"ir_version": "1.0.0", "module_id": module, "records": [], "preservation": {}})
        records = target.setdefault("records", [])
        if core is not None:
            core.merge_unique_records(records, source.get("records") or [])
            continue
        existing = {_record_name(r) for r in records}
        for record in source.get("records") or []:
            name = _record_name(record)
            if name and name not in existing:
                records.append(copy.deepcopy(record))
                existing.add(name)
        for i, record in enumerate(records):
            _set_build_index(record, i)


def compose(base_ir: Path, base_tree: Optional[Path], mods_dir: Path,
            selected: List[str], out_dir: Path, supplement_ir: Optional[Path] = None,
            merge_supplement: bool = False, base_variables: Optional[Path] = None,
            supplement_variables: Optional[Path] = None, core_backend: str = "auto",
            tirb_backend: str = "auto") -> Dict[str, Any]:
    base_ir = Path(base_ir)
    out_dir = Path(out_dir)
    if core_backend not in ("auto", "python", "c"):
        raise ValueError("unknown composer core backend: %s" % core_backend)
    core = _modcompact_core if core_backend in ("auto", "c") else None
    if core_backend == "c" and core is None:
        raise SystemExit("C Mod Composer core is not built")
    if tirb_backend not in ("auto", "python"):
        raise ValueError("unknown TIRB Writer backend: %s" % tirb_backend)
    mods_dir = Path(mods_dir)
    if not base_ir.is_dir():
        raise SystemExit("base IR directory does not exist: %s" % base_ir)
    if not mods_dir.is_dir():
        raise SystemExit("mods directory does not exist: %s" % mods_dir)
    if supplement_ir is not None and not Path(supplement_ir).is_dir():
        raise SystemExit("supplement IR directory does not exist: %s" % supplement_ir)
    if base_tree is not None and not Path(base_tree).is_dir():
        raise SystemExit("base MA tree directory does not exist: %s" % base_tree)
    if base_variables is not None and not Path(base_variables).is_file():
        raise SystemExit("base variables file does not exist: %s" % base_variables)
    if supplement_ir is not None and supplement_variables is not None and not Path(supplement_variables).is_file():
        raise SystemExit("supplement variables file does not exist: %s" % supplement_variables)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    docs = _load_ir_dir(base_ir)
    supplement = _load_ir_dir(Path(supplement_ir)) if supplement_ir else {}
    if merge_supplement:
        _merge_supplement(docs, supplement, core=core)
    base_global_names = Path(base_variables).read_text(encoding="utf-8-sig").splitlines() if base_variables and Path(base_variables).is_file() else []
    supplement_global_names = Path(supplement_variables).read_text(encoding="utf-8-sig").splitlines() if supplement_variables and Path(supplement_variables).is_file() else []
    global_names = list(base_global_names)
    for name in supplement_global_names:
        if name and name not in global_names:
            global_names.append(name)
    faction_names, faction_index = profiles.factions("items", base_ir)
    base_face = _read_native_face_table(
        Path(base_tree) if base_tree and Path(base_tree).is_dir() else None,
        fallback_tree=(ROOT / "MAteketree") if (ROOT / "MAteketree").is_dir() else None,
    )
    base_sounds_doc = docs.get("sounds") or {}
    supplement_sounds = ((supplement.get("sounds") or {}).get("preservation") or {}).get("sound_samples") or []
    base_samples = list((base_sounds_doc.get("preservation") or {}).get("sound_samples") or [])
    sound_samples = list(supplement_sounds) if len(supplement_sounds) >= len(base_samples) else base_samples
    if sound_samples and (base_sounds_doc.get("preservation") or {}).get("sound_samples") is not None:
        base_sounds_doc.setdefault("preservation", {})["sound_samples"] = sound_samples
    # Build a union name context.  First add any DR-only resource that the
    # selected mods reference but that is absent from the Native base; then
    # append placeholders for records the mod sections themselves will add.
    selected_mods = []
    section_texts = {}
    closure_reports = {}
    manifest_reports = {}
    for mod_id in selected:
        mod_dir = mods_dir / mod_id
        manifest = _load_manifest(mod_dir)
        sections = manifest.get("sections") or []
        if isinstance(sections, dict):
            sections = list(sections)
        if manifest.get("pack_kind") == "closure":
            closure_target = manifest.get("closure_target")
            if not isinstance(closure_target, str) or not re.fullmatch(r"[A-Za-z_][\w]*:[A-Za-z_][\w]*", closure_target):
                raise SystemExit("%s: invalid closure_target %r" % (mod_id, closure_target))
            full_modules = manifest.get("full_modules") or []
            if not isinstance(full_modules, list) or any(module not in sections for module in full_modules):
                raise SystemExit("%s: full_modules must be a subset of closure sections" % mod_id)
            apply_modes = manifest.get("apply") or {}
            for module in sections:
                expected = "replace" if module in full_modules else "upsert"
                actual = apply_modes.get(module) if isinstance(apply_modes, dict) else None
                if actual != expected:
                    raise SystemExit("%s: closure section %s must declare apply=%s (got %r)" % (
                        mod_id, module, expected, actual))
            closure_reports[mod_id] = {
                "target": closure_target,
                "nodes": manifest.get("nodes"),
                "source_ir": manifest.get("source_ir"),
                "full_modules": list(full_modules),
                "sections": list(sections),
                "applied": {},
            }
        manifest_reports[mod_id] = {
            "pack_kind": manifest.get("pack_kind", "generated_pack"),
            "author_manifest": manifest.get("author_manifest"),
            "generated_manifest_id": manifest.get("id"),
            "closure_target": manifest.get("closure_target"),
            "full_modules": list(manifest.get("full_modules") or []),
            "apply": dict(manifest.get("apply") or {}),
        }
        selected_mods.append((mod_id, mod_dir, manifest, sections))
        for module in sections:
            section_path = mod_dir / (module + ".teke")
            if section_path.is_file():
                section_texts[(mod_id, module)] = section_path.read_text(encoding="utf-8")
    global_refs = set()
    for text in section_texts.values():
        global_refs.update(re.findall(r"\$([A-Za-z_][A-Za-z0-9_]*)", text))
    if global_refs and base_variables is None:
        raise SystemExit("Mod sections reference global variables but no base variables.txt was supplied")
    if global_refs and supplement_ir is not None and supplement_variables is None:
        raise SystemExit("supplement IR is active and Mod sections reference globals, but no supplement variables.txt was supplied")
    # Resolve names that the mods reference but Native does not have.  These
    # are added as explicit resource records, not as a blanket DR base.
    supplement_by_name = {}
    def _aliases(module, name):
        aliases = {name}
        if module == "map_icons":
            aliases.add("icon_" + (name.split("_", 1)[1] if name.startswith("icon_") else name))
        elif module == "scripts":
            aliases.add("script_" + (name[len("script_"):] if name.startswith("script_") else name))
        elif module == "animations":
            aliases.add("anim_" + (name[len("anim_"):] if name.startswith("anim_") else name))
        elif module == "game_menus":
            aliases.add("mnu_" + (name[len("menu_"):] if name.startswith("menu_") else name))
        elif module == "tableaus":
            aliases.add("tableau_" + (name[len("tab_"):] if name.startswith("tab_") else name))
        elif module == "tracks":
            aliases.add("track_" + (name.rsplit(".", 1)[0] if "." in name else name))
        return aliases
    for module, document in supplement.items():
        for record in document.get("records") or []:
            name = _record_name(record)
            if name:
                for alias in _aliases(module, name):
                    supplement_by_name.setdefault(alias, []).append((module, record))
    tokens = set()
    for text in section_texts.values():
        tokens.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))
    supplement_candidates = {}
    for name in sorted(tokens):
        entries = supplement_by_name.get(name)
        if not entries:
            continue
        # Strings/mission templates and similar resources whose names are
        # referenced by a mod are safe to import from the supplement.
        if not name.startswith(("str_", "mst_", "itm_", "trp_", "snd_", "scn_", "fac_", "qst_", "pt_", "p_", "prsnt_", "tab_", "anim_", "mesh_", "icon_", "mnu_", "script_")):
            continue
        for module, record in entries:
            supplement_candidates.setdefault(module, []).append(record)
    for module, candidates in supplement_candidates.items():
        target = docs.setdefault(module, {"ir_version": "1.0.0", "module_id": module, "records": [], "preservation": {}})
        records = target.setdefault("records", [])
        if core is not None:
            core.merge_unique_records(records, candidates)
        else:
            existing = {_record_name(r) for r in records}
            for record in candidates:
                record_name = _record_name(record)
                if record_name and record_name not in existing:
                    records.append(copy.deepcopy(record))
                    existing.add(record_name)
                    _set_build_index(records[-1], len(records) - 1)
    # Only record-list isolation is needed: context construction appends
    # placeholders but does not mutate the nested base records.
    union_docs = {
        module: {**document, "records": list(document.get("records") or [])}
        for module, document in docs.items()
    }
    for (mod_id, module), text in section_texts.items():
        document = union_docs.setdefault(module, {"ir_version": "1.0.0", "module_id": module, "records": [], "preservation": {}})
        existing = {_record_name(r) for r in document.get("records") or []}
        for name in _record_names_in_section(text):
            if name in existing:
                continue
            index = len(document.setdefault("records", []))
            document["records"].append({
                "identity": {"domain": "native", "namespace": module, "name": name, "build_index": index},
                "semantic": {"id": {"domain": "native", "namespace": module, "name": name, "build_index": index}},
            })
            existing.add(name)
    with tempfile.TemporaryDirectory(prefix="modcompact_context_") as context_dir:
        context_root = Path(context_dir)
        for module, document in union_docs.items():
            (context_root / (module + ".ir.json")).write_text(
                json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
            )
        codec = ModContextCodec(context_root)
        if global_names:
            codec.globals = list(global_names)
        merged_counts: Dict[str, int] = {}
        patches: List[Dict[str, Any]] = []
        for mod_id, mod_dir, manifest, sections in selected_mods:
            apply = manifest.get("apply") or {}
            for module in sections:
                section_path = mod_dir / (module + ".teke")
                if not section_path.is_file():
                    raise SystemExit("%s: missing section %s" % (mod_id, section_path))
                text = section_path.read_text(encoding="utf-8")
                codec.mark_fresh(module, _record_names_in_section(text))
                face_table = base_face
                if module == "troops":
                    # Face labels may come from either the base or a supplemental
                    # (DR-derived) context; use both when resolving fallback names.
                    combined = {"records": list((docs.get("troops") or {}).get("records") or []) +
                                            list((supplement.get("troops") or {}).get("records") or [])}
                    face_table = _infer_face_table(text, combined, base_face)
                parsed = _parse_section(
                    module, text, base_ir=base_ir, codec=codec,
                    faction_index=faction_index, face_table=face_table,
                    sound_samples=sound_samples,
                )
                target = docs.setdefault(module, {"ir_version": "1.0.0", "module_id": module, "records": [], "preservation": {}})
                mode = apply.get(module, "upsert") if isinstance(apply, dict) else "upsert"
                if manifest.get("pack_kind") == "closure" and module not in (manifest.get("full_modules") or []):
                    counts = _closure_upsert(target.setdefault("records", []), list(parsed["records"]))
                    closure_reports[mod_id]["applied"][module] = counts
                elif mode == "replace":
                    target["records"] = list(parsed["records"])
                    if core is not None:
                        core.reindex_records(target["records"])
                    if manifest.get("pack_kind") == "closure":
                        closure_reports[mod_id]["applied"][module] = {
                            "replaced_module_records": len(parsed["records"])
                        }
                elif mode == "upsert":
                    if core is not None:
                        core.upsert_records(target.setdefault("records", []), parsed["records"])
                    else:
                        index = {_record_name(r): i for i, r in enumerate(target.get("records") or [])}
                        for record in parsed["records"]:
                            name = _record_name(record)
                            if name in index:
                                target["records"][index[name]] = record
                            else:
                                index[name] = len(target["records"])
                                target["records"].append(record)
                elif mode == "replace_txt":
                    # Raw TXT sections are outside this Teke-only composer.
                    raise SystemExit("%s: replace_txt is not supported by modcompact" % mod_id)
                else:
                    raise SystemExit("%s: unsupported apply mode %s" % (mod_id, mode))
                for i, record in enumerate(target["records"]):
                    _set_build_index(record, i)
                patches.extend(_apply_resource_patches(module, target, mod_dir, mod_id))
                merged_counts[module] = len(target["records"])
    # Write composed JSON IR and TIRB, then compile TXT from the same docs.
    # Canonical persistent output is TIRB; JSON remains an explicit compatibility copy.
    tirb_dir = out_dir / "ir"
    json_dir = out_dir / "json_compat"
    txt_dir = out_dir / "txt"
    for directory in (json_dir, tirb_dir, txt_dir):
        directory.mkdir(parents=True, exist_ok=True)
    from ir_bridge import save_ir_document
    registry = ma_compile._registry()
    report_modules = []
    from ir_v1 import ir_to_txt
    for module, document in sorted(docs.items()):
        (json_dir / (module + ".ir.json")).write_text(
            json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        save_ir_document(document, tirb_dir / (module + ".tirb"), project_root=ROOT, tirb_backend=tirb_backend)
        report_modules.append({"module": module, "records": len(document.get("records") or [])})
    return {"format": "modcompact_v1", "base_ir": str(base_ir), "mods": selected,
            "modifications": patches, "modules": report_modules,
            "initial_modules": {k: len(v.get("records") or []) for k, v in docs.items()},
            "closures": closure_reports,
            "manifest_provenance": manifest_reports,
            "out": str(out_dir), "txt_dir": str(txt_dir),
            "global_names": len(global_names), "encoding": None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-ir", type=Path, default=ROOT / "build" / "dr_ir")
    ap.add_argument("--base-tree", type=Path, default=ROOT / "ma_reference" / "warband_native")
    ap.add_argument("--supplement-ir", type=Path)
    ap.add_argument("--merge-supplement", action="store_true")
    ap.add_argument("--mods-dir", type=Path, default=ROOT / "mods")
    ap.add_argument("--ids", default="", help="comma-separated mod ids; default: order.json")
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "modcompact")
    ap.add_argument("--txe-encoding", "--txt-encoding", dest="txt_encoding", default="utf-8")
    ap.add_argument("--compile", action="store_true")
    ap.add_argument("--core-backend", choices=("auto", "python", "c"), default="auto")
    ap.add_argument("--tirb-backend", choices=("auto", "python"), default="auto")
    ap.add_argument("--support-dir", type=Path, default=ROOT / "vendor" / "Native")
    ap.add_argument("--base-variables", type=Path)
    ap.add_argument("--supplement-variables", type=Path)
    args = ap.parse_args(argv)
    requested = [x.strip() for x in args.ids.split(",") if x.strip()] or None
    selected = _ordered_mod_ids(Path(args.mods_dir), requested)
    base_variables = args.base_variables or (ROOT / "vendor" / "Native" / "variables.txt" if (ROOT / "vendor" / "Native" / "variables.txt").is_file() else None)
    supplement_variables = args.supplement_variables or (ROOT / "vendor" / "DR" / "variables.txt" if (ROOT / "vendor" / "DR" / "variables.txt").is_file() else None)
    result = compose(Path(args.base_ir), args.base_tree, Path(args.mods_dir), selected, Path(args.out), supplement_ir=args.supplement_ir, merge_supplement=args.merge_supplement, base_variables=base_variables, supplement_variables=supplement_variables, core_backend=args.core_backend, tirb_backend=args.tirb_backend)
    import ma_compile as mc
    if args.compile:
        from ir_v1 import ir_to_txt
        ir_to_txt.TARGET_FORMAT["encoding"] = args.txt_encoding
        registry = mc._registry()
        compiled = []
        from ir_bridge import load_ir_document
        for module in sorted(result["initial_modules"]):
            document = load_ir_document(Path(args.out) / "ir" / (module + ".tirb"), project_root=ROOT)
            target = Path(args.out) / "txt" / registry[module]
            ir_to_txt.compile_document(document, target)
            compiled.append({"module": module, "file": target.name, "bytes": target.stat().st_size})
        result["compile"] = {"encoding": args.txt_encoding, "modules": compiled, "result": "PASS"}
        result["encoding"] = args.txt_encoding
    support_rows = []
    if args.support_dir and Path(args.support_dir).is_dir():
        support_out = Path(args.out) / "support"
        support_out.mkdir(parents=True, exist_ok=True)
        compiled_names = set(mc._registry().values())
        for file in sorted(Path(args.support_dir).iterdir()):
            if not file.is_file() or file.name in compiled_names or file.name == "module.ini":
                continue
            shutil.copy2(file, support_out / file.name)
            support_rows.append({"file": file.name, "bytes": file.stat().st_size})
        result["support_files"] = support_rows
        if result.get("global_names"):
            variables_path = support_out / "variables.txt"
            base_vars = Path(base_variables).read_text(encoding="utf-8-sig").splitlines() if base_variables and Path(base_variables).is_file() else []
            extra_vars = Path(supplement_variables).read_text(encoding="utf-8-sig").splitlines() if supplement_variables and Path(supplement_variables).is_file() else []
            merged_vars = list(base_vars)
            for name in extra_vars:
                if name and name not in merged_vars:
                    merged_vars.append(name)
            variables_path.write_text("\n".join(merged_vars) + "\n", encoding="utf-8")
    (Path(args.out) / "modcompact_report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    sys.path.insert(0, str(ROOT / "lib" / "fst"))
    from report import write_report
    write_report(Path(args.out) / "run_report.fst", "mod.compose", "success",
                 input={"base_ir": str(args.base_ir), "mods_dir": str(args.mods_dir), "mods": selected},
                 output={"directory": str(args.out), "txt_dir": result.get("txt_dir")},
                 summary={"mods": len(selected), "modules": len(result.get("modules") or []),
                          "modifications": len(result.get("modifications") or [])},
                 details=result, exit_code=0)
    print(json.dumps({k: v for k, v in result.items() if k != "modules"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
