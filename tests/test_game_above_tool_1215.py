"""YES-BD2 #123: an elevated game with a tool that is not elevated is said, not run.

Player log 12-14: one game window (hwnd 1443054) from 12:41 to 15:38.  The
v0.5.43 tool captured it with WGC and resized it; after the auto-update to
v0.5.45 at 15:05 that same window refused the tool every time (WGC
CreateForWindow 0x80070005, SetWindowPos 「拒绝访问」, its session
unreadable → 「游戏没开」 25 minutes).  The game, opened by the elevated tool
before, ran as Administrator; the updated tool did not.  v0.5.47 (#822)
counts such a game as open, but Windows still drops every click the tool
sends it.  Now the start says why and how to fix it instead of failing every
item.
"""

import ctypes
import unittest
from types import SimpleNamespace
from unittest import mock

import psutil

from src.ui.shell import actions
from src.utils import game_process


def _process(pid, name="BrownDust II.exe"):
    return SimpleNamespace(pid=pid, info={"pid": pid, "name": name})


class GameAboveToolTest(unittest.TestCase):
    def _above(self, *, admin, processes, windows, elevated):
        with mock.patch.object(game_process, "_tool_is_admin", lambda: admin), mock.patch.object(
            psutil, "process_iter", lambda *_a, **_k: iter(processes)
        ), mock.patch.object(game_process, "get_game_exe_names", lambda: ["BrownDust II.exe"]), mock.patch.object(
            game_process, "_pids_with_windows", lambda: windows
        ), mock.patch.object(game_process, "_process_elevated", lambda pid: elevated.get(pid)):
            return game_process.game_above_tool()

    def test_issue_123_elevated_game_tool_not(self):
        self.assertTrue(
            self._above(admin=False, processes=[_process(12952)], windows={12952}, elevated={12952: True})
        )

    def test_tool_elevated_reaches_any_game(self):
        self.assertFalse(
            self._above(admin=True, processes=[_process(12952)], windows={12952}, elevated={12952: True})
        )

    def test_game_not_elevated_is_fine(self):
        self.assertFalse(
            self._above(admin=False, processes=[_process(5)], windows={5}, elevated={5: False})
        )

    def test_windows_will_not_say_is_not_a_refusal(self):
        self.assertFalse(
            self._above(admin=False, processes=[_process(5)], windows={5}, elevated={5: None})
        )

    def test_game_without_a_window_here_is_not_ours(self):
        # A 桌面分身's game has no window on this desktop.
        self.assertFalse(
            self._above(admin=False, processes=[_process(5)], windows={7}, elevated={5: True})
        )
        self.assertFalse(
            self._above(admin=False, processes=[_process(5)], windows=None, elevated={5: True})
        )

    def test_no_game_or_other_program(self):
        self.assertFalse(self._above(admin=False, processes=[], windows={5}, elevated={}))
        self.assertFalse(
            self._above(admin=False, processes=[_process(5, "other.exe")], windows={5}, elevated={5: True})
        )

    def test_process_elevated_reads_the_token(self):
        calls = []

        def open_process(access, inherit, pid):
            calls.append(("open", access, pid))
            return 99

        def open_token(handle, access, out):
            out._obj.value = 77
            return 1

        def token_info(token, klass, out, size, needed):
            calls.append(("info", klass))
            out._obj.value = 1
            return 1

        kernel32 = SimpleNamespace(OpenProcess=open_process, CloseHandle=lambda h: 1)
        advapi32 = SimpleNamespace(OpenProcessToken=open_token, GetTokenInformation=token_info)
        with mock.patch.object(
            ctypes, "windll", SimpleNamespace(kernel32=kernel32, advapi32=advapi32), create=True
        ):
            self.assertTrue(game_process._process_elevated(12952))
        self.assertIn(("open", game_process.PROCESS_QUERY_LIMITED_INFORMATION, 12952), calls)
        self.assertIn(("info", game_process.TOKEN_ELEVATION), calls)

    def test_process_elevated_unknown_when_refused(self):
        kernel32 = SimpleNamespace(OpenProcess=lambda *a: 0, CloseHandle=lambda h: 1)
        with mock.patch.object(
            ctypes, "windll", SimpleNamespace(kernel32=kernel32, advapi32=SimpleNamespace()), create=True
        ):
            self.assertIsNone(game_process._process_elevated(12952))


class StartRefusedTest(unittest.TestCase):
    def test_start_says_why_and_does_not_start(self):
        from src.ui.shell import clone_flow, data

        task = SimpleNamespace(name="一键完成日常", enabled=False, paused=False, config={})
        app = SimpleNamespace(start_controller=mock.Mock())
        warned = []
        with (
            mock.patch.object(data, "busy", return_value=False),
            mock.patch.object(data, "og", return_value=SimpleNamespace(app=app)),
            mock.patch.object(clone_flow, "busy_in_clone", return_value=False),
            mock.patch.object(clone_flow, "end_idle_clone", return_value=True),
            mock.patch.object(actions, "game_above_tool", return_value=True),
            mock.patch.object(actions, "_warn", lambda _w, text: warned.append(text)),
            mock.patch.object(actions, "wake_login", lambda: None),
        ):
            self.assertFalse(actions.start(task, here=True))
        self.assertEqual([game_process.GAME_ABOVE_TOOL_MESSAGE], warned)
        app.start_controller.start.assert_not_called()

    def test_check_errors_never_block(self):
        with mock.patch("src.utils.game_process.game_above_tool", side_effect=OSError("x")):
            self.assertFalse(actions.game_above_tool())


if __name__ == "__main__":
    unittest.main()
