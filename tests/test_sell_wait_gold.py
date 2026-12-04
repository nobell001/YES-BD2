"""跑商 selling waited ~10 s per card and before leaving (Leo's own 2K run
2026-12-04 08:38-08:40, v0.5.4).

His log: every sale was confirmed ~8 s after 出售 (番茄 8.1 s, 大麦 7.8 s and
8.3 s), because each poll read the whole page (~2.7 s at 2560x1440) and two
equal reads were needed.  The gold count at the top right had already
risen in the first of them (219,483,995 -> 219,579,631).  After the last
sale, going home ran the auto-move check and the full classify twice
(~4 s each) before the shop's back was pressed: 12 s.

Now the gold count, a small area read in hundredths of a second, confirms
the sale; and on the shop page the way home looks only at the shop's tab
words and the merchant menu.
"""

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

from src.tasks.map_trade import trader_sell
from src.tasks.map_trade.models import CalendarEntry, NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_constants import SALE_GOLD_REGION
from src.utils import game_text

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade" / "trade_shop"
_ENGINE = None


class FakeClock:
    """Each read costs what it cost on Leo's 2K PC."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def spend(self, seconds):
        self.now += seconds


def box(text):
    return SimpleNamespace(name=text, x=1600, y=45, width=112, height=28)


# The two 大麦 cards (2K (824,1043) and (1268,1043), here at 1080) in place.
IN_PLACE = [
    SimpleNamespace(name="大麦", x=618, y=782, width=44, height=23),
    SimpleNamespace(name="大麦", x=951, y=782, width=44, height=23),
]
# The first card sold out: the second moved into its place.
MOVED = [SimpleNamespace(name="大麦", x=618, y=782, width=44, height=23)]


def _trader(clock, gold_reads, calls, page_boxes=IN_PLACE):
    """A trader on the sell page right after 出售, timed like the 2K run."""

    trader = object.__new__(Trader)
    trader.task = SimpleNamespace(
        sleep=clock.spend,
        info_set=lambda *_args: None,
        log_info=lambda *_args, **_kwargs: None,
        log_warning=lambda *_args, **_kwargs: None,
    )
    gold_iter = iter(gold_reads)
    last_gold = [gold_reads[-1] if gold_reads else None]
    dialog_reads = iter(["大麦 拥有92,524个 可购买10789个 出售"])

    def ocr_boxes(_frame, name, **_kwargs):
        calls.append(name)
        if name == "出售金币":
            clock.spend(0.05)
            value = next(gold_iter, last_gold[0])
            return [] if value is None else [box(value)]
        clock.spend(2.7)  # the whole sell page at 2560x1440
        return list(page_boxes)

    def ocr_text(_frame, name, **_kwargs):
        calls.append(name)
        text = next(dialog_reads, "蜂蜜黄油杏仁 食物 2200 760 ↓96% 香草牛排")
        clock.spend(0.35 if "拥有" in text else 1.35)
        return text

    trader.vision = SimpleNamespace(
        capture=lambda: np.zeros((1080, 1920, 3), dtype=np.uint8),
        ocr_text=ocr_text,
        simplify=lambda value: value,
        ocr_boxes=ocr_boxes,
    )
    return trader


class GoldConfirmsTheSaleTest(unittest.TestCase):
    def wait(self, trader, clock, **kwargs):
        with patch.object(trader_sell, "monotonic", clock):
            return trader._wait_sale_completion(
                CalendarEntry("大麦", "S18:救赎"),
                np.zeros((1080, 1920, 3), dtype=np.uint8),
                (("大麦", 618, 782, 44, 23), ("大麦", 951, 782, 44, 23)),
                before_toast_id=5,  # read off the cached list frame in a sale
                owned=92524,
                selected=10789,
                **kwargs,
            )

    def test_the_risen_gold_confirms_within_two_seconds(self):
        # 2K 2026-12-04 08:39:19: gold 219,483,995 before 出售; the dialog
        # still read once (0.35 s), then the count climbed.
        clock, calls = FakeClock(), []
        trader = _trader(clock, ["219,483,995", "219,579,631", "219,624,252"], calls)
        self.assertTrue(self.wait(trader, clock, before_gold=219483995))
        self.assertLess(clock.now, 2.0)
        self.assertNotIn("出售商品列表", calls)  # no whole-page read at all
        self.assertTrue(trader._sale_dialog_closed_after_press)

    def test_without_the_gold_it_took_eight_seconds(self):
        # The old way, as in the log: page reads only (the list reflowed).
        clock, calls = FakeClock(), []
        trader = _trader(clock, [], calls, page_boxes=MOVED)
        self.assertTrue(self.wait(trader, clock))
        self.assertGreater(clock.now, 6.0)

    def test_gold_unread_falls_back_to_the_page(self):
        clock, calls = FakeClock(), []
        trader = _trader(clock, [None], calls, page_boxes=MOVED)
        self.assertTrue(self.wait(trader, clock, before_gold=219483995))
        self.assertIn("出售商品列表", calls)

    def test_unchanged_gold_is_no_sale(self):
        clock, calls = FakeClock(), []
        trader = _trader(clock, ["219,483,995"], calls)
        self.assertFalse(self.wait(trader, clock, before_gold=219483995, timeout=8.0))

    def test_one_risen_read_alone_is_not_enough(self):
        # Up once, then back to the old count: a misread, no sale.
        clock, calls = FakeClock(), []
        trader = _trader(clock, ["219,579,631", "219,483,995"], calls)
        self.assertFalse(self.wait(trader, clock, before_gold=219483995, timeout=8.0))

    def test_misreads_never_count(self):
        before = 219483995
        self.assertTrue(Trader._gold_shows_sale(before, 219579631, None))
        self.assertTrue(Trader._gold_shows_sale(before, 219624252, 219579631))
        self.assertFalse(Trader._gold_shows_sale(before, before, None))
        self.assertFalse(Trader._gold_shows_sale(before, 219000000, None))
        self.assertFalse(Trader._gold_shows_sale(before, None, None))
        self.assertFalse(Trader._gold_shows_sale(before, 2194839950, None))  # a digit too many
        self.assertFalse(Trader._gold_shows_sale(before, 219579631, 219624252))  # went down


class GoldReadTest(unittest.TestCase):
    def read(self, *texts):
        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(info_set=lambda *_args: None)
        trader.vision = SimpleNamespace(ocr_boxes=lambda *_a, **_k: [box(t) for t in texts])
        return trader._sale_gold(np.zeros((1080, 1920, 3), dtype=np.uint8))

    def test_the_count_not_the_popup(self):
        self.assertEqual(219579631, self.read("+140,257", "219,579,631"))
        self.assertEqual(219579631, self.read("140,257", "219,579,631"))  # plus lost
        self.assertEqual(8710926, self.read("8,710,926", "普通"))

    def test_broken_groups_are_not_a_count(self):
        self.assertIsNone(self.read("219,57963"))
        self.assertIsNone(self.read("普通"))
        self.assertIsNone(self.read())

    def test_traditional_client_reads_the_same(self):
        # Digits only: 繁中 shows the count the same way.
        self.assertEqual(8710926, self.read("8,710,926", "普通"))


class GoldBeforeThePressTest(unittest.TestCase):
    """The last sale's count-up must not pass for the next sale."""

    def settled(self, reads):
        clock = FakeClock()
        values = iter(reads)
        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(info_set=lambda *_args: None, sleep=clock.spend)

        def ocr_boxes(*_args, **_kwargs):
            clock.spend(0.05)
            value = next(values, reads[-1])
            return [] if value is None else [box(value)]

        trader.vision = SimpleNamespace(
            capture=lambda: np.zeros((1080, 1920, 3), dtype=np.uint8),
            ocr_boxes=ocr_boxes,
        )
        with patch.object(trader_sell, "monotonic", clock):
            return trader._settled_gold(np.zeros((1080, 1920, 3), dtype=np.uint8))

    def test_a_still_count_is_taken(self):
        self.assertEqual(219624252, self.settled(["219,624,252", "219,624,252"]))

    def test_a_climbing_count_is_waited_out(self):
        # 2K 2026-12-04: 大麦's first group was still counting up.
        reads = ["219,579,631", "219,600,000", "219,624,252", "219,624,252"]
        self.assertEqual(219624252, self.settled(reads))

    def test_never_still_or_unread_leaves_it_to_the_page(self):
        climbing = [f"{219_000_000 + step * 1000:,}" for step in range(200)]
        self.assertIsNone(self.settled(climbing))
        self.assertIsNone(self.settled([None]))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class GoldOnTheRealPageTest(unittest.TestCase):
    def test_player_sell_page_gold_reads_in_its_area(self):
        global _ENGINE
        if _ENGINE is None:
            _ENGINE = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
        frame = cv2.imread(str(FIXTURES / "sell_short_list_player_1080_v0316.jpg"))

        def ocr_boxes(image, _name, relative_roi):
            height, width = image.shape[:2]
            x0, y0, x1, y1 = relative_roi
            crop = image[round(y0 * height) : round(y1 * height), round(x0 * width) : round(x1 * width)]
            found = _ENGINE.ocr(crop)[0] or []
            return [SimpleNamespace(name=game_text.to_tool_text(str(item[1][0]), True)) for item in found]

        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(info_set=lambda *_args: None)
        trader.vision = SimpleNamespace(ocr_boxes=ocr_boxes)
        self.assertEqual(8710926, trader._sale_gold(frame))
        # The 「普通」 line under the count stays outside the area.
        self.assertLess(SALE_GOLD_REGION[3] * 1080, 85.5)


class LeaveShopAtOnceTest(unittest.TestCase):
    def navigator(self, shop, merchant=False):
        calls = []
        task = SimpleNamespace(config={}, operate_click=lambda *_a, **_k: calls.append("click"))
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        navigator = Navigator(task, SimpleNamespace(capture=lambda: frame))
        navigator._discount_close_dialog_shown = lambda: False
        navigator._shop_page_in_frame = lambda _frame: calls.append("shop?") or shop
        navigator._merchant_menu_in_frame = lambda _frame: calls.append("merchant?") or merchant
        navigator._cancel_auto_move_dialog = lambda *_a: calls.append("auto-move") or False
        navigator.classify = lambda *_a: calls.append("classify") or ScreenState.HOME
        navigator._merchant_menu_shown = lambda: calls.append("classify_trade") or False
        navigator._return_home_from_discount_shop = lambda: calls.append("close shop") or (
            NavigationResult(True, ScreenState.HOME)
        )
        return navigator, calls

    def test_the_shop_is_left_without_the_full_classify(self):
        navigator, calls = self.navigator(shop=True)
        self.assertTrue(navigator._return_home_pass().success)
        self.assertEqual(["shop?", "merchant?", "close shop"], calls)

    def test_the_merchant_menu_still_closes_its_own_way(self):
        navigator, calls = self.navigator(shop=True, merchant=True)
        navigator._click_shop_close_control = lambda **_k: calls.append("menu back")
        navigator.wait_state = lambda *_a: ScreenState.HOME
        self.assertTrue(navigator._return_home_pass().success)
        self.assertEqual(["shop?", "merchant?", "menu back"], calls)

    def test_any_other_screen_takes_the_full_classify(self):
        navigator, calls = self.navigator(shop=False)
        self.assertTrue(navigator._return_home_pass().success)
        self.assertEqual(["shop?", "auto-move", "classify"], calls)


if __name__ == "__main__":
    unittest.main()
