"""The special gameplay's own pages, told by the words on them.

Player report 2026-12-29: 「有的时候停留在特殊玩法，启动后会卡住…昨天用完自动
魂之盘就下线后，今天上线就卡住了，貌似不会返回主页」.  Two things were wrong,
both shown on 188 real pictures (简中, 繁中):

- A fight, its 暂停 menu, its result page and the draw page of 无限抽抽乐 have
  neither 主页's icons nor a page title, so a tool opened on one of them took
  the game for not logged in and waited for a login that never came.
- The lobbies of 魂之盘 and 黄金竞技场 show the field's C / H key caps, so they
  passed for a field: after 魂之盘 the recent card on 主页 opens its lobby, and
  the tool looked there for a field's quick switch.

``name`` reads whole-frame boxes, so the auto-login (which reads the whole
frame anyway) asks it for free.  Extra cues only help: any one of them is
enough, and no login, title or download page has these words.
"""

from __future__ import annotations

import re

from src.utils import field_battle, known_popups
from src.utils.game_text import to_tool_text
from src.utils.ocr_utils import keyword_match_count, normalize_ocr_text, title_word_read

SOUL_LOBBY = "魂之盘大厅"
SOUL_FIGHT = "魂之盘战斗"
SOUL_RESULT = "魂之盘结算"
ARENA_LOBBY = "黄金竞技场"
FIGHT = "战斗"
FIGHT_MENU = "战斗的暂停菜单"
FIGHT_LEAVE = "战斗的离开确认"
FIGHT_RESULT = "战斗结算"
GACHA_RESULT = "无限抽抽乐结果"
TAP_RESULT = "玩法结算"
DOOM_FIGHT = "末日之书战斗"
DOOM_RESULT = "末日之书结算"
# These two have the field's key caps and are no field (no quick switch at the
# field's place, no map): see BaseBD2Task._recent_cartridge_left_no_field.
LOBBIES = (SOUL_LOBBY, ARENA_LOBBY)

SOUL_LIST_WORD = "棋盘列表"
SOUL_COUNT_WORDS = ("关卡阶段", "挑战次数")
# 魂之盘's fight says 「STAGE.5」 at the top centre, a turn fight 「TURN.7」.
SOUL_FIGHT_TITLE = re.compile(r"^stage\.?\d{1,2}$")
TOP_SHARE = 0.06
ARENA_WORDS = ("阵形设置", "胜利分")
RESULT_TITLES = ("victory", "defeat", "battleend")
GACHA_WORDS = ("再抽一次", "确定结果")
# 救赎之塔's 攻略完毕, 末日之书's 创造新纪录: any press on the picture goes on.
TAP_RESULT_WORDS = ("攻略完毕", "创造新纪录")
# 「是否中断当前进行中的战斗？」 (简中), 「確定要停止當前戰鬥嗎？」 (繁中).
LEAVE_QUESTIONS = ("是否中断当前进行中的战斗", "确定要停止当前战斗吗")
LEAVE_QUESTION_RATIO = 0.75
LEAVE_WORD, CONFIRM_WORD, CANCEL_WORD = "离开", "确认", "取消"
BUTTON_TEXT_MAX = 4
# 魔兽's practice fight says 「练习结束」 where the others say 「离开」 (2K
# 繁中 2026-12-29); the same question follows.
MENU_LEAVE_WORDS = (LEAVE_WORD, "结束")
# 末日之书's fight counts 「20次中12次攻擊中」 (lower left), with TOTAL DAMAGE
# and TOP RECORD at the right.
DOOM_COUNT = re.compile(r"\d{1,2}次中\d{1,2}次攻击中")
DOOM_FIGHT_TITLES = ("totaldamage", "toprecord")
DOOM_TITLE_RATIO = 0.8
DOOM_RESULT_WORDS = ("最终伤害", "全体最高伤害")
# A result page's way out in its bottom row: 「离开」 (末日之书), 「返回」 (魔兽).
RESULT_LEAVE_WORDS = (LEAVE_WORD, "返回")
RESULT_BUTTON_ROW = 0.88


def _word(box) -> str:
    return normalize_ocr_text(to_tool_text(str(getattr(box, "name", ""))))


def _named(boxes) -> list[tuple[str, object]]:
    return [(_word(box), box) for box in boxes or ()]


def _middle(box) -> float:
    return float(box.y) + float(box.height) / 2


def leave_question(boxes):
    """「确认」 of the fight's own 「离开」 question, or None."""
    named = _named(boxes)
    if not any(
        keyword_match_count(name, LEAVE_QUESTIONS, fuzzy_ratio=LEAVE_QUESTION_RATIO)
        for name, _box in named
    ):
        return None
    cancel = next((box for name, box in named if name == CANCEL_WORD), None)
    if cancel is None:
        return None
    return next(
        (
            box
            for name, box in named
            if name == CONFIRM_WORD and abs(_middle(box) - _middle(cancel)) <= max(float(box.height), 1.0)
        ),
        None,
    )


def menu_leave(boxes):
    """「离开」 (魔兽 practice: 「练习结束」) along the bottom of a fight's 暂停
    menu (塔洛斯, 魔兽), or None.
    A field battle's menu says 「逃跑」 there and is not meant."""
    if not known_popups.is_battle_menu(boxes) or field_battle.flee_button(boxes) is not None:
        return None
    row = known_popups.battle_menu_continue(boxes)
    for name, box in _named(boxes):
        if (
            any(word in name for word in MENU_LEAVE_WORDS)
            and len(name) <= BUTTON_TEXT_MAX
            and abs(_middle(box) - _middle(row)) <= 2 * max(float(row.height), 1.0)
        ):
            return box
    return None


def result_leave(boxes, height: int):
    """「离开」 or 「返回」 in the bottom row of a result page, or None."""
    for word in RESULT_LEAVE_WORDS:
        for text, box in _named(boxes):
            # The pill's icon is sometimes read as a letter before the word.
            if text.endswith(word) and len(text) <= BUTTON_TEXT_MAX and _middle(box) >= RESULT_BUTTON_ROW * height:
                return box
    return None


def _doom_fight(named, text: str) -> bool:
    return bool(DOOM_COUNT.search(text)) or all(
        any(keyword_match_count(word, (title,), fuzzy_ratio=DOOM_TITLE_RATIO) for word, _box in named)
        for title in DOOM_FIGHT_TITLES
    )


def name(boxes, height: int) -> str:
    """Which special gameplay page these whole-frame boxes are, or ""."""
    named = _named(boxes)
    if not named:
        return ""
    text = "".join(word for word, _box in named)
    if SOUL_LIST_WORD in text:
        return SOUL_LOBBY
    if all(word in text for word in SOUL_COUNT_WORDS):
        return SOUL_RESULT
    if any(SOUL_FIGHT_TITLE.match(word) and _middle(box) <= TOP_SHARE * height for word, box in named):
        return SOUL_FIGHT
    if all(word in text for word in ARENA_WORDS):
        return ARENA_LOBBY
    if leave_question(boxes) is not None:
        return FIGHT_LEAVE
    if known_popups.is_battle_menu(boxes):
        return FIGHT_MENU
    if title_word_read(boxes, RESULT_TITLES):
        return FIGHT_RESULT
    if field_battle.in_battle(boxes):
        return FIGHT
    if _doom_fight(named, text):
        return DOOM_FIGHT
    if any(word in text for word in DOOM_RESULT_WORDS) and result_leave(boxes, height) is not None:
        return DOOM_RESULT
    if all(word in text for word in GACHA_WORDS):
        return GACHA_RESULT
    if any(word in text for word in TAP_RESULT_WORDS):
        return TAP_RESULT
    return ""
