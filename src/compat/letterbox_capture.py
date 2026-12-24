"""Cut the game's black bars off every captured frame (src/utils/letterbox.py).

ok-script gives tasks the whole client area of the game's window.  In a
window or screen that is not 16:9 the game draws bars around its picture, so
every fixed place the tool reads or presses was off.  Here the capture's
frame, ``width`` and ``height`` are the game's picture alone, and
``get_abs_cords`` / ``to_client`` turn a point on it back into a screen or
window point.  A 16:9 window is untouched.
"""

from __future__ import annotations

import numpy as np
from ok.device.capture_methods.base import BaseWindowsCaptureMethod
from ok.task.exceptions import CaptureException
from ok.util.logger import Logger

from src.utils.letterbox import BarCutter

logger = Logger.get_logger(__name__)

_MARKER = "_ok_bd2_cuts_letterbox"
_CUTTER = "_ok_bd2_bar_cutter"
_ORIGIN = "_ok_bd2_picture_origin"
_WINDOW = "_ok_bd2_window_size"


def _cut(capture, frame):
    cutter = capture.__dict__.get(_CUTTER)
    if cutter is None:
        cutter = capture.__dict__[_CUTTER] = BarCutter()
    rect = cutter.rect(frame)
    origin = (0, 0) if rect is None else (rect[0], rect[1])
    if origin != capture.__dict__.get(_ORIGIN, (0, 0)):
        height, width = frame.shape[:2]
        found = "no black bars"
        if rect is not None:
            found = f"black bars cut, picture {rect[2]}x{rect[3]} at {origin}"
        logger.info(f"game window {width}x{height}: {found}")
    capture.__dict__[_ORIGIN] = origin
    capture.__dict__[_WINDOW] = (frame.shape[1], frame.shape[0])
    if rect is None:
        return frame
    x, y, width, height = rect
    return np.ascontiguousarray(frame[y:y + height, x:x + width])


def window_size(capture) -> tuple[int, int] | None:
    """The game window's own size, black bars and all; None before a frame."""
    return getattr(capture, "__dict__", {}).get(_WINDOW)


def to_client(capture, x, y):
    """A point on the captured picture as a point in the game's window."""
    left, top = getattr(capture, "__dict__", {}).get(_ORIGIN, (0, 0))
    return x + left, y + top


def install(capture_class: type = BaseWindowsCaptureMethod) -> None:
    if getattr(capture_class, _MARKER, False):
        return

    def get_frame(self):
        # ok-script's own get_frame, with the bars cut before the size is
        # kept: another thread never sees the uncut size.
        if self.exit_event.is_set():
            return None
        try:
            frame = self.do_get_frame()
            if frame is not None:
                if frame.shape[0] <= 10 or frame.shape[1] <= 10:
                    return None
                if frame.shape[2] == 4:
                    frame = frame[:, :, :3]
                frame = _cut(self, frame)
                self._size = (frame.shape[1], frame.shape[0])
            return frame
        except Exception as exc:
            raise CaptureException(str(exc)) from exc

    def get_abs_cords(self, x, y):
        return self._hwnd_window.get_abs_cords(*to_client(self, x, y))

    capture_class.get_frame = get_frame
    capture_class.get_abs_cords = get_abs_cords
    setattr(capture_class, _MARKER, True)
