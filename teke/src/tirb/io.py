# -*- coding: utf-8 -*-
"""TIRB 0.2 storage adapter for Teke / Canonical IR v1."""
from __future__ import annotations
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

def _catalogue(root=None, syntax_path=None):
    root = _project_root(root)
    syntax = Path(syntax_path).resolve() if syntax_path else root / 'teke' / 'catalogue' / 'Teke_Operation_Syntax.xlsx'
    if not syntax.is_file():
        raise TIRBError('Teke Operation Syntax workbook not found: %s' % syntax)
    if not (root / 'ir' / 'build' / 'operation_profile_v0.4.json.gz').is_file():
        raise TIRBError('operation_profile_v0.4.json.gz not found under ir/build')
    if not (root / 'teke' / 'src' / 'ms' / 'data' / 'operations.json.gz').is_file():
        raise TIRBError('existing operations.json.gz catalogue not found')
    return Catalogue(root, syntax)

def load_document(path, *, root=None, syntax_path=None):
    path = Path(path)
    if path.suffix.lower() == '.tirb':
        doc, _bindings = read_file(path)
        return doc
    if path.suffix.lower() == '.json':
        return json.loads(path.read_text(encoding='utf-8'))
    raise TIRBError('unsupported IR storage extension: %s' % path.suffix)

def save_document(document, path, *, root=None, syntax_path=None, block_records=64):
    path = Path(path)
    if path.suffix.lower() == '.tirb':
        cat = _catalogue(root, syntax_path)
        return write_file(document, path, cat, block_records=block_records)
    if path.suffix.lower() == '.json':
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return {'bytes': path.stat().st_size}
    raise TIRBError('unsupported IR storage extension: %s' % path.suffix)

def semantic_projection(document):
    """Identity + Semantic only; excludes source-specific Preservation and build metadata."""
    return {
        'module_id': document.get('module_id'),
        'records': [
            {'identity': r.get('identity'), 'semantic': r.get('semantic')}
            for r in document.get('records', [])
        ],
    }

def assert_semantic_equal(left, right):
    a, b = semantic_projection(left), semantic_projection(right)
    if not compare_json(a, b):
        raise TIRBError('Canonical IR semantic projection mismatch')
    return True
