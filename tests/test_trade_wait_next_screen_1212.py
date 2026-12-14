"""跑商: fixed waits after a press become "see the next screen, then go".

Leo 2026-12-12: 「固定等待 修掉有關係嗎 因為考量到有人本來網路就會較慢」
「應該改成 看到下一個畫面後 在等待0.1~0.3秒 再走 比較穩」「但會不會按鈕還沒確定
就急著按 導致失敗」 → 「好 那就改」.

Each converted wait:
- goes on only once two looks in a row show the next screen on the same
  picture (a page still sliding in does not count), then waits 0.1-0.3 s;
- looks at least as long as the old fixed sleep did, and after that goes on
  exactly as before (slow PCs and networks get no less time);
- presses again only while the screen from before the press still shows.
Both clients: the page words come to the tool as 简中 (game_text.to_tool_text).
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade import navigator_story, navigator_trade
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import Q_SP6_BARGAIN_CLICK_DELAY
from src.tasks.map_trade.navigator_story import QUICK_SWITCH_CLICK_AFTER_SLEEP
from src.tasks.map_trade.navigator_trade import (
    PLAIN_SHOP_PRESS_SECONDS,
    SQUARE_CARD_LOOK_SECONDS,
    SQUARE_CARD_REPRESS_SECONDS,
)
from src.utils import settle
from src.utils.cartridge_quick_switch import FIXED_CARTRIDGE_SLOT_PRE_CLICK_DELAY_SECONDS
from src.utils.game_text import to_tool_text
from src.utils.settle import (
    MOVING_CHECK_HITS,
    MOVING_HITS,
    SETTLE_MAX_SECONDS,
    SETTLE_MIN_SECONDS,
    Settled,
    settle_pause,
    wait_settled,
)
from tests.helpers import quick_bar_1203

# The quick-switch tab row as the tool reads it.
TAB_ROW_CN = "最近 店长游戏卡 剧情游戏卡 角色游戏卡 战斗玩法游戏卡带 生活玩法游戏卡带"
TAB_ROW_TW = quick_bar_1203.TAB_ROW_TEXT  # real OCR of Leo's 4K 繁中 bar
TAB_ROW_TW_RAW = to_tool_text(
    "最近 每週獎勵 店長遊戲卡帶 劇情遊戲卡帶 角色遊戲卡帶 戰鬥玩法遊戲卡帶 生活玩法遊戲卡帶",
    traditional_client=True,
)
# The merchant menu's talent cards.
TALENTS_CN = "天赋技能 砍价 选择 传说"
TALENTS_TW = to_tool_text("天賦技能 砍價 選擇 傳說", traditional_client=True)


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def picture(value: int) -> np.ndarray:
    return np.full((216, 384, 3), value, dtype=np.uint8)


class SettledTest(unittest.TestCase):
    def _wait(self, frames, check, timeout=2.0, clock=None):
        clock = clock or Clock()
        frames = iter(frames)
        last = {}

        def capture():
            last["frame"] = next(frames, last.get("frame"))
            return last["frame"]

        result = wait_settled(
            capture, check, timeout, sleep=clock.sleep, clock=clock, rand=lambda a, b: 0.2
        )
        return result, clock

    def test_two_same_looks_then_a_short_pause(self):
        shown = picture(120)
        result, clock = self._wait([picture(0), shown, shown], lambda f: f[0, 0, 0] == 120)
        self.assertTrue(result)
        self.assertEqual(0.2, clock.sleeps[-1])
        self.assertEqual(3, len(clock.sleeps))  # two polls + the pause

    def test_the_first_sight_is_never_enough(self):
        looks = []

        def check(frame):
            looks.append(frame)
            return True

        result, clock = self._wait([picture(50)] * 3, check)
        self.assertTrue(result)
        # The first look only takes the picture; the second, equal to it, is
        # read once (Leo 2026-12-14 「讀字不要那麼頻繁」: was read twice).
        self.assertEqual(1, len(looks))
        self.assertEqual(2, len(clock.sleeps))  # one poll + the pause, as before

    def test_a_page_still_sliding_in_waits(self):
        # Shown on every look, but each picture differs (sliding).
        frames = [picture(value) for value in (40, 80, 120, 160, 200, 240)]
        looks = []

        def check(frame):
            looks.append(frame)
            return True

        result, clock = self._wait(frames, check)
        self.assertTrue(result)
        # Never settled: counted only after MOVING_HITS looks in a row, as
        # before, but read on every MOVING_CHECK_EVERY-th look only.
        self.assertEqual(MOVING_HITS - 1, len(clock.sleeps) - 1)  # polls before the pause
        self.assertEqual(MOVING_CHECK_HITS, len(looks))

    def test_a_miss_in_between_starts_over(self):
        frames = [picture(120), picture(0), picture(120), picture(120)]
        looks = []

        def check(frame):
            looks.append(int(frame[0, 0, 0]))
            return frame[0, 0, 0] == 120

        result, clock = self._wait(frames, check)
        self.assertTrue(result)
        # Settled on the 4th look as before; only the looks that matter are read.
        self.assertEqual(3, len(clock.sleeps) - 1)
        self.assertEqual([0, 120], looks)

    def test_never_shown_gives_up_after_the_whole_time_without_a_pause(self):
        result, clock = self._wait([picture(0)], lambda _f: False, timeout=1.5)
        self.assertIsNone(result)
        self.assertGreaterEqual(clock.now, 1.5)
        self.assertNotIn(0.2, clock.sleeps)

    def test_pause_stays_between_0_1_and_0_3(self):
        for drawn in (0.0, 0.1, 0.17, 0.3, 5.0):
            slept = []
            pause = settle_pause(slept.append, rand=lambda a, b, d=drawn: d)
            self.assertGreaterEqual(pause, SETTLE_MIN_SECONDS)
            self.assertLessEqual(pause, SETTLE_MAX_SECONDS)
            self.assertEqual([pause], slept)
        for _ in range(50):
            pause = settle_pause(lambda _s: None)
            self.assertTrue(SETTLE_MIN_SECONDS <= pause <= SETTLE_MAX_SECONDS)

    def test_settled_returns_the_checks_own_result(self):
        frame = picture(9)
        look = Settled(lambda: frame, lambda _f: (0.5, 0.8))
        self.assertIsNone(look())
        self.assertEqual((0.5, 0.8), look())


def _navigator(clock, **task):
    defaults = dict(
        config={},
        sleep=clock.sleep,
        log_info=lambda *_a, **_k: None,
        log_warning=lambda *_a, **_k: None,
        info_set=lambda *_a, **_k: None,
    )
    defaults.update(task)
    navigator = Navigator(SimpleNamespace(**defaults), SimpleNamespace())
    navigator._status = lambda *_a: None
    return navigator


def _text_vision(frames, texts):
    """Frames by number; ``texts[n]`` is what OCR reads on frame n."""
    frames = iter(frames)
    state = {}

    def capture():
        state["n"] = next(frames, state.get("n"))
        return picture(state["n"])

    def ocr_text(frame, _name, **_kwargs):
        return texts.get(int(frame[0, 0, 0]), "")

    return SimpleNamespace(capture=capture, ocr_text=ocr_text, simplify=str)


class SquareCardSlotTest(unittest.TestCase):
    """The 生活玩法 row: pressed where the square card stood still."""

    def _slot(self, frames):
        clock = Clock()
        navigator = _navigator(clock)
        frames = iter(frames)
        last = {}

        def capture():
            last["f"] = next(frames, last.get("f"))
            return last["f"]

        navigator.vision = SimpleNamespace(capture=capture)
        with mock.patch.object(navigator_trade, "monotonic", clock):
            point = navigator._square_card_slot()
        return point, clock

    def test_real_12_03_life_bar_from_the_tw_client(self):
        bar = quick_bar_1203.frame("life")
        point, clock = self._slot([bar, bar])
        self.assertAlmostEqual(0.165, point[0], delta=0.01)
        # No fixed 0.8 s / 1.0 s any more: one poll and the 0.1-0.3 s pause.
        self.assertNotIn(FIXED_CARTRIDGE_SLOT_PRE_CLICK_DELAY_SECONDS, clock.sleeps)
        self.assertNotIn(1.0, clock.sleeps)
        self.assertLess(clock.now, 0.5)

    def test_older_life_row_picture(self):
        row = cv2.imread(
            str(quick_bar_1203.FIXTURES / "life_gameplay_selected_fhd.png"), cv2.IMREAD_COLOR
        )
        point, _clock = self._slot([row, row])
        self.assertIsNotNone(point)

    def test_row_not_drawn_yet_is_waited_for(self):
        bar = quick_bar_1203.frame("life")
        blank = np.zeros_like(bar)
        point, clock = self._slot([blank, blank, blank, bar, bar])
        self.assertAlmostEqual(0.165, point[0], delta=0.01)

    def test_card_never_seen_falls_back_to_slot_two_after_the_old_time(self):
        from src.utils.fantasia_square import SQUARE_CARTRIDGE_SLOT_POINT

        blank = np.zeros((1080, 1920, 3), dtype=np.uint8)
        point, clock = self._slot([blank])
        self.assertEqual(SQUARE_CARTRIDGE_SLOT_POINT, point)
        # Looked for at least as long as the old 0.8 s + 1.0 s.
        self.assertGreaterEqual(clock.now, SQUARE_CARD_LOOK_SECONDS)
        self.assertGreaterEqual(SQUARE_CARD_LOOK_SECONDS, FIXED_CARTRIDGE_SLOT_PRE_CLICK_DELAY_SECONDS + 1.0)


class SquareCardPressedOnceTest(unittest.TestCase):
    """After the 广场 card: pressed again only while the selection page stays."""

    def _left(self, frames, row_text):
        clock = Clock()
        navigator = _navigator(clock)
        navigator.vision = _text_vision(frames, {1: row_text})
        with mock.patch.object(navigator_trade, "monotonic", clock):
            left = navigator._card_page_left(SQUARE_CARD_REPRESS_SECONDS)
        return left, clock

    def test_page_gone_goes_on_at_once_both_clients(self):
        for row in (TAB_ROW_CN, TAB_ROW_TW, TAB_ROW_TW_RAW):
            with self.subTest(row=row):
                # frame 1 = the page, frame 0 = loading / field
                left, clock = self._left([1, 0, 0], row)
                self.assertTrue(left)
                self.assertLess(clock.now, 0.5)  # was a fixed 2.5 s

    def test_page_still_there_is_pressed_again_only_after_the_old_time(self):
        for row in (TAB_ROW_CN, TAB_ROW_TW):
            with self.subTest(row=row):
                left, clock = self._left([1], row)
                self.assertFalse(left)
                self.assertGreaterEqual(clock.now, SQUARE_CARD_REPRESS_SECONDS)

    def test_one_unread_look_is_not_gone(self):
        left, _clock = self._left([1, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1], TAB_ROW_CN)
        self.assertFalse(left)

    def test_enter_square_presses_the_card_once_when_the_page_goes(self):
        from src.tasks.map_trade.models import NavigationResult, ScreenState
        from src.tasks.map_trade.navigator_trade import SQUARE_ARRIVED

        clock = Clock()
        clicks = []
        navigator = _navigator(
            clock,
            operate_click=lambda *point, **kwargs: clicks.append((point, kwargs.get("after_sleep"))),
            _recent_cartridge_is_pvp=lambda: True,
        )
        navigator.return_home = lambda: NavigationResult(True, ScreenState.HOME, "")
        navigator._open_story_quick_switcher = lambda category, settle=False: NavigationResult(
            settle, ScreenState.CARD_MENU, ""
        )
        navigator._square_card_slot = lambda: (0.165, 0.863)
        # Not the square as recent card (#808), and 游戏卡珍藏集 fails too:
        # the 生活玩法 quick switch is the way left.
        navigator._recent_card_is_square = lambda: False
        navigator._square_by_collection = lambda why: NavigationResult(False, ScreenState.HOME, why)
        navigator.vision = _text_vision([1, 0, 0], {1: TAB_ROW_TW})
        navigator._wait_for_field_or_square = lambda: SQUARE_ARRIVED
        with mock.patch.object(navigator_trade, "monotonic", clock):
            self.assertTrue(navigator._enter_square().success)
        self.assertEqual([((0.165, 0.863), 0.0)], clicks)


class RecentCardTest(unittest.TestCase):
    def test_recent_card_press_has_no_fixed_second(self):
        from src.tasks.BaseBD2Task import CARTRIDGE_RECENT_ENTRY_POINT
        from src.tasks.map_trade.models import NavigationResult, ScreenState
        from src.tasks.map_trade.navigator_trade import SQUARE_ARRIVED

        clock = Clock()
        clicks = []
        navigator = _navigator(
            clock,
            operate_click=lambda *point, **kwargs: clicks.append((point, kwargs.get("after_sleep"))),
            _recent_cartridge_is_pvp=lambda: False,
        )
        navigator.return_home = lambda: NavigationResult(True, ScreenState.HOME, "")
        navigator._recent_card_is_square = lambda: True  # its logo shows (#808)
        navigator._wait_for_field_or_square = lambda: SQUARE_ARRIVED
        self.assertTrue(navigator._enter_square().success)
        self.assertEqual([(CARTRIDGE_RECENT_ENTRY_POINT, 0.0)], clicks)


class BargainCardTest(unittest.TestCase):
    """The 砍价 card: pressed once its menu stood still, both clients."""

    def _settled(self, frames, texts):
        clock = Clock()
        navigator = _navigator(clock)
        navigator.vision = _text_vision(frames, texts)
        with mock.patch.object(navigator_trade, "monotonic", clock):
            settled = navigator._bargain_card_settled()
        return settled, clock

    def test_menu_read_twice_goes_on_both_clients(self):
        for talents in (TALENTS_CN, TALENTS_TW):
            with self.subTest(talents=talents):
                settled, clock = self._settled([1, 1], {1: talents})
                self.assertTrue(settled)
                self.assertLess(clock.now, 0.6)  # was a fixed 1.5 s
                self.assertTrue(SETTLE_MIN_SECONDS <= clock.sleeps[-1] <= SETTLE_MAX_SECONDS)

    def test_cards_still_sliding_in_are_waited_for(self):
        # 2, 3, 4: the card reads but the picture keeps changing.
        texts = {2: TALENTS_TW, 3: TALENTS_TW, 4: TALENTS_TW, 5: TALENTS_TW}
        settled, clock = self._settled([0, 2, 30, 4, 4], texts)
        self.assertTrue(settled)

    def test_unread_card_waits_the_old_time_then_goes_on_as_before(self):
        settled, clock = self._settled([0], {})
        self.assertFalse(settled)
        self.assertGreaterEqual(clock.now, Q_SP6_BARGAIN_CLICK_DELAY)

    def test_bargain_in_menu_no_longer_sleeps_1_5_s(self):
        clock = Clock()
        clicks = []
        navigator = _navigator(clock, operate_click=lambda *p, **k: clicks.append(p))
        navigator.vision = _text_vision([1], {1: TALENTS_CN})
        navigator._wait_for_bargain_tip = lambda _tip: "tip"
        navigator._wait_for_bargain_shop_confirmation = lambda: True
        with mock.patch.object(navigator_trade, "monotonic", clock):
            self.assertTrue(navigator.bargain_in_menu().success)
        self.assertNotIn(Q_SP6_BARGAIN_CLICK_DELAY, clock.sleeps)
        self.assertEqual(2, len(clicks))  # 砍价 card, then 确认


class QuickSwitchPageTest(unittest.TestCase):
    def _navigator(self, frames, row):
        clock = Clock()
        navigator = _navigator(clock)
        navigator.vision = _text_vision(frames, {1: row})
        return navigator, clock

    def test_page_settled_both_clients(self):
        for row in (TAB_ROW_CN, TAB_ROW_TW, TAB_ROW_TW_RAW):
            with self.subTest(row=row):
                navigator, clock = self._navigator([0, 1, 1], row)
                with mock.patch.object(navigator_story, "monotonic", clock):
                    self.assertTrue(navigator._quick_switch_page_settled(2.5))

    def test_trade_opens_it_without_the_fixed_second_and_looks_a_second_longer(self):
        navigator, clock = self._navigator([0], TAB_ROW_CN)
        seen = {}

        def open_switcher(**hooks):
            seen.update(hooks)
            hooks["click_quick_switch"]()
            return True

        navigator.task.open_cartridge_quick_switcher = open_switcher
        navigator._click_quick_switch = lambda timeout, after_sleep: seen.setdefault(
            "after_sleep", after_sleep
        )
        navigator._select_story_category = lambda _category: True
        navigator._quick_switch_page_settled = lambda seconds, quiet=False: seen.setdefault(
            "looked", seconds
        )
        self.assertTrue(navigator._open_story_quick_switcher("life", settle=True).success)
        self.assertEqual(0.0, seen["after_sleep"])
        seen["quick_switch_page_shown"](1.5)
        self.assertEqual(1.5 + QUICK_SWITCH_CLICK_AFTER_SLEEP, seen["looked"])

    def test_map_run_keeps_its_own_wait(self):
        # 跑图 (改 A 不壞 B): same fixed 1 s and page check as before.
        navigator, _clock = self._navigator([0], TAB_ROW_CN)
        seen = {}

        def open_switcher(**hooks):
            seen.update(hooks)
            hooks["click_quick_switch"]()
            return True

        navigator.task.open_cartridge_quick_switcher = open_switcher
        navigator._click_quick_switch = lambda timeout, after_sleep: seen.setdefault(
            "after_sleep", after_sleep
        )
        navigator._select_story_category = lambda _category: True
        self.assertTrue(navigator._open_story_quick_switcher("story").success)
        self.assertEqual(QUICK_SWITCH_CLICK_AFTER_SLEEP, seen["after_sleep"])
        self.assertEqual(navigator._wait_for_quick_switch_page, seen["confirm_quick_switch_page"])


class PlainShopTest(unittest.TestCase):
    """卖 (no 砍价): the menu's 商店 press has no fixed 1 s; the shop wait
    looks 1 s longer and presses 商店 again no sooner than before."""

    def test_shop_option_pressed_without_fixed_sleep(self):
        presses = []
        clock = Clock()
        navigator = _navigator(clock)
        shop = SimpleNamespace(name="商店", x=100, y=200, width=40, height=20)
        navigator.vision = SimpleNamespace(
            capture=lambda: picture(0),
            ocr_boxes=lambda *_a, **_k: [shop],
            simplify=str,
            click_client=lambda center, _shape, after_sleep=None: presses.append(after_sleep),
        )
        self.assertTrue(navigator._click_plain_shop_option())
        self.assertEqual([0.0], presses)

    def _shop_wait(self, page_from: float, press_wait: float):
        from src.tasks.map_trade.navigator_constants import SHOP_ENTRY_RECLICK_AFTER

        clock = Clock()
        navigator = _navigator(clock)
        reclicks = []

        def ocr_keywords(frame, keywords, name, **_k):
            return clock.now >= page_from, "一键购买全部收藏" if clock.now >= page_from else "对话 商店"

        navigator._ocr_keywords_in_frame = ocr_keywords
        miss = SimpleNamespace(score=0.0, pixel_score=0.0, zncc_score=0.0)
        navigator.vision = SimpleNamespace(
            capture=lambda: picture(0),
            simplify=str,
            match=lambda *_a, **_k: miss,
            passes=lambda *_a, **_k: False,  # no 售罄 picture
        )

        def reclick(_frame, _popup, before_hits, *, reclick_plain_option, may_click):
            if may_click:
                reclicks.append(clock.now)
                return -1
            return before_hits

        navigator._shop_entry_reclick = reclick
        with mock.patch.object(navigator_trade, "monotonic", clock):
            confirmed = navigator._wait_for_bargain_shop_confirmation(
                10.0, reclick_plain_option=True, press_wait=press_wait
            )
        return confirmed, clock, reclicks, SHOP_ENTRY_RECLICK_AFTER

    def test_reclick_no_sooner_than_with_the_old_fixed_second(self):
        confirmed, _clock, reclicks, after = self._shop_wait(99.0, PLAIN_SHOP_PRESS_SECONDS)
        self.assertFalse(confirmed)
        self.assertTrue(reclicks)
        self.assertGreaterEqual(reclicks[0], after + PLAIN_SHOP_PRESS_SECONDS)

    def test_page_seen_twice_then_a_short_pause(self):
        confirmed, clock, reclicks, _after = self._shop_wait(0.4, PLAIN_SHOP_PRESS_SECONDS)
        self.assertTrue(confirmed)
        self.assertEqual([], reclicks)
        self.assertTrue(SETTLE_MIN_SECONDS <= clock.sleeps[-1] <= SETTLE_MAX_SECONDS)
        self.assertLess(clock.now, 1.5)

    def test_bargain_path_unchanged_no_pause(self):
        confirmed, clock, _reclicks, _after = self._shop_wait(0.0, 0.0)
        self.assertTrue(confirmed)
        self.assertEqual([0.25], clock.sleeps)


if __name__ == "__main__":
    unittest.main()
