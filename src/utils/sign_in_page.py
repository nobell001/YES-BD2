"""The game's account sign-in page, read from OCR boxes.

The saved login ran out: the game asks for the account with 「Sign in with
Google」, 「Sign in with Apple」, 「Sign in with E-mail」, in English on every
client language (Leo 2027-01-02).  Only the player signs in: the tool never
presses anything there and never touches the account.  YES-BD2 PR #142
(954708775) asked for the reminder.

The auto-login (AutoLoginTask) and the way home (recovery.py) both ask here.
"""

from __future__ import annotations

import re

from src.utils.ocr_utils import normalize_ocr_text
from src.utils.title_screen import touch_text_read

# l, 1 and | for i are OCR's usual slips.
_SIGN_IN = re.compile(r"s[il1|]gn[il1|]nw[il1|]th")
_PROVIDER = re.compile(r"google|apple|email")
WAYS_NEEDED = 2
SIGN_IN_MESSAGE = (
    "游戏在等你登录账号（Google、Apple 或 E-mail）。"
    "工具不会替你登录，也不会碰你的账号；请在游戏里自己登录，登录完工具会接着跑。"
)


def shown(boxes) -> bool:
    """Two different ways to sign in, and no TOUCH TO START: one name alone
    may stand in a notice or on the settings page."""
    boxes = list(boxes or ())
    text = "".join(str(getattr(box, "name", "")) for box in boxes)
    flat = re.sub(r"[‐‑–—_.-]", "", normalize_ocr_text(text))
    return (
        len(_SIGN_IN.findall(flat)) >= WAYS_NEEDED
        and len(set(_PROVIDER.findall(flat))) >= WAYS_NEEDED
        and not touch_text_read(boxes)
    )
