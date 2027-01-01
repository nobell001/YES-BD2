"""What the pages of 死魂之盘 show (the game writes 「魂之盘」, THE SOUL-WAGER).

Read off the 简中 client at 1920x1080, 4K clone 2026-12-25, in reference
pixels.  Way in: 主页 → P → 游戏卡珍藏集 → 「战斗玩法游戏卡带」, sixth card.

Lobby: the season's boards on the left; the right side is about the selected
one: 「关卡阶段 1/5」, 「挑战次数 5/5」 and the 「挑战」 button, or 「通关前一棋盘后
即可进入。」 in its place while the board before is not cleared.  With a run
under way there are two buttons, 「放弃」 left and 「挑战」 right.

Shop page: the 7×7 board in the middle, four offers on the right (figures
only; a press opens a card on the left with the name), 「列表刷新」 and
「STAGE.n BATTLE」 at the bottom right.  Result page: 关卡阶段, 挑战次数 and
「离开」 with 「下一关卡」 or 「重新挑战」; only 「离开」 after the last stage.

Not seen yet: what the page says when no try is left; on the English client
a board that is still locked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np

from src.tasks.soul_wager.board import SIZE
from src.tasks.soul_wager.items import MAX_LEVEL, all_items
from src.utils import game_text_en
from src.utils.game_text import to_tool_text
from src.utils.ocr_count import parse_count
from src.utils.ocr_utils import normalize_ocr_text

SHELF_COLUMN = 5  # the sixth card of 战斗玩法游戏卡带

LIST_ROI = (90, 105, 340, 740)
PANE_ROI = (1450, 110, 400, 260)
BUTTON_ROI = (1455, 985, 400, 70)
LIST_WORD = "棋盘列表"
STAGE_WORD = "关卡阶段"
TRIES_WORD = "挑战次数"
START_WORD = "挑战"
AGAIN_WORD = "重新挑战"  # on a board that was cleared before
LOCKED_WORD = "通关前一棋盘"
GIVE_UP_WORD = "放弃"  # never pressed
RESET_ROI = (650, 420, 620, 260)  # 「重置通关记录」 or 「通關紀錄重置」, 取消 and 确认
RESET_WORDS, RESET_YES = ("重置", "通关"), "确认"

FIRST_ROW_Y, ROW_PITCH = 179, 70
ROW_X = 270
ROWS_MAX = 9  # more boards than the list can show
HOME_POINT = (1797, 57)
_ROW_NUMBER = re.compile(r"^[\d\W]+")
# English: what stands there on a locked board was not seen yet.
LOCKED_ENGLISH = re.compile(r"previous|clear", re.IGNORECASE)
STAGES_MOST = 50  # no board has as many: 「5/50」 is 「5/5」 and the round 「?」


@dataclass(frozen=True)
class Lobby:
    names: tuple[str, ...]  # the season's boards, from the top
    selected: str  # the name on the right
    stage: int
    stages: int
    tries: int
    can_start: bool
    locked: bool
    under_way: bool = False  # a run was left half way
    cleared: bool = False
    start: tuple[int, int] | None = None  # the 「挑战」 button

    @property
    def to_play(self) -> bool:
        """Open and not cleared yet, or a run was left in it."""
        return self.can_start and not self.cleared

    @property
    def board(self) -> int | None:
        """The selected board's number, from 1."""
        return self.names.index(self.selected) + 1 if self.selected in self.names else None


def row_point(board: int) -> tuple[int, int]:
    """Where board 1, 2 … is pressed in the list."""
    return ROW_X, FIRST_ROW_Y + ROW_PITCH * (board - 1)


def _middle(box) -> float:
    return box.y + box.height / 2


def _centre(box) -> tuple[int, int]:
    return round(box.x + box.width / 2), round(_middle(box))


def _english(box) -> str:
    """What was read on the English client, before game_text_en; "" on others."""
    return str(getattr(box, "game_raw", "") or "")


def _english_line(boxes, middle: float) -> str:
    line = [box for box in boxes if _english(box) and abs(_middle(box) - middle) < 15]
    return " ".join(_english(box) for box in sorted(line, key=lambda box: box.x))


def _row_name(box) -> str:
    """A board's name in the list, without its number: 「5 废弃据点2」 in one box
    (live 2026-12-25), 「10Shrine of Madness 2」 (English, 2026-12-29)."""
    raw = _english(box)
    if raw:
        return normalize_ocr_text(game_text_en.to_cn(_ROW_NUMBER.sub("", raw)))
    return _ROW_NUMBER.sub("", normalize_ocr_text(box.name))


def _stages(boxes) -> tuple[int, int] | None:
    found = _count_after(boxes, STAGE_WORD)
    if found is not None and found[1] >= STAGES_MOST and found[1] % 10 == 0:
        return found[0], found[1] // 10  # English 2026-12-29
    return found


def _count_after(boxes, word: str) -> tuple[int, int] | None:
    """The 「n/m」 written after ``word``, also when read as a box of its own."""
    for box in boxes:
        if word not in normalize_ocr_text(box.name):
            continue
        # In its own box first: the round 「?」 beside it reads as 「2」 or 「?」
        # (live 2026-12-25: 「3/10」 + 「2」, and a lost fight was never seen).
        found = parse_count(normalize_ocr_text(box.name).split(word)[-1])
        if found is not None:
            return found
        line = [other for other in boxes if abs(_middle(other) - _middle(box)) < 15]
        line.sort(key=lambda other: other.x)
        found = parse_count("".join(other.name for other in line).split(word)[-1])
        if found is not None:
            return found
    # 「Stage」 「Phase 3/5」: no box holds the whole word (English, 2026-12-29).
    for box in boxes:
        text = normalize_ocr_text(game_text_en.to_cn(_english_line(boxes, _middle(box))))
        found = parse_count(text.split(word)[-1]) if word in text else None
        if found is not None:
            return found
    return None


def reset_confirm(boxes) -> tuple[int, int] | None:
    """「确认」 of the 「重置通关记录」 window, while it is up."""
    names = [normalize_ocr_text(box.name) for box in boxes]
    if not any(all(word in name for word in RESET_WORDS) for name in names):
        return None
    return next((_centre(box) for box, name in zip(boxes, names) if name == RESET_YES), None)


# -- PVE or PVP --------------------------------------------------------------------

# Game v2.42.10 (2027-01-01): the cartridge opens on two cards, 「PVE模式」 with the
# boards and 「PVP模式」, under 「请选择要进入的内容。」; the lobby comes after a press on
# the first.  The PVE card says 「棋盘列表」 too, so that word alone is no lobby.
MODE_ROI = (600, 530, 720, 90)
_PVE, _PVP = re.compile(r"p.?ve", re.I), re.compile(r"p.?vp", re.I)


def pve_point(mode_boxes) -> tuple[int, int] | None:
    """Where to press for the boards on the page that asks PVE or PVP; None
    when it is another page.  Both names have to be read, PVE on the left:
    a press is never made on a guess, it could open the PVP."""
    pve = [box for box in mode_boxes if _PVE.search(_english(box) or box.name)]
    pvp = [box for box in mode_boxes if _PVP.search(_english(box) or box.name)]
    pve = [box for box in pve if not any(box is other for other in pvp)]
    if len(pve) != 1 or len(pvp) != 1:
        return None
    (x, y), (other_x, other_y) = _centre(pve[0]), _centre(pvp[0])
    if other_x - x < 150 or abs(other_y - y) > 30:
        return None
    return x, y


def is_lobby(list_boxes) -> bool:
    return any(LIST_WORD in normalize_ocr_text(box.name) for box in list_boxes)


def read_lobby(list_boxes, pane_boxes, button_boxes) -> Lobby | None:
    """The lobby, or None when it is not the page (or not read in full)."""
    if not is_lobby(list_boxes):
        return None
    stage = _stages(pane_boxes)
    tries = _count_after(pane_boxes, TRIES_WORD)
    if stage is None or tries is None or not 1 <= stage[0] <= stage[1]:
        return None
    rows, english = {}, {}
    for box in list_boxes:
        row, off = divmod(_middle(box) - FIRST_ROW_Y + ROW_PITCH / 2, ROW_PITCH)
        name = _row_name(box)
        if row >= 0 and abs(off - ROW_PITCH / 2) < 15 and len(name) >= 2:
            rows[int(row)] = name
            letters = game_text_en.fold(_ROW_NUMBER.sub("", _english(box)))
            if len(letters) >= 4:
                english[name] = letters
    # The board's picture beside the title reads as a word too (「国」, 「圣」).
    above = [box for box in pane_boxes if _middle(box) < 160]
    title = "".join(normalize_ocr_text(box.name) for box in above)
    # English 「BLizard Lair」: glued to the name, which then is not translated.
    read = game_text_en.fold("".join(_english(box) for box in above))
    selected = max(
        (name for name in rows.values() if name in title or english.get(name, "?") in read),
        key=len,
        default="",
    )
    button = normalize_ocr_text("".join(box.name for box in button_boxes))
    locked = LOCKED_WORD in button or bool(
        LOCKED_ENGLISH.search("".join(_english(box) for box in button_boxes))
    )
    start = None
    if not locked:
        start = next(
            (_centre(box) for box in button_boxes if START_WORD in normalize_ocr_text(box.name)),
            None,
        )
    return Lobby(
        names=tuple(rows[row] for row in sorted(rows)),
        selected=selected,
        stage=stage[0],
        stages=stage[1],
        tries=tries[0],
        can_start=start is not None,
        locked=locked,
        under_way=GIVE_UP_WORD in button,
        cleared=AGAIN_WORD in button,
        start=start,
    )


# -- shop page ------------------------------------------------------------------

SHOP_TITLE_ROI = (1560, 22, 160, 54)
SHOP_WORD = "商店"
COINS_ROI = (1808, 20, 60, 60)  # right of the chip
SHOP_BUTTONS_ROI = (1430, 985, 440, 70)
BATTLE_WORD = "BATTLE"
# Offers 1-2, offers 3-4.  「Reserve」 ends at 1848: cut to 「Rese」 it was not known,
# and the next stage's 预约 took it back (English, 2K clone 2026-12-29).
PRICE_ROIS = ((1425, 450, 440, 70), (1425, 760, 440, 70))
SLOT_BORDER_X = 1610
SELL_ROI = (1480, 480, 330, 150)  # 「拖拽到此处出售」, only while a piece is held
SELL_WORD = "出售"

OFFER_POINTS = ((1478, 412), (1722, 412), (1478, 722), (1722, 722))
LOCK_POINTS = ((1524, 495), (1766, 495), (1524, 805), (1766, 805))
REFRESH_POINT = (1548, 1020)
BATTLE_POINT = (1760, 1020)
SELL_POINT = (1640, 500)
SHOP_BACK_POINT = (175, 49)
CLOSE_CARD_POINT = (700, 985)  # empty floor under the board

_STAGE = re.compile(r"STAGE\D{0,2}(\d{1,2})")
_SALE = re.compile(r"SALE\D?(\d{1,2})")

GREEN_BY, RED_BY = 40, 120
LIT_SHARE = 0.035  # of a cell
GLOW_SHARE = 0.25
LIT_EDGE = 0.03  # left out all round: the light of a cell runs over its line

# Corners of the 7×7 board as drawn (in perspective), clockwise from the top left.
_CORNERS = ((620, 328), (1300, 328), (1331, 880), (589, 880))


@lru_cache(maxsize=1)
def _to_screen() -> np.ndarray:
    rows, wanted = [], []
    for (u, v), (x, y) in zip(((0, 0), (SIZE, 0), (SIZE, SIZE), (0, SIZE)), _CORNERS, strict=True):
        rows.append([u, v, 1, 0, 0, 0, -u * x, -v * x])
        rows.append([0, 0, 0, u, v, 1, -u * y, -v * y])
        wanted += [x, y]
    return np.append(np.linalg.solve(np.array(rows, float), np.array(wanted, float)), 1).reshape(
        3, 3
    )


def cell_point(cell: tuple[int, int]) -> tuple[int, int]:
    """The middle of a board cell, (0, 0) at the top left."""
    x, y, w = _to_screen() @ (cell[0] + 0.5, cell[1] + 0.5, 1.0)
    return round(x / w), round(y / w)


def lit_cells(frame: np.ndarray) -> tuple[frozenset, frozenset]:
    """The board cells a held piece lies over: the ones it may stand on, which
    the game lights green, and the ones it may not, red.  Its figure hides
    part of its first cell and of the one above.  Seen in the 4K clone
    2026-12-25: 7-19 % of a green cell and 0-1 % of any other; the board
    itself has no green, and no red as bright as this."""
    left, right = min(x for x, _ in _CORNERS), max(x for x, _ in _CORNERS)
    top, bottom = _CORNERS[0][1], _CORNERS[2][1]
    scale_x, scale_y = frame.shape[1] / 1920, frame.shape[0] / 1080
    x0, y0 = int(left * scale_x), int(top * scale_y)
    part = frame[y0 : int(bottom * scale_y), x0 : int(right * scale_x), :3].astype(np.int16)
    blue, green, red = part[..., 0], part[..., 1], part[..., 2]
    lit = (green - np.maximum(blue, red) > GREEN_BY, red - np.maximum(blue, green) > RED_BY)
    return tuple(_cells_with(mask, x0, y0, scale_x, scale_y) for mask in lit)


def glowing_cells(frame: np.ndarray) -> frozenset:
    """Cells so bright and orange that no green stands out on them: the middle
    of a 攻击地块 (4K clone 2026-12-26: 37 % of it, a gold tile 18 %)."""
    red, blue = frame[..., 2].astype(np.int16), frame[..., 0]
    scale_x, scale_y = frame.shape[1] / 1920, frame.shape[0] / 1080
    return _cells_with((red > 200) & (red - blue > 70), 0, 0, scale_x, scale_y, GLOW_SHARE)


def _cells_with(mask, x0, y0, scale_x, scale_y, share=LIT_SHARE) -> frozenset[tuple[int, int]]:
    ys, xs = np.nonzero(mask)
    spots = np.stack(((xs + x0 + 0.5) / scale_x, (ys + y0 + 0.5) / scale_y, np.ones(len(xs))))
    u, v, w = np.linalg.inv(_to_screen()) @ spots
    u, v = u / w, v / w
    inside = (abs(u % 1 - 0.5) < 0.5 - LIT_EDGE) & (abs(v % 1 - 0.5) < 0.5 - LIT_EDGE)
    u, v = np.floor(u).astype(int), np.floor(v).astype(int)
    inside &= (u >= 0) & (u < SIZE) & (v >= 0) & (v < SIZE)
    counts = np.zeros((SIZE, SIZE))
    np.add.at(counts, (u[inside], v[inside]), 1)
    return frozenset(
        (x, y)
        for x in range(SIZE)
        for y in range(SIZE)
        if counts[x, y] >= share * _cell_area((x, y)) * scale_x * scale_y
    )


def _cell_area(cell: tuple[int, int]) -> float:
    """In reference pixels."""
    x, y = cell
    corners = [_to_screen() @ (x + a, y + b, 1.0) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = ((p[0] / p[2], p[1] / p[2]) for p in corners)
    return abs((cx - ax) * (dy - by) - (dx - bx) * (cy - ay)) / 2


def grab_point(cell: tuple[int, int]) -> tuple[int, int]:
    """Where a standing piece is pressed in ``cell``: up and right of the
    middle, clear of the round gear socket at its bottom left (a press on
    that switches 装备模式)."""
    x, y = cell_point(cell)
    return x + 25, y - 18


def _joined(boxes) -> str:
    ordered = sorted(boxes, key=lambda box: box.x)
    return normalize_ocr_text("".join(box.name for box in ordered)).upper()


def shop_stage(title_boxes, button_boxes) -> int | None:
    """The stage on 「STAGE.n BATTLE」, or None when it is not the shop page."""
    if SHOP_WORD not in _joined(title_boxes) or BATTLE_WORD not in _joined(button_boxes):
        return None
    found = _STAGE.search(_joined(button_boxes))
    return int(found[1]) if found else None


def read_coins(boxes) -> int | None:
    digits = re.sub(r"\D", "", _joined(boxes))
    return int(digits) if 1 <= len(digits) <= 3 else None


@dataclass(frozen=True)
class Tag:
    """What stands under an offer."""

    sold: bool = False
    sale: int | None = None  # the lowered price
    reserved: bool = False


def read_tags(upper_boxes, lower_boxes) -> tuple[Tag, ...]:
    """The four price tags.  The list price itself is not read: the chip in
    front of it gets mixed in, and BD2DB has it."""
    tags = []
    for boxes in (upper_boxes, lower_boxes):
        sides = ([], [])
        for box in boxes:
            sides[_centre(box)[0] > SLOT_BORDER_X].append(box)
        for side in sides:
            words = _joined(side)
            # Its box alone: the struck-out price may be read beside it.
            sale = next(filter(None, (_SALE.search(_joined([box])) for box in side)), None)
            tags.append(
                Tag(
                    sold="SOLD" in words or "OUT" in words or "售罄" in words,
                    sale=int(sale[1]) if sale else None,
                    reserved=any(word in words for word in ("预", "約", "约", "RESE")),
                )
            )
    return tuple(tags)


# -- the game's own first-time tutorial ------------------------------------------

# Its lines wrap after 13 characters; the last bit of one can be short, so the
# speaker counts too (YES-BD2 #193, 2026-12-27: 「芦笛娜」 in the first shop).
TALK_SPEAKERS = ("芦笛娜", "Rudina")
TALK_CHARACTERS, TALK_WORDS = 9, 5
# The game's own notice, 「Item reserved. Item will not change until …」 (2K clone
# 2026-12-29), is one line in the middle here and nobody's speech.
NOTICE_X, NOTICE_Y = (900, 1020), (220, 255)
_CHINESE = re.compile(r"[\u4e00-\u9fff]")
_ENGLISH = re.compile(r"[A-Za-z']{2,}")


def talks(boxes) -> bool:
    """Someone speaks: whole sentences, which the shop and a fight never show.
    An open card has them too on the English client (live 2026-12-29)."""
    cards = []
    for x, y, width, height in CARD_ROIS:
        on_it = [
            box
            for box in boxes
            if _english(box)
            and x <= _centre(box)[0] <= x + width
            and y <= _centre(box)[1] <= y + height
        ]
        if on_it and read_card(on_it) is not None:
            cards += on_it
    for box in boxes:
        x, y = _centre(box)
        notice = NOTICE_X[0] <= x <= NOTICE_X[1] and NOTICE_Y[0] <= y <= NOTICE_Y[1]
        if notice or any(box is other for other in cards):
            continue
        name = normalize_ocr_text(to_tool_text(box.name))
        if any(speaker in name for speaker in TALK_SPEAKERS):
            return True
        if len(_CHINESE.findall(name)) >= TALK_CHARACTERS:
            return True
        # Different words: two units' 「Out of Stamina」 in a fight can be one box
        # (2K clone 2026-12-29, five times).
        if len({word.lower() for word in _ENGLISH.findall(box.name)}) >= TALK_WORDS:
            return True
    return False


# -- a piece's card -------------------------------------------------------------

CARD_SHIFT = 1400  # a piece on the left of the board opens its card on the right
CARD_ROIS = ((58, 225, 404, 600), (58 + CARD_SHIFT, 225, 404, 600))
NAME_BAND = (305, 343)
UPGRADE_WORD, DONE_WORD = "升级", "升级完成"
# 「Upgrade」 is 强化 everywhere else.  What stands there at +5 was not seen in
# English: any other word behind it is taken for 升级完成.
_UPGRADE_ENGLISH = re.compile(r"\W*upgrade[\s\W]*([a-z]{3,})?", re.IGNORECASE)
# 「+」 right behind the name comes out as 十 at some sizes (繁中 「魯－小紅帽 +2」,
# 4K clone 2026-12-27: the card was taken for none and the upgrade given up).
# No piece has 十 in its name in either language.
_LEVEL = re.compile(r"[+＋十](\d)$")
_NOT_NAME = re.compile(r"[\W_一ー丨]+")  # 「－」 is read as 一, - or left out
NAME_LEAST, NAME_LEAD = 0.75, 0.08


@dataclass(frozen=True)
class Card:
    item_id: int
    level: int
    upgrade: tuple[int, int] | None  # the 「升级」 button, on our own units


def _plain(name: str) -> str:
    return _NOT_NAME.sub("", normalize_ocr_text(name)).lower()


@lru_cache(maxsize=1)
def _names() -> dict[int, frozenset[str]]:
    return {
        one.id: frozenset(
            _plain(name) for name in (one.name, to_tool_text(one.name_tw, True), one.name_en)
        )
        for one in all_items().values()
    }


def item_named(text: str) -> int | None:
    """The piece called ``text``; None when none or two are as close."""
    wanted = _plain(text)
    if len(wanted) < 2:
        return None
    scores = []
    for item_id, names in _names().items():
        if wanted in names:
            return item_id
        scores.append((max(SequenceMatcher(None, wanted, name).ratio() for name in names), item_id))
    scores.sort(reverse=True)
    (best, item_id), (second, _other) = scores[:2]
    return item_id if best >= NAME_LEAST and best - second >= NAME_LEAD else None


def _upgrade_words(box) -> str:
    english = _UPGRADE_ENGLISH.match(_english(box))
    if english:
        return DONE_WORD if english[1] else UPGRADE_WORD
    return normalize_ocr_text(box.name)


def read_card(boxes) -> Card | None:
    """The card in one of CARD_ROIS, None when none is open (or its name is unread)."""
    line = [box for box in boxes if NAME_BAND[0] <= _middle(box) <= NAME_BAND[1]]
    line.sort(key=lambda box: box.x)
    # As it was read in English: 「Lathel - Herb」 is 拉德尔－香草 for the common table
    # and the rest, 「Tracker」, was left (live 2026-12-29).
    text = "".join(_english(box) or box.name for box in line).replace(" ", "")
    level = _LEVEL.search(text)
    item_id = item_named(text[: level.start()] if level else text)
    if item_id is None:
        return None
    buttons = [
        box for box in boxes if _upgrade_words(box).startswith(UPGRADE_WORD) and _middle(box) > 560
    ]
    button = max(buttons, key=_middle, default=None)
    if button is not None and DONE_WORD in _upgrade_words(button):
        # The rainbow 「+5」 is not read; this stands where the button was.
        return Card(item_id, MAX_LEVEL, None)
    return Card(
        item_id=item_id,
        level=int(level[1]) if level else 0,
        upgrade=None if button is None else _centre(button),
    )


def upgrade_lit(frame, button: tuple[int, int]) -> bool:
    """The 「升级」 pill is pale when it can be pressed, dark grey at the cap
    of the costume or when the coins are short (222 against 100, 4K clone
    2026-12-25)."""
    height, width = frame.shape[:2]
    y = round(button[1] * height / 1080)
    left = CARD_SHIFT if button[0] > 960 else 0
    x0, x1 = (round((x + left) * width / 1920) for x in (370, 430))
    pad = max(2, round(8 * height / 1080))
    return float(np.median(frame[y - pad : y + pad, x0:x1])) > 150


# -- result page ----------------------------------------------------------------

RESULT_ROI = (740, 300, 440, 390)
RESULT_BUTTONS_ROI = (740, 965, 440, 60)
LEAVE_WORD, NEXT_WORD, RETRY_WORD = "离开", "下一关", "重新挑战"


@dataclass(frozen=True)
class Result:
    won: bool
    stage: int  # stages won so far
    stages: int
    tries: int  # left
    leave: tuple[int, int]
    on: tuple[int, int] | None  # 「下一关卡」 or 「重新挑战」


def read_result(boxes, button_boxes) -> Result | None:
    stage, tries = _stages(boxes), _count_after(boxes, TRIES_WORD)
    leave = on = None
    won = retry = False
    for box in button_boxes:
        word = normalize_ocr_text(box.name)
        if LEAVE_WORD in word:
            leave = _centre(box)
        elif NEXT_WORD in word:
            on, won = _centre(box), True
        elif RETRY_WORD in word:
            on, retry = _centre(box), True
    if stage is None or tries is None or leave is None:
        return None
    if not won and not retry:
        won = stage[0] == stage[1] and tries[0] > 0
    return Result(won, stage[0], stage[1], tries[0], leave, on)
