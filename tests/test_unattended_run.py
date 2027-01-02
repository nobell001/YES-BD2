"""无人值守: ``main.py -t N -e`` runs to its real end and says how it went.

ok-manager issue #162 (Leo 2026-12-31): its queue (and AUTO-MAS) starts a tool
with ok-script's ``-t 1 -e``.  一键日常 returns at once while the game is not
logged in and starts again after the login; ok-script took that first return
for the end, closed the game and exited with 0.
"""

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import ok.task.TaskExecutor as executor_module
from ok.task.exceptions import FinishedException, TaskDisabledException
from PySide6.QtWidgets import QApplication

import tests.test_daily_batch_task as batch_tests
from src.tasks import run_report
from src.tasks.DailyBatchTask import DailyBatchChild
from src.tasks.trigger.AutoLoginTask import AutoLoginTask
from src.ui.shell import actions, clone_flow, data, unattended_run
from src.utils import player_call, unattended

ROOT = Path(__file__).resolve().parents[1]
setUpModule = batch_tests.setUpModule
tearDownModule = batch_tests.tearDownModule


class FlagsTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(unattended._reset)

    def test_task_and_exit_are_taken_off(self):
        for flags in (["-t", "1", "-e"], ["-t", "1", "-e", "--headless"], ["--task=1", "--exit"]):
            unattended._reset()
            argv = ["main.py", *flags, "--in-clone"]
            self.assertTrue(unattended.take_flags(argv))
            self.assertEqual(["main.py", "--in-clone"], argv)
            self.assertEqual(1, unattended.task_number)

    def test_anything_else_stays_as_it_was(self):
        for flags in ([], ["-t", "2"], ["-e"], ["-t", "x", "-e"], ["-t"], ["--scheduled-start"]):
            argv = ["main.py", *flags]
            self.assertFalse(unattended.take_flags(argv))
            self.assertEqual(["main.py", *flags], argv)
            self.assertFalse(unattended.active())
            self.assertEqual(0, unattended.exit_code(0))

    def test_the_first_result_stays_and_is_one_line(self):
        unattended.task_number = 1
        lines = []
        self.assertEqual(1, unattended.report(unattended.FAILED, "第一行\n第二行", lines.append))
        self.assertEqual(1, unattended.report(unattended.DONE, "晚了", lines.append))
        self.assertEqual(["YES-BD2 RESULT code=1 status=failed reason=第一行 第二行"], lines)
        self.assertEqual(1, unattended.exit_code(0))

    def test_a_tool_closed_before_the_end_never_exits_with_0(self):
        unattended.task_number = 1
        with mock.patch.object(unattended, "_print") as said:
            self.assertEqual(unattended.FAILED, unattended.exit_code(0))
        self.assertIn("status=failed", said.call_args.args[0])

    def test_no_console_is_fine(self):
        with mock.patch.object(sys, "stdout", None):
            unattended._print("x")

    def test_a_call_for_the_player_counts_only_when_nobody_is_there(self):
        task = mock.MagicMock()
        player_call.call(task, "要你自己做")
        self.assertEqual("", unattended.person_needed)
        unattended.task_number = 1
        player_call.call(task, "要你自己做")
        player_call.call(task, "第二件")
        self.assertEqual("要你自己做", unattended.person_needed)


class MainEntryTest(unittest.TestCase):
    """main.py itself, up to the point where the window would come."""

    def _main(self, before: str, *flags: str):
        code = (
            "import ctypes, runpy, sys\n"
            "if hasattr(ctypes, 'windll'):\n"
            "    ctypes.windll.user32.MessageBoxW = lambda *a: sys.exit('message box')\n"
            f"{before}\n"
            f"sys.argv = [{str(ROOT / 'main.py')!r}, *{list(flags)!r}]\n"
            f"runpy.run_path({str(ROOT / 'main.py')!r}, run_name='__main__')\n"
        )
        path = os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")]))
        with tempfile.TemporaryDirectory() as folder:
            return subprocess.run(
                [sys.executable, "-X", "utf8", "-c", code],
                cwd=folder,
                env={**os.environ, "PYTHONPATH": path, "OK_BD2_NO_ELEVATE": "1"},
                capture_output=True,
                encoding="utf-8",
                timeout=120,
            )

    OPEN = "import src.compat.single_instance as s\ns.acquire = lambda: False\n"

    def test_already_open_is_not_a_success(self):
        result = self._main(self.OPEN, "-t", "1", "-e")
        self.assertEqual(unattended.ALREADY_OPEN, result.returncode, result.stderr)
        self.assertIn("YES-BD2 RESULT code=3 status=already_open", result.stdout)

    def test_a_players_second_click_is_as_before(self):
        result = self._main(self.OPEN + "s.show_existing = lambda: None")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("RESULT", result.stdout)

    def test_no_administrator_says_so_and_asks_nothing(self):
        result = self._main(
            "import src.compat.elevate as e\n"
            "e.needs_admin = lambda: True\n"
            "e.relaunch_as_admin = lambda: sys.exit('asked Windows')\n",
            "-t", "1", "-e",
        )
        self.assertEqual(unattended.NEEDS_PERSON, result.returncode, result.stderr)
        self.assertIn("code=2 status=needs_person", result.stdout)

    def test_a_tool_that_cannot_open_fails_without_a_message_box(self):
        result = self._main("sys.modules['src.compat.launcher_env'] = None", "-t", "1", "-e")
        self.assertEqual(unattended.FAILED, result.returncode, result.stderr)
        self.assertIn("code=1 status=failed", result.stdout)

    def test_a_broken_install_shows_no_message_box(self):
        from src.compat import dependency_guard

        self.addCleanup(unattended._reset)
        unattended.task_number = 1
        with mock.patch.object(unattended, "_print") as said:
            dependency_guard._notify("组件缺失", error=True)
        self.assertIn("组件缺失", said.call_args.args[0])
        self.assertEqual(unattended.FAILED, unattended.exit_code(0))

    def test_closed_before_the_end_fails(self):
        result = self._main(
            "import src.utils.scheduled_update as u\n"
            "def closed(): raise SystemExit(0)\n"
            "u.opened_by_launcher = closed\n",
            "-t", "1", "-e",
        )
        self.assertEqual(unattended.FAILED, result.returncode, result.stderr)
        self.assertIn(unattended.CLOSED_EARLY, result.stdout)


class _Task:
    """What the watch reads of a task; ``steps`` is what each run() does."""

    name = "测试任务"

    def __init__(self, *steps):
        self.steps = list(steps)
        self.enabled = False
        self.info = {}
        self._start_after_login = False

    def run(self):
        step = self.steps.pop(0)
        return step(self) if callable(step) else step


def _raises(error):
    def step(_task):
        raise error

    return step


def _waits(task):
    task._start_after_login = True
    return True


class WatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(unattended._reset)
        unattended.task_number = 1
        self.ended = []
        self.current = None
        self.starting = False
        self.terms = self.sign_in = False
        self.login = SimpleNamespace(
            waiting_on_terms=lambda: self.terms,
            waiting_on_sign_in=lambda: self.sign_in,
            info={"最后动作": "一键日常已取消：服务器维护。"}
        )
        self.started = mock.Mock(return_value=True)
        patches = [
            mock.patch.object(data, "current_task", lambda: self.current),
            mock.patch.object(actions, "game_running", lambda: False),
            mock.patch.object(actions, "start", self.started),
            mock.patch.object(actions, "_login_task", lambda: self.login),
            mock.patch.object(clone_flow, "log_in_this_run"),
            mock.patch(
                "src.compat.start_watchdog.start_in_progress", lambda *a: self.starting
            ),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def _begin(self, *steps, tasks=None):
        task = _Task(*steps)
        with mock.patch.object(data, "onetime_tasks", lambda: [task] if tasks is None else tasks):
            run = unattended_run.UnattendedRun(close=lambda *end: self.ended.append(end))
            run.begin()
        run._timer.stop()
        self.addCleanup(run.deleteLater)
        return run, task

    def _end(self, *steps, info=None, **values):
        run, task = self._begin(*steps)
        task.info.update(info or {})
        for key, value in values.items():
            setattr(task, key, value)
        try:
            task.run()
        except BaseException:
            pass
        run.look()
        return self.ended

    def test_done_failed_and_no_answer(self):
        for value, code in ((True, 0), (False, 1), (None, 0)):
            with self.subTest(value=value):
                self.ended.clear()
                unattended._reset()
                unattended.task_number = 1
                self.assertEqual([(code, True)], self._end(value))

    def test_the_failed_items_are_named(self):
        with mock.patch.object(unattended_run.logger, "info") as said:
            self._end(False, info={"状态": "一键完成日常完成（1项失败）。", "失败": "自动PVP"})
        self.assertIn("一键完成日常完成（1项失败）。失败：自动PVP", said.call_args.args[0])

    def test_waiting_for_the_login_is_not_the_end(self):
        run, task = self._begin(_waits, True)
        task.run()
        for _ in range(unattended_run.IDLE_LOOKS * 3):
            run.look()
        self.assertEqual([], self.ended)
        task._start_after_login = False
        task.run()
        run.look()
        self.assertEqual([(unattended.DONE, True)], self.ended)

    def test_an_error_ends_it(self):
        self.assertEqual([(unattended.FAILED, True)], self._end(_raises(RuntimeError("坏了"))))

    def test_stop_leaves_the_game_to_the_person_who_pressed_it(self):
        self.assertEqual([(unattended.FAILED, False)], self._end(_raises(TaskDisabledException())))

    def test_the_tool_closing_is_no_result(self):
        self.assertEqual([], self._end(_raises(FinishedException())))

    def test_settings_only_the_player_can_change(self):
        ended = self._end(False, _report_ended=run_report.ENDED_SETUP)
        self.assertEqual([(unattended.NEEDS_PERSON, False)], ended)

    def test_a_call_for_the_player_ends_it_and_keeps_the_game(self):
        run, _task = self._begin(True)
        self.current = _task  # still running, waiting for the player
        unattended.need_person("战斗输了，请自己重新挑战。")
        run.look()
        self.assertEqual([(unattended.NEEDS_PERSON, False)], self.ended)

    def test_the_terms_dialog_needs_a_person(self):
        run, task = self._begin(_waits)
        task.run()
        self.terms = True
        run.look()
        self.assertEqual([(unattended.NEEDS_PERSON, False)], self.ended)

    def test_the_account_sign_in_page_needs_a_person(self):
        run, task = self._begin(_waits)
        task.run()
        self.sign_in = True
        with mock.patch.object(unattended_run.logger, "info") as said:
            run.look()
        self.assertEqual([(unattended.NEEDS_PERSON, False)], self.ended)
        self.assertIn("登录账号", said.call_args.args[0])

    def test_a_cancelled_login_wait_fails_and_says_why(self):
        run, task = self._begin(_waits)
        task.run()
        task._start_after_login = False  # the login gave up; no run comes
        with mock.patch.object(unattended_run.logger, "info") as said:
            for _ in range(unattended_run.IDLE_LOOKS):
                run.look()
        self.assertEqual([(unattended.FAILED, True)], self.ended)
        self.assertIn("服务器维护", said.call_args.args[0])

    def test_a_long_start_is_waited_for_then_its_error_is_the_reason(self):
        run, _task = self._begin(True)
        self.starting = True
        for _ in range(unattended_run.IDLE_LOOKS * 5):
            run.look()
        self.assertEqual([], self.ended)
        self.starting = False
        run._start_step(True, "找不到游戏")
        with mock.patch.object(unattended_run.logger, "info") as said:
            for _ in range(unattended_run.IDLE_LOOKS):
                run.look()
        self.assertEqual([(unattended.FAILED, True)], self.ended)
        self.assertIn("找不到游戏", said.call_args.args[0])

    def test_no_such_task_and_a_refused_start(self):
        # Nothing ran: a game that was open stays open.
        self._begin(tasks=[])
        self.assertEqual([(unattended.FAILED, False)], self.ended)
        self.ended.clear()
        unattended._reset()
        unattended.task_number = 1
        self.started.return_value = False
        self._begin(True)
        self.assertEqual([(unattended.FAILED, False)], self.ended)


class _First:
    """Stands for the first item's task class."""


class WithTheRealExecutorTest(unittest.TestCase):
    """ok-script's executor and the real 一键日常; only the game is made up."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(unattended._reset)
        unattended.task_number = 1

    def _run(self, child_ok: bool):
        calls, ended = [], []
        child = batch_tests._ChildTask("first", calls, result=child_ok)
        login = SimpleNamespace(
            _enabled=True, _finished=False, info={},
            waiting_on_terms=lambda: False, waiting_on_sign_in=lambda: False,
        )
        maker = next(
            each for each in vars(batch_tests).values()
            if isinstance(each, type) and hasattr(each, "make_task")
        )()
        task, _ = maker.make_task(
            {_First: child, AutoLoginTask: login},
            (DailyBatchChild("第一项", _First),),
            {"启用": True, "第一项": True, "失败后继续": True},
        )
        task.name = "一键完成日常"
        task._enabled, task._paused, task.running, task.exit_after_task = False, False, False, False
        closing = threading.Event()
        executor = object.__new__(executor_module.TaskExecutor)
        for name, value in {
            "exit_event": closing, "paused": False, "lock": threading.Lock(),
            "onetime_tasks": [task], "onetime_task_queue": [], "trigger_tasks": [],
            "trigger_task_index": -1, "_last_frame_time": time.time(), "_frame": object(),
            "current_task": None, "_destroyed": True,
            "device_manager": SimpleNamespace(stop_hwnd=lambda: ended.append("killed by ok")),
            "next_frame": lambda *a, **k: object(), "reset_scene": lambda **k: None,
            "_get_wake_version": lambda: 0, "_wake_executor": lambda: None,
            "get_task_by_class": lambda cls: {_First: child, AutoLoginTask: login}.get(cls),
        }.items():
            setattr(executor, name, value)
        task._executor = executor
        run = None

        def idle(*_args):
            run.look()
            if ended:
                closing.set()
            elif not login._finished:
                self.assertEqual([], calls)  # still waiting: nothing ran, nothing closed
                login._finished = True
                type(task).release_after_login(executor)

        executor._wait_for_activity = idle
        executor.get_task_by_class = lambda cls: {
            _First: child, AutoLoginTask: login, type(task): task
        }.get(cls)

        def start(started, _window, run_mode, **_kwargs):
            started.request_run_mode(run_mode, by_player=True)
            started._enabled = True
            executor.enqueue_onetime_task(started)
            return True

        with (
            mock.patch.object(executor_module, "communicate", mock.MagicMock()),
            mock.patch.object(executor_module, "prevent_sleeping"),
            mock.patch.object(data, "executor", lambda: executor),
            mock.patch.object(actions, "game_running", lambda: True),
            mock.patch.object(actions, "start", start),
            mock.patch.object(actions, "_login_task", lambda: login),
            mock.patch("src.compat.start_watchdog.start_in_progress", lambda *a: False),
        ):
            run = unattended_run.UnattendedRun(close=lambda *end: ended.append(end))
            self.addCleanup(run.deleteLater)
            run.begin()
            run._timer.stop()
            executor.execute()
        return calls, ended

    def test_the_run_after_the_login_is_the_one_that_counts(self):
        calls, ended = self._run(True)
        self.assertEqual(1, len(calls))
        self.assertEqual([(unattended.DONE, True)], ended)

    def test_a_failed_item_is_a_failure(self):
        calls, ended = self._run(False)
        self.assertEqual(1, len(calls))
        self.assertEqual([(unattended.FAILED, True)], ended)


class EndTest(unittest.TestCase):
    def test_the_game_closes_with_alt_f4_and_the_tool_quits(self):
        for close_game in (True, False):
            communicate = mock.MagicMock()
            with (
                mock.patch.object(unattended_run.time, "sleep"),
                mock.patch("src.utils.game_process.close_game", return_value=True) as close,
                mock.patch("ok.core.events.communicate", communicate),
                mock.patch.object(unattended_run.os, "_exit") as forced,
            ):
                unattended_run._close_and_quit(1, close_game)
            self.assertEqual(int(close_game), close.call_count)
            communicate.quit.emit.assert_called_once_with()
            forced.assert_called_once_with(1)  # only reached when quitting did not work

    def test_ok_s_exit_watchdog_ends_with_the_result(self):
        from ok.util import process

        self.addCleanup(unattended._reset)
        unattended.task_number = 1
        original = mock.Mock()
        with mock.patch.object(process, "start_exit_watchdog", original):
            unattended_run._exit_watchdog_with_result()
            unattended.report(unattended.NEEDS_PERSON, "x", lambda _line: None)
            process.start_exit_watchdog(exit_code=0)
        self.assertEqual(unattended.NEEDS_PERSON, original.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
