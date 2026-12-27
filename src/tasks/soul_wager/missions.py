"""魂之盘's missions (Leo 2026-12-27 「魂之盤右上角有紅色驚嘆號可以領5000」「這個要會點」).

The lobby's clipboard at the upper right carries a red 「!」 while something
waits; behind it are five lines 「挑战魂之盘战斗 n/n」, 1,000 阿勒亚筹码 each,
with a round pink button while they can be taken and 「全部获得」 below them.
Seen in Leo's 简中 pictures and taken once in the 4K clone (1920x1080,
2026-12-27): afterwards the lines carry grey ticks and 「全部获得」 stays, grey.
繁中 reads the same after game_text (「任務」「全部獲得」).
"""

from __future__ import annotations

import cv2

from src.utils.ocr_utils import normalize_ocr_text

SIZE = (1920, 1080)  # every place here is measured on this
ICON_POINT = (1480, 58)  # in the lobby
BADGE_ROI = (1482, 30, 26, 26)
# The red 「!」 fills about an eighth of that square; the hall behind it none.
BADGE_RED_SHARE = 0.05
TITLE_ROI = (220, 25, 200, 55)
TITLE_WORD = "任务"
BACK_POINT = (172, 50)
ROW_X, FIRST_ROW_Y, ROW_PITCH, ROWS = 1732, 160, 120, 5
RING = 40  # half of the square looked at around a line's button
RING_PINK_SHARE = 0.08  # 0.18 while it can be taken
ALL_ROI = (1540, 970, 260, 70)
ALL_WORDS = ("全部获得", "全部领取")
ALL_POINT = (1662, 1003)
EMPTY_POINT = (960, 22)  # closes what comes up over the page
# About a second after 「全部获得」 a layer 「REWARD … 点击画面即可返回。」 covers the
# page and stays until a press; the title is still read through it (4K clone
# 2026-12-27: the first press on back only closed it, 11 s lost).
REWARD_ROI = (700, 300, 520, 720)
REWARD_WORDS = ("点击画面即可返回", "reward")


def _share(frame, roi, mask) -> float:
    x, y, w, h = roi
    part = frame[y : y + h, x : x + w]
    if part.size == 0:
        return 0.0
    return float(mask(cv2.cvtColor(part, cv2.COLOR_BGR2HSV)).mean())


def badge_lit(frame) -> bool:
    """Is the red 「!」 on the lobby's clipboard?  ``frame`` at 1920x1080."""

    def red(hsv):
        hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        return ((hue < 8) | (hue > 172)) & (sat > 150) & (val > 150)

    return _share(frame, BADGE_ROI, red) >= BADGE_RED_SHARE


def on_page(title_boxes) -> bool:
    return any(TITLE_WORD in normalize_ocr_text(box.name) for box in title_boxes)


def reward_up(boxes) -> bool:
    texts = [normalize_ocr_text(box.name).lower() for box in boxes]
    return any(word in text for text in texts for word in REWARD_WORDS)


def waiting(frame) -> int:
    """How many lines carry the pink button."""

    def pink(hsv):
        hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        return (hue > 155) & (hue < 175) & (sat > 90) & (val > 180)

    count = 0
    for row in range(ROWS):
        y = FIRST_ROW_Y + ROW_PITCH * row
        roi = (ROW_X - RING, y - RING, 2 * RING, 2 * RING)
        count += _share(frame, roi, pink) >= RING_PINK_SHARE
    return count


def all_point(boxes) -> tuple[int, int]:
    """「全部获得」 where it is read, else where it was seen."""
    for box in boxes:
        if any(word in normalize_ocr_text(box.name) for word in ALL_WORDS):
            return round(box.x + box.width / 2), round(box.y + box.height / 2)
    return ALL_POINT
