from __future__ import annotations
import json
import tempfile
from pathlib import Path
import fst_api

# --- UTF-8 subprocess patch ---
import subprocess as _utf8_sp_mod
_utf8_orig_run = _utf8_sp_mod.run
def _utf8_run(*a, **kw):
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return _utf8_orig_run(*a, **kw)
_utf8_sp_mod.run = _utf8_run
# --- end ---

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
