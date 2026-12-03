"""The quick-switch bar after the 2026-12-03 game update, from real pictures.

Leo's 4K PC, 繁中 client, 12-03: one picture per tab, scaled to 1920x1080
and cut to rows 780-1080 (tab names, cards, ✦/💀 badges, the 查看场域奖励资讯
switch).  ``frame(name)`` puts the strip back on a black 1080p frame.

Names: recent, weekly, shopkeeper, story, character, character_end (the
character tab scrolled to cards 9-19), battle, life.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "quick_switch"
TOP = 780
NAMES = ("recent", "weekly", "shopkeeper", "story", "character", "character_end", "battle", "life")
# The lit tab of each picture.
LIT_TAB = {
    "recent": "recent",
    "weekly": "weekly",
    "shopkeeper": "shopkeeper",
    "story": "story",
    "character": "character",
    "character_end": "character",
    "battle": "battle",
    "life": "life",
}
# Tab names as the tool reads them (real OCR of these pictures, 繁中 to 简中).
TAB_ROW_TEXT = "最近 每周奖励 店长游戏卡带 剧情游戏卡带 角色游戏卡带 战斗玩法游戏卡带 生活玩法游戏卡带"


def frame(name: str, height: int = 1080) -> np.ndarray:
    strip = cv2.imread(str(FIXTURES / f"bar_1203_tw_{name}.png"), cv2.IMREAD_COLOR)
    if strip is None:
        raise FileNotFoundError(name)
    full = np.zeros((1080, 1920, 3), dtype=np.uint8)
    full[TOP : TOP + strip.shape[0]] = strip
    if height != 1080:
        width = round(1920 * height / 1080)
        full = cv2.resize(
            full,
            (width, height),
            interpolation=cv2.INTER_AREA if height < 1080 else cv2.INTER_CUBIC,
        )
    return full


# Old pictures (before 12-03) still hold real cards, badges and marks: moved
# 40 px up (1080p) from just under the old tab names (y 897) they sit where
# the 12-03 bar puts them.  Only for card tests: the tab row stays old.
OLD_CARDS_TOP = 897
SHIFT = 40


def raised(old: np.ndarray) -> np.ndarray:
    height = old.shape[0]
    top = round(OLD_CARDS_TOP * height / 1080)
    shift = round(SHIFT * height / 1080)
    new = old.copy()
    new[top - shift : height - shift] = old[top:height]
    return new
