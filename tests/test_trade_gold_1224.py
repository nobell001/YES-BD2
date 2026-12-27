"""今日报表 says how much gold 跑商 made (Leo 2026-12-24 「1可以做」).

The gold count at the shop's top right is read around 买 and around 卖, so
the sales and the stock are told apart; a count that was not read is said.
"""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

from src.tasks.map_trade import trade_detail, trade_gold, trader_buy, trader_sell
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.trade_detail import TradeDetail
from src.tasks.map_trade.trade_gold import TradeGold
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_constants import BUY_GOLD_REGION

SHOP = Path(__file__).parent / "fixtures" / "map_trade" / "trade_shop"
FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)


class GoldBookTest(unittest.TestCase):
    def test_sales_and_stock_apart(self):
        book = TradeGold()
        book.about_to_buy(1_000_000)
        book.done_buying(934_567)
        book.about_to_sell(934_567)
        book.sale_went_through()
        book.about_to_sell(1_500_000)
        book.sale_went_through()
        self.assertTrue(book.needs_last_read)
        book.done_selling(2_234_567)
        self.assertEqual({"earned": 1_300_000, "spent": 65_433}, book.summary())
        self.assertEqual(1_234_567, trade_gold.net(book.summary()))

    def test_nothing_done_says_nothing(self):
        book = TradeGold()
        book.about_to_sell(500)  # the dialog was opened, nothing sold
        self.assertIsNone(book.summary())
        self.assertFalse(book.needs_last_read)

    def test_the_other_side_of_the_cooking_stands_in_for_an_unread_count(self):
        book = TradeGold()
        book.about_to_buy(1_000_000)
        book.done_buying(None)
        book.about_to_sell(900_000)
        book.sale_went_through()
        book.done_selling(950_000)
        self.assertEqual({"earned": 50_000, "spent": 100_000}, book.summary())
        book = TradeGold()
        book.about_to_buy(1_000_000)
        book.done_buying(900_000)
        book.about_to_sell(None)
        book.sale_went_through()
        book.done_selling(950_000)
        self.assertEqual({"earned": 50_000, "spent": 100_000}, book.summary())

    def test_an_unread_or_misread_count_is_told_not_guessed(self):
        cases = {
            "last one unread": (900_000, None),
            "fell": (900_000, 890_000),
            "a digit too many": (900_000, 9_000_000),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                book = TradeGold()
                book.about_to_sell(before)
                book.sale_went_through()
                book.done_selling(after)
                self.assertEqual({"earned": None}, book.summary())
                self.assertIsNone(trade_gold.net(book.summary()))

    def test_a_second_try_from_home_goes_on_with_the_same_span(self):
        book = TradeGold()
        book.about_to_sell(100_000)
        book.sale_went_through()
        book.done_selling(150_000)
        book.about_to_sell(150_000)
        book.sale_went_through()
        self.assertTrue(book.needs_last_read)
        book.done_selling(180_000)
        self.assertEqual({"earned": 80_000}, book.summary())
        # 买 not confirmed, bought after all: the first count is kept.
        book = TradeGold()
        book.about_to_buy(100_000)
        book.about_to_buy(70_000)
        book.done_buying(70_000)
        self.assertEqual({"spent": 30_000}, book.summary())

    def test_the_day_adds_its_runs_up(self):
        self.assertIsNone(trade_gold.day_net([None, None]))
        runs = [{"spent": 40_000}, None, {"earned": 100_000}]
        self.assertEqual(60_000, trade_gold.day_net(runs))
        # A part never passes for the whole day.
        self.assertIsNone(trade_gold.day_net([*runs, {"earned": None}]))


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def spend(self, seconds):
        self.now += seconds


def box(text):
    return SimpleNamespace(name=text, x=1600, y=45, width=112, height=28)


def make_trader(clock, reads):
    """``reads``: the counts the top right shows, look by look; the last stays."""
    trader = object.__new__(Trader)
    logged = []
    trader.logged = logged
    trader.task = SimpleNamespace(
        sleep=clock.spend,
        info_set=lambda *_a: None,
        log_info=logged.append,
        log_warning=lambda *_a, **_k: None,
        config={},
    )
    values = iter(reads)
    trader.looks = 0

    def ocr_boxes(_frame, name, **_kwargs):
        clock.spend(0.05)
        assert name == "出售金币"
        trader.looks += 1
        value = next(values, reads[-1])
        return [] if value is None else [box(f"{value:,}")]

    trader.vision = SimpleNamespace(capture=lambda: FRAME, ocr_boxes=ocr_boxes)
    trader.trade_detail = TradeDetail()
    return trader


class ReadingTheCountTest(unittest.TestCase):
    def moved(self, before, reads):
        clock = FakeClock()
        trader = make_trader(clock, reads)
        with patch.object(trader_sell, "monotonic", clock):
            return trader._gold_moved_from(before), clock.now

    def test_the_running_count_is_waited_out(self):
        # 2K 2026-12-04: the count ran for ~3 s, slower at the end.
        reads = [100_000, 104_000, 109_000, 109_800, 109_800, 110_000, 110_000, 110_000]
        gold, took = self.moved(100_000, reads)
        self.assertEqual(110_000, gold)
        self.assertLess(took, 4.0)

    def test_a_count_that_never_moves_or_is_never_read_ends_soon(self):
        for reads in ([100_000], [None]):
            with self.subTest(reads):
                gold, took = self.moved(100_000, reads)
                self.assertIsNone(gold)
                # Well under the 10 s stuck guard.
                self.assertLess(took, 6.0)

    def test_a_flickering_count_ends_too(self):
        gold, took = self.moved(1, [1_000 + step for step in range(500)])
        self.assertIsNone(gold)
        self.assertLess(took, 11.0)

    def test_nothing_to_compare_with_takes_no_time(self):
        self.assertEqual((None, 0.0), self.moved(None, [5]))


class BuyFlowTest(unittest.TestCase):
    def buy(self, reads, state=((10, 10), FRAME), bought=True):
        clock = FakeClock()
        trader = make_trader(clock, reads)
        trader.now_provider = lambda: __import__("datetime").datetime(2026, 12, 24, 12)
        trader.task.config = {"收藏重建周期": "永不"}
        trader.navigator = SimpleNamespace(
            enter_q_sp6_buy_flow=lambda **_k: NavigationResult(True, ScreenState.SHOP)
        )
        trader._wait_for_buy_all_favorites_state = lambda *_a: state
        trader.buy_all_favorites = lambda located=None: bought
        with patch.object(trader_sell, "monotonic", clock), patch.object(
            trader_buy, "monotonic", clock
        ):
            result = trader.run_buy()
        return trader, result

    def test_the_stock_is_what_the_count_dropped_by(self):
        reads = [100_000, 100_000, 90_000, 70_000, 65_000, 65_000, 65_000]
        trader, result = self.buy(reads)
        self.assertIs(True, result)
        self.assertEqual({"spent": 35_000}, trader.trade_detail.gold.summary())

    def test_an_unread_count_never_fails_the_buying(self):
        trader, result = self.buy([None])
        self.assertIs(True, result)
        self.assertEqual({"spent": None}, trader.trade_detail.gold.summary())

    def test_a_purchase_that_failed_is_no_stock(self):
        trader, result = self.buy([100_000], bought=False)
        self.assertIs(False, result)
        self.assertIsNone(trader.trade_detail.gold.summary())

    def test_sold_out_from_an_earlier_run_reads_nothing(self):
        trader, result = self.buy([100_000], state=(None, FRAME))
        self.assertIs(True, result)
        self.assertEqual(0, trader.looks)
        self.assertIsNone(trader.trade_detail.gold.summary())


class SellFlowTest(unittest.TestCase):
    def sell(self, reads, sells):
        clock = FakeClock()
        trader = make_trader(clock, reads)
        trader._sale_entries_override = ["x"]

        def sell_all(_entries):
            for item, before in sells:
                trader.trade_detail.gold.about_to_sell(before)
                trade_detail.note_sale(trader, item, 10)
            return True

        trader._sell_resolved_entries = sell_all
        with patch.object(trader_sell, "monotonic", clock):
            self.assertIs(True, trader.sell_max_price_items())
        return trader

    def test_first_count_to_last_count(self):
        trader = self.sell(
            [130_000, 150_000, 150_000, 150_000], [("兽肉", 100_000), ("红酒", 120_000)]
        )
        self.assertEqual({"earned": 50_000}, trader.trade_detail.summary()["gold"])
        self.assertIn("卖出收入 50,000 金币", trader.trade_detail.line())

    def test_the_rest_is_kept_after_the_last_sale(self):
        # 兽肉 down to its keep amount: the dialog is opened once more, nothing
        # is sold, and the count read then is the last one.
        trader = make_trader(FakeClock(), [150_000])
        book = trader.trade_detail.gold
        book.about_to_sell(100_000)
        trade_detail.note_sale(trader, "兽肉", 10)
        book.about_to_sell(150_000)
        trader._read_gold_after_selling()
        self.assertEqual(0, trader.looks)
        self.assertEqual({"earned": 50_000}, book.summary())

    def test_a_sale_confirmed_late_is_in_the_count_already(self):
        clock = FakeClock()
        trader = make_trader(clock, [150_000])
        book = trader.trade_detail.gold
        book.about_to_sell(100_000)  # sold, not confirmed
        book.about_to_sell(150_000)  # the retry's dialog shows fewer owned
        trade_detail.note_sale(trader, "兽肉", 10)
        with patch.object(trader_sell, "monotonic", clock):
            trader._read_gold_after_selling()
        self.assertEqual({"earned": 50_000}, book.summary())

    def test_the_last_count_unread_is_said_and_the_sale_stands(self):
        trader = self.sell([None], [("兽肉", 100_000)])
        self.assertEqual({"earned": None}, trader.trade_detail.summary()["gold"])
        self.assertTrue(any("没读到" in line for line in trader.logged))

    def test_nothing_sold_reads_nothing(self):
        trader = self.sell([100_000], [])
        self.assertEqual(0, trader.looks)
        self.assertNotIn("gold", trader.trade_detail.summary())


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealPageTest(unittest.TestCase):
    def test_the_count_on_both_clients_pages(self):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

        def ocr_boxes(image, _name, relative_roi):
            height, width = image.shape[:2]
            x0, y0, x1, y1 = relative_roi
            part = image[round(y0 * height) : round(y1 * height), round(x0 * width) : round(x1 * width)]
            left = round(x0 * width)
            return [
                SimpleNamespace(
                    name=str(item[1][0]),
                    x=left + min(point[0] for point in item[0]),
                    width=max(point[0] for point in item[0]) - min(point[0] for point in item[0]),
                )
                for item in engine.ocr(part)[0] or []
            ]

        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(info_set=lambda *_a: None)
        trader.vision = SimpleNamespace(ocr_boxes=ocr_boxes)
        for name, gold in (
            ("sell_short_list_player_1080_v0316.jpg", 8_710_926),  # 简中
            ("sell_list_merged_tw_2k_clone_s12.jpg", 301_823_803),  # 繁中
        ):
            with self.subTest(name):
                self.assertEqual(gold, trader._sale_gold(cv2.imread(str(SHOP / name))))
        # The 购买 page has no % button: its count stands further right, and
        # the 出售 area cuts it.  Two runs of 2K 2026-12-24, English; the
        # second one bought for 1,053,400 and the 出售 page then showed
        # 311,993,265, the dishes cooked in between: nothing else costs gold.
        for name, gold in (
            ("buy_page_gold_en_2k_1.png", 312_770_665),
            ("buy_page_gold_en_2k_2.png", 1_053_400 + 311_993_265),
        ):
            with self.subTest(name):
                frame = cv2.imread(str(SHOP / name))
                self.assertEqual(gold, trader._sale_gold(frame, BUY_GOLD_REGION))
                self.assertIsNone(trader._sale_gold(frame))
                for size in ((1280, 720), (2560, 1440), (3840, 2160)):
                    grown = cv2.resize(frame, size)
                    self.assertEqual(gold, trader._sale_gold(grown, BUY_GOLD_REGION), size)
                    # What is left of the cut count depends on the processor
                    # (「04」 at 720p on one, nothing on another): only never the count.
                    self.assertNotEqual(gold, trader._sale_gold(grown), size)

    def test_a_cut_count_is_unread_whatever_the_reader_makes_of_it(self):
        # Windows read 「313,046」 for the cut 313,046,665 (Build of 2026-12-25).
        def read(*boxes):
            trader = object.__new__(Trader)
            trader.task = SimpleNamespace(info_set=lambda *_a: None)
            trader.vision = SimpleNamespace(
                ocr_boxes=lambda *_a, **_k: [
                    SimpleNamespace(name=name, x=left, width=right - left) for name, left, right in boxes
                ]
            )
            return trader._sale_gold(FRAME)

        self.assertIsNone(read(("313,046", 1646, 1744)))
        self.assertEqual(8_710_926, read(("8,710,926", 1600, 1713)))
        # A sale's popup that lost its plus and reaches the edge is not the count.
        self.assertEqual(8_710_926, read(("8,710,926", 1600, 1713), ("51,480", 1700, 1745)))


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_the_line_says_what_the_number_is(self):
        from src.ui.shell.report_page import gold_line

        self.assertEqual("", gold_line(None))
        self.assertEqual(
            "净赚 1,234,567 金币（卖出 1,300,000，进货 65,433）",
            gold_line({"earned": 1_300_000, "spent": 65_433}),
        )
        self.assertEqual(
            "净花 5,000 金币（卖出 1,000，进货 6,000）", gold_line({"earned": 1_000, "spent": 6_000})
        )
        self.assertEqual("卖出 1,000 金币", gold_line({"earned": 1_000}))
        self.assertEqual("进货花了 6,000 金币", gold_line({"spent": 6_000}))
        self.assertEqual(
            "卖出 1,000 金币 · 进货花了多少金币没读到", gold_line({"earned": 1_000, "spent": None})
        )

    def test_the_day_total_shows_only_when_known(self):
        from src.tasks import run_log
        from src.ui.shell import report_page

        noon = 1_798_084_800  # 2026-12-24: Windows has no local time near 1970

        def entry(after, gold):
            finished = noon + after
            return {
                "name": "每日跑商", "state": "done", "started": finished - 60, "finished": finished,
                "duration": 60.0, "note": "", "via": "", "images": {},
                "trade": {"sold": [["兽肉", 1]], "cooked": [], **({"gold": gold} if gold else {})},
            }

        page = report_page.ReportPage()
        self.addCleanup(page.deleteLater)
        days = (
            ([entry(1_000, None)], None),
            ([entry(1_000, {"spent": 40_000}), entry(2_000, {"earned": 100_000})], "今天跑商净赚 60,000 金币"),
            ([entry(3_000, {"earned": None})], None),
        )
        for entries, shown in days:
            with self.subTest(shown), patch.object(run_log, "entries", lambda _day: entries), patch.object(
                run_log, "week_seconds", lambda: 0.0
            ), patch.object(report_page, "today_pictures", lambda _day: {}):
                page.refresh()
                self.assertEqual(shown is None, page.gold_card.isHidden())
                if shown:
                    self.assertEqual(shown, page.gold_text.full_text())


if __name__ == "__main__":
    unittest.main()
