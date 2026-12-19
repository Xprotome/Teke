# -*- coding: utf-8 -*-
"""Native MS (module_*.py) structural loader based on Python AST.

Goal: turn original Warband Module System Python sources into ordered,
inspectable records without executing the module as Python 2.

This is the first stage of the MS -> Teke -> TXT pipeline:
  MS source  --(AST + light eval)-->  structured records
             --(later)-->  Teke text / TXT writers

Design limits (intentional for v0):
- Parse with Python 3 ``ast`` (Native NVsource modules all parse today).
- Resolve only simple constant expressions using header assignments and
  in-file assignments already seen (names, int/str, bit-or chains, lists/tuples).
- Do not import or exec the original module (avoids Py2 / path / ID bootstrap).
- Unknown names become SymbolicRef, not guessed numbers.
"""

from __future__ import annotations

import sys as _sys
import importlib as _importlib
def _stdlib_module(name: str):
    """Load stdlib module even if a same-named local file shadows it."""
    saved = _sys.path[:]
    try:
        _sys.path = [p for p in saved if not (
            p.rstrip("/").endswith("/src") or p.rstrip("\\").endswith("\\src")
            or p in ("", ".")
        )]
        if name in _sys.modules:
            mod = _sys.modules[name]
            # If local shadow already loaded, force stdlib reload from clean path
            if getattr(mod, "__file__", None) and ("/src/" in (mod.__file__ or "").replace("\\", "/") or "/src\\" in (mod.__file__ or "")):
                del _sys.modules[name]
        return _importlib.import_module(name)
    finally:
        _sys.path = saved
ast = _stdlib_module("ast")
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

Jsonable = Union[None, bool, int, float, str, list, dict]


@dataclass(frozen=True)
class SymbolicRef:
    """A name that could not be reduced to a concrete value."""

    name: str

    def to_json(self) -> dict:
        return {"$ref": self.name}


@dataclass
class ModulePayload:
    path: str
    primary_lists: Dict[str, List[Any]] = field(default_factory=dict)
    constants: Dict[str, Any] = field(default_factory=dict)
    functions: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    unresolved_names: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "path": self.path,
            "primary_lists": {k: len(v) for k, v in self.primary_lists.items()},
            "constants": len(self.constants),
            "functions": self.functions,
            "imports": self.imports,
            "unresolved_names": sorted(set(self.unresolved_names))[:50],
            "unresolved_count": len(set(self.unresolved_names)),
            "warnings": self.warnings,
        }


# Well-known top-level list/tuple names that process_*.py consume.
PRIMARY_LIST_NAMES = {
    "animations",
    "dialogs",
    "factions",
    "game_menus",
    "info_pages",
    "items",
    "map_icons",
    "meshes",
    "mission_templates",
    "tracks",  # music
    "particle_systems",
    "parties",
    "party_templates",
    "postfx_params",
    "presentations",
    "quests",
    "scene_props",
    "scenes",
    "scripts",
    "simple_triggers",
    "skills",
    "skins",
    "sounds",
    "strings",
    "tableaus",
    "triggers",
    "troops",
    "reserved_variables",
}



# Pure helpers mirrored from headers (for concrete eval when not preserve_symbols)
def _max_player_rating(rating: int) -> int:
    ff_max_rating_bits = 8
    ff_max_rating_mask = 0x0000FF00
    r = 100 - int(rating)
    return (r << ff_max_rating_bits) & ff_max_rating_mask


_HEADER_CALLABLES = {
    "max_player_rating": _max_player_rating,
}


class _EvalEnv:
    def __init__(self, preserve_symbols: bool = False) -> None:
        self.values: Dict[str, Any] = {}
        self.unresolved: List[str] = []
        # When True, known names stay as SymbolicRef so MS->Teke keeps flag/op names.
        self.preserve_symbols = preserve_symbols
        # Names bound by ListComp/local evaluation — always concrete.
        self.concrete_locals: set = set()

    def set(self, name: str, value: Any) -> None:
        self.values[name] = value

    def eval_node(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in self.values:
                v = self.values[node.id]
                # Table data must stay concrete so ListComp / list-concat works
                # (e.g. DR module_strings: strings = [...] + [("skl_"+skills[x][0], ...)]).
                if isinstance(v, list):
                    return v
                if node.id in self.concrete_locals:
                    return v
                if self.preserve_symbols:
                    # Prefer source names for emission (ops, flags, ids).
                    return SymbolicRef(node.id)
                return v
            self.unresolved.append(node.id)
            return SymbolicRef(node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            v = self.eval_node(node.operand)
            if isinstance(v, (int, float)):
                return -v
            return SymbolicRef(f"-{v}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
            return self.eval_node(node.operand)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            v = self.eval_node(node.operand)
            if isinstance(v, int):
                return ~v
            return SymbolicRef(f"~{v}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, int) and isinstance(right, int):
                return left | right
            return {"$or": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, int) and isinstance(right, int):
                return left & right
            return {"$and": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.LShift):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, int) and isinstance(right, int):
                return left << right
            return {"$shl": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.RShift):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, int) and isinstance(right, int):
                return left >> right
            return {"$shr": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                return left + right
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            return {"$add": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                return left * right
            return {"$mul": [self._box(left), self._box(right)]}
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                return left - right
            return {"$sub": [self._box(left), self._box(right)]}
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.eval_node(e) for e in node.elts]
        if isinstance(node, ast.Dict):
            out = {}
            for k, v in zip(node.keys, node.values):
                if k is None:
                    continue
                key = self.eval_node(k)
                out[str(key) if not isinstance(key, (str, int)) else key] = self.eval_node(v)
            return out
        if isinstance(node, ast.Call):
            # Keep calls structural: weight(1.5) -> {"$call": "weight", "args": [1.5]}
            # When not preserve_symbols, evaluate known pure header helpers to concrete ints.
            func = node.func
            args = [self.eval_node(a) for a in node.args]
            keywords = {kw.arg: self.eval_node(kw.value) for kw in node.keywords if kw.arg}
            # str.strip() / similar pure string methods (DR relation labels)
            if isinstance(func, ast.Attribute):
                base = self.eval_node(func.value)
                if isinstance(base, str) and func.attr == "strip":
                    try:
                        return base.strip(*args) if args else base.strip()
                    except Exception:
                        pass
                if isinstance(base, str) and func.attr in ("lower", "upper") and not args:
                    return getattr(base, func.attr)()
                if isinstance(func.value, ast.Name):
                    fname = f"{func.value.id}.{func.attr}"
                else:
                    fname = f"$attr.{func.attr}"
            elif isinstance(func, ast.Name):
                fname = func.id
            else:
                fname = ast.dump(func)
            # Builtins needed for DR table builders (strings += skill names, etc.)
            if fname == "len" and len(args) == 1 and isinstance(args[0], list):
                return len(args[0])
            if fname == "range":
                try:
                    if len(args) == 1 and isinstance(args[0], int):
                        return list(range(args[0]))
                    if len(args) >= 2 and all(isinstance(a, int) for a in args[:3]):
                        return list(range(*args[:3]))
                except Exception:
                    pass
            if (not self.preserve_symbols) and fname in _HEADER_CALLABLES:
                try:
                    return _HEADER_CALLABLES[fname](*args, **keywords)
                except Exception:
                    pass
            return {
                "$call": fname,
                "args": args,
                "keywords": keywords,
            }
        if isinstance(node, ast.Attribute):
            base = self.eval_node(node.value)
            return {"$attr": [self._box(base), node.attr]}
        if isinstance(node, ast.Subscript):
            base = self.eval_node(node.value)
            idx = self.eval_node(node.slice)
            # Python 3.9+ slice is the index expr directly; older had Index(value)
            if isinstance(idx, dict) and "$ast" in idx:
                return {"$index": [self._box(base), self._box(idx)]}
            try:
                if isinstance(base, (list, tuple, str, dict)):
                    return base[idx]  # type: ignore[index]
            except Exception:
                pass
            return {
                "$index": [self._box(base), self._box(idx)],
            }
        if isinstance(node, ast.ListComp):
            # Support simple forms used by MS/DR:
            #   [elt for x in skills]
            #   [elt for x in range(0, len(skills))]
            #   [elt for x in range(a, b)]
            try:
                if len(node.generators) == 1 and not node.generators[0].ifs:
                    gen = node.generators[0]
                    if isinstance(gen.target, ast.Name):
                        var = gen.target.id
                        seq = self._eval_comprehension_iter(gen.iter)
                        if isinstance(seq, list):
                            out = []
                            for item in seq:
                                saved = self.values.get(var, _MISSING)
                                had_local = var in self.concrete_locals
                                self.values[var] = item
                                self.concrete_locals.add(var)
                                try:
                                    out.append(self.eval_node(node.elt))
                                finally:
                                    if saved is _MISSING:
                                        self.values.pop(var, None)
                                    else:
                                        self.values[var] = saved
                                    if not had_local:
                                        self.concrete_locals.discard(var)
                            return out
            except Exception:
                pass
            self.unresolved.append("ListComp")
            return {"$ast": "ListComp", "dump": ast.dump(node)[:200]}

        # Fallback: keep a short dump so we never invent data
        self.unresolved.append(type(node).__name__)
        return {"$ast": type(node).__name__, "dump": ast.dump(node)[:200]}

    @staticmethod
    def _box(v: Any) -> Any:
        if isinstance(v, SymbolicRef):
            return v.to_json()
        return v

    def _eval_comprehension_iter(self, node: ast.AST) -> Any:
        """Evaluate range(...) / list-name iterators for ListComp expansion."""
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range":
            args = [self.eval_node(a) for a in node.args]
            # range(len(skills)) / range(0, len(skills))
            if len(args) == 1 and isinstance(args[0], int):
                return list(range(args[0]))
            if len(args) >= 2 and all(isinstance(a, int) for a in args[:3]):
                return list(range(*args[:3]))
            # range(0, len(X)) where len stayed structural
            if (
                len(args) == 2
                and args[0] == 0
                and isinstance(node.args[1], ast.Call)
                and isinstance(node.args[1].func, ast.Name)
                and node.args[1].func.id == "len"
                and node.args[1].args
            ):
                seq = self.eval_node(node.args[1].args[0])
                if isinstance(seq, list):
                    return list(range(len(seq)))
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "len":
            seq = self.eval_node(node.args[0]) if node.args else None
            return len(seq) if isinstance(seq, list) else None
        return self.eval_node(node)


_MISSING = object()


def _read_source(path: Path) -> Tuple[str, str]:
    raw = path.read_bytes()
    encoding = "utf-8"
    for line in raw.splitlines()[:2]:
        m = re.search(br"coding[:=]\s*([-\w.]+)", line)
        if m:
            encoding = m.group(1).decode("ascii", errors="replace")
            break
    try:
        return raw.decode(encoding), encoding
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def sanitize_py2_source_for_ast(text: str) -> str:
    """Minimal Py2->Py3 textual fixes so MS headers parse under Python 3 ast.

    This is for static analysis only (not execution). Currently handles:
    - bare ``print`` statements (e.g. header_troops.py line ~260)
    """
    import re as _re
    return _re.sub(
        r'(?m)^(\s*)print\s+(?![(\s])(.*)$',
        lambda m: f'{m.group(1)}print({m.group(2)})',
        text,
    )


def load_header_constants(
    header_paths: Iterable[Path],
    *,
    errors: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Collect simple assignments from header_*.py into a name->value map.

    Files that fail to parse even after Py2 sanitization are skipped and
    recorded in *errors* (if provided). Silent skip without recording was a
    prior bug that caused entire headers (e.g. header_troops.py) to vanish.
    """
    env = _EvalEnv()
    for path in header_paths:
        if not path.is_file():
            continue
        text, _ = _read_source(path)
        tree = None
        try:
            tree = ast.parse(text)
        except SyntaxError as e1:
            try:
                tree = ast.parse(sanitize_py2_source_for_ast(text))
            except SyntaxError as e2:
                msg = f'{path.name}: SyntaxError line {e1.lineno}: {e1.msg}'
                if errors is not None:
                    errors.append(msg)
                continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                try:
                    value = env.eval_node(node.value)
                except Exception:
                    continue
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        env.set(t.id, value)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                # lhs_operations += [...] style
                if isinstance(node.op, ast.Add) and node.target.id in env.values:
                    base = env.values[node.target.id]
                    extra = env.eval_node(node.value)
                    if isinstance(base, list) and isinstance(extra, list):
                        env.set(node.target.id, base + extra)
    return env.values


def parse_module(
    path: Path,
    header_env: Optional[Dict[str, Any]] = None,
    primary_names: Optional[set] = None,
    preserve_symbols: bool = True,
) -> ModulePayload:
    """Parse one module_*.py into structured lists + constants.

    preserve_symbols=True (default): keep flag/op/id names as SymbolicRef so
    MS->Teke can emit |tf_hero ...| and eq rather than bare integers.
    """
    path = Path(path)
    text, _enc = _read_source(path)
    payload = ModulePayload(path=str(path))
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        payload.warnings.append(f"syntax_error: {e}")
        return payload

    env = _EvalEnv(preserve_symbols=preserve_symbols)
    if header_env:
        env.values.update(header_env)

    primary = primary_names or PRIMARY_LIST_NAMES

    # Cross-file table seeds (DR strings append skill names from module_skills).
    # Only load concrete primary lists; do not recurse infinitely.
    if path is not None and not getattr(parse_module, "_seeding", False):
        try:
            parse_module._seeding = True  # type: ignore[attr-defined]
            root = path.parent
            for dep_name, list_name in (
                ("module_skills.py", "skills"),
                ("module_items.py", "items"),
            ):
                if path.name == dep_name:
                    continue
                if list_name in env.values and isinstance(env.values[list_name], list):
                    continue
                dep = root / dep_name
                if dep.is_file():
                    dep_payload = parse_module(
                        dep, header_env=header_env, preserve_symbols=False
                    )
                    if list_name in dep_payload.primary_lists:
                        env.values[list_name] = dep_payload.primary_lists[list_name]
        finally:
            parse_module._seeding = False  # type: ignore[attr-defined]

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            payload.imports.append(ast.dump(node, include_attributes=False)[:120])
            continue
        if isinstance(node, ast.FunctionDef):
            payload.functions.append(node.name)
            # register function as symbolic so later refs stay explicit
            env.set(node.name, SymbolicRef(node.name))
            continue
        if isinstance(node, ast.Assign):
            value = env.eval_node(node.value)
            for t in node.targets:
                if not isinstance(t, ast.Name):
                    continue
                name = t.id
                env.set(name, value)
                if name in primary and isinstance(value, list):
                    payload.primary_lists[name] = value
                elif name not in primary:
                    # keep scalar/helper constants (flags, scales, etc.)
                    if not isinstance(value, list) or len(value) < 20:
                        payload.constants[name] = value
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            if name in env.values and isinstance(node.op, ast.Add):
                extra = env.eval_node(node.value)
                base = env.values[name]
                if isinstance(base, list) and isinstance(extra, list):
                    merged = base + extra
                    env.set(name, merged)
                    if name in primary:
                        payload.primary_lists[name] = merged

    payload.unresolved_names = list(env.unresolved)
    return payload


def jsonable(obj: Any) -> Jsonable:
    """Convert payload values to pure JSON (SymbolicRef -> {$ref: ...})."""
    if isinstance(obj, SymbolicRef):
        return obj.to_json()
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (type(None), bool, int, float, str)):
        return obj
    return {"$unknown": repr(obj)}


def discover_native_root(root: Path) -> Path:
    root = Path(root)
    if (root / "module_info.py").is_file():
        return root
    if (root / "NVsource" / "module_info.py").is_file():
        return root / "NVsource"
    raise FileNotFoundError(f"No module_info.py under {root}")


def load_id_constants(id_paths: Iterable[Path]) -> Dict[str, Any]:
    """Load ID_*.py integer assignments (resource index tables)."""
    env: Dict[str, Any] = {}
    for path in id_paths:
        if not path.is_file():
            continue
        text, _ = _read_source(path)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and isinstance(node.value, ast.Constant):
                        env[t.id] = node.value.value
    return env


def build_native_symbol_env(root: Path, *, errors: Optional[List[str]] = None) -> Dict[str, Any]:
    """Full Native symbol environment for structural eval:

    1. header_*.py constants (with Py2 sanitize)
    2. module_constants.py assignments
    3. ID_*.py resource indices (from the tree; required for cross-refs in scripts)

    Order matters: headers first (flags), then module_constants (ranges like
    centers_begin), then IDs (trp_*/itm_*/...).
    """
    root = discover_native_root(root)
    env = load_header_constants(sorted(root.glob("header_*.py")), errors=errors)
    const_path = root / "module_constants.py"
    if const_path.is_file():
        payload = parse_module(const_path, header_env=env)
        for k, v in payload.constants.items():
            if not isinstance(v, SymbolicRef):
                env[k] = v
        # second pass: resolve names that pointed at other constants/IDs not yet known
        # (centers_begin = p_town_1 needs ID_parties loaded — do IDs next then re-merge)
    env.update(load_id_constants(sorted(root.glob("ID_*.py"))))
    if const_path.is_file():
        payload = parse_module(const_path, header_env=env)
        for k, v in payload.constants.items():
            if not isinstance(v, SymbolicRef):
                env[k] = v
            elif isinstance(v, SymbolicRef) and v.name in env:
                env[k] = env[v.name]
    return env


def load_native_tree(root: Path) -> Dict[str, ModulePayload]:
    """Parse every module_*.py under a Native source tree."""
    root = discover_native_root(root)
    errors: List[str] = []
    header_env = build_native_symbol_env(root, errors=errors)
    out: Dict[str, ModulePayload] = {}
    for path in sorted(root.glob("module_*.py")):
        payload = parse_module(path, header_env=header_env)
        if errors and path.name == sorted(root.glob("module_*.py"))[0].name:
            payload.warnings.extend(errors)
        out[path.name] = payload
    return out




# ---------------------------------------------------------------------------
# Build-graph discovery: which .py files does this mod actually compile?
# ---------------------------------------------------------------------------

_IMPORT_FROM_RE = re.compile(
    r"(?m)^\s*from\s+([A-Za-z_][\w]*)\s+import\b"
)
_IMPORT_RE = re.compile(
    r"(?m)^\s*import\s+([A-Za-z_][\w]*)\b"
)
_MODMERGER_COMPONENT_RE = re.compile(
    r"component_name\s*=\s*[\"']([\w]+)[\"']"
)


def discover_compiled_sources(root: Path) -> Dict[str, Any]:
    """Heuristic: files that participate in the mod's compile pipeline.

    Signals (any one marks a module as compiled):
      1. Imported by compile.py / compiler.py (WRECK)
      2. Imported by process_*.py or listed in build_module.bat
      3. Defines a PRIMARY_LIST_NAMES table
      4. Contains a modmerger hook

    Returns dict with keys: root, compiled_modules, compiled_files, signals, build_kind.
    """
    root = discover_native_root(Path(root))
    signals: Dict[str, List[str]] = {}

    def mark(stem: str, signal: str) -> None:
        if not stem:
            return
        signals.setdefault(stem, [])
        if signal not in signals[stem]:
            signals[stem].append(signal)

    driver_files = []
    for name in ("compile.py", "compiler.py", "build_module.bat", "build_module.sh"):
        p = root / name
        if p.is_file():
            driver_files.append(p)
    driver_files.extend(sorted(root.glob("process_*.py")))

    has_wreck = (root / "compile.py").is_file() or (root / "compiler.py").is_file()
    has_process = any(root.glob("process_*.py")) or (root / "build_module.bat").is_file()
    if has_wreck and has_process:
        build_kind = "mixed"
    elif has_wreck:
        build_kind = "wreck"
    elif has_process:
        build_kind = "process"
    else:
        build_kind = "unknown"

    for df in driver_files:
        try:
            raw = df.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        kind = "wreck" if df.name in ("compile.py", "compiler.py") else (
            "bat" if df.suffix in (".bat", ".sh") else "process"
        )
        for rx in (_IMPORT_FROM_RE, _IMPORT_RE):
            for m in rx.finditer(raw):
                stem = m.group(1)
                if stem.startswith("module_") or stem.startswith("header_"):
                    mark(stem, f"import_by_{kind}:{df.name}")
                elif stem in {"array_scripts", "array_simple_triggers", "colour_dialogs"} or any(
                    stem.startswith(p) for p in (
                        "cstm", "freelancer", "companions", "gpu", "c3",
                        "tournament", "trees", "xgm_",
                    )
                ):
                    mark(stem, f"import_by_{kind}:{df.name}")
        if df.suffix in (".bat", ".sh"):
            for m in re.finditer(r"python(?:3)?\s+([\w_]+)\.py", raw, re.I):
                mark(m.group(1), f"bat_run:{df.name}")

    for p in sorted(root.glob("*.py")):
        stem = p.stem
        try:
            text_src, _ = _read_source(p)
        except Exception:
            continue
        for list_name in PRIMARY_LIST_NAMES:
            if re.search(r"(?m)^%s\s*=" % re.escape(list_name), text_src):
                mark(stem, f"defines_primary:{list_name}")
        for m in _MODMERGER_COMPONENT_RE.finditer(text_src):
            mark(stem, f"modmerger:{m.group(1)}")

    compiled_files: List[Path] = []
    for stem in sorted(signals.keys()):
        candidate = root / f"{stem}.py"
        if candidate.is_file():
            compiled_files.append(candidate)

    return {
        "root": root,
        "compiled_modules": sorted(signals.keys()),
        "compiled_files": compiled_files,
        "signals": signals,
        "build_kind": build_kind,
    }


# --- native_build ---
"""Run Native process_*.py chain under Python 3."""

import builtins
import os
import re
import sys
import types
import string as string_mod
from pathlib import Path
from typing import Dict, List


def _patch_runtime():
    if not hasattr(string_mod, "replace"):
        string_mod.replace = lambda s, a, b: s.replace(a, b)
    if not hasattr(string_mod, "lower"):
        string_mod.lower = lambda s: str(s).lower()
    if not hasattr(string_mod, "strip"):
        string_mod.strip = lambda s: s.strip()
    if not hasattr(string_mod, "find"):
        string_mod.find = lambda s, *a, **k: s.find(*a, **k)
    if not hasattr(string_mod, "rfind"):
        string_mod.rfind = lambda s, *a, **k: s.rfind(*a, **k)
    if not hasattr(string_mod, "split"):
        string_mod.split = lambda s, *a, **k: s.split(*a, **k)
    if not hasattr(string_mod, "join"):
        string_mod.join = lambda sep, it: sep.join(it)
    if not hasattr(string_mod, "atoi"):
        string_mod.atoi = lambda s, *a: int(s, *a) if a else int(s)
    if not hasattr(string_mod, "atof"):
        string_mod.atof = lambda s: float(s)
    builtins.xrange = range
    if not hasattr(builtins, "cmp"):
        builtins.cmp = lambda a, b: (a > b) - (a < b)
    import types as _types
    for name, val in [
        ("ListType", list), ("TupleType", tuple), ("DictType", dict),
        ("StringType", str), ("UnicodeType", str), ("IntType", int),
        ("LongType", int), ("FloatType", float), ("BooleanType", bool),
    ]:
        if not hasattr(_types, name):
            setattr(_types, name, val)


def _sanitize(text: str) -> str:
    text = re.sub(r"(?m)^(\s*)print\s+(?![(\s])(.*)$", r"\1print(\2)", text)
    text = text.replace("xrange", "range")
    text = re.sub(r"(\d+)L\b", r"\1", text)
    text = re.sub(r"except\s+(\w+)\s*,\s*(\w+)\s*:", r"except \1 as \2:", text)
    return text


def _read(path: Path) -> str:
    raw = path.read_bytes()
    encoding = "utf-8"
    for line in raw.splitlines()[:2]:
        m = re.search(br"coding[:=]\s*([-\w.]+)", line)
        if m:
            encoding = m.group(1).decode("ascii", errors="replace")
            break
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def load_module(name: str, path: Path):
    text = _sanitize(_read(path))
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    mod.__dict__["__builtins__"] = builtins
    sys.modules[name] = mod
    exec(compile(text, str(path), "exec"), mod.__dict__)
    return mod


def run_full_build(native_root: Path, export_dir: Path) -> Dict[str, Path]:
    _patch_runtime()
    root = Path(native_root).resolve()
    export_dir = Path(export_dir).resolve()
    export_dir.mkdir(parents=True, exist_ok=True)
    for p in export_dir.glob("*.txt"):
        p.unlink()

    # Trailing sep for process scripts that concatenate filenames.
    # Use repr() when writing so Windows paths are valid Python
    # (raw strings cannot end with a single backslash).
    abs_export = str(export_dir)
    if not abs_export.endswith(("/", "\\")):
        abs_export += os.sep
    # Patch module_info.py on disk so star-imports get absolute path
    info_path = root / "module_info.py"
    info_orig = info_path.read_text(encoding="utf-8", errors="replace")
    info_patched = re.sub(
        r"export_dir\s*=\s*[ru]?['\"][^'\"]*['\"]",
        lambda _m: "export_dir = " + repr(abs_export),
        info_orig,
        count=1,
    )
    info_path.write_text(info_patched, encoding="utf-8")

    sys.path.insert(0, str(root))
    old_cwd = os.getcwd()
    os.chdir(root)
    errors: List[str] = []
    written: Dict[str, Path] = {}

    try:
        header_first = [
            "header_common.py", "header_operations.py", "header_troops.py",
            "header_items.py", "header_skills.py", "header_factions.py",
            "header_game_menus.py", "header_mission_templates.py",
            "header_triggers.py", "header_parties.py", "header_animations.py",
        ]
        seen = set()
        for name in header_first + [h.name for h in sorted(root.glob("header_*.py"))]:
            if name in seen:
                continue
            seen.add(name)
            h = root / name
            if not h.is_file():
                continue
            try:
                load_module(h.stem, h)
            except Exception as e:
                errors.append(f"header {name}: {e}")
        for idf in sorted(root.glob("ID_*.py")):
            try:
                load_module(idf.stem, idf)
            except Exception as e:
                errors.append(f"ID {idf.name}: {e}")

        info = load_module("module_info", info_path)
        info.export_dir = abs_export

        try:
            load_module("process_common", root / "process_common.py")
        except Exception as e:
            errors.append(f"process_common: {e}")
        try:
            load_module("process_operations", root / "process_operations.py")
        except Exception as e:
            errors.append(f"process_operations: {e}")

        process_order = [
            "process_init.py", "process_strings.py", "process_skills.py",
            "process_music.py", "process_animations.py", "process_meshes.py",
            "process_sounds.py", "process_map_icons.py", "process_factions.py",
            "process_items.py", "process_scenes.py", "process_troops.py",
            "process_particle_sys.py", "process_scene_props.py",
            "process_tableau_materials.py", "process_presentations.py",
            "process_party_tmps.py", "process_parties.py", "process_quests.py",
            "process_info_pages.py", "process_scripts.py", "process_mission_tmps.py",
            "process_game_menus.py", "process_dialogs.py",
            "process_simple_triggers.py", "process_postfx.py", "process_skins.py",
            "process_global_variables.py",
        ]

        for fname in process_order:
            path = root / fname
            if not path.is_file():
                errors.append(f"missing {fname}")
                continue
            try:
                sys.modules["module_info"].export_dir = abs_export
                sys.modules.pop(fname[:-3], None)
                load_module(fname[:-3], path)
                print(f"OK {fname}")
            except Exception as e:
                import traceback
                errors.append(f"{fname}: {e}")
                print(f"FAIL {fname}: {e}")
                traceback.print_exc()

        for p in sorted(export_dir.glob("*.txt")):
            written[p.name] = p
    finally:
        os.chdir(old_cwd)
        # restore module_info.py
        try:
            info_path.write_text(info_orig, encoding="utf-8")
        except Exception:
            pass

    if errors:
        (export_dir / "_build_errors.txt").write_text("\n".join(errors) + "\n", encoding="utf-8")
    return written


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--native", type=Path, default=Path("vendor/NVsource"))
    ap.add_argument("--out", type=Path, default=Path("build/txt_golden"))
    args = ap.parse_args(argv)
    w = run_full_build(args.native, args.out)
    print(f"Wrote {len(w)} txt files to {args.out}")
    for name in sorted(w):
        print(f"  {name} ({w[name].stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
