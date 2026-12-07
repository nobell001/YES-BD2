"""设置「最小化到托盘」 (player 2026-12-04, relayed by Leo 「客户端和桌面分身最小化到托盘」).

Off unless the player turns it on.  When on, minimising the tool's window or
the 桌面分身 window takes its button off the taskbar; the window only shows
again from its icon at the bottom right (one click opens it).

The window stays *minimised*, it is never hidden: the 桌面分身 keeps drawing
only while its window is minimised (setup.ps1 sets
RemoteDesktop_SuppressWhenMinimized), and every check that asks whether the
tool's window is open or minimised (a second copy of the tool bringing it to
the front, src/compat/single_instance.py) keeps working.  Only the taskbar
button goes, through Windows' own ITaskbarList.

The setting is kept in configs/ like the other window settings, and copied
to the 桌面分身 viewer's folder (``VIEWER_FLAG``), which CloneDesktop.cs reads
every two seconds, so turning it on or off reaches an open clone window too.
"""

from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = ROOT / "configs" / "tray_mode.json"
MINIMIZE_KEY = "minimize_to_tray"
TIP_KEY = "tip_shown"
# Read by tools/clone_desktop/CloneDesktop.cs (trayPath): there while it is on.
VIEWER_FLAG_NAME = "tray-minimize.txt"


def _read() -> dict:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _write(saved: dict) -> None:
    from src.compat.safe_json import write_text_atomic

    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps(saved, ensure_ascii=False, indent=2))
    except OSError as error:
        logger.warning(f"tray setting not saved: {error}")


def enabled() -> bool:
    return bool(_read().get(MINIMIZE_KEY, False))


def set_enabled(on: bool) -> None:
    saved = _read()
    saved[MINIMIZE_KEY] = bool(on)
    _write(saved)
    sync_viewer()


def tip_shown() -> bool:
    return bool(_read().get(TIP_KEY, False))


def mark_tip_shown() -> None:
    saved = _read()
    saved[TIP_KEY] = True
    _write(saved)


def viewer_flag() -> Path:
    from src.utils.clone_desktop import DATA_DIR

    return DATA_DIR / VIEWER_FLAG_NAME


def sync_viewer(on: bool | None = None) -> None:
    """Tell the 桌面分身 viewer (open now or opened later) the setting."""
    on = enabled() if on is None else on
    try:
        flag = viewer_flag()
        if on:
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.write_text("1", encoding="utf-8")
        else:
            flag.unlink(missing_ok=True)
    except Exception as error:
        logger.warning(f"tray setting not passed to the 桌面分身 window: {error}")


# ---------------------------------------------------------------- taskbar

# ITaskbarList (shobjidl.h): CLSID_TaskbarList / IID_ITaskbarList.
CLSID_TASKBAR_LIST = "{56FDF344-FD6D-11d0-958A-006097C9A090}"
IID_TASKBAR_LIST = "{56FDF342-FD6D-11d0-958A-006097C9A090}"
# Vtable slots after IUnknown's QueryInterface, AddRef, Release.
_HR_INIT, _ADD_TAB, _DELETE_TAB = 3, 4, 5
_CLSCTX_INPROC_SERVER = 0x1


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]


def _guid(text: str) -> _Guid:
    guid = _Guid()
    ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(guid))
    return guid


def _call(pointer, slot: int, *args) -> int:
    vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *[ctypes.c_void_p] * len(args))
    return prototype(vtable[slot])(pointer, *args)


def _taskbar_tab(hwnd: int, slot: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    pointer = ctypes.c_void_p()
    try:
        # Only called on Qt's GUI thread, where Qt has already set up COM.
        ole32 = ctypes.oledll.ole32
        clsid, iid = _guid(CLSID_TASKBAR_LIST), _guid(IID_TASKBAR_LIST)
        ole32.CoCreateInstance(
            ctypes.byref(clsid), None, _CLSCTX_INPROC_SERVER, ctypes.byref(iid), ctypes.byref(pointer)
        )
        if not pointer.value:
            return False
        if _call(pointer, _HR_INIT) < 0:
            return False
        return _call(pointer, slot, ctypes.c_void_p(int(hwnd))) >= 0
    except Exception as error:
        logger.warning(f"taskbar button change failed: {error}")
        return False
    finally:
        if pointer.value:
            try:
                _call(pointer, 2)  # Release
            except Exception:
                pass


def hide_taskbar_button(hwnd: int) -> bool:
    """Take the window's button off the taskbar (the window itself stays)."""
    return _taskbar_tab(hwnd, _DELETE_TAB)


def show_taskbar_button(hwnd: int) -> bool:
    return _taskbar_tab(hwnd, _ADD_TAB)
