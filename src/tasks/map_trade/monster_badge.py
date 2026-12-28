"""The skull badge under the field's minimap: monsters are left on this map.

2K 繁中 2026-12-28, 第1章 with a story replay left half way: 压制 was grey on
both battle areas though it had not been pressed all week, and the badge
showed 5.  The replay played to its end, 压制 lit up at the same 12/80; after
the press the badge was gone.  So a grey 压制 beside this badge was not done.

Only the skull is matched: the number over its jaw reads as 「5」「65」「B5」 or
nothing.  The badge lists what is left (hidden items, pickups, monsters) from
left to right, so the skull moves right while there is something to absorb; a
chest (「2」 in towns) can stand in its place.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2

from src.utils import image_io
from src.utils.image_utils import template_match_response

TEMPLATE = (
    Path(__file__).resolve().parents[3]
    / "recognition-assets"
    / "template-assets"
    / "field"
    / "monsters_left_skull.png"
)
# 1920x1080: alone the skull is at x 150-181, third in the row at x 249-280,
# y 290-312.
SEARCH_RECT = (132, 276, 200, 54)
SCALES = (0.94, 1.0, 1.06)
# Live badges 0.97-1.00 (one under a JPEG); the best of 650 other pictures
# 0.80, a chest 0.73.
MIN_SCORE = 0.88


@lru_cache(maxsize=1)
def _template():
    image = image_io.read(TEMPLATE)
    return None if image is None else cv2.cvtColor(image[..., :3], cv2.COLOR_BGR2GRAY)


def score(frame) -> float:
    """How well the skull matches in the badge's place (0 when unreadable)."""
    template = _template()
    if template is None or frame is None:
        return 0.0
    height, width = frame.shape[:2]
    x, y, w, h = SEARCH_RECT
    sx, sy = width / 1920, height / 1080
    patch = frame[round(y * sy) : round((y + h) * sy), round(x * sx) : round((x + w) * sx)]
    if patch.size == 0:
        return 0.0
    patch = cv2.cvtColor(patch[..., :3], cv2.COLOR_BGR2GRAY)
    patch = cv2.resize(patch, (w, h), interpolation=cv2.INTER_AREA if sx >= 1 else cv2.INTER_CUBIC)
    best = 0.0
    for scale in SCALES:
        size = (round(template.shape[1] * scale), round(template.shape[0] * scale))
        resized = cv2.resize(template, size, interpolation=cv2.INTER_AREA)
        best = max(best, float(template_match_response(patch, resized, None, zero_mean=True).max()))
    return best


def monsters_left(frame) -> bool:
    return score(frame) >= MIN_SCORE
