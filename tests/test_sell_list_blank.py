"""跑商出售：点进卡带后出售清单一片空白（游戏没载入）。

2K 繁中分身 2026-12-21 11:00 和 12:01（重现）：价目表勾「仅显示已拥有的道具」
读完关掉后，点进 剧情游戏卡12 / 角色游戏卡2，右边清单一个字都没有，拖也拖
不动（变化=0.0），豆子、香草牛排、小麦 被当成「清单里没有」跳过，当天也记成
已卖。切到别的卡带再切回来，清单就出现了。

The check is "the page read, but not one word right of the cartridges"; no
new game words, so the 繁中 frames here and a 简中 list behave the same (the
简中 list fixture below must not read as blank).
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.map_trade.calendar import CalendarEntry
from src.tasks.map_trade.phase_ledger import PhaseDeferred
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_sell import SALE_LIST_BLANK_REASON

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).resolve().parent / "fixtures/map_trade/trade_shop"
BLANK = FIXTURES / "sell_list_blank_tw_2k_clone_r2.jpg"
MERGED_TW = FIXTURES / "sell_list_merged_tw_2k_clone_s12.jpg"
SHORT_CN = FIXTURES / "sell_short_list_player_1080_v0316.jpg"


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealBlankListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_page_lookalikes import _trader, navigator_with_real_ocr

        cls.trader = _trader(navigator_with_real_ocr())
        cls.trader.task.info_set = lambda *_args: None
        cls.trader._status = lambda *_args: None

    def _locate(self, path, item):
        frame = cv2.imread(str(path))
        self.assertIsNotNone(frame, path)
        return self.trader._locate_sale_items(CalendarEntry(item, "R2:火晶片"), frame)

    def test_the_blank_list_reads_as_blank(self):
        found = self._locate(BLANK, "小麦")

        self.assertEqual([], found)
        self.assertTrue(self.trader._last_sale_list_blank)
        self.assertEqual(SALE_LIST_BLANK_REASON, self.trader._last_sale_reason)
        # The keeper's line names 小麦 above the list: still not the item.
        self.assertFalse(self.trader._last_sale_name_seen)

    def test_the_merged_tw_list_is_not_blank(self):
        self._locate(MERGED_TW, "胡萝卜")  # not on this page

        self.assertFalse(self.trader._last_sale_list_blank)

    def test_a_short_cn_list_is_not_blank(self):
        self._locate(SHORT_CN, "葡萄")  # not on this page

        self.assertFalse(self.trader._last_sale_list_blank)


def _seller(blank_reads: int):
    """A seller whose list reads blank ``blank_reads`` times, then shows the item."""

    trader = object.__new__(Trader)
    logs, warnings, drags, reopens = [], [], [], []
    trader.task = SimpleNamespace(
        config={},
        sleep=lambda *_args: None,
        log_info=logs.append,
        log_warning=lambda message, **_kw: warnings.append(message),
        info_set=lambda *_args: None,
    )
    trader._status = lambda *_args: None
    frame = np.zeros((1080, 1920, 3), np.uint8)
    candidate = SimpleNamespace(center=(620, 182))
    reads = {"left": blank_reads}

    def wait(_entry, **_kwargs):
        if reads["left"] > 0:
            reads["left"] -= 1
            trader._last_sale_name_seen = False
            trader._last_sale_ocr_output = True
            trader._last_sale_list_blank = True
            trader._last_sale_unavailable = True
            trader._last_sale_reason = SALE_LIST_BLANK_REASON
            return None
        trader._last_sale_name_seen = True
        trader._last_sale_list_blank = False
        return [candidate], frame

    trader._wait_sale_item_candidates = wait
    trader._drag_sale_list = lambda direction: drags.append(direction) or 0.0
    trader._start_sale_search = lambda _entry: -1
    trader._candidate_unmoved = lambda _candidate, _frame: True

    def sell_one(_entry, _candidate, _frame, *, previous_owned):
        trader._last_sale_cleared = True
        return 5, True

    trader._sell_one_candidate = sell_one
    trader._sale_cartridge_reopened = False
    trader._sale_cartridge_blank_retried = False

    def reopen(entry):
        reopens.append(entry.item)
        return Trader._reopen_sale_cartridge(trader, entry)

    trader._reopen_sale_cartridge = reopen
    # The re-open itself (switch away and back) always works here.
    trader.vision = SimpleNamespace(capture=lambda: frame)
    trader._confirmed_shop_cartridge_detections = lambda _frame: {
        "R2": SimpleNamespace(best=SimpleNamespace(result=SimpleNamespace(center=(300, 134)))),
        "R3": SimpleNamespace(best=SimpleNamespace(result=SimpleNamespace(center=(300, 230)))),
    }
    trader._select_purchase_cartridge = lambda _shop: True
    return trader, logs, drags, reopens


class BlankListSellTest(unittest.TestCase):
    def test_a_blank_list_is_not_dragged_and_the_cartridge_is_reopened(self):
        trader, logs, drags, reopens = _seller(blank_reads=1)

        self.assertTrue(trader._sell_selected_entry(CalendarEntry("小麦", "R2:火晶片")))
        self.assertEqual([], drags)
        self.assertEqual(["小麦"], reopens)
        self.assertTrue(any("一片空白" in line for line in logs))

    def test_a_list_still_blank_after_one_reopen_gets_a_second(self):
        trader, _logs, drags, reopens = _seller(blank_reads=2)

        self.assertTrue(trader._sell_selected_entry(CalendarEntry("小麦", "R2:火晶片")))
        self.assertEqual([], drags)
        self.assertEqual(["小麦", "小麦"], reopens)

    def test_a_list_that_stays_blank_is_skipped_with_why(self):
        trader, _logs, drags, reopens = _seller(blank_reads=9)

        self.assertFalse(trader._sell_selected_entry(CalendarEntry("小麦", "R2:火晶片")))
        self.assertEqual([], drags)
        self.assertEqual(3, len(reopens))  # the third answers no
        self.assertTrue(trader._last_sale_unavailable)
        self.assertIn(SALE_LIST_BLANK_REASON, trader._last_sale_reason)

    def test_the_list_is_never_pulled_to_the_top_before_a_look(self):
        # 2K 繁中 clone 2026-12-21 (probe, 2 runs, 11 cartridge opens): the
        # list was there after every click; the pull to the top emptied it.
        trader, _logs, drags, reopens = _seller(blank_reads=1)
        pulls = []
        trader._start_sale_search = lambda entry: Trader._start_sale_search(trader, entry)
        trader._scroll_sale_list_to_top = lambda: pulls.append("top")

        self.assertTrue(trader._sell_selected_entry(CalendarEntry("小麦", "R2:火晶片")))
        self.assertEqual([], pulls)  # a blank list is re-opened, not pulled
        self.assertEqual([], drags)
        self.assertEqual(["小麦"], reopens)

    def test_blank_lists_leave_the_day_unsold_for_the_next_run(self):
        seller = object.__new__(Trader)
        seller.task = SimpleNamespace(
            config={},
            log_info=lambda *_args: None,
            log_warning=lambda *_args, **_kw: None,
            info_set=lambda *_args: None,
        )
        seller._status = lambda *_args: None
        seller.select_shop_tab = lambda _shop: True
        seller._sale_date_changed = lambda: False
        seller._sale_day_key = lambda: ""

        def sell(_entry):
            seller._last_sale_unavailable = True
            seller._last_sale_reason = SALE_LIST_BLANK_REASON + "（已切别的卡带再切回来重找过）"
            return False

        seller._sell_selected_entry = sell
        result = seller._sell_resolved_entries([CalendarEntry("小麦", "R2:火晶片")])

        self.assertIsInstance(result, PhaseDeferred)


if __name__ == "__main__":
    unittest.main()
