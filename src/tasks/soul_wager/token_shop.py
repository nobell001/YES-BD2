"""魂之盘's token shop (Leo 2026-12-27 「魂之盤通關後商店可以用代幣換道具 所以你要開發
一個自己去商店 魂之盤買東西的」「讓用戶選擇要不要開啟」).

The lobby's money bag opens 玩法商店 on the tab 魂之盘商店 (繁中 死魂之盤商店).  It
sells for 阿勒亚筹码, the chips a cleared board pays (1,000 each); nothing here
costs 钻石.  A season's five boards pay 5,000 and the whole shop costs 10,000,
so the player ticks what is bought and it is bought in season.json's order.

Seen 4K clone 2026-12-27, 简中 and 繁中, 1920x1080: one page of ten cards, a
press on a card's name opens the amount window, 「购买」 at its lower right.
What to buy is :func:`plan`'s; reading the page is here; the presses are the
task's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.tasks.soul_wager.teams import season
from src.utils.ocr_utils import normalize_ocr_text

BAG_POINT = (1692, 58)  # in the lobby
BACK_POINT = (172, 50)
TITLE_ROI = (220, 30, 320, 50)  # 「Content Shop」 ends at 508
TITLE_WORD = "玩法商店"
TAB_ROI = (220, 130, 280, 420)
TAB_WORD = "魂之盘商店"  # 「死魂之盘商店」 on the 繁中 client
TAB_LIT = 200  # a chosen tab's letters are white, the others grey (about 110)
GRID_ROI = (735, 105, 1045, 590)
TOKENS_ROI = (1680, 30, 160, 56)
COLUMN = 172  # one card's width
NAME_TO_LIMIT = (25, 70)  # px from a name's middle down to its limit line
NAME_TO_PRICE = (55, 105)
DONE_WORDS = ("购买成功", "购买完成")

BOX_ROI = (480, 300, 960, 480)
BOX_NAME_BAND = (320, 385)
BOX_AMOUNT_BAND = (596, 638)
BUY_WORD = "购买"
CAN_BUY_WORD = "可购买"
AMOUNT = re.compile(r"(\d+)个(\d[\d,]*)")
MIN_POINT, MAX_POINT = (562, 721), (901, 721)
MORE_POINT = (938, 666)
BUY_POINT = (1311, 728)
CLOSE_POINT = (1419, 325)

# After 「购买」 the game asks nothing more: 「购买完成。」 (繁中 「已完成購買。」) with one
# button comes up over the page and stays until a press (4K clone 2026-12-27,
# the real exchange).  It hides 水圣石, 风圣石 and 光明圣石.
BOUGHT_ROI = (660, 440, 600, 220)
BOUGHT_WORDS = ("购买完成", "已完成购买")
OK_WORD = "确认"

_LIMIT = re.compile(r"限\D*(\d+)次([\d/／]+)")


def wares() -> list[dict]:
    return list(season().get("shop", []))


def names() -> list[str]:
    return [one["name"] for one in wares()]


def _known(text: str) -> str | None:
    """season.json's name for what a card or the window is titled (English:
    「★5 R. Contract」, its star stays before the name)."""
    text = text.lstrip("★☆*")
    for one in wares():
        if text in (one["name"], *one.get("also", ())):
            return one["name"]
    return None


def _number(text: str) -> int | None:
    digits = re.sub(r"[,，.\s]", "", text)
    return int(digits) if digits.isdigit() else None


def _middle(box) -> tuple[float, float]:
    return box.x + box.width / 2, box.y + box.height / 2


@dataclass(frozen=True)
class Ware:
    name: str
    at: tuple[int, int]  # its name on the card: the press that opens the window
    bought: int | None  # None: its lines were not read on this look
    limit: int
    price: int | None  # None once it is sold out

    @property
    def left(self) -> int:
        if self.price is None or self.bought is None:
            return 0
        return max(0, self.limit - self.bought)


def read_tokens(boxes) -> int | None:
    found = [_number(normalize_ocr_text(box.name)) for box in boxes]
    found = [number for number in found if number is not None]
    return found[0] if len(found) == 1 else None


def on_shop(title_boxes) -> bool:
    return any(TITLE_WORD in normalize_ocr_text(box.name) for box in title_boxes)


def tab_point(tab_boxes) -> tuple[int, int] | None:
    for box in tab_boxes:
        if normalize_ocr_text(box.name).endswith(TAB_WORD):
            x, y = _middle(box)
            return round(x), round(y)
    return None


def _limits(texts) -> list[tuple[float, float, int, int]]:
    """(x, y, bought, limit) of every limit line.  Live the OCR gave 「0/10」 as
    「010」 and 「0／2」, and two neighbours' lines as one text (4K clone
    2026-12-27, 简中): the limit is written before 「次」 too, so what follows
    it is read as 「bought + limit」 with or without the stroke."""
    found = []
    for box, text in texts:
        lines = list(_LIMIT.finditer(text))
        for index, line in enumerate(lines):
            limit, digits = line[1], re.sub(r"\D", "", line[2])
            if not digits.endswith(limit) or len(digits) == len(limit):
                continue
            bought = int(digits[: -len(limit)])
            if bought > int(limit):
                continue
            x = box.x + box.width * (index + 0.5) / len(lines)
            found.append((x, _middle(box)[1], bought, int(limit)))
    return found


def read_cards(boxes) -> list[Ware] | None:
    """The cards whose names are read.  A sold-out card whose count is not
    read is full (「1/1」 came as 「1/」 on the bought 女神之泪, 4K clone
    2026-12-27, and the whole page was dropped for it); any other card read
    in part is on the page with nothing known to buy, so one unread line
    does not stop the others."""
    texts = [(box, normalize_ocr_text(box.name)) for box in boxes]
    limits = _limits(texts)
    known = {one["name"]: one for one in wares()}
    found: list[Ware] = []
    for box, text in texts:
        name = _known(text)
        if name is None:
            continue
        x, y = _middle(box)
        at = (round(x), round(y))
        count = next(
            (
                (bought, limit)
                for at_x, at_y, bought, limit in limits
                if abs(at_x - x) < COLUMN / 2 and NAME_TO_LIMIT[0] <= at_y - y <= NAME_TO_LIMIT[1]
            ),
            None,
        )
        lines = [
            words
            for other, words in texts
            if abs(_middle(other)[0] - x) < COLUMN / 2
            and NAME_TO_PRICE[0] <= _middle(other)[1] - y <= NAME_TO_PRICE[1]
        ]
        price, limit = known[name]["price"], known[name]["limit"]
        done = any(word in line for line in lines for word in DONE_WORDS)
        # The chip before the price is read as a letter or a digit now and
        # then: only the price we know counts.
        priced = any(_number(line) == price for line in lines)
        if done:
            found.append(Ware(name, at, *(count or (limit, limit)), None))
        elif count is not None and priced:
            found.append(Ware(name, at, *count, price))
        else:
            found.append(Ware(name, at, None, limit, price))
    return found or None


def read_wares(boxes) -> list[Ware] | None:
    """The whole page, or None (then nothing is bought on this look): under
    the 「购买完成」 window seven of the ten cards were read as if that were the
    page (4K clone 2026-12-27)."""
    found = read_cards(boxes)
    return found if found is not None and len(found) == len(wares()) else None


def bought_point(boxes) -> tuple[int, int] | None:
    """The button of the 「购买完成」 window while it is up.  The words alone are
    a sold-out card's too on the 繁中 client, so the button must be there."""
    texts = [(box, normalize_ocr_text(box.name)) for box in boxes]
    if not any(word in text for _box, text in texts for word in BOUGHT_WORDS):
        return None
    for box, text in texts:
        if text == OK_WORD:
            x, y = _middle(box)
            return round(x), round(y)
    return None


@dataclass(frozen=True)
class Box:
    """The amount window."""

    name: str
    amount: int
    total: int
    most: int | None  # 「可购买N个」


def box_up(boxes) -> bool:
    """Is the amount window up, read in full or not?"""
    texts = [normalize_ocr_text(box.name) for box in boxes]
    return any(text in ("min", "max") or text.startswith(CAN_BUY_WORD) for text in texts)


def _english_amount(boxes, name: str) -> tuple[int, int] | None:
    """(amount, total) of the English window, 「1 [chip] 100」 without a 「个」
    (2K clone 2026-12-29, another tab's window).  The thin 「1」 is not always
    read and the chip may be a digit, so the numbers must be what one amount
    of this thing costs."""
    row = sorted(
        (_middle(box)[0], str(box.game_raw))
        for box in boxes
        if getattr(box, "game_raw", "")
        and BOX_AMOUNT_BAND[0] <= _middle(box)[1] <= BOX_AMOUNT_BAND[1]
    )
    digits = re.sub(r"\D", "", "".join(text for _x, text in row))
    one = next(ware for ware in wares() if ware["name"] == name)
    fits = [
        (amount, amount * one["price"])
        for amount in range(1, one["limit"] + 1)
        if re.fullmatch(rf"(?:{amount}\d?)?{amount * one['price']}", digits)
    ]
    return fits[0] if len(fits) == 1 else None


def read_box(boxes) -> Box | None:
    texts = [(box, normalize_ocr_text(box.name)) for box in boxes]
    name = next(
        (
            _known(text)
            for box, text in texts
            if BOX_NAME_BAND[0] <= _middle(box)[1] <= BOX_NAME_BAND[1] and _known(text)
        ),
        None,
    )
    line = next((AMOUNT.fullmatch(text) for _box, text in texts if AMOUNT.fullmatch(text)), None)
    if line is None:
        # 「1个」 and 「500」 read as two words of the one line, and the chip
        # between them now and then as a digit of its own, 「10个」「8」「1,000」
        # (live 2026-12-27): the amount, and the last number right of it.
        row = sorted(
            (_middle(box)[0], text)
            for box, text in texts
            if BOX_AMOUNT_BAND[0] <= _middle(box)[1] <= BOX_AMOUNT_BAND[1]
            and re.fullmatch(r"\d+个|\d[\d,]*", text)
        )
        amounts = [index for index, (_x, text) in enumerate(row) if text.endswith("个")]
        if len(amounts) == 1 and amounts[0] < len(row) - 1:
            line = AMOUNT.fullmatch(row[amounts[0]][1] + row[-1][1])
    button = any(text == BUY_WORD for _box, text in texts)
    if name is None or not button:
        return None
    counted = (int(line[1]), _number(line[2])) if line else _english_amount(boxes, name)
    if counted is None or counted[1] is None:
        return None
    most = next(
        (
            _number(text.removeprefix(CAN_BUY_WORD).removesuffix("个"))
            for _box, text in texts
            if text.startswith(CAN_BUY_WORD)
        ),
        None,
    )
    return Box(name, *counted, most)


def plan(shown: list[Ware], tokens: int, wanted) -> list[tuple[Ware, int]]:
    """What to buy and how many, in the order of ``wanted`` (the player's
    own, Leo 2026-12-27 「而且沒有交換順序」), until the chips are gone."""
    by_name = {ware.name: ware for ware in shown}
    buys: list[tuple[Ware, int]] = []
    for name in dict.fromkeys(wanted):
        ware = by_name.get(name)
        if ware is None or not ware.left or not ware.price:
            continue
        amount = min(ware.left, tokens // ware.price)
        if amount > 0:
            buys.append((ware, amount))
            tokens -= amount * ware.price
    return buys
