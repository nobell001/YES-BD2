"""镜中之战 背景模式 (game update 2026-12-05) and its 重复战斗 on 主页.

The auto-battle dialog got a 「背景模式」 switch (繁中 说明: 「啟用後，開始戰鬥
時，鏡中之戰和黃金競技場的重複戰鬥將在背景中持續進行。」).  With it on,
开始战斗 takes the game straight back to 主页 and the battles go on there by
themselves (Leo's 4K 繁中 screenshots, 2026-12-05):

* running: the left icon grid gets an icon 「0/3 重複戰鬥」 and the PVP card at
  the bottom right reads 「重複戰鬥中 0/3」;
* finished: the icon reads 「完成 重複戰鬥」 and the card 「重複戰鬥完成 3/3」;
* pressing the finished icon opens 「重複戰鬥結果」 (简中 反复战斗结果) with a ✕,
  the same popup a battle in front ends with.

Leo 2026-12-05: 「按下背景模式然後戰鬥後就可以放著不管進行下個動作了」.

The 简中 client words it differently (Leo's 4K 简中 live test 2026-12-05,
frames in .local-dev/bg-1205): the toast 「镜中之战自动战斗已开始。」, the
icon 「0/3 自动战斗」 → 「完成 自动战斗」, the card 「自动战斗中 0/3」 →
「自动战斗结束 3/3」; its 说明 row is 「后台模式」.  The 繁中 words come in as
重复战斗 (OpenCC).  自动战斗 is also the PVP stage button and the dialog's
title, so these words are only read in the 主页 icon / card boxes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.utils.ocr_count import parse_count
from src.utils.ocr_utils import normalize_ocr_text

REPEAT_WORDS = ("重复战斗", "反复战斗", "自动战斗")
DONE_WORDS = ("完成", "结束")
RUNNING = "running"
DONE = "done"

# The dialog row's label and its 说明 (any one is enough to know the row).
BACKGROUND_ROW_PATTERNS = [
    r"背景模式",
    r"后台模式",
    r"背景中持续",
    r"后台持续",
]


@dataclass(frozen=True)
class RepeatState:
    state: str  # RUNNING or DONE
    done_count: int | None = None
    total: int | None = None

    @property
    def running(self) -> bool:
        return self.state == RUNNING

    @property
    def done(self) -> bool:
        return self.state == DONE

    def count_words(self) -> str:
        if self.done_count is None or self.total is None:
            return ""
        return f"{self.done_count}/{self.total}"

    def words(self) -> str:
        count = self.count_words()
        return ("后台战斗已打完" if self.done else "后台战斗进行中") + (f" {count}" if count else "")


def _compact(text: object) -> str:
    return "".join(str(text or "").split())


def has_repeat_word(text: object) -> bool:
    compact = _compact(text)
    return any(word in compact for word in REPEAT_WORDS)


def parse_repeat_state(text: object) -> RepeatState | None:
    """What one read of the icon (or the PVP card) says, None without the word.

    「完成」 next to the word = finished.  A count N/M with N = M = finished
    too (the card can be read without its 完成).  Otherwise it is running.
    """
    compact = _compact(text)
    if not any(word in compact for word in REPEAT_WORDS):
        return None
    count = parse_count(str(text or ""))
    done_count, total = count if count else (None, None)
    if any(word in compact for word in DONE_WORDS):
        return RepeatState(DONE, done_count, total)
    if done_count is not None and done_count == total:
        return RepeatState(DONE, done_count, total)
    return RepeatState(RUNNING, done_count, total)


def merge_states(*states: RepeatState | None) -> RepeatState | None:
    """The icon and the card together: 完成 on either wins (the other may lag
    a frame), else running, else None."""
    seen = [state for state in states if state is not None]
    for state in seen:
        if state.done:
            return state
    return seen[0] if seen else None


# The toast right after 开始战斗 (简中 「镜中之战自动战斗已开始。」); the 繁中
# one is not seen yet, its words are guessed from the icon (重複戰鬥).
STARTED_TOAST = re.compile(r"(自动|重复|反复)战斗已开始")


def started_toast_read(text: object) -> bool:
    return bool(STARTED_TOAST.search(_compact(text)))


def background_row_read(text: object) -> bool:
    normalized = normalize_ocr_text(text)
    return any(re.search(pattern, normalized) for pattern in BACKGROUND_ROW_PATTERNS)
