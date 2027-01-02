"""Leo 2026-12-04 「能不能讓工具不要一動就被打斷 像過劇情這樣」, card 「只改遊戲外」:
the player may use the PC while a run goes on.

- A key press borrows the front from the player's window and gives it back
  (before, the game stayed in front and the player's next click or key
  landed on it and stopped the run).
- A press waits until the player's mouse stood still; that wait is not step
  time (「10 秒没走到下一步」).
- The player's keys while the front is borrowed are kept off the game and
  stop nothing.
- A press on the game window's title bar or border (moving the window,
  「拖動視窗應該沒關係吧」) is no takeover.
- A real click or key inside the game still stops the run (unchanged).
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base_module
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.takeover import TakeoverMonitor
from src.utils import mouse_guard
from src.utils.frozen_screen import FrozenWatch
from src.utils.press_confirm import wait_for

LBUTTONDOWN, KEYDOWN = 0x0201, 0x0100
GAME, BROWSER = 100, 555


def setUpModule():
    # The made-up waits here are taken out of the tool's clock.  Left there,
    # a PC on for less than that (a fresh build machine) has a clock below 0
    # in every later test file.
    unittest.addModuleCleanup(setattr, mouse_guard, "_waited_total", mouse_guard.waited_total())


class _Suppressed(Exception):
    pass


def _reset():
    mouse_guard.set_hooked(False)
    while mouse_guard.borrowing():
        mouse_guard.borrow_stop()
    mouse_guard._last_player_mouse = 0.0
    mouse_guard._tool_busy = 0
    mouse_guard._tool_until = 0.0


class QuietMouseTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def test_without_the_hook_nothing_is_waited_for(self):
        mouse_guard.note_player_mouse(now=100.0)
        self.assertTrue(mouse_guard.mouse_quiet(now=100.1))

    def test_quiet_only_after_the_mouse_stood_still(self):
        mouse_guard.set_hooked(True)
        mouse_guard.note_player_mouse(now=100.0)
        self.assertFalse(mouse_guard.mouse_quiet(now=100.3))
        self.assertTrue(mouse_guard.mouse_quiet(now=100.01 + mouse_guard.QUIET_SECONDS))

    def test_a_held_button_is_never_quiet(self):
        mouse_guard.set_hooked(True)
        self.assertFalse(mouse_guard.mouse_quiet(button_held=True, now=1000.0))

    def test_the_tools_own_cursor_moves_are_not_the_player(self):
        mouse_guard.set_hooked(True)
        mouse_guard.tool_pressing(True)
        mouse_guard.note_player_mouse()
        mouse_guard.tool_pressing(False)
        mouse_guard.note_player_mouse()  # the echo just after the press
        self.assertEqual(0.0, mouse_guard._last_player_mouse)

    def test_waiting_for_the_mouse_is_not_step_time(self):
        before = mouse_guard.clock()
        mouse_guard.add_waited(5.0)
        self.assertLess(mouse_guard.clock(), before)
        mouse_guard.add_waited(-5.0)  # never negative

    def test_the_stuck_watch_does_not_count_the_wait(self):
        frame = __import__("numpy").zeros((108, 192, 3), dtype="uint8")
        watch = FrozenWatch()
        with mock.patch("src.utils.mouse_guard.time.monotonic", return_value=1000.0):
            watch.look(frame)
        # 12 s later, 8 of them spent waiting for the player's mouse:
        # 4 s of step time, not stuck (12 s would raise FrozenScreen).
        mouse_guard.add_waited(8.0)
        try:
            with mock.patch("src.utils.mouse_guard.time.monotonic", return_value=1003.0):
                watch.look(frame)  # 3 s after the first look: within the gap
            with mock.patch("src.utils.mouse_guard.time.monotonic", return_value=1012.0):
                watch.look(frame)
        finally:
            mouse_guard._waited_total -= 8.0

    def test_press_confirm_waits_count_on_the_same_clock(self):
        times = iter([10.0, 10.0, 12.0, 14.0])
        looks = []
        result = wait_for(lambda: looks.append(1) or False, 3.0, sleep=lambda _s: None, clock=lambda: next(times))
        self.assertIsNone(result)
        self.assertEqual(3, len(looks))


class _Task(BaseBD2Task):
    @property
    def executor(self):
        return self._executor


def _task():
    task = object.__new__(_Task)
    task._executor = SimpleNamespace(interaction=None, current_task=None)
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = mock.Mock()
    task.slept = []
    task.sleep = lambda seconds: task.slept.append(seconds)
    task._mouse_button_held = lambda: False
    return task


class PressWaitsForTheMouseTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def test_a_still_mouse_costs_nothing(self):
        mouse_guard.set_hooked(True)
        task = _task()
        self.assertEqual(0.0, task._wait_player_mouse())
        self.assertEqual([], task.slept)

    def test_a_moving_mouse_is_waited_for_and_given_back_to_the_steps(self):
        mouse_guard.set_hooked(True)
        task = _task()
        quiet = iter([False, False, False, True])
        before = mouse_guard.waited_total()
        with mock.patch.object(mouse_guard, "mouse_quiet", side_effect=lambda *_a, **_k: next(quiet)):
            task._wait_player_mouse()
        self.assertEqual(2, len(task.slept))
        self.assertGreaterEqual(mouse_guard.waited_total(), before)
        self.assertIn("鼠标", task.info)

    def test_the_player_playing_along_is_not_waited_for(self):
        mouse_guard.set_hooked(True)
        task = _task()
        task.player_plays_along = True
        with mock.patch.object(mouse_guard, "mouse_quiet", return_value=False):
            self.assertEqual(0.0, task._wait_player_mouse())

    def test_every_press_goes_through_the_wait(self):
        task = _task()
        task._wait_player_mouse = mock.Mock(return_value=0.0)
        self.assertEqual("pressed", task.operate(lambda: "pressed"))
        task._wait_player_mouse.assert_called_once()

    def test_a_step_wait_gets_the_mouse_wait_back(self):
        task = _task()
        calls = []

        def ok_wait(_self, condition, time_out=0, *_args, **_kwargs):
            calls.append(time_out)
            if len(calls) == 1:
                mouse_guard.add_waited(4.0)  # its post_action waited 4 s
                return None
            return "found"

        try:
            with mock.patch.object(base_module.BaseTask, "wait_until", ok_wait):
                self.assertEqual("found", task.wait_until(lambda: False, time_out=10))
        finally:
            mouse_guard._waited_total -= 4.0
        self.assertEqual(10, calls[0])
        self.assertAlmostEqual(4.0, calls[1])


class FrontGivenBackTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def _run(self, front_before, pin, front_after=GAME):
        task = SimpleNamespace(_game_window_handles=lambda: {GAME})
        pinned, handed, seen = [], [], []
        foreground = [front_before]

        def action():
            seen.append(mouse_guard.borrowing())
            foreground[0] = front_after
            return "done"

        def hand_back(before, *_args):
            handed.append(before)
            return True

        with (
            mock.patch("win32gui.GetForegroundWindow", side_effect=lambda: foreground[0]),
            mock.patch("src.tasks.main_story.borrow.pin_on_top", side_effect=lambda w: pinned.append(w) or (lambda: pinned.append(-w))),
            mock.patch("src.tasks.main_story.borrow.hand_back", side_effect=hand_back),
        ):
            result = base_module._front_given_back(task, action, pin=pin)()
        return result, pinned, handed, seen

    def test_a_key_gives_the_players_window_back_and_hides_the_game(self):
        result, pinned, handed, seen = self._run(BROWSER, pin=True)
        self.assertEqual("done", result)
        self.assertEqual([BROWSER, -BROWSER], pinned)
        self.assertEqual([BROWSER], handed)
        self.assertEqual([True], seen)
        self.assertFalse(mouse_guard.borrowing())

    def test_a_real_mouse_press_shows_the_game_and_gives_the_window_back(self):
        _result, pinned, handed, _seen = self._run(BROWSER, pin=False)
        self.assertEqual([], pinned)
        self.assertEqual([BROWSER], handed)

    def test_game_already_in_front_is_left_as_it_is(self):
        _result, pinned, handed, seen = self._run(GAME, pin=True)
        self.assertEqual(([], [], [False]), (pinned, handed, seen))

    def test_a_window_the_player_switched_to_meanwhile_stays(self):
        _result, _pinned, handed, _seen = self._run(BROWSER, pin=True, front_after=777)
        self.assertEqual([], handed)

    def test_key_presses_borrow_and_real_mouse_presses_do_not_pin(self):
        import inspect

        source = inspect.getsource(BaseBD2Task)
        self.assertEqual(2, source.count("_front_given_back(self, action, pin=True)"))
        self.assertEqual(4, source.count("_front_given_back(self, action, pin=False)"))


class WindowSwitchKeysTest(unittest.TestCase):
    """Leo 2026-12-04 「或是按了alt tab這類的」: switching windows is not playing."""

    def test_alt_tab_and_win_keys_on_the_game_stop_nothing(self):
        from src.tasks.takeover import LLKHF_ALTDOWN, key_takeover

        SYSKEYDOWN, TAB, ESC = 0x0104, 0x09, 0x1B
        self.assertFalse(key_takeover(SYSKEYDOWN, LLKHF_ALTDOWN, TAB, game_in_front=True))
        self.assertFalse(key_takeover(SYSKEYDOWN, LLKHF_ALTDOWN, ESC, game_in_front=True))
        self.assertFalse(key_takeover(KEYDOWN, 0, ord("D"), game_in_front=True, win_down=True))
        self.assertFalse(key_takeover(KEYDOWN, 0, TAB, game_in_front=True, win_down=True))

    def test_alt_f4_and_plain_keys_still_count(self):
        from src.tasks.takeover import LLKHF_ALTDOWN, VK_F4, key_takeover

        self.assertTrue(key_takeover(0x0104, LLKHF_ALTDOWN, VK_F4, game_in_front=True))
        self.assertTrue(key_takeover(KEYDOWN, 0, 0x09, game_in_front=True))  # Tab alone


class TakeoverOutsideTheGameTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def _monitor(self):
        task = SimpleNamespace(name="一键完成日常", log_warning=mock.Mock())
        executor = SimpleNamespace(
            current_task=task,
            onetime_tasks=[task],
            interaction=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=GAME, top_hwnd=GAME, hwnds=[])),
        )
        executor.stop_current_task = mock.Mock()
        monitor = TakeoverMonitor(executor)
        monitor.in_clone = False
        monitor._take_over = lambda task, source: monitor._stop(task, source)
        return monitor, executor

    def _key(self, monitor):
        data = SimpleNamespace(flags=0, vkCode=ord("A"))
        with (
            mock.patch("win32gui.GetForegroundWindow", return_value=GAME),
            mock.patch("win32gui.GetAncestor", side_effect=lambda h, _flag: h),
        ):
            return monitor.on_key(KEYDOWN, data)

    def test_typing_while_the_front_is_borrowed_is_kept_off_and_stops_nothing(self):
        monitor, executor = self._monitor()
        listener = SimpleNamespace(suppress_event=mock.Mock(side_effect=_Suppressed))
        monitor._listeners = [SimpleNamespace(), listener]
        mouse_guard.borrow_start()
        with self.assertRaises(_Suppressed):
            self._key(monitor)
        executor.stop_current_task.assert_not_called()

    def test_a_key_on_the_game_still_stops_the_run(self):
        monitor, executor = self._monitor()
        self.assertIs(False, self._key(monitor))
        executor.stop_current_task.assert_called_once()

    def _click(self, monitor, point, client=(0, 0, 1920, 1080), origin=(0, 40)):
        data = SimpleNamespace(flags=0, pt=SimpleNamespace(x=point[0], y=point[1]))
        with (
            mock.patch("win32gui.WindowFromPoint", return_value=GAME),
            mock.patch("win32gui.GetForegroundWindow", return_value=GAME),
            mock.patch("win32gui.GetAncestor", side_effect=lambda h, _flag: h),
            mock.patch("win32gui.GetClientRect", return_value=client),
            mock.patch(
                "win32gui.ClientToScreen", side_effect=lambda _h, p: (p[0] + origin[0], p[1] + origin[1])
            ),
        ):
            self.assertIs(False, monitor.on_mouse(LBUTTONDOWN, data))

    def test_dragging_the_game_by_its_title_bar_stops_nothing(self):
        monitor, executor = self._monitor()
        self._click(monitor, (500, 20))  # the title bar, above the picture at y 40
        executor.stop_current_task.assert_not_called()

    def test_a_click_inside_the_game_still_stops_the_run(self):
        monitor, executor = self._monitor()
        self._click(monitor, (500, 500))
        executor.stop_current_task.assert_called_once()

    def test_the_live_test_stand_in_counts_as_the_player(self):
        # tools/sim_player.py: SendInput is flagged injected; its marker
        # makes it the player's own input for the live test.
        from src.tasks import takeover

        monitor, executor = self._monitor()
        data = SimpleNamespace(flags=takeover.LLKHF_INJECTED, vkCode=ord("A"), dwExtraInfo=takeover.SIMULATED_PLAYER)
        with (
            mock.patch("win32gui.GetForegroundWindow", return_value=GAME),
            mock.patch("win32gui.GetAncestor", side_effect=lambda h, _flag: h),
        ):
            monitor.on_key(KEYDOWN, data)
        executor.stop_current_task.assert_called_once()
        own = SimpleNamespace(flags=takeover.LLKHF_INJECTED, vkCode=ord("A"), dwExtraInfo=0)
        monitor2, executor2 = self._monitor()
        with (
            mock.patch("win32gui.GetForegroundWindow", return_value=GAME),
            mock.patch("win32gui.GetAncestor", side_effect=lambda h, _flag: h),
        ):
            monitor2.on_key(KEYDOWN, own)
        executor2.stop_current_task.assert_not_called()

    def test_every_real_mouse_event_tells_when_the_player_last_used_it(self):
        monitor, _executor = self._monitor()
        mouse_guard.set_hooked(True)
        self._click(monitor, (500, 20))
        self.assertFalse(mouse_guard.mouse_quiet())


if __name__ == "__main__":
    unittest.main()


class CoveredWheelTest(unittest.TestCase):
    """4K 2026-12-04: a posted wheel moves the list with the game covered
    (5 of 5, 600 px, same as in front); the game is left behind."""

    def _task(self, front):
        import numpy as np

        interaction = SimpleNamespace(scrolled=[], activated=[])
        interaction.scroll = lambda x, y, n: interaction.scrolled.append((x, y, n))
        interaction.force_activate = lambda: interaction.activated.append(True)
        task = _task()
        task._executor = SimpleNamespace(interaction=interaction)
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._game_in_foreground = lambda: front
        task.operate = lambda func, **_kwargs: func()
        return task, interaction

    def test_covered_game_gets_the_wheel_without_coming_forward(self):
        task, interaction = self._task(front=False)
        with mock.patch.object(base_module, "_front_given_back") as borrow:
            task.scroll_client((0.5, 0.5), -3)
        borrow.assert_not_called()
        self.assertEqual([], interaction.activated)
        self.assertEqual([(960, 540, -3)], interaction.scrolled)

    def test_game_in_front_is_scrolled_as_before(self):
        task, interaction = self._task(front=True)
        task.scroll_client((0.5, 0.5), -3)
        self.assertEqual([True], interaction.activated)
        self.assertEqual([(960, 540, -3)], interaction.scrolled)


class _Clock:
    """time.monotonic for the wait loop: each sleep moves it on."""

    def __init__(self, task, step):
        self.now = 1000.0
        self.step = step
        task.sleep = self.sleep
        task.slept = []
        self.task = task

    def sleep(self, seconds):
        self.task.slept.append(seconds)
        self.now += self.step

    def monotonic(self):
        return self.now


class MouseWaitHasAnEndTest(unittest.TestCase):
    """Leo 2026-12-12 「1234可以改」 (優化 2): the wait for the player's mouse
    had no end.  A button left reported held with a still cursor stops
    counting; a long wait is told once; a 定时启动 run stops waiting."""

    def setUp(self):
        _reset()
        self.addCleanup(_reset)
        mouse_guard.set_hooked(True)

    def _wait(self, task, step, quiet, scheduled=False):
        clock = _Clock(task, step)
        with (
            mock.patch.object(base_module.time, "monotonic", clock.monotonic),
            mock.patch.object(mouse_guard, "mouse_quiet", side_effect=quiet),
            mock.patch.object(BaseBD2Task, "_scheduled_run_now", staticmethod(lambda: scheduled)),
        ):
            task._wait_player_mouse()
        return clock

    def _logged(self, task):
        return [(call.args[0], call.kwargs) for call in task.log_info.call_args_list]

    def test_a_long_wait_is_told_once_and_still_waited(self):
        task = _task()
        answers = iter([False] * 200 + [True])
        self._wait(task, 1.0, lambda *_a, **_k: next(answers))
        told = [(text, kw) for text, kw in self._logged(task) if "已经等鼠标停下" in text]
        self.assertEqual(1, len(told))
        self.assertTrue(told[0][1].get("notify"))
        self.assertGreaterEqual(len(task.slept), 199)  # a manual run keeps waiting: the player uses the PC

    def test_a_scheduled_run_stops_waiting(self):
        task = _task()
        clock = self._wait(task, 1.0, lambda *_a, **_k: False, scheduled=True)
        self.assertLessEqual(clock.now - 1000.0, base_module.MOUSE_WAIT_SCHEDULED_MAX_SECONDS + 2)
        self.assertTrue(any("不再等" in text for text, _kw in self._logged(task)))

    def test_a_manual_run_is_not_cut_short(self):
        task = _task()
        answers = iter([False] * 400 + [True])
        clock = self._wait(task, 1.0, lambda *_a, **_k: next(answers))
        self.assertGreater(clock.now - 1000.0, base_module.MOUSE_WAIT_SCHEDULED_MAX_SECONDS)

    def test_a_button_held_with_a_still_cursor_is_not_waited_for(self):
        task = _task()
        task._mouse_button_held = lambda: True
        with mock.patch.object(mouse_guard, "player_still_for", return_value=base_module.MOUSE_HELD_STILL_IGNORE_SECONDS):
            self.assertFalse(task._mouse_button_held_by_player())
            self.assertFalse(task._mouse_button_held_by_player())
        logged = [text for text, _kw in self._logged(task) if "按键卡住" in text]
        self.assertEqual(1, len(logged))  # told once

    def test_a_button_held_while_the_mouse_moves_is_the_players(self):
        task = _task()
        task._mouse_button_held = lambda: True
        with mock.patch.object(mouse_guard, "player_still_for", return_value=2.0):
            self.assertTrue(task._mouse_button_held_by_player())

    def test_still_for_counts_from_the_last_player_mouse(self):
        mouse_guard.note_player_mouse(now=500.0)
        self.assertAlmostEqual(7.5, mouse_guard.player_still_for(now=507.5))

    def test_the_run_report_says_when_it_was_scheduled(self):
        from src.tasks import run_report

        with mock.patch.object(run_report, "active", return_value={"scheduled": True}):
            self.assertTrue(BaseBD2Task._scheduled_run_now())
        with mock.patch.object(run_report, "active", return_value=None):
            self.assertFalse(BaseBD2Task._scheduled_run_now())
