from tirb.v02 import _build_alias_to_code, rebuild_source_alias


def _script_record(opcode):
    return {
        "identity": {"namespace": "scripts", "name": "script_test"},
        "semantic": {
            "payload": {
                "body": {
                    "operations": [
                        {"opcode": opcode, "parameters": [42], "source_order": 0}
                    ]
                }
            }
        },
        "preservation": {},
    }


def test_alias_reverse_index_preserves_opct_first_match_order():
    opct = {
        7: [("foo", "foo_t"), ("bar", "bar_t")],
        9: [("foo", "other_foo_t")],
    }
    assert _build_alias_to_code(opct) == {"foo": 7, "bar": 7}


def test_rebuild_source_alias_uses_reverse_index_and_preserves_opcode_flags():
    opct = {7: [("foo", "foo_t")], 9: [("foo", "duplicate_t")]}
    alias_to_code = _build_alias_to_code(opct)
    record = _script_record("neg|foo")

    restored = rebuild_source_alias(record, 1, [bytes([1])], opct, alias_to_code)

    source = restored["preservation"]["source_record"]
    raw_op = source["items"][1]["items"][0]
    assert raw_op == {"$container": "tuple", "items": [0x80000007, 42]}
