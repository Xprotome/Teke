"""Teke 项目配置读取与写入。

使用 lib/fst 的 C 库解析 teke.config.fst，返回扁平化 dict。
配置文件缺失或 FST 库不可用时返回空 dict，不阻断默认行为。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONFIG_FILE = "teke.config.fst"


def _flatten(data: dict, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        else:
            out[key] = v
    return out


def _load_fst(root: Path, path: Path) -> dict:
    import sys
    fst_dir = (root / "lib" / "fst").resolve()
    if str(fst_dir) not in sys.path:
        sys.path.insert(0, str(fst_dir))
    import fst_api  # type: ignore
    text = fst_api.json_text(path)
    return json.loads(text)


def load_config(root: Path | str | None = None) -> dict[str, Any]:
    root = Path(root) if root else Path.cwd()
    path = root / CONFIG_FILE
    if not path.is_file():
        return {}
    try:
        data = _load_fst(root, path)
    except Exception:
        return {}
    teke_cfg = data.get("teke_config")
    if not isinstance(teke_cfg, dict):
        return {}
    return _flatten(teke_cfg)


def get_config(root: Path | str | None, key: str, default=None):
    return load_config(root).get(key, default)


def _fst_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if v is None:
        return "null"
    return json.dumps(str(v), ensure_ascii=False)


def _dump_fst(data: dict, indent: int = 0) -> str:
    lines = []
    pad = "    " * indent
    for k, v in data.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(_dump_fst(v, indent + 1))
        else:
            lines.append(f"{pad}{k} = {_fst_value(v)}")
    return "\n".join(lines)


def _write_fst(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = _dump_fst(data)
    path.write_text(f"FST/1.1.2\n\n{body}\n", encoding="utf-8")


def set_config(root: Path | str, key: str, value: Any) -> None:
    root = Path(root)
    path = root / CONFIG_FILE
    if path.is_file():
        try:
            data = _load_fst(root, path)
        except Exception:
            data = {"teke_config": {"version": "1"}}
    else:
        data = {"teke_config": {"version": "1"}}
    cfg = data.setdefault("teke_config", {})
    if not isinstance(cfg, dict):
        cfg = {}
        data["teke_config"] = cfg
    parts = key.split(".")
    node = cfg
    for p in parts[:-1]:
        nxt = node.get(p)
        if not isinstance(nxt, dict):
            nxt = {}
            node[p] = nxt
        node = nxt
    node[parts[-1]] = value
    _write_fst(path, data)


def unset_config(root: Path | str, key: str) -> None:
    root = Path(root)
    path = root / CONFIG_FILE
    if not path.is_file():
        return
    try:
        data = _load_fst(root, path)
    except Exception:
        return
    node = data.get("teke_config", {})
    parts = key.split(".")
    for p in parts[:-1]:
        if not isinstance(node.get(p), dict):
            return
        node = node[p]
    node.pop(parts[-1], None)
    _write_fst(path, data)


def init_config(root: Path | str | None = None) -> Path:
    root = Path(root) if root else Path.cwd()
    path = root / CONFIG_FILE
    if path.is_file():
        return path
    template = '''FST/1.1.2

# 项目配置文件，由 tk config 管理。
# 删除某个键即回退到默认值。
# 环境变量优先于本文件（如 TEKE_OPERATION_PROFILE）。
teke_config:
    version = "1"
    paths:
        operation_profile = "ir/build/operation_profile_v0.4.json.gz"
        catalogue = "teke/catalogue/operations.json.gz"
        sidecar_dir = "vendor/Native"
        ir_default_out = "ir/build"
    console:
        output_mode = "full"
'''
    path.write_text(template, encoding="utf-8")
    return path

def resolve_profile(root=None):
    """按 env > config > 默认路径 解析 operation_profile。
    返回 Path；若都没找到，返回 ir/build 下的默认位置，由调用方检查 is_file() 报错。
    """
    import os
    root = Path(root) if root else Path.cwd()

    env = os.environ.get("TEKE_OPERATION_PROFILE")
    if env:
        p = Path(env)
        if not p.is_absolute():
            p = root / p
        if p.is_file():
            return p

    cfg = load_config(root).get("paths.operation_profile")
    if cfg:
        p = Path(cfg)
        if not p.is_absolute():
            p = root / p
        if p.is_file():
            return p

    for rel in ("ir/build/operation_profile_v0.4.json.gz",
                "teke/catalogue/operation_profile_v0.4.json.gz"):
        p = root / rel
        if p.is_file():
            return p

    return root / "ir/build/operation_profile_v0.4.json.gz"

def resolve_python(root=None):
    """env > config > 自动探测 顺序解析 Python 可执行文件。"""
    import os, shlex, subprocess
    root = Path(root) if root else Path.cwd()
    env = os.environ.get("TEKE_PYTHON")
    if env:
        return shlex.split(env)
    cfg = load_config(root).get("python.executable")
    if cfg:
        return shlex.split(cfg)
    for cand in (["python"], ["python3"], ["py", "-3"]):
        try:
            r = subprocess.run(
                cand + ["-c", "import sys; assert sys.version_info.major == 3"],
                capture_output=True, timeout=5,
            )
            if r.returncode == 0:
                return cand
        except Exception:
            continue
    return ["python"]

# === path helpers ===

def _resolve_rel(root, raw, default):
    if raw is None or raw == "":
        raw = default
    p = Path(raw)
    return p if p.is_absolute() else (root / p)


def get_warband_path(root):
    raw = get_config(root, "warband")
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_absolute() else (root / p)


def get_native_path(root):
    """paths.native > warband/Native > vendor/Native"""
    raw = get_config(root, "paths.native")
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (root / p)
    wb = get_warband_path(root)
    if wb is not None:
        cand = wb / "Native"
        if cand.is_dir():
            return cand
    return root / "vendor/Native"


def get_nvsource_path(root):
    raw = get_config(root, "paths.nvsource")
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (root / p)
    wb = get_warband_path(root)
    if wb is not None:
        cand = wb / "NVsource"
        if cand.is_dir():
            return cand
    return root / "vendor/NVsource"


def get_catalogue_dir(root):
    return _resolve_rel(root, get_config(root, "paths.catalogue"), "teke/catalogue")


def get_tirb_backend(root):
    return get_config(root, "backend.tirb") or "auto"


def get_console_flag(root, name, default=False):
    v = get_config(root, f"console.{name}")
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes", "on")
    return default
