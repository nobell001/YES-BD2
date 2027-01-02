"""ok-script's own start-up resize takes a maximised game window out of that
state first.

YES-BD2 #227 (2027-01-02, 2560x1600 at 150%): the game window was maximised
(2560x1494, not 16:9), so ok-script set it to 1920x1080 with SetWindowPos
alone.  Windows then keeps the window 「maximised」 at the small size and
Windows Graphics Capture cuts it as a maximised one: frames of 1920x1114
instead of 1924x1127, the game's picture 2 px too far left and 11 px too far
up with a black strip under it.  Everything read at a fixed place was off:
「更换」 was half outside its box, so 塔洛斯 stopped with 「读不到 TEAM1」.

The tool's own resize (src/ui/manual_resolution.py) restores such a window
before it sizes it; this does the same for ok-script's.
"""

from __future__ import annotations

import time

from ok.device.capture_methods.hwnd_window import HwndWindow
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

_MARKER = "_ok_bd2_leaves_maximised"
LEAVE_LOOKS, LEAVE_GAP_SECONDS = 20, 0.05


def leave_maximised(hwnd: int, *, backend=None, sleep=time.sleep) -> bool:
    """A maximised window is a normal one again; False when it was not
    maximised or stays so."""
    if backend is None:
        from src.ui.manual_resolution import Win32WindowBackend

        backend = Win32WindowBackend()
    try:
        if not hwnd or not backend.is_window(hwnd) or not backend.is_maximized(hwnd):
            return False
        backend.restore(hwnd)
        for _ in range(LEAVE_LOOKS):
            if not backend.is_maximized(hwnd):
                logger.info("the game window was maximised: restored before it is resized")
                return True
            sleep(LEAVE_GAP_SECONDS)
        logger.warning("the game window stays maximised")
    except Exception as exc:
        logger.warning(f"could not restore the maximised game window: {exc}")
    return False


def install(window_class: type = HwndWindow) -> None:
    if getattr(window_class, _MARKER, False):
        return
    original = window_class.try_resize_to

    def try_resize_to(self, resize_to):
        # Switched off in the settings: ok-script leaves the window alone too.
        if self.global_config.get_config("Basic Options").get("Auto Resize Game Window"):
            leave_maximised(int(getattr(self, "hwnd", 0) or 0))
        return original(self, resize_to)

    window_class.try_resize_to = try_resize_to
    setattr(window_class, _MARKER, True)
