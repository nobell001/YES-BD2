"""Live 4K clone 2026-12-06 09:50: 回到主页 sent to the 桌面分身 ended in about
a second (「已回到主页。」), but the tool there kept saying the run was going,
「正在打开游戏」, for ten minutes until stopped.  The job check runs every 5 s
and only saw a run while the task was busy or enabled; a task that started
and ended between two checks was never seen, and with the game up the start
was never retried or dropped either."""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.ui.shell import actions, clone_flow, data


class QuickCloneJobTest(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(name="回到主页", enabled=False, start_time=0)
        self.state = {"now": 1000.0}
        clone_flow._started_job.clear()
        self.addCleanup(clone_flow._started_job.clear)
        clone_flow._waiting_job.clear()
        self.addCleanup(clone_flow._waiting_job.clear)
        for patch in (
            mock.patch.object(data, "busy", lambda: False),
            mock.patch.object(data, "waiting_for_login", lambda: False),
            mock.patch.object(data, "onetime_tasks", lambda: [self.task]),
            mock.patch.object(data, "current_task", lambda: None),
            mock.patch.object(actions, "game_running", lambda: True),
            mock.patch.object(clone_flow, "log_in_this_run"),
            mock.patch.object(clone_flow.time, "time", lambda: self.state["now"]),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        clone_flow._started_job.update(
            task=self.task, run_mode=None, by_player=True, at=1000.0, tries=0, seen=False
        )

    def ran_between_checks(self):
        # The executor picked it up 1 s after the press and it ended at once.
        self.task.start_time = 1001.0
        self.task.enabled = False

    def test_a_job_that_ran_between_two_checks_is_forgotten(self):
        self.ran_between_checks()
        self.state["now"] = 1005.0
        with mock.patch.object(actions, "start") as started:
            self.assertFalse(clone_flow._check_started_job())
        started.assert_not_called()
        self.assertEqual({}, clone_flow._started_job)

    def test_status_says_nothing_runs_after_it(self):
        self.ran_between_checks()
        self.state["now"] = 1005.0
        with mock.patch.object(actions, "start"):
            clone_flow._check_started_job()
        with mock.patch("src.tasks.run_report.active", return_value=None):
            status = clone_flow.run_status()
        self.assertFalse(status["running"])
        self.assertNotEqual("正在打开游戏", status["stage"])

    def test_an_earlier_run_does_not_count(self):
        self.task.start_time = 900.0  # ran before this press
        self.state["now"] = 1005.0
        with mock.patch.object(actions, "start"):
            clone_flow._check_started_job()
        self.assertTrue(clone_flow._started_job)
        self.assertFalse(clone_flow._started_job["seen"])


if __name__ == "__main__":
    unittest.main()
