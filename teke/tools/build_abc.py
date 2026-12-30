#!/usr/bin/env python3
"""Build ABCIR (abc.tirb) from operand_names.json + Native sidecars + 27 module IR.

ABC = Auxiliary Background Catalogue. 8 kinds per ir_schema.fst ABCRecord:

  kind              | index_semantics | source
  ------------------|-----------------|-----------------
  global_variables  | generated       | operand_names.json.global_variables
  quick_strings     | generated       | operand_names.json.quick_strings
  locals            | generated       | operand_names.json.locals
  dialog_states     | generated       | operand_names.json.namespaces.dialog_states (name->idx)
  game_variables    | external        | teke/catalogue/game_variables.txt (key=value)
  variable_uses     | derived_stat    | vendor/Native/variable_uses.txt (1 per global var)
  tag_uses          | disabled        | 空（NVsource 原版 add_tag_use 是 pass）
  resource_symbols  | ir_derived      | 27 个模块 tirb 的 record.identity

Usage:
    python teke/tools/build_abc.py --ir-dir build/y6 --out-dir build/y6
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def _setup_paths():
    root = Path.cwd()
    for p in (root / "teke/src", root / "ir/src", root / "lib/fst"):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)
    return root


def _read_lines(path: Path):
    if not path.is_file():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _sha(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _dialog_states_list(ns_dict: dict):
    """dict[ name -> index ] -> list[ name ] with list[idx] == name"""
    if not ns_dict:
        return []
    max_idx = max(ns_dict.values())
    out = [None] * (max_idx + 1)
    for name, idx in ns_dict.items():
        if 0 <= idx <= max_idx:
            out[idx] = name
    return [x for x in out if x is not None]


def _parse_game_vars(lines):
    """game_variables.txt: key = value（含注释 / 空行）。保留原始 line。"""
    out = []
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" in stripped:
            k, _, v = stripped.partition("=")
            out.append({
                "line": i,
                "key": k.strip(),
                "value": v.strip(),
                "raw": line,
            })
    return out


def _collect_resource_symbols(ir_dir: Path):
    """从 ir_dir/*.tirb 收集 record.identity（跳过 abc.tirb）。"""
    from ir_bridge import load_ir_document
    entries = []
    for tirb in sorted(ir_dir.glob("*.tirb")):
        module = tirb.stem
        if module == "abc":
            continue
        try:
            doc = load_ir_document(tirb)
        except Exception as e:
            print(f"[警告] 读取 {tirb.name} 失败: {e}", file=sys.stderr)
            continue
        for i, rec in enumerate(doc.get("records", [])):
            ident = rec.get("identity") or {}
            name = ident.get("name") or f"compiled-index-{i}"
            entries.append({
                "domain": ident.get("domain", "native"),
                "namespace": ident.get("namespace", module),
                "name": name,
                "build_index": ident.get("build_index", i),
            })
    return entries


def _make_record(index, kind, entries, source_file, source_sha, index_semantics, status, notes):
    return {
        "identity": {
            "domain": "native",
            "namespace": "abc",
            "name": kind,
            "build_index": index,
        },
        "semantic": {
            "kind": kind,
            "entries": entries,
            "source_file": source_file,
            "source_sha256": source_sha,
            "index_semantics": index_semantics,
            "status": status,
            "notes": notes,
        },
        "preservation": {},
    }


def build_abc(root: Path, ir_dir: Path, out_dir: Path):
    from ir_bridge import save_ir_document

    operand = json.loads((root / "teke/catalogue/operand_names.json").read_text(encoding="utf-8"))

    gv_entries = operand.get("global_variables", [])
    qs_entries = operand.get("quick_strings", [])
    locals_entries = operand.get("locals", {})
    ns = operand.get("namespaces", {})
    ds_entries = _dialog_states_list(ns.get("dialog_states", {}))

    gv_game_path = root / "teke/catalogue/game_variables.txt"
    game_vars_entries = _parse_game_vars(_read_lines(gv_game_path))

    vu_path = root / "vendor/Native/variable_uses.txt"
    if vu_path.is_file():
        vu_entries = []
        for line in _read_lines(vu_path):
            line = line.strip()
            if line and line.isdigit():
                vu_entries.append(int(line))
    else:
        vu_entries = [1] * len(gv_entries)

    tu_path = root / "vendor/Native/tag_uses.txt"
    tu_entries = []
    if tu_path.is_file():
        for line in _read_lines(tu_path):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split()
            if parts and parts[0].isdigit():
                try:
                    tu_entries.append(int(parts[0]))
                except ValueError:
                    pass

    rs_entries = _collect_resource_symbols(ir_dir)

    records = [
        _make_record(0, "global_variables", gv_entries, "operand_names.json",
                     _sha(root / "teke/catalogue/operand_names.json"),
                     "generated", "verified",
                     ["variables.txt 顺序；前 100 reserved_01..reserved_100，index 100 = caravan_escort_state"]),
        _make_record(1, "quick_strings", qs_entries, "operand_names.json",
                     _sha(root / "teke/catalogue/operand_names.json"),
                     "generated", "verified",
                     ["quick_strings.txt 顺序；跨模块共享"]),
        _make_record(2, "locals", locals_entries, "operand_names.json",
                     _sha(root / "teke/catalogue/operand_names.json"),
                     "generated", "verified",
                     ["每 record 首次 destination 使用分配"]),
        _make_record(3, "dialog_states", ds_entries, "operand_names.json",
                     _sha(root / "teke/catalogue/operand_names.json"),
                     "generated", "verified",
                     ["15 固定 + 追加输出状态；来自 namespaces.dialog_states 反转"]),
        _make_record(4, "game_variables", game_vars_entries, "teke/catalogue/game_variables.txt",
                     _sha(gv_game_path),
                     "external", "partial",
                     ["手改输入（Buffer_sizes 等引擎配置），非编译器生成；teke 持有权威副本"]),
        _make_record(5, "variable_uses", vu_entries, "vendor/Native/variable_uses.txt",
                     _sha(vu_path),
                     "derived_stat", "verified" if vu_path.is_file() else "unverified",
                     ["U=1-D+R；当前 Native 数据全 1"]),
        _make_record(6, "tag_uses", tu_entries, "vendor/Native/tag_uses.txt",
                     _sha(tu_path),
                     "disabled", "verified",
                     ["NVsource 原版 add_tag_use 是 pass；空表不代表所有 tag 未使用"]),
        _make_record(7, "resource_symbols", rs_entries, f"{ir_dir.name}/*.tirb",
                     "",
                     "ir_derived", "verified",
                     ["从 27 模块 record.identity 收集（domain/namespace/name/build_index）"]),
    ]

    abc_doc = {
        "ir_version": "1.0.0",
        "module_id": "abc",
        "records": records,
        "preservation": {
            "source_path": str(ir_dir),
            "source_filename": "abc.tirb",
            "source_sha256": "",
            "source_encoding": "utf-8",
            "line_ending": "LF",
            "reader_version": "1.0.0",
            "source_format_version": "1",
            "sidecar_files": [],
            "diagnostics": [],
            "semantic_fingerprint": "",
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    tirb_path = out_dir / "abc.tirb"
    save_ir_document(abc_doc, tirb_path, project_root=root)
    json_compat = out_dir / "json_compat"
    json_compat.mkdir(exist_ok=True)
    (json_compat / "abc.ir.json").write_text(
        json.dumps(abc_doc, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )

    summary = {
        "abc_tirb": str(tirb_path),
        "json_compat": str(json_compat / "abc.ir.json"),
        "records": len(records),
        "kinds": {
            r["semantic"]["kind"]: (
                len(r["semantic"]["entries"])
                if isinstance(r["semantic"]["entries"], (list, dict))
                else 1
            )
            for r in records
        },
        "status": "success",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main():
    ap = argparse.ArgumentParser(description="Build ABCIR from operand_names + sidecars + IR dir")
    ap.add_argument("--ir-dir", type=Path, required=True,
                    help="IR 目录（含 27 个模块 tirb）；resource_symbols 从这里收集")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="输出目录（默认同 --ir-dir）")
    args = ap.parse_args()

    root = _setup_paths()
    ir_dir = args.ir_dir.resolve()
    out_dir = args.out_dir.resolve() if args.out_dir else ir_dir
    if not ir_dir.is_dir():
        print(f"[错误] ir_dir 不存在：{ir_dir}", file=sys.stderr)
        return 2

    try:
        build_abc(root, ir_dir, out_dir)
    except Exception as e:
        print(f"[错误] ABC 生成失败：{type(e).__name__}: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
