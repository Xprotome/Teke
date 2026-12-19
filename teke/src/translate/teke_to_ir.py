# -*- coding: utf-8 -*-
"""4. Teke surface -> Canonical IR (public translator entry)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from . import profiles


def parse_teke(
    module: str,
    text: str,
    *,
    ir_dir: Path | str | None = None,
    schema_dir: Path | str | None = None,
) -> Dict[str, Any]:
    return profiles.parse_document(module, text, ir_dir=ir_dir, schema_dir=schema_dir)


def parse_document(
    module: str,
    text: str,
    *,
    ir_dir: Path | str | None = None,
    schema_dir: Path | str | None = None,
) -> Dict[str, Any]:
    return parse_teke(module, text, ir_dir=ir_dir, schema_dir=schema_dir)


__all__ = ["parse_teke", "parse_document"]
