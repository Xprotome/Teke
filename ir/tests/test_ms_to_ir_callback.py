import json
from pathlib import Path

from ir_v1 import ms_to_ir


def _configure_run(tmp_path, monkeypatch, document):
    schema_dir = tmp_path / "schemas"
    schema_dir.mkdir()
    (schema_dir / "module_registry.json").write_text(
        json.dumps({"modules": [{"module_id": "test_module"}]}),
        encoding="utf-8",
    )
    (schema_dir / "test_module.schema.json").write_text(
        json.dumps({
            "type": "object",
            "required": ["module_id", "records"],
            "properties": {
                "module_id": {"const": "test_module"},
                "records": {"type": "array"},
            },
            "additionalProperties": False,
        }),
        encoding="utf-8",
    )
    output_dir = tmp_path / "output"
    monkeypatch.setattr(ms_to_ir, "SCHEMA_DIR", schema_dir)
    monkeypatch.setattr(ms_to_ir, "OUT_DIR", output_dir)
    monkeypatch.setattr(ms_to_ir, "build_document", lambda _entry: document)
    return output_dir


def test_run_calls_document_callback_after_schema_validation(tmp_path, monkeypatch):
    document = {"module_id": "test_module", "records": [{"opcode": "foo"}]}
    output_dir = _configure_run(tmp_path, monkeypatch, document)
    received = []

    report = ms_to_ir.run(on_document=received.append)

    assert received == [document]
    assert report["summary"]["schema_validated"] == 1
    assert json.loads((output_dir / "test_module.ir.json").read_text(encoding="utf-8")) == document


def test_run_does_not_call_document_callback_for_schema_invalid_document(tmp_path, monkeypatch):
    document = {"module_id": "test_module", "records": [], "unexpected": True}
    _configure_run(tmp_path, monkeypatch, document)
    received = []

    report = ms_to_ir.run(on_document=received.append)

    assert received == []
    assert report["summary"]["schema_validated"] == 0
    assert report["summary"]["failed"] == 1
