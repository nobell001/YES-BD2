"""An NPC's 天赋技能 panel left open on the field (no clicks here).

F next to an NPC opens his panel: bottom left 「天赋技能」 over a row of
talent cards, each 「<talent> / 选择 / <level>」 (偷窃, 砍价…).  While it is
open the field's C/H/M/Q keys are hidden, so the minimap, ≡ and the way home
all fail.

Live 4K main desktop 2026-12-06 (偷窃 then 跑图, ch5): the character still
stood by 坠入爱河的青年 after the steal; the map run did not see the circle's
hand, took the NPC's 「对话」 balloon and the townsfolk for a 派遣 crowd and
pressed F once — his panel opened and ch5-7 failed.  Esc closes it (live).

Words come both ways: ``BaseBD2Task.ocr`` turns 繁中 into 简中, the raw
繁中 spelling is listed too for a read that skipped that step.
"""

from __future__ import annotations

import re

REF_W, REF_H = 1920, 1080
# Reference 1920x1080 rectangle (x, y, width, height): 天赋技能 + the cards.
PANEL_RECT = (60, 640, 760, 420)
TITLE_WORDS = ("天赋技能", "天賦技能")
# Every card carries 选择 under its talent word.  A used card turns grey and
# at 1920x1080 its 选择 can be lost (player 2026-12-07, three grey 「6天」
# cards at 罗戴夫征税官), so the card's other words count too: its talent
# word, its level or 升星, its time left.
CARD_WORDS = (
    "选择", "選擇", "偷窃", "偷竊", "砍价", "讨价还价", "討價還價",
    "初级", "初級", "进阶", "進階", "高手", "达人", "達人", "传说", "傳說", "升星",
)
CARD_TIME_RE = re.compile(r"\d+\s*(日|天|小时|小時)|\d{1,2}\s*[:：]\s*\d{2}")
# Esc presses at most, each followed by a look (two Esc in a row with no
# look between go from the field to 主页).
CLOSE_PRESSES = 2
CLOSE_SETTLE_SECONDS = 0.6


def relative_rect() -> tuple[float, float, float, float]:
    """PANEL_RECT as (x0, y0, x1, y1) fractions of the frame."""
    x, y, width, height = PANEL_RECT
    return x / REF_W, y / REF_H, (x + width) / REF_W, (y + height) / REF_H


def crop(frame):
    """The panel's part of a frame (any size)."""
    height, width = frame.shape[:2]
    x0, y0, x1, y1 = relative_rect()
    return frame[round(y0 * height) : round(y1 * height), round(x0 * width) : round(x1 * width)]


def texts_of(boxes) -> list[str]:
    return [str(getattr(box, "name", "") or "").strip() for box in boxes or ()]


def talent_panel_shown(texts) -> bool:
    """Two cues: the 天赋技能 title and at least one card word (选择, its
    talent word, its level, its time left)."""
    items = [str(item or "") for item in texts or ()]
    text = "".join(items)
    if not any(word in text for word in TITLE_WORDS):
        return False
    return any(word in text for word in CARD_WORDS) or any(CARD_TIME_RE.search(item) for item in items)
