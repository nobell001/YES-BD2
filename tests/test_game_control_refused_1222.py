"""YES-BD2 #123, the player's comments of 2026-12-15 on v0.5.49: the tool WAS
elevated, yet Windows refused it the game window (WGC 0x80070005, SetWindowPos
5, SetCursorPos 232/0).  #831 only looks for a tool that is not elevated, so
the player was told nothing.  Now the start asks Windows itself and says so.
"""

import ctypes
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from src.ui.shell import actions
from src.utils import game_control, player_fix


class Error(Exception):
    def __init__(self, winerror):
        super().__init__(winerror, "SetWindowPos", "")
        self.winerror = winerror


def _refused(*, code=None, hung=False):
    calls = []

    def set_window_pos(*args):
        calls.append(args)
        if code is not None:
            raise Error(code)

    con = SimpleNamespace(
        SWP_NOSIZE=1, SWP_NOMOVE=2, SWP_NOZORDER=4, SWP_NOACTIVATE=16, SWP_NOOWNERZORDER=512
    )
    windll = SimpleNamespace(user32=SimpleNamespace(IsHungAppWindow=lambda _hwnd: hung))
    with (
        mock.patch.dict(
            sys.modules,
            {
                "win32gui": SimpleNamespace(SetWindowPos=set_window_pos),
                "win32con": con,
                "pywintypes": SimpleNamespace(error=Error),
            },
        ),
        mock.patch.object(ctypes, "windll", windll, create=True),
    ):
        return game_control.control_refused(77), calls


class ControlRefusedTest(unittest.TestCase):
    def test_access_denied_is_a_refusal(self):
        refused, calls = _refused(code=5)
        self.assertTrue(refused)
        # Moves, sizes, raises and activates nothing.
        self.assertEqual([(77, 0, 0, 0, 0, 0, 1 | 2 | 4 | 16 | 512)], calls)

    def test_anything_else_is_not(self):
        self.assertFalse(_refused()[0])
        self.assertFalse(_refused(code=1400)[0])  # the window just closed

    def test_a_hung_game_is_not_asked(self):
        self.assertEqual((False, []), _refused(code=5, hung=True))


class StartRefusalTest(unittest.TestCase):
    def setUp(self):
        game_control._told.clear()
        self.addCleanup(game_control._told.clear)
        self.lines = []
        for name, value in (
            ("game_window", lambda: 77),
            ("control_refused", lambda _hwnd: True),
            ("facts", lambda _hwnd: "admin=True"),
            ("_log", self.lines.append),
        ):
            patcher = mock.patch.object(game_control, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_told_once_then_the_next_press_starts(self):
        self.assertEqual(game_control.CONTROL_REFUSED_MESSAGE, game_control.start_refusal())
        self.assertIsNone(game_control.start_refusal())
        self.assertEqual(2, len(self.lines))  # the facts are logged each time
        self.assertIn("admin=True", self.lines[0])

    def test_another_game_window_is_told_again(self):
        game_control.start_refusal()
        with mock.patch.object(game_control, "game_window", lambda: 78):
            self.assertIsNotNone(game_control.start_refusal())

    def test_no_game_or_no_refusal_starts(self):
        with mock.patch.object(game_control, "game_window", lambda: None):
            self.assertIsNone(game_control.start_refusal())
        with mock.patch.object(game_control, "control_refused", lambda _hwnd: False):
            self.assertIsNone(game_control.start_refusal())
        self.assertEqual([], self.lines)


class FactsTest(unittest.TestCase):
    def test_what_windows_will_not_say_does_not_stop_the_rest(self):
        with (
            mock.patch.object(game_control, "_admin", lambda: True),
            mock.patch.object(game_control, "_integrity", side_effect=Error(5)),
            mock.patch.object(game_control, "_started_by", lambda: "codex.exe < explorer.exe"),
        ):
            line = game_control.facts(77)
        self.assertIn("admin=True", line)
        self.assertIn("integrity=? (Error 5)", line)
        self.assertIn("started_by=codex.exe < explorer.exe", line)


class StartButtonTest(unittest.TestCase):
    def _start(self, window, refusal):
        from src.ui.shell import clone_flow, data

        task = SimpleNamespace(name="每日跑商", enabled=False, paused=False, config={})
        app = SimpleNamespace(start_controller=mock.Mock())
        warned = []
        with (
            mock.patch.object(data, "busy", return_value=False),
            mock.patch.object(data, "og", return_value=SimpleNamespace(app=app)),
            mock.patch.object(clone_flow, "busy_in_clone", return_value=False),
            mock.patch.object(clone_flow, "end_idle_clone", return_value=True),
            mock.patch.object(actions, "game_above_tool", return_value=False),
            mock.patch.object(actions, "control_refusal", refusal),
            mock.patch.object(actions, "rearm_login_for_closed_game", lambda: None),
            mock.patch.object(actions, "show_minimized_game", lambda *_a: None),
            mock.patch.object(actions, "_warn", lambda _w, text: warned.append(text)),
            mock.patch.object(actions, "wake_login", lambda: None),
            mock.patch("src.ui.shell.fps_notice.go_ahead", return_value=True),
        ):
            actions.start(task, here=True, window=window)
        return warned, app.start_controller.start

    def test_a_pressed_start_says_why(self):
        warned, started = self._start(object(), lambda: game_control.CONTROL_REFUSED_MESSAGE)
        self.assertEqual([game_control.CONTROL_REFUSED_MESSAGE], warned)
        started.assert_not_called()

    def test_a_scheduled_start_is_never_held(self):
        refusal = mock.Mock()
        _warned, started = self._start(None, refusal)
        refusal.assert_not_called()
        started.assert_called_once()

    def test_check_errors_never_block(self):
        with mock.patch.object(game_control, "start_refusal", side_effect=OSError("x")):
            self.assertIsNone(actions.control_refusal())

    def test_the_marker_stays_out_of_the_note(self):
        shown = []
        bar = SimpleNamespace(warning=lambda _title, text, **_k: shown.append(text))
        with mock.patch.dict(
            sys.modules, {"qfluentwidgets": SimpleNamespace(InfoBar=bar, InfoBarPosition=mock.Mock())}
        ):
            actions._warn(object(), game_control.CONTROL_REFUSED_MESSAGE)
        self.assertEqual([player_fix.strip(game_control.CONTROL_REFUSED_MESSAGE)], shown)


if __name__ == "__main__":
    unittest.main()
