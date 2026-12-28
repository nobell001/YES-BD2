"""What the 装备制作 pages look like, told from a few pixels instead of OCR.

Leo 2026-12-28: 2,000 pieces should take 5 s, not 12.  Most of a round went
on fixed waits and on reading text that had not changed.  The game draws all
buttons of these pages as the same flat cream pill, dimmed while a dialog
covers the page, so one look (~30 ms) tells which page is up.  These are only
hints of *when* to go on: names, levels and counts are still read, or are the
very same pixels as a picture that was read.
"""

from __future__ import annotations

import cv2
import numpy as np

from src.tasks.enhance_dialog import crop_reference

CREAM_BGR = (209, 217, 221)
CREAM_NEAR = 16
CREAM_FLAT = 10

# Parts of the pills without text, in any language (1920x1080), 2K clone 2026-12-22.
RECIPE_PILL = (1028, 1000, 30, 22)  # 强化设置
CANCEL_PILL = (830, 811, 90, 5)  # 强化设置 window: 取消
START_PILL = (1000, 811, 90, 5)  # 强化设置 window: 强化
CONFIRM_PILL = (860, 782, 200, 5)  # 强化结果 window: 确认

# Label and number of the two rows of the 强化设置 window (two-line English
# labels put the number lower), left of the − buttons.
LEVEL_ROW = (585, 320, 205, 101)
COUNT_ROW = (585, 560, 205, 101)
RECIPE_NAME = (225, 84, 330, 40)
RESULT_TITLE = (880, 262, 160, 50)

SAME_MEAN = 1.5
SAME_MOST = 40
TEXT_WHITE = 130
TEXT_APART = 3  # pixels at 1080p; +5 for +9 is 16
ALIKE = 0.92
ALIKE_BRIGHTNESS = 0.15


def lit(frame, pill) -> bool:
    crop = crop_reference(frame, pill)
    if crop.size == 0 or crop.ndim != 3:
        return False
    pixels = crop.reshape(-1, crop.shape[-1])[:, :3]
    if np.abs(pixels.mean(axis=0) - CREAM_BGR).max() > CREAM_NEAR:
        return False
    return float(pixels.std(axis=0).max()) <= CREAM_FLAT


def page_of(frame) -> str:
    """"recipe", "settings", "result" or "" (between two of them, or
    something else)."""
    recipe, cancel, start, confirm = (
        lit(frame, pill) for pill in (RECIPE_PILL, CANCEL_PILL, START_PILL, CONFIRM_PILL)
    )
    if recipe:
        return "" if cancel or start or confirm else "recipe"
    if confirm:
        return "result"  # its wide 确认 lies under both of the other strips
    return "settings" if cancel and start else ""


def picture(frame, roi):
    """The pixels of ``roi``, to be compared later."""
    return crop_reference(frame, roi).copy()


def same_text(kept, seen) -> bool:
    """Not one letter or digit differs: stricter than any "looks alike", as
    2,000 and 2,008 look very much alike.  Only the white text counts, not
    the window's glow nor the coin.  The game draws its letters anew now and
    then, their edges a pixel wider or thinner (41-101 pixels, none two wide,
    2K clone 2026-12-28); another digit differs in spots of its own width."""
    if kept is None or seen is None or kept.shape != seen.shape or kept.size == 0:
        return False
    a, b = (crop[..., :3].min(axis=2) > TEXT_WHITE for crop in (kept, seen))
    scale = kept.shape[0] / LEVEL_ROW[3]
    spot = max(2, round(2 * scale))
    apart = cv2.erode((a != b).astype(np.uint8), np.ones((spot, spot), np.uint8))
    return bool(a.any()) and int(apart.sum()) <= TEXT_APART * scale * scale


def same_pixels(kept, seen) -> bool:
    """The picture stands still."""
    if kept.shape != seen.shape or kept.size == 0:
        return False
    apart = np.abs(kept.astype(np.int16) - seen.astype(np.int16))
    return float(apart.mean()) <= SAME_MEAN and int(apart.max()) <= SAME_MOST


def alike(kept, seen) -> bool:
    """The same words on a background that glows a little; dimmed or half
    faded in is not it."""
    if kept is None or seen is None or kept.shape != seen.shape or kept.size == 0:
        return False
    a, b = kept.astype(np.float32).mean(axis=2), seen.astype(np.float32).mean(axis=2)
    if abs(a.mean() - b.mean()) > ALIKE_BRIGHTNESS * max(float(a.mean()), 1.0):
        return False
    a, b = a - a.mean(), b - b.mean()
    norm = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return norm > 1e-6 and float((a * b).sum()) / norm >= ALIKE
