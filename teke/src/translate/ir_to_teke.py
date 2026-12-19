# -*- coding: utf-8 -*-
"""5. Canonical IR -> Teke surface (public translator entry)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Mapping

from . import profiles


def load_ir(module: str, ir_dir: Path | str | None = None) -> Dict[str, Any]:
    return profiles.load_ir(module, ir_dir)


def emit_teke(module: str, document: Mapping[str, Any], *, ir_dir=None) -> str:
    return profiles.emit_document(module, document, ir_dir=ir_dir)


def emit_document(module: str, document: Mapping[str, Any], *, ir_dir=None) -> str:
    return emit_teke(module, document, ir_dir=ir_dir)


__all__ = ["load_ir", "emit_teke", "emit_document"]
