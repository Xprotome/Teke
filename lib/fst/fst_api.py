#!/usr/bin/env python3
"""Python ctypes binding for the GCC-built FST C library."""
from __future__ import annotations
import ctypes
import os
import platform
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _library_path() -> Path:
    system = platform.system().lower()
    if system == "windows":
        path = HERE / "native" / "win-x64" / "fstc.dll"
    elif system == "linux":
        path = HERE / "native" / "linux-x64" / "libfstc.so"
    else:
        raise RuntimeError(f"FST C library is not built for {platform.system()}")
    if not path.is_file():
        build = "bash lib/fst/build.sh" if system == "linux" else "bash lib/fst/build.sh (MSYS2 UCRT64 with MinGW-w64 GCC)"
        raise RuntimeError(f"FST C library not found: {path}; build it with: {build}")
    return path


_LIB = None


def _load():
    global _LIB
    if _LIB is None:
        _LIB = ctypes.CDLL(str(_library_path()))
        for name, argc in (("fstc_check", 1), ("fstc_json", 2), ("fstc_dump", 1), ("fstc_from_json", 2)):
            fn = getattr(_LIB, name)
            fn.restype = ctypes.c_void_p
            fn.argtypes = [ctypes.c_char_p] * argc if name != "fstc_json" else [ctypes.c_char_p, ctypes.c_int]
        _LIB.fstc_free.restype = None
        _LIB.fstc_free.argtypes = [ctypes.c_void_p]
    return _LIB


def _read(pointer: int) -> str:
    lib = _load()
    if not pointer:
        raise RuntimeError("FST C API returned a null result")
    try:
        result = ctypes.string_at(pointer).decode("utf-8")
    finally:
        lib.fstc_free(pointer)
    if result.startswith("ERROR:"):
        raise RuntimeError(result[6:].strip())
    return result


def check(path):
    return _read(_load().fstc_check(os.fsencode(path)))


def json_text(path, pretty=False):
    return _read(_load().fstc_json(os.fsencode(path), 1 if pretty else 0))


def dump(path):
    return _read(_load().fstc_dump(os.fsencode(path)))


def from_json(source, target):
    return _read(_load().fstc_from_json(os.fsencode(source), os.fsencode(target)))
