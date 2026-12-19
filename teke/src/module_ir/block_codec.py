# -*- coding: utf-8 -*-
"""Teke control-flow blocks <-> flat IR operations.

The IR keeps control flow as flat markers (``try_begin``/``else_try_begin``/
``end_try`` and ``try_for_*``).  The canonical Teke surface uses indentation
blocks (``try``/``etry``/``for``).  This module is the only conversion layer
between the two representations.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import operations
from .operands import OperandCodec

try:
    from surface import operator_map
except ImportError:  # pragma: no cover
    from ..surface import operator_map


class BlockSurfaceError(ValueError):
    pass


END_MARKERS = frozenset({"end_try", "try_end"})
LOOP_OPENERS = frozenset({
    "try_for_range", "try_for_range_backwards", "try_for_parties",
    "try_for_agents", "try_for_prop_instances", "try_for_players",
})


def _opcode(operation: Mapping[str, Any]) -> str:
    value = operation.get("opcode")
    return value if isinstance(value, str) else ""


def _is_condition(operation: Mapping[str, Any], table: Mapping[str, Mapping[str, Any]]) -> bool:
    _neg, _ton, base = operator_map.split_prefixes(_opcode(operation))
    row = table.get(base)
    return bool(row and str(row.get("fail", "")).lower() == "true")


def _texts(operation: Mapping[str, Any], codec: OperandCodec, *, module: str, record: int,
           record_name: Optional[str], block: int) -> List[str]:
    result = []
    for value in operation.get("parameters") or []:
        if isinstance(value, str):
            result.append(value)
            continue
        text, note = codec.decode(value, module=module, record=record, record_name=record_name, block=block)
        if note:
            raise BlockSurfaceError("%s: unresolved operand %s" % (_opcode(operation), note))
        result.append(text)
    return result


def _condition_group(operations_list, table, codec, *, module, record, record_name, block) -> str:
    groups: List[List[str]] = []
    current: List[str] = []
    for operation in operations_list:
        opcode = _opcode(operation)
        negated, ton, base = operator_map.split_prefixes(opcode)
        if not table.get(base):
            raise BlockSurfaceError("condition template missing: %s" % opcode)
        params = _texts(operation, codec, module=module, record=record,
                        record_name=record_name, block=block)
        expression = operator_map.render_condition_expression(
            opcode, params, table=table
        )
        if not expression:
            raise BlockSurfaceError("condition cannot render as Teke expression: %s" % opcode)
        current.append(expression)
        if not ton:
            groups.append(current)
            current = []
    if current:
        raise BlockSurfaceError("this_or_next condition has no following condition")

    def group_text(group: List[str]) -> str:
        if len(group) == 1:
            return group[0]
        return "(" + " or ".join(group) + ")"

    if len(groups) == 1:
        return group_text(groups[0])
    return " and ".join(group_text(group) for group in groups)


def _find_block_end(ops, start, end) -> Tuple[int, List[int]]:
    depth = 0
    branches: List[int] = []
    index = start
    while index < end:
        opcode = _opcode(ops[index])
        if opcode == "try_begin" or opcode in LOOP_OPENERS:
            depth += 1
        elif opcode in END_MARKERS:
            if depth == 0:
                return index, branches
            depth -= 1
        elif opcode == "else_try_begin" and depth == 0:
            branches.append(index)
        index += 1
    raise BlockSurfaceError("control-flow block has no matching end_try")


def _flat_lines(ops, codec, *, module, record, record_name, block, indent):
    lines = []
    for operation in ops:
        line = operations.emit_operation(
            operation, codec, module=module, record=record,
            record_name=record_name, block=block,
        )
        lines.append(indent + line)
    return lines


def _condition_header(prefix, conditions, table, codec, *, module, record, record_name, block, indent):
    if not conditions:
        return prefix, []
    try:
        return prefix + " " + _condition_group(
            conditions, table, codec, module=module, record=record,
            record_name=record_name, block=block,
        ), []
    except BlockSurfaceError:
        # A condition row with an incomplete table signature is still valid as
        # a native condition statement inside the block.  This keeps the
        # structural try/etry block without inventing/losing parameters.
        return prefix, _flat_lines(
            conditions, codec, module=module, record=record,
            record_name=record_name, block=block, indent=indent,
        )


def _render_sequence(ops, codec, *, module, record, record_name, block, indent, table):
    lines: List[str] = []
    index = 0
    while index < len(ops):
        operation = ops[index]
        opcode = _opcode(operation)
        if opcode == "try_begin":
            condition_start = index + 1
            condition_end = condition_start
            while condition_end < len(ops) and _is_condition(ops[condition_end], table):
                condition_end += 1
            end_index, branch_indices = _find_block_end(ops, condition_end, len(ops))
            try:
                conditions = ops[condition_start:condition_end]
                body_end = branch_indices[0] if branch_indices else end_index
                header, extra = _condition_header(
                    "try", conditions, table, codec, module=module, record=record,
                    record_name=record_name, block=block, indent=indent + "    ",
                )
                block_lines = [indent + header] + extra
                block_lines.extend(_render_sequence(
                    ops[condition_end:body_end], codec, module=module, record=record,
                    record_name=record_name, block=block, indent=indent + "    ", table=table,
                ))
                for branch_index in branch_indices:
                    branch_condition_start = branch_index + 1
                    branch_condition_end = branch_condition_start
                    while branch_condition_end < len(ops) and _is_condition(ops[branch_condition_end], table):
                        branch_condition_end += 1
                    next_branch = [item for item in branch_indices if item > branch_index]
                    branch_body_end = next_branch[0] if next_branch else end_index
                    branch_header, branch_extra = _condition_header(
                        "etry", ops[branch_condition_start:branch_condition_end],
                        table, codec, module=module, record=record,
                        record_name=record_name, block=block, indent=indent + "    ",
                    )
                    block_lines.append(indent + branch_header)
                    block_lines.extend(branch_extra)
                    block_lines.extend(_render_sequence(
                        ops[branch_condition_end:branch_body_end], codec, module=module,
                        record=record, record_name=record_name, block=block,
                        indent=indent + "    ", table=table,
                    ))
                lines.extend(block_lines)
            except BlockSurfaceError:
                lines.extend(_flat_lines(
                    ops[index:end_index + 1], codec, module=module, record=record,
                    record_name=record_name, block=block, indent=indent,
                ))
            index = end_index + 1
            continue
        if opcode in LOOP_OPENERS:
            end_index, branches = _find_block_end(ops, index + 1, len(ops))
            try:
                params = _texts(operation, codec, module=module, record=record,
                                record_name=record_name, block=block)
                header = operator_map.render_block_header(opcode, params, table=table)
                if not header:
                    raise BlockSurfaceError("loop cannot render as Teke block: %s" % opcode)
                block_lines = [indent + header]
                body_end = branches[0] if branches else end_index
                block_lines.extend(_render_sequence(
                    ops[index + 1:body_end], codec, module=module, record=record,
                    record_name=record_name, block=block, indent=indent + "    ", table=table,
                ))
                for branch_index in branches:
                    branch_condition_start = branch_index + 1
                    branch_condition_end = branch_condition_start
                    while branch_condition_end < len(ops) and _is_condition(ops[branch_condition_end], table):
                        branch_condition_end += 1
                    next_branch = [item for item in branches if item > branch_index]
                    branch_body_end = next_branch[0] if next_branch else end_index
                    branch_header, branch_extra = _condition_header(
                        "etry", ops[branch_condition_start:branch_condition_end],
                        table, codec, module=module, record=record,
                        record_name=record_name, block=block, indent=indent + "    ",
                    )
                    block_lines.append(indent + branch_header)
                    block_lines.extend(branch_extra)
                    block_lines.extend(_render_sequence(
                        ops[branch_condition_end:branch_body_end], codec, module=module,
                        record=record, record_name=record_name, block=block,
                        indent=indent + "    ", table=table,
                    ))
                lines.extend(block_lines)
            except BlockSurfaceError:
                lines.extend(_flat_lines(
                    ops[index:end_index + 1], codec, module=module, record=record,
                    record_name=record_name, block=block, indent=indent,
                ))
            index = end_index + 1
            continue
        if opcode == "else_try_begin" or opcode in END_MARKERS:
            lines.extend(_flat_lines(
                [operation], codec, module=module, record=record,
                record_name=record_name, block=block, indent=indent,
            ))
            index += 1
            continue
        line = operations.emit_operation(
            operation, codec, module=module, record=record,
            record_name=record_name, block=block,
        )
        lines.append(indent + line)
        index += 1
    return lines


def render_operations(
    ops: Sequence[Mapping[str, Any]],
    codec: OperandCodec,
    *,
    module: str,
    record: int,
    record_name: Optional[str],
    block: int,
    indent: str,
    table: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> List[str]:
    table = table or operator_map.load_table()
    try:
        return _render_sequence(
            list(ops), codec, module=module, record=record, record_name=record_name,
            block=block, indent=indent, table=table,
        )
    except BlockSurfaceError:
        # Keep a fully valid native/statement fallback when a block construct
        # cannot be represented safely.
        lines = []
        for operation in ops:
            line = operations.emit_operation(
                operation, codec, module=module, record=record,
                record_name=record_name, block=block,
            )
            lines.append(indent + line)
        return lines


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _add_prefix(opcode: str, prefix: str) -> str:
    negated, ton, base = operator_map.split_prefixes(opcode)
    if prefix == "neg":
        negated = True
    elif prefix == "this_or_next":
        ton = True
    else:
        raise BlockSurfaceError("unknown condition prefix %r" % prefix)
    return ("neg|" if negated else "") + ("this_or_next|" if ton else "") + base


class _ConditionParser:
    def __init__(self, codec: OperandCodec, *, module: str, record: int,
                 record_name: Optional[str], block: int, table):
        self.codec = codec
        self.module = module
        self.record = record
        self.record_name = record_name
        self.block = block
        self.table = table

    def parse(self, text: str) -> List[Dict[str, Any]]:
        return self._parse(self._strip_outer(text.strip()))

    @staticmethod
    def _strip_outer(text: str) -> str:
        while text.startswith("(") and text.endswith(")"):
            depth = 0
            quote = None
            balanced = True
            for index, char in enumerate(text):
                if quote:
                    if char == quote:
                        quote = None
                    continue
                if char in ("'", '"'):
                    quote = char
                elif char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0 and index != len(text) - 1:
                        balanced = False
                        break
            if depth != 0 or not balanced:
                break
            text = text[1:-1].strip()
        return text

    @staticmethod
    def _split(text: str, keyword: str) -> Optional[Tuple[str, str]]:
        depth = 0
        quote = None
        index = 0
        needle = " %s " % keyword
        while index <= len(text) - len(needle):
            char = text[index]
            if quote:
                if char == quote:
                    quote = None
                index += 1
                continue
            if char in ("'", '"'):
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif depth == 0 and text.startswith(needle, index):
                return text[:index].strip(), text[index + len(needle):].strip()
            index += 1
        return None

    def _atomic(self, text: str) -> Dict[str, Any]:
        matched = operator_map.match_condition_atom(text, table=self.table)
        if not matched:
            raise BlockSurfaceError("cannot parse condition expression %r" % text)
        opcode, params = matched
        try:
            parameters = [
                self.codec.encode(
                    token, module=self.module, record=self.record,
                    record_name=self.record_name, block=self.block,
                )
                for token in params
            ]
        except ValueError as exc:
            raise BlockSurfaceError("%s: %s" % (opcode, exc)) from exc
        return {"opcode": opcode, "parameters": parameters, "source_order": 0}

    def _parse(self, text: str) -> List[Dict[str, Any]]:
        text = self._strip_outer(text)
        if not text:
            raise BlockSurfaceError("empty condition expression")
        split = self._split(text, "or")
        if split:
            left, right = split
            left_ops = self._parse(left)
            right_ops = self._parse(right)
            left_ops[0]["opcode"] = _add_prefix(left_ops[0]["opcode"], "this_or_next")
            return left_ops + right_ops
        split = self._split(text, "and")
        if split:
            left, right = split
            return self._parse(left) + self._parse(right)
        if text.startswith("not "):
            inner = self._strip_outer(text[4:].strip())
            ops = self._parse(inner)
            ops[0]["opcode"] = _add_prefix(ops[0]["opcode"], "neg")
            return ops
        return [self._atomic(text)]


def _parse_sequence(lines, start, end, indent, *, codec, module, record, record_name,
                    block, table, condition_parser) -> Tuple[List[Dict[str, Any]], int]:
    parsed: List[Dict[str, Any]] = []
    index = start
    while index < end:
        line_indent, text, line_no = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise BlockSurfaceError("unexpected indentation at line %d" % line_no)
        if text == "try" or text.startswith("try "):
            header = text[3:].strip()
            conditions = condition_parser.parse(header) if header else []
            parsed.append({"opcode": "try_begin", "parameters": [], "source_order": 0})
            parsed.extend(conditions)
            body_start = index + 1
            if body_start >= end or lines[body_start][0] <= indent:
                body, next_index = [], body_start
            else:
                body_indent = lines[body_start][0]
                body, next_index = _parse_sequence(
                    lines, body_start, end, body_indent, codec=codec, module=module,
                    record=record, record_name=record_name, block=block,
                    table=table, condition_parser=condition_parser,
                )
            parsed.extend(body)
            index = next_index
            while index < end and lines[index][0] == indent and (
                lines[index][1] == "etry" or lines[index][1].startswith("etry ")
                or lines[index][1] == "eltry" or lines[index][1].startswith("eltry ")
            ):
                branch_text, branch_line = lines[index][1], lines[index][2]
                keyword_length = 5 if branch_text.startswith("etry") else 6
                branch_header = branch_text[keyword_length:].strip()
                branch_conditions = condition_parser.parse(branch_header) if branch_header else []
                parsed.append({"opcode": "else_try_begin", "parameters": [], "source_order": 0})
                parsed.extend(branch_conditions)
                branch_body_start = index + 1
                if branch_body_start >= end or lines[branch_body_start][0] <= indent:
                    branch_body, index = [], branch_body_start
                else:
                    branch_body, index = _parse_sequence(
                        lines, branch_body_start, end, lines[branch_body_start][0],
                        codec=codec, module=module, record=record,
                        record_name=record_name, block=block, table=table,
                        condition_parser=condition_parser,
                    )
                parsed.extend(branch_body)
            parsed.append({"opcode": "end_try", "parameters": [], "source_order": 0})
            continue
        if text.startswith("for "):
            matched = operator_map.match_loop_header(text, table=table)
            if not matched:
                raise BlockSurfaceError("cannot parse loop header at line %d: %s" % (line_no, text))
            opcode, params = matched
            try:
                parameters = [
                    codec.encode(token, module=module, record=record,
                                  record_name=record_name, block=block)
                    for token in params
                ]
            except ValueError as exc:
                raise BlockSurfaceError("%s: %s" % (opcode, exc)) from exc
            parsed.append({"opcode": opcode, "parameters": parameters, "source_order": 0})
            body_start = index + 1
            if body_start >= end or lines[body_start][0] <= indent:
                body, next_index = [], body_start
            else:
                body, next_index = _parse_sequence(
                    lines, body_start, end, lines[body_start][0], codec=codec,
                    module=module, record=record, record_name=record_name,
                    block=block, table=table, condition_parser=condition_parser,
                )
            parsed.extend(body)
            index = next_index
            while index < end and lines[index][0] == indent and (
                lines[index][1] == "etry" or lines[index][1].startswith("etry ")
                or lines[index][1] == "eltry" or lines[index][1].startswith("eltry ")
            ):
                branch_text, branch_line = lines[index][1], lines[index][2]
                keyword_length = 5 if branch_text.startswith("etry") else 6
                branch_header = branch_text[keyword_length:].strip()
                branch_conditions = condition_parser.parse(branch_header) if branch_header else []
                parsed.append({"opcode": "else_try_begin", "parameters": [], "source_order": 0})
                parsed.extend(branch_conditions)
                branch_body_start = index + 1
                if branch_body_start >= end or lines[branch_body_start][0] <= indent:
                    branch_body, index = [], branch_body_start
                else:
                    branch_body, index = _parse_sequence(
                        lines, branch_body_start, end, lines[branch_body_start][0],
                        codec=codec, module=module, record=record,
                        record_name=record_name, block=block, table=table,
                        condition_parser=condition_parser,
                    )
                parsed.extend(branch_body)
            parsed.append({"opcode": "end_try", "parameters": [], "source_order": 0})
            continue
        if text.startswith("etry") or text.startswith("eltry"):
            break
        tokens = text.split()
        if len(tokens) == 1 and tokens[0] == "try_end":
            tokens[0] = "end_try"
        try:
            parsed.append(operations.parse_operation(
                tokens, codec, module=module, record=record,
                record_name=record_name, block=block, order=0,
            ))
        except operations.OperationSurfaceError as exc:
            raise BlockSurfaceError("line %d: %s" % (line_no, exc)) from exc
        index += 1
    return parsed, index


def parse_operations(
    lines,
    start: int,
    end: int,
    indent: int,
    *,
    codec: OperandCodec,
    module: str,
    record: int,
    record_name: Optional[str],
    block: int,
    table=None,
) -> List[Dict[str, Any]]:
    table = table or operator_map.load_table()
    condition_parser = _ConditionParser(
        codec, module=module, record=record, record_name=record_name,
        block=block, table=table,
    )
    parsed, _index = _parse_sequence(
        lines, start, end, indent, codec=codec, module=module, record=record,
        record_name=record_name, block=block, table=table,
        condition_parser=condition_parser,
    )
    for order, operation in enumerate(parsed):
        operation["source_order"] = order
    return parsed
