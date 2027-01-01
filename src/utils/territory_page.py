"""The 领地 (生活游戏卡带「TERRITORY」), told by its name at the top left.

It has the field's 「H」 house at the top right, but no minimap, no 「C」/「M」
caps and no page title where other pages have theirs, so nothing knew it (2K
clone 2027-01-01): a tool opened while the game stood there waited 6 min 19 s
for a login, and 每周跑图 looked for a way home for 20 s.
"""

from __future__ import annotations

import re

from src.utils.game_text import to_tool_text
from src.utils.ocr_utils import normalize_ocr_text

TITLE_ROI = (120, 20, 200, 65)  # x, y, w, h at 1920x1080
TITLE_RELATIVE_ROI = (120 / 1920, 20 / 1080, 320 / 1920, 85 / 1080)  # left, top, right, bottom
TITLE_WORDS = ("领地", "territory")
# Alone: 「领地扩增」 and 「领地讨伐」 are pages of their own.  The 「?」 beside
# the name reads as 「？」, 「2」, 「K?」, 「C」 or nothing (2K clone, 6 of 245).
TITLE = re.compile(r"^(?:领地[^一-鿿]{0,3}|territory[^a-z一-鿿]{0,3})$")


def named(boxes, shape) -> bool:
    """「领地」 stands at the top left (whole-frame boxes)."""
    left, top, right, bottom = TITLE_RELATIVE_ROI
    height, width = shape[:2]
    for box in boxes or ():
        try:
            x = (box.x + box.width / 2) / width
            y = (box.y + box.height / 2) / height
        except (AttributeError, TypeError):
            continue
        if left <= x <= right and top <= y <= bottom and titled(getattr(box, "name", "")):
            return True
    return False


def titled(text: object) -> bool:
    return bool(TITLE.match(normalize_ocr_text(to_tool_text(str(text or "")))))
