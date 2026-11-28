"""Scratch diagnostic (never merge): why OpenVINO OCR dies with 0xC000001D in the Build test step."""
import ctypes, os, subprocess, sys

k32 = ctypes.windll.kernel32
k32.GetEnabledXStateFeatures.restype = ctypes.c_uint64
x = k32.GetEnabledXStateFeatures()
print(f"GetEnabledXStateFeatures = 0x{x:X}  AMX_TILECFG(17)={(x >> 17) & 1} AMX_TILEDATA(18)={(x >> 18) & 1}")
print("NUMBER_OF_PROCESSORS", os.environ.get("NUMBER_OF_PROCESSORS"))
if len(sys.argv) > 1 and sys.argv[1] == "probe-only":
    subprocess.run([sys.executable, "scratch_diag/cpuid.py"])
    import openvino as ov
    c = ov.Core()
    print("caps", c.get_property("CPU", "OPTIMIZATION_CAPABILITIES"), "default", c.get_property("CPU", "INFERENCE_PRECISION_HINT"))
    sys.exit(0)

CAPS = "import openvino as ov; c=ov.Core(); print('caps', c.get_property('CPU','OPTIMIZATION_CAPABILITIES'), c.get_property('CPU','INFERENCE_PRECISION_HINT'))"
QT_CAPS = "from PySide6.QtWidgets import QApplication; import qfluentwidgets; a=QApplication([]); " + CAPS
T = "tests.test_affinity_talk"
D = ["-m", "unittest", "discover", "-s", "tests", "-k", "test_affinity_talk"]
K = ["-m", "unittest", "discover", "-s", "tests", "-v"] + [x for m in ("test_about_page", "test_about_tab_layout", "test_absorb_only_card", "test_accounts", "test_affinity_bank", "test_affinity_talk") for x in ("-k", m)]
def KM(*mods):
    return ["-m", "unittest", "discover", "-s", "tests"] + [x for m in mods + ("test_affinity_talk",) for x in ("-k", m)]
V = {"ONEDNN_VERBOSE": "all"}
variants = [
    ("caps plain", {}, ["-c", CAPS]),
    ("discover -k affinity only", {}, D),
    ("discover prefix+affinity (Build order)", {}, K),
    ("discover prefix+affinity, ONEDNN_VERBOSE", V, K),
    ("discover about_page+affinity", {}, KM("test_about_page")),
    ("discover about_tab_layout+affinity", {}, KM("test_about_tab_layout")),
    ("discover absorb+accounts+bank+affinity", {}, KM("test_absorb_only_card", "test_accounts", "test_affinity_bank")),
    ("discover prefix+affinity, ISA<=AVX512_CORE_VNNI", {"ONEDNN_MAX_CPU_ISA": "AVX512_CORE_VNNI"}, K),
    ("discover prefix+affinity, ISA<=AVX512_CORE", {"ONEDNN_MAX_CPU_ISA": "AVX512_CORE"}, K),
    ("discover prefix+affinity, ISA<=AVX2", {"ONEDNN_MAX_CPU_ISA": "AVX2"}, K),
    ("discover prefix+affinity again", {}, K),
]
results = []
for label, extra, args in variants:
    env = dict(os.environ, **extra)
    cmd = [sys.executable, "-X", "faulthandler"] + args
    print(f"\n===== {label}: {extra}", flush=True)
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout + p.stderr).strip().splitlines()
    if "ONEDNN_VERBOSE" in extra:
        ov_lines = [l for l in out if l.startswith("onednn_verbose")]
        print("\n".join([l[:400] for l in ov_lines[:4]] + ["..."] + [l[:400] for l in ov_lines[-25:]]))
    keep = [l for l in out if l.startswith("caps") or l.startswith("DLL") or l.startswith("env") or l.startswith("running") or "fatal exception" in l or l.startswith("Ran ") or l in ("OK",) or l.startswith("FAILED") or "Error" in l][-40:]
    print("\n".join(keep))
    results.append((label, f"0x{p.returncode & 0xFFFFFFFF:08X}"))
print("\n===== SUMMARY")
for label, code in results:
    print(f"{code}  {label}")
