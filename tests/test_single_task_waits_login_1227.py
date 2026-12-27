"""A single task started on the title screen runs once the login is home.

Live 4K clone 2026-12-27 09:07 (v0.6.10): the first 回到主页 after the game
was opened again ended on the title screen.  The same in a player's log
(YES-BD2 #157, 塔洛斯战术教材, 2026-12-19 15:02): 开始 with the game closed, the
tool opened it, the task met the title screen four times in 12 s and failed;
the login, which cannot go on while a run does, was home 14 s later and
nothing ran until the player pressed 开始 again.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import recovery
from src.tasks.BaseBD2Task import LOGIN_WAITS_MAX, BaseBD2Task
from src.tasks.DailyBatchTask import DailyBatchTask, WeeklyBatchTask
from src.tasks.FishingTask import FishingTask
from src.tasks.recovery import ReturnHomeTask
from src.tasks.run_history import NOT_STARTED_KEY
from src.tasks.SoulWagerTask import SoulWagerTask
from src.tasks.TalosTask import TalosTask
from src.tasks.trigger.AutoLoginTask import AutoLoginTask


class SingleTaskTest(unittest.TestCase):
    def make(self, cls=TalosTask, enabled=True, finished=False):
        task = object.__new__(cls)
        login = object.__new__(AutoLoginTask)
        login._enabled, login._finished = enabled, finished
        self.started, self.shown, self.ran = [], {}, []
        executor = SimpleNamespace(
            onetime_tasks=[task],
            current_task=task,
            get_task_by_class={cls: task, AutoLoginTask: login}.get,
            enqueue_onetime_task=lambda one: self.started.append(one) or True,
        )
        task._executor = login._executor = executor
        task.name = "塔洛斯战术教材"
        task.info, task.info_set = self.shown, self.shown.__setitem__
        for each in (task, login):
            each.log_info = each.log_warning = lambda *_a, **_k: None
        # What makes a run a real one (guarded_run), without a screen.
        task._action_interval_lock = object()
        task._accounts_stop = task._setup_stops = lambda: False
        task.run_claim = lambda: self.ran.append(1) or True
        task.log_completion = lambda *_a, **_k: None
        patches = (
            mock.patch("src.tasks.BaseBD2Task.game_size.fixed_for_run", lambda _t: mock.MagicMock()),
            mock.patch("src.tasks.BaseBD2Task.game_day_login.on_old_day", lambda: False),
            mock.patch("src.tasks.BaseBD2Task._run_tallied", lambda t, run, args, kwargs, *_a: run(t, *args, **kwargs)),
        )
        for each in patches:
            each.start()
            self.addCleanup(each.stop)
        return task, login

    def at_title(self, title=True):
        def recover(task, *_a, **_k):
            task._recovery_saw_title = title
            task._recovery_why = recovery.TITLE_WHY if title else ""
            return not title

        patch = mock.patch.object(recovery, "recover_to_home", recover)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_waits_for_the_login_and_is_started_by_it(self):
        task, login = self.make()
        self.at_title()
        self.assertTrue(task.run())  # not a failure
        self.assertEqual([], self.ran)
        self.assertIn("等自动登录", self.shown["状态"])
        self.assertIn(NOT_STARTED_KEY, self.shown)  # 今天做完了 is not written down
        self.assertTrue(login._gated_batch_waiting())
        self.assertEqual(task.name, login._waiting_run_name())
        login._release_login_gated_batch()
        self.assertEqual([task], self.started)
        self.assertTrue(task._enabled)
        self.assertNotIn(NOT_STARTED_KEY, self.shown)
        login._release_login_gated_batch()
        self.assertEqual([task], self.started)  # once
        self.at_title(False)
        self.assertTrue(task.run())
        self.assertEqual([1], self.ran)

    def test_return_home_waits_too(self):
        task, login = self.make(ReturnHomeTask)
        self.at_title()
        self.assertTrue(task.run())
        self.assertTrue(task._start_after_login)
        login._release_login_gated_batch()
        self.assertEqual([task], self.started)

    def test_no_login_to_wait_for(self):
        for state in ({"enabled": False}, {"finished": True}):
            with self.subTest(**state):
                task, _login = self.make(ReturnHomeTask, **state)
                self.at_title()
                self.assertFalse(task.run())
                self.assertIn("回到主页失败", self.shown["状态"])
                self.assertIn("标题画面", task._why)
                self.assertFalse(task._start_after_login)

    def test_a_start_that_met_no_title_screen_runs_at_once(self):
        task, _login = self.make()
        self.at_title(False)
        self.assertTrue(task.run())
        self.assertEqual([1], self.ran)
        self.assertFalse(task._start_after_login)

    def test_an_item_of_the_batch_leaves_the_waiting_to_the_batch(self):
        task, _login = self.make()
        task._executor.current_task = object()
        self.at_title()
        task.run()
        self.assertFalse(task._start_after_login)

    def test_it_waits_only_so_often(self):
        task, _login = self.make(ReturnHomeTask)
        self.at_title()
        for _ in range(LOGIN_WAITS_MAX):
            self.assertTrue(task.run())
        self.assertFalse(task.run())
        task.cancel_resume()  # the player presses 开始
        self.assertTrue(task.run())

    def test_stop_and_a_login_given_up_end_the_wait(self):
        task, login = self.make(ReturnHomeTask)
        self.at_title()
        task.run()
        task.cancel_resume()
        login._release_login_gated_batch()
        self.assertEqual([], self.started)
        task.run()
        task.disable = mock.Mock()
        self.assertTrue(login._cancel_login_gated_batches())
        task.disable.assert_called_once()
        self.assertIn("没有执行", self.shown["状态"])
        self.assertFalse(login._gated_batch_waiting())

    def test_the_runs_with_their_own_way_keep_it(self):
        for cls in (DailyBatchTask, WeeklyBatchTask):
            self.assertFalse(issubclass(cls, BaseBD2Task))
        for cls in (FishingTask, SoulWagerTask):
            with self.subTest(cls=cls.__name__):
                self.assertFalse(cls._waits_the_common_way())
        self.assertTrue(BaseBD2Task._waits_the_common_way())
        self.assertTrue(TalosTask._waits_the_common_way())


if __name__ == "__main__":
    unittest.main()
