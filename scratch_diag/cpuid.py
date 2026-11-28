"""Raw CPUID/XGETBV on Windows x64 via a tiny executable stub (scratch diagnostic)."""
import ctypes
k32 = ctypes.windll.kernel32
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
CPUID = bytes.fromhex("53 89C8 89D1 0FA2 418900 41895804 41894808 4189500C 5B C3".replace(" ", ""))
XGETBV = bytes.fromhex("0F01D0 48C1E220 4809D0 C3".replace(" ", ""))
def _fn(code, restype, *argtypes):
    mem = k32.VirtualAlloc(None, 4096, 0x3000, 0x40)
    ctypes.memmove(mem, code, len(code))
    return ctypes.CFUNCTYPE(restype, *argtypes)(mem)
_cpuid = _fn(CPUID, None, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32 * 4))
_xgetbv = _fn(XGETBV, ctypes.c_uint64, ctypes.c_uint32)
def cpuid(leaf, sub=0):
    out = (ctypes.c_uint32 * 4)()
    _cpuid(leaf, sub, ctypes.byref(out))
    return tuple(out)
def bits(v, names):
    return [n for b, n in names.items() if v >> b & 1]
if __name__ == "__main__":
    for leaf, sub in ((1, 0), (7, 0), (7, 1), (0xD, 0), (0xD, 1), (0x19, 0), (0x1D, 0), (0x24, 0)):
        a, b, c, d = cpuid(leaf, sub)
        print(f"cpuid {leaf:#x}.{sub}: eax={a:08x} ebx={b:08x} ecx={c:08x} edx={d:08x}")
    x0 = _xgetbv(0)
    print(f"XCR0={x0:#x}")
    a, b, c, d = cpuid(7, 0)
    print("leaf7.0 ebx", bits(b, {5: "avx2", 16: "avx512f", 17: "avx512dq", 21: "avx512ifma", 28: "avx512cd", 30: "avx512bw", 31: "avx512vl"}))
    print("leaf7.0 ecx", bits(c, {1: "avx512vbmi", 6: "avx512vbmi2", 8: "gfni", 9: "vaes", 10: "vpclmulqdq", 11: "avx512vnni", 12: "avx512bitalg", 14: "avx512vpopcntdq"}))
    print("leaf7.0 edx", bits(d, {8: "avx512vp2intersect", 14: "serialize", 16: "tsxldtrk", 22: "amx_bf16", 23: "avx512fp16", 24: "amx_tile", 25: "amx_int8"}))
    a, b, c, d = cpuid(7, 1)
    print("leaf7.1 eax", bits(a, {4: "avx_vnni", 5: "avx512bf16", 21: "amx_fp16", 23: "avx_ifma"}), "edx", bits(d, {4: "avx_vnni_int8", 5: "avx_ne_convert", 8: "amx_complex", 10: "avx_vnni_int16", 19: "avx10", 21: "apx"}))
    print("XCR0 bits", bits(x0, {1: "sse", 2: "avx", 5: "opmask", 6: "zmm_hi256", 7: "hi16_zmm", 17: "tilecfg", 18: "tiledata"}))
