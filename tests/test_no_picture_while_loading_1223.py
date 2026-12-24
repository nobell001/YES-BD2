"""A game that draws nothing for a while (loading on a slow PC) is waited for.

YES-BD2 #176 (KT45994, v0.5.66): four times on 12-22 and 12-23 the game gave no
picture for 6 s right after a press that loads a page (每周跑图 ×3, 镜中之战
×1); each time the whole item ended with 「未能从 BD2 截取画面」 though the
picture came back seconds later.
"""

import re
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import src.tasks.BaseBD2Task as base
from src.tasks.map_trade.navigator_sandbox import SandboxNavigationMixin, ScreenState
from src.utils import mouse_guard

FRAME = np.zeros((1080, 1920, 3), np.uint8)
LOOK = 6.0  # ok-script's next_frame gives up after this long


class Clock:
    def __init__(self):
        self.now = 5000.0

    def monotonic(self):
        return self.now


class NoPictureTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.waited_before = mouse_guard.waited_total()
        base._no_picture["gave_up"] = False
        for target in ("src.tasks.BaseBD2Task.time.monotonic", "src.utils.mouse_guard.time.monotonic"):
            patcher = mock.patch(target, self.clock.monotonic)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("src.utils.game_process.game_running", lambda: self.running)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.running = True
        self.addCleanup(self._give_back)

    def _give_back(self):
        mouse_guard._waited_total = self.waited_before
        base._no_picture["gave_up"] = False

    def _task(self, pictures, kind=base.BaseBD2Task, exists=True):
        """``pictures``: True for a look that gets one; the last repeats."""
        task = kind.__new__(kind)
        window = types.SimpleNamespace(exists=exists, width=1920, height=1080)
        task._executor = types.SimpleNamespace(
            device_manager=types.SimpleNamespace(hwnd_window=window, capture_method=None),
            interaction=types.SimpleNamespace(hwnd_window=window),
        )
        looks = list(pictures)
        task.looks = 0
        task.lines = []

        def next_frame():
            task.looks += 1
            got = looks.pop(0) if len(looks) > 1 else looks[0]
            self.clock.now += 0.05 if got else LOOK
            return FRAME if got else None

        task.next_frame = next_frame
        task.log_info = lambda text, *a, **k: task.lines.append(text)
        return task

    def test_the_picture_that_comes_back_is_used(self):
        task = self._task([False, False, True])
        self.assertIs(task._next_picture(), FRAME)
        self.assertEqual(task.looks, 3)
        self.assertIn("暂时没有新画面", task.lines[0])
        self.assertIn("画面回来了", task.lines[-1])

    def test_that_time_is_no_step_time(self):
        before = mouse_guard.clock()
        self._task([False, False, False, True])._next_picture()
        self.assertLess(mouse_guard.clock() - before, 0.1)

    def test_a_picture_at_once_costs_nothing(self):
        task = self._task([True])
        self.assertIs(task._next_picture(), FRAME)
        self.assertEqual((task.looks, task.lines), (1, []))
        self.assertEqual(mouse_guard.waited_total(), self.waited_before)

    def test_it_ends_after_the_loading_limit_and_the_next_ones_at_once(self):
        task = self._task([False])
        began = self.clock.now
        with self.assertRaisesRegex(RuntimeError, "未能从 BD2 截取画面"):
            task._next_picture()
        self.assertLessEqual(self.clock.now - began, base.LOADING_MAX_SECONDS + LOOK)
        self.assertGreaterEqual(self.clock.now - began, base.LOADING_MAX_SECONDS)
        again = self._task([False])
        with self.assertRaises(RuntimeError):
            again._next_picture()
        self.assertEqual(again.looks, 1)
        # A picture came: the next stop in drawing is waited for again.
        self._task([True])._next_picture()
        self.assertIs(self._task([False, False, True])._next_picture(), FRAME)

    def test_a_pause_does_not_use_the_wait_up(self):
        task = self._task([False, False, True])
        look = task.next_frame

        def paused_first():
            if task.looks == 0:
                self.clock.now += 600.0  # the player paused in the first look
            return look()

        task.next_frame = paused_first
        self.assertIs(task._next_picture(), FRAME)

    def test_a_closed_game_is_told_at_once(self):
        self.running = False
        task = self._task([False])
        with self.assertRaisesRegex(RuntimeError, "游戏可能被关掉了"):
            task._next_picture()
        self.assertEqual(task.looks, 1)
        self.running = True
        task = self._task([False], exists=False)
        with self.assertRaises(RuntimeError):
            task._next_picture()
        self.assertEqual(task.looks, 1)

    def test_the_login_that_runs_by_itself_does_not_hold_a_run_up(self):
        kind = type("ByItself", (base.BaseBD2Task,), {"runs_by_itself": True})
        task = self._task([False], kind)
        with self.assertRaises(RuntimeError):
            task._next_picture()
        self.assertEqual(task.looks, 1)

    def test_a_window_that_shrank_is_set_back_while_waiting(self):
        task = self._task([False, True])
        with mock.patch.object(base.game_size, "keep_fixed", return_value=True) as fixed:
            task._next_picture()
        fixed.assert_called_once_with(task)

    def test_the_field_that_loads_without_a_picture_is_still_reached(self):
        """The player's case: 40 s without a picture inside the 45 s page wait."""
        task = self._task([True, False, False, False, False, False, False, False, True])
        states = iter([ScreenState.UNKNOWN, ScreenState.SANDBOX, ScreenState.SANDBOX])
        nav = SandboxNavigationMixin.__new__(SandboxNavigationMixin)
        nav.task = types.SimpleNamespace(sleep=lambda seconds: None)
        nav.vision = types.SimpleNamespace(capture=task._next_picture)
        nav._loading_black = lambda frame: False
        nav.classify = lambda frame: next(states)
        nav._status = lambda *a: None
        nav._auto_moving = lambda frame: False
        result = nav._wait_for_field_hud_loop(
            end_at=mouse_guard.clock() + 1.0, stall=1.0, walk_cap=mouse_guard.clock() + 90.0,
            interval=0.0, success_message="到了", handle_intermediate=False,
        )
        self.assertTrue(result.success)


class ClockGuardTest(unittest.TestCase):
    # Real time is meant: hours to fish, round and step times shown to the
    # player, the login that runs by itself.
    REAL_TIME = {"FishingTask.py", "MapCollectionTask.py", "InfiniteGachaTask.py", "AutoLoginTask.py"}

    def test_waits_count_on_the_clock_without_the_picture_wait(self):
        root = Path(base.__file__).parent
        bad = [
            path.name for path in root.rglob("*.py")
            if path.name not in self.REAL_TIME
            and re.search(r"^from time import .*\bmonotonic\b", path.read_text(encoding="utf-8"), re.M)
        ]
        self.assertEqual(bad, [], "用 src.utils.mouse_guard 的 clock：等鼠标、等游戏出画面的时间不算卡住")


if __name__ == "__main__":
    unittest.main()
