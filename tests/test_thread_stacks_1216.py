"""YES-BD2 #131-#135 (2026-12-16): the tool closed by itself mid-一键日常, in Qt.

The OCR hang watch (every 10 s while a run is on) and the start watchdog read
other threads' stacks with ``sys._current_frames()``.  That made a frame object
for the UI thread too; when the UI thread was in a paintEvent and finished it
before the watcher let go, the paintEvent's QPainter outlived the paint
(Qt: 「QBackingStore::endPaint() called with active painter」, in all five
players' logs) and was destroyed later on the wrong thread or mid-paint:
access violation in Qt6Gui.dll.

These tests keep the watchers away from other threads' frames."""

import ast
import os
import pathlib
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from src.compat import start_watchdog  # noqa: E402
from src.tasks import hang_watch  # noqa: E402
from src.utils import thread_stacks  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACTIVE_PAINTER = "endPaint() called with active painter"


class ThreadStacksTest(unittest.TestCase):
    def test_another_threads_stack_is_read(self):
        started, release = threading.Event(), threading.Event()

        def waits_in_a_named_function():
            started.set()
            release.wait(5)

        thread = threading.Thread(target=waits_in_a_named_function)
        thread.start()
        try:
            self.assertTrue(started.wait(5))
            stacks = thread_stacks.stacks()
        finally:
            release.set()
            thread.join(5)
        self.assertIn(thread.ident, stacks)
        self.assertIn("waits_in_a_named_function", "\n".join(stacks[thread.ident]))
        self.assertIn(threading.get_ident(), stacks)

    def test_outermost_call_comes_first(self):
        text = (
            "Thread 0x0000000000001a2b (most recent call first):\n"
            '  File "inner.py", line 2 in inner\n'
            '  File "outer.py", line 1 in outer\n'
            "\n"
            "Current thread 0x0000000000000010 (most recent call first):\n"
            '  File "main.py", line 9 in <module>\n'
        )
        stacks = thread_stacks.parse(text)
        self.assertEqual(['File "outer.py", line 1 in outer', 'File "inner.py", line 2 in inner'], stacks[0x1A2B])
        self.assertEqual(['File "main.py", line 9 in <module>'], stacks[0x10])

    def test_nothing_in_src_takes_all_threads_frames(self):
        offenders = []
        for path in (ROOT / "src").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr == "_current_frames":
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
        self.assertEqual([], offenders, "use src.utils.thread_stacks (faulthandler) instead")


class _PaintWhileWatched(QWidget):
    """Lets a watcher look while this widget is inside paintEvent."""

    def __init__(self, watcher):
        super().__init__()
        self.watcher = watcher
        self.inside = threading.Event()
        self.looked = threading.Event()
        self.paints = 0

    def paintEvent(self, event):
        self.paints += 1
        painter = QPainter(self)  # no end(): like the tool's widgets
        painter.fillRect(self.rect(), QColor(80, 80, 160))
        if self.paints == 1:
            self.inside.set()
            self.looked.wait(5)


class PaintIsLeftAloneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _paint_with_watcher(self, look):
        """Paint while ``look`` runs on another thread; whatever it returns is
        held until after the paint ended (as a slow look would)."""
        messages = []
        previous = qInstallMessageHandler(lambda _mode, _ctx, msg: messages.append(msg))
        self.addCleanup(qInstallMessageHandler, previous)
        held = []
        widget = _PaintWhileWatched(look)

        def watcher():
            widget.inside.wait(5)
            held.append(look())
            widget.looked.set()

        thread = threading.Thread(target=watcher)
        thread.start()
        widget.resize(120, 80)
        widget.show()
        deadline = time.monotonic() + 5
        while not widget.looked.is_set() and time.monotonic() < deadline:
            self.app.processEvents()  # paint 1: the watcher looks inside it
            time.sleep(0.01)
        thread.join(5)
        self.assertGreaterEqual(widget.paints, 1)
        for _ in range(3):  # later paints: the backing store says if paint 1's painter lived on
            widget.update()
            self.app.processEvents()
            time.sleep(0.01)
        held.clear()
        widget.close()
        return [m for m in messages if ACTIVE_PAINTER in m]

    def test_the_old_way_keeps_the_painter_alive(self):
        import sys

        # Proves the check: holding sys._current_frames() across the paint
        # leaves the painter active, the warning every crashed player had.
        self.assertTrue(self._paint_with_watcher(sys._current_frames))

    def test_hang_watch_and_start_watchdog_leave_the_painter_alone(self):
        task = SimpleNamespace(name="跑商", paused=False, executor=SimpleNamespace(paused=False))
        task.log_warning = mock.Mock()
        main_ident = threading.get_ident()

        def look():
            entry = hang_watch._Entry(task, main_ident)
            with mock.patch("src.tasks.problem_report.note_problem"):
                report = hang_watch._report(entry, 130.0)
            return (
                thread_stacks.stacks(),
                start_watchdog.other_threads_stacks(None),
                hang_watch.look(),
                report,
            )

        self.assertEqual([], self._paint_with_watcher(look))


if __name__ == "__main__":
    unittest.main()
