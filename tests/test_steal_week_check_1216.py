"""偷竊先判斷本週是否偷過 (Leo 2026-12-16 「你找有甚麼好方法可以判斷是否偷竊過
你找偷過的人可能是我在別台電腦做過」).

2K 桌面分身 v0.5.52 一键日常: the map run's catch-up walked to all 13 NPCs
(22:53-23:03) and each showed 「本周已经偷完」: the week was stolen on the 4K,
the 2K's week record had none of it.  Now two NPCs of different cartridges
that show done (none stolen by this run, no free card) end the run: the rest
go into the week record, unwalked.  Any free card means the week is not done
and the run goes on as before.  The panel reads use the live 繁中 (2K
11-24) and 简中 (4K 12-05) frames.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from src.tasks.steal import week_check, week_record
from src.tasks.steal.runner import NpcOutcome, StealRunner
from src.tasks.steal.targets import known_targets
from tests.test_steal import CN_NPC_FRAMES, Scripted, cn_live, make_runner, tw
from tests.test_steal_with_map_run import FakeNav, RecordDir, target
from src.tasks.steal import panel as screen

ALL = [each.name for each in known_targets()]
FIRST = known_targets()[0].name  # 第1章无聊收集狂大叔 (≡商店, no walk)
LAST = known_targets()[-1].name  # 第8章罗戴夫征税官


def runner_where(state: dict, visited: list[str], nav=None) -> tuple[StealRunner, list[str]]:
    """``state[name]``: "done" (all cards used before), "free" (stole 3 now),
    "away" (not reached).  Default "done"."""
    logs: list[str] = []
    task = SimpleNamespace(
        info=dict(),
        log_info=lambda msg, **k: logs.append(msg),
        log_warning=lambda msg, **k: logs.append(msg),
        sleep=lambda s: None,
    )
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    runner = StealRunner(task, SimpleNamespace(), nav or FakeNav())

    def steal_from(npc):
        visited.append(npc.name)
        kind = state.get(npc.name, "done")
        if kind == "free":
            return NpcOutcome(npc, stolen=3, gold=36060, done=True, had_free=True)
        if kind == "away":
            return NpcOutcome(npc, why="没走到他旁边")
        return NpcOutcome(npc, done=True)

    runner.steal_from = steal_from
    return runner, logs


class SkipNoteTest(unittest.TestCase):
    def test_traditional_tool_shows_leos_words(self):
        from src.ui.traditional import to_traditional  # noqa: PLC0415

        note = week_check.skip_note("第1章无聊收集狂大叔、第8章罗戴夫征税官", 11)
        shown = to_traditional(note)
        self.assertIn("已抽查兩位 NPC", shown)
        self.assertIn("都已偷竊過，判定本週已偷竊完，所以跳過其餘 11 位", shown)


class StolenElsewhereTest(RecordDir):
    def test_catch_up_stops_after_first_and_last_show_done(self):
        """The 12-16 2K run: 2 NPCs looked at instead of 13."""
        visited: list[str] = []
        nav = FakeNav()
        runner, logs = runner_where({}, visited, nav)
        result = runner.catch_up()
        self.assertEqual([FIRST, LAST], visited)
        self.assertEqual(["Q_sp1", "Q_sp8"], nav.entered)
        self.assertTrue(result.success, result.message)
        self.assertIn(
            "已抽查两位 NPC（第1章无聊收集狂大叔、第8章罗戴夫征税官）都已偷窃过，"
            "判定本周已偷窃完，所以跳过其余 11 位",
            result.message,
        )
        self.assertEqual(set(ALL), week_record.done_names())
        self.assertTrue(any("判定本周已偷窃完，所以跳过其余 11 位：第1章好奇青年" in line for line in logs), logs)
        # The next day's catch-up has nothing left to walk to.
        again: list[str] = []
        runner_where({}, again)[0].catch_up()
        self.assertEqual([], again)

    def test_standalone_run_stops_the_same_way(self):
        visited: list[str] = []
        runner_where({}, visited)[0].run()
        self.assertEqual([FIRST, LAST], visited)

    def test_last_one_free_means_partial_week_every_npc_visited(self):
        visited: list[str] = []
        runner, _ = runner_where({LAST: "free"}, visited)
        result = runner.catch_up()
        self.assertEqual(sorted(ALL), sorted(visited))
        self.assertEqual(len(ALL), len(visited), "each NPC once")
        self.assertEqual([FIRST, LAST], visited[:2])
        self.assertEqual(ALL[1:-1], visited[2:], "back to list order after the probe")
        self.assertNotIn("判定本周已偷窃完", result.message)

    def test_first_one_free_keeps_list_order_no_probe(self):
        """This PC is the first to steal this week: nothing changes."""
        visited: list[str] = []
        nav = FakeNav()
        runner, _ = runner_where({FIRST: "free"}, visited, nav)
        runner.catch_up()
        self.assertEqual(ALL, visited)
        self.assertEqual(sorted(set(nav.entered)), sorted(nav.entered), "each cartridge entered once")

    def test_not_reached_says_nothing(self):
        visited: list[str] = []
        runner_where({FIRST: "away"}, visited)[0].catch_up()
        # 大叔 not reached; 好奇青年 (same cartridge) done -> 征税官 next -> done.
        self.assertEqual([FIRST, ALL[1], LAST], visited)
        self.assertNotIn(FIRST, week_record.done_names() - set(ALL[1:]))

    def test_two_done_on_one_cartridge_is_not_enough(self):
        week_record.mark_done_many(ALL[2:])  # only cartridge 1 left
        visited: list[str] = []
        runner_where({}, visited)[0].catch_up()
        self.assertEqual(ALL[:2], visited)

    def test_free_card_seen_but_nothing_stolen_is_not_done(self):
        """A free card that would not open its popup: the week is not done."""
        outcome = NpcOutcome(target(FIRST), done=False, had_free=True, why="有偷窃卡按了几次都没打开偷窃窗")
        check = week_check.WeekDoneCheck()
        self.assertFalse(check.note(outcome))
        self.assertTrue(check.free)
        self.assertFalse(check.wants_other_card)


class AlongMapRunTownsTest(RecordDir):
    def test_town_visits_decide_then_catch_up_walks_nowhere(self):
        visited: list[str] = []
        runner, _ = runner_where({}, visited)
        runner.steal_card("Q_sp1")  # both done, one cartridge: go on
        self.assertEqual(ALL[:2], visited)
        runner.steal_card("Q_sp2")  # second cartridge done: decided
        self.assertEqual(ALL[:3], visited)
        self.assertEqual(set(ALL), week_record.done_names())
        runner.steal_card("Q_sp3")
        result = runner.catch_up()
        self.assertEqual(ALL[:3], visited)
        self.assertTrue(result.success, result.message)

    def test_town_steal_free_keeps_stealing(self):
        visited: list[str] = []
        runner, _ = runner_where({ALL[0]: "free"}, visited)
        runner.steal_card("Q_sp1")
        runner.steal_card("Q_sp2")
        runner.steal_card("Q_sp3")
        self.assertEqual(ALL[:5], visited)


class PanelReadsTest(RecordDir):
    """The real panels give the outcome the check counts on (繁中 and 简中)."""

    def outcome_from(self, name: str, boxes) -> NpcOutcome:
        runner = make_runner(Scripted([]))
        runner.look_panel = lambda frame=None: screen.read_panel(boxes)
        outcome = NpcOutcome(target(name))
        runner.steal_all(target(name), outcome)
        return outcome

    def test_traditional_all_used_counts_as_week_done(self):
        outcome = self.outcome_from("好奇青年", tw("48_card1_youth_all_used", screen.PANEL_RECT))
        self.assertTrue(week_check.week_done_here(outcome), outcome)

    def test_simplified_all_used_counts_as_week_done(self):
        name, _f, _popup, _res, all_used, _gold = CN_NPC_FRAMES[4]
        outcome = self.outcome_from(name, cn_live(all_used, "panel"))
        self.assertTrue(week_check.week_done_here(outcome), outcome)

    def test_traditional_free_cards_are_seen(self):
        boxes = tw("41_card1_youth_F_panel", screen.PANEL_RECT)
        panel = screen.read_panel(boxes)
        self.assertTrue(panel.usable, boxes)

    def test_simplified_free_cards_are_seen(self):
        name, first_f, _popup, _res, _all_used, _gold = CN_NPC_FRAMES[0]
        panel = screen.read_panel(cn_live(first_f, "panel"))
        self.assertTrue(panel.usable, name)


if __name__ == "__main__":
    unittest.main()
