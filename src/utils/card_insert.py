"""The black page after a cartridge is chosen now and then: 「未插好游戏卡」, the
cartridge stands half out and is tapped several times quickly.

2K English client 2026-12-24 (「The Pack wasn't properly inserted. / Start the
game by tapping it multiple times.」): Enter, Enter and Space 4 to 6 seconds
apart did nothing and 推剧情 stopped as stuck; five quick clicks started it.
"""

import numpy as np

from src.utils.ocr_utils import normalize_ocr_text

WORDS = ("未插好游戏卡",)
# 1080p.  Its key cap is English on every client, whatever the line under it says.
KEY_CAP = "enterorspace"
KEY_CAP_BOX = (860, 690, 1060, 745)
TAP_POINT = (960, 655)  # the ring over the cartridge
TAPS = 5
TAP_GAP = 0.12
DARK_MAX_MEAN = 12.0  # above and below the cartridge the page is black


def shown(frame_1080, boxes) -> bool:
    """The page is up: by its line, or by its key cap on a black picture."""
    capped = False
    for box in boxes or ():
        name = normalize_ocr_text(getattr(box, "name", ""))
        if any(word in name for word in WORDS):
            return True
        x, y = box.x + box.width / 2, box.y + box.height / 2
        left, top, right, bottom = KEY_CAP_BOX
        capped = capped or (KEY_CAP in name and left <= x <= right and top <= y <= bottom)
    return capped and max(float(np.mean(part)) for part in (frame_1080[:300], frame_1080[900:])) < DARK_MAX_MEAN
