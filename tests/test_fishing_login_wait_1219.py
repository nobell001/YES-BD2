"""自动钓鱼 on the title screen waits for the auto-login and goes on.

4K 12-19 (page check): started on TOUCH TO START, recovery handed the screen
to the auto-login and fishing ended with 「自己回主页也没成功」; the login went
in a second later and nothing fished.  Now the run ends as waiting, and the
auto-login starts it again once home (the way 一键日常 waits).
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from src.tasks import FishingTask as task_file
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, login_gated_classes


class Executor:
    def __init__(self, fishing, login):
        self.fishing, self.login, self.enqueued = fishing, login, []

    def get_task_by_class(self, cls):
        if cls is task_file.FishingTask:
            return self.fishing
        if cls is AutoLoginTask:
            return self.login
        return None

    def enqueue_onetime_task(self, task):
        self.enqueued.append(task)
        return True


def make(enter_results, login_finished=False, login_enabled=True, title=True):
    task = object.__new__(task_file.FishingTask)
    task.info, task.logs = {}, []
    task.info_set = lambda k, v: task.info.__setitem__(k, v)
    task.log_info = task.log_warning = lambda m, *_a, **_k: task.logs.append(m)
    task.config = {task_file.COUNT_KEY: 5, task_file.CLEAR_FIRST_KEY: False, task_file.SELL_KEY: False}
    login = SimpleNamespace(_enabled=login_enabled, _finished=login_finished)
    task._executor = Executor(task, login)
    results = iter(enter_results)

    def enter():
        ok = next(results, False)
        if not ok and title:
            task._recovery_saw_title = True  # recovery met TOUCH TO START
        return ok

    task.enter_fishing = enter
    task._entry_place = lambda: False
    return task, login


class FishingWaitsForLoginTest(unittest.TestCase):
    def test_title_screen_at_start_waits_and_login_starts_it_again(self):
        task, _login = make([False])
        self.assertTrue(task.run())
        self.assertTrue(task._start_after_login)
        self.assertIn("等自动登录", task.info["状态"])
        self.assertFalse(any("自己回主页也没成功" in m for m in task.logs))
        executor = task.executor
        self.assertTrue(task_file.FishingTask.release_after_login(executor))
        self.assertEqual([task], executor.enqueued)
        self.assertFalse(task._start_after_login)
        self.assertTrue(task._enabled)

    def test_auto_login_releases_waiting_fishing(self):
        self.assertIn(task_file.FishingTask, login_gated_classes())
        task, login = make([False])
        task.run()
        login.executor = task.executor
        AutoLoginTask._release_login_gated_batch(login)
        self.assertEqual([task], task.executor.enqueued)

    def test_no_auto_login_stops_as_before(self):
        for kw in ({"login_enabled": False}, {"login_finished": True}, {"title": False}):
            with self.subTest(**kw):
                task, _login = make([False], **kw)
                self.assertFalse(task.run())
                self.assertFalse(getattr(task, "_start_after_login", False))

    def test_counts_carry_over_after_a_mid_run_wait(self):
        task, _login = make([True])
        task.rounds, task.caught, task.escaped, task.unread = 3, 2, 1, 0
        task._recovery_saw_title = True
        self.assertTrue(task._wait_for_login(keep_counts=True))
        self.assertEqual((3, 2, 1, 0), task._carry_counts)
        task.enter_fishing = lambda: setattr(task, "_recovery_saw_title", True) or False
        task.run()  # comes back, meets the title again before any fish
        self.assertEqual((3, 2, 1, 0), task._carry_counts)
        self.assertEqual("3/5", task.info["钓鱼"])

    def test_waits_at_most_a_few_times_per_start(self):
        task, _login = make([False] * 10)
        for _ in range(task_file.LOGIN_RESUMES_MAX):
            self.assertTrue(task.run())
        self.assertFalse(task.run())
        self.assertFalse(task._start_after_login)
        task.cancel_resume()  # the player presses 开始
        self.assertTrue(task.run())


class FishingReopensClosedGameTest(unittest.TestCase):
    """4K 12-19: Alt+F4 mid-run → ~2 min later 「未能从 BD2 截取画面」, no reopen."""

    def make(self, gone=True):
        from unittest import mock

        import ok

        task, login = make([True])
        login._reset_login_state = lambda _why: setattr(login, "_finished", False)
        login._finished, login._enabled = True, False
        task.sleep = lambda _s: None
        task.log_error = lambda *_a, **_k: None
        task.rounds, task.caught, task.escaped, task.unread = 7, 6, 1, 0

        def broken():
            raise RuntimeError("未能从 BD2 截取画面：游戏窗口不见了，游戏可能被关掉了。")

        task._run = broken
        task._game_gone = lambda: gone
        opened = []
        app = SimpleNamespace(start_controller=SimpleNamespace(start=opened.append))
        patch = mock.patch.object(ok, "og", SimpleNamespace(app=app))
        patch.start()
        self.addCleanup(patch.stop)
        return task, login, opened

    def test_closed_game_is_opened_again_and_fishing_waits_for_login(self):
        task, login, opened = self.make()
        self.assertTrue(task.run())
        self.assertEqual([None], opened)
        self.assertTrue(task._start_after_login)
        self.assertEqual((7, 6, 1, 0), task._carry_counts)
        self.assertTrue(login._enabled)
        self.assertFalse(login._finished)

    def test_a_running_game_raises_as_before(self):
        task, _login, opened = self.make(gone=False)
        with self.assertRaises(RuntimeError):
            task.run()
        self.assertEqual([], opened)

    def test_reopens_at_most_a_few_times_per_start(self):
        task, _login, opened = self.make()
        for _ in range(task_file.LOGIN_RESUMES_MAX):
            self.assertTrue(task.run())
        with self.assertRaises(RuntimeError):
            task.run()
        self.assertEqual(task_file.LOGIN_RESUMES_MAX, len(opened))


class NoFrameWithGameGoneTest(unittest.TestCase):
    """4K 12-19 retest: the closed game was noticed only 108 s later."""

    def test_no_frame_and_no_game_raises_at_once(self):
        from unittest import mock

        task = object.__new__(task_file.FishingTask)
        task._executor = SimpleNamespace(next_frame=lambda: None, interaction=None)
        task._game_gone = lambda: True
        with mock.patch("src.utils.game_process.game_running", return_value=False):
            with self.assertRaises(RuntimeError) as caught:
                task.next_frame()
        self.assertIn("游戏窗口不见了", str(caught.exception))

    def test_no_frame_with_the_game_running_returns_none(self):
        task = object.__new__(task_file.FishingTask)
        task._executor = SimpleNamespace(next_frame=lambda: None, interaction=None)
        task._game_gone = lambda: False
        self.assertIsNone(task.next_frame())


if __name__ == "__main__":
    unittest.main()
