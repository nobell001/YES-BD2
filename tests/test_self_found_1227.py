"""More trouble the players' logs show but nobody reported (2026-12-27, Leo
「還有甚麼可以改善優化的你要自己去抓問題」).

* A game window of 1918x1078 counted as 1080p and was left that way: the
  传送页's icon was missed 807 times out of 807 and 每周跑图 failed in chapters
  1 and 4-10 (YES-BD2 #171's log of 12-21).
* 角色卡3 「区域地图上点禁闭室出口没有反应」: that card's ≡ menu had no 艾琳, its
  main story is not cleared, but the report did not say so (#183, 12-24).
* 自动钓鱼 counted a fish as got away when 「已耗尽体力」 came up, though the
  result card followed 33 times out of 35 (#184, 12-23/24); and a result card
  slow to go left no time for the HUD, so the run left for 主页.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import FishingTask as fishing
from src.tasks.map_trade import collector
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_sandbox import STORY_NOT_CLEARED, story_not_cleared_failure
from src.utils import game_size, player_fix
from tests.test_fishing_task import Clock, FakeGame, fake_task
from tests.test_game_size import Clock as SizeClock
from tests.test_game_size import PutBack, Recorder, executor, remembering, reset
from tests.test_page_lookalikes import navigator_with_real_ocr

PAGES = Path(__file__).parent / "fixtures" / "map_trade" / "map_pages"


class TwoPixelsOffTest(unittest.TestCase):
    def setUp(self):
        reset()
        game_size._last_failed_square["at"] = 0.0
        self.addCleanup(reset)

    def _resize(self, found, gives=None, why=""):
        calls = []

        def resize(_executor, target=game_size.FIX_SIZE):
            calls.append(target)
            if why:
                return why
            size = gives or target
            found.device_manager.capture_method.width = size[0]
            found.device_manager.capture_method.height = size[1]
            game_size._to_restore.clear()
            game_size._to_restore.update(
                id=next(game_size._restore_ids), manager=found.device_manager,
                result="the window before", borderless=False,
            )
            return ""

        resize.calls = calls
        return resize

    def _run(self, size, resize_kw=None, full=False):
        found = executor(*size)
        resize = self._resize(found, **(resize_kw or {}))
        task, clock, put_back, during = Recorder(found), SizeClock(), PutBack(), []
        with mock.patch.object(game_size, "fills_screen", lambda _e: full):
            with game_size.fixed_for_run(
                task, restore=put_back, resize=resize, sleep=clock.sleep, monotonic=clock
            ):
                during.append(game_size.current_size(found))
        return task, resize, put_back, during[0]

    def test_the_players_window_is_made_exactly_1080p_and_given_back(self):
        task, resize, put_back, during = self._run((1918, 1078))
        self.assertEqual([(1920, 1080)], resize.calls)
        self.assertEqual((1920, 1080), during)
        self.assertEqual(1, len(put_back.entries))
        self.assertIn("1918×1078", task.infos[0][0])
        self.assertEqual([], task.warnings)  # nothing for the player to do

    def test_each_size_goes_to_the_one_it_misses(self):
        for size, target in (((2558, 1438), (2560, 1440)), ((3839, 2160), (3840, 2160))):
            with self.subTest(size=size):
                reset()
                self.assertEqual([target], self._run(size)[1].calls)

    def test_exact_sizes_are_not_touched(self):
        for size in game_size.SUPPORTED_SIZES:
            with self.subTest(size=size):
                task, resize, put_back, _during = self._run(size)
                self.assertEqual([], resize.calls)
                self.assertEqual([], put_back.entries)
                self.assertEqual({}, task.info)

    def test_the_games_own_full_screen_is_left_alone(self):
        self.assertEqual([], self._run((2558, 1440), full=True)[1].calls)

    def test_a_window_that_cannot_be_changed_runs_on_without_a_warning(self):
        task, resize, _put_back, during = self._run((1918, 1078), {"why": "游戏窗口已最小化"})
        self.assertEqual((1918, 1078), during)
        self.assertEqual([], task.warnings)
        self.assertIn("游戏窗口已最小化", task.infos[0][0])
        # ... nor tried again for every item of 一键日常.
        self.assertEqual([], self._run((1918, 1078))[1].calls)

    def test_a_size_that_does_not_take_is_given_back(self):
        task, _resize, put_back, _during = self._run((1918, 1078), {"gives": (1919, 1079)})
        self.assertEqual([], task.warnings)
        self.assertIn("1919×1079", task.infos[0][0])
        self.assertEqual(1, len(put_back.entries))

    def test_why_it_matters_the_teleport_page_icon(self):
        # A real 传送页 drawn two pixels smaller: found at 1920x1080, not at
        # 1918x1078 (cubic, the sharper of the two ways to shrink it).
        nav = navigator_with_real_ocr()
        frame = cv2.imread(str(PAGES / "ruins_front_teleport_page_cn_4k_clone_1080.jpg"))
        self.assertEqual("direct_teleport", nav._detect_map_page_mode(frame).mode.value)
        small = cv2.resize(frame, (1918, 1078), interpolation=cv2.INTER_CUBIC)
        self.assertEqual("unknown", nav._detect_map_page_mode(small).mode.value)


class DeadExitTest(unittest.TestCase):
    """角色卡3: 地下秘密拍卖场 -> 禁闭室."""

    MENU = "旅馆 商店 探索告示板"

    def setUp(self):
        self.card = CARD_BY_ID["Q_cp3"]
        self.town, self.auction, self.cell = self.card.targets[:3]

    def _navigator(self, nav_failure):
        header = "战斗Ⅰ地下秘密拍卖场"
        vision = SimpleNamespace(
            capture=lambda: SimpleNamespace(shape=(1440, 2560, 3)),
            click_client=lambda *_a, **_k: None,
            simplify=lambda text: text,
            ocr_text=lambda *_a, **_k: "",
            ocr_boxes=lambda *_a, **_k: [],
        )
        task = SimpleNamespace(sleep=lambda *_a: None, info_set=lambda *_a: None, log_info=lambda *_a: None)
        navigator = Navigator(task, vision)
        navigator._status = lambda *_a: None
        navigator.ensure_small_minimap = lambda: True
        navigator._open_field_map = lambda: header
        navigator._field_map_header = lambda: header
        navigator._close_field_map = lambda: None
        navigator._confirm_exit_walk_question = lambda _here: False

        def trip(*_entries):
            navigator._nav_failure = nav_failure
            return None if nav_failure else "艾琳"

        navigator._travel_via_nav_menu = trip
        navigator.current_collection_target = lambda _card: self.town.key
        return navigator

    def _walk(self, navigator):
        with mock.patch("src.tasks.map_trade.navigator_sandbox.WALK_LABEL_KNOWN_READ_TIMEOUT", 0):
            return navigator._walk_to_collection_map(self.card, self.auction, self.cell)

    def test_no_erin_on_this_card_leads_the_reason(self):
        navigator = self._navigator(story_not_cleared_failure(self.MENU))
        self.assertFalse(navigator._npc_trip_reached(self.card, "艾琳", self.town))
        result = self._walk(navigator)
        self.assertFalse(result.success)
        self.assertTrue(result.message.startswith(STORY_NOT_CLEARED), result.message)
        self.assertIn("区域地图上点禁闭室出口没有反应", result.message)

    def test_other_causes_keep_the_old_words(self):
        for failure in ("", "没按到小地图的≡按钮：-"):
            with self.subTest(failure=failure):
                navigator = self._navigator(failure)
                navigator._npc_trip_reached(self.card, "艾琳", self.town)
                self.assertEqual("区域地图上点禁闭室出口没有反应", self._walk(navigator).message)

    def test_another_cards_menu_says_nothing_about_this_one(self):
        navigator = self._navigator(story_not_cleared_failure(self.MENU))
        navigator._npc_trip_reached(CARD_BY_ID["Q_cp2"], "艾琳", CARD_BY_ID["Q_cp2"].targets[0])
        self.assertNotIn(STORY_NOT_CLEARED, self._walk(navigator).message)

    def test_the_note_names_the_card_and_the_map(self):
        reasons = {
            "Q_cp2": f"回主城失败（{story_not_cleared_failure(self.MENU)}；人不在传送阵上）",
            "Q_cp3": f"前往禁闭室失败（{STORY_NOT_CLEARED}（≡菜单里没有艾琳，主线通关后才会出现）；"
                     "区域地图上点禁闭室出口没有反应）",
        }
        note = collector._story_not_cleared_note([CARD_BY_ID["Q_cp2"], self.card], reasons)
        self.assertTrue(player_fix.is_fix(note))
        self.assertIn("角色卡2的≡菜单里没有艾琳（主线通关后才会出现），人不在传送阵旁时工具没路回主城", note)
        self.assertIn("角色卡3的≡菜单里没有艾琳（主线通关后才会出现），去禁闭室的出口点了没反应", note)
        self.assertEqual(1, note.count("工具没路回主城"))


class FishAfterNoticeTest(unittest.TestCase):
    def _fish(self, **kw):
        clock = Clock()
        game = FakeGame(clock, **kw)
        task = fake_task(game, clock, count=3, home=False)
        with mock.patch.object(fishing, "monotonic", clock):
            self.assertTrue(task.run(), task.info.get("状态"))
        return task, game, clock() - 100.0

    def test_a_card_after_the_notice_is_a_catch(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                task, game, _took = self._fish(refused_fish=(1,), notice_then="card", traditional=traditional)
                self.assertEqual(1, game.notices_closed)
                self.assertEqual((3, 3, 0), (task.rounds, task.caught, task.escaped))
                self.assertEqual(0, task.recoveries)

    def test_the_bar_back_after_the_notice_is_played_on(self):
        task, game, _took = self._fish(refused_fish=(1,), notice_then="bar", traditional=False)
        self.assertEqual(1, game.notices_closed)
        self.assertEqual((3, 3, 0), (task.rounds, task.caught, task.escaped))

    def test_no_card_after_the_notice_still_got_away(self):
        task, _game, took = self._fish(refused_fish=(1,), traditional=False)
        self.assertEqual((3, 2, 1), (task.rounds, task.caught, task.escaped))
        self.assertLess(took, 60.0)

    def test_a_card_slow_to_go_leaves_time_for_the_hud(self):
        clock = Clock()
        game = FakeGame(clock, start="result", card_taps=fishing.RESULT_CLOSE_TRIES + 6, traditional=False)
        task = fake_task(game, clock)
        with mock.patch.object(fishing, "monotonic", clock):
            self.assertEqual("idle", task.settle_idle())


if __name__ == "__main__":
    unittest.main()
