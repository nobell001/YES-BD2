"""Player v0.5.39 2026-12-12 (2560x1440 fullscreen 125%, 简中, no clone):
每日跑商 reached 洛兹, his 对话/商店 menu opened (F1/F2 keycaps on screen),
but the account has no 席比雅, so the menu has no 天赋技能 card and no 砍价.
The tool logged 「点击商人后未打开对话/商店菜单（未识别到砍价）」 →
「商店页面未识别到砍价入口」 → home and back again; the player said nearly an
hour.  Leo: 「原因就是他沒有席比雅」「你要做的就是跟玩家說要有席比雅」.

Now his menu reads as his menu (bubbles + F1/F2 keycaps), 买 is skipped with
「要有席比雅」 (no trip home), 卖 still goes through his plain 商店.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None

from src.tasks.map_trade import navigator_trade
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_trade import NO_BARGAIN_TALENT_MESSAGE
from src.tasks.map_trade.phase_ledger import PhaseDeferred
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.vision import Vision
from src.utils.game_text import to_tool_text

FIXTURES = Path(__file__).parent / "fixtures"
# The player's game picture (2557x1437 → 1920x1080): menu, no talent cards.
NO_TALENT = FIXTURES / "square" / "square_roz_menu_no_talent_player_2k_as_1080.jpg"
# Leo's 4K menu with 席比雅's 砍价 card.
WITH_SIBIA = FIXTURES / "map_trade" / "merchant_menu_after_buy_summary.jpg"


def task_stub(**extra):
    logs = []
    task = SimpleNamespace(
        config={},
        vision_threshold_key="跑图跑商识图阈值",
        info_set=lambda *_a: None,
        log_info=lambda message, **_k: logs.append(("info", message)),
        log_warning=lambda message, **_k: logs.append(("warning", message)),
        sleep=lambda *_a: None,
        logs=logs,
    )
    for key, value in extra.items():
        setattr(task, key, value)
    return task


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

        def ocr(*, frame, threshold=0.2, **_kwargs):
            boxes = []
            for points, (text, score) in engine.ocr(frame)[0] or []:
                if score < threshold:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    SimpleNamespace(
                        name=text, x=min(xs), y=min(ys),
                        width=max(xs) - min(xs), height=max(ys) - min(ys), confidence=score,
                    )
                )
            return boxes

        task = task_stub(ocr=ocr)
        cls.navigator = Navigator(task, Vision(task))
        cls.navigator._status = lambda *_a: None
        cls.navigator._home_confirmation_signals = lambda _frame: (False,)

    def _frame(self, path):
        frame = cv2.imread(str(path))
        self.assertIsNotNone(frame, path)
        return frame

    def test_menu_without_talent_cards_is_his_menu(self):
        # Failed before: the menu needed the 天赋技能 cards (classify UNKNOWN).
        frame = self._frame(NO_TALENT)
        self.assertTrue(self.navigator._merchant_menu_in_frame(frame))
        self.assertEqual(ScreenState.MERCHANT_DIALOG, self.navigator._classify_trade_frame(frame))
        self.assertFalse(self.navigator._ocr_keywords_in_frame(frame, ("砍价",), "砍价入口")[0])
        self.assertTrue(self.navigator._merchant_keycaps_in_frame(frame))

    def test_menu_with_sibia_still_reads_with_bargain(self):
        frame = self._frame(WITH_SIBIA)
        self.assertTrue(self.navigator._merchant_menu_in_frame(frame))
        self.assertEqual(ScreenState.MERCHANT_DIALOG, self.navigator._classify_trade_frame(frame))
        self.assertTrue(self.navigator._ocr_keywords_in_frame(frame, ("砍价",), "砍价入口")[0])

    def test_player_frame_decides_no_sibia(self):
        frame = self._frame(NO_TALENT)
        navigator = self.navigator
        with mock.patch.object(navigator.vision, "capture", return_value=frame), mock.patch.object(
            navigator, "_click_merchant_interaction", return_value=True
        ) as prompt:
            navigator.menu_without_bargain = False
            self.assertFalse(navigator._confirm_merchant_menu())
        self.assertTrue(navigator.menu_without_bargain)
        prompt.assert_not_called()  # the open menu is not pressed again


class KeycapReadTest(unittest.TestCase):
    def _navigator(self, keycaps, options="对话 商店", talents=""):
        task = task_stub()
        navigator = Navigator(task, SimpleNamespace(capture=lambda: None))
        navigator._status = lambda *_a: None
        reads = {"跑商商人交互选项": options, "跑商商人天赋技能": talents, "跑商商人菜单F1F2": keycaps}

        def ocr_text(_frame, name, **_kwargs):
            return reads.get(name, "")

        navigator.vision = SimpleNamespace(ocr_text=ocr_text, simplify=lambda text: str(text))
        return navigator

    def test_ocr_variants_of_f1_f2(self):
        for text in ("F1 F2", "FI F2", "FI Fa", "Fl Fz", "F1 Fa"):
            with self.subTest(text=text):
                self.assertTrue(self._navigator(text)._merchant_menu_in_frame(None))

    def test_keycaps_alone_or_bubbles_alone_are_no_menu(self):
        self.assertFalse(self._navigator("F1 F2", options="")._merchant_menu_in_frame(None))
        self.assertFalse(self._navigator("")._merchant_menu_in_frame(None))
        self.assertFalse(self._navigator("F1")._merchant_menu_in_frame(None))
        self.assertFalse(self._navigator("F F")._merchant_menu_in_frame(None))

    def test_traditional_client_bubbles(self):
        # 繁中 client: 對話/商店 come to the tool as 对话/商店.
        options = to_tool_text("對話 商店", traditional_client=True)
        self.assertTrue(self._navigator("F1 F2", options=options)._merchant_menu_in_frame(None))

    def test_simplified_and_traditional_talent_cards_still_count(self):
        self.assertTrue(self._navigator("", talents="天赋技能 砍价 选择")._merchant_menu_in_frame(None))
        talents = to_tool_text("天賦技能 討價還價 選擇", traditional_client=True)
        self.assertTrue(self._navigator("", talents=talents)._merchant_menu_in_frame(None))


def flow_navigator(kinds):
    """``kinds``: one per look — "bargain", "plain" (menu, no 砍价) or None."""
    task = task_stub(tap_key=mock.Mock(return_value=True))
    navigator = Navigator(task, SimpleNamespace(capture=lambda: object()))
    navigator._status = lambda *_a: None
    looks = iter(kinds)
    current = {"kind": None}

    def capture():
        current["kind"] = next(looks, kinds[-1])
        return current["kind"]

    navigator.vision = SimpleNamespace(capture=capture)
    navigator._ocr_keywords_in_frame = lambda frame, words, *_a, **_k: (
        frame == "bargain" and "砍价" in words,
        "",
    )
    navigator._merchant_menu_in_frame = lambda frame: frame in ("bargain", "plain")
    navigator._click_merchant_interaction = mock.Mock(return_value=True)
    navigator._field_keycaps_shown = lambda: True
    return navigator


class ConfirmMenuTest(unittest.TestCase):
    def test_plain_menu_three_reads_means_no_sibia(self):
        navigator = flow_navigator(["plain"])
        navigator.menu_without_bargain = False
        self.assertFalse(navigator._confirm_merchant_menu())
        self.assertTrue(navigator.menu_without_bargain)
        navigator._click_merchant_interaction.assert_not_called()
        navigator.task.tap_key.assert_not_called()
        # Not the old 「未打开对话/商店菜单」 line: the menu was open.
        self.assertFalse(any("未打开" in message for _kind, message in navigator.task.logs))

    def test_bargain_after_a_misread_is_no_false_verdict(self):
        navigator = flow_navigator(["plain", "plain", "bargain"])
        navigator.menu_without_bargain = False
        self.assertTrue(navigator._confirm_merchant_menu())
        self.assertFalse(navigator.menu_without_bargain)

    def test_no_menu_keeps_the_old_reclicks_and_f(self):
        clock = iter(range(0, 1000, 2))
        navigator = flow_navigator([None])
        navigator.menu_without_bargain = False
        with mock.patch.object(navigator_trade, "monotonic", lambda: next(clock)):
            self.assertFalse(navigator._confirm_merchant_menu())
        self.assertFalse(navigator.menu_without_bargain)
        self.assertTrue(navigator._click_merchant_interaction.called)
        navigator.task.tap_key.assert_called()
        self.assertTrue(any("未打开" in message for _kind, message in navigator.task.logs))

    def test_f_key_opening_the_plain_menu_is_no_sibia(self):
        # Prompt presses missed; F opened his menu with no 砍价.
        clock = iter(range(0, 1000, 2))
        navigator = flow_navigator([None] * 6 + ["plain"])
        navigator.menu_without_bargain = False
        with mock.patch.object(navigator_trade, "monotonic", lambda: next(clock)):
            self.assertFalse(navigator._confirm_merchant_menu())
        self.assertTrue(navigator.menu_without_bargain)
        self.assertFalse(any("未打开" in message for _kind, message in navigator.task.logs))

    def test_f_in_the_square_counts_the_plain_menu(self):
        navigator = flow_navigator(["plain"])
        self.assertTrue(navigator._talk_key_reaches_roz("读不到商人名字"))


class BuyFlowTest(unittest.TestCase):
    def _navigator(self):
        navigator = flow_navigator(["plain"])
        navigator._enter_q_sp6_shop = lambda *_a, **_k: True
        navigator.classify = lambda *_a: ScreenState.SANDBOX
        navigator.close_merchant_menu = mock.Mock(return_value=True)
        navigator._click_plain_shop_option = mock.Mock(return_value=True)
        navigator._wait_for_bargain_shop_confirmation = mock.Mock(return_value=True)
        navigator.bargain_in_menu = mock.Mock()
        return navigator

    def test_buy_says_get_sibia_and_closes_his_menu(self):
        navigator = self._navigator()
        result = navigator.enter_q_sp6_buy_flow(refuse_paid=True)
        self.assertFalse(result.success)
        self.assertEqual(NO_BARGAIN_TALENT_MESSAGE, result.message)
        self.assertIn("席比雅", result.message)
        navigator.close_merchant_menu.assert_called_once()
        navigator.bargain_in_menu.assert_not_called()

    def test_sell_goes_through_his_plain_shop(self):
        navigator = self._navigator()
        result = navigator.enter_q_sp6_buy_flow(bargain=False)
        self.assertTrue(result.success)
        self.assertEqual(ScreenState.SHOP, result.state)
        navigator._click_plain_shop_option.assert_called_once()
        navigator.close_merchant_menu.assert_not_called()

    def test_run_buy_skips_without_going_home(self):
        trader = Trader.__new__(Trader)
        trader.task = task_stub()
        trader.navigator = SimpleNamespace(
            enter_q_sp6_buy_flow=lambda **_k: NavigationResult(
                False, ScreenState.SANDBOX, NO_BARGAIN_TALENT_MESSAGE
            )
        )
        trader._status = lambda *_a: None
        trader._current_market_time = lambda: __import__("datetime").datetime(2026, 12, 12, 9, 0)
        result = trader.run_buy()
        self.assertIsInstance(result, PhaseDeferred)
        self.assertTrue(result.skipped)
        self.assertIn("席比雅", result.message)


if __name__ == "__main__":
    unittest.main()
