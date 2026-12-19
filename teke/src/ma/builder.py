# -*- coding: utf-8 -*-
"""MA builder orchestration.

The low-level record emitters remain in ``build_ma_tree`` and the split-plan
applier; this module is the public MA facade.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Mapping

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))


def build_reference(
    ir_dir: Path,
    out_dir: Path,
    *,
    zip_path: Path | None = None,
) -> Dict[str, Any]:
    from build_ma_tree import build

    if zip_path is None:
        zip_path = Path(__file__).resolve().parents[3] / "_archive" / "MA_from_NVsource.zip"
    return build(Path(zip_path), Path(out_dir), Path(ir_dir))


def apply_split_plan(
    source: Path,
    proposed: Path,
    out: Path,
    *,
    check: bool = False,
) -> Dict[str, Any]:
    from apply_split_plan import apply

    return apply(source, proposed, out, check=check)


def compile_tree(
    ma_dir: Path,
    out_dir: Path,
    *,
    only=None,
    fst_path: Path | None = None,
) -> Dict[str, Any]:
    from ma_compile import compile_ma_tree

    return compile_ma_tree(ma_dir, out_dir, only=only, fst_path=fst_path)


__all__ = ["build_reference", "apply_split_plan", "compile_tree"]
