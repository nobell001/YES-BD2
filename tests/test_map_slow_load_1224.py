"""YES-BD2 #180 (v0.6.2 简中, 桌面分身): 角色卡3's loading screen stood at
「0%」 for 84 s (4-5 s the day before).  The stuck guard's 45 s ended the whole
每周跑图 with no card run, while the game was in the field 40 s later; the
summary said 「停在：快速切换没反应，补点一次」, the step before.

A screen that stands still now costs the card (map run) or the NPC (steal) it
was on: 主页, once more, then the next ones.
"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.tasks.map_trade import collector as collector_module
from src.tasks.map_trade.card_status import CollectionCardSelectionOutcome, CollectionCardSelectionResult
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.navigator_story import StoryCardNavigationMixin
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.tasks.steal.with_map_run import StealAlongMapRun
from src.utils.frozen_screen import FrozenScreen, FrozenWatch, ItemTooLong
from tests.test_steal_week_check_1216 import ALL, runner_where
from tests.test_steal_with_map_run import FakeNav, RecordDir

WHY = "画面停在「0%」45 秒没有结束（可能网络或电脑比较慢）"
CARDS = ("Q_cp1", "Q_cp2", "Q_cp3")


def _still():
    raise FrozenScreen(WHY)


class MapRunTest(unittest.TestCase):
    def run_cards(self, slow, *, home=True):
        """``slow``: card id -> how many of its entries stand still."""
        slow = dict(slow)
        entered, warnings = [], []
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json", lambda: datetime(2026, 12, 24, 19, tzinfo=UTC_PLUS_8)
            )
            task = SimpleNamespace(
                config={"卡带单步重试次数": 1},
                log_warning=lambda message, *_a, **_k: warnings.append(message),
                log_info=lambda *_a, **_k: None,
                info_set=lambda *_a: None,
                capture_frame=lambda: None,
                _frozen_watch=FrozenWatch(),
            )

            def select(card_id, **_k):
                entered.append(card_id)
                if slow.get(card_id, 0):
                    slow[card_id] -= 1
                    task._frozen_watch.fired = True
                    raise FrozenScreen(WHY)
                if task._frozen_watch.fired:
                    raise FrozenScreen()  # a fired watch raises at every look
                return CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.VISUALLY_COMPLETE,
                    NavigationResult(True, ScreenState.CARD_MENU, ""),
                )

            navigator = SimpleNamespace(
                no_circle_frame=None,
                select_collection_card=select,
                return_home=lambda: NavigationResult(home, ScreenState.HOME, "" if home else "没认出主页"),
            )
            collector = Collector(task, object(), navigator, progress)
            with (
                mock.patch.object(collector_module, "COLLECTABLE_CARDS", tuple(CARD_BY_ID[c] for c in CARDS)),
                mock.patch("src.tasks.problem_report.note_skip", lambda *_a, **_k: None),
                mock.patch("src.tasks.problem_report.note_stuck", lambda *_a: None),
                mock.patch("src.tasks.problem_report.forget_skip", lambda: None),
                mock.patch("src.tasks.recovery.recover_to_home", lambda *_a: home),
            ):
                result = collector.run()
        return result, entered, warnings

    def test_one_slow_load_is_entered_again_and_the_run_is_whole(self):
        result, entered, warnings = self.run_cards({"Q_cp1": 1})
        self.assertEqual(["Q_cp1", "Q_cp1", "Q_cp2", "Q_cp3"], entered)
        self.assertTrue(result.success, result.message)
        self.assertTrue(any(WHY in line for line in warnings))

    def test_a_card_that_never_loads_is_named_and_the_others_run(self):
        result, entered, _warnings = self.run_cards({"Q_cp2": 9})
        self.assertEqual(["Q_cp1", "Q_cp2", "Q_cp2", "Q_cp3"], entered)
        self.assertFalse(result.success)
        self.assertIn("角色卡2", result.message)
        self.assertIn("停在「0%」45 秒", result.message)

    def test_no_way_home_stops_the_run(self):
        result, entered, _warnings = self.run_cards({"Q_cp1": 1}, home=False)
        self.assertEqual(["Q_cp1"], entered)
        self.assertIn("回不到主页", result.message)

    def test_an_item_over_its_time_ends_it(self):
        collector = object.__new__(Collector)
        with mock.patch.object(Collector, "_collect_cards", side_effect=ItemTooLong("超时")):
            collector.progress = SimpleNamespace(
                load=lambda: SimpleNamespace(weekly_key="", weekly_collection_complete=False),
                forget_unproven_depletion=lambda: None,
                game_used_up=lambda _name: False,
            )
            collector.task = SimpleNamespace(config={})
            collector.navigator = None
            with mock.patch.object(collector_module.account_check, "records_from_other_account", lambda *_a: False):
                with self.assertRaises(ItemTooLong):
                    collector._run_collection()

    def test_the_summary_names_the_card_that_is_loading(self):
        said = []
        nav = object.__new__(type("Nav", (StoryCardNavigationMixin,), {}))
        result = SimpleNamespace(center=(453, 897), score=1.0, pixel_score=1.0, zncc_score=1.0)
        badge = SimpleNamespace(best=SimpleNamespace(result=result), margin=1.0, ocr_number=3)
        nav._confirm_story_badge_before_click = lambda *_a: (SimpleNamespace(shape=(1080, 1920, 3)), badge)
        nav._status = lambda key, text: said.append((key, text))
        nav.vision = SimpleNamespace(click_client=lambda *_a, **_k: None)
        nav._wait_for_story_sandbox = lambda _number: _still()
        with self.assertRaises(FrozenScreen):
            nav._enter_located_story_card(SimpleNamespace(card=CARD_BY_ID["Q_cp3"], frame=None, badge=badge))
        self.assertEqual(("当前阶段", "进入角色卡3，等载入"), said[-1])


class StealTest(RecordDir):
    def _runner(self, slow, visited, *, away=False):
        slow = dict(slow)
        nav = FakeNav()
        select = nav.select_card

        def select_card(card_id):
            if slow.get(card_id, 0):
                slow[card_id] -= 1
                nav.entered.append(card_id)
                raise FrozenScreen(WHY)
            return select(card_id)

        nav.select_card = select_card
        state = {name: "away" if away else "free" for name in ALL}
        runner, logs = runner_where(state, visited, nav)
        runner._open_card_page_in_field = lambda: None
        return runner, nav, logs

    def run_steal(self, runner, home=True):
        with (
            mock.patch("src.tasks.problem_report.note_stuck", lambda *_a: None),
            mock.patch("src.tasks.recovery.recover_to_home", lambda *_a: home),
        ):
            return runner.run()

    def test_one_slow_cartridge_is_entered_again_and_all_are_visited(self):
        visited = []
        runner, nav, _logs = self._runner({"Q_sp1": 1}, visited)
        result = self.run_steal(runner)
        self.assertEqual(["Q_sp1", "Q_sp1"], nav.entered[:2])
        self.assertEqual(sorted(ALL), sorted(visited))
        self.assertTrue(result.success, result.message)

    def test_a_still_screen_beside_an_npc_costs_him_only(self):
        visited = []
        runner, _nav, _logs = self._runner({}, visited)
        steal_from, bad = runner.steal_from, ALL[2]
        runner.steal_from = lambda npc: _still() if npc.name == bad else steal_from(npc)
        result = self.run_steal(runner)
        self.assertEqual(sorted(set(ALL) - {bad}), sorted(visited))
        self.assertFalse(result.success)
        self.assertIn(WHY, result.message)

    def test_no_way_home_names_the_rest(self):
        visited = []
        runner, nav, _logs = self._runner({"Q_sp1": 1}, visited)
        nav.return_home = lambda: NavigationResult(False, ScreenState.UNKNOWN, "没认出主页")
        result = self.run_steal(runner, home=False)
        self.assertEqual([], visited)
        self.assertEqual(len(ALL), len(result.outcomes))

    def test_steal_along_the_map_run_does_not_leave_a_fired_watch(self):
        logs = []
        watch = FrozenWatch()
        watch.fired = True
        task = SimpleNamespace(log_warning=logs.append, _frozen_watch=watch)
        along = StealAlongMapRun(task, None, None, runner=SimpleNamespace(steal_card=lambda _c: _still()))
        with mock.patch("src.tasks.problem_report.note_stuck", lambda *_a: None):
            along.in_town("Q_sp1")
        self.assertFalse(task._frozen_watch.fired)
        self.assertIn(WHY, logs[0])
        over = SimpleNamespace(steal_card=mock.Mock(side_effect=ItemTooLong("超时")))
        with self.assertRaises(ItemTooLong):
            StealAlongMapRun(task, None, None, runner=over).in_town("Q_sp1")


if __name__ == "__main__":
    unittest.main()
