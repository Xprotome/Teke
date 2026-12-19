#!/usr/bin/env python3
"""探测 lib/libzstd.dll 导出符号与基本功能。"""
import ctypes
import sys
from pathlib import Path


def main():
    root = Path.cwd()
    candidates = [root / "lib/libzstd.dll", root / "libzstd.dll", root / "lib/zstd.dll"]
    dll = next((c for c in candidates if c.is_file()), None)
    if dll is None:
        print("[错误] 找不到 libzstd.dll。候选路径：")
        for c in candidates:
            print(f"  {c}")
        return 2
    print(f"加载：{dll}")
    try:
        lib = ctypes.CDLL(str(dll))
    except OSError as e:
        print(f"[错误] 加载失败：{e}")
        return 2

    symbols = [
        ("ZSTD_versionNumber", [], ctypes.c_uint),
        ("ZSTD_versionString", [], ctypes.c_char_p),
        ("ZSTD_compressBound", [ctypes.c_size_t], ctypes.c_size_t),
        ("ZSTD_compress", [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int], ctypes.c_size_t),
        ("ZSTD_decompress", [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t], ctypes.c_size_t),
        ("ZSTD_isError", [ctypes.c_size_t], ctypes.c_uint),
        ("ZSTD_getErrorName", [ctypes.c_size_t], ctypes.c_char_p),
        ("ZSTD_getFrameContentSize", [ctypes.c_void_p, ctypes.c_size_t], ctypes.c_ulonglong),
        ("ZSTD_getDecompressedSize", [ctypes.c_void_p, ctypes.c_size_t], ctypes.c_ulonglong),
        ("ZSTD_createCCtx", [], ctypes.c_void_p),
        ("ZSTD_freeCCtx", [ctypes.c_void_p], ctypes.c_size_t),
        ("ZSTD_createDCtx", [], ctypes.c_void_p),
        ("ZSTD_freeDCtx", [ctypes.c_void_p], ctypes.c_size_t),
        ("ZSTD_minCLevel", [], ctypes.c_int),
        ("ZSTD_maxCLevel", [], ctypes.c_int),
        ("ZSTD_createDStream", [], ctypes.c_void_p),
        ("ZSTD_freeDStream", [ctypes.c_void_p], ctypes.c_size_t),
    ]
    present, missing = [], []
    print("\n=== 导出符号探测 ===")
    for name, argtypes, restype in symbols:
        try:
            fn = getattr(lib, name)
            fn.argtypes = argtypes
            fn.restype = restype
            present.append(name)
            print(f"  OK   {name}")
        except AttributeError:
            missing.append(name)
            print(f"  MISS {name}")
    print(f"\n可用 {len(present)} / 缺失 {len(missing)}")

    if "ZSTD_versionNumber" in present:
        try:
            print(f"versionNumber: {lib.ZSTD_versionNumber()}")
        except Exception as e:
            print(f"versionNumber 调用失败：{e}")
    if "ZSTD_versionString" in present:
        try:
            s = lib.ZSTD_versionString()
            print(f"versionString: {s.decode() if s else 'None'}")
        except Exception as e:
            print(f"versionString 调用失败：{e}")

    if {"ZSTD_compressBound", "ZSTD_compress", "ZSTD_decompress", "ZSTD_isError"} <= set(present):
        data = b"hello zstd from teke console " * 100
        bound = lib.ZSTD_compressBound(len(data))
        dst = ctypes.create_string_buffer(bound)
        n = lib.ZSTD_compress(dst, bound, data, len(data), 3)
        if lib.ZSTD_isError(n):
            err = lib.ZSTD_getErrorName(n).decode() if "ZSTD_getErrorName" in present else "?"
            print(f"\ncompress 失败：{err}")
        else:
            print(f"\ncompress OK: {len(data)} -> {n} bytes (bound={bound})")
            if "ZSTD_getFrameContentSize" in present:
                print(f"frameContentSize: {lib.ZSTD_getFrameContentSize(dst, n)}")
            out = ctypes.create_string_buffer(len(data) + 100)
            got = lib.ZSTD_decompress(out, len(out), dst, n)
            if lib.ZSTD_isError(got):
                print("decompress 失败")
            else:
                ok = out.raw[:got] == data
                print(f"decompress OK: {got} bytes, roundtrip={'PASS' if ok else 'MISMATCH'}")
    else:
        print("\n[信息] 缺少核心 compress/decompress 符号，无法测试 roundtrip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
