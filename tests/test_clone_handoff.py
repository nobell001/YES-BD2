"""Run with the bundled Python. Never send messages to a real game or start a viewer."""

import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ok import OK
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from src.compat.clone_start import install_clone_start_guard
from src.ui.shell import actions, autorun, data, schedule_ui
from src.ui.shell import clone_flow as flow
from src.utils import clone_desktop as desktop
from src.utils import game_process as game
from src.utils import scheduled_start


class ProcessExit(unittest.TestCase):
    def check_exit(self, states, expected, timeout=1):
        from src.utils import game_sound

        with (
            patch.object(game, "_game_processes", return_value=[SimpleNamespace(pid=777)]),
            patch.object(game, "_press_alt_f4", return_value=1) as press,
            patch.object(game_sound, "before_close"),
            patch.object(game, "game_running", side_effect=states),
            patch("psutil.wait_procs", side_effect=AssertionError("privileged wait")),
        ):
            closed = game.close_game(wait=timeout, expected_pids=frozenset({expected}))
            return closed, press.call_count

    def test_slow_exit(self):
        self.assertEqual(self.check_exit([True, None, False], 777), (True, 1))

    def test_unknown_timeout(self):
        self.assertEqual(self.check_exit([None], 777, 0), (False, 1))

    def test_changed_pid(self):
        self.assertEqual(self.check_exit([], 778), (False, 0))


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.window = QWidget()
        cls.window.resize(800, 600)

    def stub(self, obj, name, value=None):
        p = patch.object(obj, name, return_value=value)
        m = p.start()
        self.addCleanup(p.stop)
        return m

    def setUp(self):
        self.task = SimpleNamespace(name=data.DAILY_BATCH)
        self.in_clone = self.stub(desktop, "in_clone", False)
        self.viewer = self.stub(desktop, "viewer_running", False)
        self.stub(desktop, "clone_open", False)
        self.tool = self.stub(desktop, "tool_running_in_clone", False)
        self.pending = self.stub(desktop, "job_waiting", False)
        self.stub(desktop, "ready", True)
        self.stub(flow, "remote_task")
        self.stub(flow, "clone_outdated", False)
        self.stub(flow, "message")
        self.stub(flow, "launching", False)
        self.stub(flow, "_launch")
        self.stub(flow, "auto_problem")
        self.request = self.stub(desktop, "request_job")
        self.clear = self.stub(desktop, "clear_job")
        self.open = self.stub(desktop, "open_viewer", True)
        self.stub(data, "busy", False)
        self.controller = SimpleNamespace(starting=False)
        self.stub(
            data, "og", SimpleNamespace(app=SimpleNamespace(start_controller=self.controller))
        )
        self.stub(data, "task_by_name", self.task)
        self.launcher = self.stub(game, "launcher_running", False)
        self.pids = frozenset({777})
        self.opened = self.stub(game, "game_opened", (self.pids, 10))
        self.alive = self.stub(game, "game_running", False)
        self.press = self.stub(game, "_press_alt_f4", 0)
        self.close = self.stub(game, "close_game", True)
        self.stub(autorun, "enabled", True)
        self.chosen = self.stub(autorun, "in_clone_chosen", True)
        self.left = self.stub(autorun, "remaining", [1])
        self.stub(autorun, "_why_not")
        self.stub(autorun, "_main_window", self.window)
        self.local = self.stub(actions, "start")
        self.stub(schedule_ui, "before_start", True)
        self.after = self.stub(schedule_ui, "after_start")
        self.stub(scheduled_start, "take_run_tasks")
        self.stub(scheduled_start, "take_run_settings")
        self.stub(scheduled_start, "mark_run_pending")
        self.enterContext(patch.object(scheduled_start, "launched_by_schedule", False))

    def tearDown(self):
        self.press.assert_not_called()
        self.local.assert_not_called()
        self.assertFalse(flow._switching)

    def launch(self):
        return flow.open_clone(self.window, self.task)

    def test_runtime(self):
        for clone, enabled, calls in [(True, True, 0), (False, True, 1), (False, False, 0)]:
            self.chosen.return_value = clone
            app = Mock(
                args={}, _runtime_started=False, _runtime_start_lock=threading.Lock(), config={}
            )
            app.should_init_task_manager_headless.return_value = False
            app.global_config.get_config.return_value = {"Auto Start Game When App Starts": enabled}
            app.start_runtime = lambda: OK.start_runtime(app)
            install_clone_start_guard(app)
            with patch("ok.core.events.communicate"):
                self.assertTrue(app.start_runtime())
                self.assertFalse(app.start_runtime())
            self.assertEqual(app.app.start_controller.start.call_count, calls)
            app.app.start_controller.start()
            self.assertEqual(app.app.start_controller.start.call_count, calls + 1)

    def test_explicit_task_bypasses_guard(self):
        app = Mock(args={"task": 1})
        original = app.start_runtime
        install_clone_start_guard(app)
        app.start_runtime()
        original.assert_called_once_with()
        self.assertIs(app.start_runtime, original)
        self.chosen.assert_not_called()

    def test_no_remaining(self):
        self.left.return_value = []
        self.assertFalse(autorun.defer_game_start())

    def test_pending_and_empty_viewer(self):
        self.in_clone.return_value = True
        self.pending.return_value = True
        self.assertTrue(autorun.defer_game_start())
        self.pending.return_value = False
        self.assertFalse(autorun.defer_game_start())

    def test_auto(self):
        self.opened.return_value = (frozenset(), None)
        self.assertTrue(autorun.maybe_start())
        self.request.assert_called_once()
        self.open.assert_called_once()
        self.close.assert_not_called()

    def test_automatic_conflict(self):
        self.assertFalse(autorun.maybe_start())
        self.close.assert_not_called()
        self.open.assert_not_called()
        self.request.assert_not_called()

    def test_scheduled_conflict(self):
        scheduled_start.launched_by_schedule = True
        self.assertTrue(autorun.defer_game_start())
        self.chosen.assert_called_with(True)
        self.assertFalse(autorun.maybe_start(True))
        self.after.assert_called_once_with(False)
        self.close.assert_not_called()

    def test_viewer_failed(self):
        self.opened.return_value = (frozenset(), None)
        self.open.return_value = False
        self.assertFalse(autorun.maybe_start())
        self.clear.assert_called_once()

    def test_abort(self):
        self.stub(flow, "_confirm_close", False)
        self.assertFalse(self.launch())
        self.open.assert_not_called()
        self.close.assert_not_called()

    def test_dialog(self):
        from qfluentwidgets import MessageBox

        for action in ("cancelButton", "yesButton"):

            def answer():
                box = next(w for w in self.window.findChildren(MessageBox) if w.isVisible())
                getattr(box, action).click()

            self.window.show()
            QTimer.singleShot(250, answer)
            self.assertEqual(flow._confirm_close(self.window), action == "yesButton")

    def test_wait_and_handoff(self):
        events = []
        self.stub(flow, "_confirm_close", True)
        self.close.side_effect = lambda **kw: events.append("close") or True
        self.alive.side_effect = lambda: events.append("recheck") or False
        self.request.side_effect = lambda *a, **kw: events.append("send")
        self.open.side_effect = lambda: events.append("open") or True
        self.assertTrue(self.launch())
        self.assertEqual(events, ["close", "recheck", "send", "open"])
        self.close.assert_called_once_with(expected_pids=self.pids)

    def test_timeout(self):
        self.stub(flow, "_confirm_close", True)
        self.close.return_value = False
        self.assertFalse(self.launch())
        self.request.assert_not_called()
        self.open.assert_not_called()

    def test_restarted(self):
        self.stub(flow, "_confirm_close", True)
        self.alive.return_value = True
        self.assertFalse(self.launch())
        self.open.assert_not_called()

    def test_unknown(self):
        self.opened.return_value = None
        self.assertFalse(self.launch())
        self.close.assert_not_called()

    def test_launcher(self):
        self.launcher.return_value = True
        self.assertFalse(self.launch())
        self.close.assert_not_called()

    def test_already_open(self):
        self.tool.return_value = True
        self.opened.return_value = (frozenset(), None)
        self.assertTrue(self.launch())
        self.request.assert_called_once()
        self.open.assert_not_called()

    def test_reentry(self):
        def confirm(window):
            self.assertFalse(self.launch())
            return True

        self.stub(flow, "_confirm_close").side_effect = confirm
        self.assertTrue(self.launch())
        self.request.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
