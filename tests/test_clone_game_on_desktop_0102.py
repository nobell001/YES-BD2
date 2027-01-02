"""The 桌面分身 opened while the game is still open on the desktop.

One account in two games: each login throws the other out.  Asked for by
YES-BD2 PR #126 (954708775).  A press is asked first; 打开就自动跑 and 定时启动
run on the desktop, where the game is, and say so.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.ui.shell import clone_flow
from src.utils import clone_desktop, game_process

TASK = SimpleNamespace(name="一键完成日常")


class _Flow(unittest.TestCase):
    def setUp(self):
        self.running = True
        self.tool = False
        self.answer = True
        self.box = mock.Mock(side_effect=lambda *a, **k: self.answer)
        for patch in (
            mock.patch.object(clone_desktop, "in_clone", return_value=False),
            mock.patch.object(
                clone_desktop, "tool_running_in_clone", side_effect=lambda: self.tool
            ),
            mock.patch.object(clone_desktop, "ready", return_value=True),
            mock.patch.object(clone_desktop, "read_status", return_value=None),
            mock.patch.object(
                clone_desktop, "viewer_running", side_effect=lambda: self.tool
            ),
            mock.patch.object(clone_desktop, "request_job"),
            mock.patch.object(clone_desktop, "clear_job"),
            mock.patch.object(clone_desktop, "open_viewer", return_value=True),
            mock.patch.object(clone_desktop, "saved_sign_in", return_value=True),
            mock.patch.object(clone_desktop, "is_admin", return_value=True),
            mock.patch.object(clone_flow, "available", return_value=True),
            mock.patch.object(clone_flow, "ready_to_go", return_value=True),
            mock.patch.object(clone_flow, "message"),
            mock.patch.object(clone_flow, "_launch", mock.Mock()),
            mock.patch.object(clone_flow.ask_box, "ask", self.box),
            mock.patch.object(game_process, "game_running", side_effect=lambda: self.running),
        ):
            patch.start()
            self.addCleanup(patch.stop)


class PressTest(_Flow):
    def test_asked_first_and_opened_on_yes(self):
        self.assertTrue(clone_flow.open_clone(object(), TASK, "all"))
        self.box.assert_called_once()
        clone_desktop.open_viewer.assert_called_once_with()

    def test_no_opens_nothing_and_leaves_no_job(self):
        self.answer = False
        self.assertFalse(clone_flow.open_clone(object(), TASK, "all"))
        self.assertFalse(clone_flow.open_clone(object()))  # 无限抽抽乐 opens it without a task
        clone_desktop.open_viewer.assert_not_called()
        clone_desktop.request_job.assert_not_called()

    def test_not_asked_with_the_game_closed_or_unknown(self):
        for running in (False, None):
            with self.subTest(running=running):
                self.running = running
                self.assertTrue(clone_flow.open_clone(object(), TASK, "all"))
                self.box.assert_not_called()

    def test_not_asked_when_the_tool_in_the_clone_takes_it(self):
        self.tool = True
        self.assertTrue(clone_flow.open_clone(object(), TASK, "all"))
        self.box.assert_not_called()
        clone_desktop.open_viewer.assert_not_called()


class AutomaticStartTest(_Flow):
    def test_it_runs_on_the_desktop_and_says_why(self):
        for scheduled in (False, True):
            self.assertEqual(
                clone_flow.AUTO_GAME_ON_DESKTOP, clone_flow.auto_problem(scheduled)
            )

    def test_the_game_closed_goes_to_the_clone_as_before(self):
        for running in (False, None):
            self.running = running
            self.assertIsNone(clone_flow.auto_problem(True))

    def test_the_tool_already_in_the_clone_takes_it(self):
        self.tool = True
        self.assertIsNone(clone_flow.auto_problem(True))

    def test_the_other_reasons_come_first(self):
        with mock.patch.object(clone_desktop, "is_admin", return_value=False):
            self.assertEqual(clone_flow.AUTO_NOT_ADMIN, clone_flow.auto_problem(True))

    def test_an_automatic_open_never_asks(self):
        # The game opened in the second after auto_problem: nobody can answer.
        self.assertTrue(clone_flow.auto_start(object(), TASK, None, {}))
        self.box.assert_not_called()


if __name__ == "__main__":
    unittest.main()
