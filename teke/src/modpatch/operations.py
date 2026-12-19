# -*- coding: utf-8 -*-
"""Structural matching for Warband Canonical IR operation sequences.

This is an initial OperationPatch matching engine, not yet a source-language
integration. It consumes canonical {opcode, parameters, source_order} records.
Pattern syntax is intentionally indentation-based and independent from the
ordinary Teke expression parser.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


class PatternError(ValueError):
    """Invalid structural pattern."""


class StructureError(ValueError):
    """Malformed operation control structure."""


class MatchError(ValueError):
    """A requested unique match was not found or was ambiguous."""


@dataclass
class OperationNode:
    operation: Dict[str, Any]
    index: int
    depth: int

    @property
    def opcode(self) -> str:
        return str(self.operation.get("opcode", ""))


@dataclass
class BranchNode:
    kind: str
    header: OperationNode
    children: List[Any] = field(default_factory=list)


@dataclass
class BlockNode:
    kind: str                    # try | loop
    opener: OperationNode
    branches: List[BranchNode]
    closer: OperationNode
    start: int                   # inclusive flat operation index
    end: int                     # exclusive flat operation index
    depth: int


@dataclass
class SequenceNode:
    children: List[Any]
    start: int
    end: int
    depth: int = 0


@dataclass
class OperandToken:
    text: str


@dataclass
class OperationPattern:
    opcode: str
    parameters: Tuple[Any, ...] = ()


@dataclass
class EllipsisPattern:
    pass


@dataclass
class BlockPattern:
    kind: str
    body: "SequencePattern"
    branch: str = "any"         # any | first | all


@dataclass
class ExclusionPattern:
    body: "SequencePattern"


@dataclass
class SequencePattern:
    elements: List[Any]
    depth: str = "0"             # 0 | any | positive integer
    where: List[Tuple[str, str, Any]] = field(default_factory=list)
    exclusions: List[ExclusionPattern] = field(default_factory=list)


@dataclass(frozen=True)
class MatchSpan:
    start: int                   # inclusive flat operation index
    end: int                     # exclusive flat operation index
    depth: int
    node_kind: str
    captures: Dict[str, Any]


_TRY_OPEN = "try_begin"
_ELSE = "else_try_begin"
_END = "end_try"
_LOOP_OPENERS = {
    "try_for_range", "try_for_range_backwards", "try_for_parties",
    "try_for_agents", "try_for_prop_instances", "try_for_players",
    "try_for_teams", "try_for_factions", "try_for_troops",
}


def _opcode(op: Dict[str, Any]) -> str:
    value = op.get("opcode")
    if not isinstance(value, str) or not value:
        raise StructureError("operation is missing a non-empty opcode")
    return value


def build_structure(operations: Sequence[Dict[str, Any]]) -> SequenceNode:
    """Build a structural view while retaining the original flat IR indices.

    Warband's `try_begin` / `else_try_begin` / `end_try` form one branching
    block. `try_for_*` / `end_try` form loop blocks. `this_or_next` remains an
    ordinary operation; later validation can group such semantic chains.
    """
    flat = list(operations)

    def parse_seq(pos: int, depth: int, stop: Tuple[str, ...] = ()):
        nodes = []
        while pos < len(flat):
            op = flat[pos]
            code = _opcode(op)
            if code in stop:
                return nodes, pos
            if code in (_ELSE, _END):
                raise StructureError("unexpected %s at operation %d" % (code, pos))
            if code == _TRY_OPEN or code in _LOOP_OPENERS or code.startswith("try_for_"):
                kind = "try" if code == _TRY_OPEN else "loop"
                opener = OperationNode(op, pos, depth)
                first = BranchNode("try" if kind == "try" else "loop", opener)
                children, pos = parse_seq(pos + 1, depth + 1, (_ELSE, _END))
                first.children = children
                branches = [first]
                while pos < len(flat) and _opcode(flat[pos]) == _ELSE:
                    header = OperationNode(flat[pos], pos, depth)
                    branch = BranchNode("else_try", header)
                    children, pos = parse_seq(pos + 1, depth + 1, (_ELSE, _END))
                    branch.children = children
                    branches.append(branch)
                if pos >= len(flat) or _opcode(flat[pos]) != _END:
                    raise StructureError("%s at operation %d has no end_try" % (code, opener.index))
                closer = OperationNode(flat[pos], pos, depth)
                nodes.append(BlockNode(kind, opener, branches, closer, opener.index, pos + 1, depth))
                pos += 1
                continue
            nodes.append(OperationNode(op, pos, depth))
            pos += 1
        if stop:
            return nodes, pos
        return nodes, pos

    nodes, pos = parse_seq(0, 0)
    if pos != len(flat):
        raise StructureError("unconsumed operation sequence at %d" % pos)
    return SequenceNode(nodes, 0, len(flat), 0)


def flatten_structure(root: SequenceNode) -> List[Dict[str, Any]]:
    """Flatten a structural view back to the original operation stream."""
    out: List[Dict[str, Any]] = []
    def emit(nodes):
        for node in nodes:
            if isinstance(node, OperationNode):
                out.append(node.operation)
            elif isinstance(node, BlockNode):
                out.append(node.opener.operation)
                for index, branch in enumerate(node.branches):
                    if index:
                        out.append(branch.header.operation)
                    emit(branch.children)
                out.append(node.closer.operation)
            else:
                raise StructureError("unknown structural node %r" % (node,))
    emit(root.children)
    return out


def _parse_value(raw: str) -> Any:
    raw = raw.strip()
    if not raw:
        raise PatternError("empty operation parameter")
    if raw.startswith("$") and re.fullmatch(r"\$[A-Za-z_]\w*", raw):
        return raw
    try:
        value = ast.literal_eval(raw)
        return value
    except (ValueError, SyntaxError):
        if re.fullmatch(r"-?\d+", raw):
            return int(raw)
        if re.fullmatch(r"-?(?:\d+\.\d*|\.\d+)", raw):
            return float(raw)
        return OperandToken(raw)


def _split_commas(source: str) -> List[str]:
    out, start, quote, escaped, depth = [], 0, None, False, 0
    for i, ch in enumerate(source):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(source[start:i].strip())
            start = i + 1
    out.append(source[start:].strip())
    return out


def parse_pattern(source: str) -> SequencePattern:
    """Parse the first TSPL slice syntax.

    Supported directives inside a pattern block:
      ...                       same-level, arbitrary-length gap
      try: / loop:              explicitly descend into a nested block
      without:                  reject candidates containing this sub-pattern
      depth = 0|1|any            constrain the search depth
      where:                    opcode/parameter/count predicates

    `after:` is an action wrapper and may surround the pattern. Its insertion
    semantics are deliberately not handled by this matcher module.
    """
    raw_lines = []
    for number, raw in enumerate(source.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if "\t" in raw[:indent]:
            raise PatternError("line %d: tabs are not valid indentation" % number)
        raw_lines.append((indent, stripped, number))
    if not raw_lines:
        raise PatternError("empty pattern")

    # Strip one optional `after:` / `match:` wrapper.
    if raw_lines[0][1] in ("after:", "match:"):
        base = raw_lines[0][0]
        raw_lines = [(i - base - 4, t, n) for i, t, n in raw_lines[1:]]
        raw_lines = [(max(0, i), t, n) for i, t, n in raw_lines]

    def parse_level(index: int, indent: int, stop_indent: Optional[int] = None):
        elements, depth_mode, where, exclusions = [], "0", [], []
        while index < len(raw_lines):
            current_indent, text, line_no = raw_lines[index]
            if current_indent < indent:
                break
            if current_indent > indent:
                raise PatternError("line %d: unexpected indentation" % line_no)
            if text.startswith("depth"):
                m = re.fullmatch(r"depth\s*=\s*(0|[1-9]\d*|any)", text)
                if not m: raise PatternError("line %d: invalid depth constraint" % line_no)
                depth_mode = m.group(1); index += 1; continue
            if text == "where:":
                index += 1
                while index < len(raw_lines) and raw_lines[index][0] > indent:
                    wi, wt, wn = raw_lines[index]
                    if wi != indent + 4: raise PatternError("line %d: invalid where indentation" % wn)
                    m = re.fullmatch(r"(opcode|parameter\[\d+\]|op_count)\s*(==|!=|>=|<=|>|<)\s*(.+)", wt)
                    if not m: raise PatternError("line %d: invalid where predicate %r" % (wn, wt))
                    key, op, value = m.groups(); parsed_value = _parse_value(value)
                    if key == "opcode" and isinstance(parsed_value, OperandToken):
                        parsed_value = parsed_value.text
                    where.append((key, op, parsed_value))
                    index += 1
                continue
            if text == "without:":
                index += 1
                if index >= len(raw_lines) or raw_lines[index][0] <= indent:
                    raise PatternError("line %d: without: requires a nested pattern" % line_no)
                child_indent = raw_lines[index][0]
                child, index = parse_level(index, child_indent)
                exclusions.append(ExclusionPattern(child)); continue
            if text in ("try:", "loop:"):
                index += 1
                if index >= len(raw_lines) or raw_lines[index][0] <= indent:
                    body = SequencePattern([])
                else:
                    body_indent = raw_lines[index][0]
                    body, index = parse_level(index, body_indent)
                elements.append(BlockPattern("try" if text == "try:" else "loop", body))
                continue
            if text == "...":
                elements.append(EllipsisPattern()); index += 1; continue
            if text.startswith("block("):
                raise PatternError("line %d: block(...) expression form is not part of the preferred TSPL surface; use try:/loop:" % line_no)
            parts = _split_commas(text)
            if not parts or not re.fullmatch(r"[A-Za-z_][\w|]*", parts[0]):
                raise PatternError("line %d: expected an operation pattern, got %r" % (line_no, text))
            elements.append(OperationPattern(parts[0], tuple(_parse_value(x) for x in parts[1:])))
            index += 1
        return SequencePattern(elements, depth_mode, where, exclusions), index

    base_indent = raw_lines[0][0]
    pattern, end = parse_level(0, base_indent)
    if end != len(raw_lines):
        raise PatternError("could not parse pattern near line %d" % raw_lines[end][2])
    return pattern


def _value_match(expected: Any, actual: Any, captures: Dict[str, Any],
                 parameter_resolver=None, parameter_index: int = 0) -> bool:
    if isinstance(expected, str) and expected.startswith("$"):
        name = expected[1:]
        if name in captures:
            return captures[name] == actual
        captures[name] = actual
        return True
    if isinstance(expected, OperandToken):
        if parameter_resolver is not None:
            try:
                expected = parameter_resolver(expected.text, parameter_index)
            except Exception as exc:
                raise PatternError("cannot resolve operand %r: %s" % (expected.text, exc)) from exc
        else:
            raise PatternError(
                "symbolic operand %r requires an operand resolver (e.g. OperandCodec)" % expected.text
            )
    return type(expected) is type(actual) and expected == actual


def _operation_match(pattern: OperationPattern, node: OperationNode, captures: Dict[str, Any],
                     parameter_resolver=None) -> bool:
    op = node.operation
    if pattern.opcode != "*" and pattern.opcode != op.get("opcode"):
        return False
    params = op.get("parameters", [])
    if len(pattern.parameters) > len(params):
        return False
    for index, (expected, actual) in enumerate(zip(pattern.parameters, params)):
        if not _value_match(expected, actual, captures, parameter_resolver, index):
            return False
    return True


def _compare(actual: Any, op: str, expected: Any) -> bool:
    try:
        return {"==": lambda: actual == expected, "!=": lambda: actual != expected,
                ">": lambda: actual > expected, "<": lambda: actual < expected,
                ">=": lambda: actual >= expected, "<=": lambda: actual <= expected}[op]()
    except (TypeError, KeyError):
        return False


def _where_ok(pattern: SequencePattern, nodes: Sequence[Any], parameter_resolver=None) -> bool:
    ops = []
    def collect(items):
        for node in items:
            if isinstance(node, OperationNode):
                ops.append(node.operation)
            elif isinstance(node, BlockNode):
                ops.append(node.opener.operation)
                for branch in node.branches:
                    if branch.header.index != node.opener.index:
                        ops.append(branch.header.operation)
                    collect(branch.children)
                ops.append(node.closer.operation)
    collect(nodes)
    for key, op, expected in pattern.where:
        if key == "op_count":
            actual = len(ops)
            if not _compare(actual, op, expected): return False
        elif key == "opcode":
            if not any(_compare(item.get("opcode"), op, expected) for item in ops): return False
        else:
            idx = int(re.search(r"\[(\d+)\]", key).group(1))
            if isinstance(expected, OperandToken):
                if parameter_resolver is None: raise PatternError("where predicate symbolic operand requires an operand resolver")
                expected = parameter_resolver(expected.text, idx)
            if not any(idx < len(item.get("parameters", [])) and _compare(item["parameters"][idx], op, expected) for item in ops): return False
    return True


def _match_sequence(pattern: SequencePattern, nodes: Sequence[Any], start: int,
                    captures: Dict[str, Any], parameter_resolver=None) -> List[Tuple[int, Dict[str, Any]]]:
    results = []

    def walk(pi: int, ni: int, cap: Dict[str, Any]):
        if pi >= len(pattern.elements):
            consumed = nodes[start:ni]
            if _where_ok(pattern, consumed, parameter_resolver) and not _excluded(pattern, consumed, parameter_resolver):
                results.append((ni, cap))
            return
        item = pattern.elements[pi]
        if isinstance(item, EllipsisPattern):
            # Ellipsis is a gap between anchors. At pattern edges it consumes
            # nothing; internally it spans same-parent siblings only.
            if pi == 0 or pi == len(pattern.elements) - 1:
                walk(pi + 1, ni, dict(cap))
            else:
                for end in range(ni, len(nodes) + 1):
                    walk(pi + 1, end, dict(cap))
            return
        if ni >= len(nodes): return
        node = nodes[ni]
        if isinstance(item, OperationPattern) and isinstance(node, OperationNode):
            next_cap = dict(cap)
            if _operation_match(item, node, next_cap, parameter_resolver): walk(pi + 1, ni + 1, next_cap)
        elif isinstance(item, BlockPattern) and isinstance(node, BlockNode) and node.kind == item.kind:
            branch_sets = node.branches if item.branch == "any" else node.branches[:1]
            inner_captures = []
            for branch in branch_sets:
                starts = range(len(branch.children) + 1)
                for inner_start in starts:
                    inner_captures.extend(
                        result_cap for _, result_cap in _match_sequence(
                            item.body, branch.children, inner_start, dict(cap), parameter_resolver
                        )
                    )
                if not item.body.elements:
                    inner_captures.append(dict(cap))
                if inner_captures and item.branch != "all":
                    break
            if inner_captures:
                for inner_cap in inner_captures:
                    walk(pi + 1, ni + 1, inner_cap)

    walk(0, start, dict(captures))
    return results


def _contains_exclusion(pattern: SequencePattern, nodes: Sequence[Any], parameter_resolver=None) -> bool:
    for ex in pattern.exclusions:
        for i in range(len(nodes) + 1):
            if _match_sequence(ex.body, nodes, i, {}, parameter_resolver): return True
    return False


def _excluded(pattern: SequencePattern, nodes: Sequence[Any], parameter_resolver=None) -> bool:
    return _contains_exclusion(pattern, nodes, parameter_resolver)


def _walk_sequences(root: SequenceNode, depth: str):
    yield root.children, 0
    def visit(nodes):
        for node in nodes:
            if isinstance(node, BlockNode):
                if node.kind == "try":
                    for branch in node.branches:
                        yield branch.children, node.depth + 1
                        yield from visit(branch.children)
                else:
                    branch = node.branches[0]
                    yield branch.children, node.depth + 1
                    yield from visit(branch.children)
    yield from visit(root.children)


def find_matches(operations: Sequence[Dict[str, Any]], pattern: SequencePattern,
                 *, expect_matches: Optional[int] = 1, parameter_resolver=None) -> List[MatchSpan]:
    """Find semantic spans in flat IR coordinates.

    Search depth is relative to the script root: 0=root, 1=direct child block,
    etc. `depth=any` searches all levels. Match spans are mapped back to flat
    operation indices and never include a parent block's sibling branches.
    """
    root = build_structure(operations)
    found: List[MatchSpan] = []
    seen = set()
    for nodes, depth in _walk_sequences(root, pattern.depth):
        if pattern.depth != "any" and depth != int(pattern.depth):
            continue
        for start in range(len(nodes) + 1):
            for end, captures in _match_sequence(pattern, nodes, start, {}, parameter_resolver):
                if end <= start: continue
                selected = nodes[start:end]
                first = selected[0]
                last = selected[-1]
                flat_start = first.start if isinstance(first, BlockNode) else first.index
                flat_end = last.end if isinstance(last, BlockNode) else last.index + 1
                key = (flat_start, flat_end, depth)
                if key in seen: continue
                seen.add(key)
                kind = "block" if len(selected) == 1 and isinstance(first, BlockNode) else "sequence"
                found.append(MatchSpan(flat_start, flat_end, depth, kind, dict(captures)))
    found.sort(key=lambda m: (m.start, m.end, m.depth))
    if expect_matches is not None and len(found) != expect_matches:
        raise MatchError("expected %d match(es), found %d" % (expect_matches, len(found)))
    return found


@dataclass
class OperationPatch:
    target_ref: str
    pattern: Optional[SequencePattern]
    action: str
    addon: List[Dict[str, Any]] = field(default_factory=list)
    expect_matches: Optional[int] = 1
    parameter_resolver: Any = None


def _is_or_prefix(operation: Dict[str, Any]) -> bool:
    return "this_or_next" in str(operation.get("opcode", ""))


def _validate_edit_boundary(operations: Sequence[Dict[str, Any]], index: int) -> None:
    """Prevent splitting a this_or_next condition chain."""
    if index > 0 and _is_or_prefix(operations[index - 1]):
        raise StructureError(
            "edit boundary %d splits a this_or_next condition chain" % index
        )


def apply_operation_patch(
    operations: Sequence[Dict[str, Any]],
    patch: OperationPatch,
) -> Tuple[List[Dict[str, Any]], List[MatchSpan]]:
    """Apply a resolved operation patch and revalidate the complete script.

    `append`/`prepend` do not require a pattern. Other actions require one and
    default to exactly one match. Use expect_matches=None only when the caller
    deliberately opts into applying to every match.
    """
    source = list(operations)
    action = patch.action
    if action not in ("before", "after", "replace", "remove", "append", "prepend"):
        raise ValueError("unsupported OperationPatch action %r" % action)
    if action in ("append", "prepend"):
        if patch.pattern is not None:
            raise ValueError("append/prepend do not accept an anchor pattern")
        matches: List[MatchSpan] = []
        boundary = len(source) if action == "append" else 0
        _validate_edit_boundary(source, boundary)
        insert_at = boundary
        result = source[:insert_at] + list(patch.addon) + source[insert_at:]
    else:
        if patch.pattern is None:
            raise ValueError("%s requires an anchor pattern" % action)
        matches = find_matches(source, patch.pattern, expect_matches=patch.expect_matches,
                               parameter_resolver=patch.parameter_resolver)
        ordered = sorted(matches, key=lambda item: (item.start, item.end))
        for left, right in zip(ordered, ordered[1:]):
            if left.end > right.start:
                raise MatchError("occurrence=all produced overlapping match spans")
        result = source
        # Apply from right to left so earlier flat indices remain stable.
        for match in sorted(matches, key=lambda item: item.start, reverse=True):
            if action == "before":
                _validate_edit_boundary(result, match.start)
                result = result[:match.start] + list(patch.addon) + result[match.start:]
            elif action == "after":
                _validate_edit_boundary(result, match.end)
                result = result[:match.end] + list(patch.addon) + result[match.end:]
            elif action == "replace":
                _validate_edit_boundary(result, match.start)
                _validate_edit_boundary(result, match.end)
                result = result[:match.start] + list(patch.addon) + result[match.end:]
            elif action == "remove":
                _validate_edit_boundary(result, match.start)
                _validate_edit_boundary(result, match.end)
                result = result[:match.start] + result[match.end:]
    # source_order is a derived sequence coordinate, not stable identity.
    for index, operation in enumerate(result):
        operation = dict(operation)
        operation["source_order"] = index
        result[index] = operation
    build_structure(result)
    return result, matches


def parse_operation_patch_source(source: str, codec, *, record_index: Optional[int] = None) -> OperationPatch:
    """Parse one `from native.scripts.<id> modify:` OperationPatch block.

    Canonical operation operands are delegated to the existing module_ir
    Operation parser and OperandCodec; this module does not create a parallel
    operation encoding. The first version supports one action and one addon
    sequence per patch declaration.
    """
    import sys
    from pathlib import Path
    project_root = Path(__file__).resolve().parents[3]
    ir_src = str(project_root / "ir" / "src")
    if ir_src not in sys.path:
        sys.path.insert(0, ir_src)
    from module_ir.operations import parse_operation

    lines = []
    for number, raw in enumerate(source.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if "\t" in raw[:indent]:
            raise PatternError("line %d: tabs are not valid indentation" % number)
        lines.append((indent, stripped, number))
    if not lines:
        raise PatternError("empty OperationPatch source")
    header_indent, header, header_line = lines[0]
    match = re.fullmatch(r"from\s+(native|mod:[A-Za-z_]\w*)\.scripts\.([A-Za-z_]\w*)\s+modify:", header)
    if not match:
        raise PatternError("line %d: expected `from native.scripts.<id> modify:`" % header_line)
    domain, script_name = match.groups()
    target_ref = "%s.scripts.%s" % (domain, script_name)

    action = None
    pattern_lines: List[str] = []
    addon_lines: List[Tuple[int, str, int]] = []
    expect_matches: Optional[int] = 1
    section = None
    section_indent = None
    for indent, text, number in lines[1:]:
        if indent == header_indent + 4 and text.endswith(":"):
            key = text[:-1]
            if key == "addon":
                if action is None:
                    raise PatternError("line %d: addon: must follow an action section" % number)
                if section == "addon":
                    raise PatternError("line %d: duplicate addon section" % number)
                section = "addon"
                section_indent = indent
                continue
            if key in ("after", "before", "replace", "remove", "append", "prepend"):
                if action is not None:
                    raise PatternError("line %d: one patch declaration may contain only one action" % number)
                action = key
                section = key
                section_indent = indent
                continue
            raise PatternError("line %d: unsupported OperationPatch section %r" % (number, key))
        if section is None:
            if indent == header_indent + 4:
                option = re.fullmatch(r"expect_matches\s*=\s*(\d+|all)", text)
                if option:
                    expect_matches = None if option.group(1) == "all" else int(option.group(1))
                    continue
            raise PatternError("line %d: expected an action section" % number)
        if indent <= section_indent:
            raise PatternError("line %d: action body must be indented" % number)
        if section in ("after", "before", "replace", "remove"):
            pattern_lines.append(" " * (indent - section_indent - 4) + text)
        elif section in ("addon", "append", "prepend"):
            addon_lines.append((indent, text, number))

    if action is None:
        raise PatternError("OperationPatch has no action section")
    pattern = None
    if action in ("after", "before", "replace", "remove"):
        if action == "remove" and not pattern_lines:
            raise PatternError("remove: requires an anchor pattern")
        if not pattern_lines:
            raise PatternError("%s: requires an anchor pattern" % action)
        pattern = parse_pattern("after:\n" + "\n".join("    " + line for line in pattern_lines))
    if action in ("append", "prepend") and pattern_lines:
        raise PatternError("append/prepend cannot contain a match pattern")

    addon = []
    for order, (indent, text, number) in enumerate(addon_lines):
        if text in ("...", "without:", "where:", "try:", "loop:") or text.endswith(":"):
            raise PatternError("line %d: addon must contain concrete operations, not match directives" % number)
        parts = _split_commas(text)
        tokens = [parts[0]]
        for raw_operand in parts[1:]:
            parsed_operand = _parse_value(raw_operand)
            if isinstance(parsed_operand, OperandToken):
                tokens.append(parsed_operand.text)
            else:
                tokens.append(str(parsed_operand))
        try:
            operation = parse_operation(
                tokens, codec, module="scripts", record=record_index,
                record_name=script_name, block=0, order=order,
            )
        except Exception as exc:
            raise PatternError("line %d: invalid addon operation: %s" % (number, exc)) from exc
        addon.append(operation)

    if action not in ("remove",) and not addon:
        raise PatternError("%s: requires at least one addon operation" % action)
    return OperationPatch(
        target_ref=target_ref, pattern=pattern, action=action,
        addon=addon, expect_matches=expect_matches,
        parameter_resolver=lambda token, index: codec.encode(
            token, module="scripts", record=record_index,
            record_name=script_name, block=0,
        ),
    )
