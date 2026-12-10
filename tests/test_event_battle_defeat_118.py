"""YES-BD2 #118 「显示打了活动但是实际上并没有打」.

2K live 2026-12-10 (桌面分身, 繁中, Honest Clause, diag/issues-1210):
普通战斗 all 15 cleared (only 快速战斗), 挑战战斗 at 13 with 5/5 活动AP.  The
tool skipped 普通, opened a chain of 3 on 挑战13, lost the first battle
(DEFEAT at TURN 19), read 5/5 and stage 13 again, and reported
「挑战战斗第13关打输了，今天不再打，本次战斗 3 场」 with the card ticked.
Nothing was spent; both 「!」 stayed on the event page.
"""

import unittest
from unittest import mock

from src.tasks.EventBattleTask import CHALLENGE_MODE
from tests.test_event_battle_flow import make_task

BEFORE = {"stage": 13, "free_ap": 5, "bonus_ap": 0, "auto": True, "quick": False}
AFTER_LOSS = dict(BEFORE)  # live: 5/5 and 13 again


class LostBattlesAreNotCountedTest(unittest.TestCase):
    def test_live_case_counts_nothing(self):
        task = make_task()
        task._chain_seen = 1
        # Before: 3 (spent 0 is below max(seen, 1) → the dialog's count).
        self.assertEqual(0, task._battles_really_fought(3, BEFORE, AFTER_LOSS, lost=True))

    def test_wins_before_the_loss_count(self):
        task = make_task()
        after = dict(BEFORE, stage=15, free_ap=3)
        self.assertEqual(2, task._battles_really_fought(3, BEFORE, after, lost=True))

    def test_unread_ap_uses_the_stages_cleared(self):
        task = make_task()
        before = dict(BEFORE, free_ap=None)
        self.assertEqual(1, task._battles_really_fought(3, before, dict(before, stage=14), lost=True))

    def test_nothing_read_claims_nothing(self):
        task = make_task()
        unread = dict(BEFORE, free_ap=None, stage=None)
        self.assertEqual(0, task._battles_really_fought(3, unread, unread, lost=True))

    def test_run_mode_live_sequence(self):
        task = make_task()
        task.config = {"每次最多战斗场数": 5}
        task._open_mode = lambda mode: "ok"
        task._wait_for_stage_page = lambda mode, timeout=0, quiet=False: True
        states = iter([BEFORE, BEFORE, AFTER_LOSS])
        task._stable_stage_state = lambda mode: dict(next(states))

        def auto_battle(mode, wanted, state):
            task._chain_seen = 1
            task._defeated = True
            return 3  # the window's 3 (stages 13-15)

        task._auto_battle = auto_battle
        self.assertEqual("defeated", task._run_mode(CHALLENGE_MODE))
        self.assertEqual(0, task._battles_done)  # before: 3
        self.assertEqual(13, task._lost_stage)


class AfterLossItStopsTest(unittest.TestCase):
    """Leo 2026-12-10 picked 「照舊打輸就停」: a lost 挑战 still ends today's
    event battles (no 普通15 quick battle), only the report says the AP was not used."""

    def _task(self, results):
        task = make_task()
        task.config = {"每次最多战斗场数": 5}
        task._defeated = False
        task._lost_stage = None
        outcomes = iter(results)

        def run_mode(mode):
            result = next(outcomes)
            if result == "defeated":
                task._lost_stage = 13
            return result

        task._run_mode = run_mode
        task._quick_calls = []
        task._run_quick_battle = lambda mode, stage: task._quick_calls.append((mode, stage)) or "done"
        task._finished = []
        task._finish = lambda message: task._finished.append(message) or True
        return task

    def test_live_case_stops_and_says_the_ap_was_not_used(self):
        task = self._task(["cleared", "defeated"])
        with mock.patch("src.tasks.EventBattleTask.run_report.add_current_note") as note:
            self.assertTrue(task._run_claim())
        self.assertEqual([], task._quick_calls)
        self.assertIn("今天不再打", task._finished[0])
        self.assertIn("活动AP没有用掉", task._finished[0])  # before: 「本次战斗 3 场」 only
        self.assertIn("挑战战斗第13关打输了", note.call_args[0][0])

    def test_lost_on_normal_stops_as_before(self):
        task = self._task(["defeated"])
        with mock.patch("src.tasks.EventBattleTask.run_report.add_current_note") as note:
            self.assertTrue(task._run_claim())
        self.assertEqual([], task._quick_calls)
        self.assertIn("活动AP没有用掉", note.call_args[0][0])

    def test_won_battles_before_the_loss_drop_the_unused_words(self):
        task = self._task(["defeated"])
        task._battles_done = 2
        with mock.patch("src.tasks.EventBattleTask.run_report.add_current_note"):
            self.assertTrue(task._run_claim())
        self.assertNotIn("活动AP没有用掉", task._finished[0])


if __name__ == "__main__":
    unittest.main()
