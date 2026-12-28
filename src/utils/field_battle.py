"""A field battle the character walked into, and its result screen.

Live 2K 2026-10-22, 跑图 第14章 战斗区域2: a monster touched the character
right after 吸收, the game fought it by itself (「TURN.1」 at the top, the
「TURN.1 BATTLE」 button bottom right) and stopped on the result screen
(VICTORY, REWARD, 「离开」 bottom right; Esc does nothing there).  No task
knew either screen: the way home pressed back, H and Esc for two minutes,
and the confetti kept the screen moving, so the still-screen guard never
fired (Leo 「我說的10秒沒反應就退出或esc 這時候竟然沒有用上」).

Leo 2026-10-22: run away from such a battle 「判定進戰鬥 就直接按esc 1秒按一下
最多按4下 看到有逃跑就不按」「逃跑完一樣繼續該圖的跑圖流程」
(``BaseBD2Task.leave_field_battle``).  The result screen is closed by
``known_popups.pick`` (「离开」) wherever a popup is closed.
"""

from __future__ import annotations

import re

from src.utils.ocr_utils import normalize_ocr_text, title_word_read

RESULT_TITLES = ("victory", "defeat")
RESULT_REWARD = "reward"
LEAVE_TEXTS = ("离开", "離開")
LEAVE_TEXT_MAX = 4
# A stage battle won (活动每日战斗 普通/挑战, player summary v0.5.7 2026-12-05,
# 繁中 1920x1080: VICTORY, MISSION COMPLETE, the three missions, REWARD and,
# bottom right, 「返回」 beside 「重新挑戰」).  Back, H and Esc do nothing
# there: the way home pressed them for two minutes and the run stopped.  Its
# 「返回」 leaves it, only with 「重新挑战」 read beside it (a button that
# starts another battle, never pressed) and a win title, never on a DEFEAT
# screen (a lost 推主线 battle waits for the player, MainStoryTask).
WIN_TITLES = ("victory", "mission", "complete", "reward")
WIN_NOT_TITLES = ("defeat",)
WIN_RETRY_TEXTS = ("重新挑战", "重新挑戰")
WIN_BACK_TEXTS = ("返回",)
# A field battle LOST (YES-BD2 #200, 2026-12-28, 跑图 第11章): DEFEAT in the
# middle, 「返回」 and 「重新挑战」 at the bottom centre (the same screen as in
# tests/fixtures/event_battle/defeat_screen_leo_1440_as_1080.jpg).  There is no
# 「离开」, and back, H and Esc do nothing: the way home pressed them for six
# minutes and the rest of the daily was not run.  Its 「返回」 only gives up the
# fight that is already lost; 重新挑战 is never pressed.  Asked only by a run
# that leaves field battles and by the way home (``end_button``): 推主线 waits
# for the player on this screen.
DEFEAT_TITLES = ("defeat",)
# The battle menu Esc opens (暂停: 逃跑 / 重新挑战 / 点击继续 along the
# bottom) and the dialog its 逃跑 opens (live 4K 2026-10-22, 角色卡7 卡勒塔市):
# title 逃跑, 「从战斗中逃跑后重新挑战时，敌人的生命力初始化为100%。是否放弃
# 战斗逃跑?」, buttons 取消 and 逃跑 side by side.
FLEE_TEXTS = ("逃跑", "逃離", "逃离", "撤退")
FLEE_TEXT_MAX = 6
CONFIRM_TEXTS = ("确认", "確認", "确定", "確定")
CANCEL_TEXTS = ("取消",)
FLEE_DIALOG_TEXTS = ("放弃战斗", "放棄戰鬥", "敌人的生命力", "敵人的生命力")
# Leo 2026-10-22: Esc once a second, at most 4 presses, none once 逃跑 shows
# (auto battle on: the first press ends it, the next opens the menu).
ESC_PRESSES_MAX = 4
ESC_EVERY_SECONDS = 1.0
# The game's own auto battle: 「自动战斗中」 bottom left, 「结束自动战斗 ESC」
# bottom right.  Esc there ends the auto battle: never pressed in a battle.
AUTO_TEXTS = ("自动战斗中", "結束自動戰鬥", "结束自动战斗", "自動戰鬥中")
# 「TURN.1」 at the top centre / in the bottom-right button, read as
# "TURN.1", "TURN.2", "TURN1"...
TURN_PATTERN = re.compile(r"turn\.?\d{1,2}")
BATTLE_TEXT = "battle"
# The bottom strip of the game window: the 「TURN.1 BATTLE」 button and
# 「结束自动战斗 ESC」 (right), 「自动战斗中」 (left), the result's 「离开」
# (right).  The field's own bottom row never shows these words, so one small
# read there tells a battle from the field before a map step (player summary
# v0.3.20 2026-11-17: 第14章 回主城 tried the circle, the minimap and ≡ on a
# battle at TURN.1, and no step looked for the battle).
BOTTOM_STRIP_RELATIVE_ROI = (0.0, 0.84, 1.0, 1.0)
# The battle's 暂停 menu itself, already open (player summary v0.4.19
# 2026-11-27 21:01, 第14章战斗区域2): a press made with the skill bar gone met
# a battle, the Esc meant for "another page" opened this menu over it, and
# for 20 s every look (``in_battle``: no TURN, no auto line; the bottom strip:
# no battle word) took it for no battle.  Its 「逃跑」 with one of these
# beside it is the menu: 暂停 (title), 重新挑战, 点击继续 (繁中 「繼續」 alone),
# the 技能过场动画 settings (繁中 「技能詮釋動畫」).
PAUSE_MENU_TEXTS = (
    "暂停", "暫停", "重新挑战", "重新挑戰", "点击继续", "點擊繼續",
    "技能过场动画", "技能過場動畫", "技能诠释动画", "技能詮釋動畫",
)
PAUSE_MENU_TEXTS_ALONE = ("继续", "繼續")
# The battle's pause button (Ⅱ, top right): the same spot in field, fiend
# hunt and event battles on 1920x1080 (1790, 53).  A mouse press reaches the
# game behind other windows, Esc does not; it opens the same menu as Esc
# (Leo's rule: mouse first, a harmless fixed spot only as the last way).
PAUSE_RELATIVE_POINT = (1790 / 1920, 53 / 1080)


def _names(boxes) -> list[str]:
    return [normalize_ocr_text(getattr(box, "name", "")) for box in boxes or ()]


def leave_button(boxes):
    """The result screen's 「离开」 box (a field battle), or its 「返回」 box
    beside 「重新挑战」 (a stage battle won: ``WIN_BACK_TEXTS``), or None when
    this is no battle result."""
    names = _names(boxes)
    text = "".join(names)
    if any(title in text for title in RESULT_TITLES) or RESULT_REWARD in text:
        for name, box in zip(names, boxes or ()):
            # The pill's power icon is sometimes read as a letter before it.
            if any(leave in name for leave in LEAVE_TEXTS) and len(name) <= LEAVE_TEXT_MAX:
                return box
    return _win_back_button(names, boxes, text)


def _win_back_button(names, boxes, text):
    """「返回」 of a won stage battle's result (see WIN_BACK_TEXTS), or None."""
    # A mission line may say 「Defeat …」.
    if title_word_read(boxes, WIN_NOT_TITLES) and not title_word_read(boxes, WIN_TITLES[:1]):
        return None
    if not any(word in text for word in WIN_TITLES):
        return None
    retry = tuple(normalize_ocr_text(word) for word in WIN_RETRY_TEXTS)
    if not any(any(word in name for word in retry) for name in names):
        return None
    for name, box in zip(names, boxes or ()):
        if name in WIN_BACK_TEXTS:
            return box
    return None


def defeat_back_button(boxes):
    """「返回」 of a lost battle's screen (see DEFEAT_TITLES), or None."""
    if not title_word_read(boxes, DEFEAT_TITLES) or title_word_read(boxes, WIN_TITLES[:1]):
        return None
    return _back_beside_retry(boxes)


def _back_beside_retry(boxes):
    """「返回」 while 「重新挑战」 is read as a button too, or None.  The
    button's own round icon is sometimes read as a letter before the word."""
    names = _names(boxes)
    retry = tuple(normalize_ocr_text(word) for word in WIN_RETRY_TEXTS)
    if not any(any(word in name for word in retry) for name in names):
        return None
    for name, box in zip(names, boxes or ()):
        if any(back in name for back in WIN_BACK_TEXTS) and len(name) <= LEAVE_TEXT_MAX:
            return box
    return None


def end_button(boxes):
    """The button that leaves a battle that is over, won or lost, or None."""
    button = leave_button(boxes)
    return defeat_back_button(boxes) if button is None else button


def in_battle(boxes) -> bool:
    """The battle itself: the auto-battle line, or a 「TURN.n」 turn counter
    with the 「BATTLE」 button."""
    names = _names(boxes)
    if leave_button(boxes) is not None:
        return False
    text = "".join(names)
    if any(normalize_ocr_text(word) in text for word in AUTO_TEXTS):
        return True
    return bool(TURN_PATTERN.search(text)) and BATTLE_TEXT in text


def text_shows_battle(text: str) -> bool:
    """One line of read text holds the battle's 「TURN.n」 and 「BATTLE」:
    a field battle started (YES-BD2 #152: read in the walk banner's place
    right after a press on the area map's circle)."""
    line = normalize_ocr_text(str(text or ""))
    return bool(TURN_PATTERN.search(line)) and BATTLE_TEXT in line


def pause_menu(boxes) -> bool:
    """The battle's 暂停 menu is open: its 「逃跑」 and one more word of the
    menu (two cues; the field never shows 逃跑)."""
    if flee_button(boxes) is None:
        return False
    names = _names(boxes)
    text = "".join(names)
    if any(normalize_ocr_text(word) in text for word in PAUSE_MENU_TEXTS):
        return True
    alone = tuple(normalize_ocr_text(word) for word in PAUSE_MENU_TEXTS_ALONE)
    return any(name in alone for name in names)


def battle_shown(boxes) -> bool:
    """A field battle on screen in any of its states: being fought
    (``in_battle``), its 暂停 menu open, the run-away dialog open, or its
    result (「离开」).  What a 跑图 step must leave before anything else."""
    return (
        in_battle(boxes)
        or pause_menu(boxes)
        or end_button(boxes) is not None
        or flee_confirm_button(boxes) is not None
    )


def bottom_strip_cue(boxes) -> bool:
    """Any one battle word read in the bottom strip (BOTTOM_STRIP_RELATIVE_ROI):
    worth the full look (``in_battle`` / ``leave_button``) before a map step.
    The open 暂停 menu counts too: its 逃跑 / 重新挑战 / 点击继续 sit there,
    and so do 返回 / 重新挑战 of a lost battle."""
    names = _names(boxes)
    text = "".join(names)
    if BATTLE_TEXT in text or TURN_PATTERN.search(text):
        return True
    if pause_menu(boxes) or _back_beside_retry(boxes) is not None:
        return True
    if any(normalize_ocr_text(word) in text for word in AUTO_TEXTS):
        return True
    return any(
        any(leave in name for leave in LEAVE_TEXTS) and len(name) <= LEAVE_TEXT_MAX
        for name in names
    )


def auto_on(boxes) -> bool:
    """The game is fighting by itself (「自动战斗中」)."""
    text = "".join(_names(boxes))
    return any(normalize_ocr_text(word) in text for word in AUTO_TEXTS)


def flee_button(boxes):
    """The battle menu's 「逃跑」 entry, or None."""
    for name, box in zip(_names(boxes), boxes or ()):
        if any(word in name for word in FLEE_TEXTS) and len(name) <= FLEE_TEXT_MAX:
            return box
    return None


def flee_confirm_button(boxes):
    """The button that confirms running away, or None: the dialog's 逃跑
    beside its 取消 (the title and the menu's own 逃跑 read the same
    word, so only the one on 取消's row counts), else a 「确认」."""
    names = _names(boxes)
    text = "".join(names)
    if not any(word in text for word in FLEE_TEXTS):
        return None
    if any(normalize_ocr_text(word) in text for word in FLEE_DIALOG_TEXTS):
        cancel = next(
            (box for name, box in zip(names, boxes or ()) if name in CANCEL_TEXTS), None
        )
        if cancel is not None:
            row = _centre_y(cancel)
            for name, box in zip(names, boxes or ()):
                if (
                    box is not cancel
                    and any(word in name for word in FLEE_TEXTS)
                    and len(name) <= FLEE_TEXT_MAX
                    and abs(_centre_y(box) - row) <= max(_height(cancel), 1)
                ):
                    return box
    for name, box in zip(names, boxes or ()):
        if name in CONFIRM_TEXTS:
            return box
    return None


def _height(box) -> float:
    return float(getattr(box, "height", 0) or 0)


def _centre_y(box) -> float:
    return float(getattr(box, "y", 0) or 0) + _height(box) / 2


def turn_text(boxes) -> str:
    """The turn counter read (「turn.2」), "" when none."""
    match = TURN_PATTERN.search("".join(_names(boxes)))
    return match.group(0) if match else ""
