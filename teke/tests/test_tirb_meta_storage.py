import base64
from tirb.v02 import (
    _meta_to_storage, _meta_from_storage,
    build_source_line_aliases, hydrate_source_line_aliases,
)


def test_source_bytes_base64_is_stored_as_bytes_and_restored_exactly():
    raw = b"module_troops = [\\r\\n  (trp_player, 1),\\r\\n]\\r\\n\x00"
    encoded = base64.b64encode(raw).decode("ascii")
    original = {
        "preservation": {
            "source_bytes_base64": encoded,
            "source_bytes_length": len(raw),
        }
    }
    stored = _meta_to_storage(original)
    assert stored["preservation"]["source_bytes_base64"] == raw
    assert isinstance(stored["preservation"]["source_bytes_base64"], bytes)
    restored = _meta_from_storage(stored)
    assert restored == original
    assert type(restored["preservation"]["source_bytes_base64"]) is str


def test_noncanonical_base64_is_left_unchanged():
    original = {"source_bytes_base64": "not-base64!"}
    assert _meta_to_storage(original) == original


def test_source_record_line_alias_reconstructs_exact_record_text():
    source = b"header\r\nmodule_a -1\r\n  10 20\r\nmodule_b -1\r\n"
    encoded = base64.b64encode(source).decode("ascii")
    doc = {
        "preservation": {"source_bytes_base64": encoded, "source_encoding": "utf-8"},
        "records": [
            {"preservation": {"source_line": 2, "source_record": "module_a -1\n  10 20"}},
            {"preservation": {"source_line": 4, "source_record": "module_b -1"}},
        ],
    }
    aliases = build_source_line_aliases(doc)
    assert aliases == {0, 1}
    decoded_records = [
        {"preservation": {"source_line": 2, "source_record": {"$tirb_source_line_ref": True}}},
        {"preservation": {"source_line": 4, "source_record": {"$tirb_source_line_ref": True}}},
    ]
    hydrate_source_line_aliases(doc, decoded_records)
    assert decoded_records[0]["preservation"]["source_record"] == "module_a -1\n  10 20"
    assert decoded_records[1]["preservation"]["source_record"] == "module_b -1"
