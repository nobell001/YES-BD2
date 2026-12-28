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
from dataclasses import dataclass, replace
from pathlib import Path

from src.utils.ocr_count import parse_count
from src.utils.ocr_utils import normalize_ocr_text, word_centre_x
from src.utils.vision_models import TemplateSpec

REPEAT_WORDS = ("重复战斗", "反复战斗", "自动战斗")
DONE_WORDS = ("完成", "结束")
# The card's small text can lose its first character (2K 桌面分身 2026-12-28:
# 「复战斗中 0/6」); 中/完成/结束 behind it keeps this off every other label.
_CARD_WORDS_CUT = re.compile(r"[复动]战斗(中|完成|结束)")
RUNNING = "running"
DONE = "done"

# Which mode the battles belong to.  黄金竞技场 runs in the background too and
# puts the same icon and the same words on 主页 (player via Leo 2026-12-27:
# 黄金竞技场 in the background was taken for 镜中之战, which was then skipped).
MODE_PVP = "镜中之战"
MODE_ARENA = "黄金竞技场"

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
    mode: str | None = None  # MODE_PVP / MODE_ARENA, None = not told
    # Both modes fight (or wait with a result) at once: the one icon was
    # showing this other mode while the card told ours.
    other: RepeatState | None = None

    @property
    def running(self) -> bool:
        return self.state == RUNNING

    @property
    def done(self) -> bool:
        return self.state == DONE

    def of(self, mode: str) -> RepeatState | None:
        """The battles of this mode among the ones seen, None when not seen."""
        if self.mode == mode:
            return self
        if self.other is not None and self.other.mode == mode:
            return replace(self.other, other=replace(self, other=None))
        return None

    def count_words(self) -> str:
        if self.done_count is None or self.total is None:
            return ""
        return f"{self.done_count}/{self.total}"

    def words(self) -> str:
        count = self.count_words()
        return ("后台战斗已打完" if self.done else "后台战斗进行中") + (f" {count}" if count else "")


def _compact(text: object) -> str:
    # 繁中 「鬥」 comes back as 「門」 from the small card text (2K frames
    # 2026-12-10: 「重複戰門中 0/3」), and 「戰」 once as 「職」 (2026-12-28:
    # 「重複職門完成」).
    text = "".join(str(text or "").split())
    return re.sub("[戰職]門", "戰鬥", re.sub("[战职]门", "战斗", text))


def has_repeat_word(text: object) -> bool:
    compact = _compact(text)
    return any(word in compact for word in REPEAT_WORDS)


def parse_repeat_state(text: object) -> RepeatState | None:
    """What one read of the icon (or the PVP card) says, None without the word.

    「完成」 next to the word = finished.  A count N/M with N = M = finished
    too (the card can be read without its 完成).  Otherwise it is running.
    """
    compact = _compact(text)
    if not any(word in compact for word in REPEAT_WORDS) and not _CARD_WORDS_CUT.search(compact):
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
    a frame), else running, else None.  The count comes from whichever of
    them was read with one (live 2026-12-27: icon 「自动战斗」, card 「1/4」)."""
    seen = [state for state in states if state is not None]
    if not seen:
        return None
    best = next((state for state in seen if state.done), seen[0])
    if best.total is None:
        counted = next((s for s in seen if s.state == best.state and s.total is not None), None)
        if counted is not None:
            best = replace(best, done_count=counted.done_count, total=counted.total)
    return best


# The icon (left grid) and the PVP card (bottom right), 1920×1080 reference.
HOME_REPEAT_ICON_ROI = (110, 135, 450, 190)
HOME_REPEAT_CARD_ROI = (1630, 935, 200, 60)
# The icon's picture lies above its words, so the search starts higher.
HOME_REPEAT_ICON_ART_ROI = (110, 110, 450, 215)

# The recent card's logo (F, left of the P card), 1920×1080 reference.  The
# repeat words lie over the P card's picture only while the recent card is the
# mode that fights: with FISHING VOYAGE there the icon said 「完成 重複戰鬥」 and
# the card nothing (home_done_guildwar_tw_2k.jpg).
HOME_RECENT_LOGO_ROI = (1410, 915, 220, 90)
_PVP_NAMES = ("MIRROR", "WARS", "镜中之战", "鏡中之戰")
_ARENA_NAMES = ("COLOSSEUM", "GOLDEN", "黄金竞技场", "黃金競技場")


def mode_named(text: object) -> str | None:
    """The mode this text names, None when it names neither (or both)."""
    compact = _compact(text).upper()
    pvp = any(name in compact for name in _PVP_NAMES)
    arena = any(name in compact for name in _ARENA_NAMES)
    if pvp == arena:
        return None
    return MODE_PVP if pvp else MODE_ARENA


# The icon's own picture tells the mode too, whatever the recent card is (live
# 2026-12-27, 简中 4K 桌面分身: 黄金竞技场 a round colosseum; 镜中之战 a mask with
# 「?」).  Only the part above the count is cut.  On the real homes on file the
# right one scores 0.90+ (also dimmed under a dialog), anything else ≤ 0.65.
HOME_REPEAT_ICON_ART = {
    MODE_PVP: TemplateSpec(
        name="home_repeat_pvp_icon",
        file_name="HomeRepeatPvpIcon.png",
        threshold=0.8,
        roi=HOME_REPEAT_ICON_ART_ROI,
        scale_ratios=(0.95, 1.0, 1.05),
    ),
    MODE_ARENA: TemplateSpec(
        name="home_repeat_arena_icon",
        file_name="HomeRepeatArenaIcon.png",
        threshold=0.8,
        roi=HOME_REPEAT_ICON_ART_ROI,
        scale_ratios=(0.95, 1.0, 1.05),
    ),
}
TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "recognition-assets" / "template-assets"
_art_cache: dict = {}


def icon_mode(frame) -> str | None:
    """The mode whose picture the 重复战斗 icon shows, None when neither."""
    from src.utils import task_vision

    if getattr(frame, "size", 0) == 0:
        return None
    best, best_score = None, 0.0
    for mode, spec in HOME_REPEAT_ICON_ART.items():
        result = task_vision.match_template(frame, spec, {}, TEMPLATE_DIR, _art_cache, min_size=5)
        if task_vision.passes_match(result, spec, {}) and result.score > best_score:
            best, best_score = mode, result.score
    return best


def home_state(icon: object, card: object, read_logo, read_icon_mode) -> RepeatState | None:
    """主页's 重复战斗 from the icon's text and the P card's text, with its mode.

    The recent card's logo names the mode only when that card itself carries
    the repeat words; the icon's picture names it always.  Should the two name
    different modes, the card speaks: its words and its logo belong together.
    ``read_logo`` / ``read_icon_mode`` are called only when needed."""
    icon_state, card_state = parse_repeat_state(icon), parse_repeat_state(card)
    if icon_state is None and card_state is None:
        return None
    card_mode = mode_named(read_logo()) if card_state is not None else None
    art = read_icon_mode()
    if card_mode and art and card_mode != art:
        other = replace(icon_state, mode=art) if icon_state is not None else None
        return replace(card_state, mode=card_mode, other=other)
    if card_mode and not art and icon_state is not None and icon_state.state != card_state.state:
        # The icon is changing between two modes: its words may be the other's.
        return replace(card_state, mode=card_mode)
    return replace(merge_states(icon_state, card_state), mode=card_mode or art)  # 有备案：图标和右下卡带两处任一读到即可


# With both modes on 主页 the one icon shows them in turns, about 3 s each
# (2K 桌面分身 繁中, 2026-12-28, scratch/pr975-live-1228).  A press opens
# whatever it shows at that moment: 黄金竞技场 still fighting → the game asks
# whether to stop it; finished → its result instead of 镜中之战's.
ICON_TURN_POLL = 0.2
ICON_TURN_LOOKS = 45  # 约 9 秒：轮一圈 6 秒，再留一点
ICON_UNREAD_LOOKS = 3


def wait_icon_turn(capture, mode: str | None, *, turning: bool, sleep) -> bool:
    """Wait until the icon shows ``mode``; True = press now.

    ``turning``: another mode is known to be there, so wait for the moment
    the icon has just changed to ``mode`` (the press then has the whole turn).
    A picture that is never told apart does not hold the press back."""
    if mode is None:
        return True
    other_seen = False
    unread = 0
    for look in range(ICON_TURN_LOOKS):
        if look:
            sleep(ICON_TURN_POLL)
        shown = icon_mode(capture())
        if shown is None:
            unread += 1
            if unread >= ICON_UNREAD_LOOKS and not other_seen:
                return True
            continue
        unread = 0
        if shown != mode:
            other_seen = True
        elif other_seen or not turning or look * ICON_TURN_POLL >= 4.0:
            return True  # 刚轮到，或只有这一个玩法
    return False


# The toast right after 开始战斗: 简中 「镜中之战自动战斗已开始。」, 繁中
# 「已開始鏡中之戰的重複戰鬥。」 (2K 桌面分身 2026-12-28).
STARTED_TOAST = re.compile(r"(自动|重复|反复)战斗已开始|已开始.{0,8}(自动|重复|反复)战斗")


def started_toast_read(text: object) -> bool:
    return bool(STARTED_TOAST.search(_simplified(text)))


def background_row_read(text: object) -> bool:
    normalized = normalize_ocr_text(text)
    return any(re.search(pattern, normalized) for pattern in BACKGROUND_ROW_PATTERNS)


# ---- 主页 with a 重复战斗 on it, seen from any task (2026-12-10) ----
#
# Player via Leo 2026-12-10 「跑商…一直卡在主页…可能是与新出的后台自动镜中之战
# 出现冲突，必须人工点击」.  Proven on Leo's 2K 桌面分身 (繁中, v0.5.38,
# diag/home-stuck-1210): with a 重复战斗 on 主页 the recent-cartridge card at
# the bottom right carries 「重複戰鬥中 x/3」 / 「重複戰鬥完成 3/3」 over its
# picture, the PVP picture check read 0.80 (0.99 without it), and 跑商 pressed
# 「MIRROR WARS 返回場域」.  The game then put up
#
# * while the battles run: 「重複戰鬥中斷 / 確定要中止鏡中之戰的重複戰鬥嗎？ /
#   重複戰鬥進度（1/3） / 取消 確認」 (確認 stops the battles);
# * once they are done, result not opened: 「重複戰鬥結果」 (OCR 反复战斗结果).
#
# Neither was known: about two minutes on each, then the same card again.

def icon_press_point(box, text: object = None) -> tuple[float, float] | None:
    """Where to press the 重复战斗 icon, from its OCR box (box coordinates):
    the word's own place in the box, never the box's centre.

    2K daily 2026-12-18 (繁中, 公会联合战 running): the 公会 icon's label grew
    to 「公會聯合戰」 and OCR joined it with the next one, 「公会联合战重复战斗」;
    its centre (405,196) is the gap between the two icons, and every press
    there (7 that night, 2 of them in 跑商) opened the 亲密度 page instead of
    the result."""
    x = word_centre_x(box, REPEAT_WORDS, text=text)
    y, height = getattr(box, "y", None), getattr(box, "height", None)
    if x is None or y is None or height is None:
        return None
    return x, float(y) + float(height) / 2


# The 中断 dialog: its title, or its question (中止/停止 … 战斗), with 取消.
# 简中 (YES-BD2 #117, player 桌面分身 2026-12-09, 40 场): 「停止自动战斗 /
# 是否要停止镜中之战自动战斗？ / 自动战斗进度（18/40） / 取消 确认」.
INTERRUPT_TITLES = ("重复战斗中断", "反复战斗中断", "自动战斗中断", "停止自动战斗", "停止重复战斗")
INTERRUPT_QUESTION = re.compile(r"(中止|中断|停止).{0,12}(重复|反复|自动)战斗")
CANCEL_WORDS = ("取消",)

# The result popup: its title plus one line, or two of its lines.
RESULT_TITLES = ("重复战斗结果", "反复战斗结果", "自动战斗结果")
RESULT_LINES = (
    re.compile(r"已完成\d*次的?战斗"),
    re.compile(r"攻击(战绩|成绩)"),
    re.compile(r"积分变化"),
    re.compile(r"(斗魂|斗志的?)奖牌.{0,4}获得量"),
    re.compile(r"胜利分"),
)


def _simplified(text: object) -> str:
    from src.utils.chinese import to_simplified

    return _compact(to_simplified(str(text or "")))


def interrupt_read(text: object) -> bool:
    """The 「重复战斗中断」 dialog's title or question in this text."""
    compact = _simplified(text)
    return any(title in compact for title in INTERRUPT_TITLES) or bool(INTERRUPT_QUESTION.search(compact))


def interrupt_cancel_box(boxes):
    """The 取消 of the 「重复战斗中断」 dialog, or None when it is not up.

    Two cues on one frame: the title or the question, and a lone 取消.
    取消 keeps the battles going; 确认 would stop them, so it is never the
    press here."""
    named = [(_simplified(getattr(box, "name", "")), box) for box in boxes or ()]
    text = "".join(name for name, _box in named)
    if not interrupt_read(text):
        return None
    return next((box for name, box in named if name in CANCEL_WORDS), None)


def interrupt_mode(boxes) -> str | None:
    """Whose battles the 「重复战斗中断」 dialog asks to stop (its question
    names the mode: 「是否要停止镜中之战自动战斗？」)."""
    for box in boxes or ():
        text = _simplified(getattr(box, "name", ""))
        if INTERRUPT_QUESTION.search(text):
            mode = mode_named(text)
            if mode is not None:
                return mode
    return None


def result_popup_read(text: object) -> bool:
    """The 「重复战斗结果」 popup in this OCR text (title + a line, or two lines)."""
    compact = _simplified(text)
    lines = sum(1 for pattern in RESULT_LINES if pattern.search(compact))
    if any(title in compact for title in RESULT_TITLES):
        return lines >= 1
    return lines >= 2


def result_popup_line(text: object) -> bool:
    """One line of the result popup: its title or one of its lines."""
    compact = _simplified(text)
    return any(title in compact for title in RESULT_TITLES) or any(
        pattern.search(compact) for pattern in RESULT_LINES
    )


def result_popup_shown(boxes) -> bool:
    return result_popup_read("".join(str(getattr(box, "name", "")) for box in boxes or ()))
