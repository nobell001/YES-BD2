"""Text reading on Windows for ARM: OpenVINO without its CPU-layout file.

OpenVINO's thread library (oneTBB, tbb12.dll) looks for ``tbbbind_2_5.dll``
next to itself before the first model is built, to ask how the CPU's cores
are grouped.  On Windows 11 ARM64 that file takes the whole tool down:
0xC0000005 at tbbbind_2_5.dll +0x2d5b, two seconds after the start, no Python
error (YES-BD2 #196, 2026-12-28, Parallels on a Mac, OpenVINO 2026.2.1).  That
spot is hwloc's ``hwloc_bitmap_or`` reading a core list that isn't there.
GitHub's Windows ARM64 machine (Azure, 2 cores) reads the same model with and
without the file, so it is probably the CPU data of that virtual PC, not ARM by
itself, that the file can't take.

oneTBB has no switch for the file, but it is made to do without it: not found
means "all cores alike".  The player took the file away and both OCR models
gave their numbers.  So on an ARM PC it gets another name before the first
model is built.  Any other PC keeps it: OpenVINO uses it to tell the fast from
the slow cores of newer Intel CPUs.

An update or repair of OpenVINO puts the file back; the next start takes it
away again.  Must run before any OCR model is built: src/__init__.py.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import sys
from collections.abc import Mapping
from pathlib import Path

ARM64_MACHINE = 0xAA64  # IMAGE_FILE_MACHINE_ARM64
LAYOUT_FILES = "tbbbind*.dll"
OFF_SUFFIX = ".off"

# What was done at this start, for the log (none is open yet at that moment).
_note = ""


def _native_machine() -> int | None:
    """The CPU the PC really has: Python here is x64 and Windows for ARM tells
    such a program that it runs on an x64 PC.  None = Windows won't say."""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        ask = kernel32.IsWow64Process2
        ask.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ushort),
            ctypes.POINTER(ctypes.c_ushort),
        )
        ask.restype = ctypes.c_int
        process, native = ctypes.c_ushort(0), ctypes.c_ushort(0)
        if not ask(kernel32.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native)):
            return None
        return native.value
    except (AttributeError, OSError):  # older than Windows 10 1511: never ARM64
        return None


def is_arm_pc(native: int | None = None, environ: Mapping[str, str] | None = None) -> bool:
    if native is None:
        native = _native_machine() if sys.platform == "win32" else None
    if native is not None:
        return native == ARM64_MACHINE
    environ = os.environ if environ is None else environ
    return environ.get("PROCESSOR_IDENTIFIER", "").upper().startswith("ARM")


def _openvino_libs() -> Path | None:
    """OpenVINO's DLL folder, without importing OpenVINO (slow)."""
    try:
        spec = importlib.util.find_spec("openvino")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.origin:
        return None
    return Path(spec.origin).parent / "libs"


def _add_note(text: str) -> None:
    global _note
    _note = f"{_note}; {text}" if _note else text


def note() -> str:
    """One line for the log; "" on any other PC."""
    return _note


def set_layout_files_aside(libs: Path) -> list[str]:
    """Rename them so that oneTBB finds none; the names taken away."""
    done = []
    for path in sorted(libs.glob(LAYOUT_FILES)):
        try:
            os.replace(path, path.with_name(path.name + OFF_SUFFIX))
        except OSError as exc:
            _add_note(f"{path.name} could not be set aside: {exc}")
            continue
        done.append(path.name)
        _add_note(f"{path.name} set aside")
    return done


def install_arm_pc() -> list[str]:
    if sys.platform != "win32" or not is_arm_pc():
        return []
    _add_note("Windows for ARM")
    libs = _openvino_libs()
    return set_layout_files_aside(libs) if libs is not None else []
