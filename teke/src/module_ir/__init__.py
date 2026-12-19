# -*- coding: utf-8 -*-
"""Module-specific IR <-> Teke semantic adapters.

Each module profile owns its field grammar, symbol domains and IR projection:

* ``items``   — Draft 0.3 §3.1.1 (flags/capabilities/modifiers symbols, meshes,
  stats, native trigger operations, merchandise factions)
* ``strings`` — Draft 0.3 §3.3.19 (single ``text`` field, dependency-free)

Profiles implement ``emit_document(ir_doc) -> str`` and
``parse_document(text) -> ir_doc`` so the same Teke file roundtrips through
Canonical IR v1.
"""
