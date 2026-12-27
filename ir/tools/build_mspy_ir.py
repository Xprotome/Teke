#!/usr/bin/env python3
"""Build MS-origin Canonical IR from an NVsource-style Python Module System tree.

The source tree is copied to a temporary compatibility workspace. Only the five
legacy Python-2 print statements in header_troops.py are converted; input files
are never modified. This imports module data only and does not run processors.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IR_ROOT = ROOT / "ir" if (ROOT / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else ROOT
REGISTRY = IR_ROOT / "schemas" / "v1" / "module_registry.json"
CAPTURE_SCRIPT = IR_ROOT / "tools" / "capture_ms_sources_py3_compat.py"
# wired by wire_config_profile.sh: env > config > 默认路径
try:
    import sys as _sys_cfg
    if str(ROOT / "teke" / "src") not in _sys_cfg.path:
        _sys_cfg.path.insert(0, str(ROOT / "teke" / "src"))
    from config import resolve_profile as _resolve_profile
    OP_PROFILE = _resolve_profile(ROOT)
except Exception:
    OP_PROFILE = IR_ROOT / "build" / "operation_profile_v0.4.json.gz"
    if not OP_PROFILE.is_file(): OP_PROFILE = ROOT / "teke" / "catalogue" / "operation_profile_v0.4.json.gz"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_compat_copy(source: Path, destination: Path) -> None:
    def ignore(_directory: str, names: list[str]) -> set[str]:
        return {n for n in names if n in {"__pycache__", ".git", ".pytest_cache"} or n.endswith(".pyc")}

    shutil.copytree(source, destination, ignore=ignore)
    header = destination / "header_troops.py"
    if header.is_file():
        text = header.read_text(encoding="utf-8")
        # The known NVsource Python-2 compatibility delta is limited to these
        # simple print statements. Do not run a broad source-to-source rewrite.
        converted, count = re.subn(r"(?m)^(\s*)print (?!\()(.+)$", r"\1print(\2)", text)
        if count not in (0, 5):
            raise RuntimeError(f"header_troops.py: expected 5 legacy print statements, converted {count}; refusing an unknown rewrite")
        if count:
            header.write_text(converted, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source_dir", type=Path, help="NVsource data-module directory")
    ap.add_argument("out_dir", type=Path, help="new MS-origin IR output directory")
    ap.add_argument("--force", action="store_true", help="backup and replace an existing output directory")
    args = ap.parse_args()

    source = args.source_dir.resolve()
    out = args.out_dir.resolve()
    if not source.is_dir():
        raise SystemExit(f"MSpy source directory not found: {source}")
    if source.name.lower() == "drsource":
        raise SystemExit("DRsource/W.R.E.C.K. is not yet supported by this NVsource adapter; use an NVsource directory or wait for the DRsource-specific adapter.")
    if not REGISTRY.is_file():
        raise SystemExit(f"IR module registry not found: {REGISTRY}")
    if not OP_PROFILE.is_file():
        raise SystemExit(
            "Missing authoritative operation profile: " + str(OP_PROFILE) +
            ". MSpy IR opcode names cannot be resolved safely; restore/build this profile first."
        )
    final_capture = IR_ROOT / "build" / "ms_source_capture"
    if (out.exists() or final_capture.exists()) and not args.force:
        existing = [str(p) for p in (out, final_capture) if p.exists()]
        raise SystemExit("Existing MSpy build artifacts would be replaced: " + ", ".join(existing) + " (use --force to replace after backup)")

    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    entries = registry.get("modules", [])
    if len(entries) != 27:
        raise SystemExit(f"Expected 27 Canonical IR modules in registry, found {len(entries)}")

    manifest_modules = []
    for entry in entries:
        source_file = entry.get("source_file")
        variable = entry.get("source_dataset")
        path = source / str(source_file)
        if not source_file or not variable or not path.is_file():
            raise SystemExit(f"MSpy source is incomplete: expected {source_file!r} for module {entry.get('module_id')!r} in {source}")
        manifest_modules.append({
            "module_id": entry["module_id"],
            "source_file": source_file,
            "data_variable": variable,
            "source_sha256_original": sha256(path),
        })

    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=out.name + ".mspy-tmp-", dir=out.parent))
    compat = work / "compat_source"
    capture = work / "capture"
    temp_ir = work / "ir"
    manifest_path = work / "capture_manifest.json"
    started = time.time()
    success = False
    try:
        print(f"[MSpy] Source: {source}", flush=True)
        print("[MSpy] Creating isolated Python-3 compatibility copy; source remains unchanged.", flush=True)
        make_compat_copy(source, compat)
        manifest = {
            "capture_version": "1.0.0",
            "compatibility_change": "temporary Python 3 compatibility copy; header_troops.py legacy print statements only",
            "modules": manifest_modules,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print("[MSpy] Capturing module data (no Native Processor execution).", flush=True)
        subprocess.run([
            sys.executable, str(CAPTURE_SCRIPT),
            "--source-dir", str(compat),
            "--manifest", str(manifest_path),
            "--out-dir", str(capture),
        ], check=True)

        print("[MSpy] Converting captures to Canonical IR v1 and validating schemas.", flush=True)
        sys.path.insert(0, str(IR_ROOT / "src"))
        import ir_v1.ms_to_ir as ms_to_ir
        ms_to_ir.CAPTURE_DIR = capture
        ms_to_ir.OUT_DIR = temp_ir
        # Scan each validated in-memory document before it is serialized. This
        # preserves the all-modules-before-TIRB guard without reopening and
        # parsing all 27 JSON files in a separate pass.
        unknown = 0
        def scan_unknown_opcodes(doc):
            nonlocal unknown
            stack = [doc]
            while stack:
                value = stack.pop()
                if isinstance(value, dict):
                    op = value.get("opcode")
                    if isinstance(op, str) and op.startswith("unknown_opcode_"):
                        unknown += 1
                    stack.extend(value.values())
                elif isinstance(value, list):
                    stack.extend(value)

        report = ms_to_ir.run(on_document=scan_unknown_opcodes)
        summary = report.get("summary", {})
        if summary.get("total") != 27 or summary.get("schema_validated") != 27 or summary.get("failed") != 0:
            raise RuntimeError("MSpy IR build incomplete; report: " + json.dumps(summary, ensure_ascii=False))
        if unknown:
            raise RuntimeError(f"{unknown} operation entries remain unresolved; check {OP_PROFILE}")

        # Persist TIRB as the primary Canonical IR representation. JSON remains
        # available in a dedicated compatibility directory.
        sys.path.insert(0, str(ROOT / "teke" / "src"))
        from ir_bridge import save_ir_document, load_ir_document
        json_compat = temp_ir / "json_compat"
        json_compat.mkdir()
        for json_path in sorted(temp_ir.glob("*.ir.json")):
            document = json.loads(json_path.read_text(encoding="utf-8"))
            tirb_path = temp_ir / (document["module_id"] + ".tirb")
            save_ir_document(document, tirb_path, project_root=ROOT, tirb_backend="auto")
            restored = load_ir_document(tirb_path, project_root=ROOT)
            if restored != document:
                raise RuntimeError("lossless TIRB read-back mismatch: %s" % document["module_id"])
            json_path.rename(json_compat / json_path.name)

        shutil.copy2(capture / "manifest.json", temp_ir / "capture_manifest.json")
        build_report = {
            "pipeline": "MSpy Python source -> typed capture -> Canonical IR v1",
            "source_dir": str(source),
            "capture_dir": str(final_capture),
            "source_kind": source.name,
            "source_modules": manifest_modules,
            "summary": summary,
            "unresolved_opcode_entries": unknown,
            "elapsed_seconds": round(time.time() - started, 3),
            "limitations": [
                "Imports Python data modules only; does not execute Native Processors or emulate Python 2.7 runtime.",
                "The compatibility copy changes only the five known legacy print statements in header_troops.py.",
                "This adapter is validated for NVsource-style trees; DRsource/W.R.E.C.K. requires a separate adapter.",
            ],
        }
        (temp_ir / "mspy_build_report.json").write_text(json.dumps(build_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.path.insert(0, str(ROOT / "lib" / "fst"))
        from report import write_report
        write_report(temp_ir / "mspy_build_report.fst", "ir.build-mspy", "success",
                     duration_ms=int((time.time() - started) * 1000),
                     input={"source_dir": str(source), "source_kind": source.name},
                     output={"ir_dir": str(out), "capture_dir": str(final_capture)},
                     summary={"modules_total": summary.get("total", 0),
                              "modules_validated": summary.get("schema_validated", 0),
                              "modules_failed": summary.get("failed", 0),
                              "unresolved_opcode_entries": unknown},
                     details=build_report, exit_code=0)

        stamp = time.strftime("%Y%m%d-%H%M%S")
        if final_capture.exists():
            backup_capture = final_capture.with_name(final_capture.name + ".backup-" + stamp)
            final_capture.rename(backup_capture)
            print(f"[MSpy] Previous capture backed up to: {backup_capture}", flush=True)
        if out.exists():
            backup = out.with_name(out.name + ".backup-" + stamp)
            out.rename(backup)
            print(f"[MSpy] Previous output backed up to: {backup}", flush=True)
        final_capture.parent.mkdir(parents=True, exist_ok=True)
        capture.rename(final_capture)
        temp_ir.rename(out)
        success = True
        print(json.dumps(build_report["summary"], ensure_ascii=False, indent=2), flush=True)
        print(f"[MSpy] Capture: {final_capture}", flush=True)
        print(f"[MSpy] Complete: {out}", flush=True)
        return 0
    except BaseException as exc:
        try:
            sys.path.insert(0, str(ROOT / "lib" / "fst"))
            from report import write_report
            write_report(work / "run_report.fst", "ir.build-mspy", "failed",
                         duration_ms=int((time.time() - started) * 1000),
                         input={"source_dir": str(source)}, output={"requested_ir_dir": str(out)},
                         summary={"error_type": type(exc).__name__},
                         items=[{"level": "error", "code": "build_failed", "message": str(exc)}],
                         exit_code=1)
        except Exception as report_exc:
            print(f"[MSpy] Failed to write FST failure report: {report_exc}", file=sys.stderr, flush=True)
        print(f"[MSpy] Temporary work and diagnostics retained at: {work}", file=sys.stderr, flush=True)
        raise
    finally:
        # Keep failed workspaces for diagnosis; remove only after a successful build.
        if success:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
