import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.BargainLoopTask import (
    FULL_SKILL_MESSAGE,
    BargainLoopTask,
    loop_count,
)
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    BARGAIN_CONFIRM_POINT,
    BARGAIN_POINT,
    DISCOUNT_SHOP_CLOSE_POINT,
)
from src.utils.image_utils import relative_roi_frame
from src.tasks.map_trade.navigator_trade import (
    BARGAIN_LEGEND_MESSAGE,
    BARGAIN_PAID_MESSAGE,
    BARGAIN_UPGRADE_MESSAGE,
)

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade"


MENU = NavigationResult(True, ScreenState.MERCHANT_DIALOG, "已回到商人菜单")


class FakeNavigator:
    def __init__(self, enters, closes=None, backs=None, shop_up=False):
        # One result per bargain, whether from the field or from the menu.
        self.enters = list(enters)
        self.closes = list(closes or [])
        # back_to_bargain_menu answers (True = on his menu), default True.
        self.backs = list(backs or [])
        self.shop_up = shop_up
        self.calls = []

    def back_to_bargain_menu(self):
        self.calls.append(("back", {}))
        return self.backs.pop(0) if self.backs else True

    def classify_trade(self):
        return ScreenState.SHOP if self.shop_up else ScreenState.MERCHANT_DIALOG

    def enter_q_sp6_buy_flow(self, **kwargs):
        self.calls.append(("enter", kwargs))
        return self.enters.pop(0)

    def bargain_in_menu(self, **kwargs):
        self.calls.append(("bargain", kwargs))
        return self.enters.pop(0)

    def close_discount_shop_to_menu(self):
        self.calls.append(("close", {}))
        if self.closes:
            return self.closes.pop(0)
        return MENU


def _task():
    task = object.__new__(BargainLoopTask)
    task.info = {}
    task.problems = []
    task.warnings = []
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task._note_phase_problem = lambda how, note: task.problems.append((how, note))
    task.diagnostics = []
    task._save_diagnostic = lambda name: task.diagnostics.append(name)
    task.log_warning = lambda message, **_kw: task.warnings.append(message)
    task.log_info = lambda *_a, **_kw: None
    return task


SHOP = NavigationResult(True, ScreenState.SHOP, "已通过OCR确认商店页面")


class BargainLoopTest(unittest.TestCase):
    def test_runs_the_set_number_of_rounds_and_never_buys(self):
        task = _task()
        navigator = FakeNavigator([SHOP] * 3)

        ok, message = task._loop(navigator, 3)

        self.assertTrue(ok, message)
        self.assertEqual(3, task._done)
        # Leo 2026-10-11: talk to the merchant once, then stay in his menu.
        self.assertEqual(
            ["enter", "close", "bargain", "close", "bargain", "close"],
            [name for name, _ in navigator.calls],
        )
        for name, kwargs in navigator.calls:
            if name == "enter":
                self.assertEqual(
                    {"bargain": True, "refuse_paid": True, "stop_at_legend": False}, kwargs
                )
            if name == "bargain":
                self.assertEqual({"refuse_paid": True, "stop_at_legend": False}, kwargs)
        self.assertEqual("3/3", task.info["已砍价次数"])

    def test_menu_not_read_after_closing_finds_the_merchant_again(self):
        task = _task()
        lost = NavigationResult(False, ScreenState.SANDBOX, "关闭折扣商店后没看到商人菜单（砍价）")
        navigator = FakeNavigator([SHOP] * 3, closes=[MENU, lost, MENU], backs=[False])

        ok, message = task._loop(navigator, 3)

        self.assertTrue(ok, message)
        self.assertEqual(3, task._done)
        # His menu is looked for first (a slow menu is not left); not read →
        # find him again.
        self.assertEqual(
            ["enter", "close", "bargain", "close", "back", "enter", "close"],
            [name for name, _ in navigator.calls],
        )

    def test_never_asks_to_stop_at_legend(self):
        # Leo 2026-12-05 「不用升星 也不用停止 因為現在會存經驗 就是把指定的
        # 目標次數跑完就對了」: every round, from the field or the menu.
        task = _task()
        navigator = FakeNavigator([SHOP] * 3)

        ok, message = task._loop(navigator, 3)

        self.assertTrue(ok, message)
        self.assertEqual(3, task._done)
        self.assertEqual(
            [False] * 3,
            [kwargs["stop_at_legend"] for name, kwargs in navigator.calls if name != "close"],
        )

    def test_star_up_prompt_is_redone_not_a_stop(self):
        # The game keeps the experience now; a stray 可以强化砍价了 is one miss.
        task = _task()
        upgrade = NavigationResult(False, ScreenState.SANDBOX, BARGAIN_UPGRADE_MESSAGE)
        navigator = FakeNavigator([SHOP, upgrade, SHOP, SHOP, SHOP])

        ok, message = task._loop(navigator, 4)

        self.assertTrue(ok, message)
        self.assertEqual(4, task._done)
        self.assertEqual([], task.problems)

    def test_star_up_prompt_twice_says_so(self):
        task = _task()
        upgrade = NavigationResult(False, ScreenState.SANDBOX, BARGAIN_UPGRADE_MESSAGE)
        navigator = FakeNavigator([SHOP, upgrade, upgrade])

        ok, message = task._loop(navigator, 4)

        self.assertFalse(ok)
        self.assertIn(FULL_SKILL_MESSAGE, message)
        self.assertEqual(1, task._done)

    def test_one_missed_round_is_redone_and_the_count_is_finished(self):
        # Player 2026-12-05 「经常次数没完成就断了」: one unread screen used to
        # end the whole loop.  The round is redone from the merchant menu.
        task = _task()
        missed = NavigationResult(False, ScreenState.SANDBOX, "未识别到砍价技能折扣说明")
        navigator = FakeNavigator([SHOP, missed, SHOP, SHOP])

        ok, message = task._loop(navigator, 3)

        self.assertTrue(ok, message)
        self.assertEqual(3, task._done)
        self.assertEqual("3/3", task.info["已砍价次数"])
        self.assertEqual(
            ["enter", "close", "bargain", "back", "bargain", "close", "bargain", "close"],
            [name for name, _ in navigator.calls],
        )
        self.assertEqual([], task.problems)
        # The miss keeps its frame for the 问题摘要 even though the run goes on.
        self.assertEqual(["bargain_loop_round_redo"], task.diagnostics)

    def test_redo_off_the_menu_finds_the_merchant_again(self):
        task = _task()
        missed = NavigationResult(False, ScreenState.SANDBOX, "砍价确认后未通过OCR确认商店页面")
        navigator = FakeNavigator([SHOP, missed, SHOP], backs=[False])

        ok, message = task._loop(navigator, 2)

        self.assertTrue(ok, message)
        self.assertEqual(2, task._done)
        self.assertEqual(
            ["enter", "close", "bargain", "back", "enter", "close"],
            [name for name, _ in navigator.calls],
        )

    def test_shop_page_not_seen_is_redone_too(self):
        task = _task()
        odd = NavigationResult(True, ScreenState.UNKNOWN, "")
        navigator = FakeNavigator([odd, SHOP])

        ok, message = task._loop(navigator, 1)

        self.assertTrue(ok, message)
        self.assertEqual(1, task._done)

    def test_the_same_round_failing_twice_stops_and_says_why(self):
        task = _task()
        failed = NavigationResult(False, ScreenState.SANDBOX, "未识别到砍价技能折扣说明")
        navigator = FakeNavigator([SHOP, failed, failed])

        ok, message = task._loop(navigator, 4)

        self.assertFalse(ok)
        self.assertIn("第 2 次", message)
        self.assertIn("未识别到砍价技能折扣说明", message)
        self.assertIn("已重做 1 次", message)
        self.assertEqual(1, task._done)
        self.assertEqual([("fail", message)], task.problems)

    def test_redo_budget_is_per_round(self):
        # A miss in round 2 and another in round 4 both get their redo.
        task = _task()
        missed = NavigationResult(False, ScreenState.SANDBOX, "未识别到砍价技能折扣说明")
        navigator = FakeNavigator([SHOP, missed, SHOP, SHOP, missed, SHOP])

        ok, message = task._loop(navigator, 4)

        self.assertTrue(ok, message)
        self.assertEqual(4, task._done)

    def test_paid_popup_is_never_redone(self):
        task = _task()
        paid = NavigationResult(False, ScreenState.UNKNOWN, BARGAIN_PAID_MESSAGE)
        navigator = FakeNavigator([paid, SHOP])

        ok, message = task._loop(navigator, 3)

        self.assertFalse(ok)
        self.assertIn(BARGAIN_PAID_MESSAGE, message)
        self.assertEqual(0, task._done)
        self.assertEqual(["enter"], [name for name, _ in navigator.calls])

    def test_shop_not_closed_is_closed_again_before_the_next_round(self):
        task = _task()
        stuck = NavigationResult(False, ScreenState.SHOP, "点击返回后未识别到折扣商店关闭确认")
        navigator = FakeNavigator([SHOP, SHOP], closes=[stuck])

        ok, message = task._loop(navigator, 2)

        self.assertTrue(ok, message)
        self.assertEqual(2, task._done)
        self.assertEqual(
            ["enter", "close", "back", "bargain", "close"], [name for name, _ in navigator.calls]
        )

    def test_shop_that_stays_up_stops_after_counting_the_bargain(self):
        task = _task()
        stuck = NavigationResult(False, ScreenState.SHOP, "点击返回后未识别到折扣商店关闭确认")
        navigator = FakeNavigator([SHOP, SHOP], closes=[stuck], backs=[False], shop_up=True)

        ok, message = task._loop(navigator, 2)

        self.assertFalse(ok)
        self.assertIn("关闭商店", message)
        self.assertEqual(1, task._done)
        self.assertEqual(["enter", "close", "back"], [name for name, _ in navigator.calls])

    def test_started_in_the_merchant_menu_bargains_right_there(self):
        task = _task()
        task._start_spot = "menu"
        navigator = FakeNavigator([SHOP] * 2)

        ok, message = task._loop(navigator, 2)

        self.assertTrue(ok, message)
        self.assertEqual(
            ["bargain", "close", "bargain", "close"], [name for name, _ in navigator.calls]
        )

    def test_standing_at_the_merchant_skips_going_home(self):
        from unittest import mock

        from src.tasks.BaseBD2Task import BaseBD2Task

        for spot, home_calls in (("menu", 0), ("prompt", 0), ("", 1)):
            task = _task()
            task._merchant_spot = lambda spot=spot: spot
            with mock.patch.object(BaseBD2Task, "_go_home_before_run") as home:
                task._go_home_before_run()
            self.assertEqual(home_calls, home.call_count, spot)
            self.assertEqual(spot, task._start_spot)

    def test_loop_count_is_clamped(self):
        self.assertEqual(1, loop_count(0))
        self.assertEqual(1, loop_count(-5))
        self.assertEqual(200, loop_count(5000))
        self.assertEqual(200, loop_count(200))
        self.assertEqual(10, loop_count("abc"))
        self.assertEqual(7, loop_count("7"))

    def test_task_starts_from_home_and_recovers_home(self):
        self.assertTrue(BargainLoopTask.start_from_home)
        self.assertTrue(BargainLoopTask.recover_home_on_failure)
        self.assertTrue(getattr(BargainLoopTask.run, "_bd2_home_guard", False))


class BargainPaidGuardTest(unittest.TestCase):
    def _navigator(self, popup_text):
        clicks = []
        task = SimpleNamespace(
            config={},
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            sleep=lambda _s: None,
            log_warning=lambda *_a, **_k: None,
        )
        navigator = Navigator(task, SimpleNamespace(simplify=lambda text: text))
        navigator._enter_q_sp6_shop = lambda timeout, *, log_timeout: True
        navigator._confirm_merchant_menu = lambda: True
        navigator.classify = lambda: ScreenState.SANDBOX

        def tip(_tip):
            navigator.bargain_popup_text = popup_text
            return "tip"

        navigator._wait_for_bargain_tip = tip
        navigator._wait_for_bargain_shop_confirmation = lambda: True
        navigator._bargain_card_is_legend = lambda: False
        navigator._bargain_card_settled = lambda: True
        return navigator, clicks

    def test_live_popup_text_is_pressed(self):
        # Words read on Leo's 4K frame (2026-10-11): the cost is an icon + 10.
        navigator, clicks = self._navigator(
            "与无聊收集狂大叔砍价 砍价成功率100% 使用砍价技能后，可享受商店折扣价。"
            "使用时享受60%的折扣 取消 砍价 10"
        )

        result = navigator.enter_q_sp6_buy_flow(bargain=True, refuse_paid=True)

        self.assertTrue(result.success)
        self.assertEqual([BARGAIN_POINT, BARGAIN_CONFIRM_POINT], clicks)

    def test_popup_naming_diamonds_is_never_confirmed(self):
        navigator, clicks = self._navigator("使用砍价技能后可享受商店折扣价 砍价 钻石 10")

        result = navigator.enter_q_sp6_buy_flow(bargain=True, refuse_paid=True)

        self.assertFalse(result.success)
        self.assertEqual(BARGAIN_PAID_MESSAGE, result.message)
        self.assertNotIn(BARGAIN_CONFIRM_POINT, clicks)


    def test_legend_card_is_never_pressed(self):
        navigator, clicks = self._navigator("使用砍价技能后可享受商店折扣价")
        navigator._bargain_card_is_legend = lambda: True

        result = navigator.enter_q_sp6_buy_flow(
            bargain=True, refuse_paid=True, stop_at_legend=True
        )

        self.assertFalse(result.success)
        self.assertEqual(BARGAIN_LEGEND_MESSAGE, result.message)
        self.assertEqual([], clicks)


class CloseDiscountShopToMenuTest(unittest.TestCase):
    def _navigator(self, *, dialog, menu_reads):
        clicks = []
        task = SimpleNamespace(
            config={},
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            sleep=lambda _s: None,
        )
        navigator = Navigator(task, SimpleNamespace(capture=lambda: FRAME_1080))
        navigator._close_sale_dialog_before_return = lambda: True
        navigator._click_shop_close_control = lambda after_sleep=0.0: clicks.append("close")
        navigator._wait_for_ocr_keywords = lambda *_a, **_k: dialog
        reads = list(menu_reads)
        navigator._ocr_keywords_in_frame = lambda *_a, **_k: (reads.pop(0) if reads else False, "")
        navigator.classify = lambda: ScreenState.SANDBOX
        return navigator, clicks

    def test_closes_only_the_shop_and_stays_in_the_menu(self):
        navigator, clicks = self._navigator(dialog=True, menu_reads=[False, True])

        result = navigator.close_discount_shop_to_menu()

        self.assertTrue(result.success)
        self.assertEqual(ScreenState.MERCHANT_DIALOG, result.state)
        # One close press and the 是否关闭折扣商店 confirm; the menu is not closed.
        self.assertEqual(["close", DISCOUNT_SHOP_CLOSE_POINT], clicks)

    def test_menu_never_read_says_why(self):
        navigator, clicks = self._navigator(dialog=True, menu_reads=[])

        result = navigator.close_discount_shop_to_menu()

        self.assertFalse(result.success)
        self.assertIn("商人菜单", result.message)
        self.assertEqual(["close", DISCOUNT_SHOP_CLOSE_POINT], clicks)


def _box(name, x, y, width=40, height=22):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


def _legend_navigator(boxes):
    navigator = Navigator(SimpleNamespace(config={}, sleep=lambda _s: None), SimpleNamespace())
    navigator.vision = SimpleNamespace(
        ocr_boxes=lambda *_a, **_k: list(boxes), simplify=lambda text: text
    )
    return navigator


FRAME_1080 = np.zeros((1080, 1920, 3), dtype=np.uint8)


class BargainLegendReadTest(unittest.TestCase):
    def test_legend_under_the_bargain_card(self):
        navigator = _legend_navigator(
            [_box("砍价", 165, 916), _box("传说", 168, 986), _box("高手", 292, 976)]
        )
        self.assertTrue(navigator._legend_under_bargain_card(FRAME_1080))

    def test_legend_under_another_card_does_not_count(self):
        navigator = _legend_navigator(
            [_box("砍价", 165, 916), _box("高手", 168, 986), _box("传说", 292, 976)]
        )
        self.assertFalse(navigator._legend_under_bargain_card(FRAME_1080))

    def test_no_bargain_card_read_means_not_legend(self):
        navigator = _legend_navigator([_box("传说", 168, 986)])
        self.assertFalse(navigator._legend_under_bargain_card(FRAME_1080))


try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class LeoLegendFrameTest(unittest.TestCase):
    """Leo's 4K merchant menu (2026-10-11), the 砍价 card at 传说."""

    @classmethod
    def setUpClass(cls):
        crop = cv2.imread(str(FIXTURES / "bargain_card_legend_leo_4k_as_1080.png"))
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[670 : 670 + crop.shape[0], 100 : 100 + crop.shape[1]] = crop
        cls.frame = frame
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def _navigator(self, frame):
        def ocr_boxes(target, _name, relative_roi):
            left, top, crop = relative_roi_frame(target, relative_roi)
            boxes = []
            for points, (text, score) in self.engine.ocr(crop)[0] or []:
                if score < 0.2:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    _box(text, left + min(xs), top + min(ys), max(xs) - min(xs), max(ys) - min(ys))
                )
            return boxes

        navigator = _legend_navigator([])
        navigator.vision = SimpleNamespace(ocr_boxes=ocr_boxes, simplify=lambda text: text)
        return navigator

    def test_leos_frame_reads_legend(self):
        self.assertTrue(self._navigator(self.frame)._legend_under_bargain_card(self.frame))

    def test_leos_frame_without_the_rank_is_not_legend(self):
        frame = self.frame.copy()
        # Cover the 传说 under the 砍价 card with the card's own background.
        frame[980:1010, 150:220] = frame[1012, 185]
        self.assertFalse(self._navigator(frame)._legend_under_bargain_card(frame))


if __name__ == "__main__":
    unittest.main()


class BargainTipCuesTest(unittest.TestCase):
    """Player 2026-12-05 「经常次数没完成就断了」: the 砍价 popup was proven
    only by its 14-character tip sentence; one misread character ran the
    10 s wait out (and a 补点 on the 砍价 card spot, outside the popup, could
    close it), which ended the loop."""

    def _navigator(self, reads):
        from unittest import mock

        clock = [0.0]
        clicks = []
        task = SimpleNamespace(
            config={},
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
        )
        navigator = Navigator(task, SimpleNamespace(capture=lambda: None, simplify=str))
        texts = list(reads)
        navigator._ocr_keywords_in_frame = lambda _f, keywords, *_a, **_k: (
            (lambda text: (all(k in text for k in keywords), text))(
                texts.pop(0) if len(texts) > 1 else texts[0]
            )
        )
        patcher = mock.patch(
            "src.tasks.map_trade.navigator_trade.monotonic", lambda: clock[0]
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return navigator, clicks

    def test_popup_with_a_misread_sentence_is_the_tip_cn(self):
        # 简中 popup words from Leo's 4K frame, 享 misread as 亨.
        navigator, clicks = self._navigator(
            ["与无聊收集狂大叔砍价 砍价成功率100% 使用砍价技能后，可亨受商店折扣价。 取消 砍价 10"]
        )

        self.assertEqual("tip", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"))
        self.assertEqual([], clicks)

    def test_popup_with_a_misread_sentence_is_the_tip_tw(self):
        from src.utils.game_text import to_tool_text

        # 繁中 client: 討價還價 is the game's word for 砍价 (word table), the
        # sentence cut short by OCR.
        raw = "與無聊收集狂大叔討價還價 討價還價成功率100% 使用討價還價技能後，可以在商店以折扣金 取消"
        navigator, clicks = self._navigator([to_tool_text(raw, traditional_client=True)])

        self.assertEqual("tip", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"))
        self.assertEqual([], clicks)

    def test_full_tw_sentence_still_reads(self):
        from src.utils.game_text import to_tool_text

        raw = "使用討價還價技能後，可以在商店以折扣金額購買。"
        navigator, _clicks = self._navigator([to_tool_text(raw, traditional_client=True)])

        self.assertEqual("tip", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"))

    def test_popup_words_never_trigger_the_card_repress(self):
        # Popup up but neither cue read: its 取消/折扣 words keep the 补点 off,
        # so no press lands outside the popup.
        navigator, clicks = self._navigator(["与无聊收集狂大叔砍价 砍价成功 折扣 取消 砍价 10"])

        self.assertEqual("none", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"))
        self.assertEqual([], clicks)

    def test_menu_left_up_still_gets_one_repress(self):
        navigator, clicks = self._navigator(["对话 商店 砍价 天赋"])

        self.assertEqual("none", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"))
        self.assertEqual([BARGAIN_POINT], clicks)

    def test_upgrade_hint_is_read_in_both_clients(self):
        from src.utils.game_text import to_tool_text

        for text in ("可以强化砍价了", to_tool_text("可以強化討價還價了", traditional_client=True)):
            navigator, _clicks = self._navigator([text])
            self.assertEqual(
                "upgrade", navigator._wait_for_bargain_tip("使用砍价技能后可享受商店折扣价"), text
            )


class BackToBargainMenuTest(unittest.TestCase):
    def _navigator(self, *, dialog=False, state=ScreenState.MERCHANT_DIALOG, popup=False, menu=True):
        presses = []
        task = SimpleNamespace(
            config={},
            operate_click=lambda x, y, after_sleep=0: presses.append((x, y)),
            tap_escape=lambda after_sleep=0: presses.append("Esc") or True,
            sleep=lambda _s: None,
        )
        navigator = Navigator(task, SimpleNamespace(capture=lambda: None, simplify=str))
        navigator._discount_close_dialog_shown = lambda: dialog
        navigator.classify_trade = lambda frame=None: state
        navigator._ocr_keywords_in_frame = lambda *_a, **_k: (popup, "")
        navigator._menu_bargain_readable = lambda timeout=0: menu
        navigator.close_discount_shop_to_menu = lambda: presses.append("close") or MENU
        return navigator, presses

    def test_menu_already_up(self):
        navigator, presses = self._navigator()
        self.assertTrue(navigator.back_to_bargain_menu())
        self.assertEqual([], presses)

    def test_unconfirmed_shop_is_closed_to_the_menu(self):
        navigator, presses = self._navigator(state=ScreenState.SHOP)
        self.assertTrue(navigator.back_to_bargain_menu())
        self.assertEqual(["close"], presses)

    def test_close_dialog_is_answered(self):
        navigator, presses = self._navigator(dialog=True)
        self.assertTrue(navigator.back_to_bargain_menu())
        self.assertEqual([DISCOUNT_SHOP_CLOSE_POINT], presses)

    def test_popup_still_up_is_cancelled_with_esc(self):
        navigator, presses = self._navigator(popup=True)
        self.assertTrue(navigator.back_to_bargain_menu())
        self.assertEqual(["Esc"], presses)
        self.assertNotIn(BARGAIN_CONFIRM_POINT, presses)

    def test_nothing_read_means_find_him_again(self):
        navigator, presses = self._navigator(state=ScreenState.SANDBOX, menu=False)
        self.assertFalse(navigator.back_to_bargain_menu())
        self.assertEqual([], presses)


class PopupStayedMessageTest(unittest.TestCase):
    def test_popup_still_up_after_confirm_says_so(self):
        from src.tasks.map_trade.navigator_trade import BARGAIN_POPUP_STAYED_MESSAGE

        task = SimpleNamespace(
            config={}, operate_click=lambda *a, **k: None, sleep=lambda _s: None
        )
        navigator = Navigator(task, SimpleNamespace(simplify=str))
        navigator._bargain_card_is_legend = lambda: False
        navigator._bargain_card_settled = lambda: True
        navigator._wait_for_bargain_tip = lambda _tip: "tip"
        navigator.bargain_popup_text = ""
        navigator.classify = lambda: ScreenState.UNKNOWN

        def stays():
            navigator.bargain_popup_stayed = True
            return False

        navigator._wait_for_bargain_shop_confirmation = stays
        result = navigator.bargain_in_menu(refuse_paid=True)

        self.assertFalse(result.success)
        self.assertEqual(BARGAIN_POPUP_STAYED_MESSAGE, result.message)


class StuckWatchInsideRoundTest(unittest.TestCase):
    """v0.5.16 player 2026-12-05 「还是会没到设定次数就退」: the summary said
    「卡在「返回章节主页」：画面 10 秒没有变化」 with 状态 still 「启动，共 200 次」
    and the last log 「已用通用返回回到主页」.  Only a stuck watch (FrozenScreen)
    fired inside a round gives that: it left the loop past the redo, the
    finally went home (the fired watch made the navigator's way home fail,
    hence the generic way), then the exception ended the run, named after
    the step the trip home had just set."""

    def _task(self):
        task = _task()
        task.name = "循环砍价"
        task._frozen_watch = object()
        return task

    def test_stuck_round_is_redone_and_the_count_is_finished(self):
        from src.utils.frozen_screen import FrozenScreen

        task = self._task()
        navigator = FakeNavigator([SHOP, FrozenScreen(), SHOP, SHOP])
        enter = navigator.enter_q_sp6_buy_flow
        bargain = navigator.bargain_in_menu

        def raising(call):
            def run(**kwargs):
                result = call(**kwargs)
                if isinstance(result, Exception):
                    raise result
                return result
            return run

        navigator.enter_q_sp6_buy_flow = raising(enter)
        navigator.bargain_in_menu = raising(bargain)

        ok, message = task._loop(navigator, 3)

        self.assertTrue(ok, message)
        self.assertEqual(3, task._done)
        self.assertEqual(
            ["enter", "close", "bargain", "back", "bargain", "close", "bargain", "close"],
            [name for name, _ in navigator.calls],
        )
        self.assertIn("bargain_loop_round_frozen", task.diagnostics)
        # The watch starts over, or every later look would fail at once.
        from src.utils.frozen_screen import FrozenWatch

        self.assertIsInstance(task._frozen_watch, FrozenWatch)

    def test_stuck_twice_in_one_round_stops_naming_that_round(self):
        from src.utils.frozen_screen import FrozenScreen

        task = self._task()
        navigator = FakeNavigator([SHOP])

        calls = {"n": 0}

        def bargain(**kwargs):
            navigator.calls.append(("bargain", kwargs))
            calls["n"] += 1
            raise FrozenScreen()

        navigator.bargain_in_menu = bargain

        ok, message = task._loop(navigator, 4)

        self.assertFalse(ok)
        self.assertEqual(1, task._done)
        self.assertIn("第 2/4 次", message)
        self.assertIn("10 秒没有变化", message)
        self.assertNotIn("返回章节主页", message)
        self.assertEqual(2, calls["n"])

    def test_stuck_closing_the_shop_counts_and_goes_on(self):
        from src.utils.frozen_screen import FrozenScreen

        task = self._task()
        navigator = FakeNavigator([SHOP, SHOP])
        closes = [FrozenScreen()]

        def close():
            navigator.calls.append(("close", {}))
            if closes:
                raise closes.pop(0)
            return MENU

        navigator.close_discount_shop_to_menu = close

        ok, message = task._loop(navigator, 2)

        self.assertTrue(ok, message)
        self.assertEqual(2, task._done)
        self.assertEqual(
            ["enter", "close", "back", "bargain", "close"], [name for name, _ in navigator.calls]
        )

    def test_stuck_while_getting_back_finds_the_merchant_again(self):
        from src.utils.frozen_screen import FrozenScreen

        task = self._task()
        missed = NavigationResult(False, ScreenState.SANDBOX, "未识别到砍价技能折扣说明")
        navigator = FakeNavigator([SHOP, missed, SHOP])

        def back():
            navigator.calls.append(("back", {}))
            raise FrozenScreen()

        navigator.back_to_bargain_menu = back

        ok, message = task._loop(navigator, 2)

        self.assertTrue(ok, message)
        self.assertEqual(
            ["enter", "close", "bargain", "back", "enter", "close"],
            [name for name, _ in navigator.calls],
        )

    def test_run_never_lets_the_stuck_watch_out_and_names_the_real_step(self):
        from unittest import mock

        from src.utils.frozen_screen import FrozenScreen

        task = self._task()
        task.config = {"循环次数": 200}
        task.log_completion = lambda *_a, **_k: None
        went_home = []

        def loop(navigator, total):
            task.info_set("当前阶段", "第 37/200 次：在商人菜单砍价")
            task._done = 36
            raise FrozenScreen()

        def home(navigator):
            task.info_set("当前阶段", "返回章节主页")
            went_home.append(True)
            return True

        task._loop = loop
        task._return_home_after_phases = home
        with mock.patch("src.tasks.BargainLoopTask.Navigator"), mock.patch(
            "src.tasks.BargainLoopTask.Vision"
        ):
            result = task.run()
        self.assertFalse(result)
        self.assertEqual([True], went_home)
        status = task.info["状态"]
        self.assertIn("完成 36/200", status)
        self.assertIn("第 37/200 次", status)
        self.assertNotIn("返回章节主页", status)
