"""What the steal screens say, read from OCR boxes (no clicks here).

Live 2K 桌面分身 繁中 2026-11-24 (diag/steal-1124): F next to an NPC on the
list opens his panel.  Bottom left 「天赋技能」 over a row of talent cards,
each 「<talent> / 选择 / <level>」: a shop NPC's first card is 砍价 (繁中
「討價還價」), then one 「偷窃」 card per character with the steal talent.  A
card used on THIS NPC shows the time left on top (「5日」) and greys out;
pressing it says 「目前无法使用的技能」.  Each character can steal from each
NPC once a week, so an NPC is done when no steal card is left without a time.

The card press opens 「<NPC>拥有物清单 / 偷窃成功机率100% / 金币 / 成功进行
偷窃后，可获得以上道具。 / 取消 · 偷窃 <crystal> 4」; 偷窃 there spends 4 of the
third currency and the left side shows 「金币×12020」 within a second.

Every read here takes boxes already turned into 简中 by the OCR (繁中 client
text goes through src/utils/game_text), so one word list serves both clients.
简中 client, live 4K 2026-12-05 (tests/fixtures/steal/ocr_cn_4k_20261205.json):
the popup reads 「<NPC>持有物列表 / 偷窃成功率100% / 偷窃成功后，可获得以下道具。」,
a used card 「1天」, the toast 「该技能目前无法使用。」, the banner 「金币×12020」.
Other spellings stay listed (「机率」/「几率」/「概率」, 日/天/小时/分).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REF_W, REF_H = 1920, 1080

# Reference 1920x1080 rectangles (x, y, width, height).
PANEL_RECT = (60, 640, 760, 420)  # 天赋技能 + the card row
POPUP_RECT = (560, 300, 800, 460)  # the 拥有物清单 window
BANNER_RECT = (0, 400, 760, 200)  # 「金币×12020」 on the left
TOAST_RECT = (560, 180, 800, 110)  # 「目前无法使用的技能」 over the field
HEADER_RECT = (760, 250, 700, 110)  # the NPC's name and line, top middle
# The interaction prompt 「F <name>」 over the NPC's head, wherever he stands.
PROMPT_RECT = (420, 150, 1080, 450)

PANEL_TITLE_WORDS = ("天赋技能",)
STEAL_WORD = "偷"  # 偷窃 / 偷竊 (a read can lose the second glyph)
# Either glyph names the steal card: live 1080p frames read blurred or scaled
# (diag steal-1080-1207 reread) turned 「偷」 into 「俞」「愉」「箭」 while
# 「窃」 always read.
STEAL_CHARS = (STEAL_WORD, "窃", "竊")
SELECT_WORD = "选择"
BARGAIN_WORDS = ("砍价", "讨价还价", "讨价")
# 「5日」 on a used card; on the last day a clock 「16:27」 (live 12-06).
# 4K 桌面分身 2026-12-06: on the last day the card shows the time left as a
# clock, 「16:27」 (often read in one box with the word, 「16:34 偷窃」); the
# unit-only pattern missed it, so every used card counted as free and each was
# pressed once only to get 「该技能目前无法使用。」 (37 presses on 12 NPCs).
COOLDOWN_RE = re.compile(r"\d+\s*(日|天|小时|小時|时|時|分)|\d{1,2}\s*[:：]\s*\d{2}")
COOLDOWN_UNITS = ("日", "天", "小时", "小時", "分钟")
# A time whose digit the OCR dropped: live 4K 简中 frames read at 1920x1080
# (steal-1205 c6_010/c7/c8 all used) gave 「天」 for the middle card's 「1天」.
# Alone in a box it is a time (the panel title 「天赋技能」 is far above).
BARE_UNITS = ("日", "天", "小时", "小時")
# Words that only stand in a card column: its time, its talent word, 选择 and
# the level row under it (or the green 升星 there).  Any one of them places a
# card: on a used card at 1920x1080 the grey 选择/偷窃 may not read at all
# (player 2026-12-07, 罗戴夫征税官's three grey 「6天」 cards).
LEVEL_WORDS = ("初级", "进阶", "高手", "达人", "传说", "升星")
# The card band (reference y): times ~910, words ~930, 选择 ~955, levels ~1000.
CARD_BAND_Y = (870, 1030)
# Where 选择 sits from the other words of its column (live, reference px).
SELECT_BELOW_LABEL = 25
SELECT_BELOW_COOLDOWN = 44
SELECT_ABOVE_LEVEL = 45
UNUSABLE_WORDS = ("无法使用", "無法使用", "不能使用")
POPUP_TITLE_WORDS = ("物清单", "拥有物", "持有物", "物列表")  # 繁中 擁有物清單; 简中 live 「…持有物列表」
# The 偷窃 line or button; 「成功率」 alone is not enough: 砍价's popup says
# 「砍价成功率」 too, and its confirm sits where 偷窃 does.
POPUP_STEAL_WORDS = ("偷窃", "偷竊")
POPUP_CANCEL_WORDS = ("取消",)
# Never confirm a popup that names a paid currency (game-facts: no diamonds).
PAID_WORDS = ("钻石", "鑽石", "付费", "付費")
GOLD_RE = re.compile(r"金[币幣][×xX*]?\s*([0-9][0-9,]*)")

# Where the steal button sits in its popup (live 2K, 1920x1080) when its word
# does not read: right of the centre, on the 取消 row.
STEAL_BUTTON_POINT = (1052, 680)
CANCEL_BUTTON_POINT = (819, 679)
# The card is pressed on its talent word (as in the live probe); the level
# under it can turn into a green 「升星」 button, which is never pressed.
CARD_PRESS_ABOVE_SELECT = 25
# A card column: the talent word sits ~26 px over 选择, the time ~46 px over.
COLUMN_HALF_WIDTH = 55
LABEL_ABOVE = (8, 45)
COOLDOWN_ABOVE = (30, 75)


@dataclass(frozen=True)
class Box:
    """One OCR box in reference (1920x1080) coordinates: centre and text."""

    text: str
    x: float
    y: float


@dataclass(frozen=True)
class Card:
    x: float  # centre of the 选择 word, reference px
    y: float
    label: str  # the talent word over 选择 ("" when unread)
    cooldown: str  # 「5日」 etc., "" when none

    @property
    def is_steal(self) -> bool:
        return is_steal_word(self.label)

    @property
    def is_bargain(self) -> bool:
        return any(word in self.label for word in BARGAIN_WORDS)

    @property
    def used(self) -> bool:
        return bool(self.cooldown)

    @property
    def usable(self) -> bool:
        return self.is_steal and not self.used

    @property
    def unread(self) -> bool:
        """No time and no word it can be told by: a steal card whose word the
        OCR lost (live 丝路商团商人: 3 of 4 words read) or misread into
        something else.  Pressed after the known ones; its popup decides (a
        steal is pressed only in a popup that says 偷窃 or 持有物)."""
        return not self.used and not self.is_steal and not self.is_bargain

    @property
    def press_point(self) -> tuple[int, int]:
        return round(self.x), round(self.y - CARD_PRESS_ABOVE_SELECT)


@dataclass(frozen=True)
class Panel:
    shown: bool
    cards: tuple[Card, ...] = ()

    @property
    def steal_cards(self) -> tuple[Card, ...]:
        """Cards that are (or were, before this week's use) steal cards.
        A used card's word is greyed under its time and may not read: a card
        with a time that is not 砍价 counts as a used steal card."""
        return tuple(card for card in self.cards if card.is_steal or (card.used and not card.is_bargain))

    @property
    def usable(self) -> tuple[Card, ...]:
        return tuple(card for card in self.cards if card.usable)

    @property
    def unread(self) -> tuple[Card, ...]:
        return tuple(card for card in self.cards if card.unread)

    @property
    def has_steal(self) -> bool:
        return bool(self.steal_cards)


def to_reference(boxes, frame_shape) -> list[Box]:
    """OCR boxes (frame pixels, top-left + size) as reference centres."""
    height, width = frame_shape[:2]
    sx = REF_W / max(1, width)
    sy = REF_H / max(1, height)
    out = []
    for box in boxes or ():
        try:
            x = float(box.x) + float(box.width) / 2
            y = float(box.y) + float(box.height) / 2
        except (AttributeError, TypeError, ValueError):
            continue
        out.append(Box(str(getattr(box, "name", "") or "").strip(), x * sx, y * sy))
    return out


def is_steal_word(text: str) -> bool:
    return any(char in text for char in STEAL_CHARS)


def joined(boxes: list[Box]) -> str:
    return "".join(box.text for box in boxes)


def read_panel(boxes: list[Box]) -> Panel:
    """The talent panel from the boxes of PANEL_RECT (reference centres).

    A card is placed by any word of its column (选择, its time, its talent
    word, its level), not by 选择 alone: a used card turns grey and at
    1920x1080 its 选择 and 偷窃 can be lost while 「6天」 still reads."""
    text = joined(boxes)
    anchors = sorted((box for box in boxes if _column_word(box)), key=lambda box: box.x)
    columns: list[list[Box]] = []
    for box in anchors:
        if columns and abs(columns[-1][0].x - box.x) < COLUMN_HALF_WIDTH:
            columns[-1].append(box)
            continue
        columns.append([box])
    cards = []
    for column in columns:
        x, select_y = _column_select(column)
        near = [box for box in boxes if abs(box.x - x) <= COLUMN_HALF_WIDTH]
        label = " ".join(
            box.text
            for box in near
            if LABEL_ABOVE[0] <= select_y - box.y <= LABEL_ABOVE[1] and not _is_cooldown(box.text)
        )
        cooldown = " ".join(
            box.text
            for box in near
            if COOLDOWN_ABOVE[0] <= select_y - box.y <= COOLDOWN_ABOVE[1] and _is_cooldown(box.text)
        )
        # A time read in one box with the word under it (「5日偷窃」).
        if not cooldown:
            for box in near:
                if 0 <= select_y - box.y <= COOLDOWN_ABOVE[1] and COOLDOWN_RE.search(box.text):
                    cooldown = COOLDOWN_RE.search(box.text).group(0)
                    break
        cards.append(Card(x, select_y, label, cooldown))
    # Title, or any card: a card is placed only by its own words in the card
    # band (选择, its time, its talent word, its level), never field noise.
    shown = any(word in text for word in PANEL_TITLE_WORDS) or bool(cards)
    return Panel(shown, tuple(cards))


def _is_select(text: str) -> bool:
    return SELECT_WORD in text or text in ("选", "择")


def _column_word(box: Box) -> bool:
    if not CARD_BAND_Y[0] <= box.y <= CARD_BAND_Y[1]:
        return False
    text = box.text
    return (
        _is_select(text)
        or _is_cooldown(text)
        or is_steal_word(text)
        or any(word in text for word in BARGAIN_WORDS)
        or any(word in text for word in LEVEL_WORDS)
    )


def _column_select(column: list[Box]) -> tuple[float, float]:
    """Where the column's 选择 is (read, else from its other words)."""
    selects = [box for box in column if _is_select(box.text)]
    if selects:
        return selects[0].x, selects[0].y
    for test, offset in (
        (lambda text: is_steal_word(text) or any(word in text for word in BARGAIN_WORDS), SELECT_BELOW_LABEL),
        (_is_cooldown, SELECT_BELOW_COOLDOWN),
        (lambda text: any(word in text for word in LEVEL_WORDS), -SELECT_ABOVE_LEVEL),
    ):
        found = [box for box in column if test(box.text) and not _is_select(box.text)]
        if found:
            return found[0].x, found[0].y + offset
    return column[0].x, column[0].y


def _is_cooldown(text: str) -> bool:
    return bool(COOLDOWN_RE.search(text)) or text.strip() in BARE_UNITS or (
        len(text) <= 3 and any(unit in text for unit in COOLDOWN_UNITS) and any(ch.isdigit() for ch in text)
    )


@dataclass(frozen=True)
class Popup:
    shown: bool  # the steal popup
    paid: bool = False
    steal_button: tuple[int, int] | None = None
    cancel_button: tuple[int, int] | None = None
    text: str = ""

    @property
    def other(self) -> bool:
        """Some other popup with a 取消 (砍价's, when an unread card was it)."""
        return not self.shown and self.cancel_button is not None


def read_popup(boxes: list[Box]) -> Popup:
    """The steal popup from the boxes of POPUP_RECT.  Two cues, either one
    (Leo: extra cues only help): its 「…物清单」 title or a 偷窃 word (its
    「偷窃成功…」 line, its button); never with a 砍价 word in it."""
    text = joined(boxes)
    cancel_button = None
    steal_button = None
    for box in boxes:
        # The buttons sit in the lower part of the window.
        if box.y < 600:
            continue
        if is_steal_word(box.text) and box.x > REF_W / 2 - 20:
            steal_button = (round(box.x), round(box.y))
        elif any(word in box.text for word in POPUP_CANCEL_WORDS):
            cancel_button = (round(box.x), round(box.y))
    shown = (
        any(word in text for word in POPUP_TITLE_WORDS) or any(word in text for word in POPUP_STEAL_WORDS)
    ) and not any(word in text for word in BARGAIN_WORDS)
    if not shown:
        return Popup(False, cancel_button=cancel_button, text=text)
    paid = any(word in text for word in PAID_WORDS)
    return Popup(True, paid, steal_button, cancel_button, text)


def unusable_toast(boxes: list[Box]) -> bool:
    text = joined(boxes)
    return any(word in text for word in UNUSABLE_WORDS)


def gold_gained(boxes: list[Box]) -> int | None:
    """The 「金币×12020」 banner's amount, or None when it is not up."""
    for box in boxes:
        match = GOLD_RE.search(box.text.replace(" ", ""))
        if match:
            digits = match.group(1).replace(",", "")
            if digits.isdigit() and int(digits) > 0:
                return int(digits)
    return None


def prompt_names(boxes: list[Box], pattern: re.Pattern) -> Box | None:
    """The NPC's 「F <name>」 prompt (or his panel header) by his name."""
    for box in boxes:
        if pattern.search(box.text):
            return box
    return None
