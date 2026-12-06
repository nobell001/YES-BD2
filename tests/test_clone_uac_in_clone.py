"""YES-BD2 #110 (2026-12-05, v0.5.15): 在桌面分身跑 → a Windows confirmation for
the tool's Python came up inside the clone 3 s after sign-in, and after 「是」
nothing ran while the desktop kept saying 「工具正在桌面分身里跑」.

The tool in that clone did not find the clone window (so it did not know it
was in the clone) and had no Administrator, so main.py asked Windows to
restart it as Administrator.  Now the viewer tells the tool where it is, the
tool there never asks, opens the game without Administrator if it has to, and
the desktop says so when the tool in the clone never comes up.
"""

import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from src.compat import elevate
from src.utils import clone_desktop

ROOT = Path(__file__).resolve().parents[1]


class CloneFlagTest(unittest.TestCase):
    def setUp(self):
        clone_desktop.in_clone.cache_clear()
        self.addCleanup(clone_desktop.in_clone.cache_clear)

    def test_flag_is_taken_off_and_kept_for_a_restart(self):
        argv = ["main.py", "--in-clone"]
        environ = {}
        self.assertTrue(clone_desktop.take_clone_flag(argv, environ))
        self.assertEqual(["main.py"], argv)
        # A restart in the clone (language change) has no flag but the same env.
        self.assertTrue(clone_desktop.take_clone_flag(["main.py"], environ))

    def test_no_flag_no_clone(self):
        argv = ["main.py", "--scheduled-start"]
        environ = {}
        self.assertFalse(clone_desktop.take_clone_flag(argv, environ))
        self.assertEqual(["main.py", "--scheduled-start"], argv)
        self.assertNotIn(clone_desktop.CLONE_ENV, environ)

    def _in_clone(self, own, console, processes, flagged):
        environ = {clone_desktop.CLONE_ENV: "1"} if flagged else {}
        with (
            mock.patch.dict(os.environ, environ, clear=False),
            mock.patch.object(clone_desktop, "_session_of", return_value=own),
            mock.patch.object(clone_desktop, "_console_session", return_value=console),
            mock.patch("psutil.process_iter", return_value=processes),
        ):
            if not flagged:
                os.environ.pop(clone_desktop.CLONE_ENV, None)
            return clone_desktop.in_clone()

    def test_flagged_tool_knows_without_finding_the_window(self):
        # The #110 case: the search for CloneDesktop.exe found nothing.
        self.assertTrue(self._in_clone(3, 1, [], flagged=True))

    def test_unflagged_tool_still_searches(self):
        self.assertFalse(self._in_clone(3, 1, [], flagged=False))

    def test_flag_never_counts_on_the_console(self):
        # The player's own desktop: the window stays, the tool asks as before.
        self.assertFalse(self._in_clone(1, 1, [], flagged=True))

    def test_tool_command_carries_the_flag_once(self):
        with mock.patch.object(sys, "argv", ["main.py", "--in-clone"]):
            exe, arguments = clone_desktop._tool_command()
        self.assertEqual(sys.executable, exe)
        self.assertEqual(1, arguments.count("--in-clone"))
        self.assertTrue(arguments.endswith("--in-clone"))

    def test_flag_goes_inside_args_not_as_a_viewer_argument(self):
        # An older viewer that was not rebuilt stops on an unknown argument;
        # the flag rides in -args, which it passes on untouched.
        body = Path(clone_desktop.__file__).read_text(encoding="utf-8")
        start = body.index("def open_viewer(")
        flow = body[start : body.index("\ndef ", start + 1)]
        self.assertIn('"-args", arguments', flow)
        self.assertIn("_tool_command()", flow)
        self.assertNotIn('"--in-clone"', flow)

    def test_main_takes_the_flag_before_asking_for_administrator(self):
        body = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertLess(body.index("take_clone_flag()"), body.index("if relaunch_as_admin()"))


class NoConfirmationInCloneTest(unittest.TestCase):
    def setUp(self):
        clone_desktop.in_clone.cache_clear()
        self.addCleanup(clone_desktop.in_clone.cache_clear)

    def test_flagged_tool_without_administrator_does_not_ask(self):
        shell = mock.Mock(return_value=42)
        windll = types.SimpleNamespace(shell32=types.SimpleNamespace(ShellExecuteW=shell))
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(os.environ, {clone_desktop.CLONE_ENV: "1"}),
            mock.patch.object(elevate, "_is_admin", return_value=False),
            mock.patch.object(clone_desktop, "_session_of", return_value=3),
            mock.patch.object(clone_desktop, "_console_session", return_value=1),
            mock.patch("psutil.process_iter", return_value=[]),
            mock.patch.object(elevate.ctypes, "windll", windll, create=True),
        ):
            os.environ.pop(elevate.NO_ELEVATE_ENV, None)
            self.assertFalse(elevate.relaunch_as_admin())
        shell.assert_not_called()

    def test_desktop_tool_without_administrator_still_asks(self):
        shell = mock.Mock(return_value=42)
        windll = types.SimpleNamespace(shell32=types.SimpleNamespace(ShellExecuteW=shell))
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(elevate, "_is_admin", return_value=False),
            mock.patch.object(elevate, "_in_clone", return_value=False),
            mock.patch.object(elevate.ctypes, "windll", windll, create=True),
        ):
            os.environ.pop(elevate.NO_ELEVATE_ENV, None)
            self.assertTrue(elevate.relaunch_as_admin())
        self.assertEqual("runas", shell.call_args.args[1])


class GameStartWithoutAdministratorTest(unittest.TestCase):
    def setUp(self):
        elevate._warned["done"] = False
        self.addCleanup(elevate._warned.update, {"done": False})

    def _controller(self, admin):
        return types.SimpleNamespace(is_admin=lambda: admin)

    def test_clone_opens_the_game_without_administrator(self):
        controller, lines = self._controller(False), []
        elevate.allow_game_start_in_clone(controller, in_clone=lambda: True, log=lines.append)
        self.assertTrue(controller.is_admin())
        self.assertTrue(controller.is_admin())
        self.assertEqual(1, len(lines))  # said once, in the log
        self.assertIn("without Administrator", lines[0])

    def test_desktop_still_needs_administrator(self):
        controller = self._controller(False)
        elevate.allow_game_start_in_clone(controller, in_clone=lambda: False, log=lambda _: None)
        self.assertFalse(controller.is_admin())

    def test_administrator_unchanged(self):
        controller, lines = self._controller(True), []
        elevate.allow_game_start_in_clone(controller, in_clone=lambda: True, log=lines.append)
        self.assertTrue(controller.is_admin())
        self.assertEqual([], lines)

    def test_installed_once(self):
        controller = self._controller(False)
        elevate.allow_game_start_in_clone(controller, in_clone=lambda: True, log=lambda _: None)
        first = controller.is_admin
        elevate.allow_game_start_in_clone(controller, in_clone=lambda: True, log=lambda _: None)
        self.assertIs(first, controller.is_admin)

    def test_ok_script_admin_check_is_the_one_patched(self):
        # ok-script 2.0.6 start_device: `if device['device'] == "windows" and not is_admin()`.
        body = (ROOT / "src" / "config.py").read_text(encoding="utf-8")
        self.assertIn("allow_game_start_in_clone()", body)


class ViewerLaunchTest(unittest.TestCase):
    def test_running_means_this_same_program(self):
        # Another Python program in the clone is also pythonw: it is not the tool.
        body = (ROOT / "tools" / "clone_desktop" / "CloneDesktop.cs").read_text(encoding="utf-8")
        start = body.index("static string LaunchInClone(")
        launch = body[start : body.index("Type type = ", start)]
        self.assertIn("process.MainModule.FileName", launch)
        self.assertIn('return "running "', launch)
        # A path the viewer may not read still counts, as before (no second copy).
        self.assertIn("path == null ||", launch)

    def test_viewer_logs_the_run_level(self):
        body = (ROOT / "tools" / "clone_desktop" / "CloneDesktop.cs").read_text(encoding="utf-8")
        self.assertIn('Log("launch: run level "', body)


class ToolNeverCameUpTest(unittest.TestCase):
    """The desktop no longer says 「正在分身里跑」 in silence when nothing runs
    there, and a slow tool in the clone still gets its job (review 2026-12-05:
    cancelling at 120 s lost late starts that used to wait 10 minutes)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import QCoreApplication

        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        from src.ui.shell import clone_flow

        self.flow = clone_flow
        self.messages = []
        self.cleared = []
        self.clock = [1000.0]
        self.status = None
        self.job = True
        self.job_ages = []
        self.viewer = True
        self.failed = []
        self.real_read_status = clone_desktop.read_status

        def job_waiting(max_age):
            self.job_ages.append(max_age)
            return self.job

        patches = [
            mock.patch.object(clone_flow, "message", lambda w, text, error=False: self.messages.append((text, error))),
            mock.patch.object(clone_flow.time, "monotonic", lambda: self.clock[0]),
            mock.patch.object(clone_desktop, "launch_result", lambda: "started"),
            mock.patch.object(clone_desktop, "viewer_running", lambda: self.viewer),
            mock.patch.object(clone_desktop, "read_status", lambda max_age, since=None: self.status),
            mock.patch.object(clone_desktop, "job_waiting", job_waiting),
            mock.patch.object(clone_desktop, "clear_job", lambda: self.cleared.append(True)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.launch = clone_flow._Launch()
        self.launch.start(None, scheduled=True)
        self.launch._scheduled_failed = self.failed.append
        self.addCleanup(self.launch.timer.stop)

    def _after(self, seconds):
        self.clock[0] += seconds
        self.launch._poll()

    def test_started_keeps_watching_for_the_tool(self):
        self._after(1)
        self.assertTrue(self.launch.active())
        self.assertFalse(self.messages[-1][1])  # 「工具已经在分身里开始跑」, not an error

    def test_slow_tool_gets_a_notice_and_keeps_its_job(self):
        self._after(1)
        self._after(self.flow.TOOL_OPEN_SECONDS - 5)
        self.assertEqual(1, len(self.messages))
        self._after(10)
        self.assertTrue(self.launch.active())  # still waiting
        text, error = self.messages[-1]
        self.assertFalse(error)
        self.assertIn("viewer.log", text)
        self.assertFalse(self.cleared)  # the job is kept
        self.assertEqual([], self.failed)  # 定时启动 is not told it failed
        self._after(30)
        self.assertEqual(2, len(self.messages))  # said once

    def test_tool_that_comes_up_late_still_runs(self):
        self._after(1)
        self._after(self.flow.TOOL_OPEN_SECONDS + 60)  # notice shown
        self.job = False  # the late tool took the job
        self._after(5)
        self.assertFalse(self.launch.active())
        self.assertFalse(self.cleared)
        self.assertEqual([], self.failed)

    def test_job_limit_is_the_old_ten_minutes(self):
        self._after(1)
        self._after(self.flow.WAIT_SECONDS - 10)
        self.assertTrue(self.launch.active())
        self.assertFalse(self.cleared)
        self._after(20)
        self.assertFalse(self.launch.active())
        text, error = self.messages[-1]
        self.assertTrue(error)
        self.assertTrue(self.cleared)
        self.assertEqual([text], self.failed)

    def test_expired_job_is_not_read_as_taken(self):
        self._after(1)
        self._after(5)
        # Taken means the file is gone, whatever its age.
        self.assertEqual(float("inf"), self.job_ages[-1])

    def test_closed_viewer_stops_watching_without_a_word(self):
        self._after(1)
        self.viewer = False
        self._after(5)
        self.assertFalse(self.launch.active())
        self.assertEqual(1, len(self.messages))
        self.assertFalse(self.cleared)

    def test_tool_that_takes_the_job_is_fine(self):
        self._after(1)
        self.job = False
        self._after(5)
        self.assertFalse(self.launch.active())
        self.assertEqual(1, len(self.messages))
        self.assertFalse(self.cleared)

    def test_tool_that_publishes_its_status_is_fine(self):
        self._after(1)
        self.status = {"running": False, "at": 0}
        self._after(5)
        self.assertFalse(self.launch.active())
        self.assertFalse(self.cleared)

    def _status_file(self, at):
        """A real clone-status.json, read by the real read_status."""
        import json
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "clone-status.json"
        path.write_text(json.dumps({"running": False, "at": at}), encoding="utf-8")
        for patch in (
            mock.patch.object(clone_desktop, "STATUS_FILE", path),
            mock.patch.object(clone_desktop, "read_status", self.real_read_status),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_status_left_by_an_earlier_clone_does_not_count(self):
        """Codex on #723 (2026-12-06): a clone closed and opened again within
        10 s (an older tool is closed before the task) left its tool's
        status, young enough to read as the new tool being up, so the 120 s
        notice never came and the watch ended at once."""
        import time

        self._status_file(time.time() - 3)  # 3 s before this start
        self._after(1)
        self._after(5)
        self.assertTrue(self.launch.active())  # still waiting for the new tool
        self._after(self.flow.TOOL_OPEN_SECONDS + 5)
        self.assertEqual(2, len(self.messages))
        self.assertIn("viewer.log", self.messages[-1][0])  # the notice came

    def test_status_written_after_this_start_counts(self):
        import time

        self._after(1)
        self._status_file(time.time() + 0.5)  # the new tool's first status
        self._after(5)
        self.assertFalse(self.launch.active())
        self.assertFalse(self.cleared)

    def test_messages_in_both_chinese(self):
        from src.ui.traditional import to_traditional

        slow = self.flow.tool_slow_text()  # 简中 source
        self.assertIn("分身里的工具", slow)
        self.assertIn(str(self.flow.TOOL_OPEN_SECONDS), slow)
        self.assertIn("分身裡的工具", to_traditional(slow))  # 繁中 app
        never = self.flow.tool_not_up_text()
        self.assertIn("没有开始跑", never)
        self.assertIn("沒有開始跑", to_traditional(never))


class ReadStatusSinceTest(unittest.TestCase):
    def setUp(self):
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "clone-status.json"
        patch = mock.patch.object(clone_desktop, "STATUS_FILE", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def _write(self, at):
        import json

        self.path.write_text(json.dumps({"running": True, "at": at}), encoding="utf-8")

    def test_older_than_since_is_none(self):
        import time

        now = time.time()
        self._write(now - 2)
        self.assertIsNotNone(clone_desktop.read_status(10))  # latest state: still fresh
        self.assertIsNone(clone_desktop.read_status(10, since=now))
        self._write(now + 0.1)
        self.assertIsNotNone(clone_desktop.read_status(10, since=now))

    def test_unreadable_time_is_none(self):
        self._write("soon")
        self.assertIsNone(clone_desktop.read_status(10))
        self._write(None)
        self.assertIsNone(clone_desktop.read_status(10, since=0))


class LeftoverControlTest(unittest.TestCase):
    """A 暂停/停止 sent to a clone that then closed stayed in
    clone-control.txt, and the next clone's tool took it at its first check."""

    def setUp(self):
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.control = self.folder / "clone-control.txt"
        self.control.write_text("stop", encoding="utf-8")
        self.viewer = False
        patches = [
            mock.patch.object(clone_desktop, "CONTROL_FILE", self.control),
            mock.patch.object(clone_desktop, "LAUNCH_RESULT", self.folder / "launch-result.txt"),
            mock.patch.object(clone_desktop, "END_REQUEST", self.folder / "end-request.txt"),
            mock.patch.object(clone_desktop, "viewer_running", lambda: self.viewer),
            mock.patch.object(clone_desktop, "update_viewer", mock.Mock(side_effect=StopIteration)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def _open(self):
        with self.assertRaises(StopIteration):  # stops right after the clean-up
            clone_desktop.open_viewer()

    def test_no_clone_open_clears_it(self):
        self._open()
        self.assertFalse(self.control.exists())

    def test_open_clone_keeps_it_for_its_tool(self):
        self.viewer = True
        self._open()
        self.assertEqual("stop", self.control.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
