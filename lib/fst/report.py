#!/usr/bin/env python3
"""Shared Teke FST/1.1.2 report writer (report schema teke.report.v1)."""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "teke.report.v1"
VERSION = "FST/1.1.2"


def _key(value: str) -> str:
    value = str(value)
    if re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        return value
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _scalar(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return "null"
        return repr(value)
    value = str(value)
    if value and re.fullmatch(r"[A-Za-z0-9_.:/\\-]+", value) and value.lower() not in {"true", "false", "null", "yes", "no", "on", "off"}:
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + '"'


def _write_mapping(data: Mapping[str, Any], depth: int, out: list[str]) -> None:
    pad = " " * (depth * 4)
    for key, value in data.items():
        name = _key(str(key))
        if isinstance(value, Mapping):
            out.append(f"{pad}{name}:")
            _write_mapping(value, depth + 1, out)
        elif isinstance(value, (list, tuple)):
            if value and all(isinstance(x, Mapping) for x in value):
                if str(key) == "item":
                    for item in value:
                        out.append(f"{pad}item:")
                        _write_mapping(item, depth + 1, out)
                else:
                    out.append(f"{pad}{name}:")
                    for index, item in enumerate(value, 1):
                        out.append(f"{pad}    entry_{index:06d}:")
                        _write_mapping(item, depth + 2, out)
            elif any(isinstance(x, (Mapping, list, tuple)) for x in value):
                raise TypeError(f"FST item arrays must contain only objects or only scalars: {key}")
            else:
                out.append(f"{pad}{name}:" + (" " + " ".join(_scalar(x) for x in value) if value else " []"))
        else:
            out.append(f"{pad}{name}={_scalar(value)}")


def write_fst(data: Mapping[str, Any], path: str | Path) -> Path:
    """Write a mapping as FST/1.1.2. Object arrays use repeated item: blocks."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [VERSION, ""]
    _write_mapping(data, 0, lines)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


def make_report(tool: str, status: str, *, started_at: str | None = None,
                finished_at: str | None = None, duration_ms: int | None = None,
                input: Mapping[str, Any] | None = None,
                output: Mapping[str, Any] | None = None,
                summary: Mapping[str, Any] | None = None,
                items: list[Mapping[str, Any]] | None = None,
                exit_code: int | None = None,
                details: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if status not in {"success", "failed", "partial", "cancelled"}:
        raise ValueError("invalid report status: " + status)
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "tool": tool,
        "status": status,
        "started_at": started_at or now,
        "finished_at": finished_at or now,
    }
    if duration_ms is not None:
        report["duration_ms"] = int(duration_ms)
    if exit_code is not None:
        report["exit_code"] = int(exit_code)
    if input:
        report["input"] = dict(input)
    if output:
        report["output"] = dict(output)
    if summary:
        report["summary"] = dict(summary)
    if details:
        report["details"] = dict(details)
    if items:
        report["item"] = [dict(x) for x in items]
    return {"report": report}


def write_report(path: str | Path, tool: str, status: str, **kwargs: Any) -> Path:
    return write_fst(make_report(tool, status, **kwargs), path)


def json_to_report(json_path: str | Path, fst_path: str | Path, *, tool: str,
                   status: str, exit_code: int | None = None) -> Path:
    """Wrap an existing JSON report under the common report envelope."""
    payload = json.loads(Path(json_path).read_text(encoding="utf-8"))
    summary = payload.get("summary") if isinstance(payload, dict) else None
    details = payload if isinstance(payload, dict) else {"result": payload}
    return write_fst(make_report(tool, status, exit_code=exit_code,
                                 summary=summary if isinstance(summary, dict) else None,
                                 details=details), fst_path)
