"""活动每日战斗 fought 1 battle a run with 每次最多战斗场数 5 (player 2026-12-07).

Player (v0.5.29, relayed by Leo): 「那个活动每日挑战每次只打一次，我设置了默认的
每日五次，但是他还是只打了一次，另外四次要自己手动打」.  The run reported no
failure, so it left no 问题摘要; the code has two ways to end after 1 battle
without a word:

1. The count window opens at 1 battle.  A MAX press the game did not take left
   it at 1, and 1 was accepted (within the budget).  Quick battle starts once,
   so the run ended after 1 battle with 4 AP left.
2. The game's chain stopped after 1 battle, and the watch booked the planned 5
   (it never counts below the plan), so the budget looked spent.

Both are replayed here with a fake count window (MAX / MIN / +1) and a fake
top bar.  The window presses never spend AP; the game caps the count itself.
"""

import unittest
from unittest import mock

from src.tasks import EventBattleTask as event_module
from src.tasks.EventBattleTask import CHALLENGE_MODE, NORMAL_MODE, PROGRESS_ROI, RESULT_BUTTONS_ROI
from tests.test_event_battle_flow import box, make_task


class FakeWindow:
    """The auto / quick count window: starts at 1, MAX = the game's limit."""

    def __init__(self, limit=5, max_swallowed=1, max_point=None, min_point=None, plus_point=None):
        self.count = 1
        self.limit = limit
        self.max_swallowed = max_swallowed  # MAX presses the game ignores
        self.points = (max_point, min_point, plus_point)
        self.presses = []

    def press(self, x, y, after_sleep=0.0):
        point = (x, y)
        self.presses.append(point)
        max_point, min_point, plus_point = self.points
        if point == max_point:
            if self.max_swallowed > 0:
                self.max_swallowed -= 1
            else:
                self.count = self.limit
        elif point == min_point:
            self.count = 1
        elif point == plus_point:
            self.count = min(self.limit, self.count + 1)

    def read(self):
        return self.count


def dialog_task(window, auto=True):
    task = make_task()
    task._ensure_free_ap_switch_on = lambda *a: True
    task._save_flow_diagnostic = lambda name: None
    task._failed = lambda why: setattr(task, "_why", why) or "failed"
    task._click_reference = window.press
    if auto:
        task._dialog_cost = window.read
    else:
        task._quick_cost = window.read
    return task


def quick_window(**kwargs):
    return FakeWindow(
        max_point=event_module.QUICK_DIALOG_MAX_POINT,
        min_point=event_module.QUICK_DIALOG_MIN_POINT,
        plus_point=event_module.QUICK_DIALOG_PLUS_POINT,
        **kwargs,
    )


def auto_window(**kwargs):
    return FakeWindow(
        max_point=event_module.DIALOG_MAX_POINT,
        min_point=event_module.DIALOG_MIN_POINT,
        plus_point=event_module.DIALOG_PLUS_POINT,
        **kwargs,
    )


STATE_5 = {"stage": 15, "free_ap": 5, "bonus_ap": 0, "auto": False, "quick": True}
STATE_UNREAD = dict(STATE_5, free_ap=None)


class MaxNotTakenTest(unittest.TestCase):
    def test_quick_max_not_taken_once_is_pressed_again(self):
        # Before: the window's 1 was played and the run ended (cause 1).
        window = quick_window(max_swallowed=1)
        task = dialog_task(window, auto=False)
        self.assertEqual(5, task._set_quick_count(5, STATE_5))
        self.assertEqual(5, window.count)

    def test_quick_max_never_taken_is_set_by_plus(self):
        window = quick_window(max_swallowed=99)
        task = dialog_task(window, auto=False)
        self.assertEqual(5, task._set_quick_count(5, STATE_5))
        self.assertEqual(5, window.count)
        self.assertIn(event_module.QUICK_DIALOG_PLUS_POINT, window.presses)

    def test_auto_max_not_taken_once_is_pressed_again(self):
        window = auto_window(max_swallowed=1)
        task = dialog_task(window)
        self.assertEqual(5, task._set_dialog_count(5, dict(STATE_5, auto=True)))
        self.assertEqual(5, window.count)

    def test_a_game_limit_below_the_ap_is_played_as_the_game_gives(self):
        # The game's MAX is the real limit (e.g. stages left): no failure, and
        # the count played is the window's, never the wanted one.
        window = auto_window(limit=3, max_swallowed=0)
        task = dialog_task(window)
        self.assertEqual(3, task._set_dialog_count(5, dict(STATE_5, auto=True)))
        self.assertEqual(3, window.count)

    def test_unread_ap_trusts_the_second_max(self):
        # Without the top bar only MAX is known: pressed once more, believed.
        window = quick_window(limit=2, max_swallowed=0)
        task = dialog_task(window, auto=False)
        self.assertEqual(2, task._set_quick_count(5, STATE_UNREAD))
        self.assertNotIn(event_module.QUICK_DIALOG_PLUS_POINT, window.presses)

    def test_a_full_count_presses_max_once(self):
        window = quick_window(max_swallowed=0)
        task = dialog_task(window, auto=False)
        self.assertEqual(5, task._set_quick_count(5, STATE_5))
        self.assertEqual([event_module.QUICK_DIALOG_MAX_POINT], window.presses)

    def test_never_above_the_free_ap(self):
        window = quick_window(limit=9, max_swallowed=1)
        task = dialog_task(window, auto=False)
        self.assertEqual(3, task._set_quick_count(3, dict(STATE_5, free_ap=3)))
        self.assertEqual(3, window.count)


class ChainStoppedEarlyTest(unittest.TestCase):
    def _task(self, seen):
        task = make_task()
        task._chain_seen = seen
        return task

    def test_ap_spent_counts_when_the_chain_stopped_after_one(self):
        # Before: 5 booked, budget 0, run over with 4 AP left (cause 2).
        task = self._task(seen=1)
        before = dict(STATE_5, auto=True)
        after = dict(before, free_ap=4)
        self.assertEqual(1, task._battles_really_fought(5, before, after))

    def test_a_misread_top_bar_keeps_the_old_count(self):
        # 0/5 read as 20/5 → 5: spent 0 is below the battles seen.
        task = self._task(seen=5)
        before = dict(STATE_5, auto=True)
        self.assertEqual(5, task._battles_really_fought(5, before, dict(before, free_ap=5)))

    def test_an_unread_top_bar_keeps_the_old_count(self):
        task = self._task(seen=1)
        before = dict(STATE_5, auto=True)
        self.assertEqual(5, task._battles_really_fought(5, before, dict(before, free_ap=None)))
        self.assertEqual(5, task._battles_really_fought(5, dict(before, free_ap=None), before))

    def test_a_full_chain_is_counted_as_before(self):
        task = self._task(seen=5)
        before = dict(STATE_5, auto=True)
        self.assertEqual(5, task._battles_really_fought(5, before, dict(before, free_ap=0)))

    def test_run_mode_goes_on_with_the_ap_left(self):
        task = make_task()
        task.config = {"每次最多战斗场数": 5}
        task._open_mode = lambda mode: "ok"
        task._wait_for_stage_page = lambda mode, timeout=0, quiet=False: True
        states = iter(
            [
                {"stage": 3, "free_ap": 5, "bonus_ap": 0, "auto": True, "quick": False},
                {"stage": 4, "free_ap": 4, "bonus_ap": 0, "auto": True, "quick": False},
                {"stage": 4, "free_ap": 4, "bonus_ap": 0, "auto": True, "quick": False},
                {"stage": 8, "free_ap": 0, "bonus_ap": 0, "auto": True, "quick": False},
            ]
        )
        task._stable_stage_state = lambda mode: next(states)
        planned = []

        def auto_battle(mode, wanted, state):
            planned.append(wanted)
            # First chain: the game stopped after 1, the watch booked the plan.
            task._chain_seen = 1 if len(planned) == 1 else wanted
            return wanted

        task._auto_battle = auto_battle
        self.assertEqual("progressed", task._run_mode(NORMAL_MODE))
        self.assertEqual([5, 4], planned)
        self.assertEqual(5, task._battles_done)


class TraditionalChainLineTest(unittest.TestCase):
    """繁中 client: 「目前於5次之中進行1次」 (word table → 简中) is a seen battle."""

    def test_tw_line_sets_the_battles_seen(self):
        task = make_task()
        frames = iter(
            [
                {"progress": ["目前于5次之中正在进行1次"], "buttons": ["结束自动战斗"]},
                {"buttons": ["返回", "重新挑战"]},
                {"buttons": ["返回", "重新挑战"]},
            ]
        )
        task.capture_frame = lambda: next(frames)
        task.config = {"单场战斗超时秒数": 240.0}

        def roi_boxes(frame, roi, name):
            if roi == PROGRESS_ROI:
                return [box(text) for text in frame.get("progress", [])]
            if roi == RESULT_BUTTONS_ROI:
                return [box(text, x=1500) for text in frame.get("buttons", [])]
            return []

        task._roi_boxes = roi_boxes
        task._defeat_shown = lambda frame=None: False
        task._leave_result_screen = lambda: True
        task._dismiss_ap_shortage = lambda: False
        self.assertEqual(5, task._watch_auto_battle(5))
        self.assertEqual(1, task._chain_seen)
        before = {"stage": 3, "free_ap": 5, "bonus_ap": 0, "auto": True, "quick": False}
        self.assertEqual(1, task._battles_really_fought(5, before, dict(before, free_ap=4)))


class QuickBattleShortRetryTest(unittest.TestCase):
    def _task(self, results, budget=5):
        task = make_task()
        task.config = {"每次最多战斗场数": budget}
        task._modes = lambda: (NORMAL_MODE, CHALLENGE_MODE)
        task._run_mode = lambda mode: "cleared"
        task._stage_cap = lambda mode: 15
        calls = []

        def quick(mode, stage):
            done, short = results[len(calls)]
            calls.append(mode)
            if done == "done":
                task._battles_done += 1 if short else 5
            task._quick_short = short
            return done

        task._run_quick_battle = quick
        task._finish = lambda message: setattr(task, "finished", message) or True
        task._event_fail = lambda stage: setattr(task, "failed_at", stage) or False
        return task, calls

    def test_a_short_quick_battle_looks_again(self):
        task, calls = self._task([("done", True), ("done", False)])
        self.assertTrue(task._run_claim())
        self.assertEqual(2, len(calls))

    def test_the_second_look_with_no_ap_is_still_done(self):
        task, calls = self._task([("done", True), ("no_ap", False)])
        self.assertTrue(task._run_claim())
        self.assertIn("已用快速战斗刷", task.finished)

    def test_a_full_quick_battle_does_not_look_again(self):
        task, calls = self._task([("done", False)])
        self.assertTrue(task._run_claim())
        self.assertEqual(1, len(calls))


if __name__ == "__main__":
    unittest.main()
