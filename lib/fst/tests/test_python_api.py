from __future__ import annotations
import json
import tempfile
from pathlib import Path
import fst_api

root = Path(__file__).resolve().parent
assert fst_api.check(root / "sample.fst").startswith("OK:")
data = json.loads(fst_api.json_text(root / "sample.fst", pretty=True))
assert data["fixed"] == 2500 and data["repeat"] == ["one", "two"]
dumped = fst_api.dump(root / "sample.fst")
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "roundtrip.fst"
    out.write_text(dumped, encoding="utf-8")
    assert fst_api.check(out).startswith("OK:")
    target = Path(td) / "converted.fst"
    assert fst_api.from_json(root / "sample.json", target).startswith("OK:")
    converted = json.loads(fst_api.json_text(target, pretty=True))
    assert converted["nil"] is None
print("FST Python ABI tests: PASS")
