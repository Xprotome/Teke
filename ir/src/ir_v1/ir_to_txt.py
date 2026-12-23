# -*- coding: utf-8 -*-
"""Canonical IR v1 -> Native TXT semantic compiler.

Module writers consume Canonical IR semantic fields and explicit target format
rules. Preservation snapshots are never used as output material.
"""
from __future__ import annotations
import base64
import gzip
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

IR_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[2]
IR_ROOT = ROOT / "ir" if (ROOT / "ir" / "schemas" / "v1" / "module_registry.json").is_file() else ROOT
REGISTRY_PATH = IR_ROOT / "schemas" / "v1" / "module_registry.json"

class IRCompileError(ValueError):
    pass


@lru_cache(maxsize=64)
def _schema_validator(module_id):
    """Compile each Draft 2020-12 module schema once per process."""
    import fastjsonschema
    schema_path = IR_ROOT / "schemas" / "v1" / (str(module_id) + ".schema.json")
    if not schema_path.is_file():
        raise IRCompileError("unknown module_id or missing schema: %s" % module_id)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return fastjsonschema.compile(schema)


# Target serialization is defined by the compiler, not copied from source TXT.
# These profiles are explicit backend rules and are shared by TXT-origin and
# MS-origin Canonical IR documents.
TARGET_FORMAT = {
    "encoding": "cp1252",
    "newline": "\r\n",
    "final_newline": True,
    "headers": {
        "strings": "stringsfile version 1",
        "quests": "questsfile version 1",
        "info_pages": "infopagesfile version 1",
        "meshes": None,
        "postfx_params": "postfx_paramsfile version 1",
        "party_templates": "partytemplatesfile version 1",
        "factions": "factionsfile version 1",
        "map_icons": "map_icons_file version 1",
        "simple_triggers": "simple_triggers_file version 1",
        "triggers": "triggersfile version 1",
        "sounds": "soundsfile version 3",
        "particle_systems": "particle_systemsfile version 1",
        "skins": "skins_file version 1",
        "scenes": "scenesfile version 1",
        "scene_props": "scene_propsfile version 1",
        "presentations": "presentationsfile version 1",
        "scripts": "scriptsfile version 1",
        "dialogs": "dialogsfile version 2",
        "items": "itemsfile version 3",
        "troops": "troopsfile version 2",
        "game_menus": "menusfile version 1",
        "mission_templates": "missionsfile version 1",
        "parties": "partiesfile version 1",
    },
}


def _encode_lines(lines):
    text = TARGET_FORMAT["newline"].join(lines)
    if TARGET_FORMAT["final_newline"]:
        text += TARGET_FORMAT["newline"]
    try:
        return text.encode(TARGET_FORMAT["encoding"])
    except UnicodeEncodeError as exc:
        raise IRCompileError("compiled TXT cannot be encoded as CP1252") from exc


def _counted_document(module_id, rows):
    header = TARGET_FORMAT["headers"].get(module_id)
    lines = ([header] if header else []) + [str(len(rows))] + rows
    return _encode_lines(lines)


def _format_float(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IRCompileError("%s must be numeric" % field)
    return "%.6f" % value


def _single_token(value, field, module_id, record_index):
    if not isinstance(value, str) or not value or re.search(r"\s", value):
        raise IRCompileError("%s record %d: %s must be a non-empty single TXT token" % (module_id, record_index, field))
    return value


def _write_skills(document):
    """Serialize skills from Canonical IR semantic fields only."""
    rows = []
    for index, record in enumerate(document["records"]):
        identity = record.get("identity") or {}
        payload = (record.get("semantic") or {}).get("payload") or {}
        if identity.get("namespace") != "skills" or identity.get("domain") != "native":
            raise IRCompileError("skills record %d: invalid ResourceRef domain/namespace" % index)
        if identity.get("build_index") != index:
            raise IRCompileError("skills record %d: build_index must match record order" % index)
        name = _single_token(identity.get("name"), "identity.name", "skills", index)
        display = _single_token(payload.get("display_name_encoded"), "display_name_encoded", "skills", index)
        description = _single_token(payload.get("description_encoded"), "description_encoded", "skills", index)
        attribute, max_level = payload.get("attribute_code"), payload.get("max_level")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (attribute, max_level)):
            raise IRCompileError("skills record %d: attribute_code/max_level must be integers" % index)
        rows.append("%s %s %d %d %s" % (name, display, attribute, max_level, description))
    return _counted_document("skills", rows)


def _assemble_counted_rows(document, rows, *, header_lines=0):
    # Kept as a small compatibility helper; header material is compiler-owned.
    return _counted_document(document["module_id"], rows)


def _record_payload(record, module_id, index):
    identity = record.get("identity") or {}
    semantic = record.get("semantic") or {}
    payload = semantic.get("payload") or {}
    if identity.get("domain") != "native" or identity.get("namespace") != module_id:
        raise IRCompileError("%s record %d: invalid ResourceRef domain/namespace" % (module_id, index))
    if identity.get("build_index") != index:
        raise IRCompileError("%s record %d: build_index must match record order" % (module_id, index))
    name = _single_token(identity.get("name"), "identity.name", module_id, index)
    return name, payload


def _write_strings(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "strings", i)
        value = payload.get("text_encoded")
        if not isinstance(value, str) or "\n" in value or "\r" in value:
            raise IRCompileError("strings record %d: text_encoded must be a single-line string" % i)
        rows.append(name + " " + value)
    return _assemble_counted_rows(document, rows, header_lines=1)


def _write_quests(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "quests", i)
        display = _single_token(payload.get("display_name_encoded"), "display_name_encoded", "quests", i)
        flags = payload.get("flags")
        desc = payload.get("description_encoded")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("quests record %d: flags must be integer" % i)
        if not isinstance(desc, str) or not desc or "\n" in desc or "\r" in desc:
            raise IRCompileError("quests record %d: description_encoded must be a non-empty single-line string" % i)
        rows.append("%s %s %d %s" % (name, display, flags, desc))
    return _assemble_counted_rows(document, rows, header_lines=1)


def _write_info_pages(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "info_pages", i)
        title = _single_token(payload.get("title_encoded"), "title_encoded", "info_pages", i)
        body = payload.get("text_encoded")
        if not isinstance(body, str) or not body or "\n" in body or "\r" in body:
            raise IRCompileError("info_pages record %d: text_encoded must be a non-empty single-line string" % i)
        rows.append(name + " " + title + " " + body)
    return _assemble_counted_rows(document, rows, header_lines=1)


def _write_tracks(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "tracks", i)
        filename = _single_token(payload.get("filename"), "filename", "tracks", i)
        if filename != name:
            raise IRCompileError("tracks record %d: identity.name and filename disagree" % i)
        flags = payload.get("flags")
        compiled = payload.get("compiled_flags")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, compiled)):
            raise IRCompileError("tracks record %d: flags must be integers" % i)
        rows.append("%s %d %d" % (filename, flags, compiled))
    return _assemble_counted_rows(document, rows, header_lines=0)



def _write_meshes(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "meshes", i)
        flags = payload.get("flags")
        values = payload.get("transform_values")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("meshes record %d: flags must be integer" % i)
        if not isinstance(values, list) or len(values) != 9:
            raise IRCompileError("meshes record %d: transform_values must contain 9 numbers" % i)
        resource = _single_token(payload.get("resource_name"), "resource_name", "meshes", i)
        nums = [_format_float(v, "meshes.transform_values") for v in values]
        rows.append("%s %d %s %s" % (name, flags, resource, " ".join(nums)))
    return _counted_document("meshes", rows)


def _write_postfx_params(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "postfx_params", i)
        flags, operator = payload.get("flags"), payload.get("tonemap_operator")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, operator)):
            raise IRCompileError("postfx_params record %d: flags/operator must be integers" % i)
        groups = payload.get("parameter_groups")
        if not isinstance(groups, list) or len(groups) != 3 or any(not isinstance(g, list) or len(g) != 4 for g in groups):
            raise IRCompileError("postfx_params record %d: parameter_groups must be 3x4" % i)
        group_text = [" ".join(_format_float(v, "postfx parameter") for v in group) for group in groups]
        rows.append("%s %d %d  %s  %s  %s" % (name, flags, operator, group_text[0], group_text[1], group_text[2]))
    return _counted_document("postfx_params", rows)


def _write_party_templates(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "party_templates", i)
        display = _single_token(payload.get("display_name_encoded"), "display_name_encoded", "party_templates", i)
        integer_fields = [payload.get(k) for k in ("flags", "menu", "faction_index", "personality")]
        if any(isinstance(v, bool) or not isinstance(v, int) for v in integer_fields):
            raise IRCompileError("party_templates record %d: header fields must be integers" % i)
        members = payload.get("members")
        if not isinstance(members, list) or len(members) != 6:
            raise IRCompileError("party_templates record %d: members must contain exactly 6 slots" % i)
        tokens = [name, display] + [str(v) for v in integer_fields]
        for j, member in enumerate(members):
            troop = member.get("troop_index")
            if isinstance(troop, bool) or not isinstance(troop, int):
                raise IRCompileError("party_templates record %d member %d: troop_index must be integer" % (i, j))
            if troop == -1:
                tokens.append("-1")
            else:
                values = [troop, member.get("number"), member.get("flags"), member.get("upgrade_troop_index")]
                if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
                    raise IRCompileError("party_templates record %d member %d: member fields must be integers" % (i, j))
                tokens.extend(str(v) for v in values)
        rows.append(" ".join(tokens) + " ")
    return _counted_document("party_templates", rows)


def _write_factions(document):
    records = document["records"]
    count = len(records)
    text = "factionsfile version 1\r\n%d\r\n" % count
    for i, record in enumerate(records):
        name, payload = _record_payload(record, "factions", i)
        display = _single_token(payload.get("display_name_encoded"), "display_name_encoded", "factions", i)
        flags, color = payload.get("flags"), payload.get("color")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, color)):
            raise IRCompileError("factions record %d: flags/color must be integers" % i)
        relations = payload.get("relations")
        ranks = payload.get("ranks_encoded")
        if not isinstance(relations, list) or len(relations) != count:
            raise IRCompileError("factions record %d: relations length must equal faction count" % i)
        if not isinstance(ranks, list):
            raise IRCompileError("factions record %d: ranks_encoded must be a list" % i)
        text += "%s %s %d %d \r\n" % (name, display, flags, color)
        text += "".join(" %s " % _format_float(v, "faction relation") for v in relations) + "\r\n"
        text += str(len(ranks)) + " "
        for rank in ranks:
            text += " %s " % _single_token(rank, "rank", "factions", i)
    try:
        return text.encode(TARGET_FORMAT["encoding"])
    except UnicodeEncodeError as exc:
        raise IRCompileError("factions output cannot be encoded as CP1252") from exc


@lru_cache(maxsize=1)
def _operation_profile_name_map():
    profile_path = IR_ROOT / "build" / "operation_profile_v0.4.json.gz"
    if not profile_path.is_file(): profile_path = IR_ROOT.parent / "teke" / "catalogue" / "operation_profile_v0.4.json.gz"
    if not profile_path.is_file():
        raise IRCompileError("missing authoritative operation_profile_v0.4.json.gz")
    profile = json.loads(gzip.open(profile_path, "rt", encoding="utf-8").read())
    by_name = {}
    for definition in profile.get("operation_definitions", []):
        code = definition.get("binding", {}).get("numeric_code")
        canonical = definition.get("canonical_name")
        if code is None or not canonical:
            continue
        by_name[canonical] = (int(code), False, False)
        for alias in definition.get("intrinsic_modifiers_by_source", []):
            source_name = alias.get("source_name")
            mods = alias.get("modifiers", {})
            if source_name:
                by_name[source_name] = (int(code), bool(mods.get("negated")), bool(mods.get("this_or_next")))
    return by_name


def _operation_raw_code(opcode_name):
    if not isinstance(opcode_name, str):
        raise IRCompileError("Operation.opcode must be a string")
    explicit_neg = False
    explicit_ton = False
    parts = opcode_name.split("|")
    while len(parts) > 1 and parts[0] in ("neg", "this_or_next"):
        modifier = parts.pop(0)
        if modifier == "neg": explicit_neg = True
        else: explicit_ton = True
    base_name = "|".join(parts)
    # Compatibility with the pre-canonical TXT reader spelling.
    legacy = re.fullmatch(r"modifier:0x([0-9a-fA-F]+):(opcode_\d+)", base_name)
    if legacy:
        return int(legacy.group(2)[7:]) | int(legacy.group(1), 16)
    numeric = re.fullmatch(r"opcode_(\d+)", base_name)
    if numeric:
        return int(numeric.group(1)) | (0x80000000 if explicit_neg else 0) | (0x40000000 if explicit_ton else 0)
    unknown = re.fullmatch(r"unknown_opcode_(\d+)", base_name)
    if unknown:
        return int(unknown.group(1)) | (0x80000000 if explicit_neg else 0) | (0x40000000 if explicit_ton else 0)
    info = _operation_profile_name_map().get(base_name)
    if info is None:
        raise IRCompileError("operation name is absent from the authoritative Operation Profile: %s" % opcode_name)
    code, alias_neg, alias_ton = info
    return code | (0x80000000 if (explicit_neg or alias_neg) else 0) | (0x40000000 if (explicit_ton or alias_ton) else 0)


def _operation_tokens(operations, module_id, where):
    if not isinstance(operations, list):
        raise IRCompileError("%s %s: operations must be a list" % (module_id, where))
    chunks = [" %d " % len(operations)]
    for i, operation in enumerate(operations):
        opcode_name = operation.get("opcode")
        raw_opcode = _operation_raw_code(opcode_name)
        parameters = operation.get("parameters")
        if not isinstance(parameters, list):
            raise IRCompileError("%s %s operation %d: parameters must be a list" % (module_id, where, i))
        if operation.get("source_order", i) != i:
            raise IRCompileError("%s %s operation %d: source_order is not sequential" % (module_id, where, i))
        chunks.append("%d %d " % (raw_opcode, len(parameters)))
        for parameter in parameters:
            if isinstance(parameter, bool) or not isinstance(parameter, int):
                raise IRCompileError("%s %s operation %d: compiled parameter must be integer" % (module_id, where, i))
            chunks.append("%d " % parameter)
    return "".join(chunks)


def _write_simple_triggers(document):
    rows = []
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        interval = _format_float(semantic.get("interval"), "simple_triggers.interval")
        rows.append(interval + " " + _operation_tokens(semantic.get("operations"), "simple_triggers", "record %d" % i))
    return _counted_document("simple_triggers", rows)


def _write_triggers(document):
    rows = []
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        check = _format_float(semantic.get("check_interval"), "triggers.check_interval")
        delay = _format_float(semantic.get("delay"), "triggers.delay")
        rearm = _format_float(semantic.get("rearm_interval"), "triggers.rearm_interval")
        conditions = _operation_tokens(semantic.get("conditions"), "triggers", "record %d conditions" % i)
        consequences = _operation_tokens(semantic.get("consequences"), "triggers", "record %d consequences" % i)
        rows.append("%s %s %s %s%s" % (check, delay, rearm, conditions, consequences))
    return _counted_document("triggers", rows)


def _write_map_icons(document):
    rows = []
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "map_icons", i)
        flags, frame = payload.get("flags"), payload.get("frame")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, frame)):
            raise IRCompileError("map_icons record %d: flags/frame must be integers" % i)
        mesh = _single_token(payload.get("mesh"), "mesh", "map_icons", i)
        offset = payload.get("offset")
        if not isinstance(offset, list) or len(offset) != 3:
            raise IRCompileError("map_icons record %d: offset must contain 3 numbers" % i)
        scale = _format_float(payload.get("scale"), "map_icons.scale")
        hints = (record.get("preservation") or {}).get("format_hints") or {}
        zero_style = hints.get("offset_zero_style", ["decimal", "decimal", "decimal"])
        if not isinstance(zero_style, list) or len(zero_style) != 3:
            raise IRCompileError("map_icons record %d: invalid offset_zero_style hint" % i)
        offset_parts = []
        for axis, value in enumerate(offset):
            if value == 0 and zero_style[axis] == "integer":
                offset_parts.append("0")
            else:
                offset_parts.append(_format_float(value, "map_icons.offset"))
        offset_text = " ".join(offset_parts)
        triggers = payload.get("triggers")
        if not isinstance(triggers, list):
            raise IRCompileError("map_icons record %d: triggers must be a list" % i)
        row = "%s %d %s %s %d %s " % (name, flags, mesh, scale, frame, offset_text)
        row += "%d\r\n" % len(triggers)
        for j, trigger in enumerate(triggers):
            interval = _format_float(trigger.get("interval"), "map_icons.trigger.interval")
            row += interval + " " + _operation_tokens(trigger.get("operations"), "map_icons", "record %d trigger %d" % (i, j)) + "\r\n"
        # save_simple_triggers writes a blank line and save_map_icons writes
        # another blank line after each icon.
        row += "\r\n\r\n"
        rows.append(row)
    header = TARGET_FORMAT["headers"]["map_icons"]
    text = "\r\n".join([header, str(len(rows))]) + "\r\n" + "".join(rows)
    return text.encode(TARGET_FORMAT["encoding"])


def _write_sounds(document):
    samples = (document.get("preservation") or {}).get("sound_samples")
    if not isinstance(samples, list):
        raise IRCompileError("sounds: structured sound_samples table is required in IR")
    lines = ["soundsfile version 3", str(len(samples))]
    for i, sample in enumerate(samples):
        filename = _single_token(sample.get("filename"), "sound_samples.filename", "sounds", i)
        flags = sample.get("flags")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("sounds sample %d: flags must be integer" % i)
        lines.append(" %s %d" % (filename, flags))
    lines.append(str(len(document["records"])))
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "sounds", i)
        if not name.startswith("snd_"):
            raise IRCompileError("sounds record %d: identity must start with snd_" % i)
        flags = payload.get("flags")
        pairs = payload.get("samples")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("sounds record %d: flags must be integer" % i)
        if not isinstance(pairs, list):
            raise IRCompileError("sounds record %d: samples must be a list" % i)
        row = "%s %d %d " % (name, flags, len(pairs))
        for j, pair in enumerate(pairs):
            sample_index, sample_flags = pair.get("sample_index"), pair.get("sample_flags")
            if any(isinstance(v, bool) or not isinstance(v, int) for v in (sample_index, sample_flags)):
                raise IRCompileError("sounds record %d sample %d: indices/flags must be integers" % (i, j))
            row += "%d %d " % (sample_index, sample_flags)
        lines.append(row)
    return _encode_lines(lines)


def _write_animations(document):
    records = document["records"]
    lines = [str(len(records))]
    for i, record in enumerate(records):
        name = (record.get("identity") or {}).get("name")
        payload = (record.get("semantic") or {}).get("payload") or {}
        flags, priority = payload.get("flags"), payload.get("priority")
        frames = payload.get("frames")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, priority)):
            raise IRCompileError("animations record %d: flags/priority must be integers" % i)
        if not isinstance(frames, list):
            raise IRCompileError("animations record %d: frames must be a list" % i)
        if isinstance(name, str) and name.startswith("none_slot_"):
            if frames:
                raise IRCompileError("animations placeholder %d cannot contain frames" % i)
            lines.append(" none 0 0")
            continue
        name = _single_token(name, "identity.name", "animations", i)
        lines.append(" %s %d %d  %d" % (name, flags, priority, len(frames)))
        frame_styles = ((record.get("preservation") or {}).get("format_hints") or {}).get("frame_styles", [])
        if frame_styles and len(frame_styles) != len(frames):
            raise IRCompileError("animations record %d: frame_styles count mismatch" % i)
        for j, frame in enumerate(frames):
            style = frame_styles[j] if frame_styles else {}
            duration = _format_float(frame.get("duration"), "animations.frame.duration")
            anim_name = _single_token(frame.get("animation_name"), "animation_name", "animations", i)
            ints = [frame.get(k) for k in ("start_frame", "end_frame", "flags", "blend_in")]
            if any(isinstance(v, bool) or not isinstance(v, int) for v in ints):
                raise IRCompileError("animations record %d frame %d: frame integers are invalid" % (i, j))
            offset = frame.get("offset")
            if not isinstance(offset, list) or len(offset) != 3:
                raise IRCompileError("animations record %d frame %d: offset must contain 3 numbers" % (i, j))
            compact_offset = style.get("offset_style") == "compact" and offset == [0.0, 0.0, 0.0]
            if compact_offset:
                offset_text = "0.0 0.0 0.0"
            else:
                offset_text = " ".join(_format_float(v, "animations.frame.offset") for v in offset)
            weight_value = frame.get("weight")
            weight = "0.0" if style.get("weight_style") == "compact" and weight_value == 0.0 else _format_float(weight_value, "animations.frame.weight")
            separator = " " if compact_offset else "  "
            lines.append("  %s %s %d %d %d %d %s%s%s " % (duration, anim_name, ints[0], ints[1], ints[2], ints[3], offset_text, separator, weight))
    return _encode_lines(lines)


def _write_particle_systems(document):
    lines = ["particle_systemsfile version 1", str(len(document["records"]))]
    key_names = ("alpha", "red", "green", "blue", "scale")
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "particle_systems", i)
        if not name.startswith("psys_"):
            raise IRCompileError("particle_systems record %d: identity must start with psys_" % i)
        flags, count = payload.get("flags"), payload.get("particle_count")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, count)):
            raise IRCompileError("particle_systems record %d: flags/count must be integers" % i)
        mesh = _single_token(payload.get("mesh"), "mesh", "particle_systems", i)
        header_floats = [payload.get(k) for k in ("lifetime", "damping", "gravity", "turbulence_size", "turbulence_weight")]
        header_text = " ".join(_format_float(v, "particle_systems header") for v in header_floats)
        lines.append("%s %d %s  %d %s " % (name, flags, mesh, count, header_text))
        keys = payload.get("color_scale_keys")
        if not isinstance(keys, dict):
            raise IRCompileError("particle_systems record %d: color_scale_keys must be an object" % i)
        for key in key_names:
            pair = keys.get(key)
            if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(x, list) or len(x) != 2 for x in pair):
                raise IRCompileError("particle_systems record %d: %s key must contain two time/value pairs" % (i, key))
            a = " ".join(_format_float(v, "particle_systems key") for v in pair[0])
            b = " ".join(_format_float(v, "particle_systems key") for v in pair[1])
            lines.append(a + "   " + b)
        box, velocity = payload.get("emission_box_size"), payload.get("emission_velocity")
        if not isinstance(box, list) or len(box) != 3 or not isinstance(velocity, list) or len(velocity) != 3:
            raise IRCompileError("particle_systems record %d: emission vectors must contain 3 values" % i)
        box_text = " ".join(_format_float(v, "emission_box_size") for v in box)
        velocity_text = " ".join(_format_float(v, "emission_velocity") for v in velocity)
        randomness = _format_float(payload.get("emission_randomness"), "emission_randomness")
        lines.append(box_text + "   " + velocity_text + "   " + randomness + " ")
        hints = (record.get("preservation") or {}).get("format_hints") or {}
        if hints.get("angular_style") == "compact" and payload.get("angular_speed") == 0.0 and payload.get("angular_damping") == 0.0:
            angular_speed, angular_damping = "0.0", "0.0"
        else:
            angular_speed = _format_float(payload.get("angular_speed"), "angular_speed")
            angular_damping = _format_float(payload.get("angular_damping"), "angular_damping")
        lines.append(angular_speed + " " + angular_damping + " ")
    return _encode_lines(lines)


def _write_skins(document):
    lines = ["skins_file version 1", str(len(document["records"]))]
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "skins", i)
        flags = payload.get("flags")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("skins record %d: flags must be integer" % i)
        lines.append("%s %d" % (name, flags))
        body = payload.get("body_meshes")
        if not isinstance(body, list) or len(body) != 3:
            raise IRCompileError("skins record %d: body_meshes must contain 3 names" % i)
        lines.append(" " + " ".join(_single_token(x, "body_mesh", "skins", i) for x in body))
        head = _single_token(payload.get("head_mesh"), "head_mesh", "skins", i)
        face_keys = payload.get("face_keys")
        if not isinstance(face_keys, list):
            raise IRCompileError("skins record %d: face_keys must be a list" % i)
        row = " %s %d " % (head, len(face_keys))
        for key in face_keys:
            key_id = _single_token(key.get("id"), "face_key.id", "skins", i)
            if not key_id.startswith("skinkey_"):
                raise IRCompileError("skins record %d: face key id must start with skinkey_" % i)
            ints = [key.get("min"), key.get("max")]
            if any(isinstance(v, bool) or not isinstance(v, int) for v in ints):
                raise IRCompileError("skins record %d: face key bounds must be integers" % i)
            min_value = _format_float(key.get("min_value"), "face_key.min_value")
            max_value = _format_float(key.get("max_value"), "face_key.max_value")
            label = _single_token(key.get("label_encoded"), "face_key.label_encoded", "skins", i)
            row += "%s %d %d %s %s %s " % (key_id, ints[0], ints[1], min_value, max_value, label)
        lines.append(row)

        hair = payload.get("hair_meshes")
        beard = payload.get("beard_meshes")
        if not isinstance(hair, list) or not isinstance(beard, list):
            raise IRCompileError("skins record %d: hair_meshes/beard_meshes must be lists" % i)
        lines.append(str(len(hair)))
        lines.append("".join(" %s " % _single_token(x, "hair_mesh", "skins", i) for x in hair))
        lines.append(" %d" % len(beard))
        for mesh in beard:
            lines.append("  " + _single_token(mesh, "beard_mesh", "skins", i))
        lines.append("")

        for field in ("hair_textures", "beard_textures"):
            textures = payload.get(field)
            if not isinstance(textures, list):
                raise IRCompileError("skins record %d: %s must be a list" % (i, field))
            lines.append(" %d " % len(textures) + "".join(" %s " % _single_token(x, field, "skins", i) for x in textures))

        face_textures = payload.get("face_textures")
        if not isinstance(face_textures, list):
            raise IRCompileError("skins record %d: face_textures must be a list" % i)
        row = " %d " % len(face_textures)
        for texture in face_textures:
            tex_name = _single_token(texture.get("texture"), "face_texture.texture", "skins", i)
            color = texture.get("color")
            mats = texture.get("hair_materials")
            colors = texture.get("hair_colors")
            if isinstance(color, bool) or not isinstance(color, int) or not isinstance(mats, list) or not isinstance(colors, list):
                raise IRCompileError("skins record %d: malformed face texture" % i)
            row += " %s %d %d %d " % (tex_name, color, len(mats), len(colors))
            row += "".join(" %s " % _single_token(x, "hair_material", "skins", i) for x in mats)
            for x in colors:
                if isinstance(x, bool) or not isinstance(x, int):
                    raise IRCompileError("skins record %d: hair color must be integer" % i)
                row += " %d " % x
        lines.append(row)

        voices = payload.get("voices")
        if not isinstance(voices, list):
            raise IRCompileError("skins record %d: voices must be a list" % i)
        row = " %d " % len(voices)
        for voice in voices:
            voice_id = voice.get("id")
            if isinstance(voice_id, bool) or not isinstance(voice_id, int):
                raise IRCompileError("skins record %d: voice id must be integer" % i)
            row += " %d %s " % (voice_id, _single_token(voice.get("name"), "voice.name", "skins", i))
        lines.append(row)

        skeleton = _single_token(payload.get("skeleton"), "skeleton", "skins", i)
        scale = _format_float(payload.get("scale"), "skins.scale")
        lines.append(" %s %s " % (skeleton, scale))
        blood = payload.get("blood_particles")
        if not isinstance(blood, list) or len(blood) != 2 or any(isinstance(v, bool) or not isinstance(v, int) for v in blood):
            raise IRCompileError("skins record %d: blood_particles must contain two integers" % i)
        lines.append("%d %d" % (blood[0], blood[1]))
        constraints = payload.get("constraints")
        if not isinstance(constraints, list):
            raise IRCompileError("skins record %d: constraints must be a list" % i)
        lines.append(str(len(constraints)))
        if constraints:
            lines.append("")
        else:
            lines.append("")
        for constraint in constraints:
            pairs = constraint.get("pairs")
            ctype = constraint.get("type")
            if not isinstance(pairs, list) or isinstance(ctype, bool) or not isinstance(ctype, int):
                raise IRCompileError("skins record %d: malformed constraint" % i)
            row = "" + _format_float(constraint.get("duration"), "constraint.duration") + " %d %d " % (ctype, len(pairs))
            for pair in pairs:
                if not isinstance(pair, list) or len(pair) != 2 or isinstance(pair[1], bool) or not isinstance(pair[1], int):
                    raise IRCompileError("skins record %d: malformed constraint pair" % i)
                row += " %s %d" % (_format_float(pair[0], "constraint.pair.value"), pair[1])
            lines.append(row)
    return _encode_lines(lines)


def _simple_trigger_group_text(triggers, module_id, where):
    if not isinstance(triggers, list):
        raise IRCompileError("%s %s: triggers must be a list" % (module_id, where))
    text = "%d\r\n" % len(triggers)
    for j, trigger in enumerate(triggers):
        interval = _format_float(trigger.get("interval"), module_id + ".trigger.interval")
        text += interval + " " + _operation_tokens(trigger.get("operations"), module_id, "%s trigger %d" % (where, j)) + "\r\n"
    return text + "\r\n"


def _write_scene_props(document):
    text = "scene_propsfile version 1\r\n %d\r\n" % len(document["records"])
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "scene_props", i)
        flags, hitpoints = payload.get("flags"), payload.get("hitpoints")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, hitpoints)):
            raise IRCompileError("scene_props record %d: flags/hitpoints must be integers" % i)
        obj_name = _single_token(payload.get("name"), "name", "scene_props", i)
        mesh = _single_token(payload.get("mesh"), "mesh", "scene_props", i)
        text += "%s %d %d %s %s " % (name, flags, hitpoints, obj_name, mesh)
        text += _simple_trigger_group_text(payload.get("triggers"), "scene_props", "record %d" % i)
        text += "\r\n"
    return text.encode(TARGET_FORMAT["encoding"])


def _write_presentations(document):
    text = "presentationsfile version 1\r\n %d\r\n" % len(document["records"])
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        name = _single_token(ident.get("name"), "id.name", "presentations", i)
        if ident.get("namespace") != "presentations" or ident.get("domain") != "native" or ident.get("build_index") != i:
            raise IRCompileError("presentations record %d: invalid id ResourceRef" % i)
        flags = semantic.get("flags")
        mesh_ref = semantic.get("background_mesh") or {}
        mesh_index = mesh_ref.get("build_index")
        if isinstance(flags, bool) or not isinstance(flags, int) or isinstance(mesh_index, bool) or not isinstance(mesh_index, int):
            raise IRCompileError("presentations record %d: flags/background mesh build_index must be integers" % i)
        text += "%s %d %d " % (name, flags, mesh_index)
        text += _simple_trigger_group_text(semantic.get("triggers"), "presentations", "record %d" % i)
        text += "\r\n"
    return text.encode(TARGET_FORMAT["encoding"])


def _write_scenes(document):
    records = document["records"]
    text = "scenesfile version 1\r\n %d\r\n" % len(records)
    for i, record in enumerate(records):
        name, payload = _record_payload(record, "scenes", i)
        display = _single_token(payload.get("display_name_encoded"), "display_name_encoded", "scenes", i)
        flags = payload.get("flags")
        if isinstance(flags, bool) or not isinstance(flags, int):
            raise IRCompileError("scenes record %d: flags must be integer" % i)
        terrain = _single_token(payload.get("terrain"), "terrain", "scenes", i)
        wall = _single_token(payload.get("wall_mesh"), "wall_mesh", "scenes", i)
        bounds = payload.get("bounds")
        if not isinstance(bounds, list) or len(bounds) != 4:
            raise IRCompileError("scenes record %d: bounds must contain 4 numbers" % i)
        bound_text = " ".join(_format_float(v, "scenes.bounds") for v in bounds)
        water = _format_float(payload.get("water_level"), "scenes.water_level")
        hex_data = _single_token(payload.get("compiled_hex_data"), "compiled_hex_data", "scenes", i)
        passages = payload.get("passages")
        chests = payload.get("chest_troop_indices")
        if not isinstance(passages, list) or not isinstance(chests, list):
            raise IRCompileError("scenes record %d: passages/chest_troop_indices must be lists" % i)
        for field, values in (("passages", passages), ("chest_troop_indices", chests)):
            if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
                raise IRCompileError("scenes record %d: %s must contain integer indices" % (i, field))
        outer = _single_token(payload.get("outer_terrain"), "outer_terrain", "scenes", i)
        text += "%s %s %d %s %s %s %s \r\n" % (name, display, flags, terrain, wall, bound_text, water + " " + hex_data)
        text += "  %d " % len(passages)
        for passage in passages:
            text += " %d " % passage
        text += "\r\n  %d " % len(chests)
        for chest in chests:
            text += " %d " % chest
        text += "\r\n %s \r\n" % outer
    return text.encode(TARGET_FORMAT["encoding"])


def _write_tableaus(document):
    lines = [str(len(document["records"]))]
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "tableaus", i)
        if "header_fields" in payload and "operations" in payload:
            fields = payload.get("header_fields")
            if not isinstance(fields, list) or len(fields) != 8:
                raise IRCompileError("tableaus record %d: header_fields must contain 8 values" % i)
            if any(isinstance(v, bool) or not isinstance(v, (int, str)) for v in fields):
                raise IRCompileError("tableaus record %d: invalid header field" % i)
            lines.append(name + " " + " ".join(str(v) for v in fields) + _operation_tokens(payload.get("operations"), "tableaus", "record %d" % i))
        else:
            tokens = payload.get("compiled_tokens")
            if not isinstance(tokens, list) or any(not isinstance(x, str) or not x or any(ch.isspace() for ch in x) for x in tokens):
                raise IRCompileError("tableaus record %d: compiled_tokens must be non-empty single tokens" % i)
            lines.append(name + " " + " ".join(tokens) + " ")
    return _encode_lines(lines)


def _write_scripts(document):
    lines = ["scriptsfile version 1", str(len(document["records"]))]
    for i, record in enumerate(document["records"]):
        name, payload = _record_payload(record, "scripts", i)
        operations = payload.get("operations")
        lines.append("%s -1" % name)
        lines.append(_operation_tokens(operations, "scripts", "record %d" % i))
    return _encode_lines(lines)


def _write_dialogs(document):
    lines = ["dialogsfile version 2", str(len(document["records"]))]
    for i, record in enumerate(document["records"]):
        identity = record.get("identity") or {}
        semantic = record.get("semantic") or {}
        if identity.get("domain") != "native" or identity.get("namespace") != "dialogs" or identity.get("build_index") != i:
            raise IRCompileError("dialogs record %d: invalid identity ResourceRef" % i)
        name = _single_token(identity.get("name"), "identity.name", "dialogs", i)
        partner = semantic.get("partner")
        input_state = semantic.get("input_state") or {}
        output_state = semantic.get("output_state") or {}
        voice = semantic.get("voice_over") or {}
        if isinstance(partner, bool) or not isinstance(partner, int):
            raise IRCompileError("dialogs record %d: partner must be integer" % i)
        for label, ref in (("input_state", input_state), ("output_state", output_state)):
            if ref.get("domain") != "native" or ref.get("namespace") != "dialog_states" or isinstance(ref.get("build_index"), bool) or not isinstance(ref.get("build_index"), int):
                raise IRCompileError("dialogs record %d: invalid %s reference" % (i, label))
        text_value = semantic.get("text")
        if not isinstance(text_value, str) or any(ch.isspace() for ch in text_value):
            raise IRCompileError("dialogs record %d: text must be a single encoded token" % i)
        voice_name = _single_token(voice.get("name"), "voice_over.name", "dialogs", i)
        row = "%s %d %d " % (name, partner, input_state["build_index"])
        row += _operation_tokens(semantic.get("conditions"), "dialogs", "record %d conditions" % i)
        row += text_value + "  %d " % output_state["build_index"]
        row += _operation_tokens(semantic.get("consequences"), "dialogs", "record %d consequences" % i)
        row += voice_name + " "
        lines.append(row)
    return _encode_lines(lines)


def _write_items(document):
    text = "itemsfile version 3\r\n%d\r\n" % len(document["records"])
    stat_order = ("weight", "abundance", "head_armor", "body_armor", "leg_armor", "difficulty", "hit_points", "speed_rating", "missile_speed", "weapon_length", "max_ammo", "thrust_damage", "swing_damage")
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        if ident.get("domain") != "native" or ident.get("namespace") != "items" or ident.get("build_index") != i:
            raise IRCompileError("items record %d: invalid id ResourceRef" % i)
        name = _single_token(ident.get("name"), "id.name", "items", i)
        item_name = _single_token(semantic.get("name"), "name", "items", i)
        meshes = semantic.get("mesh_variations")
        if not isinstance(meshes, list):
            raise IRCompileError("items record %d: mesh_variations must be a list" % i)
        flags, capabilities, value, modifier = [semantic.get(k) for k in ("flags", "capabilities", "value", "modifier_flags")]
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, capabilities, value, modifier)):
            raise IRCompileError("items record %d: flags/capabilities/value/modifier_flags must be integers" % i)
        text += " %s %s %s %d " % (name, item_name, item_name, len(meshes))
        mesh_gaps = ((record.get("preservation") or {}).get("format_hints") or {}).get("mesh_flag_gap_spaces", [1] * len(meshes))
        if not isinstance(mesh_gaps, list) or len(mesh_gaps) != len(meshes) or any(v not in (1, 2, 3) for v in mesh_gaps):
            raise IRCompileError("items record %d: invalid mesh_flag_gap_spaces format hint" % i)
        for mesh_index, mesh in enumerate(meshes):
            mesh_flags = mesh.get("flags")
            if isinstance(mesh_flags, bool) or not isinstance(mesh_flags, int):
                raise IRCompileError("items record %d: mesh flags must be integer" % i)
            mesh_name = mesh.get("mesh")
            if not isinstance(mesh_name, str) or not mesh_name:
                raise IRCompileError("items record %d: mesh must be a non-empty string" % i)
            text += " %s%s%d " % (mesh_name, " " * mesh_gaps[mesh_index], mesh_flags)
        text += " "
        stats = semantic.get("stats") or {}
        stat_values = [stats.get(k) for k in stat_order]
        if any(v is None or isinstance(v, bool) or not isinstance(v, (int, float)) for v in stat_values):
            raise IRCompileError("items record %d: incomplete/non-numeric stats" % i)
        stat_text = [_format_float(stat_values[0], "items.weight")] + [str(int(v)) if isinstance(v, (int, float)) and float(v).is_integer() else str(v) for v in stat_values[1:]]
        text += "%d %d %d %d %s\r\n" % (flags, capabilities, value, modifier, " ".join(stat_text))
        factions = semantic.get("merchandise_factions")
        if not isinstance(factions, list) or any(isinstance(v, bool) or not isinstance(v, int) for v in factions):
            raise IRCompileError("items record %d: merchandise_factions must be integer list" % i)
        text += " %d\r\n" % len(factions)
        if factions:
            text += "".join(" %d" % v for v in factions) + "\r\n"
        text += _simple_trigger_group_text(semantic.get("triggers"), "items", "record %d" % i)
    return text.encode(TARGET_FORMAT["encoding"])


def _write_troops(document):
    records = document["records"]
    text = "troopsfile version 2\r\n%d " % len(records)
    for i, record in enumerate(records):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        if ident.get("domain") != "native" or ident.get("namespace") != "troops" or ident.get("build_index") != i:
            raise IRCompileError("troops record %d: invalid id ResourceRef" % i)
        name = _single_token(ident.get("name"), "id.name", "troops", i)
        display = _single_token(semantic.get("name"), "name", "troops", i)
        plural = _single_token(semantic.get("plural_name"), "plural_name", "troops", i)
        image = _single_token(semantic.get("image"), "image", "troops", i)
        header_ints = [semantic.get(k) for k in ("flags", "scene", "reserved", "faction", "aux1", "aux2")]
        if any(isinstance(v, bool) or not isinstance(v, int) for v in header_ints):
            raise IRCompileError("troops record %d: header fields must be integers" % i)
        text += "\r\n%s %s %s %s %s\r\n  " % (name, display, plural, image, " ".join(str(v) for v in header_ints))
        inventory = semantic.get("inventory")
        if not isinstance(inventory, list) or len(inventory) != 64:
            raise IRCompileError("troops record %d: inventory must contain 64 slots" % i)
        for slot in inventory:
            item_index, modifier_flags = slot.get("item_index"), slot.get("modifier_flags")
            if (isinstance(item_index, bool) or not isinstance(item_index, int)
                    or isinstance(modifier_flags, bool) or not isinstance(modifier_flags, int)):
                raise IRCompileError("troops record %d: inventory slots require integer item index and modifier" % i)
            text += "%d %d " % (item_index, modifier_flags)
        text += "\r\n  "
        attributes = semantic.get("attributes")
        if isinstance(attributes, bool) or not isinstance(attributes, int):
            raise IRCompileError("troops record %d: attributes must be packed integer" % i)
        attr_values = [attributes & 0xff, (attributes >> 8) & 0xff, (attributes >> 16) & 0xff, (attributes >> 24) & 0xff, (attributes >> 32) & 0xff]
        text += "%d %d %d %d %d\r\n" % tuple(attr_values)
        weapon = semantic.get("weapon_proficiencies")
        if isinstance(weapon, bool) or not isinstance(weapon, int):
            raise IRCompileError("troops record %d: weapon_proficiencies must be packed integer" % i)
        wp_values = [(weapon >> (10 * j)) & 0x3ff for j in range(7)]
        text += " " + " ".join(str(v) for v in wp_values) + "\r\n"
        skills = semantic.get("skills")
        if isinstance(skills, bool) or not isinstance(skills, int):
            raise IRCompileError("troops record %d: skills must be packed integer" % i)
        skill_values = [(skills >> (32 * j)) & 0xffffffff for j in range(6)]
        text += "".join("%d " % v for v in skill_values) + "\r\n  "
        face = semantic.get("face_key_1")
        if not isinstance(face, list) or len(face) != 8 or any(isinstance(v, bool) or not isinstance(v, int) for v in face):
            raise IRCompileError("troops record %d: face_key_1 must contain eight packed words" % i)
        text += "".join("%d " % v for v in face) + "\r\n"
    return text.encode(TARGET_FORMAT["encoding"])


def _write_game_menus(document):
    text = "menusfile version 1\r\n %d\r\n" % len(document["records"])
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        if ident.get("domain") != "native" or ident.get("namespace") != "game_menus" or ident.get("build_index") != i:
            raise IRCompileError("game_menus record %d: invalid id ResourceRef" % i)
        name = _single_token(ident.get("name"), "id.name", "game_menus", i)
        flags, mesh = semantic.get("flags"), semantic.get("mesh")
        if isinstance(flags, bool) or not isinstance(flags, int) or isinstance(mesh, bool) or not isinstance(mesh, (int, str)):
            raise IRCompileError("game_menus record %d: flags must be integer and mesh must be token/integer" % i)
        menu_text = _single_token(semantic.get("text"), "text", "game_menus", i)
        mesh_token = "none" if mesh == -1 else _single_token(mesh, "mesh", "game_menus", i)
        row = "%s %d %s %s" % (name, flags, menu_text, mesh_token)
        row += _operation_tokens(semantic.get("operations"), "game_menus", "record %d operations" % i)
        options = semantic.get("options")
        if not isinstance(options, list):
            raise IRCompileError("game_menus record %d: options must be a list" % i)
        row += "%d\r\n" % len(options)
        for j, option in enumerate(options):
            option_id = _single_token(option.get("id"), "option.id", "game_menus", i)
            if not option_id.startswith("mno_"):
                raise IRCompileError("game_menus record %d option %d: id must start with mno_" % (i, j))
            option_text = _single_token(option.get("text"), "option.text", "game_menus", i)
            door = option.get("door", ".")
            if not isinstance(door, str):
                raise IRCompileError("game_menus record %d: option.door must be a string" % i)
            door = door.replace(" ", "_").replace("\t", "_")
            row += " %s " % option_id
            row += _operation_tokens(option.get("conditions"), "game_menus", "record %d option %d conditions" % (i, j))
            row += " %s " % option_text
            row += _operation_tokens(option.get("consequences"), "game_menus", "record %d option %d consequences" % (i, j))
            row += " %s " % door
        text += row + "\r\n"
    return text.encode(TARGET_FORMAT["encoding"])


def _write_mission_templates(document):
    text = "missionsfile version 1\r\n %d\r\n" % len(document["records"])
    for i, record in enumerate(document["records"]):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        if ident.get("domain") != "native" or ident.get("namespace") != "mission_templates" or ident.get("build_index") != i:
            raise IRCompileError("mission_templates record %d: invalid id ResourceRef" % i)
        name = _single_token(ident.get("name"), "id.name", "mission_templates", i)
        if not name.startswith("mst_"):
            raise IRCompileError("mission_templates record %d: id must start with mst_" % i)
        display = name[4:]
        flags, mission_types = semantic.get("flags"), semantic.get("mission_types")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (flags, mission_types)):
            raise IRCompileError("mission_templates record %d: flags/mission_types must be integers" % i)
        description = _single_token(semantic.get("description"), "description", "mission_templates", i)
        text += "%s %s %d  %d\r\n" % (name, display, flags, mission_types)
        text += description + " \r\n\r\n"
        groups = semantic.get("groups")
        if not isinstance(groups, list):
            raise IRCompileError("mission_templates record %d: groups must be a list" % i)
        text += "%d " % len(groups)
        for j, group in enumerate(groups):
            fields = group.get("fields")
            overrides = group.get("item_override_indices")
            if not isinstance(fields, list) or len(fields) != 5 or any(isinstance(v, bool) or not isinstance(v, int) for v in fields):
                raise IRCompileError("mission_templates record %d group %d: fields must contain 5 integers" % (i, j))
            if not isinstance(overrides, list) or len(overrides) > 8 or any(isinstance(v, bool) or not isinstance(v, int) for v in overrides):
                raise IRCompileError("mission_templates record %d group %d: invalid item overrides" % (i, j))
            text += "%d %d %d %d %d %d  " % tuple(fields + [len(overrides)])
            text += "".join("%d " % v for v in overrides) + "\r\n"
        triggers = semantic.get("triggers")
        if not isinstance(triggers, list):
            raise IRCompileError("mission_templates record %d: triggers must be a list" % i)
        text += "%d\r\n" % len(triggers)
        for j, trigger in enumerate(triggers):
            check = _format_float(trigger.get("check_interval"), "mission_templates.check_interval")
            delay = _format_float(trigger.get("delay"), "mission_templates.delay")
            rearm = _format_float(trigger.get("rearm_interval"), "mission_templates.rearm_interval")
            text += "%s %s %s " % (check, delay, rearm)
            text += _operation_tokens(trigger.get("conditions"), "mission_templates", "record %d trigger %d conditions" % (i, j))
            text += _operation_tokens(trigger.get("consequences"), "mission_templates", "record %d trigger %d consequences" % (i, j))
            text += "\r\n"
        text += "\r\n\r\n"
    return text.encode(TARGET_FORMAT["encoding"])


def _write_parties(document):
    records = document["records"]
    text = "partiesfile version 1\r\n%d %d\r\n" % (len(records), len(records))
    for i, record in enumerate(records):
        semantic = record.get("semantic") or {}
        ident = semantic.get("id") or {}
        if ident.get("domain") != "native" or ident.get("namespace") != "parties" or ident.get("build_index") != i:
            raise IRCompileError("parties record %d: invalid id ResourceRef" % i)
        name = _single_token(ident.get("name"), "id.name", "parties", i)
        display = _single_token(semantic.get("name"), "name", "parties", i)
        ints = [semantic.get("flags"), semantic.get("menu")]
        party_template = (semantic.get("party_template") or {}).get("build_index")
        faction = (semantic.get("faction") or {}).get("build_index")
        personality = semantic.get("personality")
        ai_behavior = semantic.get("ai_behavior")
        ai_target = (semantic.get("ai_target") or {}).get("build_index")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in ints + [party_template, faction, personality, ai_behavior, ai_target]):
            raise IRCompileError("parties record %d: numeric fields/build references are invalid" % i)
        position = semantic.get("position")
        if not isinstance(position, list) or len(position) != 2:
            raise IRCompileError("parties record %d: position must contain x/y" % i)
        x, y = [_format_float(v, "parties.position") for v in position]
        stacks = semantic.get("stacks")
        if not isinstance(stacks, list):
            raise IRCompileError("parties record %d: stacks must be a list" % i)
        row = " 1 %d %d %s %s %d %d %d %d %d %d %d %d %d %s %s %s %s %s %s 0.0 %d " % (
            i, i, name, display, ints[0], ints[1], party_template, faction, personality, personality, ai_behavior,
            ai_target, ai_target, x, y, x, y, x, y, len(stacks))
        for j, stack in enumerate(stacks):
            values = [stack.get("troop_index"), stack.get("number"), stack.get("flags")]
            if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
                raise IRCompileError("parties record %d stack %d: invalid stack fields" % (i, j))
            row += "%d %d 0 %d " % (values[0], values[1], values[2])
        direction = _format_float(semantic.get("direction"), "parties.direction")
        text += row + "\r\n" + direction + "\r\n"
    return text.encode(TARGET_FORMAT["encoding"])

SEMANTIC_WRITERS = {
    "skills": _write_skills,
    "strings": _write_strings,
    "quests": _write_quests,
    "info_pages": _write_info_pages,
    "tracks": _write_tracks,
    "meshes": _write_meshes,
    "postfx_params": _write_postfx_params,
    "party_templates": _write_party_templates,
    "factions": _write_factions,
    "map_icons": _write_map_icons,
    "simple_triggers": _write_simple_triggers,
    "triggers": _write_triggers,
    "sounds": _write_sounds,
    "animations": _write_animations,
    "particle_systems": _write_particle_systems,
    "skins": _write_skins,
    "scenes": _write_scenes,
    "scene_props": _write_scene_props,
    "presentations": _write_presentations,
    "tableaus": _write_tableaus,
    "scripts": _write_scripts,
    "dialogs": _write_dialogs,
    "items": _write_items,
    "troops": _write_troops,
    "game_menus": _write_game_menus,
    "mission_templates": _write_mission_templates,
    "parties": _write_parties,
}


def semantic_fingerprint(records):
    projection = [
        {"identity": r.get("identity"), "semantic": r.get("semantic")}
        for r in records
    ]
    payload = json.dumps(
        projection, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compile_document(document, output_path, *, expected_sha256=None):
    if not isinstance(document, dict) or document.get("ir_version") != IR_VERSION:
        raise IRCompileError("expected Canonical IR v1 document")
    module_id = document.get("module_id")
    records = document.get("records")
    if not isinstance(records, list):
        raise IRCompileError("records must be a list")
    try:
        _schema_validator(module_id)(document)
    except Exception as exc:
        raise IRCompileError("IR schema validation failed for %s: %s" % (module_id, exc)) from exc
    writer = SEMANTIC_WRITERS.get(module_id)
    if writer is None:
        raise IRCompileError("%s: semantic writer not implemented" % module_id)

    # No Preservation source bytes, source lines, or raw source snapshots are
    # consulted by this compilation path. Writers consume semantic IR fields and,
    # where lexical distinctions are required for byte-exact output, structured
    # serialization hints/module data already carried inside the IR document.
    raw = writer(document)
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise IRCompileError("%s: compiled hash %s does not match expected %s" % (module_id, digest, expected_sha256))
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    written_digest = hashlib.sha256(out.read_bytes()).hexdigest()
    if written_digest != digest:
        raise IRCompileError("%s: output verification hash mismatch" % module_id)
    return {
        "module_id": module_id,
        "status": "compiled",
        "output": str(out),
        "byte_length": len(raw),
        "sha256": written_digest,
        "backend": "semantic_writer_v1",
        "semantic_fingerprint": semantic_fingerprint(records),
    }


def compile_directory(ir_dir, output_dir, *, expected_hashes=None):
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    expected_hashes = expected_hashes or {}
    results = []
    for entry in registry["modules"]:
        module_id = entry["module_id"]
        source_dir = Path(ir_dir)
        tirb_src = source_dir / (module_id + ".tirb")
        json_src = source_dir / (module_id + ".ir.json")
        src = tirb_src if tirb_src.is_file() else json_src
        dst = Path(output_dir) / entry["txt_file"]
        result = {"module_id": module_id, "status": "failed", "input_format": src.suffix.lower()}
        try:
            if not src.is_file():
                raise FileNotFoundError("missing .tirb or compatibility .ir.json: %s" % module_id)
            if src.suffix.lower() == ".tirb":
                from tirb.io import load_document
                doc = load_document(src)
            else:
                doc = json.loads(src.read_text(encoding="utf-8"))
            expected = expected_hashes.get(module_id)
            result.update(compile_document(
                doc, dst, expected_sha256=expected
            ))
            if expected is not None:
                result["expected_sha256"] = expected
                result["hash_matches_expected"] = result["sha256"] == expected
        except Exception as exc:
            result["error"] = "%s: %s" % (type(exc).__name__, exc)
        results.append(result)
    backend_counts = {}
    for item in results:
        backend = item.get("backend", "failed")
        backend_counts[backend] = backend_counts.get(backend, 0) + 1
    return {
        "compiler": "Canonical IR v1 -> Native TXT",
        "backend": "semantic_writer_v1",
        "semantic_writer_modules": sorted(SEMANTIC_WRITERS),
        "backend_counts": backend_counts,
        "total_modules": len(results),
        "compiled": sum(x["status"] in ("byte_identical", "compiled") for x in results),
        "failed": sum(x["status"] not in ("byte_identical", "compiled") for x in results),
        "modules": results,
    }


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Compile Canonical IR v1 modules to Native TXT")
    parser.add_argument("--ir-dir", default=str(IR_ROOT / "build" / "txt_to_ir_v1_all"))
    parser.add_argument("--output-dir", default=str(IR_ROOT / "build" / "ir_to_native_txt_roundtrip"))
    parser.add_argument("--native-dir", default=str(IR_ROOT / "recovered" / "native_inputs"),
                        help="optional Native TXT directory used as SHA-256 acceptance baseline")
    parser.add_argument("--report", default=None, help="optional JSON report path")
    args = parser.parse_args(argv)

    expected = {}
    native_dir = Path(args.native_dir) if args.native_dir else None
    if native_dir and native_dir.is_dir():
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        for entry in registry["modules"]:
            source = native_dir / entry["txt_file"]
            if source.is_file():
                expected[entry["module_id"]] = hashlib.sha256(source.read_bytes()).hexdigest()
    report = compile_directory(args.ir_dir, args.output_dir, expected_hashes=expected)
    report["acceptance_baseline"] = str(native_dir) if expected else None
    report["expected_hashes_loaded"] = len(expected)
    report_path = Path(args.report) if args.report else Path(args.output_dir) / "run_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "total_modules": report["total_modules"],
        "compiled": report["compiled"],
        "failed": report["failed"],
        "expected_hashes_loaded": len(expected),
        "report": str(report_path),
    }, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 and (not expected or report["compiled"] == len(expected)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
