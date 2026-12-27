# -*- coding: utf-8 -*-
"""TIRB 0.2 storage adapter for Teke / Canonical IR v1."""
from __future__ import annotations
from functools import lru_cache
import json
from pathlib import Path
from .v02 import Catalogue, read_file, write_file, compare_json

class TIRBError(ValueError):
    pass

def _project_root(root=None):
    if root is not None:
        return Path(root).resolve()
    # .../teke/src/tirb/io.py -> project root
    return Path(__file__).resolve().parents[3]

@lru_cache(maxsize=4)
def _catalogue_cached(root_key, syntax_key):
    """Load one immutable Catalogue per project/workbook pair per process."""
    root = Path(root_key)
    syntax = Path(syntax_key)
    if not syntax.is_file():
        raise TIRBError('Teke Operation Syntax workbook not found: %s' % syntax)
    # wired by wire_config_profile.sh: env > config > 默认路径
    try:
        import sys as _sys_cfg
        if str(root / 'teke' / 'src') not in _sys_cfg.path:
            _sys_cfg.path.insert(0, str(root / 'teke' / 'src'))
        from config import resolve_profile as _resolve_profile
        profile = _resolve_profile(root)
    except Exception:
        profile = root / 'ir' / 'build' / 'operation_profile_v0.4.json.gz'
        if not profile.is_file(): profile = root / 'teke' / 'catalogue' / 'operation_profile_v0.4.json.gz'
    if not profile.is_file():
        raise TIRBError('operation_profile_v0.4.json.gz not found under ir/build or teke/catalogue')
    # --- TEKE_CATALOGUE_CANDIDATES ---
    _ops_candidates = []
    try:
        import sys as _sys_cfg
        if str(root / 'teke' / 'src') not in _sys_cfg.path:
            _sys_cfg.path.insert(0, str(root / 'teke' / 'src'))
        from config import get_config as _get_config
        _cfg_cat = _get_config(root, 'paths.catalogue')
        if _cfg_cat:
            _cp = Path(_cfg_cat)
            if not _cp.is_absolute():
                _cp = root / _cp
            _ops_candidates.append(_cp)
    except Exception:
        pass
    _ops_candidates.append(root / 'teke' / 'catalogue' / 'operations.json.gz')
    _ops_candidates.append(root / 'teke' / 'src' / 'ms' / 'data' / 'operations.json.gz')
    if not any(p.is_file() for p in _ops_candidates):
        raise TIRBError('existing operations.json.gz catalogue not found')
    return Catalogue(root, syntax)

def _catalogue(root=None, syntax_path=None):
    root = _project_root(root).resolve()
    syntax = Path(syntax_path).resolve() if syntax_path else (root / 'teke' / 'catalogue' / 'Teke_Operation_Syntax.xlsx').resolve()
    return _catalogue_cached(str(root), str(syntax))

def load_document(path, *, root=None, syntax_path=None):
    path = Path(path)
    if path.suffix.lower() == '.tirb':
        doc, _bindings = read_file(path)
        return doc
    if path.suffix.lower() == '.json':
        return json.loads(path.read_text(encoding='utf-8'))
    raise TIRBError('unsupported IR storage extension: %s' % path.suffix)

def save_document(document, path, *, root=None, syntax_path=None, block_records=64, backend="auto"):
    path = Path(path)
    if backend not in ("auto", "python", "c"):
        raise TIRBError("unknown TIRB writer backend: %s" % backend)
    if backend == "c":
        raise TIRBError("C11 TIRB writer is not yet connected to the Canonical IR object adapter")
    if path.suffix.lower() == '.tirb':
        cat = _catalogue(root, syntax_path)
        return write_file(document, path, cat, block_records=block_records)
    if path.suffix.lower() == '.json':
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return {'bytes': path.stat().st_size}
    raise TIRBError('unsupported IR storage extension: %s' % path.suffix)

@lru_cache(maxsize=4)
def _operation_code_map(root=None):
    root = _project_root(root)
    # wired by wire_config_profile.sh
    try:
        import sys as _sys_cfg
        if str(root / 'teke' / 'src') not in _sys_cfg.path:
            _sys_cfg.path.insert(0, str(root / 'teke' / 'src'))
        from config import resolve_profile as _resolve_profile
        profile_path = _resolve_profile(root)
    except Exception:
        profile_path = root / 'ir' / 'build' / 'operation_profile_v0.4.json.gz'
        if not profile_path.is_file(): profile_path = root / 'teke' / 'catalogue' / 'operation_profile_v0.4.json.gz'
    if not profile_path.is_file(): return {}
    profile = json.loads(__import__('gzip').open(profile_path, 'rt', encoding='utf-8').read())
    aliases = {}
    for definition in profile.get('operation_definitions', []):
        code = (definition.get('binding') or {}).get('numeric_code')
        canonical = definition.get('canonical_name')
        if code is None or not canonical: continue
        aliases[canonical] = (int(code), False, False, None)
        for item in definition.get('intrinsic_modifiers_by_source', []):
            name = item.get('source_name')
            mods = item.get('modifiers') or {}
            if name: aliases[name] = (int(code), bool(mods.get('negated')), bool(mods.get('this_or_next')), item.get('semantic_numeric_code'))
    return aliases

def _normalize_semantic_value(value, aliases):
    if isinstance(value, list): return [_normalize_semantic_value(item, aliases) for item in value]
    if isinstance(value, dict):
        result = {key: _normalize_semantic_value(item, aliases) for key, item in value.items()}
        opcode = value.get('opcode')
        if isinstance(opcode, str) and isinstance(value.get('parameters'), list):
            parts = opcode.split('|')
            neg = False; this_or_next = False
            while len(parts) > 1 and parts[0] in ('neg', 'this_or_next'):
                flag = parts.pop(0)
                if flag == 'neg': neg = True
                else: this_or_next = True
            info = aliases.get('|'.join(parts))
            if info is not None:
                code, intrinsic_neg, intrinsic_ton, semantic_code = info
                code = int(semantic_code) if semantic_code is not None else code
                code |= 0x80000000 if (neg or intrinsic_neg) else 0
                code |= 0x40000000 if (this_or_next or intrinsic_ton) else 0
                result['opcode'] = 'opcode:%d' % code
        return result
    return value

def semantic_projection(document):
    """Identity + semantic payload, normalizing known opcode aliases to numeric identity."""
    aliases = _operation_code_map()
    return {
        'module_id': document.get('module_id'),
        'records': [
            {'identity': r.get('identity'), 'semantic': _normalize_semantic_value(r.get('semantic'), aliases)}
            for r in document.get('records', [])
        ],
    }

def assert_semantic_equal(left, right):
    a, b = semantic_projection(left), semantic_projection(right)
    if not compare_json(a, b):
        raise TIRBError('Canonical IR semantic projection mismatch')
    return True
