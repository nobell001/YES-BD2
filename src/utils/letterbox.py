"""Black bars around the game's picture (a window that is not 16:9).

The game draws its 16:9 picture in the middle of a window of any other
shape and fills the rest with black: bars above and below on a taller
window (16:10 screens), at the sides on a wider one.  Two player pictures
show it (2538x1544 and a 16:10 window, tests/fixtures/letterbox/).

Every capture cuts the bars off (``BarCutter``, put into ok-script's window
captures by src/compat/letterbox_capture.py) and every press gets them added
back, so tasks see and press a plain 16:9 picture.  A player 2026-12-24
(16:10 screen, the game's own 全屏): 「一点自动跑，游戏界面就会变成窗口模式，画面会
缩小，然后点半天点不到返回主页」.  The run's start took 2560x1600 for a size it
cannot use and made the game a small window; the game put itself back to
全屏, and with the bars in the picture 主页 was not recognised on 主页.  Now
such a screen counts as the 2560x1440 the game really draws.

``content_rect`` / ``to_frame`` are 推剧情's own older way (player 2026-12-09
「它点的地方太高了，点不到自动战斗那个按钮」); they find nothing to cut in a
picture that is already 16:9.
"""

from __future__ import annotations

import cv2
import numpy as np

REF_W, REF_H = 1920, 1080
ASPECT = REF_W / REF_H
# A window sized by hand is a pixel or two off 16:9: no bars there.
ASPECT_TOLERANCE = 0.01
# Bars thinner than this are a capture seam, not the game's bars.
BAR_LEAST = 4
# The bars are pure black; a little room for JPEG and HDR captures.
BAR_GREY_MOST = 24
BAR_DARK_SHARE = 0.98


def fit_16x9(width: int, height: int) -> tuple[int, int, int, int]:
    """The largest 16:9 rectangle in the middle of ``width`` x ``height``."""
    if width / max(1, height) > ASPECT:
        inner_w = int(round(height * ASPECT))
        return ((width - inner_w) // 2, 0, inner_w, height)
    inner_h = int(round(width / ASPECT))
    return (0, (height - inner_h) // 2, width, inner_h)


def _dark(part: np.ndarray) -> bool:
    if part.size == 0:
        return False
    grey = part.mean(axis=2) if part.ndim == 3 else part
    return float(np.mean(grey <= BAR_GREY_MOST)) >= BAR_DARK_SHARE


def content_rect(frame) -> tuple[int, int, int, int] | None:
    """(x, y, width, height) of the game's 16:9 picture inside ``frame``;
    None when the frame is 16:9 or the parts outside it are not black (the
    game fills the window, nothing to cut)."""
    if not isinstance(frame, np.ndarray) or frame.ndim not in (2, 3):
        return None
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0 or abs(width / height - ASPECT) <= ASPECT_TOLERANCE:
        return None
    x, y, inner_w, inner_h = fit_16x9(width, height)
    if x:
        if x < BAR_LEAST:
            return None
        bars = (frame[:, :x], frame[:, x + inner_w:])
    else:
        if y < BAR_LEAST:
            return None
        bars = (frame[:y], frame[y + inner_h:])
    if not all(_dark(bar) for bar in bars):
        return None
    return (x, y, inner_w, inner_h)


def crop(frame, rect):
    """The game's picture alone (a copy: OCR and resize want it whole)."""
    if rect is None:
        return frame
    x, y, inner_w, inner_h = rect
    return np.ascontiguousarray(frame[y:y + inner_h, x:x + inner_w])


def to_frame(x: float, y: float, rect, size: tuple[int, int]) -> tuple[float, float]:
    """A 1920x1080 point on the game's picture as a 1920x1080 point on the
    whole window of ``size`` (width, height), which is what clicks take."""
    if rect is None:
        return (x, y)
    left, top, inner_w, inner_h = rect
    width, height = size
    return (
        (left + x * inner_w / REF_W) * REF_W / max(1, width),
        (top + y * inner_h / REF_H) * REF_H / max(1, height),
    )


# ``BarCutter``: with bars known for this window size, only a picture that is
# really lit there (not our own or another small thing over a bar) drops them.
FILLED_DARK_SHARE = 0.5
# A picture this bright somewhere is a page, not a loading screen or a fade:
# only there the bars' real edge can be measured.
LIT_PAGE_GREY = 60
# A measured bar this close to the 16:9 one (share of the side) is that one.
SNAP_SHARE = 0.01
# How far past the 16:9 bar the real one may reach (share of the side): a
# player's 2538x1544 window had 76 and 70 rows where 16:9 says 58.
SEARCH_SHARE = 0.03


def _grey(part: np.ndarray) -> np.ndarray:
    if part.ndim == 2:
        return part
    return cv2.cvtColor(np.ascontiguousarray(part[:, :, :3]), cv2.COLOR_BGR2GRAY)


class BarCutter:
    """Where the game's picture is in each captured frame of one window.

    The bars found are kept for the window's size: a dark frame (loading, a
    fade) is cut like the page before it.  A bar is always black, a dark
    scene's edge only sometimes, so each bar's thinnest measure is the bar.
    """

    def __init__(self) -> None:
        self._size: tuple[int, int] | None = None
        self._bars: tuple[int, int] | None = None

    def _forget(self, size=None) -> None:
        self._size, self._bars = size, None

    def rect(self, frame) -> tuple[int, int, int, int] | None:
        """(x, y, width, height) of the game's picture, None for the whole
        frame (a 16:9 window, or a game that fills a window of another shape)."""
        if not isinstance(frame, np.ndarray) or frame.ndim not in (2, 3):
            return None
        height, width = frame.shape[:2]
        if width <= 0 or height <= 0:
            return None
        if self._size != (width, height):
            self._forget((width, height))
        if abs(width / height - ASPECT) <= ASPECT_TOLERANCE:
            return None
        x, y, inner_w, inner_h = fit_16x9(width, height)
        across = bool(y)  # bars above and below; else at the sides
        side = height if across else width
        plain = (y, height - inner_h - y) if across else (x, width - inner_w - x)
        if min(plain) < BAR_LEAST:
            return None

        reach = round(side * SEARCH_SHARE)
        ends = []
        for index, bar in enumerate(plain):
            depth = bar + reach
            if across:
                part = _grey(frame[:depth, ::4] if index == 0 else frame[-depth:, ::4])
            else:
                part = _grey(frame[::4, :depth] if index == 0 else frame[::4, -depth:]).T
            # Rows from the window's edge inwards.
            ends.append((part if index == 0 else part[::-1]) <= BAR_GREY_MOST)
        dark = min(float(np.mean(end[:bar])) for end, bar in zip(ends, plain))
        if dark < FILLED_DARK_SHARE:
            self._forget((width, height))
            return None
        if dark < BAR_DARK_SHARE and self._bars is None:
            return None
        if dark >= BAR_DARK_SHARE:
            inner = _grey(frame[y:y + inner_h:8, x:x + inner_w:8])
            if float(np.percentile(inner, 99)) >= LIT_PAGE_GREY:
                self._note(plain, [self._run(end, bar) for end, bar in zip(ends, plain)], side)
        first, last = self._bars or plain
        if across:
            return (0, first, width, height - first - last)
        return (first, 0, width - first - last, height)

    @staticmethod
    def _run(end: np.ndarray, bar: int) -> int:
        """How many rows from the edge are black; the 16:9 bar when the
        black goes on past where a bar can end (a dark scene)."""
        lit = np.nonzero(end.mean(axis=1) < BAR_DARK_SHARE)[0]
        lit = lit[lit >= bar]
        return int(lit[0]) if lit.size else bar

    def _note(self, plain, seen, side: int) -> None:
        if self._bars is not None:
            seen = [min(old, new) for old, new in zip(self._bars, seen)]
        near = side * SNAP_SHARE
        if all(found - bar <= near for found, bar in zip(seen, plain)):
            seen = plain
        self._bars = (int(seen[0]), int(seen[1]))
