from __future__ import annotations
import json, subprocess, sys, tempfile
from pathlib import Path

# --- UTF-8 subprocess patch ---
import subprocess as _utf8_sp_mod
_utf8_orig_run = _utf8_sp_mod.run
def _utf8_run(*a, **kw):
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return _utf8_orig_run(*a, **kw)
_utf8_sp_mod.run = _utf8_run
# --- end ---

exe = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parent

def run(*args, ok=True):
    p = subprocess.run([str(exe), *map(str, args)], text=True, capture_output=True)
    if ok and p.returncode != 0:
        raise AssertionError(f"command failed: {args}\n{p.stdout}\n{p.stderr}")
    if not ok and p.returncode == 0:
        raise AssertionError(f"command unexpectedly succeeded: {args}")
    return p

sample = root / "sample.fst"
assert run("check", sample).stdout.startswith("OK:")
data = json.loads(run("json", sample, "--pretty").stdout)
assert data["count"] == 42 and data["flag"] is True
assert data["fixed"] == 2500 and data["repeat"] == ["one", "two"]
assert len(data["items"]["item"]) == 2
assert data["alpha"]["id"] == "alpha"

with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    dumped = td / "dump.fst"
    dumped.write_text(run("dump", sample).stdout, encoding="utf-8")
    run("check", dumped)
    out = td / "nested" / "dir" / "from-json.fst"
    source = root / "sample.json"
    run("from-json", source, out)
    converted = json.loads(run("json", out, "--pretty").stdout)
    assert converted["nil"] is None and len(converted["item"]) == 2 and converted["unicode"] == "中文"

    include = root / "include" / "main.fst"
    inc_data = json.loads(run("json", include, "--pretty").stdout)
    assert inc_data["settings"]["mode"] == "world"
    assert inc_data["settings"]["keep"] is True
    assert [x["id"] for x in inc_data["item"]] == ["base", "local"]

    bad = td / "bad.fst"
    bad.write_text("FST/1.1.2\na:\n    x=1\n  y=2\n", encoding="utf-8")
    run("check", bad, ok=False)

log = root / "console-log.fst"
# Legacy console_event-without-colon is deliberately not valid FST syntax.
run("check", log, ok=False)
print("FST C tests: PASS")

with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    variables = td / "variables.fst"
    variables.write_text("FST/1.1.2\n!var from_file=lower\nvalue=${from_cli}\n", encoding="utf-8")
    override = json.loads(run("json", variables, "--var", "from_cli=upper", "--pretty").stdout)
    assert override["value"] == "upper"
    edge = td / "edge.fst"
    edge.write_text("""FST/1.1.2
!indent=4
empty: []
negative=-2.5f
float=1.5d
url=https://example.test/a//b
inline: child: value=3
'key with space'=quoted
""", encoding="utf-8")
    edge_json = json.loads(run("json", edge, "--pretty").stdout)
    assert edge_json["empty"] == []
    assert edge_json["negative"] == -2500
    assert edge_json["float"] == 1.5
    assert edge_json["url"] == "https://example.test/a//b"
    assert edge_json["inline"]["child"]["value"] == 3
    assert edge_json["key with space"] == "quoted"
    edge_dump = td / "edge-dump.fst"
    edge_dump.write_text(run("dump", edge).stdout, encoding="utf-8")
    assert json.loads(run("json", edge_dump).stdout)["empty"] == []

    too_precise = td / "too-precise.fst"
    too_precise.write_text("FST/1.1.2\nvalue=1.2345f\n", encoding="utf-8")
    run("check", too_precise, ok=False)
