# -*- coding: utf-8 -*-
"""Shared operation statement emission/parsing for module profiles."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .operands import OperandCodec


class OperationSurfaceError(ValueError):
    """Raised when an operation cannot be emitted or parsed."""


def _sugar_table():
    try:
        from surface import operator_map
    except Exception:
        return None
    try:
        return operator_map.load_table()
    except Exception:
        return None


def _native_head(token: str) -> bool:
    try:
        from ms.core import OPERATIONS
    except Exception:
        return True
    base = token.split("|", 1)[0]
    # Table-only aliases are not native commands; known prefixes are handled by
    # the native parser itself.
    return token in OPERATIONS or (token != base and base in OPERATIONS)


def emit_operation(
    operation: Mapping[str, Any],
    codec: OperandCodec,
    *,
    module: str,
    record: int,
    record_name: Optional[str] = None,
    block: int = 0,
    condition: Optional[bool] = None,
) -> str:
    opcode = operation.get("opcode")
    params = operation.get("parameters")
    if not isinstance(opcode, str) or not isinstance(params, Sequence):
        raise OperationSurfaceError("operation needs opcode and parameters")
    parts = [opcode]
    notes: List[str] = []
    texts = []
    for value in params:
        if isinstance(value, str):
            parts.append(value)
            texts.append(value)
            continue
        text, note = codec.decode(
            value, module=module, record=record, record_name=record_name, block=block
        )
        parts.append(text)
        texts.append(text)
        if note:
            notes.append(note)

    if not notes:
        table = _sugar_table()
        if table is not None:
            from surface.operator_map import render_operation

            sugar = render_operation(opcode, texts, table=table, condition=condition)
            if sugar:
                return sugar

    line = " ".join(parts)
    if notes:
        unique = list(dict.fromkeys(notes))
        line += "  # unresolved: " + "; ".join(unique)
    return line


def parse_operation(
    tokens: Sequence[str],
    codec: OperandCodec,
    *,
    module: str,
    record: int,
    record_name: Optional[str] = None,
    block: int = 0,
    order: int = 0,
) -> Dict[str, Any]:
    tokens = [token for token in tokens if token]
    if not tokens:
        raise OperationSurfaceError("empty operation")
    # Native operations are still the primary form.  A line that does not
    # start with a native command (or starts with an explicit ConditionMarker)
    # is matched against the canonical operator table.
    line_text = " ".join(tokens)
    looks_like_sugar = (
        tokens[0].startswith("?")
        or not _native_head(tokens[0])
        or " = " in line_text
        or " == " in line_text
        or " != " in line_text
        or " >= " in line_text
        or " <= " in line_text
        or " > " in line_text
        or " < " in line_text
        or " += " in line_text
        or " -= " in line_text
        or " *= " in line_text
        or " /= " in line_text
        or any(ch in tokens[0] for ch in ".([")
    )
    if looks_like_sugar:
        try:
            from surface.operator_map import (
                load_table, match_condition_atom, match_surface_line,
            )
        except Exception:
            load_table = match_surface_line = match_condition_atom = None
        matched = None
        if load_table is not None and tokens[0].startswith("?"):
            table = load_table()
            expression = line_text[1:].strip()
            if expression.startswith("not "):
                inner = expression[4:].strip()
                if inner.startswith("(") and inner.endswith(")"):
                    inner = inner[1:-1].strip()
                atom = match_condition_atom(inner, table=table)
                if atom:
                    atom = ("neg|" + atom[0], atom[1])
                matched = atom
            else:
                matched = match_condition_atom(expression, table=table)
        elif match_surface_line is not None:
            matched = match_surface_line(line_text, table=load_table())
        if matched:
            opcode, params_text = matched
            try:
                parameters = [
                    codec.encode(
                        token,
                        module=module,
                        record=record,
                        record_name=record_name,
                        block=block,
                    )
                    for token in params_text
                ]
            except ValueError as exc:
                raise OperationSurfaceError("%s: %s" % (opcode, exc)) from exc
            return {"opcode": opcode, "parameters": parameters, "source_order": order}

    opcode = tokens[0]
    try:
        params = [
            codec.encode(
                token, module=module, record=record, record_name=record_name, block=block
            )
            for token in tokens[1:]
        ]
    except ValueError as exc:
        raise OperationSurfaceError("%s: %s" % (opcode, exc)) from exc
    return {"opcode": opcode, "parameters": params, "source_order": order}
