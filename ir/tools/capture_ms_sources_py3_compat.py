#!/usr/bin/env python3
"""Rebuild typed MS source captures from an isolated Python-3-compatible NVsource copy.

This imports Native Module System data modules as Python data only. It does not
execute Native Processors and is not a Python 2.7 runtime emulator.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib
import json
import sys
import gzip
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "recovered" / "compat" / "NVsource"
DEFAULT_MANIFEST = ROOT / "recovered" / "ms_source_capture_manifest.json"
DEFAULT_OUT = ROOT / "build" / "ms_source_capture"


def encode(value, counts):
    if isinstance(value, tuple):
        counts["tuple"] += 1
        return {"$container": "tuple", "items": [encode(x, counts) for x in value]}
    if isinstance(value, list):
        counts["list"] += 1
        return {"$container": "list", "items": [encode(x, counts) for x in value]}
    if isinstance(value, dict):
        counts["dict"] += 1
        return {"$container": "dict", "items": {str(k): encode(v, counts) for k, v in value.items()}}
    if isinstance(value, bool):
        counts["bool"] += 1
        return value
    if isinstance(value, int):
        counts["int"] += 1
        return value
    if isinstance(value, float):
        counts["float"] += 1
        return value
    if isinstance(value, str):
        counts["str"] += 1
        return value
    if value is None:
        counts["null"] += 1
        return None
    raise TypeError("unsupported source value type: %s" % type(value).__name__)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--allow-source-hash-mismatch", action="store_true")
    args = ap.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    sys.path.insert(0, str(args.source_dir.resolve()))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for entry in manifest["modules"]:
        source_file = args.source_dir / entry["source_file"]
        actual_hash = sha256(source_file)
        expected_hash = entry["source_sha256_original"]
        if actual_hash != expected_hash and not args.allow_source_hash_mismatch:
            raise RuntimeError("source hash mismatch for %s: expected %s, got %s" % (entry["module_id"], expected_hash, actual_hash))
        module_name = Path(entry["source_file"]).stem
        module = importlib.import_module(module_name)
        data = getattr(module, entry["data_variable"])
        if not isinstance(data, list):
            raise TypeError("%s.%s must be a list" % (module_name, entry["data_variable"]))
        counts = Counter()
        payload = {
            "source_file": entry["source_file"],
            "source_sha256_original": expected_hash,
            "data": encode(data, counts),
        }
        target = args.out_dir / (entry["module_id"] + ".json.gz")
        with target.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as compressed:
                compressed.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        rows.append({
            "module_id": entry["module_id"],
            "source_file": entry["source_file"],
            "record_count": len(data),
            "source_sha256_original": expected_hash,
            "compat_source_sha256": actual_hash,
            "artifact": str(target),
            "compressed_bytes": target.stat().st_size,
            "container_type_counts": dict(sorted(counts.items())),
        })
        print("%s captured %d" % (entry["module_id"], len(data)), flush=True)
    output_manifest = {
        "capture_version": manifest.get("capture_version", "1.0.0"),
        "capture_kind": "python3_compat_import_snapshot",
        "runtime": "Python 3; not Python 2.7",
        "compatibility_change": manifest.get("compatibility_change", "isolated compatibility source copy"),
        "modules": rows,
        "summary": {"modules": len(rows), "records": sum(x["record_count"] for x in rows)},
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(output_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output_manifest["summary"], ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
