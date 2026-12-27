"""ctypes 封装 lib/libzstd.dll。一次性接口（compress/decompress/info）。"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Optional

_LIB = None
_DLL_PATH: Optional[Path] = None

_UNKNOWN = 0xFFFFFFFFFFFFFFFF
_ERROR = 0xFFFFFFFFFFFFFFFE


def _find_dll(root: Path) -> Optional[Path]:
    for cand in (
        root / "lib/libzstd.dll",
        root / "libzstd.dll",
        root / "lib/zstd.dll",
        root / "lib/zstd/libzstd.dll",
    ):
        if cand.is_file():
            return cand
    return None


def _setup(lib):
    lib.ZSTD_versionNumber.restype = ctypes.c_uint
    lib.ZSTD_versionString.restype = ctypes.c_char_p
    lib.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
    lib.ZSTD_compressBound.restype = ctypes.c_size_t
    lib.ZSTD_compress.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_int,
    ]
    lib.ZSTD_compress.restype = ctypes.c_size_t
    lib.ZSTD_decompress.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t,
    ]
    lib.ZSTD_decompress.restype = ctypes.c_size_t
    lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
    lib.ZSTD_isError.restype = ctypes.c_uint
    lib.ZSTD_getErrorName.argtypes = [ctypes.c_size_t]
    lib.ZSTD_getErrorName.restype = ctypes.c_char_p
    lib.ZSTD_getFrameContentSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    lib.ZSTD_minCLevel.restype = ctypes.c_int
    lib.ZSTD_maxCLevel.restype = ctypes.c_int


def load(root: Path):
    global _LIB, _DLL_PATH
    if _LIB is not None:
        return _LIB
    dll = _find_dll(root)
    if dll is None:
        raise RuntimeError(
            "找不到 libzstd.dll（候选：lib/libzstd.dll、libzstd.dll、lib/zstd.dll）"
        )
    if os.name == "nt":
        try:
            os.add_dll_directory(str(dll.parent))
        except (AttributeError, FileNotFoundError):
            pass
    lib = ctypes.CDLL(str(dll))
    _setup(lib)
    _DLL_PATH = dll
    _LIB = lib
    return lib


def version(root: Path) -> str:
    lib = load(root)
    s = lib.ZSTD_versionString()
    return s.decode() if s else "unknown"


def _check_error(lib, code):
    if lib.ZSTD_isError(code):
        msg = lib.ZSTD_getErrorName(code)
        raise RuntimeError(msg.decode() if msg else f"zstd error 0x{code:x}")


def compress_bytes(root: Path, data: bytes, level: int = 3) -> bytes:
    lib = load(root)
    bound = lib.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(bound)
    src = ctypes.create_string_buffer(data, len(data))
    n = lib.ZSTD_compress(dst, bound, src, len(data), level)
    _check_error(lib, n)
    return dst.raw[:n]


def info_bytes(root: Path, data: bytes) -> dict:
    lib = load(root)
    src = ctypes.create_string_buffer(data, len(data))
    fsize = lib.ZSTD_getFrameContentSize(src, len(data))
    if fsize == _UNKNOWN:
        decompressed = None
    elif fsize == _ERROR:
        raise RuntimeError("zstd 帧内容大小未知或损坏")
    else:
        decompressed = int(fsize)
    return {"compressed": len(data), "decompressed": decompressed}


def decompress_bytes(root: Path, data: bytes) -> bytes:
    lib = load(root)
    info = info_bytes(root, data)
    fsize = info["decompressed"]
    if fsize is None:
        raise RuntimeError("zstd 帧未记录内容大小，无法一次性解压（可用外部 zstd 工具）")
    src = ctypes.create_string_buffer(data, len(data))
    dst = ctypes.create_string_buffer(fsize)
    n = lib.ZSTD_decompress(dst, fsize, src, len(data))
    _check_error(lib, n)
    return dst.raw[:n]
