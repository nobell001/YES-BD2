"""The PC stays awake while a run goes, and the request is given back after
(Leo 2026-10-09)."""

import ctypes
import unittest
from types import SimpleNamespace
from unittest import mock

from src.utils import keep_awake


class FakeKernel32:
    def __init__(self):
        self.calls = []

    def SetThreadExecutionState(self, flags):
        self.calls.append(flags.value if hasattr(flags, "value") else flags)
        return keep_awake.ES_CONTINUOUS


class KeepAwakeTest(unittest.TestCase):
    def setUp(self):
        self.kernel32 = FakeKernel32()
        windll = mock.Mock()
        windll.kernel32 = self.kernel32
        patcher = mock.patch.object(ctypes, "windll", windll, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(setattr, keep_awake, "_held", keep_awake.NONE)
        keep_awake._held = keep_awake.NONE

    def test_level_follows_what_runs(self):
        self.assertEqual(keep_awake.DISPLAY, keep_awake.level_for(True, False, False))
        # A paused run waits for the player, who is at the PC.
        self.assertEqual(keep_awake.NONE, keep_awake.level_for(True, True, False))
        # The clone's run: the PC stays on, the player's screen may turn off.
        self.assertEqual(keep_awake.SYSTEM, keep_awake.level_for(False, False, True))
        self.assertEqual(keep_awake.NONE, keep_awake.level_for(False, False, False))

    def test_asks_windows_only_when_the_level_changes(self):
        self.assertTrue(keep_awake.apply(keep_awake.DISPLAY))
        self.assertFalse(keep_awake.apply(keep_awake.DISPLAY))
        self.assertTrue(keep_awake.apply(keep_awake.NONE))
        self.assertEqual(
            [
                keep_awake.ES_CONTINUOUS
                | keep_awake.ES_SYSTEM_REQUIRED
                | keep_awake.ES_DISPLAY_REQUIRED,
                keep_awake.ES_CONTINUOUS,
            ],
            self.kernel32.calls,
        )
        self.assertEqual(keep_awake.NONE, keep_awake.held())

    def test_clone_run_keeps_only_the_system_on(self):
        keep_awake.apply(keep_awake.SYSTEM)
        self.assertEqual(
            [keep_awake.ES_CONTINUOUS | keep_awake.ES_SYSTEM_REQUIRED], self.kernel32.calls
        )

    def test_released_after_a_run_however_it_ends(self):
        with keep_awake.released_after(True):
            pass
        with self.assertRaises(RuntimeError):
            with keep_awake.released_after(True):
                raise RuntimeError("stop")
        with keep_awake.released_after(False):
            pass
        self.assertEqual([keep_awake.ES_CONTINUOUS] * 2, self.kernel32.calls)

    def test_not_windows_does_nothing(self):
        with mock.patch.object(ctypes, "windll", None, create=True):
            self.assertFalse(keep_awake.apply(keep_awake.DISPLAY))
        self.assertEqual(keep_awake.NONE, keep_awake.held())


class CloneDesktopNeverAsksForTheDisplayTest(unittest.TestCase):
    """The tool inside the 桌面分身 turned Leo's switched-off monitor back on
    (Leo 2026-12-07 「我的螢幕被你打開了」): a run there keeps only the system
    on; the player's own desktop keeps the display request as before."""

    SYSTEM_FLAGS = keep_awake.ES_CONTINUOUS | keep_awake.ES_SYSTEM_REQUIRED

    def setUp(self):
        self.kernel32 = FakeKernel32()
        windll = mock.Mock()
        windll.kernel32 = self.kernel32
        patcher = mock.patch.object(ctypes, "windll", windll, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_run_inside_the_clone_keeps_only_the_system_on(self):
        self.assertEqual(keep_awake.SYSTEM, keep_awake.level_for(True, False, False, True))
        self.assertEqual(keep_awake.NONE, keep_awake.level_for(True, True, False, True))
        self.assertEqual(keep_awake.NONE, keep_awake.level_for(False, False, False, True))

    def test_main_desktop_run_still_keeps_the_display_on(self):
        self.assertEqual(keep_awake.DISPLAY, keep_awake.level_for(True, False, False, False))
        self.assertEqual(keep_awake.DISPLAY, keep_awake.level_for(True, False, True, False))

    def _fake_ok(self):
        calls = []

        def original(yes=True):
            calls.append(yes)

        original.calls = calls
        process = SimpleNamespace(prevent_sleeping=original)
        executor = SimpleNamespace(prevent_sleeping=original)
        modules = {"ok.util.process": process, "ok.task.TaskExecutor": executor}
        patcher = mock.patch.object(keep_awake, "import_module", side_effect=modules.__getitem__)
        patcher.start()
        self.addCleanup(patcher.stop)
        keep_awake.install_clone_display_cap()
        return original, executor

    def test_ok_task_request_inside_the_clone_is_system_only(self):
        original, executor = self._fake_ok()
        with mock.patch.object(keep_awake, "on_clone_desktop", return_value=True):
            executor.prevent_sleeping(True)
            executor.prevent_sleeping(False)
        self.assertEqual([], original.calls)
        self.assertEqual([self.SYSTEM_FLAGS, keep_awake.ES_CONTINUOUS], self.kernel32.calls)
        self.assertNotIn(0x80000002, self.kernel32.calls)

    def test_ok_task_request_on_the_main_desktop_is_unchanged(self):
        original, executor = self._fake_ok()
        with mock.patch.object(keep_awake, "on_clone_desktop", return_value=False):
            executor.prevent_sleeping(True)
            executor.prevent_sleeping(False)
        self.assertEqual([True, False], original.calls)
        self.assertEqual([], self.kernel32.calls)

    def test_installing_twice_wraps_once(self):
        original, executor = self._fake_ok()
        first = executor.prevent_sleeping
        keep_awake.install_clone_display_cap()
        self.assertIs(first, executor.prevent_sleeping)
        self.assertIs(original, executor.prevent_sleeping.__wrapped__)

    def test_executor_really_calls_the_patched_name(self):
        """TaskExecutor imports prevent_sleeping by name: the patch has to
        land on that module, not only on ok.util.process."""
        try:
            from ok.task import TaskExecutor as executor_module
        except Exception as exc:
            self.skipTest(f"ok-script not importable: {exc}")
        import inspect

        self.assertIn("prevent_sleeping(True)", inspect.getsource(executor_module))
        saved = executor_module.prevent_sleeping
        self.addCleanup(setattr, executor_module, "prevent_sleeping", saved)
        import ok.util.process as process_module

        self.addCleanup(
            setattr, process_module, "prevent_sleeping", process_module.prevent_sleeping
        )
        keep_awake.install_clone_display_cap()
        self.assertTrue(getattr(executor_module.prevent_sleeping, "_bd2_clone_cap", False))

    def test_main_window_timer_passes_whether_this_is_the_clone(self):
        import inspect

        from src.ui.shell import install

        self.assertIn("keep_awake.on_clone_desktop()", inspect.getsource(install))


class TopLevelRunReleaseTest(unittest.TestCase):
    """A run the executor started gives back ok-script's display request,
    which a Stop used to leave on; a child of 一键日常 leaves it to the batch."""

    def _task(self, result, top):
        from src.tasks.BaseBD2Task import BaseBD2Task

        class Task(BaseBD2Task):
            def __init__(self):
                self._action_interval_lock = None
                self._executor = SimpleNamespace(
                    current_task=self if top else object(), trigger_tasks=[]
                )

            def run(self):
                if isinstance(result, BaseException):
                    raise result
                return result

        return Task()

    def _released(self, task):
        with mock.patch.object(keep_awake, "release_this_thread") as release:
            try:
                task.run()
            except BaseException:
                pass
        return release.call_count

    def test_stopped_top_level_run_is_released(self):
        from ok.task.exceptions import TaskDisabledException

        self.assertEqual(1, self._released(self._task(TaskDisabledException(), top=True)))

    def test_finished_top_level_run_is_released(self):
        self.assertEqual(1, self._released(self._task(True, top=True)))

    def test_child_run_is_not(self):
        self.assertEqual(0, self._released(self._task(True, top=False)))


if __name__ == "__main__":
    unittest.main()
