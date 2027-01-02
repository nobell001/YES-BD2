"""YES-BD2 #227 (2027-01-02, 2560x1600 at 150%): a maximised game window that
ok-script sized with SetWindowPos alone stayed 「maximised」, every frame was
11 px too high and 塔洛斯 could not read 「更换」."""

import unittest
from types import SimpleNamespace
from unittest import mock

import win32con

from src.compat import window_unmaximize
from src.ui.manual_resolution import resize_game_window, window_half_maximised
from src.utils import game_size
from tests.test_game_size import Clock, Recorder, executor, reset
from tests.test_manual_resolution_ui import _FakeBackend, _FakeDeviceManager

WORK_AREA = (0, 0, 2560, 1528)
SCREEN = (0, 0, 2560, 1600)


def _half_maximised_backend(size=(1920, 1080)):
    """What ok-script left: 「maximised」, but only ``size`` large."""
    backend = _FakeBackend(
        style=win32con.WS_OVERLAPPEDWINDOW,
        rect=(141, 212, 2439, 1534),
        monitor_area=WORK_AREA,
        monitor_bounds=SCREEN,
        maximized=True,
    )
    backend.rect = (309, 232, 309 + size[0] + 16, 232 + size[1] + 39)
    backend._sync_client_size()
    return backend


class OkResizeTest(unittest.TestCase):
    def _window(self, backend, auto=True):
        order = backend.calls

        class Window:
            hwnd = 101
            global_config = SimpleNamespace(
                get_config=lambda _name: {"Auto Resize Game Window": auto}
            )

            def try_resize_to(self, resize_to):
                order.append(("ok resize", backend.maximized))
                return resize_to

        window_unmaximize.install(Window)
        window_unmaximize.install(Window)  # a second install changes nothing
        return Window()

    def _resize(self, backend, **kwargs):
        with mock.patch(
            "src.ui.manual_resolution.Win32WindowBackend", return_value=backend
        ):
            return self._window(backend, **kwargs).try_resize_to([(1920, 1080)])

    def test_maximised_window_is_restored_before_ok_sizes_it(self):
        backend = _FakeBackend(
            style=win32con.WS_OVERLAPPEDWINDOW, rect=(141, 212, 2439, 1534),
            monitor_area=WORK_AREA, monitor_bounds=SCREEN, maximized=True,
        )
        self.assertEqual([(1920, 1080)], self._resize(backend))
        self.assertEqual([("restore",), ("ok resize", False)], backend.calls)

    def test_normal_window_is_not_touched(self):
        backend = _FakeBackend(style=win32con.WS_OVERLAPPEDWINDOW)
        self._resize(backend)
        self.assertEqual([("ok resize", False)], backend.calls)

    def test_switched_off_in_the_settings_leaves_the_window(self):
        backend = _FakeBackend(maximized=True)
        self._resize(backend, auto=False)
        self.assertEqual([("ok resize", True)], backend.calls)

    def test_a_window_that_cannot_be_restored_is_still_sized(self):
        backend = _FakeBackend(maximized=True)
        backend.restore = mock.Mock(side_effect=OSError("denied"))
        self._resize(backend)
        self.assertEqual([("ok resize", True)], backend.calls)

    def test_a_window_that_stays_maximised_is_given_up_on(self):
        backend = _FakeBackend(maximized=True)
        backend.restore = mock.Mock()
        sleeps = []
        self.assertFalse(
            window_unmaximize.leave_maximised(101, backend=backend, sleep=sleeps.append)
        )
        self.assertEqual(window_unmaximize.LEAVE_LOOKS, len(sleeps))

    def test_it_is_installed_on_oks_window(self):
        import src.config  # noqa: F401
        from ok.device.capture_methods.hwnd_window import HwndWindow

        self.assertTrue(getattr(HwndWindow, window_unmaximize._MARKER, False))


class HalfMaximisedTest(unittest.TestCase):
    def setUp(self):
        reset()
        game_size._last_refix["at"] = float("-inf")
        self.addCleanup(game_size._last_refix.update, at=float("-inf"))

    def test_told_apart_from_a_really_maximised_and_a_normal_window(self):
        manager = _FakeDeviceManager()
        full = _FakeBackend(
            style=win32con.WS_OVERLAPPEDWINDOW, monitor_area=WORK_AREA,
            monitor_bounds=SCREEN, maximized=True,
        )
        normal = _FakeBackend(style=win32con.WS_OVERLAPPEDWINDOW, monitor_area=WORK_AREA)
        self.assertTrue(window_half_maximised(manager, backend=_half_maximised_backend()))
        self.assertFalse(window_half_maximised(manager, backend=full))
        self.assertFalse(window_half_maximised(manager, backend=normal))

    def test_same_size_is_still_made_a_normal_window(self):
        backend = _half_maximised_backend()
        self.assertEqual((1920, 1080), backend.client_size)
        result = resize_game_window(
            _FakeDeviceManager(), (1920, 1080), backend=backend,
            monotonic=lambda: 0.0, sleep=lambda _seconds: None,
        )
        self.assertTrue(result.changed)
        self.assertFalse(backend.maximized)
        self.assertEqual((1920, 1080), backend.client_size)

    def _resize(self, why=""):
        calls = []

        def resize(_executor, target=None):
            calls.append(target)
            return why

        resize.calls = calls
        return resize

    def test_a_run_starting_on_one_fixes_it_and_takes_new_frames(self):
        found, clock, resize = executor(1920, 1080), Clock(), self._resize()
        found.device_manager.capture_method.get_frame = mock.Mock()
        task = Recorder(found)
        self.assertFalse(game_size.fix_or_warn(
            task, resize=resize, off_screen=lambda _e: False, half=lambda _e: True,
            sleep=clock.sleep, monotonic=clock,
        ))
        self.assertEqual([(1920, 1080)], resize.calls)
        self.assertGreaterEqual(clock.now - 1000.0, 1.0)
        self.assertTrue(found.device_manager.capture_method.get_frame.called)
        self.assertEqual([], task.warnings)

    def test_a_run_goes_on_when_it_cannot_be_done(self):
        found, clock, resize = executor(1920, 1080), Clock(), self._resize("拒绝访问")
        task = Recorder(found)
        self.assertFalse(game_size.fix_or_warn(
            task, resize=resize, off_screen=lambda _e: False, half=lambda _e: True,
            sleep=clock.sleep, monotonic=clock,
        ))
        self.assertIn("拒绝访问", task.infos[-1][0])
        self.assertEqual([], task.warnings)

    def test_one_that_appears_during_a_run_is_fixed_but_not_on_every_frame(self):
        found, clock, resize = executor(1920, 1080), Clock(), self._resize()
        game_size._to_restore.update(id=7, manager=None, result="before the run")
        task = Recorder(found)
        with mock.patch.dict(game_size._in_run, depth=1):
            kwargs = dict(
                resize=resize, half=lambda _e: True, sleep=clock.sleep, monotonic=clock
            )
            self.assertTrue(game_size.keep_fixed(task, **kwargs))
            self.assertFalse(game_size.keep_fixed(task, **kwargs))
        self.assertEqual(1, len(resize.calls))
        self.assertEqual("before the run", game_size._to_restore["result"])


if __name__ == "__main__":
    unittest.main()
