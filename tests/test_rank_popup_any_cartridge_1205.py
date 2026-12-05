"""镜中之战 恭喜晋级 / 段位下滑 over the recent cartridge, whatever task enters it.

Live 4K 2026-12-05 (每周跑图, 简中): 主页's 最近卡带 was 镜中之战, its 恭喜晋级
page came up and the run sat behind it about a minute, then reported
「第1章进不去」.  The page is handled now on every entry, also when the
recent-cartridge picture check says 「非 PVP」, also when it shows after the
first look, and 繁中 「恭喜升級」/「階級已下滑」 the same way.  A quick-switch
page that never opened is no longer reported as the card missing.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.tasks.BaseBD2Task import CartridgeSpecialPageResult
from src.tasks.SquareGoddessTask import SquareGoddessTask
from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator_constants import (
    CARD_MENU_HOME_FAILED_PREFIX,
    QUICK_SWITCH_OPEN_FAILED_MESSAGE,
)
from src.utils import game_language, game_text, known_popups


def box(name, x, y, width=120, height=40):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height, confidence=0.95)


def rank_page(title="恭喜晋级。", confirm="确认"):
    return [box(title, 880, 420, 160, 50), box(confirm, 930, 760, 60, 32)]


def as_read_on_tw_client(boxes):
    """What the task compares after OCR on the 繁中 client (fix_texts)."""
    game_text.note_boxes(boxes)
    game_text.fix_boxes(boxes)
    return boxes


class RankPageEveryEntryTest(unittest.TestCase):
    def make_task(self, screens):
        task = object.__new__(SquareGoddessTask)
        task._executor = SimpleNamespace(method=SimpleNamespace(width=1920, height=1080))
        task.info_set = Mock()
        task._sleep_after_recognition = lambda: None
        task._is_beijing_monday = lambda: False
        task._save_flow_diagnostic = Mock()
        self.now = 0.0
        self.clicks = []
        self.index = 0

        def sleep(seconds):
            self.now += seconds

        def click(x, y, after_sleep=0.0):
            self.clicks.append((x, y))
            sleep(after_sleep)

        def ocr_boxes():
            screen = screens[min(self.index, len(screens) - 1)]
            self.index += 1
            return screen

        task.sleep = sleep
        task.operate_click = click
        task._recent_cartridge_ocr_boxes = ocr_boxes
        clock = patch("src.tasks.BaseBD2Task.monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        return task

    def test_rank_page_closed_when_picture_check_said_not_pvp(self):
        # Before: allow_pvp_pages=False (picture check 「非 PVP」) left it alone.
        for title in ("恭喜晋级。", "段位下滑。"):
            with self.subTest(title=title):
                task = self.make_task([rank_page(title), []])
                result = task._handle_recent_cartridge_special_pages(allow_pvp_pages=False)
                self.assertIs(CartridgeSpecialPageResult.HANDLED, result)
                self.assertEqual(1, len(self.clicks))
                x, y = self.clicks[0]
                self.assertAlmostEqual((930 + 30) / 1920, x, places=3)
                self.assertAlmostEqual((760 + 16) / 1080, y, places=3)

    def test_live_4k_frame_as_read(self):
        # The OCR of the 12-05 10:56:05 frame (3840x2160, full-screen rank page:
        # 蓝宝石I badge, name, 胜利分, 恭喜晋级。, one 确认 at about (1918, 2010)).
        task = self.make_task([[
            box("蓝宝石ı", 1800, 500, 240, 60),
            box("HOOOOOOOOOOOOOOOOOOOCHA", 1500, 1300, 840, 60),
            box("胜利分 2695", 1750, 1400, 340, 50),
            box("恭喜晋级。", 1780, 1500, 280, 50),
            box("确认", 1860, 1985, 116, 50),
        ], []])
        task._executor = SimpleNamespace(method=SimpleNamespace(width=3840, height=2160))
        result = task._handle_recent_cartridge_special_pages(allow_pvp_pages=False)
        self.assertIs(CartridgeSpecialPageResult.HANDLED, result)
        x, y = self.clicks[0]
        self.assertAlmostEqual(1918 / 3840, x, places=3)
        self.assertAlmostEqual(2010 / 2160, y, places=3)

    def test_tw_client_rank_pages(self):
        saved = dict(game_language._state)
        self.addCleanup(lambda: game_language._state.update(saved))
        for title in ("恭喜升級。", "階級已下滑。"):
            with self.subTest(title=title):
                boxes = as_read_on_tw_client(rank_page(title, "確認"))
                task = self.make_task([boxes, []])
                result = task._handle_recent_cartridge_special_pages(allow_pvp_pages=False)
                self.assertIs(CartridgeSpecialPageResult.HANDLED, result)
                self.assertEqual(1, len(self.clicks))
                # The shared popup closer reads it as info-only too.
                press = known_popups.pick(as_read_on_tw_client(rank_page(title, "確認")))
                self.assertIsNotNone(press)
                self.assertEqual(known_popups.CONFIRM_TEXT, press.label)

    def test_lone_confirm_or_split_words_never_pressed(self):
        title, confirm = rank_page()
        for screens in ([[confirm]], [[title]], [[title], [confirm]]):
            with self.subTest(screens=[[b.name for b in s] for s in screens]):
                task = self.make_task(screens)
                self.assertIs(
                    CartridgeSpecialPageResult.ABSENT,
                    task._handle_recent_cartridge_special_pages(allow_pvp_pages=False),
                )
                self.assertEqual([], self.clicks)

    def test_purchase_confirm_never_pressed(self):
        task = self.make_task([[box("购买鸡尾酒", 880, 420), box("确认", 930, 760)]])
        task._handle_recent_cartridge_special_pages(allow_pvp_pages=False)
        self.assertEqual([], self.clicks)


class QuickSwitchPopupAfterFirstLookTest(unittest.TestCase):
    """The page came after the 3 s first look: the quick-switch button press
    went to the field's place under it and the page never opened."""

    def make_task(self, popups):
        task = object.__new__(SquareGoddessTask)
        task.info_set = Mock()
        task.log_info = Mock()
        task._sleep_after_recognition = lambda: None
        task.operate_click = lambda *_a, **_k: None
        task._recent_cartridge_is_pvp = lambda: False
        task._handle_recent_cartridge_special_pages = (
            lambda **_k: CartridgeSpecialPageResult.ABSENT
        )
        task._save_flow_diagnostic = Mock()
        task.tap_key = Mock(return_value=True)
        self.popup_looks = []

        def close_known_popup(label="", *, info_only=False):
            self.popup_looks.append((label, info_only))
            return popups.pop(0) if popups else False

        task.close_known_popup = close_known_popup
        return task

    def test_popup_closed_then_button_pressed_again(self):
        task = self.make_task([True])
        pages = iter([False, True])
        quick = Mock(return_value=True)
        opened = task.open_cartridge_quick_switcher(
            ensure_home=lambda: True,
            click_quick_switch=quick,
            confirm_quick_switch_page=lambda: next(pages),
        )
        self.assertTrue(opened)
        self.assertEqual(2, quick.call_count)
        self.assertEqual([("进入卡带后", True)], self.popup_looks)
        task.tap_key.assert_not_called()

    def test_keys_close_the_popup_before_each_p(self):
        task = self.make_task([False, True])
        pages = iter([False, True])
        opened = task.open_cartridge_quick_switcher(
            ensure_home=lambda: True,
            click_quick_switch=lambda: True,
            confirm_quick_switch_page=lambda: next(pages),
            home_shown=lambda: False,
        )
        self.assertTrue(opened)
        # One look before the button retry, one before each P.
        self.assertEqual(2, len(self.popup_looks))
        task.tap_key.assert_called_once()

    def test_no_popup_keeps_the_old_way(self):
        task = self.make_task([])
        opened = task.open_cartridge_quick_switcher(
            ensure_home=lambda: True,
            click_quick_switch=lambda: True,
            confirm_quick_switch_page=lambda: False,
            home_shown=lambda: False,
        )
        self.assertFalse(opened)
        self.assertEqual(2, task.tap_key.call_count)
        task._save_flow_diagnostic.assert_called_once_with("cartridge_quick_switch_failed")


class RetryJudgesRecentCartridgeAgainTest(unittest.TestCase):
    """12-05: the first verdict was read through 「反复战斗结果」 over 主页
    (非 PVP m=0.800); the retry press now judges it again (0.989 PVP)."""

    def test_retry_uses_a_fresh_verdict(self):
        task = object.__new__(SquareGoddessTask)
        task.info_set = Mock()
        task._sleep_after_recognition = lambda: None
        task.operate_click = lambda *_a, **_k: None
        verdicts = iter([False, True])
        task._recent_cartridge_is_pvp = lambda: next(verdicts)
        seen = []
        task._handle_recent_cartridge_special_pages = (
            lambda **kw: seen.append(kw["allow_pvp_pages"]) or CartridgeSpecialPageResult.ABSENT
        )
        task._save_flow_diagnostic = Mock()
        quick = iter([False, True])
        self.assertTrue(
            task.open_cartridge_quick_switcher(
                ensure_home=lambda: True,
                click_quick_switch=lambda: next(quick),
                confirm_quick_switch_page=lambda: True,
            )
        )
        self.assertEqual([False, False, True], seen)


class CardMenuNeverOpenedIsNotMissingCardTest(unittest.TestCase):
    def selection(self, message):
        return CollectionCardSelectionResult(
            CollectionCardSelectionOutcome.FAILED,
            NavigationResult(False, ScreenState.HOME, message),
        )

    def test_quick_switch_failure_says_so_and_is_run_again(self):
        reason = Collector._card_entry_failure_reason(self.selection(QUICK_SWITCH_OPEN_FAILED_MESSAGE))
        self.assertFalse(reason.startswith("进不去"))
        self.assertIn("打不开卡带选择页", reason)
        self.assertNotIn("可能还没有这张卡带", reason)

    def test_home_not_reached_says_so_and_is_run_again(self):
        # The 12-05 run's last try: return home failed under the rank page.
        message = f"{CARD_MENU_HOME_FAILED_PREFIX}（当前页面没有已确认的安全返回路径，未执行点击）"
        reason = Collector._card_entry_failure_reason(self.selection(message))
        self.assertFalse(reason.startswith("进不去"))
        self.assertIn("回不到主页", reason)
        self.assertNotIn("可能还没有这张卡带", reason)

    def test_locate_wraps_a_failed_way_home(self):
        from src.tasks.map_trade.navigator_story import StoryCardNavigationMixin

        failed = NavigationResult(False, ScreenState.UNKNOWN, "当前页面没有已确认的安全返回路径，未执行点击")
        navigator = SimpleNamespace(
            _bar_place=lambda card: ("story", 1),
            _card_category=lambda category: ("剧情", None, None),
            _menu_still_confirmed=lambda category: False,
            classify=lambda *a, **k: ScreenState.UNKNOWN,
            return_home=lambda: failed,
            _open_story_quick_switcher=lambda *_a: self.fail("home was not reached"),
            _status=lambda *a, **k: None,
        )
        result = StoryCardNavigationMixin._locate_story_card(navigator, "Q_sp1")
        self.assertFalse(result.success)
        self.assertTrue(result.message.startswith(CARD_MENU_HOME_FAILED_PREFIX))
        self.assertIn("安全返回路径", result.message)
        self.assertFalse(
            Collector._card_entry_failure_reason(self.selection(result.message)).startswith("进不去")
        )

    def test_card_itself_still_reads_as_missing(self):
        reason = Collector._card_entry_failure_reason(self.selection("点击后未确认剧情类别高亮"))
        self.assertTrue(reason.startswith("进不去"))
        self.assertIn("可能还没有这张卡带", reason)

    def test_no_selection(self):
        self.assertTrue(Collector._card_entry_failure_reason(None).startswith("进不去（-）"))


if __name__ == "__main__":
    unittest.main()
