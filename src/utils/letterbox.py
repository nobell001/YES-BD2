"""Black bars around the game's picture (a window that is not 16:9).

The game draws its 16:9 picture in the middle of a window of any other
shape and fills the rest with black: bars above and below on a taller
window (16:10 screens), at the sides on a wider one.  Two player pictures
show it (2538x1544 and a 16:10 window, tests/fixtures/letterbox/).

Tasks that set the game to 1920x1080 first (game_size.fixed_for_run) never
see the bars.  推剧情 runs on the player's own window, so a point measured
on a 16:9 picture (the battle's auto toggle at the top) landed in the top
bar: player 2026-12-09 「它点的地方太高了，点不到自动战斗那个按钮」.

``content_rect`` says where the game's picture is; ``to_frame`` turns a
1920x1080 point on that picture into one on the whole window.
"""

from __future__ import annotations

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
