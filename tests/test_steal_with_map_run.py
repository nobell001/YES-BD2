"""跑图时顺便偷窃 (Leo 2026-12-06 「跑圖結合偷竊」「也可以讓用戶選擇單獨偷竊」).

With the switch on, 每周跑图 steals a card's NPCs during its town visit,
then visits the NPCs of the cards it did not enter; 每周偷窃 stays its own
item, and inside 一键日常 it is not run on top.  Which NPCs are done this
week is written only after the game showed it (every steal card has its
time): the live 繁中 (2K 桌面分身 11-24) and 简中 (4K 12-05) "all used"
panels are both run through it below.
"""

from __future__ import annotations

import tempfile
import unittest
from collections import ChainMap
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ok.task.exceptions import TaskDisabledException

from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SkillExecutionResult
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.tasks.steal import panel as screen
from src.tasks.steal import week_record, with_map_run
from src.tasks.steal.runner import NpcOutcome, StealRunner
from src.tasks.steal.targets import TARGETS, known_targets
from tests.helpers.map_trade import _seed_action_records
from tests.test_steal import CN_NPC_FRAMES, Scripted, cn_live, make_runner, tw

SUNDAY = datetime(2026, 12, 6, 20, 0, tzinfo=UTC_PLUS_8)
MONDAY_BEFORE_8 = datetime(2026, 12, 7, 7, 59, tzinfo=UTC_PLUS_8)
MONDAY_AFTER_8 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC_PLUS_8)


def target(name: str):
    return next(each for each in TARGETS if each.name == name)


class RecordDir(unittest.TestCase):
    """Every test writes its week record into a temp folder."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = Path(self._dir.name) / "steal_week.json"
        patcher = mock.patch.object(week_record, "_path", lambda: self.path)
        patcher.start()
        self.addCleanup(patcher.stop)


class WeekRecordTest(RecordDir):
    def test_done_names_kept_for_the_game_week(self):
        week_record.mark_done("好奇青年", now=SUNDAY)
        week_record.mark_done("客栈客人", now=SUNDAY)
        self.assertEqual({"好奇青年", "客栈客人"}, week_record.done_names(now=SUNDAY))
        # The game week ends Monday 08:00 (UTC+8): 「16:50」 left at 15:09 on Sunday.
        self.assertEqual({"好奇青年", "客栈客人"}, week_record.done_names(now=MONDAY_BEFORE_8))
        self.assertEqual(set(), week_record.done_names(now=MONDAY_AFTER_8))

    def test_new_week_starts_a_new_list(self):
        week_record.mark_done("好奇青年", now=SUNDAY)
        week_record.mark_done("客栈客人", now=MONDAY_AFTER_8)
        self.assertEqual({"客栈客人"}, week_record.done_names(now=MONDAY_AFTER_8))

    def test_missing_or_broken_file_is_nothing_done(self):
        self.assertEqual(set(), week_record.done_names(now=SUNDAY))
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(set(), week_record.done_names(now=SUNDAY))
        self.path.write_text('["好奇青年"]', encoding="utf-8")
        self.assertEqual(set(), week_record.done_names(now=SUNDAY))


class RecordedOnlyWhenTheGameShowsDoneTest(RecordDir):
    """steal_and_record writes the name only when the panel read says done."""

    def record_from_panel(self, name: str, boxes) -> NpcOutcome:
        runner = make_runner(Scripted([]))
        runner.look_panel = lambda frame=None: screen.read_panel(boxes)

        def steal_from(npc):
            outcome = NpcOutcome(npc)
            runner.steal_all(npc, outcome)
            return outcome

        runner.steal_from = steal_from
        return runner.steal_and_record(target(name))

    def test_traditional_all_used_panel_is_recorded(self):
        outcome = self.record_from_panel(
            "好奇青年", tw("48_card1_youth_all_used", screen.PANEL_RECT)
        )
        self.assertTrue(outcome.done, outcome.why)
        self.assertIn("好奇青年", week_record.done_names())

    def test_simplified_all_used_panel_is_recorded(self):
        name, _f, _popup, _res, all_used, _gold = CN_NPC_FRAMES[4]  # 坠入爱河的青年
        outcome = self.record_from_panel(name, cn_live(all_used, "panel"))
        self.assertTrue(outcome.done, outcome.why)
        self.assertIn(name, week_record.done_names())

    def test_not_reached_is_not_recorded(self):
        runner = make_runner(Scripted([]))
        runner.steal_from = lambda npc: NpcOutcome(npc, why="没走到他旁边")
        runner.steal_and_record(target("好奇青年"))
        self.assertEqual(set(), week_record.done_names())


class FakeNav:
    def __init__(self, screen=ScreenState.HOME, page_opens=True):
        self.entered: list[str] = []
        self.homes = 0
        self.screen = screen
        self.page_opens = page_opens
        self.pages: list[ScreenState] = []

    def classify(self):
        return self.screen

    def open_story_quick_switcher_from_sandbox(self, *, sandbox_already_confirmed=False):
        self.pages.append(self.screen)
        if isinstance(self.page_opens, Exception):
            raise self.page_opens
        return SimpleNamespace(success=self.page_opens, message="没打开")

    def select_card(self, card_id):
        self.entered.append(card_id)
        return SimpleNamespace(success=True, message="")

    def return_home(self):
        self.homes += 1


def runner_with(visited: list[str], nav=None) -> StealRunner:
    task = SimpleNamespace(
        info=dict(),
        log_info=lambda *a, **k: None,
        log_warning=lambda *a, **k: None,
        sleep=lambda s: None,
    )
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    runner = StealRunner(task, SimpleNamespace(), nav or FakeNav())

    def steal_from(npc):
        visited.append(npc.name)
        return NpcOutcome(npc, done=True)

    runner.steal_from = steal_from
    return runner


class StealCardTest(RecordDir):
    def test_only_that_cards_npcs_not_done_yet(self):
        week_record.mark_done("无聊收集狂大叔")
        visited: list[str] = []
        runner = runner_with(visited)
        runner.steal_card("Q_sp1")
        card1 = [t.name for t in known_targets() if t.card_id == "Q_sp1"]
        self.assertEqual([name for name in card1 if name != "无聊收集狂大叔"], visited)
        self.assertEqual([], runner.nav.entered, "the map run already entered the card")
        self.assertTrue(set(card1) <= week_record.done_names())

    def test_card_without_steal_npcs_does_nothing(self):
        visited: list[str] = []
        runner_with(visited).steal_card("Q_sp9")
        self.assertEqual([], visited)


class CatchUpTest(RecordDir):
    def test_visits_only_the_npcs_left(self):
        for each in known_targets():
            if each.card_number <= 7:
                week_record.mark_done(each.name)
        visited: list[str] = []
        nav = FakeNav()
        result = runner_with(visited, nav).catch_up()
        card8 = [t.name for t in known_targets() if t.card_number == 8]
        self.assertEqual(card8, visited)
        self.assertEqual(["Q_sp8"], nav.entered)
        self.assertTrue(result.success, result.message)

    def test_next_chapter_from_the_field_without_going_home(self):
        nav = FakeNav(ScreenState.SANDBOX)
        runner_with([], nav).catch_up()
        self.assertEqual(["Q_sp1", "Q_sp8"], nav.entered)
        self.assertEqual(2, len(nav.pages), "the card page opened once per chapter, in the field")

    def test_run_of_its_own_starts_by_home(self):
        nav = FakeNav(ScreenState.SANDBOX)
        runner_with([], nav).run()
        self.assertEqual(["Q_sp1", "Q_sp8"], nav.entered)
        self.assertEqual(1, len(nav.pages), "only between chapters")

    def test_not_in_a_field_leaves_it_to_select_card(self):
        for where in (ScreenState.HOME, ScreenState.CARD_MENU, ScreenState.UNKNOWN):
            nav = FakeNav(where)
            visited: list[str] = []
            runner_with(visited, nav)._visit(known_targets()[:1], in_field=True)
            self.assertEqual([], nav.pages, where)
            self.assertEqual(1, len(visited))

    def test_card_page_not_opening_still_enters_the_chapter(self):
        for opens in (False, RuntimeError("读图失败")):
            nav = FakeNav(ScreenState.SANDBOX, page_opens=opens)
            visited: list[str] = []
            runner_with(visited, nav)._visit(known_targets()[:1], in_field=True)
            self.assertEqual(["Q_sp1"], nav.entered)
            self.assertEqual(1, len(visited))

    def test_all_done_visits_nothing(self):
        for each in known_targets():
            week_record.mark_done(each.name)
        visited: list[str] = []
        nav = FakeNav()
        result = runner_with(visited, nav).catch_up()
        self.assertTrue(result.success)
        self.assertEqual([], visited)
        self.assertEqual([], nav.entered)

    def test_standalone_run_ignores_the_record(self):
        """每周偷窃 alone: the game decides (a done NPC shows it in seconds)."""
        for each in known_targets():
            week_record.mark_done(each.name)
        visited: list[str] = []
        runner = runner_with(visited)

        def steal_from(npc):  # free cards everywhere: the week is not done
            visited.append(npc.name)
            return NpcOutcome(npc, stolen=1, done=True, had_free=True)

        runner.steal_from = steal_from
        runner.run()
        self.assertEqual([t.name for t in known_targets()], visited)


class AlongMapRunTest(unittest.TestCase):
    def make(self, steal_card):
        warnings = []
        task = SimpleNamespace(log_warning=lambda msg, **k: warnings.append(msg))
        runner = SimpleNamespace(steal_card=steal_card, catch_up=lambda: "caught up")
        return with_map_run.StealAlongMapRun(task, None, None, runner=runner), warnings

    def test_steal_cards_only(self):
        seen = []
        along, _ = self.make(seen.append)
        for card_id in ("Q_sp1", "Q_sp9", "Q_ep2", "Q_sp8"):
            along.in_town(card_id)
        self.assertEqual(["Q_sp1", "Q_sp8"], seen)

    def test_a_steal_error_never_stops_the_map_run(self):
        def boom(card_id):
            raise RuntimeError("panel gone")

        along, warnings = self.make(boom)
        along.in_town("Q_sp5")
        self.assertEqual(1, len(warnings))
        self.assertIn("继续跑图", warnings[0])

    def test_stop_and_player_take_over_still_stop(self):
        def stop(card_id):
            raise TaskDisabledException()

        along, _ = self.make(stop)
        with self.assertRaises(TaskDisabledException):
            along.in_town("Q_sp5")

    def test_switch_is_off_by_default(self):
        self.assertFalse(with_map_run.wanted({}))
        self.assertFalse(with_map_run.wanted(None))
        self.assertTrue(with_map_run.wanted({with_map_run.STEAL_IN_MAP_RUN_KEY: True}))


class CollectorHookTest(unittest.TestCase):
    """The steal goes in the card's town visit (Leo 「你還要考量到結合跑圖的路線」):
    after the town's presses, before leaving for the next map; at the end
    when the route ends in the town.  No extra trip to the town."""

    def run_card(self, card_id, language, hook, *, start="town"):
        seen: list[str] = []
        card = CARD_BY_ID[card_id]
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 6, 21, 0, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            task = SimpleNamespace(
                config={"卡带单步重试次数": 2, "游戏语言": language},
                log_warning=lambda *_a, **_k: None,
                info_set=lambda key, value: None,
            )

            def select(card_id, *, enter_visually_complete):
                seen.append("enter")
                return CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.ENTERED,
                    NavigationResult(True, ScreenState.SANDBOX),
                )

            def where(card):
                return card.targets[0 if start == "town" else -1].key

            def advance(card_id, current, target):
                seen.append(f"go {target.key}")
                return NavigationResult(True, ScreenState.SANDBOX)

            def use_actions(actions, *, card_id, map_role):
                seen.append(f"skills {map_role.value}")
                _seed_action_records(progress, card_id, map_role.value)
                return SkillExecutionResult(True)

            navigator = SimpleNamespace(
                select_collection_card=select,
                current_collection_target=where,
                prepare_collection_main_area=lambda card_id, **_k: NavigationResult(
                    True, ScreenState.SANDBOX
                ),
                advance_collection_map=advance,
                return_home=lambda: NavigationResult(True, ScreenState.HOME),
                open_story_quick_switcher_from_sandbox=lambda **_k: NavigationResult(
                    True, ScreenState.CARD_MENU
                ),
                inspect_collection_card_completion=lambda card_id: CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.VISUALLY_COMPLETE,
                    NavigationResult(True, ScreenState.CARD_MENU),
                ),
            )
            collector = Collector(task, object(), navigator, progress)
            collector._absorb_used_up = lambda **_k: None
            collector._ensure_search = lambda **_k: None
            collector._use_actions = use_actions
            collector._suppress_first = lambda *_a, **_k: SkillExecutionResult(True)
            if hook:
                collector.steal_in_town = lambda cid: seen.append(f"steal {cid}")
            with mock.patch("src.tasks.map_trade.collector.COLLECTABLE_CARDS", (card,)):
                result = collector.run()
        return card, result, seen

    def test_steal_after_the_town_presses_before_the_next_map(self):
        for language in ("zh_cn", "zh_tw"):
            with self.subTest(language=language):
                card, result, seen = self.run_card("Q_sp5", language, hook=True)
                self.assertTrue(result.success, result.message)
                town, first = card.targets[0].key, card.targets[1].key
                at = seen.index("steal Q_sp5")
                self.assertEqual(f"skills {town}", seen[at - 1])
                self.assertEqual(f"go {first}", seen[at + 1])
                self.assertEqual(1, seen.count("steal Q_sp5"))

    def test_route_ending_in_the_town_steals_there_at_the_end(self):
        card, result, seen = self.run_card("Q_sp5", "zh_cn", hook=True, start="last")
        self.assertTrue(result.success, result.message)
        self.assertEqual(1, seen.count("steal Q_sp5"))
        at = seen.index("steal Q_sp5")
        self.assertEqual(f"skills {card.targets[0].key}", seen[at - 1])
        self.assertFalse(any(step.startswith("go ") for step in seen[at:]), seen)

    def test_switch_off_no_steal(self):
        _card, result, seen = self.run_card("Q_sp5", "zh_cn", hook=False)
        self.assertTrue(result.success, result.message)
        self.assertFalse(any(step.startswith("steal") for step in seen))


class MapTaskWiringTest(unittest.TestCase):
    def phases_for(self, config):
        from src.tasks import MapCollectionTask as module

        task = module.MapCollectionTask(SimpleNamespace(scene=None), SimpleNamespace(debug=False))
        task.config = config
        collector = SimpleNamespace(run=lambda: True, steal_in_town=None)
        captured = {}
        with (
            mock.patch.object(module, "Vision"),
            mock.patch.object(module, "Navigator"),
            mock.patch.object(module, "ProgressStore"),
            mock.patch.object(module, "Collector", return_value=collector),
            mock.patch.object(module.with_map_run, "StealRunner"),
            mock.patch.object(
                task,
                "_run_phases",
                side_effect=lambda nav, phases: captured.setdefault("phases", phases),
            ),
        ):
            task._run_collection()
        return [name for name, _key, _action in captured["phases"]], collector

    def test_switch_on_adds_the_hook_and_the_catch_up(self):
        names, collector = self.phases_for({with_map_run.STEAL_IN_MAP_RUN_KEY: True})
        self.assertEqual(["地图采集", "补偷没顺路的 NPC"], names)
        self.assertIsNotNone(collector.steal_in_town)

    def test_switch_off_is_the_map_run_as_before(self):
        names, collector = self.phases_for({with_map_run.STEAL_IN_MAP_RUN_KEY: False})
        self.assertEqual(["地图采集"], names)
        self.assertIsNone(collector.steal_in_town)

    def test_catch_up_runs_whatever_the_map_run_did(self):
        # Leo 2026-12-07: a map run already done this week (weekly complete,
        # today's skills used up: 「不要卡灰技能去跑圖報錯」) or one that
        # failed must still steal; the catch-up never waits on 地图采集.
        from src.tasks.MapCollectionTask import MapCollectionTask

        self.assertNotIn("补偷没顺路的 NPC", MapCollectionTask.phase_needs)

    def test_option_on_the_card_off_by_default(self):
        from src.tasks.MapCollectionTask import MapCollectionTask

        task = MapCollectionTask(SimpleNamespace(scene=None), SimpleNamespace(debug=False))
        self.assertIs(False, task.default_config[with_map_run.STEAL_IN_MAP_RUN_KEY])
        self.assertIn(with_map_run.STEAL_IN_MAP_RUN_KEY, task.config_description)


class BatchTest(RecordDir):
    def batch(self, *, map_ticked, map_config, slot=None):
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN, DailyBatchTask
        from src.tasks.MapCollectionTask import MapCollectionTask

        task = object.__new__(DailyBatchTask)
        task.child_tasks = DAILY_BATCH_CHILDREN
        task.config = {"每周跑图": map_ticked}
        if slot is not None:
            task._slot_settings = slot
        map_task = SimpleNamespace(config=map_config)
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: map_task if cls is MapCollectionTask else None
        )
        task._vote_over = lambda: False
        return task

    def test_map_run_with_the_switch_replaces_the_steal_item(self):
        key = with_map_run.STEAL_IN_MAP_RUN_KEY
        self.assertTrue(self.batch(map_ticked=True, map_config={key: True})._map_run_steals())
        self.assertFalse(self.batch(map_ticked=True, map_config={key: False})._map_run_steals())
        self.assertFalse(self.batch(map_ticked=False, map_config={key: True})._map_run_steals())
        # A 定时启动 slot's own setting for 每周跑图 comes first.
        slot = {"每周跑图": {key: False}}
        self.assertFalse(
            self.batch(map_ticked=True, map_config={key: True}, slot=slot)._map_run_steals()
        )

    def test_weekly_batch_without_the_map_run_keeps_the_steal_item(self):
        from src.tasks.DailyBatchTask import WEEKLY_BATCH_CHILDREN

        task = self.batch(map_ticked=True, map_config={with_map_run.STEAL_IN_MAP_RUN_KEY: True})
        task.child_tasks = WEEKLY_BATCH_CHILDREN
        self.assertFalse(task._map_run_steals())

    def _steal_item(self):
        from src.tasks import StealTask as module

        task = object.__new__(module.StealTask)
        task.config = ChainMap({with_map_run.MAP_RUN_STEALS_KEY: True}, {})
        task.done_already_note = ""
        task.log_info = lambda *a, **k: None
        return module, task

    def test_steal_item_is_skipped_when_the_map_run_stole_from_everyone(self):
        module, task = self._steal_item()
        for each in known_targets():
            week_record.mark_done(each.name)
        with mock.patch.object(module, "Vision", side_effect=AssertionError("went to steal")):
            self.assertTrue(task.run())
        self.assertEqual(with_map_run.SKIP_NOTE, task.done_already_note)

    def test_map_run_done_earlier_steal_item_catches_up(self):
        # Leo 2026-12-07: 每周跑图 done earlier this week is skipped by the
        # batch before it runs; the 偷窃 item, told the map run steals, must
        # still steal (only the NPCs not done), never skip them all.
        module, task = self._steal_item()
        week_record.mark_done("好奇青年")
        ran = []

        class Runner:
            def __init__(self, *a):
                pass

            def catch_up(self):
                ran.append("catch_up")
                return True

            def run(self):
                ran.append("run")
                return True

        task._run_phases = lambda navigator, phases: [action() for _n, _k, action in phases][0]
        with mock.patch.object(module, "Vision"), mock.patch.object(module, "Navigator"), \
                mock.patch.object(module, "StealRunner", Runner):
            self.assertTrue(task.run())
        self.assertEqual(["catch_up"], ran)
        self.assertEqual("", task.done_already_note)


class RouteTestHookTest(unittest.TestCase):
    """跑图路线测试 with the switch on: the same town visit, the steal's
    seconds kept apart from the route's (live tests compare them)."""

    def walk(self, start):
        from src.tasks.MapCollectionTask import MapRouteTestTask

        task = MapRouteTestTask(SimpleNamespace(scene=None), SimpleNamespace(debug=False))
        task.log_info = lambda *a, **k: None
        task.log_warning = lambda *a, **k: None
        card = CARD_BY_ID["Q_sp7"]
        seen = []
        task._steal = SimpleNamespace(in_town=lambda cid: seen.append(f"steal {cid}"))
        navigator = SimpleNamespace(
            select_collection_card=lambda cid, **k: SimpleNamespace(success=True),
            current_collection_target=lambda c: c.targets[0 if start == "town" else -1].key,
        )

        def go(card, current, target):
            seen.append(f"go {target.key}")
            return NavigationResult(True, ScreenState.SANDBOX)

        collector = SimpleNamespace(
            _go_to_collection_target=go, _leaving_town=Collector._leaving_town
        )
        line = task._walk_card(navigator, collector, card)
        return card, seen, line

    def test_steal_before_leaving_the_town(self):
        card, seen, line = self.walk("town")
        self.assertEqual(1, seen.count("steal Q_sp7"))
        at = seen.index("steal Q_sp7")
        self.assertEqual(f"go {card.targets[1].key}", seen[at + 1])
        self.assertIn("通过", line)
        self.assertIn("顺便偷窃", line)

    def test_route_ending_in_the_town(self):
        card, seen, line = self.walk("last")
        self.assertEqual("steal Q_sp7", seen[-1])
        self.assertIn("通过", line)


if __name__ == "__main__":
    unittest.main()
