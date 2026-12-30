"""Read the sell page's 价目表 to learn what is worth selling today.

The user's method (demo 2026-09-27): on the 出售 page press 价目表 and tick
仅显示已拥有的道具.  Every listed item is in the bag; its 当前 row shows
today's rate.  Items at ↑120% today are the only ones worth selling, so the
shops of the other planned items need not be searched at all, and with no
120% row the sell step can stop at once.  The list is sorted by today's rate,
so reading stops at the first row below 120%.

Coordinates are 1920x1080 references measured on the 4K client.
"""

from __future__ import annotations

import re

import cv2
import numpy as np

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks.map_trade.vision import normalize_text
from src.utils.image_utils import relative_roi_frame
from src.utils.frozen_screen import resting
from src.utils.press_confirm import press_and_confirm

REF_W, REF_H = 1920, 1080
PRICE_LIST_BUTTON_REGION = (1300, 975, 1560, 1040)  # 价目表 (never 一键出售)
PRICE_LIST_TITLE_REGION = (430, 250, 700, 300)
PRICE_LIST_OPEN_SECONDS = 4.0  # the list's title after a press
PRICE_LIST_ROWS_REGION = (660, 350, 1490, 790)
OWNED_ONLY_CHECKBOX_POINT = (1468, 814)
OWNED_ONLY_CHECKBOX_BOX = (1452, 800, 1484, 830)
PRICE_LIST_CLOSE_POINT = (1480, 252)
PRICE_LIST_CLOSE_SECONDS = 4.0  # the title gone after ✕
PRICE_LIST_SCROLL_X = 1000
# One row is 110 px and 4 rows show.  The list keeps gliding after the
# button is let go: on Leo's 2K PC (2026-10-12) a 300 px drag in 0.5 s moved
# it about 630 px (5.7 rows) and the 5th row (巧克力 at 120%) was never read.
# A shorter, slower drag leaves rows in common with the page before, and a
# page with no row in common is dragged back once (see owned_items_at_max_rate).
PRICE_LIST_SCROLL_FROM_Y = 720
PRICE_LIST_SCROLL_TO_Y = 560
PRICE_LIST_SCROLL_SECONDS = 0.8
PRICE_LIST_BACK_FROM_Y = 450
PRICE_LIST_BACK_TO_Y = 560
# Small steps: more pages before the list runs out of 120% rows.
PRICE_LIST_MAX_PAGES = 6
# Parts of the 价目表 are read this long before a miss counts.
PRICE_LIST_READ_SECONDS = 3.0
CURRENT_LABEL = "当前"
# Columns (1080 reference x): item name, 当前 label, the ↑% badge.
NAME_COLUMN = (740, 1000)
RATE_COLUMN = (1240, 1380)
ROW_TOLERANCE = 30
MAX_RATE_TEXT = "120"
CHECKBOX_GOLD_MIN_RATIO = 0.15


def _center(box) -> tuple[float, float]:
    return (
        float(box.x) + float(box.width) / 2,
        float(box.y) + float(box.height) / 2,
    )


def owned_rates(boxes) -> list[tuple[str, bool | None]]:
    """(item name, at 120% today) for each 当前 row, top to bottom.

    The second value is None when the row's ↑% badge went unread: that row
    is neither proof of 120% nor of a lower rate.
    ``boxes`` are OCR boxes in 1080-reference coordinates.
    """

    currents = sorted(
        (_center(box)[1] for box in boxes if CURRENT_LABEL in normalize_text(box.name)),
    )
    rows = []
    for y in currents:
        rate = [
            normalize_text(box.name)
            for box in boxes
            if RATE_COLUMN[0] <= _center(box)[0] <= RATE_COLUMN[1]
            and abs(_center(box)[1] - y) <= ROW_TOLERANCE / 2
        ]
        names = [
            box
            for box in boxes
            if NAME_COLUMN[0] <= _center(box)[0] <= NAME_COLUMN[1]
            and abs(_center(box)[1] - y) <= ROW_TOLERANCE
            and not re.fullmatch(r"[\d,.]+", normalize_text(box.name))
        ]
        if not names:
            continue
        name = min(names, key=lambda box: abs(_center(box)[1] - y)).name
        # The price sits in this column too and is often one box with the
        # badge (「192 120%」, 「30120%」 on Leo's 简中 2K list): only a number
        # read with its % sign is the badge.
        percents = [
            value.replace(",", "") for text in rate for value in re.findall(r"[\d,]+(?=\s*%)", text)
        ]
        if any(value.endswith(MAX_RATE_TEXT) for value in percents) or any(
            MAX_RATE_TEXT in re.sub(r"\D", "", text) for text in rate
        ):
            at_max: bool | None = True
        elif percents:
            at_max = False
        else:
            # No ↑% read on this row (only the price, or nothing): not proof
            # it is below 120%.
            at_max = None
        rows.append((str(name), at_max))
    return rows


# Each row's second line: 「每月11日 72 ↑120% 剧情游戏卡 8」, the date of the
# month the game pays ↑120% for it (Leo's 土豆汤 picture 2026-12-08; on the
# 1080 reference it sits about 52 px under 当前, frame
# tests/fixtures/map_trade/trade_shop/price_list_owned_only_leo_2k_as_1080.jpg).
PEAK_DAY_COLUMN = (1040, 1230)  # also when OCR joins the date and price
PEAK_DAY_BELOW = (20, 80)
PEAK_DAY_PATTERN = re.compile(r"每月(\d{1,2})[日号號]")


def peak_days(boxes) -> dict[str, int]:
    """{item name: the 每月N日 date shown under its 当前 row} on one page.

    A row whose date went unread is left out: nothing is said about it.
    ``boxes`` are OCR boxes in 1080-reference coordinates.
    """

    currents = sorted(
        (_center(box)[1] for box in boxes if CURRENT_LABEL in normalize_text(box.name)),
    )
    found: dict[str, int] = {}
    for y in currents:
        names = [
            box
            for box in boxes
            if NAME_COLUMN[0] <= _center(box)[0] <= NAME_COLUMN[1]
            and abs(_center(box)[1] - y) <= ROW_TOLERANCE
            and not re.fullmatch(r"[\d,.]+", normalize_text(box.name))
        ]
        if not names:
            continue
        name = str(min(names, key=lambda box: abs(_center(box)[1] - y)).name)
        days = []
        for box in boxes:
            cx, cy = _center(box)
            if not (PEAK_DAY_COLUMN[0] <= cx <= PEAK_DAY_COLUMN[1]):
                continue
            if not (PEAK_DAY_BELOW[0] <= cy - y <= PEAK_DAY_BELOW[1]):
                continue
            match = PEAK_DAY_PATTERN.search(normalize_text(box.name))
            if match and 1 <= int(match.group(1)) <= 31:
                days.append(int(match.group(1)))
        if len(set(days)) == 1:
            found[name] = days[0]
    return found


def _shares_row(rows: list[tuple[str, bool | None]], seen: list[str]) -> bool:
    known = {normalize_text(name) for name in seen}
    return any(normalize_text(name) in known for name, _max in rows)


class PriceListMixin:
    # Set fresh by owned_items_at_max_rate for each read of the list.
    _price_list_peak_days: dict[str, int] | None = None

    def _ref_point(self, x: float, y: float) -> tuple[float, float]:
        return x / REF_W, y / REF_H

    def _ref_boxes(self, frame, region, name: str) -> list:
        height, width = frame.shape[:2]
        left, top, right, bottom = region
        x0, y0, crop = relative_roi_frame(
            frame, (left / REF_W, top / REF_H, right / REF_W, bottom / REF_H)
        )
        scale_x, scale_y = REF_W / width, REF_H / height
        boxes = []
        for box in self.vision.ocr_boxes(crop, name, target_height=0):
            boxes.append(
                type(
                    "RefBox",
                    (),
                    {
                        "name": str(getattr(box, "name", "")),
                        "x": (float(box.x) + x0) * scale_x,
                        "y": (float(box.y) + y0) * scale_y,
                        "width": float(box.width) * scale_x,
                        "height": float(box.height) * scale_y,
                    },
                )()
            )
        return boxes

    def _price_list_open(self, frame=None) -> bool:
        """The list's own title (checked on real pictures in
        tests/test_page_lookalikes.py: the ✕ and Esc remedies rely on it)."""
        if frame is None:
            frame = self.vision.capture()
        boxes = self._ref_boxes(frame, PRICE_LIST_TITLE_REGION, "价目表标题")
        return any("价目表" in normalize_text(box.name) for box in boxes)

    def _wait_price_list(self, open_: bool, timeout: float = 4.0) -> bool:
        end_at = monotonic() + timeout
        while True:
            if self._price_list_open() == open_:
                return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(0.3)

    def _owned_only_ticked(self) -> bool:
        frame = self.vision.capture()
        height, width = frame.shape[:2]
        left, top, right, bottom = OWNED_ONLY_CHECKBOX_BOX
        patch = frame[
            round(top / REF_H * height) : round(bottom / REF_H * height),
            round(left / REF_W * width) : round(right / REF_W * width),
        ]
        if patch.size == 0:
            return False
        hsv = cv2.cvtColor(patch[:, :, :3], cv2.COLOR_BGR2HSV)
        gold = cv2.inRange(hsv, np.array((15, 90, 140)), np.array((35, 255, 255)))
        return float(np.count_nonzero(gold)) / gold.size >= CHECKBOX_GOLD_MIN_RATIO

    def _price_list_button(self):
        boxes = self._ref_boxes(self.vision.capture(), PRICE_LIST_BUTTON_REGION, "价目表按钮")
        return next(
            (
                box
                for box in boxes
                if "价目表" in normalize_text(box.name)
                and "出售" not in normalize_text(box.name)
            ),
            None,
        )

    def _open_price_list(self) -> bool:
        end_at = monotonic() + PRICE_LIST_READ_SECONDS
        while True:
            button = self._price_list_button()
            if button is not None or monotonic() >= end_at:
                break
            self.task.sleep(0.4)
        if button is None:
            return False
        point = self._ref_point(*_center(button))
        # A swallowed press left the shop as it was and the shop search ran
        # instead (YES-BD2 #60): pressed once more while the button shows (an
        # opened list whose title went unread covers it).
        return bool(
            press_and_confirm(
                "卖：价目表",
                lambda: self.task.operate_click(*point, after_sleep=0.8),
                self._price_list_open,
                sleep=self.task.sleep,
                log=self.task.log_info,
                still_before=lambda: self._price_list_button() is not None,
                timeout=PRICE_LIST_OPEN_SECONDS,
                resting=lambda: resting(self.task),
            )
        )

    def _close_price_list(self) -> bool:
        """✕, once more while the list still shows, then Esc.

        A dropped ✕ used to leave selling under the list with only 「价目表关闭
        失败」 logged.  The remedies are steps 3 and 4 of
        docs/dev-notes/bug-prevention.md, each only while the list's title
        still reads, so no press lands on the sell page under it.
        """

        point = self._ref_point(*PRICE_LIST_CLOSE_POINT)
        if press_and_confirm(
            "卖：关闭价目表",
            lambda: self.task.operate_click(*point, after_sleep=0.6),
            lambda: not self._price_list_open(),
            sleep=self.task.sleep,
            log=self.task.log_info,
            still_before=self._price_list_open,
            timeout=PRICE_LIST_CLOSE_SECONDS,
            clock=monotonic,
        ):
            return True
        tap_escape = getattr(self.task, "tap_escape", None)
        if not callable(tap_escape) or not self._price_list_open():
            return False
        # Leo 「關不掉 就按ESC做備案」: Esc closes only the list on top.
        self.task.log_info("卖：价目表按了两次✕还开着，改按 Esc。")
        if not (tap_escape(after_sleep=0.6) and self._wait_price_list(False)):
            return False
        # Esc must not have left the shop as well: the sell page's own
        # 价目表 button is under the list.
        if self._price_list_button() is None:
            self.task.log_warning("卖：按 Esc 关掉价目表后，出售页的「价目表」按钮也不见了。")
            return False
        return True

    def _drag_price_list(self, back: bool = False) -> bool:
        """Show later rows, or with ``back`` a little of the rows above."""

        height, width = self.vision.capture().shape[:2]
        x = round(PRICE_LIST_SCROLL_X / REF_W * width)
        from_y, to_y = (
            (PRICE_LIST_BACK_FROM_Y, PRICE_LIST_BACK_TO_Y)
            if back
            else (PRICE_LIST_SCROLL_FROM_Y, PRICE_LIST_SCROLL_TO_Y)
        )
        return bool(
            self.task.drag_client(
                (x, round(from_y / REF_H * height)),
                (x, round(to_y / REF_H * height)),
                duration=PRICE_LIST_SCROLL_SECONDS,
                after_sleep=0.8,
            )
        )

    def _ticked_within(self, seconds: float) -> bool:
        end_at = monotonic() + seconds
        while True:
            if self._owned_only_ticked():
                return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(0.3)

    def _settled_rows(self) -> list[tuple[str, bool | None]]:
        """Rows once two reads agree: the list re-filters after the tick and
        moves after a drag, and one early read decided the whole sale."""

        previous = None
        rows: list[tuple[str, bool | None]] = []
        end_at = monotonic() + PRICE_LIST_READ_SECONDS
        while True:
            boxes = self._ref_boxes(self.vision.capture(), PRICE_LIST_ROWS_REGION, "价目表内容")
            rows = owned_rates(boxes)
            if (rows and rows == previous) or monotonic() >= end_at:
                # Only noted (checked against the sale calendar), never used
                # to decide what is sold.
                if self._price_list_peak_days is not None:
                    self._price_list_peak_days.update(peak_days(boxes))
                return rows
            previous = rows
            self.task.sleep(0.4)

    def owned_items_at_max_rate(self) -> set[str] | None:
        """Names of bag items at ↑120% today, or None when the list is unreadable.

        A row whose ↑% went unread is returned too: its shop still checks the
        card's ↑120% mark, while dropping it here left a 120% item unsold with
        nothing on the report.  ``_price_list_rates`` keeps what each row read.
        """

        self._price_list_left_open = False
        self._price_list_rates = {}
        self._price_list_peak_days = {}
        if not self._open_price_list():
            self.task.log_warning("卖：价目表没有打开，改为逐个商店查找。")
            return None
        try:
            # Looked at twice before clicking: a box not drawn yet reads
            # unticked, and the click would untick a ticked one.
            if not self._ticked_within(0.6):
                self.task.operate_click(
                    *self._ref_point(*OWNED_ONLY_CHECKBOX_POINT), after_sleep=0.5
                )
                if not self._ticked_within(2.0):
                    self.task.log_warning("卖：未能勾选「仅显示已拥有的道具」，改为逐个商店查找。")
                    return None
            found: set[str] = set()
            seen: list[str] = []
            for page in range(PRICE_LIST_MAX_PAGES):
                rows = self._settled_rows()
                if page and not rows:
                    # Every row so far was at 120%: the rows below may be too.
                    self.task.log_warning("卖：价目表翻页后没读到内容，改为逐个商店查找。")
                    return None
                if page and not _shares_row(rows, seen):
                    # No row in common with the page before: the list may have
                    # glided past a row, and a row never read is never sold.
                    if not self._drag_price_list(back=True):
                        self.task.log_warning("卖：无法拖动价目表，改为逐个商店查找。")
                        return None
                    rows = self._settled_rows()
                    if rows and not _shares_row(rows, seen):
                        self.task.log_warning("卖：价目表翻页可能漏看了几行，改为逐个商店查找。")
                        return None
                new_rows = [row for row in rows if row[0] not in seen]
                seen.extend(name for name, _max in new_rows)
                found.update(name for name, at_max in rows if at_max is not False)
                for name, at_max in rows:
                    self._price_list_rates[name] = at_max
                unread = [name for name, at_max in rows if at_max is None]
                if unread:
                    self.task.log_info(
                        f"卖：价目表没读到{'、'.join(unread)}今天的涨幅，仍去商店看它是不是↑120%。"
                    )
                listed = "、".join(
                    f"{n}{'↑120' if m else ('↑?' if m is None else '')}" for n, m in rows
                )
                self._status("价目表已拥有", listed)
                # Sorted by today's rate: a row read below 120% ends the search.
                if not rows or any(at_max is False for _name, at_max in rows) or not new_rows:
                    break
                if page + 1 >= PRICE_LIST_MAX_PAGES:
                    # Still all at 120% on the last page: rows below unread.
                    self.task.log_warning("卖：价目表 120% 的商品太多，没看完，改为逐个商店查找。")
                    return None
                if not self._drag_price_list():
                    self.task.log_warning("卖：无法拖动价目表，改为逐个商店查找。")
                    return None
            if not seen:
                # An empty owned list is possible (nothing in the bag), but an
                # unread one is not proof: fall back to the shop search.
                self.task.log_warning("卖：价目表内容未读到，改为逐个商店查找。")
                return None
            return found
        finally:
            if not self._close_price_list():
                # Selling under the list would press its rows (run_sell stops).
                self._price_list_left_open = True
                self.task.log_warning(
                    "卖：价目表关不掉（按了✕和 Esc），这次先不卖，免得点到价目表上。"
                )
