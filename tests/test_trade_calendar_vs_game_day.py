"""跑商: the sale calendar must agree with the game's own 每月N日.

Leo 2026-12-08 「为啥8号买土豆汤 不应该是11号吗」「不要再犯這種錯誤」: the game's
价目表 shows 土豆汤 「每月11日 ↑120% 剧情游戏卡 8」, but the bundled calendar had it
under 8号, copied from a sheet that put the card number in the date (the sheet
says 11号 now).  The tool read only the 当前 line, so nothing ever showed the
slip: 8号 found it below 120% and 11号 logged it as 「不在今日清单（不卖）」.

Two guards here:

* the dates the game has shown us are checked against the bundled calendar;
* each run reads the 每月N日 line under every 价目表 row and puts a line on the
  report when the calendar names another date (said only, never used to sell).
"""

import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import run_report
from src.tasks.map_trade import sale_days
from src.tasks.map_trade.models import CalendarEntry
from src.tasks.map_trade.sale_days import bundled_sale_days, day_items
from src.tasks.map_trade.trader_price_list import owned_rates, peak_days

FIXTURE = (
    Path(__file__).parent
    / "fixtures/map_trade/trade_shop/price_list_owned_only_leo_2k_as_1080.jpg"
)

# 每月N日 the game itself showed (not a sheet), with where we saw it.
GAME_SALE_DAYS = {
    "土豆汤": 11,  # Leo's 简中 价目表 crop, 2026-12-08: 每月11日 ↑120% 剧情游戏卡 8
    "卢戈山参烤串": 12,  # FIXTURE: 每月12日 ↑120% 剧情游戏卡 14
    "黄油": 18,  # FIXTURE: 每月18日 ↑120% 剧情游戏卡 2
}


def box(name, cx, cy, width=60, height=24):
    return SimpleNamespace(
        name=name, x=cx - width / 2, y=cy - height / 2, width=width, height=height
    )


def row(name, y, rate, peak, current="当前"):
    """One 价目表 row at the FIXTURE's places (1080 reference): the name at
    the 当前 line, the 每月N日 line 52 px under it."""

    boxes = [
        box(name, 830, y + 8),
        box("60", 800, y + 48),
        box(current, 1103, y),
        box("70", 1250, y),
        box(f"↑{rate}%", 1320, y),
        box("剧情游戏卡8", 1420, y),
        box("72", 1250, y + 52),
        box("↑120%", 1320, y + 52),
    ]
    if peak:
        boxes.append(box(peak, 1118, y + 52, width=74))
    return boxes


class GameDaysAgreeWithTheCalendarTest(unittest.TestCase):
    def test_every_date_the_game_showed_is_the_calendar_date(self):
        table = bundled_sale_days(date(2026, 12, 8))
        for item, game_day in GAME_SALE_DAYS.items():
            with self.subTest(item=item):
                days = [day for day, entries in table.items() if item in day_items(entries)]
                self.assertEqual([game_day], days)


class PeakDaysTest(unittest.TestCase):
    def test_the_date_line_under_each_row(self):
        boxes = row("土豆汤", 385, 118, "每月11日") + row("卢戈山参烤串", 495, 118, "每月12日")
        self.assertEqual({"土豆汤": 11, "卢戈山参烤串": 12}, peak_days(boxes))

    def test_traditional_rows(self):
        # 繁中 game (推測: the same 每月N日 wording; the reader simplifies 當前).
        boxes = row("馬鈴薯湯", 385, 118, "每月11日", "当前")
        self.assertEqual({"馬鈴薯湯": 11}, peak_days(boxes))

    def test_a_date_read_together_with_its_price(self):
        boxes = row("土豆汤", 385, 118, None)
        boxes.append(box("每月11日72", 1160, 437, width=140))
        self.assertEqual({"土豆汤": 11}, peak_days(boxes))

    def test_an_unread_date_says_nothing(self):
        self.assertEqual({}, peak_days(row("土豆汤", 385, 118, None)))
        self.assertEqual({}, peak_days(row("土豆汤", 385, 118, "每月")))

    def test_the_next_rows_date_is_not_taken(self):
        # Only the line under this row's 当前: the next row's date is 110 px down.
        boxes = row("土豆汤", 385, 118, None) + row("黄油", 495, 118, "每月18日")
        self.assertEqual({"黄油": 18}, peak_days(boxes))

    def test_reading_the_rates_is_unchanged(self):
        boxes = row("土豆汤", 385, 118, "每月11日") + row("苹果", 495, 120, "每月27日")
        self.assertEqual([("土豆汤", False), ("苹果", True)], owned_rates(boxes))


class SettledRowsKeepTheDatesTest(unittest.TestCase):
    def test_the_dates_of_every_page_are_kept(self):
        from src.tasks.map_trade.trader_price_list import PriceListMixin

        reader = object.__new__(PriceListMixin)
        pages = iter([row("土豆汤", 385, 120, "每月11日")] * 2)
        reader.vision = SimpleNamespace(capture=lambda: None)
        reader._ref_boxes = lambda frame, region, name: next(pages)
        reader.task = SimpleNamespace(sleep=lambda _s: None)
        reader._price_list_peak_days = {}
        self.assertEqual([("土豆汤", True)], reader._settled_rows())
        self.assertEqual({"土豆汤": 11}, reader._price_list_peak_days)

    def test_a_reader_never_opened_keeps_nothing(self):
        from src.tasks.map_trade.trader_price_list import PriceListMixin

        reader = object.__new__(PriceListMixin)
        pages = iter([row("土豆汤", 385, 120, "每月11日")] * 2)
        reader.vision = SimpleNamespace(capture=lambda: None)
        reader._ref_boxes = lambda frame, region, name: next(pages)
        reader.task = SimpleNamespace(sleep=lambda _s: None)
        reader._settled_rows()
        self.assertIsNone(PriceListMixin._price_list_peak_days)


class ReportSaysTheCalendarDiffersTest(unittest.TestCase):
    def setUp(self):
        self.notes = []
        patcher = mock.patch.object(run_report, "add_current_note", self.notes.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _trader(self, rates, peaks, sale_date=date(2026, 12, 11), config=None):
        from src.tasks.map_trade.trader import Trader

        trader = object.__new__(Trader)
        logs = []
        trader.task = SimpleNamespace(
            log_info=logs.append, log_warning=logs.append, config=config or {}
        )
        trader.vision = SimpleNamespace(simplify=lambda value: value)
        trader._sale_calendar_date = sale_date
        trader._sold_today = None

        def read():
            trader._price_list_rates = dict(rates)
            trader._price_list_peak_days = dict(peaks)
            return {name for name, at_max in rates.items() if at_max is not False}

        trader.owned_items_at_max_rate = read
        return trader, logs

    def _old_calendar(self):
        # The table shipped until 2026-12-08: 土豆汤 under 8号.
        return mock.patch.object(
            sale_days, "NEXT_CALENDAR_FILE", sale_days.SECOND_NEXT_CALENDAR_FILE
        )

    def test_the_old_calendar_is_caught_on_the_11th(self):
        trader, logs = self._trader({"土豆汤": True, "牛奶": True}, {"土豆汤": 11, "牛奶": 11})
        with self._old_calendar():
            kept = trader._keep_owned_at_max_rate([CalendarEntry("牛奶", "S7")])
        self.assertEqual(["牛奶"], [entry.item for entry in kept])  # selling unchanged
        self.assertEqual(
            ["卖：出售日历和游戏不一致：游戏价目表写土豆汤每月11日↑120%，程序的出售日历写8号，请回报给作者"],
            self.notes,
        )
        self.assertTrue(any("出售日历和游戏不一致" in line for line in logs))

    def test_the_old_calendar_is_caught_on_the_8th_too(self):
        # 8号: 土豆汤 at 118% is dropped as before, and the date line says why.
        trader, _ = self._trader({"土豆汤": False}, {"土豆汤": 11}, date(2026, 12, 8))
        with self._old_calendar():
            kept = trader._keep_owned_at_max_rate([CalendarEntry("土豆汤", "S8")])
        self.assertEqual([], kept)
        self.assertIn(
            "卖：出售日历和游戏不一致：游戏价目表写土豆汤每月11日↑120%，程序的出售日历写8号，请回报给作者",
            self.notes,
        )

    def test_traditional_names_are_matched(self):
        trader, _ = self._trader({"馬鈴薯湯": True, "牛奶": True}, {"馬鈴薯湯": 11})
        with self._old_calendar():
            trader._keep_owned_at_max_rate([CalendarEntry("牛奶", "S7")])
        self.assertEqual(1, len(self.notes))
        self.assertIn("土豆汤每月11日", self.notes[0])

    def test_the_fixed_calendar_says_nothing(self):
        trader, _ = self._trader(
            {"土豆汤": True, "牛奶": True, "卢戈山参烤串": False},
            {"土豆汤": 11, "卢戈山参烤串": 12},
        )
        kept = trader._keep_owned_at_max_rate(
            [CalendarEntry("牛奶", "S7"), CalendarEntry("土豆汤", "S8")]
        )
        self.assertEqual(["牛奶", "土豆汤"], [entry.item for entry in kept])
        self.assertEqual([], self.notes)

    def test_goods_not_on_the_calendar_say_nothing(self):
        # 樱桃 / 风圣石 are on the game's list (每月1日) but not on the calendar.
        trader, _ = self._trader(
            {"樱桃": True, "风圣石": True, "牛奶": True}, {"樱桃": 1, "风圣石": 1}
        )
        trader._keep_owned_at_max_rate([CalendarEntry("牛奶", "S7")])
        self.assertEqual([], self.notes)

    def test_a_custom_table_is_not_checked(self):
        trader, _ = self._trader(
            {"土豆汤": True, "牛奶": True}, {"土豆汤": 11}, config={"使用程序默认价表": False}
        )
        with self._old_calendar():
            trader._keep_owned_at_max_rate([CalendarEntry("牛奶", "S7")])
        self.assertEqual([], self.notes)


try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealPriceListDatesTest(unittest.TestCase):
    """Leo's 简中 价目表 (2K, owned only): 卢戈山参烤串 每月12日."""

    def test_the_real_list_reads_the_dates(self):
        from src.tasks.map_trade.trader_price_list import PRICE_LIST_ROWS_REGION
        from tests.test_page_lookalikes import _trader, navigator_with_real_ocr

        trader = _trader(navigator_with_real_ocr())
        boxes = trader._ref_boxes(cv2.imread(str(FIXTURE)), PRICE_LIST_ROWS_REGION, "价目表内容")
        days = {trader._normal(name): day for name, day in peak_days(boxes).items()}
        self.assertEqual(12, days.get("卢戈山参烤串"))
        self.assertEqual(1, days.get("风圣石"))
        for item, day in days.items():
            if item in GAME_SALE_DAYS:
                self.assertEqual(GAME_SALE_DAYS[item], day)


if __name__ == "__main__":
    unittest.main()
