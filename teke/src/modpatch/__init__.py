"""Structured patches for Canonical IR operation sequences."""
from .operations import (
    PatternError, StructureError, MatchError, parse_pattern,
    build_structure, flatten_structure, find_matches, MatchSpan,
    OperationPatch, apply_operation_patch, parse_operation_patch_source,
)

__all__ = [
    "PatternError", "StructureError", "MatchError", "parse_pattern",
    "build_structure", "flatten_structure", "find_matches", "MatchSpan",
    "OperationPatch", "apply_operation_patch", "parse_operation_patch_source",
]
