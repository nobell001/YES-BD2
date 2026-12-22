"""YES-BD2 #123 (2026-12-14, v0.5.45): the game ran on 主页 with the tool
connected to its window, yet the tool said 「游戏没开」 for 25 minutes and
一键日常 never started.  A game process whose Windows session could not be
read (推測: the game run as administrator, the tool not; WGC and
SetWindowPos were refused too) was dropped, so the game counted as closed.

Now such a process counts when it shows a window on this desktop, and is
"cannot tell" (None) otherwise, never "closed".
"""

import ctypes
import unittest
from types import SimpleNamespace
from unittest import mock

import psutil

from src.utils import game_process

OWN_SESSION = 1


def _process(pid, name="BrownDust II.exe"):
    return SimpleNamespace(pid=pid, info={"pid": pid, "name": name})


def _windll(sessions):
    """ProcessIdToSessionId: the session of each pid, or a failure (None)."""

    def session_of(pid, out):
        value = OWN_SESSION if pid not in sessions else sessions[pid]
        if value is None:
            return 0
        out._obj.value = value
        return 1

    return SimpleNamespace(kernel32=SimpleNamespace(ProcessIdToSessionId=session_of))


class GameRunningSessionUnreadTest(unittest.TestCase):
    def _found(self, processes, sessions, windows):
        with mock.patch.object(ctypes, "windll", _windll(sessions), create=True), mock.patch.object(
            psutil, "process_iter", lambda *_a, **_k: iter(processes)
        ), mock.patch.object(game_process, "get_game_exe_names", lambda: ["BrownDust II.exe"]), mock.patch.object(
            game_process, "_pids_with_windows", lambda: windows
        ):
            return game_process._game_processes()

    def test_unread_session_with_a_window_here_is_running(self):
        found = self._found([_process(12952)], {12952: None}, {12952, 7})
        self.assertEqual([12952], [p.pid for p in found])

    def test_unread_session_without_a_window_cannot_be_told(self):
        self.assertIsNone(self._found([_process(12952)], {12952: None}, {7}))

    def test_unread_session_and_windows_unknown_cannot_be_told(self):
        self.assertIsNone(self._found([_process(12952)], {12952: None}, None))

    def test_read_sessions_as_before(self):
        # This session's game; another session's (a 桌面分身) game is not ours.
        self.assertEqual([5], [p.pid for p in self._found([_process(5)], {}, set())])
        self.assertEqual([], self._found([_process(5)], {5: 2}, set()))
        self.assertEqual([], self._found([_process(5, "other.exe")], {}, set()))

    def test_one_read_game_is_enough(self):
        found = self._found([_process(5), _process(6)], {6: None}, set())
        self.assertEqual([5], [p.pid for p in found])

    def test_window_here_wins_over_the_session_numbers(self):
        # The same player on v0.5.49 (12-15): both sessions read, not equal,
        # the window connected on this desktop, still 「游戏没开」.
        self.assertEqual([5], [p.pid for p in self._found([_process(5)], {5: 2}, {5})])

    def test_own_session_unread_is_not_session_0(self):
        import os

        own = {os.getpid(): None}
        self.assertEqual([5], [p.pid for p in self._found([_process(5)], own, {5})])
        self.assertIsNone(self._found([_process(5)], own, set()))
        self.assertEqual([], self._found([], own, set()))

    def test_running_follows(self):
        with mock.patch.object(game_process, "_game_processes", return_value=None):
            self.assertIsNone(game_process.game_running())


if __name__ == "__main__":
    unittest.main()
