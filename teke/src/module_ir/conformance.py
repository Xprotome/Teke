# -*- coding: utf-8 -*-
"""Per-module conformance rules for the schema-driven generic surface.

The generic renderer handles structure; this module handles the parts that need
domain knowledge:

* Draft 0.3 field names (`flag` singular, `master_flag`, `speaker`, ...);
* packed flag decoding (`acf_*`, `amf_*`, `arf_*`, `mnf_*`, `ff_*`, `sokf_*`,
  `psf_*`, `prsntf_*`, `mtf_*`, `mcn_*`);
* value codecs (dialog speaker, faction colour, mesh resource names);
* structural views for modules whose IR shape differs from the Draft syntax
  (animations sequences, game-menu options, mesh vectors, spawn records, ...).

Everything here is reversible: ``VIEW_FROM_IR`` maps IR semantic to a Teke view
and ``IR_FROM_VIEW`` maps the parsed view back to the exact IR semantic.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from . import constants

# --------------------------------------------------------------------------
# tokens
# --------------------------------------------------------------------------


class Raw(str):
    """A bare Teke token that must not be quoted or resolved as a reference."""


class FlagTokens(list):
    """Decoded flag tokens; rendered with ``field |= ...``."""


SCENE_FLAG_NAMES = {
    "sf_indoors", "sf_force_skybox", "sf_generate", "sf_randomize",
    "sf_auto_entry_points", "sf_no_horses", "sf_muddy_water",
}
SOUND_FLAG_NAMES = {
    "sf_2d", "sf_looping", "sf_start_at_random_pos", "sf_stream_from_hd",
    "sf_always_send_via_network",
} | {"sf_priority_%d" % i for i in range(1, 16)} | {"sf_vol_%d" % i for i in range(1, 16)}
MUSIC_FLAG_NAMES = {
    "mtf_culture_1", "mtf_culture_2", "mtf_culture_3", "mtf_culture_4",
    "mtf_culture_5", "mtf_culture_6", "mtf_culture_all", "mtf_looping",
    "mtf_start_immediately", "mtf_persist_until_finished", "mtf_module_track",
} | {"mtf_sit_%s" % name for name in (
    "tavern", "fight", "multiplayer_fight", "ambushed", "town",
    "town_infiltrate", "killed", "travel", "arena", "siege", "night", "day",
    "encounter_hostile", "main_title", "victorious", "feast",
)}
MISSION_FLAG_NAMES = {
    "mtf_arena_fight", "mtf_team_fight", "mtf_battle_mode",
    "mtf_commit_casualties", "mtf_no_blood", "mtf_synch_inventory",
}
EXPLICIT_DOMAINS = {
    "scene_flags": SCENE_FLAG_NAMES,
    "sound_flags": SOUND_FLAG_NAMES,
    "music_flags": MUSIC_FLAG_NAMES,
    "mission_flags": MISSION_FLAG_NAMES,
}


class _Domain:
    def __init__(self, prefix: str, names=None) -> None:
        self.prefix = prefix
        all_values = constants.load()
        if names is None:
            table = {
                name: value
                for name, value in constants.by_prefix(prefix).items()
                if isinstance(value, int) and not name.endswith(("_mask", "_bits"))
            }
        else:
            table = {
                name: all_values[name]
                for name in names
                if isinstance(all_values.get(name), int) and not isinstance(all_values.get(name), bool)
            }
        self.by_name = table
        self.by_value = {}
        for name, value in sorted(table.items()):
            self.by_value.setdefault(value, name)
        self.bits = {
            value: name
            for name, value in table.items()
            if value and (value & (value - 1)) == 0
        }


_DOMAINS: Dict[str, _Domain] = {}


def _domain(key: str) -> _Domain:
    if key not in _DOMAINS:
        names = EXPLICIT_DOMAINS.get(key)
        prefix = {"scene_flags": "sf_", "sound_flags": "sf_", "music_flags": "mtf_", "mission_flags": "mtf_"}.get(key, key)
        _DOMAINS[key] = _Domain(prefix, names)
    return _DOMAINS[key]


def decode_flags(prefix: str, value: int) -> FlagTokens:
    domain = _domain(prefix)
    tokens: List[str] = []
    remaining = value

    if prefix == "amf_":
        priority = remaining & 0xFFF
        if priority:
            name = domain.by_value.get(priority)
            tokens.append(name if name else "0x%x" % priority)
            remaining &= ~0xFFF
    elif prefix == "arf_":
        blend = remaining & 0xFF
        if blend:
            name = domain.by_value.get(blend)
            if name and name.startswith("arf_blend_in_"):
                tokens.append(name)
                remaining &= ~0xFF
    elif prefix == "acf_" and remaining & 0xFF000000:
        tokens.append("acf_anim_length(%d)" % (remaining >> 24))
        remaining &= ~0xFF000000
    elif prefix == "ff_" and remaining & 0xFF00:
        tokens.append("max_player_rating(%d)" % ((remaining >> 8) & 0xFF))
        remaining &= ~0xFF00
    elif prefix == "sf_":
        priority = (remaining >> 4) & 0xF
        if priority:
            tokens.append("sf_priority_%d" % priority)
            remaining &= ~0xF0
        volume = (remaining >> 8) & 0xF
        if volume:
            tokens.append("sf_vol_%d" % volume)
            remaining &= ~0xF00
    elif prefix == "sokf_":
        type_value = remaining & 0xFF
        if type_value:
            name = domain.by_value.get(type_value)
            if name and name.startswith("sokf_type_"):
                tokens.append(name)
                remaining &= ~0xFF

    # exact enum values win over bit decomposition (psf_billboard_* etc.)
    while remaining:
        name = domain.by_value.get(remaining)
        if name and remaining not in domain.bits:
            tokens.append(name)
            remaining = 0
            break
        matched = False
        for bit, bit_name in sorted(domain.bits.items()):
            if remaining & bit == bit:
                tokens.append(bit_name)
                remaining &= ~bit
                matched = True
                break
        if not matched:
            tokens.append("0x%x" % remaining)
            break
    return FlagTokens(tokens)


def encode_flags(prefix: str, value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    domain = _domain(prefix)
    total = 0
    for token in value:
        token = str(token).strip()
        if not token:
            continue
        if token.lower().startswith("0x"):
            total |= int(token, 16)
            continue
        match = re.fullmatch(r"acf_anim_length\((\d+)\)", token)
        if match:
            total |= int(match.group(1)) << 24
            continue
        match = re.fullmatch(r"max_player_rating\((\d+)\)", token)
        if match:
            total |= (int(match.group(1)) & 0xFF) << 8
            continue
        total |= domain.by_name.get(token, 0)
    return total


# --------------------------------------------------------------------------
# dialog speaker
# --------------------------------------------------------------------------

_DIALOG_BASE = {
    "anyone": 0xFFF,
    "plyr": 0x10000,
    "party_tpl": 0x20000,
    "auto_proceed": 0x40000,
    "multi_line": 0x80000,
}
_DIALOG_REPEAT = {
    "repeat_for_factions": 0x1000,
    "repeat_for_parties": 0x2000,
    "repeat_for_troops": 0x3000,
    "repeat_for_100": 0x4000,
    "repeat_for_1000": 0x5000,
}


def decode_speaker(value: int, troop_name: Callable[[int], str]) -> Raw:
    parts: List[str] = []
    low = value & 0xFFF
    if low == 0xFFF:
        parts.append("anyone")
    elif low:
        parts.append(troop_name(low))
    repeat = value & 0x7000
    if repeat:
        name = next((n for n, v in _DIALOG_REPEAT.items() if v == repeat), None)
        if name:
            parts.append(name)
    for name in ("plyr", "party_tpl", "auto_proceed", "multi_line"):
        if value & _DIALOG_BASE[name]:
            parts.append(name)
    other = value >> 20
    if other:
        parts.append("other(%s)" % troop_name(other))
    return Raw("|".join(parts) if parts else str(value))


def encode_speaker(token: Any, troop_index: Callable[[str], int]) -> int:
    token = str(token)
    total = 0
    for part in token.split("|"):
        part = part.strip()
        if not part:
            continue
        if part in _DIALOG_BASE:
            total |= _DIALOG_BASE[part]
            continue
        if part in _DIALOG_REPEAT:
            total |= _DIALOG_REPEAT[part]
            continue
        match = re.fullmatch(r"other\((\w+)\)", part)
        if match:
            total |= troop_index(match.group(1)) << 20
            continue
        total |= troop_index(part) & 0xFFF
    return total


# --------------------------------------------------------------------------
# structural views
# --------------------------------------------------------------------------


def _argb(value: int):
    alpha = round(((value >> 24) & 0xFF) / 255.0, 3)
    return [alpha, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF]


def _argb_value(sequence):
    alpha, red, green, blue = sequence
    alpha_byte = round(float(alpha) * 255) if float(alpha) <= 1.0 else int(alpha)
    return ((alpha_byte & 0xFF) << 24) | ((int(red) & 0xFF) << 16) | ((int(green) & 0xFF) << 8) | (int(blue) & 0xFF)


def _raw(value: Any) -> Raw:
    return Raw(str(value))


def _animations_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    sequences = []
    for frame in payload.get("frames") or []:
        sequences.append(
            {
                "duration": frame.get("duration"),
                "resource": _raw(frame.get("animation_name")),
                "start_frame": frame.get("start_frame"),
                "end_frame": frame.get("end_frame"),
                "flag": decode_flags("arf_", int(frame.get("flags") or 0)),
                "field_6": frame.get("blend_in"),
                "field_7": list(frame.get("offset") or []),
                "field_8": frame.get("weight"),
            }
        )
    return {
        "flag": int(payload.get("flags") or 0),
        "master_flag": int(payload.get("priority") or 0),
        "sequences": sequences,
    }


def _animations_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    frames = []
    for sequence in view.get("sequences") or []:
        frames.append(
            {
                "duration": sequence.get("duration"),
                "animation_name": str(sequence.get("resource")),
                "start_frame": sequence.get("start_frame"),
                "end_frame": sequence.get("end_frame"),
                "flags": encode_flags("arf_", sequence.get("flag") or []),
                "blend_in": sequence.get("field_6"),
                "offset": list(sequence.get("field_7") or []),
                "weight": sequence.get("field_8"),
            }
        )
    return {
        "payload": {
            "flags": encode_flags("acf_", view.get("flag") or []),
            "priority": encode_flags("amf_", view.get("master_flag") or []),
            "frames": frames,
        }
    }


def _dialogs_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    # speaker needs the troop table; handled by the generic layer via a hook.
    return {
        "speaker": semantic.get("partner"),
        "start_state": semantic.get("input_state"),
        "conditions": semantic.get("conditions") or [],
        "text": semantic.get("text"),
        "end_state": semantic.get("output_state"),
        "consequences": semantic.get("consequences") or [],
        "voice_over": semantic.get("voice_over"),
    }


def _dialogs_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "partner": view.get("speaker"),
        "input_state": view.get("start_state"),
        "conditions": view.get("conditions") or [],
        "text": view.get("text"),
        "output_state": view.get("end_state"),
        "consequences": view.get("consequences") or [],
        "voice_over": view.get("voice_over"),
    }


def _game_menus_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    options: Dict[str, Any] = {}
    seen: Dict[str, int] = {}
    for option in semantic.get("options") or []:
        option_id = str(option.get("id"))
        seen[option_id] = seen.get(option_id, 0) + 1
        key = option_id if seen[option_id] == 1 else "%s.%d" % (option_id, seen[option_id] - 1)
        entry = {
            "conditions": option.get("conditions") or [],
            "text": option.get("text"),
            "consequences": option.get("consequences") or [],
        }
        door = option.get("door")
        if door and door != ".":
            entry["door"] = door
        options[key] = entry
    flags = int(semantic.get("flags") or 0)
    view = {
        "flag": flags & 0xFFFFFFFF,
        "text": semantic.get("text"),
        "mesh": semantic.get("mesh"),
        "operations": semantic.get("operations") or [],
        **options,
    }
    if flags >> 32:
        view["text_color"] = _argb(flags >> 32)
    return view


def _game_menus_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    options = []
    for key, value in view.items():
        if not key.startswith("mno_"):
            continue
        option_id = re.sub(r"\.\d+$", "", key) if re.search(r"\.\d+$", key) else key
        options.append(
            {
                "id": option_id,
                "conditions": value.get("conditions") or [],
                "text": value.get("text"),
                "consequences": value.get("consequences") or [],
                "door": value.get("door", "."),
            }
        )
    flags = encode_flags("mnf_", view.get("flag") or []) & 0xFFFFFFFF
    color = view.get("text_color") or 0
    if isinstance(color, list):
        flags |= _argb_value(color) << 32
    else:
        flags |= (int(str(color), 0) if not isinstance(color, int) else color) << 32
    return {
        "flags": flags,
        "text": view.get("text"),
        "mesh": view.get("mesh"),
        "operations": view.get("operations") or [],
        "options": options,
    }


def _meshes_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    transform = list(payload.get("transform_values") or [0.0] * 9)
    return {
        "flag": int(payload.get("flags") or 0),
        "resource": _raw(payload.get("resource_name") or ""),
        "offset": transform[0:3],
        "rotation": transform[3:6],
        "scale": transform[6:9],
    }


def _meshes_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    transform = list(view.get("offset") or [0.0, 0.0, 0.0])
    transform += list(view.get("rotation") or [0.0, 0.0, 0.0])
    transform += list(view.get("scale") or [1.0, 1.0, 1.0])
    return {
        "payload": {
            "flags": int(view.get("flag") or 0),
            "resource_name": str(view.get("resource")),
            "transform_values": transform,
        }
    }


def _outer_terrain(value):
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return value


def _scenes_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    bounds = list(payload.get("bounds") or [0.0, 0.0, 0.0, 0.0])
    return {
        "name": payload.get("display_name_encoded"),
        "flag": int(payload.get("flags") or 0),
        "terrain": payload.get("terrain"),
        "indoor_mesh": _raw(payload.get("wall_mesh") or "none"),
        "min_position": bounds[0:2],
        "max_position": bounds[2:4],
        "water_level": payload.get("water_level"),
        "terrain_code": payload.get("compiled_hex_data"),
        "passages": payload.get("passages") or [],
        "chest_troops": list(payload.get("chest_troop_indices") or []),
        "outer_terrain": _outer_terrain(payload.get("outer_terrain")),
    }


def _scenes_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "payload": {
            "display_name_encoded": view.get("name"),
            "flags": encode_flags("scene_flags", view.get("flag") or []),
            "terrain": view.get("terrain"),
            "wall_mesh": str(view.get("indoor_mesh")),
            "bounds": list(view.get("min_position") or [0.0, 0.0]) + list(view.get("max_position") or [0.0, 0.0]),
            "water_level": view.get("water_level"),
            "compiled_hex_data": view.get("terrain_code"),
            "passages": view.get("passages") or [],
            "chest_troop_indices": list(view.get("chest_troops") or []),
            "outer_terrain": str(view.get("outer_terrain")),
        }
    }


def _mission_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    groups = []
    for group in semantic.get("groups") or []:
        fields = list(group.get("fields") or [0, 0, 0, 0, 0])
        groups.append(
            {
                "entry_no": fields[0] if len(fields) > 0 else 0,
                "spawn_flag": fields[1] if len(fields) > 1 else 0,
                "alter_flag": fields[2] if len(fields) > 2 else 0,
                "ai_flag": fields[3] if len(fields) > 3 else 0,
                "troop_count": fields[4] if len(fields) > 4 else 0,
                "equipment": list(group.get("item_override_indices") or []),
            }
        )
    triggers = []
    for trigger in semantic.get("triggers") or []:
        triggers.append(
            {
                "check_interval": trigger.get("check_interval"),
                "delay_interval": trigger.get("delay"),
                "rearm_interval": trigger.get("rearm_interval"),
                "conditions": trigger.get("conditions") or [],
                "consequences": trigger.get("consequences") or [],
            }
        )
    return {
        "flag": int(semantic.get("flags") or 0),
        "mission_type": semantic.get("mission_types"),
        "description": semantic.get("description"),
        "spawn_records": groups,
        "triggers": triggers,
    }


def _mission_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    groups = []
    for group in view.get("spawn_records") or []:
        groups.append(
            {
                "fields": [
                    group.get("entry_no", 0),
                    group.get("spawn_flag", 0),
                    group.get("alter_flag", 0),
                    group.get("ai_flag", 0),
                    group.get("troop_count", 0),
                ],
                "item_override_indices": list(group.get("equipment") or []),
            }
        )
    triggers = []
    for trigger in view.get("triggers") or []:
        triggers.append(
            {
                "check_interval": trigger.get("check_interval"),
                "delay": trigger.get("delay_interval"),
                "rearm_interval": trigger.get("rearm_interval"),
                "conditions": trigger.get("conditions") or [],
                "consequences": trigger.get("consequences") or [],
            }
        )
    return {
        "flags": int(view.get("flag") or 0),
        "mission_types": view.get("mission_type"),
        "description": view.get("description"),
        "groups": groups,
        "triggers": triggers,
    }


def _simple_trigger_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    return {"interval": semantic.get("interval"), "consequences": semantic.get("operations") or []}


def _simple_trigger_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {"interval": view.get("interval"), "operations": view.get("consequences") or []}


def _tracks_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    return {
        "file": payload.get("filename"),
        "flag": int(payload.get("flags") or 0),
        "continue_flag": int(payload.get("compiled_flags") or 0),
    }


def _tracks_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "payload": {
            "filename": view.get("file"),
            "flags": encode_flags("mtf_", view.get("flag") or []),
            "compiled_flags": encode_flags("mtf_", view.get("continue_flag") or []),
        }
    }


def _interval_token(value: Any) -> Any:
    if not isinstance(value, (int, float)):
        return value
    table = {
        name: number
        for name, number in constants.by_prefix("ti_", integer_only=False).items()
        if isinstance(number, (int, float))
    }
    for name, number in table.items():
        if float(number) == float(value):
            return _raw(name)
    return value


def _presentations_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    triggers = []
    for trigger in semantic.get("triggers") or []:
        triggers.append(
            {
                "event": _interval_token(trigger.get("interval")),
                "consequences": trigger.get("operations") or [],
            }
        )
    return {
        "flag": int(semantic.get("flags") or 0),
        "background_mesh": semantic.get("background_mesh"),
        "triggers": triggers,
    }


def _presentations_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    triggers = []
    for trigger in view.get("triggers") or []:
        event = trigger.get("event")
        if isinstance(event, str) and not isinstance(event, (int, float)):
            number = constants.value_of(str(event)) if str(event).startswith("ti_") else None
            interval = float(number) if isinstance(number, (int, float)) else event
        else:
            interval = event
        triggers.append({"interval": interval, "operations": trigger.get("consequences") or []})
    return {
        "flags": encode_flags("prsntf_", view.get("flag") or []),
        "background_mesh": view.get("background_mesh"),
        "triggers": triggers,
    }


def _postfx_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    groups = list(payload.get("parameter_groups") or [[], [], []])
    hdr = groups[0] if len(groups) > 0 else []
    bloom = groups[1] if len(groups) > 1 else []
    light = groups[2] if len(groups) > 2 else []
    return {
        "flag": int(payload.get("flags") or 0),
        "tonemap_operator": payload.get("tonemap_operator"),
        "HDR": {
            "Range": hdr[0] if len(hdr) > 0 else 0.0,
            "ExpScale": hdr[1] if len(hdr) > 1 else 0.0,
            "LumAvgScale": hdr[2] if len(hdr) > 2 else 0.0,
            "LumMaxScale": hdr[3] if len(hdr) > 3 else 0.0,
        },
        "Bloom": {
            "BPThresh": bloom[0] if len(bloom) > 0 else 0.0,
            "BPPostPow": bloom[1] if len(bloom) > 1 else 0.0,
            "BlurStr": bloom[2] if len(bloom) > 2 else 0.0,
            "BlurAmt": bloom[3] if len(bloom) > 3 else 0.0,
        },
        "light": {
            "AmbCoef": light[0] if len(light) > 0 else 0.0,
            "SunCoef": light[1] if len(light) > 1 else 0.0,
            "SpecCoef": light[2] if len(light) > 2 else 0.0,
            "Rsvd": light[3] if len(light) > 3 else 0.0,
        },
    }


def _postfx_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    hdr = view.get("HDR") or {}
    bloom = view.get("Bloom") or {}
    light = view.get("light") or {}
    return {
        "payload": {
            "flags": int(view.get("flag") or 0),
            "tonemap_operator": view.get("tonemap_operator"),
            "parameter_groups": [
                [hdr.get("Range"), hdr.get("ExpScale"), hdr.get("LumAvgScale"), hdr.get("LumMaxScale")],
                [bloom.get("BPThresh"), bloom.get("BPPostPow"), bloom.get("BlurStr"), bloom.get("BlurAmt")],
                [light.get("AmbCoef"), light.get("SunCoef"), light.get("SpecCoef"), light.get("Rsvd")],
            ],
        }
    }


def _particles_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    keys = payload.get("color_scale_keys") or {}

    def pair(name: str) -> Any:
        value = keys.get(name) or [[0.0, 0.0], [0.0, 0.0]]
        return value

    red, green, blue = pair("red"), pair("green"), pair("blue")
    return {
        "flag": int(payload.get("flags") or 0),
        "name": _raw(payload.get("mesh") or ""),
        "numps": payload.get("particle_count"),
        "life": payload.get("lifetime"),
        "damping": payload.get("damping"),
        "gravity": payload.get("gravity"),
        "turb": {
            "turb_size": payload.get("turbulence_size"),
            "turb_str": payload.get("turbulence_weight"),
        },
        "alpha": pair("alpha"),
        "rgb_time": [
            [red[0][0], green[0][0], blue[0][0]],
            [red[1][0], green[1][0], blue[1][0]],
        ],
        "rgb_magn": [
            [red[0][1], green[0][1], blue[0][1]],
            [red[1][1], green[1][1], blue[1][1]],
        ],
        "scale": pair("scale"),
        "emit": {
            "size": payload.get("emission_box_size"),
            "velocity": payload.get("emission_velocity"),
            "randomness": payload.get("emission_randomness"),
        },
        "rotation": {
            "speed": payload.get("angular_speed"),
            "damping": payload.get("angular_damping"),
        },
    }


def _particles_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    rgb_time = view.get("rgb_time") or [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    rgb_magn = view.get("rgb_magn") or [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    keys = {
        "alpha": view.get("alpha"),
        "red": [[rgb_time[0][0], rgb_magn[0][0]], [rgb_time[1][0], rgb_magn[1][0]]],
        "green": [[rgb_time[0][1], rgb_magn[0][1]], [rgb_time[1][1], rgb_magn[1][1]]],
        "blue": [[rgb_time[0][2], rgb_magn[0][2]], [rgb_time[1][2], rgb_magn[1][2]]],
        "scale": view.get("scale"),
    }
    turb = view.get("turb") or {}
    emit = view.get("emit") or {}
    rotation = view.get("rotation") or {}
    return {
        "payload": {
            "flags": encode_flags("psf_", view.get("flag") or []),
            "mesh": str(view.get("name")),
            "particle_count": view.get("numps"),
            "lifetime": view.get("life"),
            "damping": view.get("damping"),
            "gravity": view.get("gravity"),
            "turbulence_size": turb.get("turb_size"),
            "turbulence_weight": turb.get("turb_str"),
            "color_scale_keys": keys,
            "emission_box_size": emit.get("size"),
            "emission_velocity": emit.get("velocity"),
            "emission_randomness": emit.get("randomness"),
            "angular_speed": rotation.get("speed"),
            "angular_damping": rotation.get("damping"),
        }
    }


def _simple_trigger_list(triggers: Any) -> List[Dict[str, Any]]:
    result = []
    for trigger in triggers or []:
        result.append(
            {
                "interval": trigger.get("interval"),
                "consequences": trigger.get("operations") or [],
            }
        )
    return result


def _scene_props_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    return {
        "flag": int(payload.get("flags") or 0),
        "mesh": _raw(payload.get("mesh") or "0"),
        "hitpoints": payload.get("hitpoints"),
        "name": payload.get("name"),
        "triggers": _simple_trigger_list(payload.get("triggers")),
    }


def _scene_props_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "payload": {
            "flags": encode_flags("sokf_", view.get("flag") or []),
            "hitpoints": view.get("hitpoints"),
            "name": view.get("name"),
            "mesh": str(view.get("mesh")),
            "triggers": [
                {"interval": item.get("interval"), "operations": item.get("consequences") or []}
                for item in view.get("triggers") or []
            ],
        }
    }


def _map_icons_view(semantic: Mapping[str, Any]) -> Dict[str, Any]:
    payload = semantic.get("payload") or {}
    mesh = payload.get("mesh") or ""
    if not isinstance(mesh, dict):
        mesh = _raw(mesh)
    return {
        "flag": int(payload.get("flags") or 0),
        "mesh": mesh,
        "scale": payload.get("scale"),
        "frame": payload.get("frame"),
        "offset": list(payload.get("offset") or []),
        "triggers": _simple_trigger_list(payload.get("triggers")),
    }


def _map_icons_ir(view: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "payload": {
            "flags": encode_flags("mcn_", view.get("flag") or []),
            "mesh": view.get("mesh") if isinstance(view.get("mesh"), dict) else str(view.get("mesh")),
            "scale": view.get("scale"),
            "frame": view.get("frame"),
            "offset": list(view.get("offset") or []),
            "triggers": [
                {"interval": item.get("interval"), "operations": item.get("consequences") or []}
                for item in view.get("triggers") or []
            ],
        }
    }


VIEW_FROM_IR: Dict[str, Callable[[Mapping[str, Any]], Dict[str, Any]]] = {
    "animations": _animations_view,
    "dialogs": _dialogs_view,
    "game_menus": _game_menus_view,
    "meshes": _meshes_view,
    "scenes": _scenes_view,
    "mission_templates": _mission_view,
    "simple_triggers": _simple_trigger_view,
    "tracks": _tracks_view,
    "scene_props": _scene_props_view,
    "map_icons": _map_icons_view,
    "presentations": _presentations_view,
    "postfx_params": _postfx_view,
    "particle_systems": _particles_view,
}

IR_FROM_VIEW: Dict[str, Callable[[Mapping[str, Any]], Dict[str, Any]]] = {
    "animations": _animations_ir,
    "dialogs": _dialogs_ir,
    "game_menus": _game_menus_ir,
    "meshes": _meshes_ir,
    "scenes": _scenes_ir,
    "mission_templates": _mission_ir,
    "simple_triggers": _simple_trigger_ir,
    "tracks": _tracks_ir,
    "scene_props": _scene_props_ir,
    "map_icons": _map_icons_ir,
    "presentations": _presentations_ir,
    "postfx_params": _postfx_ir,
    "particle_systems": _particles_ir,
}

FLAG_FIELDS: Dict[str, Dict[str, str]] = {
    "animations": {"flag": "acf_", "master_flag": "amf_"},
    "game_menus": {"flag": "mnf_"},
    "map_icons": {"flag": "mcn_"},
    "scene_props": {"flag": "sokf_"},
    "particle_systems": {"flag": "psf_"},
    "presentations": {"flag": "prsntf_"},
    "tracks": {"flag": "mtf_", "continue_flag": "mtf_"},
    "skins": {"flag": "skf_"},
}

# Modules whose generic `flags` field is renamed to `flag` without a decoder.
RENAME_ONLY = frozenset(("postfx_params",))


# --------------------------------------------------------------------------
# second-pass conformance (mission/presentation/skin/tableau/particles)
# --------------------------------------------------------------------------


class Rows(list):
    """A list of positional rows; rendered as an indented block of rows."""


def _decode_mission_flag(value: int):
    tokens = list(decode_flags("mission_flags", value & 0xFFF))
    xsize_value = (value >> 12) & 0x3FF
    ysize_value = (value >> 22) & 0x3FF
    if xsize_value:
        tokens.append("xsize(%d)" % xsize_value)
    if ysize_value:
        tokens.append("ysize(%d)" % ysize_value)
    return FlagTokens(tokens)


def _encode_mission_flag(value):
    if isinstance(value, int):
        return value
    total = encode_flags("mission_flags", value) & 0xFFF
    for token in value:
        token = str(token)
        match = re.fullmatch(r"xsize\((\d+)\)", token)
        if match:
            total |= (int(match.group(1)) & 0x3FF) << 12
        match = re.fullmatch(r"ysize\((\d+)\)", token)
        if match:
            total |= (int(match.group(1)) & 0x3FF) << 22
    return total


def _decode_ai_flag(value: int):
    tokens = []
    group = value & 0xF
    if group:
        tokens.append("aif_group(%d)" % group)
    if value & 0x10:
        tokens.append("aif_start_alarmed")
    rest = value & ~0x1F
    if rest:
        tokens.append("0x%x" % rest)
    return FlagTokens(tokens)


def _encode_ai_flag(value):
    if isinstance(value, int):
        return value
    total = 0
    for token in value:
        token = str(token)
        if token == "aif_start_alarmed":
            total |= 0x10
            continue
        match = re.fullmatch(r"aif_group\((\d+)\)", token)
        if match:
            total |= int(match.group(1)) & 0xF
            continue
        if token.lower().startswith("0x"):
            total |= int(token, 16)
    return total


def _flag(value, key):
    return decode_flags(key, value) if isinstance(value, int) else value


def _mission_view(semantic):
    groups = []
    for group in semantic.get("groups") or []:
        fields = list(group.get("fields") or [0, 0, 0, 0, 0])
        groups.append(
            {
                "entry_no": fields[0] if len(fields) > 0 else 0,
                "spawn_flag": _flag(fields[1] if len(fields) > 1 else 0, "mtef_"),
                "alter_flag": _flag(fields[2] if len(fields) > 2 else 0, "af_"),
                "ai_flag": _decode_ai_flag(fields[3] if len(fields) > 3 else 0),
                "troop_count": fields[4] if len(fields) > 4 else 0,
                "equipment": list(group.get("item_override_indices") or []),
            }
        )
    triggers = []
    for trigger in semantic.get("triggers") or []:
        triggers.append(
            {
                "check_interval": trigger.get("check_interval"),
                "delay_interval": trigger.get("delay"),
                "rearm_interval": trigger.get("rearm_interval"),
                "conditions": trigger.get("conditions") or [],
                "consequences": trigger.get("consequences") or [],
            }
        )
    return {
        "flag": _decode_mission_flag(int(semantic.get("flags") or 0)),
        "mission_type": semantic.get("mission_types"),
        "description": semantic.get("description"),
        "spawn_records": groups,
        "triggers": triggers,
    }


def _mission_ir(view):
    groups = []
    for group in view.get("spawn_records") or []:
        groups.append(
            {
                "fields": [
                    group.get("entry_no", 0),
                    encode_flags("mtef_", group.get("spawn_flag") or []),
                    encode_flags("af_", group.get("alter_flag") or []),
                    _encode_ai_flag(group.get("ai_flag") or []),
                    group.get("troop_count", 0),
                ],
                "item_override_indices": list(group.get("equipment") or []),
            }
        )
    triggers = []
    for trigger in view.get("triggers") or []:
        triggers.append(
            {
                "check_interval": trigger.get("check_interval"),
                "delay": trigger.get("delay_interval"),
                "rearm_interval": trigger.get("rearm_interval"),
                "conditions": trigger.get("conditions") or [],
                "consequences": trigger.get("consequences") or [],
            }
        )
    return {
        "flags": _encode_mission_flag(view.get("flag") or []),
        "mission_types": view.get("mission_type"),
        "description": view.get("description"),
        "groups": groups,
        "triggers": triggers,
    }


def _presentation_key(event):
    name = str(event)
    if name.startswith("ti_on_presentation_"):
        return "on_" + name[len("ti_on_presentation_"):]
    return name


def _presentations_view(semantic):
    triggers = {}
    seen = {}
    for trigger in semantic.get("triggers") or []:
        event = _interval_token(trigger.get("interval"))
        key = _presentation_key(event)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key = "%s.%d" % (key, seen[key] - 1)
        triggers[key] = {
            "event": event,
            "consequences": trigger.get("operations") or [],
        }
    return {
        "flag": int(semantic.get("flags") or 0),
        "background_mesh": semantic.get("background_mesh"),
        "triggers": triggers,
    }


def _presentations_ir(view):
    triggers = []
    for key, value in (view.get("triggers") or {}).items():
        event = value.get("event")
        if isinstance(event, str) and event.startswith("ti_"):
            number = constants.value_of(str(event))
            interval = float(number) if isinstance(number, (int, float)) else event
        else:
            interval = event
        triggers.append({"interval": interval, "operations": value.get("consequences") or []})
    return {
        "flags": encode_flags("prsntf_", view.get("flag") or []),
        "background_mesh": view.get("background_mesh"),
        "triggers": triggers,
    }


def _skin_texture(entry):
    if not isinstance(entry, dict):
        return entry
    result = dict(entry)
    if isinstance(result.get("color"), int) and 0 <= result["color"] <= 0xFFFFFFFF:
        result["color"] = _argb(result["color"])
    if isinstance(result.get("hair_colors"), list):
        result["hair_colors"] = [
            _argb(value) if isinstance(value, int) and 0 <= value <= 0xFFFFFFFF else value
            for value in result["hair_colors"]
        ]
    return result


def _skin_texture_ir(entry):
    if not isinstance(entry, dict):
        return entry
    result = dict(entry)
    if isinstance(result.get("color"), list):
        result["color"] = _argb_value(result["color"])
    if isinstance(result.get("hair_colors"), list):
        result["hair_colors"] = [
            _argb_value(value) if isinstance(value, list) else value
            for value in result["hair_colors"]
        ]
    return result


def _skins_view(semantic):
    payload = semantic.get("payload") or {}
    body = list(payload.get("body_meshes") or ["", "", ""])
    face_keys = {}
    for entry in payload.get("face_keys") or []:
        face_keys[str(entry.get("id"))] = {
            "eg_id": entry.get("min"),
            "flag": entry.get("max"),
            "clamp": [entry.get("min_value"), entry.get("max_value")],
            "label": entry.get("label_encoded"),
        }
    view = {
        "flag": int(payload.get("flags") or 0),
        "body_mesh": _raw(body[0] if len(body) > 0 else ""),
        "calf_mesh": _raw(body[1] if len(body) > 1 else ""),
        "hand_mesh": _raw(body[2] if len(body) > 2 else ""),
        "head_mesh": _raw(payload.get("head_mesh") or ""),
        "face_keys": face_keys,
        "hair_meshes": [_raw(x) for x in payload.get("hair_meshes") or []],
        "beard_meshes": [_raw(x) for x in payload.get("beard_meshes") or []],
        "hair_textures": [_raw(x) for x in payload.get("hair_textures") or []],
        "beard_textures": [_raw(x) for x in payload.get("beard_textures") or []],
        "face_textures": [
            _skin_texture(entry) for entry in payload.get("face_textures") or []
        ],
        "voices": payload.get("voices") or [],
        "skeleton": _raw(payload.get("skeleton") or ""),
        "scale": payload.get("scale"),
    }
    for key in ("blood_particles",):
        if key in payload:
            view[key] = payload[key]
    if "constraints" in payload:
        view["constraints"] = [
            _skin_constraint_view(entry) for entry in payload.get("constraints") or []
        ]
    return view


def _skins_ir(view):
    face_keys = []
    for key, entry in (view.get("face_keys") or {}).items():
        face_keys.append(
            {
                "id": key,
                "min": entry.get("eg_id"),
                "max": entry.get("flag"),
                "min_value": (entry.get("clamp") or [0.0, 0.0])[0],
                "max_value": (entry.get("clamp") or [0.0, 0.0])[1],
                "label_encoded": entry.get("label"),
            }
        )
    payload = {
        "flags": encode_flags("skf_", view.get("flag") or []),
        "body_meshes": [str(view.get("body_mesh")), str(view.get("calf_mesh")), str(view.get("hand_mesh"))],
        "head_mesh": str(view.get("head_mesh")),
        "face_keys": face_keys,
        "hair_meshes": [str(x) for x in view.get("hair_meshes") or []],
        "beard_meshes": [str(x) for x in view.get("beard_meshes") or []],
        "hair_textures": [str(x) for x in view.get("hair_textures") or []],
        "beard_textures": [str(x) for x in view.get("beard_textures") or []],
        "face_textures": [
            _skin_texture_ir(entry) for entry in view.get("face_textures") or []
        ],
        "voices": view.get("voices") or [],
        "skeleton": str(view.get("skeleton")),
        "scale": view.get("scale"),
    }
    for key in ("blood_particles",):
        if key in view:
            payload[key] = view[key]
    if "constraints" in view:
        payload["constraints"] = [
            _skin_constraint_ir(entry) for entry in view.get("constraints") or []
        ]
    return {"payload": payload}


_SKIN_KEY_CACHE = None
_SKIN_COMPARE = {-1: "comp_less_than", 1: "comp_greater_than"}
_SKIN_COMPARE_REVERSE = {name: value for value, name in _SKIN_COMPARE.items()}


def _skin_keys():
    global _SKIN_KEY_CACHE
    if _SKIN_KEY_CACHE is not None:
        return _SKIN_KEY_CACHE
    import re as _re

    path = Path(__file__).resolve().parents[3] / "vendor" / "NVsource" / "module_skins.py"
    by_index = {}
    by_name = {}
    pattern = _re.compile(r"^(\w+)\s*=\s*(\d+)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if match and 0 <= int(match.group(2)) <= 26:
            name = match.group(1)
            index = int(match.group(2))
            by_index[index] = name
            by_name[name] = index
    _SKIN_KEY_CACHE = (by_index, by_name)
    return _SKIN_KEY_CACHE


def _skin_constraint_view(entry):
    by_index, _by_name = _skin_keys()
    result = dict(entry)
    comparison = entry.get("type")
    if comparison in _SKIN_COMPARE:
        result["type"] = _raw(_SKIN_COMPARE[comparison])
    pairs = []
    for pair in entry.get("pairs") or []:
        if isinstance(pair, list) and len(pair) == 2:
            pairs.append([pair[0], _raw(by_index.get(pair[1], str(pair[1])))])
        else:
            pairs.append(pair)
    result["pairs"] = pairs
    return result


def _skin_constraint_ir(entry):
    _by_index, by_name = _skin_keys()
    result = dict(entry)
    comparison = entry.get("type")
    if isinstance(comparison, str) and comparison in _SKIN_COMPARE_REVERSE:
        result["type"] = _SKIN_COMPARE_REVERSE[comparison]
    pairs = []
    for pair in entry.get("pairs") or []:
        if isinstance(pair, list) and len(pair) == 2:
            key = pair[1]
            if isinstance(key, str):
                pairs.append([pair[0], by_name.get(str(key), key)])
            else:
                pairs.append(pair)
        else:
            pairs.append(pair)
    result["pairs"] = pairs
    return result


_TABLEAU_CACHE = None


_HEADER_ARITY = None


def _header_arities():
    global _HEADER_ARITY
    if _HEADER_ARITY is not None:
        return _HEADER_ARITY
    import re as _re

    path = Path(__file__).resolve().parents[3] / "vendor" / "NVsource" / "header_operations.py"
    table = {}
    pattern = _re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*(\d+)\s*#\s*\((.*)\)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if not match:
            continue
        body = match.group(3)
        table[int(match.group(2))] = body.count(",")
    _HEADER_ARITY = table
    return table


def _tableau_catalogue():
    global _TABLEAU_CACHE
    if _TABLEAU_CACHE is not None:
        return _TABLEAU_CACHE
    import gzip
    import json

    path = Path(__file__).resolve().parents[2] / "catalogue" / "operations.json.gz"
    data = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
    arities = _header_arities()
    by_id = {}
    by_name = {}
    for name, entry in data.items():
        opcode = entry.get("opcode_header")
        records = entry.get("csv_records") or []
        arity = len(records[0].get("parameters") or []) if records else 0
        if isinstance(opcode, int):
            by_id[opcode] = (name, arities.get(opcode, arity))
            by_name[name] = opcode
    _TABLEAU_CACHE = (by_id, by_name)
    return _TABLEAU_CACHE


def _tableaus_view(semantic):
    payload = semantic.get("payload") or {}
    tokens = [str(x) for x in payload.get("compiled_tokens") or []]
    by_id, _by_name = _tableau_catalogue()
    flag = int(tokens[0]) if tokens else 0
    sample = tokens[1] if len(tokens) > 1 else ""
    width = int(tokens[2]) if len(tokens) > 2 else 0
    height = int(tokens[3]) if len(tokens) > 3 else 0
    min_x = int(tokens[4]) if len(tokens) > 4 else 0
    min_y = int(tokens[5]) if len(tokens) > 5 else 0
    max_x = int(tokens[6]) if len(tokens) > 6 else 0
    max_y = int(tokens[7]) if len(tokens) > 7 else 0
    count = int(tokens[8]) if len(tokens) > 8 else 0
    operations = []
    index = 9
    for order in range(count):
        if index + 1 >= len(tokens):
            break
        opcode = int(tokens[index])
        parameter_count = int(tokens[index + 1])
        index += 2
        name = by_id.get(opcode, ("opcode_%d" % opcode, 0))[0]
        parameters = [int(tokens[index + i]) for i in range(parameter_count) if index + i < len(tokens)]
        if name == "cur_tableau_set_background_color" and parameters:
            color = parameters[0]
            parameters[0] = _raw("0x%08X" % color if color <= 0xFFFFFFFF else "0x%X" % color)
        index += parameter_count
        operations.append({"opcode": name, "parameters": parameters, "source_order": order})
    return {
        "flag": flag,
        "sample_material": _raw(sample),
        "width": width,
        "height": height,
        "model_bounds": {"min": [min_x, min_y], "max": [max_x, max_y]},
        "operations": operations,
    }


def _tableaus_ir(view):
    _by_id, by_name = _tableau_catalogue()
    bounds = view.get("model_bounds") or {}
    minimum = bounds.get("min") or [0, 0]
    maximum = bounds.get("max") or [0, 0]
    operations = view.get("operations") or []
    tokens = [
        str(int(view.get("flag") or 0)),
        str(view.get("sample_material")),
        str(int(view.get("width") or 0)),
        str(int(view.get("height") or 0)),
        str(int(minimum[0])), str(int(minimum[1])),
        str(int(maximum[0])), str(int(maximum[1])),
        str(len(operations)),
    ]
    for operation in operations:
        name = operation.get("opcode")
        if name not in by_name:
            raise ValueError("unknown tableau operation %r" % name)
        tokens.append(str(by_name[name]))
        parameters = operation.get("parameters") or []
        tokens.append(str(len(parameters)))
        tokens.extend(str(int(p)) for p in parameters)
    return {"payload": {"compiled_tokens": tokens}}


def _rows(value):
    return Rows(value or [])


def _particles_view(semantic):
    payload = semantic.get("payload") or {}
    keys = payload.get("color_scale_keys") or {}

    def pair(name):
        return keys.get(name) or [[0.0, 0.0], [0.0, 0.0]]

    red, green, blue = pair("red"), pair("green"), pair("blue")
    return {
        "flag": int(payload.get("flags") or 0),
        "name": _raw(payload.get("mesh") or ""),
        "numps": payload.get("particle_count"),
        "life": payload.get("lifetime"),
        "damping": payload.get("damping"),
        "gravity": payload.get("gravity"),
        "turb": {
            "turb_size": payload.get("turbulence_size"),
            "turb_str": payload.get("turbulence_weight"),
        },
        "alpha": _rows(pair("alpha")),
        "rgb_time": _rows([
            [red[0][0], green[0][0], blue[0][0]],
            [red[1][0], green[1][0], blue[1][0]],
        ]),
        "rgb_magn": _rows([
            [red[0][1], green[0][1], blue[0][1]],
            [red[1][1], green[1][1], blue[1][1]],
        ]),
        "scale": _rows(pair("scale")),
        "emit": {
            "size": payload.get("emission_box_size"),
            "velocity": payload.get("emission_velocity"),
            "randomness": payload.get("emission_randomness"),
        },
        "rotation": {
            "speed": payload.get("angular_speed"),
            "damping": payload.get("angular_damping"),
        },
    }


def _particles_ir(view):
    rgb_time = list(view.get("rgb_time") or [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    rgb_magn = list(view.get("rgb_magn") or [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    keys = {
        "alpha": list(view.get("alpha") or []),
        "red": [[rgb_time[0][0], rgb_magn[0][0]], [rgb_time[1][0], rgb_magn[1][0]]],
        "green": [[rgb_time[0][1], rgb_magn[0][1]], [rgb_time[1][1], rgb_magn[1][1]]],
        "blue": [[rgb_time[0][2], rgb_magn[0][2]], [rgb_time[1][2], rgb_magn[1][2]]],
        "scale": list(view.get("scale") or []),
    }
    turb = view.get("turb") or {}
    emit = view.get("emit") or {}
    rotation = view.get("rotation") or {}
    return {
        "payload": {
            "flags": encode_flags("psf_", view.get("flag") or []),
            "mesh": str(view.get("name")),
            "particle_count": view.get("numps"),
            "lifetime": view.get("life"),
            "damping": view.get("damping"),
            "gravity": view.get("gravity"),
            "turbulence_size": turb.get("turb_size"),
            "turbulence_weight": turb.get("turb_str"),
            "color_scale_keys": keys,
            "emission_box_size": emit.get("size"),
            "emission_velocity": emit.get("velocity"),
            "emission_randomness": emit.get("randomness"),
            "angular_speed": rotation.get("speed"),
            "angular_damping": rotation.get("damping"),
        }
    }


VIEW_FROM_IR.update({
    "mission_templates": _mission_view,
    "presentations": _presentations_view,
    "skins": _skins_view,
    "tableaus": _tableaus_view,
    "particle_systems": _particles_view,
})
IR_FROM_VIEW.update({
    "mission_templates": _mission_ir,
    "presentations": _presentations_ir,
    "skins": _skins_ir,
    "tableaus": _tableaus_ir,
    "particle_systems": _particles_ir,
})
FLAG_FIELDS.update({
    "scenes": {"flag": "scene_flags"},
    "tracks": {"flag": "music_flags", "continue_flag": "music_flags"},
    "sounds": {"flag": "sound_flags"},
})
