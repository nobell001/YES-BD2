"""Trouble the players' logs show but nobody reported (looked for 2026-12-26,
Leo 「還有甚麼可以改善優化的你要自己去抓問題」).

* 游戏卡珍藏集 in 繁中 is 「遊戲卡帶收藏集」 and its 集 gets lost: 镜中之战 stood
  on the open page 10 s, went looking for 主页 and started over, ~33 s a day
  (YES-BD2 #153 #185).
* The field's quick-switch press the game did not take cost 10 s before P
  (32 of 392 presses in the logs).
* 自动钓鱼: the shop's grid under the buy box was taken for the box, so a rod
  was read before its box was there (#184: 6 times 「购买框读到「-」」) or a
  bought one was called not bought and never worn; bait was ordered with
  silver for none of it.
* 面鱼饵 123 was read 1231: OCR gave its first digit a second time.
* A black picture was waited out 45 s at every step home, 9-26 min (#183).
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import FishingTask as fishing
from src.tasks import home_cartridge_guard, recovery
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.claim_page import ClaimPageMixin
from src.tasks.DoomBookTask import COLLECTION_TITLE_KEYWORDS
from src.tasks.fishing import rods, scene
from src.tasks.map_trade import navigator_story
from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.PVPTask import PVPTask
from src.utils.cartridge_collection import COLLECTION_TITLE_PATTERNS
from tests.test_fishing_rods_1219 import Clock, RodShopGame, _cn_reading, rod_task
from tests.test_page_lookalikes import navigator_with_real_ocr

# The top bar on the 4K clone at 1920x1080 (x 780-1140, y 0-100).
BAIT_BAR = Path(__file__).parent / "fixtures" / "fishing" / "bait_bar_123.png"

# What the two clients' title strip read on the players' PCs.
SHELF_READS = (
    "游戏卡带收藏 1 活动任务",  # 繁中 1080p, all ~20 looks of a day
    "游戏卡带收藏 每日任务",
    "遊戲卡帶收藏 1 活動任務",
    "游戏卡珍藏集 1",
    "游戏卡珍藏集！活动任务",  # 简中
)
OTHER_READS = ("AngusHo 436K 达成装备收藏集", "Gmorph ×395K 活动任务", "战斗玩法游戏卡带6/6", "图鉴 收藏", "")


class ShelfTitleTest(unittest.TestCase):
    CHECKS = {
        "镜中之战": lambda text: PVPTask._matches_any(text, list(COLLECTION_TITLE_PATTERNS)),
        "末日之书、救赎之塔": lambda text: ClaimPageMixin._title_matches(text, COLLECTION_TITLE_KEYWORDS),
        "自动钓鱼": lambda text: fishing.FishingTask._has(text, COLLECTION_TITLE_PATTERNS),
    }

    def test_the_title_without_its_last_word_is_the_page(self):
        for who, check in self.CHECKS.items():
            for text in SHELF_READS:
                with self.subTest(who=who, text=text):
                    self.assertTrue(check(text))
            for text in OTHER_READS:
                with self.subTest(who=who, text=text):
                    self.assertFalse(check(text))

    def test_the_way_to_the_square_reads_it_too(self):
        for reads, shown in ((SHELF_READS, True), (OTHER_READS, False)):
            for text in reads:
                task = SimpleNamespace(
                    capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
                    ocr=lambda **_k: [SimpleNamespace(name=text)],
                )
                with self.subTest(text=text):
                    self.assertEqual(shown, home_cartridge_guard._collection_shown(task))

    def test_the_page_classifier_reads_it_too(self):
        self.assertTrue(Navigator._card_menu_text("游戏卡带收藏1"))
        self.assertTrue(Navigator._card_menu_text("游戏卡珍藏集"))
        self.assertFalse(Navigator._card_menu_text("剧情游戏卡1剧情游戏卡2"))


class FieldQuickSwitchTest(unittest.TestCase):
    def _open(self, page_at=None, field_until=None, key_works=True):
        """The page comes by itself at ``page_at``; the field shows until
        ``field_until``.  (opened, seconds, keys pressed)"""
        now, keys, key_at = [0.0], [], []

        def tick(seconds):
            now[0] += seconds

        def page():
            tick(0.3)
            return (page_at is not None and now[0] >= page_at) or bool(key_at and now[0] >= key_at[0] + 0.5)

        def tap_key(key, after_sleep=0.0):
            keys.append(key)
            if key_works:
                key_at.append(now[0])
            tick(after_sleep)
            return True

        task = SimpleNamespace(sleep=tick, tap_key=tap_key, log_warning=lambda *_a: None, info_set=lambda *_a: None)
        navigator = Navigator.__new__(Navigator)
        navigator.task = task
        navigator.vision = SimpleNamespace(capture=lambda: None)
        navigator._status = lambda *_a: None
        navigator._who = lambda: "跑图"
        navigator._field_keycaps_shown = lambda frame=None: not key_at and (field_until is None or now[0] < field_until)
        navigator._ocr_keywords_in_frame = lambda *_a, **_k: (page(), "")
        with mock.patch("src.tasks.map_trade.navigator.monotonic", lambda: now[0]):
            opened = navigator._quick_switch_page_from_field()
        return opened, now[0], keys

    def test_a_press_not_taken_gets_p_after_a_few_seconds(self):
        opened, seconds, keys = self._open()
        self.assertTrue(opened)
        self.assertEqual([navigator_story.FIELD_QUICK_SWITCH_KEY], keys)
        self.assertLess(seconds, 7.0)

    def test_a_page_coming_up_by_itself_gets_no_key(self):
        for page_at, field_until in ((1.0, 1.0), (6.0, 2.0), (9.0, 2.0)):
            with self.subTest(page_at=page_at):
                opened, _seconds, keys = self._open(page_at=page_at, field_until=field_until)
                self.assertTrue(opened)
                self.assertEqual([], keys)

    def test_p_is_still_pressed_twice_at_most(self):
        opened, seconds, keys = self._open(key_works=False)
        self.assertFalse(opened)
        self.assertEqual(navigator_story.FIELD_QUICK_SWITCH_KEY_PRESSES, len(keys))
        self.assertLess(seconds, 26.0)


class GridUnderTheBoxGame(RodShopGame):
    """The shop as BUY_BOX_ROI really reads it: the grid's cells are there
    with no box open, and the box takes a moment to come."""

    BOX_COMES_AFTER = 0.8

    def click(self, x, y, *a, **k):
        before = self.box
        super().click(x, y, *a, **k)
        if self.box is not None and before is None:
            self.box_at = self.clock.t + self.BOX_COMES_AFTER

    def boxes(self, frame, roi, name):
        if self.state == "shop" and roi in (scene.BUY_BOX_ROI, scene.BUY_LINE_ROI):
            if self.box is not None and self.clock.t >= self.box_at:
                return super().boxes(frame, roi, name)
            x, y, w, h = roi
            box, self.box = self.box, None
            grid = super().boxes(frame, rods.SHOP_GRID_ROI, name)
            self.box = box
            return [b for b in grid if x <= b.x <= x + w and y <= b.y <= y + h]
        return super().boxes(frame, roi, name)


class RodBuyBoxTest(unittest.TestCase):
    def test_the_grid_alone_is_no_buy_box(self):
        x, y, w, h = scene.BUY_BOX_ROI
        grid = [b for b in _cn_reading("02_shop_buy_tab_all_owned.png") if x <= b.x <= x + w and y <= b.y <= y + h]
        for rod_id in ("rod_high_performance", "rod_classic", "rod_thread_of_fate"):
            names = rods.BY_ID[rod_id].names
            self.assertTrue(any(b.name in names for b in grid), rod_id)  # its cell is in there
        self.assertFalse(scene.buy_button_shown(grid))

    def test_the_button_counts_in_both_clients(self):
        button = SimpleNamespace(name="购买", x=1224.0, y=718.0, width=60.0, height=32.0)
        self.assertTrue(scene.buy_button_shown([button]))
        for text in ("购买成功", "购买完成"):
            self.assertFalse(scene.buy_button_shown([SimpleNamespace(name=text, x=1224.0, y=718.0, width=90.0, height=30.0)]))

    def test_every_rod_under_the_box_is_bought_and_worn(self):
        for silver, rod_id in ((6056, "rod_high_performance"), (19070, "rod_classic")):
            with self.subTest(rod_id):
                game = GridUnderTheBoxGame(Clock(), silver=silver)
                task = rod_task(game)
                with mock.patch.object(fishing, "monotonic", game.clock):
                    task.upgrade_rod()
                self.assertEqual([rod_id], game.buy_presses)
                self.assertEqual(rod_id, game.worn, task.warnings)
                self.assertEqual([], task.warnings)
                self.assertFalse(task._rod_off)


class BaitMoneyTest(unittest.TestCase):
    def _order(self, silver, have=1, low=20, high=100, rod_on=False, owned=("rod_classic",), read=None):
        task = object.__new__(fishing.FishingTask)
        task.config = {fishing.BUY_BAIT_KEY: True, fishing.BAIT_MIN_KEY: low, fishing.BAIT_MAX_KEY: high, fishing.BUY_ROD_KEY: rod_on}
        task._buy_off = task._rod_off = False
        task._rod_owned = set(owned)
        task.baits_bought = 0
        task.lines, ordered, count = [], [], [have]
        task.log_info = task.log_warning = lambda text, *_a, **_k: task.lines.append(text)
        task.info_set = lambda *_a: None
        task.next_frame = lambda: None
        task.sleep = lambda *_a: None
        task.bait_count = lambda frame=None: count[0]
        words = ((f"●{silver:,}", 850), (f"匯{have}", 1022)) if read is None else read
        task._boxes = lambda _f, roi, _n: (
            [SimpleNamespace(name=text, x=float(x), y=42.0, width=60.0, height=28.0) for text, x in words]
            if roi == scene.IDLE_COINS_ROI else []
        )
        task._back_from_shop = lambda: None

        def buy(want):
            ordered.append(want)
            if want * scene.BAIT_PRICE <= silver:
                count[0] += want
            return True

        task._buy_bait = buy
        clock = Clock()
        task.sleep = lambda s: setattr(clock, "t", clock.t + s)
        with mock.patch.object(fishing, "monotonic", clock):
            task.restock_bait()
            task.restock_bait()
        return ordered, task

    def test_enough_silver_buys_all_as_before(self):
        ordered, task = self._order(silver=40000)
        self.assertEqual([99], ordered)
        self.assertFalse(task._buy_off)

    def test_too_little_silver_buys_what_it_pays_for(self):
        ordered, task = self._order(silver=1056)  # the player's 1,056 for 99 × 300
        self.assertEqual(3, ordered[0])
        self.assertFalse(task._buy_off)

    def test_no_silver_does_not_go_to_the_shop_and_says_it_once(self):
        ordered, task = self._order(silver=250)
        self.assertEqual([], ordered)
        self.assertFalse(task._buy_off)
        self.assertEqual(1, len(task.lines), task.lines)
        self.assertIn("250", task.lines[0])

    def test_silver_saved_for_a_rod_is_left_alone(self):
        ordered, task = self._order(silver=8016, rod_on=True, owned=("rod_high_performance",))
        self.assertEqual([], ordered)
        self.assertIn("钓竿", task.lines[0])
        # every wanted rod owned: the bait may have it
        ordered, _task = self._order(silver=8016, rod_on=True)
        self.assertEqual(26, ordered[0])

    def test_the_coins_are_never_glued_to_the_bait(self):
        def read(*words):
            return scene.idle_silver([SimpleNamespace(name=t, x=float(x), y=42.0, width=60.0, height=28.0) for t, x in words])

        self.assertEqual(1056, read(("匯1", 1022), ("1,056", 860)))
        self.assertEqual(2701657, read(("2,701,657109", 1600)))  # one box, after 出航
        self.assertEqual(2702632, read(("2.702,632109", 1600)))
        self.assertEqual(850, read(("● 850", 860), ("匯9", 1022)))
        self.assertIsNone(read(("匯109", 1022), ("圓", 1690)))

    def test_silver_not_read_orders_as_before(self):
        for read in ((), (("匯1", 1022),)):  # nothing, or only the bait's own number
            with self.subTest(read=read):
                self.assertEqual(99, self._order(silver=40000, read=read)[0][0])


class BlackPictureTest(unittest.TestCase):
    def _go_home(self, back_after_anew):
        """Every look is black; ``back_after_anew``: a new capture shows 主页."""
        black = np.zeros((1080, 1920, 3), np.uint8)
        home = np.full((1080, 1920, 3), 200, np.uint8)
        now, closed, lines = [0.0], [], []
        shown = lambda: home if closed and back_after_anew else black
        vision = SimpleNamespace(
            capture=shown, match=lambda *_a: None, passes=lambda *_a: False, click_client=lambda *_a, **_k: None
        )

        class FakeNavigator:
            def __init__(self, _task, _vision):
                self.vision = vision

            def _home_confirmation_signals(self, frame):
                return (frame is home, 0, 0.0, "")

            def classify(self):
                return ScreenState.HOME if shown() is home else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def tick(seconds=0.0):
            now[0] += max(0.05, float(seconds))

        capture = SimpleNamespace(close=lambda: closed.append(now[0]))
        task = SimpleNamespace(
            config={},
            executor=SimpleNamespace(device_manager=SimpleNamespace(capture_method=capture)),
            info_set=lambda *_a: None,
            log_info=lambda text, *_a, **_k: lines.append(text),
            log_warning=lambda text, *_a, **_k: lines.append(text),
            sleep=tick,
            operate_click=lambda *_a, after_sleep=0.0, **_k: tick(after_sleep),
            tap_key=lambda _key, after_sleep=0.0: tick(after_sleep) or True,
            tap_escape=lambda after_sleep=0.0: tick(after_sleep) or True,
            release_move_keys=lambda after_sleep=0.0: tick(after_sleep),
        )

        def clock():
            now[0] += 0.01
            return now[0]

        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=lambda *a, **k: [])),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_leave_story", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "monotonic", clock),
        ):
            reached = recovery.recover_to_home(task)
        return reached, now[0], closed, lines, task

    def test_a_new_capture_brings_the_picture_back(self):
        reached, seconds, closed, _lines, _task = self._go_home(back_after_anew=True)
        self.assertTrue(reached)
        self.assertEqual(1, len(closed))
        self.assertLess(seconds, 110)

    def test_black_for_good_stops_with_the_reason(self):
        reached, seconds, closed, lines, task = self._go_home(back_after_anew=False)
        self.assertFalse(reached)
        self.assertEqual(1, len(closed))
        self.assertLess(seconds, 215)  # was ~9 min
        self.assertIn("一直是黑的", task._recovery_why)
        self.assertTrue(any("游戏关掉重开" in line for line in lines))


class BaitCountOnceTest(unittest.TestCase):
    """The bar shows 123; read 1231 at all 10 looks on the 4K clone."""

    def _read(self, *boxes):
        task = fishing.FishingTask.__new__(fishing.FishingTask)
        task._boxes = lambda *_a: [
            SimpleNamespace(name=name, x=x, y=y, width=width, height=height) for name, x, y, width, height in boxes
        ]
        return task.bait_count("frame")

    def test_a_digit_read_again_inside_the_number_does_not_count(self):
        self.assertEqual(123, self._read(("123", 1048, 45, 41, 22), ("1", 1050, 46, 9, 20)))
        self.assertEqual(123, self._read(("1", 1054, 46, 10, 20), ("123", 1046, 45, 45, 22)))
        self.assertEqual(12, self._read(("12", 1048, 45, 28, 22), ("1", 1050, 46, 9, 20)))

    def test_the_real_bar(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[:100, 780:1140] = cv2.imread(str(BAIT_BAR))
        vision = navigator_with_real_ocr().vision
        task = fishing.FishingTask.__new__(fishing.FishingTask)
        raw = []

        def boxes(picture, roi, name):
            x, y, w, h = roi
            got = vision.ocr_boxes(picture, name, relative_roi=(x / 1920, y / 1080, (x + w) / 1920, (y + h) / 1080))
            raw.append([(box.name, box.x, box.width) for box in got])
            return got

        task._boxes = boxes
        self.assertEqual(123, task.bait_count(frame), raw)

    def test_words_beside_each_other_or_on_another_line_stay(self):
        def boxes(*items):
            return [SimpleNamespace(name=n, x=x, y=y, width=w, height=20) for n, x, y, w in items]

        for kept in (
            boxes(("11", 1000, 40, 20), ("1", 1030, 40, 9)),
            boxes(("10个", 1000, 40, 60), ("1", 1010, 80, 9)),
            boxes(("1", 1000, 40, 9), ("1", 1000, 40, 9)),
            [],
        ):
            self.assertEqual(kept, scene.outer_boxes(kept))


class ClosedCaptureStartsAgainTest(unittest.TestCase):
    """4K clone 2026-12-26: the capture was dropped to make a new one, and
    ok-script asks only a connected() capture for a picture: 54 s without
    one, until the next click started it."""

    class Capture:
        def __init__(self, pool="pool", starts=True):
            self.frame_pool, self.starts, self.log = pool, starts, []

        def close(self):
            self.log.append("close")
            self.frame_pool = None

        def start_or_stop(self):
            self.log.append("start")
            if self.starts:
                self.frame_pool = "new pool"
            return self.starts

    def _task(self, capture):
        task = BaseBD2Task.__new__(BaseBD2Task)
        task._executor = SimpleNamespace(device_manager=SimpleNamespace(capture_method=capture))
        task.log_info = lambda *_a, **_k: None
        return task

    def test_the_new_capture_runs_at_once(self):
        capture = self.Capture()
        recovery._capture_anew(self._task(capture))
        self.assertEqual(["close", "start"], capture.log)
        self.assertEqual("new pool", capture.frame_pool)

    def test_a_silent_capture_is_started_again_by_itself(self):
        from ok.device.capture_methods import windows_graphics as ok_wgc

        from src.compat import windows_graphics

        capture = self.Capture()
        capture.exit_event = SimpleNamespace(is_set=lambda: False)
        capture.last_frame_time = capture._ok_bd2_pull_started = 0.0
        stubs = {"ok.device.capture_methods.windows_graphics": ok_wgc}
        with mock.patch.dict("sys.modules", stubs), mock.patch.object(windows_graphics, "pull_frame", lambda *_a: None):
            self.assertIsNone(windows_graphics.pull_do_get_frame(capture))
        self.assertEqual(["start", "close", "start"], capture.log)
        self.assertEqual("new pool", capture.frame_pool)

    def test_a_wait_for_a_picture_starts_a_closed_capture(self):
        capture = self.Capture(pool=None)
        task = self._task(capture)
        task._picture_can_come = lambda: True
        task.next_frame = lambda: "picture" if capture.frame_pool else None
        with mock.patch("src.utils.game_size.keep_fixed", lambda _task: False):
            self.assertEqual("picture", task._next_picture())
        self.assertEqual(["start"], capture.log)

    def test_a_running_capture_or_another_kind_is_left_alone(self):
        capture = self.Capture()
        self._task(capture)._start_closed_capture()
        self.assertEqual([], capture.log)
        for other in (None, SimpleNamespace(), SimpleNamespace(frame_pool=None)):
            self._task(other)._start_closed_capture()


if __name__ == "__main__":
    unittest.main()
