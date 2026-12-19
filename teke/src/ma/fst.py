# -*- coding: utf-8 -*-
"""MA architecture FST (format 3).

A single ``module_architecture.fst`` file is the source of truth for the MA
tree: module order, global record order, file paths, and shared definition
files.

Record syntax supports a compact one-line form and a grouped file form::

    fst 3
    layout warband_native

    definitions:
        troops	face_keys	troops/face_keys.teke
        sounds	sound_samples	sounds/sound_samples.teke

    module dialogs
        dialogs/misc.teke
            dlga_ramun_talk:ramun_leave
            dlga_ramun_leave:close_window
        dialogs/start.teke	dlga_start:close_window.3
        dialogs/party_tpl.teke
            dlga_start:manhunter_talk_b
            dlga_manhunter_talk_b:manhunter_talk_b1

Consecutive records assigned to the same file are written as a file header
followed by indented record ids; a single record may stay on the file line.
The optional occurrence field is the 1-based occurrence of the record id
inside that file (needed for duplicate ids).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

FORMAT = 3


class MaFstError(ValueError):
    pass


def _fail(line: int, message: str) -> MaFstError:
    return MaFstError("FST line %d: %s" % (line, message))


def _indent(raw: str) -> int:
    return len(raw) - len(raw.lstrip(" \t"))


def _record(path: str, identifier: str, occurrence: int) -> Dict[str, Any]:
    if not path or not identifier:
        raise MaFstError("empty path or record id")
    if occurrence < 1:
        raise MaFstError("occurrence must be >= 1")
    return {"path": path, "id": identifier, "occurrence": occurrence}


def _record_from_text(text: str, line: int) -> Dict[str, Any]:
    parts = text.split("\t")
    if len(parts) not in (2, 3):
        raise _fail(line, "record needs `<path>\\t<id>\\t[occurrence]`")
    occurrence = int(parts[2]) if len(parts) == 3 else 1
    return _record(parts[0].strip(), parts[1].strip(), occurrence)


def read(path: Path) -> Dict[str, Any]:
    lines = path.read_text(encoding="utf-8").splitlines()
    header = None
    layout = ""
    definitions: List[Dict[str, str]] = []
    modules: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    section = None
    current_file: Optional[str] = None
    current_file_indent = 0
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        if header is None:
            if text != "fst %d" % FORMAT:
                raise _fail(number, "expected `fst %d`" % FORMAT)
            header = text
            continue
        if text.startswith("layout "):
            layout = text[len("layout "):].strip()
            continue
        if text == "definitions:":
            section = "definitions"
            current = None
            current_file = None
            continue
        if text.startswith("module "):
            section = "module"
            current = {"module": text[len("module "):].strip(), "records": []}
            modules.append(current)
            current_file = None
            continue
        if section == "definitions":
            parts = text.split("\t")
            if len(parts) != 3:
                raise _fail(number, "definition needs `<module>\\t<kind>\\t<path>`")
            definitions.append({"module": parts[0], "kind": parts[1], "path": parts[2]})
            continue
        if section != "module" or current is None:
            raise _fail(number, "unexpected line %r" % text)

        indent = _indent(raw)
        tab_indented_record = (
            raw.startswith("\t")
            and not text.split("\t", 1)[0].endswith(".teke")
            and "/" not in text.split("\t", 1)[0]
        )
        if current_file is not None and (indent > current_file_indent or tab_indented_record):
            parts = text.split("\t")
            identifier = parts[0].strip()
            occurrence = int(parts[1]) if len(parts) > 1 else 1
            current["records"].append(_record(current_file, identifier, occurrence))
            continue
        if "\t" in text:
            record = _record_from_text(text, number)
            record["path"] = record["path"].strip()
            current["records"].append(record)
            current_file = None
            continue

        # A path-only file header.  Its records are the following lines that
        # are indented deeper than this header.
        current_file = text
        current_file_indent = indent
    if header is None:
        raise _fail(1, "empty FST")
    if not modules:
        raise _fail(1, "FST has no modules")
    return {"format": FORMAT, "layout": layout, "definitions": definitions, "modules": modules}


def write(path: Path, document: Mapping[str, Any]) -> None:
    lines = ["fst %d" % FORMAT, "layout " + str(document.get("layout") or "warband_native"), ""]
    definitions = document.get("definitions") or []
    if definitions:
        lines.append("definitions:")
        for entry in definitions:
            lines.append("    %s\t%s\t%s" % (entry["module"], entry["kind"], entry["path"]))
        lines.append("")
    for module in document.get("modules") or []:
        lines.append("module " + module["module"])
        records = list(module.get("records") or [])
        index = 0
        while index < len(records):
            route = records[index]
            end = index + 1
            while end < len(records) and records[end]["path"] == route["path"]:
                end += 1
            run = records[index:end]
            if len(run) == 1:
                occurrence = int(route.get("occurrence") or 1)
                suffix = "" if occurrence == 1 else "\t%d" % occurrence
                lines.append("    %s\t%s%s" % (route["path"], route["id"], suffix))
            else:
                lines.append("    " + route["path"])
                for record in run:
                    occurrence = int(record.get("occurrence") or 1)
                    suffix = "" if occurrence == 1 else "\t%d" % occurrence
                    lines.append("        %s%s" % (record["id"], suffix))
            index = end
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def module_records(document: Mapping[str, Any], module: str) -> List[Dict[str, Any]]:
    for entry in document.get("modules") or []:
        if entry["module"] == module:
            return entry["records"]
    return []


def definition_path(document: Mapping[str, Any], module: str, kind: str) -> Optional[str]:
    for entry in document.get("definitions") or []:
        if entry["module"] == module and entry["kind"] == kind:
            return entry["path"]
    return None
