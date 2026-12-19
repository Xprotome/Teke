from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib" / "fst"))

from report import write_report  # noqa: E402


def test_report_envelope_and_event_array(tmp_path):
    path = write_report(
        tmp_path / "run_report.fst",
        "ir.build-txt",
        "success",
        duration_ms=120,
        input={"source": "https://example.invalid/native"},
        summary={"modules_total": 2, "modules_success": 2},
        details={"modules": [{"module": "scripts", "records": 3}, {"module": "items", "records": 4}]},
        items=[{"level": "info", "code": "module_built", "message": "built"}],
    )
    text = path.read_text(encoding="utf-8")
    assert text.startswith("FST/1.1.2\n")
    assert "schema=teke.report.v1" in text
    assert "source=https://example.invalid/native" in text
    assert "entry_000001:" in text and "entry_000002:" in text
    assert "item:\n" in text and "code=module_built" in text


def test_empty_scalar_list_is_explicit(tmp_path):
    path = write_report(tmp_path / "empty.fst", "test", "success", details={"warnings": []})
    assert "warnings: []" in path.read_text(encoding="utf-8")
