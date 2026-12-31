"""领取免费钻石: the daily 免费钻石礼包 in the paid shop (Leo 2026-12-20
「現在每天可以領一次免費鑽石 但是要進付費商店 屬於有點風險操作 但還是要做」).

主页 → 付费商店 (bottom bar) → section 「礼包」 (icons on the far left) →
常规礼包 (繁中 「常態禮包」) → every 「免费钻石礼包N」 card whose button reads 「免费」: 简中 frame 12-20 showed
「免费钻石礼包1」 「每日可购买0/1次」; the 繁中 client (2K clone 2026-12-21)
has three, 1 每日, 2 每週, 3 每月, all claimed in one run.

A claimed card moves to the end of the list and a big tick with
「购买完成」 covers its title (the 「免费」 button and 「每日可购买1/1次」 still
read), so a card is found from its 「免费」 button upward: the count line just
above it, the title higher up.

The paid shop is the one place in the game where a press can cost real
money, so every press here is a word read on screen, never a fixed point
inside the shop, and only these are ever pressed:

* the 「常规礼包」 / 「常態禮包」 tab (a tab: harmless);
* the button of a 「免费…礼包」 card when it reads exactly 「免费」 (nothing
  else: no digit, no currency, no 购买), only while its count is below its
  limit;
* on a dialog that the 「免费」 press opened: its confirm button only when the
  button itself has no digit or currency mark, else its 「取消」;
* the shop's back arrow and Esc to leave.

Anything else (an unknown dialog, a card whose button is a price) is left
alone and the task fails with what it saw.  Purchases land in 商品邮箱, so
this runs before 领取邮件.

Page measured on Leo's 简中 frame 2026-12-20 (2576x1449 window, read by the
real OCR at 1920x1080); 繁中 words pass through ``to_simplified``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np
from qfluentwidgets import FluentIcon

from src.tasks import run_report
from src.tasks.BaseBD2Task import _ring_stuck_lately
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.utils.chinese import to_simplified
from src.utils.ocr_count import parse_count
from src.utils.ocr_utils import normalize_ocr_text, word_centre_x

LABEL = "免费钻石"
SHOP_LABEL = "付费商店"

# 主页 bottom bar: 「付费商店」 under its icon (cn 1920 frame x 1058-1138,
# y 1010-1032; tw 2560 frame the same in 1080p).  The neighbour 「商店」 is a
# different shop: the word must be 付费商店.
PAY_SHOP_LABEL_ROI = (880, 995, 440, 55)
PAY_SHOP_WORDS = ("付费商店",)
PAY_SHOP_ICON_Y = 985
# Where the label was on both frames, when it is not read (a harmless page:
# the title check below decides whether it is the shop).
PAY_SHOP_POINT = (1097, PAY_SHOP_ICON_Y)

# Top-left page title: any shop section (特别礼包, 礼包 ...) says the shop opened.
# 「付费钻石商店」 = the 27-day section of the 2026-12-31 update, now the first
# one the shop opens on (YES-BD2 #211).
SHOP_TITLE_KEYWORDS = ("礼包", "付费钻石商店")
# The free card is in the section whose title is exactly 「礼包」.  Sections come
# and go with events, and every icon below a new one moves down: 礼包 was the
# 2nd icon (y 247) on 2026-12-20 and the 3rd (y 348) on 2026-12-31.  So the
# icons are found in the picture and tried from the top; the title decides.
PACK_SECTION_TITLE = "礼包"
SECTION_ICON_X = 175
# Used only when the column can't be found: 礼包 in both layouts seen.
PACK_SECTION_YS = (247, 348)
# The far-left column (x, y, w, h).  Icons are near-white (the one shown glows)
# on a dark strip, 28-40 px high, one every 94-112 px.
SECTION_COLUMN_ROI = (150, 100, 50, 900)
SECTION_ICON_LEVEL = 120
SECTION_ICON_ROW_PIXELS = 3
SECTION_ICON_GAP = 8
SECTION_ICON_HEIGHT = (18, 60)
SECTION_ICON_PITCH = (75, 135)
SECTION_ICON_PITCH_SPREAD = 30
# 5 (12-20) or 6 seen.  The same column has 4 icons in the token shops, the
# tower and 魔兽追踪者, and 9 portraits on the 亲密度 page.
SECTION_ICONS = (5, 8)
# 礼包 has never been lower than the 3rd; two more for the next event.
SECTIONS_TRIED = 5
SECTION_CLICK_ATTEMPTS = 3
# Left column: 限时礼包 (y 142) and 常规礼包 (y 216); the 繁中 client calls the
# second tab 「常態禮包」 (2K clone 2026-12-21), simplified 常态礼包.
TAB_ROI = (160, 110, 330, 260)
REGULAR_TAB_WORDS = ("常规礼包", "常态礼包")
# The card grid's first two rows: titles y 306 / 677, 「每X可购买a/b次」 y 417 /
# 794, buttons y 455 / 826; columns 270 px apart from x 584.
# The whole visible grid (above the legal lines at y 1008): after a claim
# the sold-out card moves down the list (4K clone 2026-12-21: gone from row
# 1, a dimmed card in row 3), so the list is scrolled and read again.
GRID_ROI = (440, 150, 1430, 845)
GRID_SCROLL_POINT = (1135 / 1920, 600 / 1080)
GRID_SCROLL_ROUNDS = 3
CARD_HALF_WIDTH = 130
# Below its title: the count line 105-120 px, the button ~150 px.
COUNT_BELOW_TITLE = (60, 180)
BUTTON_BELOW_TITLE = (90, 220)
# Above its 「免费」 button: the count line 34-38 px, the title ~150 px, a
# claimed card's 「购买完成」 tick over the picture.  Rows are 371 px apart.
COUNT_ABOVE_BUTTON = (5, 120)
DONE_ABOVE_BUTTON = (0, 320)
# The tick on a claimed card: 繁中 「購買完成」 (2K clone 2026-12-21); the 简中
# shop says 「购买成功」 on a bought rod, so both.
DONE_WORDS = ("购买完成", "购买成功")
DONE_MAX_CHARS = 6
# 每日 + 每周 + 每月 (繁中 client 2026-12-21): at most this many presses a run.
MAX_CLAIMS = 3

FREE_WORD = "免费"
# A card title has 免费 and 礼包 (OCR dropped 石 once: 「免费钻礼包1」), and is
# short with no 「／」: a paid pack's contents line 「…抽抽乐券2／免费钻石500／
# 付费米饭60」 is not a title (4K clone 2026-12-21 took it for the card).
TITLE_WORD = "礼包"
TITLE_MAX_CHARS = 12
COUNT_WORD = "可购买"
DAILY = "每日"

# A dialog the 「免费」 press opened: 取消 beside its confirm button.
DIALOG_ROI = (260, 160, 1400, 820)
CANCEL_WORDS = ("取消",)
CONFIRM_WORDS = ("免费", "购买", "确认", "确定", "领取")
DIALOG_ROW_DY = 45
DIALOG_PAIR_DX = 700
# Any of these on a button = it costs something: never pressed here.
COST_MARKS = ("¥", "￥", "$", "€", "₩", "円", "원", "jp", "nt", "us", "hk", "krw", "usd", "twd")
DIALOG_LOOKS = 8


def _text(box) -> str:
    return normalize_ocr_text(to_simplified(str(getattr(box, "name", "") or "")))


def _centre(box) -> tuple[float, float]:
    return float(box.x) + float(box.width) / 2, float(box.y) + float(box.height) / 2


def costs_something(text: str) -> bool:
    """A digit or a currency mark: a price (JP¥1,200, 1,500 diamonds)."""
    text = normalize_ocr_text(to_simplified(str(text or "")))
    return any(ch.isdigit() for ch in text) or any(mark in text for mark in COST_MARKS)


def is_free_button(box) -> bool:
    """The button reads 「免费」 and nothing else."""
    return box is not None and _text(box) == FREE_WORD


@dataclass
class FreeCard:
    title: object | None  # None when a claimed card's tick covers it
    button: object | None  # the 「免费」 button, None when it reads anything else
    bought: int | None
    limit: int | None
    done: bool = False  # 「购买完成」 tick over the card
    period: str = ""  # 每日 / 每周 / 每月, from its count line

    @property
    def title_text(self) -> str:
        return _text(self.title) if self.title is not None else ""

    @property
    def identity(self) -> tuple[str, str]:
        """The three cards differ by one digit in the title, which can go
        unread (「Free Dia Package 1」, 2K 2026-12-24); their period too."""
        return self.title_text, self.period

    @property
    def used_up(self) -> bool:
        if self.done:
            return True
        return self.bought is not None and self.limit is not None and self.bought >= self.limit

    @property
    def claimable(self) -> bool:
        # A press needs the card's own 「免费…礼包」 title read: never a 「免费」
        # word whose card is unknown.
        return self.title is not None and self.button is not None and not self.used_up

    @property
    def unclaimed_unread(self) -> bool:
        """Its count says there is one to claim, its title was not read."""
        return self.title is None and self.button is not None and self.bought is not None and not self.used_up


def _is_title(box) -> bool:
    text = _text(box)
    return (
        FREE_WORD in text
        and TITLE_WORD in text
        and len(text) <= TITLE_MAX_CHARS
        and not any(mark in text for mark in ("/", "／"))
    )


def _is_done_mark(box) -> bool:
    text = _text(box)
    return len(text) <= DONE_MAX_CHARS and any(word in text for word in DONE_WORDS)


def section_icon_ys(frame) -> list[int]:
    """Centres (reference y) of the shop's section icons, top to bottom; []
    unless the far-left column holds an even row of icons and nothing else."""
    if frame is None:
        return []
    height, width = frame.shape[:2]
    x, y, w, h = SECTION_COLUMN_ROI
    crop = frame[
        round(y / 1080 * height) : round((y + h) / 1080 * height),
        round(x / 1920 * width) : round((x + w) / 1920 * width),
    ]
    if crop.size == 0:
        return []
    crop = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA)
    # The darkest channel: a coloured badge or picture is no white icon.
    white = crop if crop.ndim == 2 else crop[:, :, :3].min(axis=2)
    lit = np.flatnonzero((white >= SECTION_ICON_LEVEL).sum(axis=1) >= SECTION_ICON_ROW_PIXELS)
    bands: list[list[int]] = []
    for row in lit.tolist():
        if bands and row - bands[-1][1] <= SECTION_ICON_GAP:
            bands[-1][1] = row
        else:
            bands.append([row, row])
    if not SECTION_ICONS[0] <= len(bands) <= SECTION_ICONS[1]:
        return []
    low, high = SECTION_ICON_HEIGHT
    if any(not low <= bottom - top + 1 <= high for top, bottom in bands):
        return []
    centres = [y + (top + bottom) / 2 for top, bottom in bands]
    steps = [below - above for above, below in zip(centres, centres[1:])]
    if not all(SECTION_ICON_PITCH[0] <= step <= SECTION_ICON_PITCH[1] for step in steps):
        return []
    if max(steps) - min(steps) > SECTION_ICON_PITCH_SPREAD:
        return []
    return [round(centre) for centre in centres]


def is_pack_section_title(text: str) -> bool:
    """One title box reads exactly 「礼包」 (the icon before it may add stray
    letters), not 「特别礼包」 or 「限时礼包」."""
    for word in to_simplified(str(text or "")).split():
        han = "".join(ch for ch in word if "\u4e00" <= ch <= "\u9fff")
        if han == PACK_SECTION_TITLE:
            return True
    return False


def _below(title, box, span: tuple[int, int]) -> bool:
    tx, _ = _centre(title)
    bx, _ = _centre(box)
    dy = float(box.y) - float(title.y)
    return abs(bx - tx) <= CARD_HALF_WIDTH and span[0] <= dy <= span[1]


def _nearest_above(button, boxes, span: tuple[int, int], keep):
    found = [box for box in boxes if box is not button and keep(box) and _below(box, button, span)]
    return min(found, key=lambda box: float(button.y) - float(box.y)) if found else None


def _period_of(box) -> str:
    found = re.search("每[日周月]", _text(box)) if box is not None else None
    return found.group() if found else ""


def _count_of(box) -> tuple[int | None, int | None]:
    count = parse_count(_text(box)) if box is not None else None
    return count if count is not None else (None, None)


def free_cards(boxes) -> list[FreeCard]:
    """Every 免费 pack card in the grid (reference boxes), top to bottom.

    Found from each 「免费」 button upward (a claimed card's title is covered),
    plus titles whose button reads something else (button None)."""
    cards: list[FreeCard] = []
    titled = set()
    for button in (box for box in boxes if is_free_button(box)):
        title = _nearest_above(button, boxes, BUTTON_BELOW_TITLE, _is_title)
        count_box = _nearest_above(button, boxes, COUNT_ABOVE_BUTTON, lambda box: COUNT_WORD in _text(box))
        done = _nearest_above(button, boxes, DONE_ABOVE_BUTTON, _is_done_mark) is not None
        if title is None and count_box is None and not done:
            continue  # a lone 「免费」 word: no card to tell
        bought, limit = _count_of(count_box)
        if title is not None:
            titled.add(id(title))
        cards.append(FreeCard(title, button, bought, limit, done, _period_of(count_box)))
    for title in boxes:
        if not _is_title(title) or id(title) in titled:
            continue
        count_box = next(
            (box for box in boxes if COUNT_WORD in _text(box) and _below(title, box, COUNT_BELOW_TITLE)),
            None,
        )
        bought, limit = _count_of(count_box)
        cards.append(FreeCard(title, None, bought, limit, period=_period_of(count_box)))

    def where(card):
        box = card.title if card.title is not None else card.button
        return (float(box.y), float(box.x))

    cards.sort(key=where)
    return cards


def free_diamond_card(boxes) -> FreeCard | None:
    """The card to act on: the first claimable one (a title with 钻 first),
    else a claimed one, else a titled one whose button is unread."""
    cards = free_cards(boxes)
    claimable = [card for card in cards if card.claimable]
    if claimable:
        return min(claimable, key=lambda card: "钻" not in card.title_text)
    for keep in (lambda card: card.used_up, lambda card: card.title is not None):
        picked = [card for card in cards if keep(card)]
        if picked:
            return picked[0]
    return None


def dialog_choice(boxes):
    """("confirm", box), ("cancel", box) or None (no dialog: no 取消).

    The confirm button is the one beside 取消 on its row; it is pressed only
    when its own text has no digit or currency mark."""
    cancels = [box for box in boxes if _text(box) in CANCEL_WORDS]
    if not cancels:
        return None
    cancel = cancels[0]
    cx, cy = _centre(cancel)
    candidates = []
    for box in boxes:
        if box is cancel:
            continue
        bx, by = _centre(box)
        if abs(by - cy) > DIALOG_ROW_DY or abs(bx - cx) > DIALOG_PAIR_DX:
            continue
        if any(word in _text(box) for word in CONFIRM_WORDS):
            candidates.append((abs(bx - cx), box))
    if not candidates:
        return ("cancel", cancel)
    confirm = min(candidates, key=lambda item: item[0])[1]
    if costs_something(getattr(confirm, "name", "")):
        return ("cancel", cancel)
    return ("confirm", confirm)


def pay_shop_point(boxes):
    """Above the 「付费商店」 label (reference boxes), or None."""
    for box in boxes:
        text = to_simplified(str(getattr(box, "name", "") or ""))
        x = word_centre_x(box, PAY_SHOP_WORDS, text=text)
        if x is not None:
            return (round(x), PAY_SHOP_ICON_Y)
    return None


class FreeDiamondTask(_ClaimTaskBase):
    claim_log_name = "free_diamond"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取免费钻石"
        self.description = "打开付费商店的常规礼包，只按免费钻石礼包上写着「免费」的按钮（绝不点任何价格按钮）。"
        self.icon = FluentIcon.SHOPPING_CART

    # The shop's title has a gift icon before it; 繁中 禮包 reads as 礼包 here.
    def _page_title_text(self, frame, name: str) -> str:
        text = to_simplified(super()._page_title_text(frame, name))
        if not self._title_matches(text, SHOP_TITLE_KEYWORDS) and section_icon_ys(frame):
            # A section with a name not known yet, or another language's words
            # for it: only asked after 主页's 付费商店 was pressed, the column
            # of section icons says a shop opened, and what is pressed there
            # still goes by the words read.
            self.info_set("付费商店新分区", text or "没读到字")
            text = f"{text} {SHOP_TITLE_KEYWORDS[-1]}".strip()
        return text

    def _entry_point(self):
        boxes = self._reference_boxes(self.capture_frame(), PAY_SHOP_LABEL_ROI, "付费商店入口")
        point = pay_shop_point(boxes)
        if point is None:
            self.log_info("领取免费钻石：主页底栏没读到「付费商店」，按量到的位置。")
            return PAY_SHOP_POINT
        return point

    def _grid(self) -> list:
        return self._reference_boxes(self.capture_frame(), GRID_ROI, "礼包列表")

    def run_claim(self) -> bool:
        if not self._open_page_from_home(SHOP_LABEL, self._entry_point, SHOP_TITLE_KEYWORDS):
            return self._claim_fail("打开付费商店")
        claimed = self._claim_on_shop_page()
        if not self._leave_to_home(SHOP_LABEL, SHOP_TITLE_KEYWORDS):
            return self._claim_fail("付费商店返回主页")
        if claimed is None:
            return self._claim_fail("领取免费钻石")
        return True

    def _open_regular_tab(self) -> None:
        tabs = self._wait_boxes(
            TAB_ROI,
            "礼包分页",
            lambda found: self._box_with(found, REGULAR_TAB_WORDS) is not None,
            timeout=2.0,
            reference=True,
        )
        tab = next((box for box in tabs if any(word in _text(box) for word in REGULAR_TAB_WORDS)), None)
        self.info_set("礼包分页 OCR", self._boxes_text(tabs) or "-")
        if tab is None:
            self.log_info("领取免费钻石：左边没读到「常规礼包／常態禮包」分页，不点。")
            return
        changed = self._click_until_changed(
            "常规礼包",
            lambda: self._click_reference_box(tab, after_sleep=0.6),  # 不用确认：_click_until_changed 列表没变会再点，分页重按无害
            (GRID_ROI,),
            wait=1.5,
        )
        if not changed:
            self.log_info("领取免费钻石：点了「常规礼包」列表没变，按已在常规礼包处理。")

    def _in_pack_section(self) -> bool:
        return is_pack_section_title(self._page_title_text(self.capture_frame(), SHOP_LABEL))

    def _open_pack_section(self) -> bool:
        """The shop's 「礼包」 section, tried icon by icon from the top: a
        section icon is a tab, pressing it is harmless."""
        if self._in_pack_section():
            return True
        found = section_icon_ys(self.capture_frame())[:SECTIONS_TRIED]
        self.info_set("付费商店分区图示", "、".join(map(str, found)) or "没找到，按量到的位置")
        # The shop opens on its first section: that icon comes last.
        for number, y in enumerate(found[1:] + found[:1] or PACK_SECTION_YS, 1):
            before = self._page_title_text(self.capture_frame(), SHOP_LABEL)
            for _attempt in range(SECTION_CLICK_ATTEMPTS):
                self.info_set("当前阶段", f"领取免费钻石：找「礼包」分区（第{number}次）")
                self._click_reference(SECTION_ICON_X, y, after_sleep=1.0)  # 不用确认：下面看标题，没变再点（分区图示，重按无害）
                other = 0  # looks in a row with another section's title
                for _look in range(4):
                    if self._in_pack_section():
                        return True
                    title = self._page_title_text(self.capture_frame(), SHOP_LABEL)
                    other = other + 1 if title not in ("", before) else 0
                    if other >= 2:  # not one half-drawn title
                        break
                    self.sleep(0.5)
                if other:
                    break
                if _ring_stuck_lately(self):
                    return False  # the server never answered: other icons won't either (YES-BD2 #175)
            self.log_info(f"领取免费钻石：左边 y={y} 的图示不是「礼包」分区，看下一个。")
        return False

    def _claim_on_shop_page(self) -> bool | None:
        """True claimed (every free card) or already claimed today; None gave up (why noted)."""
        if not self._open_pack_section():  # 有备案：左边图示从上往下一个个找，看标题
            self._note_why("付费商店里找不到「礼包」分区（左边的图示都看过了，标题没有一个是「礼包」）")
            self._save_flow_diagnostic("free_diamond_section_not_opened")
            return None
        self._grid_scrolled = False
        first = free_diamond_card(self._wait_grid(timeout=1.5))
        if first is None or not first.claimable:
            self._open_regular_tab()
        claimed: list[str] = []
        for _round in range(MAX_CLAIMS):
            boxes, card, seen = self._scan_cards()
            self.info_set("礼包列表 OCR", self._boxes_text(boxes)[:160] or "-")
            if card is None:
                return self._after_scan(claimed, seen)
            self.info_set(
                "免费钻石礼包",
                f"{card.title.name}；已领 {card.bought if card.bought is not None else '?'}/"
                f"{card.limit if card.limit is not None else '?'}",
            )
            if not self._press_free(card):
                return None
            claimed.append(card.title_text)
        self.log_info(f"领取免费钻石：已按满 {MAX_CLAIMS} 张，不再找。")
        return self._after_scan(claimed, [])

    def _after_scan(self, claimed: list[str], seen: list[FreeCard]) -> bool | None:
        """No claimable card left on the whole list."""
        if claimed:
            self.info_set(f"{LABEL}结果", f"已领取 {len(claimed)} 张")
            self.log_info(f"领取免费钻石：已领取 {'、'.join(claimed)}（钻石进邮箱）。")
            return True
        used = [card for card in seen if card.used_up]
        if any(card.unclaimed_unread and card.period == DAILY for card in seen) and not any(
            card.period in (DAILY, "") for card in used
        ):
            # Only the week's and the month's 1/1 seen, today's still 0/1 with
            # its title unread (English client 2K 2026-12-24): not claimed.
            self._note_why("今天的「免费」礼包还没领，但它的名字读不到，没有按")
            self._save_flow_diagnostic("free_diamond_title_unread")
            return None
        if used:
            # The same cards are read again on every scroll: list each reading once.
            counts = "、".join(
                dict.fromkeys(
                    f"{card.bought}/{card.limit}" if card.limit is not None else "购买完成" for card in used
                )
            )
            return self._done_already(f"免费钻石礼包今天已经领过（{counts}）")
        if any(card.title is not None and card.button is None for card in seen):
            # Only a read 「a/b次」 with a ≥ b (or the 购买完成 tick) says claimed.
            self._note_why("免费钻石礼包下面没读到「免费」按钮，也没读到已领完的次数")
            self._save_flow_diagnostic("free_diamond_button_unread")
            return None
        self._note_why("付费商店的常规礼包里没找到「免费钻石礼包」")
        self._save_flow_diagnostic("free_diamond_card_not_found")
        return None

    def _done_already(self, why: str) -> bool:
        self.info_set(f"{LABEL}结果", "今天已领过")
        self.log_info(f"领取免费钻石：{why}，不按。")
        run_report.add_current_note(why)
        return True

    def _wait_grid(self, timeout: float) -> list:
        return self._wait_boxes(
            GRID_ROI,
            "礼包列表",
            lambda found: any(card.claimable or card.used_up for card in free_cards(found)),
            timeout=timeout,
            reference=True,
        )

    def _scan_cards(self) -> tuple[list, FreeCard | None, list[FreeCard]]:
        """The first claimable card: where the list is now, else from its top
        down (a claimed card moves to the end, the list may be left scrolled).
        Also every card seen on the way."""
        seen: list[FreeCard] = []
        boxes: list = []
        looks = ["here"]
        if self._grid_scrolled:
            looks.append("top")
        looks += ["down"] * GRID_SCROLL_ROUNDS
        for step, look in enumerate(looks):
            if look == "top":
                self.info_set("当前阶段", "领取免费钻石：回到礼包列表最上面")
                self.scroll_client(GRID_SCROLL_POINT, 1, count=3 * GRID_SCROLL_ROUNDS, interval=0.05, after_sleep=0.8)
                self._grid_scrolled = False
            elif look == "down":
                self.info_set("当前阶段", f"领取免费钻石：往下找免费钻石礼包（第{step}次）")
                self.scroll_client(GRID_SCROLL_POINT, -1, count=3, interval=0.05, after_sleep=0.8)
                self._grid_scrolled = True
            boxes = self._wait_grid(timeout=3.0 if step == 0 else 1.5)
            cards = free_cards(boxes)
            seen.extend(cards)
            claimable = [card for card in cards if card.claimable]
            if claimable:
                return boxes, min(claimable, key=lambda card: "钻" not in card.title_text), seen
        return boxes, None, seen

    def _same_card_claimable(self, identity: tuple[str, str]) -> bool:
        return any(card.claimable and card.identity == identity for card in free_cards(self._grid()))

    def _dialog(self):
        return dialog_choice(self._reference_boxes(self.capture_frame(), DIALOG_ROI, "免费钻石确认"))

    def _press_free(self, card: FreeCard) -> bool | None:
        button = card.button
        if not is_free_button(button):  # 再核对一次：只按写着「免费」的
            self._note_why("免费钻石礼包的按钮不是「免费」，不按")
            return None
        baseline = self._frame_brightness(self.capture_frame())
        self._sleep_after_recognition()
        self.info_set("当前阶段", "领取免费钻石：点「免费」")
        self.log_info(f"领取免费钻石：按「{button.name}」（{card.title.name}）。")
        same = card.identity
        outcome = self.press_and_confirm(
            LABEL,
            lambda: self._click_reference_box(button, after_sleep=1.0),
            lambda: self._dialog() is not None or not self._same_card_claimable(same),
            still_before=lambda: self._dialog() is None and self._same_card_claimable(same),
        )
        if not outcome:
            self._note_why("按了「免费」，画面没有变化，没领到")
            self._save_flow_diagnostic("free_diamond_press_unconfirmed")
            return None
        if not self._answer_dialog():  # 有备案：认不出或带价格的确认框已按取消+Esc；付费商店里不再试别的按法（安全优先）
            return None
        if not self._settle_after_claim(LABEL, SHOP_TITLE_KEYWORDS, baseline):
            return None
        # The same card (same title) still free = not claimed; another free
        # card taking its place (每周 after 每日, 2K clone 2026-12-21) is the next one.
        self._wait_grid(timeout=2.0)
        if self._same_card_claimable(same):
            self._note_why(f"按了「免费」又回到礼包页，「{card.title.name}」还是「免费」，没领到")
            self._save_flow_diagnostic("free_diamond_still_free")
            return None
        self.log_info(f"领取免费钻石：「{card.title.name}」已领取（钻石进邮箱）。")
        return True

    def _answer_dialog(self) -> bool:
        """The 「免费」 press may open a confirm dialog: its confirm button
        (no price on it, same place two looks in a row), else 取消."""
        previous = None
        for look in range(DIALOG_LOOKS):
            if look:
                self.sleep(0.4)
            choice = self._dialog()
            if choice is None:
                return True  # no dialog (or it closed): the reward step follows
            kind, box = choice
            if kind == "cancel":
                self.log_info(f"领取免费钻石：确认框的按钮有价格或认不出（{self._boxes_text([box])}），按取消。")
                self._click_reference_box(box, after_sleep=0.8)  # 不用确认：只按读到的取消，没关掉留给 Esc 和回主页
                if self._dialog() is not None:
                    self.tap_escape(after_sleep=0.8)
                self._note_why("按「免费」后出现的确认框按钮带价格或认不出，已取消，没领")
                self._save_flow_diagnostic("free_diamond_dialog_cancelled")
                return False
            here = _centre(box)
            if previous is not None and abs(previous[0] - here[0]) <= 8 and abs(previous[1] - here[1]) <= 8:
                self.log_info(f"领取免费钻石：确认框按「{box.name}」。")
                self.press_and_confirm(
                    f"{LABEL}确认",
                    lambda: self._click_reference_box(box, after_sleep=1.0),
                    lambda: self._dialog() is None,
                    retries=0,
                )
                return True
            previous = here
        # A dialog that kept moving: leave it.
        self.tap_escape(after_sleep=0.8)
        self._note_why("按「免费」后的确认框一直没停稳，按了 Esc，没领")
        self._save_flow_diagnostic("free_diamond_dialog_unsettled")
        return False


__all__ = [
    "FreeCard",
    "FreeDiamondTask",
    "costs_something",
    "dialog_choice",
    "free_cards",
    "free_diamond_card",
    "is_free_button",
    "is_pack_section_title",
    "pay_shop_point",
    "section_icon_ys",
]
