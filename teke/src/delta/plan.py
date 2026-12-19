# -*- coding: utf-8 -*-
"""Build and serialize a delta plan."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Mapping


def build_plan(diff: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "schema": "teke-delta-plan-v1",
        "modules": dict(diff.get("modules") or {}),
    }


def write_plan(plan: Mapping[str, Any], path: Path) -> None:
    Path(path).write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


__all__ = ["build_plan", "write_plan"]
