"""跑商 卖: the 价目表 must not drop a 120% item silently.

B站 2026-12-04 (player zhehua777, 简中): for half a month 跑商 「进商店看一眼已拥有的
可售物品就退出了，也不卖」, though the items were on the tool's sale list.  The only
path that opens the shop, looks at the owned items and leaves without a warning is
the 价目表 (仅显示已拥有的道具) dropping every planned item; the run then ended
「完成」 and only the log said why.  Two gaps are closed here:

* a 当前 row whose ↑% badge went unread counted as "below 120%" and its item was
  never looked for; now it is unknown and its shop still checks the ↑120% mark;
* the report now says, per item, why it was not sold (价目表 showed a lower rate,
  or the item was not on the owned list), with the sale date the tool used.
"""

import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import run_report
from src.tasks.map_trade.models import CalendarEntry
from src.tasks.map_trade.trader_price_list import owned_rates

FIXTURE = (
    Path(__file__).parent
    / "fixtures/map_trade/trade_shop/price_list_owned_only_leo_2k_as_1080.jpg"
)


def box(name, cx, cy, width=60, height=24):
    return SimpleNamespace(
        name=name, x=cx - width / 2, y=cy - height / 2, width=width, height=height
    )


def row(name, y, rate, current="当前"):
    boxes = [
        box(name, 830, y + 8),
        box(current, 1110, y),
        box("2,250", 1220, y),
        box("剧情游戏卡16", 1440, y),
        box("每月27日", 1120, y + 42),
        box("↑120%", 1320, y + 42),
    ]
    if rate is not None:
        boxes.append(box(f"↑{rate}%", 1320, y))
    return boxes


class UnreadBadgeTest(unittest.TestCase):
    def test_a_row_without_a_read_badge_is_unknown_not_below_120(self):
        boxes = row("番茄", 394, None) + row("大麦", 504, 120) + row("黄油", 614, 118)
        self.assertEqual(
            [("番茄", None), ("大麦", True), ("黄油", False)], owned_rates(boxes)
        )

    def test_traditional_rows_read_the_same(self):
        # A 繁中 game: 當前 and 番茄/大麥 (the reader simplifies before this).
        boxes = row("番茄", 394, None, "当前") + row("大麦", 504, 120, "当前")
        self.assertEqual([("番茄", None), ("大麦", True)], owned_rates(boxes))

    def _reader(self, pages):
        from src.tasks.map_trade.trader_price_list import PriceListMixin

        state = SimpleNamespace(page=0, drags=0)
        reader = object.__new__(PriceListMixin)
        logs = []
        reader.task = SimpleNamespace(
            log_warning=logs.append, log_info=logs.append, operate_click=lambda *a, **k: None
        )
        reader._status = lambda *args: None
        reader._open_price_list = lambda: True
        reader._close_price_list = lambda: True
        reader._ticked_within = lambda seconds: True
        reader._settled_rows = lambda: list(pages[min(state.page, len(pages) - 1)])

        def drag(back=False):
            state.drags += 1
            state.page += -1 if back else 1
            return True

        reader._drag_price_list = drag
        return reader, state, logs

    def test_an_unread_badge_still_sends_the_item_to_its_shop(self):
        reader, _, logs = self._reader([[("番茄", None), ("黄油", False)]])
        self.assertEqual({"番茄"}, reader.owned_items_at_max_rate())
        self.assertEqual({"番茄": None, "黄油": False}, reader._price_list_rates)
        self.assertTrue(any("没读到番茄今天的涨幅" in line for line in logs))

    def test_an_unread_badge_does_not_end_the_list(self):
        # Sorted by today's rate: only a row read below 120% ends the reading.
        pages = [
            [("钢铁块", True), ("番茄", None), ("大麦", True), ("巧克力", True)],
            [("大麦", True), ("巧克力", True), ("卢戈山参烤串", True), ("黄油", False)],
        ]
        reader, state, _ = self._reader(pages)
        found = reader.owned_items_at_max_rate()
        self.assertEqual({"钢铁块", "番茄", "大麦", "巧克力", "卢戈山参烤串"}, found)
        self.assertEqual(1, state.drags)

    def test_a_lower_rate_still_drops_the_item(self):
        reader, _, _ = self._reader([[("风圣石", True), ("番茄", False)]])
        self.assertEqual({"风圣石"}, reader.owned_items_at_max_rate())


class ReportSaysWhyTest(unittest.TestCase):
    def setUp(self):
        self.notes = []
        patcher = mock.patch.object(run_report, "add_current_note", self.notes.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _trader(self, rates):
        from src.tasks.map_trade.trader import Trader

        trader = object.__new__(Trader)
        logs = []
        trader.task = SimpleNamespace(log_info=logs.append, log_warning=logs.append)
        trader.vision = SimpleNamespace(simplify=lambda value: value)
        trader._sale_calendar_date = date(2026, 12, 4)
        trader._sold_today = None

        def read():
            trader._price_list_rates = dict(rates)
            return {name for name, at_max in rates.items() if at_max is not False}

        trader.owned_items_at_max_rate = read
        return trader, logs

    def test_nothing_sold_says_why_on_the_report(self):
        # The player's case: today's items owned, the 价目表 read none at 120%.
        trader, logs = self._trader({"番茄": False, "风圣石": True})
        kept = trader._keep_owned_at_max_rate(
            [CalendarEntry("番茄", "S1"), CalendarEntry("大麦", "S1")]
        )
        self.assertEqual([], kept)
        self.assertEqual(
            [
                "卖：12月4号出售日历上的番茄，价目表显示今天不是↑120%，所以没卖",
                "卖：12月4号出售日历上的大麦，价目表（仅显示已拥有）里没看到，所以没卖",
            ],
            self.notes,
        )
        self.assertTrue(any("价目表读到的已拥有道具：番茄、风圣石↑120" in line for line in logs))

    def test_traditional_names_on_the_list_are_matched(self):
        trader, _ = self._trader({"大麥": False})
        trader._keep_owned_at_max_rate([CalendarEntry("大麦", "S1")])
        self.assertEqual(
            ["卖：12月4号出售日历上的大麦，价目表显示今天不是↑120%，所以没卖"], self.notes
        )

    def test_a_sold_item_leaves_no_note(self):
        trader, _ = self._trader({"番茄": True, "大麦": None})
        kept = trader._keep_owned_at_max_rate(
            [CalendarEntry("番茄", "S1"), CalendarEntry("大麦", "S1")]
        )
        self.assertEqual(["番茄", "大麦"], [entry.item for entry in kept])
        self.assertEqual([], self.notes)


try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealPriceListTest(unittest.TestCase):
    """Leo's 简中 价目表 (2K, owned only): 风圣石/樱桃 ↑120%, 卢戈山参烤串/黄油 118%."""

    @classmethod
    def setUpClass(cls):
        from tests.test_page_lookalikes import _trader, navigator_with_real_ocr

        cls.trader = _trader(navigator_with_real_ocr())
        cls.frame = cv2.imread(str(FIXTURE))

    def _rows(self, frame):
        from src.tasks.map_trade.trader_price_list import PRICE_LIST_ROWS_REGION

        boxes = self.trader._ref_boxes(frame, PRICE_LIST_ROWS_REGION, "价目表内容")
        return {self.trader._normal(name): at_max for name, at_max in owned_rates(boxes)}

    def test_the_real_list_reads_each_rate(self):
        rows = self._rows(self.frame)
        self.assertIs(True, rows.get("风圣石"))
        self.assertIs(True, rows.get("樱桃"))
        self.assertIs(False, rows.get("卢戈山参烤串"))

    def test_a_badge_that_does_not_read_is_unknown(self):
        frame = self.frame.copy()
        # 风圣石's 当前 ↑120% badge painted over with the list's own background.
        frame[372:400, 1282:1362] = frame[372:400, 960:1040]
        rows = self._rows(frame)
        self.assertIsNone(rows.get("风圣石"))
        self.assertIs(True, rows.get("樱桃"))


if __name__ == "__main__":
    unittest.main()
