#!/usr/bin/env python3
"""Repeatable local microbenchmarks for MA layout and TIRB codec paths.

This is deliberately not an end-to-end Native/MSpy pipeline benchmark.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "teke" / "src"), str(ROOT / "ir" / "src")]

from ma import layout  # noqa: E402
from tirb.v02 import read_file, write_file  # noqa: E402


class _CatalogueStub:
    """No operation definitions are needed by this data-only codec workload."""

    cat_sha = bytes(32)
    profile_sha = bytes(32)
    syntax_sha = bytes(32)

    def resolve(self, opcode: str):
        return None


def measure(fn, warmup: int, runs: int):
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000.0)
    ordered = sorted(samples)
    p95_index = min(len(ordered) - 1, int(0.95 * len(ordered)))
    return {
        "samples_ms": [round(x, 3) for x in samples],
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(ordered[p95_index], 3),
    }


def run(warmup: int = 3, runs: int = 7):
    if warmup < 0 or runs < 3:
        raise ValueError("warmup must be >= 0 and runs must be >= 3")
    fst_path = ROOT / "teke" / "layouts" / "module_architecture.fst"
    names_path = ROOT / "teke" / "catalogue" / "operand_names.json"
    if not fst_path.is_file() or not names_path.is_file():
        raise FileNotFoundError("required MA FST or operand_names.json input is missing")

    fst_doc = layout.read(fst_path)
    names = json.loads(names_path.read_text(encoding="utf-8"))
    records = [
        {
            "identity": {"domain": "teke", "namespace": "abc", "name": key, "build_index": i},
            "semantic": {"kind": key, "payload": value},
        }
        for i, (key, value) in enumerate(sorted(names.items()))
    ]
    document = {
        "ir_version": "1.0.0",
        "module_id": "abc",
        "records": records,
        "preservation": {"source": "teke/catalogue/operand_names.json"},
    }

    with tempfile.TemporaryDirectory(prefix="teke-microbench-") as temp_dir:
        temp = Path(temp_dir)
        fst_out = temp / "module_architecture.fst"
        tirb_out = temp / "abc.tirb"
        catalogue = _CatalogueStub()

        ma_parse = measure(lambda: layout.read(fst_path), warmup, runs)
        ma_write = measure(lambda: layout.write(fst_out, fst_doc), warmup, runs)
        tirb_encode = measure(lambda: write_file(document, tirb_out, catalogue), warmup, runs)
        write_file(document, tirb_out, catalogue)
        tirb_decode = measure(lambda: read_file(tirb_out), warmup, runs)
        decoded, _ = read_file(tirb_out)
        if len(decoded.get("records", [])) != len(records):
            raise RuntimeError("TIRB microbenchmark roundtrip record count mismatch")

        sha256 = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        return {
            "schema_version": "1.0.0",
            "status": "microbenchmark_not_end_to_end_baseline",
            "warmup_runs": warmup,
            "measured_runs": runs,
            "environment": {
                "python": sys.version.split()[0],
                "platform": sys.platform,
                "machine": platform.machine(),
                "processor": platform.processor(),
                "visible_cpu_count": os.cpu_count(),
            },
            "ma_fst": {
                "input": str(fst_path.relative_to(ROOT)),
                "input_bytes": fst_path.stat().st_size,
                "input_sha256": sha256(fst_path),
                "modules": len(fst_doc["modules"]),
                "records": sum(len(x["records"]) for x in fst_doc["modules"]),
                "parse": ma_parse,
                "serialize": ma_write,
            },
            "tirb_abc_shaped": {
                "source": str(names_path.relative_to(ROOT)),
                "source_bytes": names_path.stat().st_size,
                "source_sha256": sha256(names_path),
                "records": len(records),
                "output_bytes": tirb_out.stat().st_size,
                "output_sha256": sha256(tirb_out),
                "encode_only": tirb_encode,
                "decode_only": tirb_decode,
                "note": "Existing operand_names catalogue represented as ABC-shaped IR records; not a production Canonical IR/ABCIR dataset.",
            },
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--out", type=Path, help="optional JSON result path")
    args = parser.parse_args(argv)
    result = run(args.warmup, args.runs)
    encoded = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        out = args.out if args.out.is_absolute() else ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(encoded + "\n", encoding="utf-8")
        result["result_file"] = str(out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
