# -*- coding: utf-8 -*-
"""Canonical IR v1 model/constants."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

IR_VERSION = "1.0.0"
IR_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = IR_ROOT / "schemas" / "v1"
REGISTRY_PATH = SCHEMA_DIR / "module_registry.json"


@lru_cache(maxsize=1)
def registry() -> Dict[str, Any]:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def module_ids():
    return tuple(registry().get("canonical_module_ids") or [m["module_id"] for m in registry()["modules"]])


@lru_cache(maxsize=1)
def module_entries():
    return {entry["module_id"]: entry for entry in registry()["modules"]}


@lru_cache(maxsize=1)
def module_aliases():
    return dict(registry().get("module_aliases") or {})


def canonical_module_id(module_id: str) -> str:
    aliases = module_aliases()
    return aliases.get(module_id, module_id)


def schema_validator(module_id: str):
    import fastjsonschema

    schema = json.loads((SCHEMA_DIR / (module_id + ".schema.json")).read_text(encoding="utf-8"))
    return fastjsonschema.compile(schema)


def validate_document(document: Dict[str, Any], *, schema_dir: Path | None = None):
    module_id = document.get("module_id")
    if schema_dir is None:
        validator = schema_validator(str(module_id))
    else:
        import fastjsonschema

        schema = json.loads(
            (Path(schema_dir) / (str(module_id) + ".schema.json")).read_text(encoding="utf-8")
        )
        validator = fastjsonschema.compile(schema)
    validator(document)
    return document
