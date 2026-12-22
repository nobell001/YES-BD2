"""The little picture in front of a saved preset's name (預設陣形).

Leo 2026-12-16 「預設隊伍前面會有自定圖示…可以讓程式和遊戲裡面的圖示一樣。這個可以讓用戶設定」:
the player picks the same picture on the 推剧情 page, and 推剧情 then uses
the row that shows it (several presets can share a name: four were called
「預設」 on Leo's 2K).

The game (2K 桌面分身 繁中, 2026-12-17 00:46, 1920x1080 reference points):
- the row's pencil (x 1499) opens 「設定預設資訊」: 21 pictures, each in 6
  colours (white red blue green yellow purple, in that order); a new preset
  gets 01 white (the flag);
- the picture sits at x 402-442, centred on the name bar (row 1 of the list
  at its top: name y 348, picture 331-371), the glyph about 34x36, in the
  picker's bright colour; the battle list shows it at the same pixels; the
  「使用預設」 dialog does not show it.

``assets/ui/preset_icons/preset_icon_NN.png`` are the picker's white glyphs
(grey = coverage), cut from that capture: the 推剧情 page tints them, and
the shapes are matched here after both are cut to their outline and scaled
to one size (8 test rows 8/8 right, best 0.04-0.11 against 0.17+ for the
next).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from src.utils import image_io

ICON_DIR = Path(__file__).resolve().parents[3] / "assets" / "ui" / "preset_icons"
ICON_COUNT = 21
# The game's order in the picker, with the glyph's RGB as read on a row.
COLORS: dict[str, tuple[int, int, int]] = {
    "white": (255, 255, 255),
    "red": (255, 68, 67),
    "blue": (66, 190, 255),
    "green": (46, 212, 141),
    "yellow": (225, 190, 79),
    "purple": (190, 127, 255),
}
COLOR_WORDS = {
    "white": "白",
    "red": "红",
    "blue": "蓝",
    "green": "绿",
    "yellow": "黄",
    "purple": "紫",
}

ROW_ICON_X = (400, 447)  # the name text starts right of 447
ROW_ICON_HALF = 27  # px above / below the name bar's centre (glyph 36 tall)
ROW_GLYPH = 128  # brightest channel of a glyph pixel (anti-aliased edges half in)
ROW_BRIGHT = 150  # glyph pixels the colour is read from
SHAPE_SIDE = 20
SHAPE_BEST = 0.15  # mean difference of the scaled outlines (right: 0.04-0.11)
SHAPE_MARGIN = 0.05  # ahead of the next picture (live: 0.10+)
MIN_GLYPH_PIXELS = 60


def icon_path(number: int) -> Path:
    return ICON_DIR / f"preset_icon_{int(number):02d}.png"


def valid_icon(number: object) -> int:
    """1-21, or 0 (no picture chosen)."""
    try:
        value = int(number)
    except (TypeError, ValueError):
        return 0
    return value if 1 <= value <= ICON_COUNT else 0


def valid_color(name: object) -> str:
    """A colour's name, or "" (any colour)."""
    text = str(name or "").strip().lower()
    return text if text in COLORS else ""


def _outline(mask: np.ndarray) -> np.ndarray | None:
    """The mask cut to its bounding box, centred in a square, SHAPE_SIDE wide."""
    ys, xs = np.nonzero(mask)
    if len(ys) < MIN_GLYPH_PIXELS:
        return None
    part = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1].astype(np.uint8) * 255
    height, width = part.shape
    side = max(height, width)
    square = np.zeros((side, side), np.uint8)
    top, left = (side - height) // 2, (side - width) // 2
    square[top : top + height, left : left + width] = part
    small = cv2.resize(square, (SHAPE_SIDE, SHAPE_SIDE), interpolation=cv2.INTER_AREA)
    return small.astype(np.float32) / 255.0


@lru_cache(maxsize=1)
def _templates() -> dict[int, np.ndarray]:
    shapes = {}
    for number in range(1, ICON_COUNT + 1):
        grey = image_io.read(icon_path(number), cv2.IMREAD_GRAYSCALE)  # 中文安装路径也读得到
        if grey is None:
            continue
        outline = _outline(grey > 128)
        if outline is not None:
            shapes[number] = outline
    return shapes


def nearest_color(rgb) -> str:
    rgb = np.asarray(rgb, dtype=np.float32)
    return min(COLORS, key=lambda name: float(np.sum((np.array(COLORS[name]) - rgb) ** 2)))


def read_glyph(part_bgr: np.ndarray) -> tuple[int, str] | None:
    """(picture number, colour name) of one cut-out row picture, None if
    nothing in it looks like one of the 21 pictures."""
    if part_bgr is None or part_bgr.ndim != 3 or part_bgr.size == 0:
        return None
    part = part_bgr[:, :, :3].astype(np.int16)
    # Every colour has a channel at 190+ (green's 212 the lowest); the bar
    # (58,61,65) and the list around it are dark.  Brightness, not the
    # difference from the crop's median, so a crop reaching past the bar
    # (name read a few px off) still reads.
    mask = part.max(axis=2) >= ROW_GLYPH
    outline = _outline(mask)
    if outline is None:
        return None
    scores = sorted(
        (float(np.abs(outline - shape).mean()), number) for number, shape in _templates().items()
    )
    if not scores or scores[0][0] > SHAPE_BEST:
        return None
    if len(scores) > 1 and scores[1][0] - scores[0][0] < SHAPE_MARGIN:
        return None
    core = mask & (part.max(axis=2) > ROW_BRIGHT)
    if not core.any():
        return None
    blue, green, red = part[core].mean(axis=0)
    return scores[0][1], nearest_color((red, green, blue))


def read_row_icon(frame_1080: np.ndarray, name_y: int) -> tuple[int, str] | None:
    """The picture in front of the preset name whose bar is centred at name_y."""
    if frame_1080 is None or frame_1080.ndim != 3:
        return None
    top = max(0, int(name_y) - ROW_ICON_HALF)
    bottom = min(frame_1080.shape[0], int(name_y) + ROW_ICON_HALF)
    return read_glyph(frame_1080[top:bottom, ROW_ICON_X[0] : ROW_ICON_X[1]])


def same_icon(read: tuple[int, str] | None, number: int, color: str) -> bool:
    """The read picture is the player's (any colour when none was chosen)."""
    if not number:
        return True
    if read is None:
        return False
    return read[0] == number and (not color or read[1] == color)


def describe(number: int, color: str) -> str:
    """For the log: 「图示 5 蓝」."""
    if not number:
        return ""
    word = COLOR_WORDS.get(color, "")
    return f"图示 {number}{(' ' + word) if word else ''}"
