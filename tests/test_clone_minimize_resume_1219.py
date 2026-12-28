"""4K 12-19: the game minimized in the clone → ok paused the run (「Paused
because game window is minimized or out of screen!」) and nobody there can
press 开始; the clone brought the game back but the run stayed paused.  The
clone now starts the executor again once the game window is back, and only
after a pause of that kind."""

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from src.ui.shell import clone_flow


class ResumeAfterWindowPauseTests(unittest.TestCase):
    def setUp(self):
        clone_flow._window_pause["at"] = 0.0
        self.executor = SimpleNamespace(paused=True, starts=0)
        self.executor.start = lambda: setattr(self.executor, "starts", self.executor.starts + 1)
        self.iconic = False
        self.fronts = []
        patches = [
            mock.patch.object(clone_flow.data, "executor", lambda: self.executor),
            mock.patch.object(clone_flow, "_game_window", lambda: 42),
            mock.patch.object(clone_flow, "_game_hung", lambda _hwnd: False),
            mock.patch.dict(sys.modules, {"win32gui": SimpleNamespace(IsIconic=lambda _h: self.iconic)}),
            mock.patch("src.tasks.BaseBD2Task._set_foreground_attached", lambda h: self.fronts.append(h) or "front"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_window_pause_is_undone_once_the_game_is_back(self):
        clone_flow.remember_notice(clone_flow.WINDOW_PAUSE_TEXT, None, True, True, "start")
        self.iconic = True
        clone_flow._resume_after_window_pause()
        self.assertEqual(0, self.executor.starts)
        self.assertEqual([42], self.fronts)
        self.iconic = False
        clone_flow._resume_after_window_pause()
        self.assertEqual(1, self.executor.starts)
        clone_flow._resume_after_window_pause()
        self.assertEqual(1, self.executor.starts)

    def test_other_pauses_are_left_alone(self):
        clone_flow.remember_notice("别的通知", None, False, True)
        clone_flow._resume_after_window_pause()
        self.assertEqual(0, self.executor.starts)

    def test_started_some_other_way_forgets_the_pause(self):
        clone_flow.remember_notice(clone_flow.WINDOW_PAUSE_TEXT, None, True, True)
        self.executor.paused = False
        clone_flow._resume_after_window_pause()
        self.executor.paused = True
        clone_flow._resume_after_window_pause()
        self.assertEqual(0, self.executor.starts)


if __name__ == "__main__":
    unittest.main()
