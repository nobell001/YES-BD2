"""YES-BD2 #128 (2026-12-15): ok-script's MainWindow.eventFilter posted every
Move/Resize to its "global" worker thread, which then read the window's
geometry() and isMaximized() off the UI thread (player log: 「global
MainWindow:Window geometry updated」 0.6 s before the UI thread crashed).
After the patch the save runs on the UI thread and nothing is posted."""

import os
import threading
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from src.compat.main_window_geometry import (  # noqa: E402
    MAIN_WINDOW_GEOMETRY_DEBOUNCE_MS,
    patch_main_window_geometry_events,
)


class _Handler:
    def __init__(self):
        self.posts = []

    def post(self, task, **kwargs):
        self.posts.append(task)


def _ok_like_window_class():
    """The parts of ok.ui.qt.MainWindow this patch touches, as ok-script has them."""

    class OkMainWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.handler = _Handler()
            self.saves = []
            self.other_events = 0

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Resize or event.type() == QEvent.Move:
                self.handler.post(self.update_ok_config, remove_existing=True, skip_if_running=True, delay=1)
            else:
                self.other_events += 1
            return super().eventFilter(obj, event)

        def update_ok_config(self):
            self.saves.append((threading.current_thread().name, self.geometry().width()))

    return OkMainWindow


class GeometrySaveOnUiThreadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _wait(self, ms):
        timer = QTimer()
        timer.setSingleShot(True)
        timer.start(ms)
        while timer.isActive():
            self.app.processEvents()

    def test_move_and_resize_never_go_to_the_worker_thread(self):
        cls = _ok_like_window_class()
        patch_main_window_geometry_events(cls, QTimer)
        window = cls()
        watched = QWidget()
        for _ in range(5):
            self.assertFalse(window.eventFilter(watched, QEvent(QEvent.Resize)))
            self.assertFalse(window.eventFilter(watched, QEvent(QEvent.Move)))

        self.assertEqual([], window.handler.posts)
        self._wait(MAIN_WINDOW_GEOMETRY_DEBOUNCE_MS + 300)
        self.assertEqual(1, len(window.saves))
        self.assertEqual(threading.main_thread().name, window.saves[0][0])

    def test_other_events_still_reach_ok_scripts_filter(self):
        cls = _ok_like_window_class()
        patch_main_window_geometry_events(cls, QTimer)
        window = cls()
        window.eventFilter(QWidget(), QEvent(QEvent.Show))
        self.assertEqual(1, window.other_events)
        self.assertEqual([], window.handler.posts)

    def test_real_ok_main_window_is_patched(self):
        from ok.ui.qt.MainWindow import MainWindow

        from src.compat.main_window_geometry import install_main_window_geometry_debounce

        install_main_window_geometry_debounce()
        self.assertEqual("ui_thread_event_filter", MainWindow.eventFilter.__name__)


if __name__ == "__main__":
    unittest.main()
