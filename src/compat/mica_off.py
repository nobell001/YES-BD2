"""Take the Windows 11 Mica background off the main window for good.

qfluentwidgets turns Mica on in the window's constructor; we turn it off again
(install._use_flat_background).  Its ``removeBackgroundEffect`` leaves half of
it (read in the library, YES-BD2 #210, found by Leo 2026-12-31):

- DWMWA_SYSTEMBACKDROP_TYPE stays 2 (Mica): Windows goes on making a backdrop
  that nobody sees behind an opaque window;
- in the dark theme ``setMicaEffect`` leaves the shared request at
  WCA_USEDARKMODECOLORS, so the "off" goes to the wrong attribute;
- the frame margins stay at Mica's 16777215.

Whether this ever reset a display driver is not known; it is extra work for
the desktop composer that the tool never wanted.
"""

from __future__ import annotations

import ctypes
import sys

WCA_ACCENT_POLICY = 19
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NONE = 1
# Windows 11 before build 22523 has an undocumented on/off attribute instead.
OLD_MICA_ATTRIBUTE = 1029
WINDOWS_11 = 22000
BACKDROP_BUILD = 22523


def finish(window, build: int | None = None) -> bool:
    """After ``setMicaEffectEnabled(False)``: True when the rest was undone."""
    if build is None:
        if sys.platform != "win32":
            return False
        build = sys.getwindowsversion().build
    if build < WINDOWS_11:
        return False
    effect = window.windowEffect
    handle = int(window.winId())
    effect.winCompAttrData.Attribute = WCA_ACCENT_POLICY
    effect.removeBackgroundEffect(handle)
    if build < BACKDROP_BUILD:
        attribute, value = OLD_MICA_ATTRIBUTE, 0
    else:
        attribute, value = DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE
    effect.DwmSetWindowAttribute(handle, attribute, ctypes.byref(ctypes.c_int(value)), 4)
    # The margins every frameless window has: its shadow and round corners.
    effect.addShadowEffect(handle)
    return True
