import json
from pathlib import Path

import pytest

from modpatch.operations import (
    MatchError, PatternError, StructureError, build_structure,
    flatten_structure, find_matches, parse_pattern,
)


def op(code, *params, order=0):
    return {"opcode": code, "parameters": list(params), "source_order": order}


def test_flat_structure_roundtrip_and_nested_try_branches():
    operations = [
        op("assign", 1, 2, order=0),
        op("try_begin", order=1),
        op("assign", 3, 42, order=2),
        op("try_begin", order=3),
        op("call_script", 99, order=4),
        op("end_try", order=5),
        op("else_try_begin", order=6),
        op("assign", 4, 43, order=7),
        op("end_try", order=8),
        op("call_script", 100, order=9),
    ]
    tree = build_structure(operations)
    assert flatten_structure(tree) == operations
    assert tree.children[1].kind == "try"
    assert len(tree.children[1].branches) == 2


def test_sequence_ellipsis_is_same_level_and_non_greedy():
    operations = [op("assign", 1, 42), op("nop"), op("call_script", 7), op("assign", 2, 42)]
    pattern = parse_pattern("""after:
    assign, 1, 42
    ...
    call_script, 7
""")
    matches = find_matches(operations, pattern, expect_matches=1)
    assert (matches[0].start, matches[0].end) == (0, 3)


def test_nested_try_match_does_not_cross_branch_boundary():
    operations = [
        op("try_begin", order=0),
        op("assign", 1, 42, order=1),
        op("else_try_begin", order=2),
        op("call_script", 7, order=3),
        op("end_try", order=4),
    ]
    pattern = parse_pattern("""after:
    try:
        assign, 1, 42
        ...
        call_script, 7
""")
    with pytest.raises(MatchError):
        find_matches(operations, pattern, expect_matches=1)
    # Explicit nested matching of the other branch succeeds.
    pattern2 = parse_pattern("""after:
    try:
        call_script, 7
""")
    found = find_matches(operations, pattern2, expect_matches=1)
    assert (found[0].start, found[0].end) == (0, 5)  # the matched try block is the anchor


def test_without_excludes_candidate_region():
    operations = [op("assign", 1, 42), op("call_script", 7), op("nop")]
    pattern = parse_pattern("""after:
    assign, 1, 42
    ...
    call_script, 7
    without:
        nop
""")
    operations.insert(1, op("nop"))
    with pytest.raises(MatchError):
        find_matches(operations, pattern, expect_matches=1)


def test_depth_and_where_filters():
    operations = [
        op("try_begin", order=0), op("assign", 1, 42, order=1),
        op("call_script", 7, order=2), op("end_try", order=3),
    ]
    root_pattern = parse_pattern("""after:
    depth = 0
    try:
        assign, 1, 42
""")
    assert find_matches(operations, root_pattern, expect_matches=1)[0].depth == 0
    nested_pattern = parse_pattern("""after:
    depth = 1
    assign, 1, 42
    where:
        opcode == assign
        parameter[1] == 42
""")
    assert find_matches(operations, nested_pattern, expect_matches=1)[0].depth == 1


def test_malformed_control_flow_is_rejected():
    with pytest.raises(StructureError):
        build_structure([op("try_begin"), op("assign", 1, 2)])
    with pytest.raises(StructureError):
        build_structure([op("end_try")])


def test_invalid_pattern_is_rejected():
    with pytest.raises(PatternError):
        parse_pattern("""after:
    block(type=try, contains=[assign])
""")


def test_all_native_scripts_structure_roundtrip():
    project = Path(__file__).resolve().parents[2]
    ir_path = project / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat" / "scripts.ir.json"
    if not ir_path.exists():
        pytest.skip("Native TXT-origin scripts IR is not present in this checkout")
    data = json.loads(ir_path.read_text(encoding="utf-8"))
    total = 0
    for record in data["records"]:
        operations = record["semantic"]["payload"]["operations"]
        tree = build_structure(operations)
        assert flatten_structure(tree) == operations
        total += len(operations)
    assert len(data["records"]) == 610
    assert total == 36740


def test_operation_patch_before_after_replace_remove_and_reindex():
    from modpatch.operations import OperationPatch, apply_operation_patch

    base = [op("assign", 1, 42, order=0), op("call_script", 7, order=1)]
    anchor = parse_pattern("assign, 1, 42")
    addon = [op("val_add", 1, 3)]

    after, matches = apply_operation_patch(base, OperationPatch("native.scripts.x", anchor, "after", addon))
    assert [x["opcode"] for x in after] == ["assign", "val_add", "call_script"]
    assert [x["source_order"] for x in after] == [0, 1, 2]
    assert len(matches) == 1

    before, _ = apply_operation_patch(base, OperationPatch("native.scripts.x", anchor, "before", addon))
    assert [x["opcode"] for x in before] == ["val_add", "assign", "call_script"]

    replaced, _ = apply_operation_patch(base, OperationPatch("native.scripts.x", anchor, "replace", addon))
    assert [x["opcode"] for x in replaced] == ["val_add", "call_script"]

    removed, _ = apply_operation_patch(base, OperationPatch("native.scripts.x", anchor, "remove"))
    assert [x["opcode"] for x in removed] == ["call_script"]


def test_operation_patch_append_prepend_and_control_flow_validation():
    from modpatch.operations import OperationPatch, apply_operation_patch

    base = [op("assign", 1, 42)]
    addon = [op("call_script", 7)]
    appended, _ = apply_operation_patch(base, OperationPatch("native.scripts.x", None, "append", addon))
    prepended, _ = apply_operation_patch(base, OperationPatch("native.scripts.x", None, "prepend", addon))
    assert [x["opcode"] for x in appended] == ["assign", "call_script"]
    assert [x["opcode"] for x in prepended] == ["call_script", "assign"]

    with pytest.raises(StructureError):
        apply_operation_patch(base, OperationPatch("native.scripts.x", None, "append", [op("try_begin")]))


def test_operation_patch_cannot_split_this_or_next_chain():
    from modpatch.operations import OperationPatch, apply_operation_patch

    base = [op("this_or_next|eq", 1, 2), op("is_between", 1, 0, 3), op("call_script", 7)]
    anchor = parse_pattern("this_or_next|eq, 1, 2")
    with pytest.raises(StructureError, match="this_or_next"):
        apply_operation_patch(base, OperationPatch("native.scripts.x", anchor, "after", [op("nop")]))


def test_symbolic_operands_use_explicit_resolver():
    from modpatch.operations import PatternError

    operations = [op("assign", 123456, 42)]
    pattern = parse_pattern("assign, reg1, 42")
    with pytest.raises(PatternError, match="requires an operand resolver"):
        find_matches(operations, pattern, expect_matches=1)
    found = find_matches(
        operations, pattern, expect_matches=1,
        parameter_resolver=lambda token, index: {"reg1": 123456}[token],
    )
    assert (found[0].start, found[0].end) == (0, 1)


def test_wildcard_capture_is_consistent_within_a_pattern():
    operations = [op("assign", 123, 42), op("val_add", 123, 1)]
    pattern = parse_pattern("""after:
    assign, $REGISTER, 42
    ...
    val_add, $REGISTER, 1
""")
    found = find_matches(operations, pattern, expect_matches=1)
    assert found[0].captures["REGISTER"] == 123


def test_parse_complete_operation_patch_using_existing_operation_parser():
    from modpatch.operations import parse_operation_patch_source

    class Codec:
        def encode(self, token, **kwargs):
            table = {"reg1": 123456, "script_example": 987654}
            if token in table:
                return table[token]
            try:
                return int(token)
            except ValueError:
                raise ValueError("unknown test operand %s" % token)

    source = '''from native.scripts.script_game_start modify:
    after:
        try:
            ...
            assign, reg1, 42
    addon:
        assign, reg1, 43
        call_script, "script_example"
'''
    patch = parse_operation_patch_source(source, Codec(), record_index=0)
    assert patch.target_ref == "native.scripts.script_game_start"
    assert patch.action == "after"
    assert patch.addon[0]["opcode"] == "assign"
    assert patch.addon[0]["parameters"] == [123456, 43]
    assert patch.addon[1]["parameters"] == [987654]


def test_native_game_start_patch_roundtrip_with_real_operand_codec():
    import sys
    project = Path(__file__).resolve().parents[2]
    ir_src = str(project / "ir" / "src")
    if ir_src not in sys.path:
        sys.path.insert(0, ir_src)
    from ir_v1.operands import OperandCodec
    from modpatch.operations import parse_operation_patch_source, apply_operation_patch

    ir_path = project / "ir" / "build" / "txt_to_ir_v1_all" / "json_compat" / "scripts.ir.json"
    data = json.loads(ir_path.read_text(encoding="utf-8"))
    record_index = next(i for i, r in enumerate(data["records"]) if r["identity"]["name"] == "game_start")
    record = data["records"][record_index]
    operations = record["semantic"]["payload"]["operations"]
    codec = OperandCodec(project / "ir" / "build" / "txt_to_ir_v1_all")
    source = '''from native.scripts.game_start modify:
    after:
        call_script, script_update_party_creation_random_limits
    addon:
        assign, reg1, 1
'''
    patch = parse_operation_patch_source(source, codec, record_index=record_index)
    result, matches = apply_operation_patch(operations, patch)
    assert len(matches) == 1
    assert len(result) == len(operations) + 1
    assert result[matches[0].end]["opcode"] == "assign"
    assert result[matches[0].end]["parameters"] == [codec.encode("reg1", module="scripts", record=record_index, record_name="game_start"), 1]
    assert [op["source_order"] for op in result] == list(range(len(result)))
    assert flatten_structure(build_structure(result)) == result
