"""The game's own notice box (「与服务器断开连接。重新开始游戏 (-6)」), told by
its picture before any word is read.

Leo's 4K 2027-01-02 17:40: the notice came up on a loading screen.  The ring
in the corner still said 「0%」, so the tool took it for loading and waited 95
seconds without pressing 确认, until he took the mouse himself.  The box looks
the same wherever it comes up (a black loading screen, 主页 dimmed, a town;
简中 and 繁中; 720p to 1440p; also 「網路請求超時」): one wide light button in the middle of a dark
panel.  That costs well under a millisecond, so every frame can be asked; only
when it says yes is the box read (``known_popups.server_error`` decides).
"""

from __future__ import annotations

import numpy as np

from src.utils import known_popups
from src.utils.known_popups import ServerError

# Left, top, right, bottom from the middle of the picture, in 1280x720 px.
_BUTTON = (-90, 38, 90, 56)
_PANEL = (
    (-152, 38, -112, 56),  # beside the button, left and right
    (112, 38, 152, 56),
    (-150, 71, 150, 80),  # under it
)
# Seen: button 218, panel 44.  Brighter or washed-out captures (HDR) keep the
# contrast, so that is what is asked for, not the two values themselves.
BUTTON_OVER_PANEL = 60
BUTTON_TIMES_PANEL = 1.7
PANEL_SPREAD_MAX = 25  # the panel is one flat colour
# What is read once the picture says yes: the whole box.
BOX_RELATIVE_ROI = (0.34, 0.33, 0.66, 0.65)
RELOOK_SECONDS = 1.0  # another lone-button box: read again this often at most


def _patch(frame, part) -> np.ndarray:
    height, width = frame.shape[:2]
    scale = min(width / 1280, height / 720)
    left, top, right, bottom = (round(each * scale) for each in part)
    middle_x, middle_y = width // 2, height // 2
    patch = frame[middle_y + top : middle_y + bottom : 3, middle_x + left : middle_x + right : 3]
    return patch if patch.ndim == 2 else patch[..., :3].mean(axis=2)


def box_shown(frame) -> bool:
    """A notice box with one wide button stands in the middle of the picture."""
    if frame is None or getattr(frame, "ndim", 0) < 2 or min(frame.shape[:2]) < 300:
        return False
    button = float(np.median(_patch(frame, _BUTTON)))
    for part in _PANEL:
        patch = _patch(frame, part)
        level = float(np.median(patch))
        if button - level < BUTTON_OVER_PANEL or button < level * BUTTON_TIMES_PANEL:
            return False
        if float(patch.std()) > PANEL_SPREAD_MAX:
            return False
    return True


class NoticeLook:
    """Asks each frame of a run for the notice that the connection is gone."""

    def __init__(self) -> None:
        self.error: ServerError | None = None
        self.read_at: float | None = None

    def look(self, frame, read, now: float) -> ServerError | None:
        """``read(frame)`` gives the box's OCR boxes; asked only while a box
        stands there, and not more than once per RELOOK_SECONDS."""
        if not box_shown(frame):
            self.error = self.read_at = None
            return None
        if self.read_at is None or now - self.read_at >= RELOOK_SECONDS:
            self.read_at = now
            error = known_popups.server_error(read(frame))
            self.error = error if error is not None and error.disconnected else None
        return self.error
