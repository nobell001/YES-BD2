"""Is the bottom-right skill bar empty (every slot 1-5 a bare 「+」)?

YES-BD2 #168 (v0.5.65 简中 1920x1080, 2026-12-21): all three groups of the
player's bar in 梦幻广场 showed 1-5 as empty 「+」 circles (six frames); the
tool switched groups, found no 制作料理 and said only 「三个技能组中都未稳定
识别到制作料理技能」.  #159 (海岸沙滩) was the same bar on bright sand.

An empty slot is a thin light 「+」 (two ~2 px lines, ~28 px long at
1920x1080) in the middle of its ring.  Each arm is checked against the pixels
4 px either side of it, so a bright background (sand, the 梦幻广场 lights)
lifts both and cancels out.  A skill icon has no such thin cross: measured on
the skill-bar fixtures every filled slot scores ≤ 27 and most go negative,
while empty slots score 12-82 (#159 sand 12.6 the lowest).  The bar counts as
empty only when all five slots pass, so one odd slot never decides it.
"""

from __future__ import annotations

import numpy as np

from src.tasks.map_trade.action_icons import ACTION_SLOT_CENTERS_REFERENCE

REFERENCE = (1920, 1080)
ARM = 13  # half a 「+」 arm, reference px
WINDOW = 8  # the 「+」 sits a few px off the slot's icon centre
SIDE = 4  # the pixels beside an arm
PLUS_MIN = 11.0
# One slot alone is bare above this (a filled slot scores 27 at most).
PLUS_SURE = 32.0


def _gray(frame) -> np.ndarray | None:
    if frame is None or getattr(frame, "size", 0) == 0 or frame.ndim != 3:
        return None
    import cv2

    height, width = frame.shape[:2]
    if (width, height) != REFERENCE:
        frame = cv2.resize(frame, REFERENCE, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(np.ascontiguousarray(frame[..., :3]), cv2.COLOR_BGR2GRAY).astype(np.float32)


def plus_score(gray: np.ndarray, centre: tuple[int, int]) -> float:
    """How clearly a thin 「+」 sits near ``centre`` (reference px)."""
    cx, cy = centre
    best = -255.0
    for dy in range(-WINDOW, WINDOW + 1):
        for dx in range(-WINDOW, WINDOW + 1):
            x, y = cx + dx, cy + dy
            row = gray[y, x - ARM : x + ARM + 1]
            col = gray[y - ARM : y + ARM + 1, x]
            beside_row = 0.5 * (gray[y - SIDE, x - ARM : x + ARM + 1].mean() + gray[y + SIDE, x - ARM : x + ARM + 1].mean())
            beside_col = 0.5 * (gray[y - ARM : y + ARM + 1, x - SIDE].mean() + gray[y - ARM : y + ARM + 1, x + SIDE].mean())
            # A broken arm (an icon edge crossing) is held down by its darkest part.
            across = min(row.mean(), row.min() + 40) - beside_row
            down = min(col.mean(), col.min() + 40) - beside_col
            best = max(best, min(across, down))
    return float(best)


def slot_scores(frame) -> list[float]:
    gray = _gray(frame)
    if gray is None:
        return []
    return [round(plus_score(gray, centre), 1) for centre in ACTION_SLOT_CENTERS_REFERENCE.values()]


def bar_empty(frame) -> bool:
    """All five slots of the group on screen are bare 「+」."""
    scores = slot_scores(frame)
    return len(scores) == len(ACTION_SLOT_CENTERS_REFERENCE) and min(scores) >= PLUS_MIN
