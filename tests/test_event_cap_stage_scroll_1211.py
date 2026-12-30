"""挑战战斗最高关卡 set below the stage the game opens on (player v0.5.39, 2026-12-11).

The player's 问题摘要 (1920x1080 window, 125%, 简中, no clone, 挑战战斗最高关卡 5):
停在 「活动每日战斗 · 挑战战斗5：准备快速战斗 · 失败：在活动页（挑战战斗5：准备快速
战斗） 10 秒没走到下一步（点了没反应或认不出画面）（最后在认「关卡列表」，读到「12
15」）」; the second try read 「关卡列表 12 13 15」 and stopped the same way.  Its
last picture: 挑战战斗6 selected (the first not cleared), the list scrolled by
the game to show 6 at the top down to 15, so 5 sits above the list.

The run (old code): 「挑战战斗已推到设定的第5关」 → quick battle on 5 → the list
read 12 13 15, which places 5 above the list, so _stage_list_point gave None
and look_again kept looking for 5 s of sleeps plus 21 reads, the guard ended
it at 10 s before the list was ever scrolled (the five pictures before the
stop show the same list).  Leo: 「设置在第五关，不会往上拖无限循环了」.

Replayed here with the player's list (6 at y 147, rows 97 apart, numbers read
only now and then) and a slow list read.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import EventBattleTask as event_module
from src.utils.frozen_screen import FrozenWatch
from tests.test_event_battle_flow import make_task

LIST_OCR_SECONDS = 0.6
STATE_OCR_SECONDS = 1.2
POPUP_CHECK_SECONDS = 3.0
CAPTURE_SECONDS = 0.05
PITCH = 99.0  # measured live 2026-12-11 (4K main desktop, 1920x1080 window)
MODE = event_module.CHALLENGE_MODE


class GameList:
    """The left stage list of the 挑战战斗 page; 6 selected, scrolled to the end."""

    def __init__(self, readable=(12, 13, 15, 3, 9), wheel_moves=True, drag_moves=True):
        self.top_y = 147.0 - 5 * PITCH  # stage 1's centre: 6 at y 147 (player's frame)
        self.selected = 6
        self.readable = set(readable)  # the numbers OCR reads (about half of them)
        self.wheel_moves = wheel_moves
        self.drag_moves = drag_moves
        self.wheel_stuck = False  # live: more notches than the list can move
        self.scrolls = []

    def wheel(self, point_y, notches):
        """One notch = one row (positive = up), only on a row (live 12-11)."""
        on_row = any(abs(point_y - (147.0 + k * PITCH)) <= 25 for k in range(10))
        if not (self.wheel_moves and on_row) or self.wheel_stuck:
            return
        before = self.top_y
        self.move(notches)
        if abs(self.top_y - before) < abs(notches) * PITCH:
            self.wheel_stuck = True  # overscrolled: ignores the wheel until dragged

    def y(self, number):
        return self.top_y + (number - 1) * PITCH

    def boxes(self):
        top, height = event_module.STAGE_LIST_ROI[1], event_module.STAGE_LIST_ROI[3]
        return [
            SimpleNamespace(name=str(n), x=255.0, y=self.y(n) - 18, width=50.0, height=36.0)
            for n in range(1, 16)
            if n in self.readable and top <= self.y(n) <= top + height
        ]

    def move(self, rows):
        lowest = 147.0 - 5 * PITCH  # 15 is the last row: the list goes no further
        self.top_y = min(147.0, max(lowest, self.top_y + rows * PITCH))

    def click(self, y):
        for n in range(1, 16):
            if abs(self.y(n) - y) <= PITCH / 2:
                self.selected = n


class CapStageAboveListTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.watch = FrozenWatch()
        for patch in (
            mock.patch.object(event_module, "monotonic", side_effect=lambda: self.now),
            mock.patch.object(event_module._ClaimTaskBase, "capture_frame", self._capture),
            mock.patch.object(event_module, "is_loading_dark", return_value=False),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def _capture(self, _task, _name=None):
        self.now += CAPTURE_SECONDS
        self.watch.look(self.frame, now=self.now)
        return self.frame

    def _task(self, game):
        self.game = game
        task = make_task()
        task.name = "活动每日战斗"
        task._frozen_watch = self.watch
        task._sleep_after_recognition = lambda: None
        logs = []
        task.log_info = lambda message, *a, **k: logs.append(message)
        self.logs = logs

        def sleep(seconds):
            self.now += seconds

        task.sleep = sleep

        def reference_boxes(_frame, roi, _name):
            self.assertEqual(event_module.STAGE_LIST_ROI, roi)
            self.now += LIST_OCR_SECONDS
            return game.boxes()

        task._reference_boxes = reference_boxes

        def stage_state(mode):
            task.capture_frame()
            self.now += STATE_OCR_SECONDS
            cleared = game.selected < 6
            state = {
                "stage": game.selected,
                "free_ap": 5,
                "bonus_ap": 0,
                "auto": not cleared,
                "quick": True,
            }
            task._recognised()
            return state

        task._stage_state = stage_state

        def panel_stage(mode):
            task.capture_frame()
            self.now += STATE_OCR_SECONDS
            return game.selected

        task._panel_stage = panel_stage

        def popup_check(_label):
            task.capture_frame()
            self.now += POPUP_CHECK_SECONDS
            return False

        task.close_known_popup = popup_check

        def click_reference(x, y, after_sleep=0.0):
            task.operate(lambda: game.click(y))
            self.now += after_sleep

        task._click_reference = click_reference
        task.operate = lambda func, **_k: (task._progressed(), func())[1]

        def press_and_confirm(_label, press, confirm, still_before=None, **_options):
            press()
            return confirm()

        task.press_and_confirm = press_and_confirm

        def scroll(point, amount, count=1, interval=0.1, after_sleep=0.0):
            task.capture_frame()
            game.scrolls.append(("wheel", amount * count))
            task.operate(lambda: game.wheel(point[1] * 1080, amount * count))
            self.now += count * interval + after_sleep

        task.scroll_client = scroll

        def drag(start, end, duration=0.7, after_sleep=0.0):
            game.scrolls.append(("drag", start, end))
            if game.drag_moves:
                # Live: one drag moves the list to its end, and frees a stuck wheel.
                task.operate(lambda: game.move(5 if end[1] > start[1] else -5))
                game.wheel_stuck = False
            self.now += duration + after_sleep
            return True

        task.drag_client = drag
        task._resume_guard()
        return task

    def _opened_on_stage_6(self, task):
        return task._stable_stage_state(MODE)

    def test_player_list_scrolls_up_and_selects_stage_5(self):
        task = self._task(GameList())
        state = self._opened_on_stage_6(task)
        self.assertEqual(6, state["stage"])
        # Before: _StuckOnEventPage 「10 秒没走到下一步」, nothing scrolled.
        picked = task._pick_quick_stage(MODE, state, 5)
        self.assertIsNotNone(picked)
        state, stage = picked
        self.assertEqual(5, stage)
        self.assertEqual(5, self.game.selected)
        self.assertTrue(task._quick_ready(state, 5))
        # Up one notch only: 5 sat one row above the list (live: 1 notch = 1 row).
        self.assertEqual(("wheel", 1), self.game.scrolls[0])
        self.assertFalse(self.game.wheel_stuck)

    def test_live_reads_only_two_digit_numbers(self):
        # 4K live 2026-12-11: with 1-10 shown only 「10」 read; 6-15 read 12 13 15.
        task = self._task(GameList(readable=(10, 11, 12, 13, 14, 15)))
        state = self._opened_on_stage_6(task)
        picked = task._pick_quick_stage(MODE, state, 5)
        self.assertIsNotNone(picked)
        self.assertEqual(5, self.game.selected)

    def test_from_the_top_back_down_to_13_with_only_10_read(self):
        game = GameList(readable=(10,))
        game.move(5)  # list at the top: 1-10 shown
        game.selected = 5
        task = self._task(game)
        self.assertTrue(task._select_stage_scrolling(MODE, 5, 13))
        self.assertEqual(13, game.selected)
        self.assertEqual(("wheel", -3), game.scrolls[0])

    def test_the_list_saying_where_5_is_scrolls_at_once(self):
        # No 5 s grace for a stage the read list places above it.
        task = self._task(GameList())
        state = self._opened_on_stage_6(task)
        started = self.now
        task._pick_quick_stage(MODE, state, 5)
        self.assertLess(self.now - started, event_module.PAGE_STUCK_SECONDS)
        self.assertTrue(any("在列表上面" in line for line in self.logs))

    def test_a_wheel_the_list_ignores_is_followed_by_a_drag(self):
        task = self._task(GameList(wheel_moves=False))
        state = self._opened_on_stage_6(task)
        picked = task._pick_quick_stage(MODE, state, 5)
        self.assertIsNotNone(picked)
        kinds = [entry[0] for entry in self.game.scrolls]
        self.assertEqual(["wheel", "drag"], kinds[:2])
        _, start, end = self.game.scrolls[1]
        self.assertGreater(end[1], start[1])  # dragged down: the stages above show

    def test_a_list_that_never_moves_ends_skipped_not_stuck(self):
        # Neither wheel nor drag moves it: quick battle is skipped with a reason
        # (no 10 s guard, no going home and round again).
        task = self._task(GameList(wheel_moves=False, drag_moves=False))
        state = self._opened_on_stage_6(task)
        self.assertIsNone(task._pick_quick_stage(MODE, state, 5))
        self.assertEqual(6, self.game.selected)
        self.assertLessEqual(len(self.game.scrolls), 2 * event_module.STAGE_LIST_SCROLLS)
        self.assertTrue(any("没能改选第5关" in line for line in self.logs))

    def test_a_list_that_reads_nothing_still_hits_the_guard_eventually(self):
        # Nothing read and nothing pressed for long: the guard still ends it.
        task = self._task(GameList(readable=()))
        task.scroll_client = lambda *a, **k: None
        task.drag_client = lambda *a, **k: True
        task.operate = lambda func, **_k: func()  # no press reaches the game
        with self.assertRaises(Exception) as stuck:
            for _ in range(40):
                task._find_stage_in_list(5)
                task.sleep(1.0)
        self.assertIn("没走到下一步", str(stuck.exception))


class NextStageBelowListTest(unittest.TestCase):
    """Pushing on: the next stage below the list is scrolled to, a locked one is not."""

    def _task(self, found_sequence, press_ok=True):
        task = make_task()
        task._resume_guard = lambda: None
        looks = iter(found_sequence)
        task._find_stage_in_list = lambda target: next(looks)
        task.look_again = lambda look, label="", grace=0, popups=True: look()
        task._list_rows = {}
        task._sleep_after_recognition = lambda: None
        task._click_reference = lambda *a, **k: None
        task.press_and_confirm = lambda *a, **k: press_ok
        task._progressed = lambda: None
        scrolls = []
        task._scroll_stage_list = lambda side, before, target=None: scrolls.append(side) or True
        return task, scrolls

    def test_below_the_list_scrolls_down(self):
        task, scrolls = self._task([("below", None), ("at", (280, 900))])
        self.assertTrue(task._select_stage_scrolling(MODE, 11, 12))
        self.assertEqual(["below"], scrolls)

    def test_a_locked_stage_on_the_list_is_not_scrolled_for(self):
        # Shown and pressed, the panel did not change: scrolling cannot help.
        task, scrolls = self._task([("at", (280, 900))], press_ok=False)
        self.assertFalse(task._select_stage_scrolling(MODE, 11, 12))
        self.assertEqual([], scrolls)


class StageListSideTest(unittest.TestCase):
    def _task(self, rows):
        task = make_task()
        task._recognised = lambda: None
        task.capture_frame = lambda: None
        task._reference_boxes = lambda frame, roi, name: [
            SimpleNamespace(name=text, x=255.0, y=y - 18, width=50.0, height=36.0)
            for text, y in rows.items()
        ]
        return task

    def test_player_list_places_5_above(self):
        # 12 13 15 read in the player's frame (6 at 147, rows 97 apart).
        rows = {"12": 147 + 6 * 97, "13": 147 + 7 * 97, "15": 147 + 9 * 97}
        self.assertEqual(("above", None), self._task(rows)._find_stage_in_list(5))

    def test_a_stage_inside_the_list_is_placed_on_the_line(self):
        rows = {"12": 147 + 6 * 97, "13": 147 + 7 * 97, "15": 147 + 9 * 97}
        side, (x, y) = self._task(rows)._find_stage_in_list(7)
        self.assertEqual("at", side)
        self.assertAlmostEqual(147 + 97, y, delta=3)

    def test_one_two_digit_number_places_the_rows(self):
        # Only 「10」 read with 1-10 shown (live 12-11): 13 is 3 rows below.
        side, _ = self._task({"10": 147 + 9 * 99})._find_stage_in_list(13)
        self.assertEqual("below", side)
        _, (x, y) = self._task({"10": 147 + 9 * 99})._find_stage_in_list(5)
        self.assertAlmostEqual(147 + 4 * 99, y, delta=3)

    def test_one_one_digit_number_places_nothing(self):
        self.assertIsNone(self._task({"7": 147 + 6 * 99})._find_stage_in_list(5))

    def test_a_prefix_misread_on_the_same_row_is_dropped(self):
        # 「10」 also read as 「1」 at y 738 (live 12-11).
        task = self._task({"10": 738, "1": 739, "13": 738 + 3 * 99})
        self.assertEqual([10, 13], sorted(task._stage_list_rows()))

    def test_list_moved(self):
        before = {6: (280.0, 147.0), 12: (280.0, 729.0)}
        self.assertFalse(event_module.EventBattleTask._list_moved(before, dict(before)))
        moved = {6: (280.0, 438.0), 3: (280.0, 147.0)}
        self.assertTrue(event_module.EventBattleTask._list_moved(before, moved))


if __name__ == "__main__":
    unittest.main()
