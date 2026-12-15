"""Qt's own messages reach the crash log / tool log (YES-BD2 #128).

Player 12-15, v0.5.47: 「Fatal Python error: Aborted」 + access violation
with the main thread 「Garbage-collecting」 in a paintEvent; the reason Qt
gives for such a stop went to pythonw's missing stderr.
"""

import io
import unittest
from unittest import mock

from src.compat import qt_messages


class QtMessagesTest(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.logger = mock.Mock()
        self.logger.error.side_effect = lambda line: self.lines.append(("error", line))
        self.logger.warning.side_effect = lambda line: self.lines.append(("warning", line))
        patcher = mock.patch.object(qt_messages, "_logger", lambda: self.logger)
        patcher.start()
        self.addCleanup(patcher.stop)
        saved = dict(qt_messages._state)
        self.addCleanup(lambda: (qt_messages._state.clear(), qt_messages._state.update(saved)))
        qt_messages._state["seen"] = set()

    def test_fatal_goes_into_the_crash_log_first(self):
        crash = io.StringIO()
        qt_messages._state["crash_file"] = crash
        qt_messages.handle("fatal", "QThread: Destroyed while thread is still running", " (qthread.cpp:1)")
        self.assertEqual(
            "Qt fatal: QThread: Destroyed while thread is still running (qthread.cpp:1)\n", crash.getvalue()
        )
        self.assertEqual("error", self.lines[0][0])

    def test_fatal_without_a_crash_file_still_logged(self):
        qt_messages._state["crash_file"] = None
        qt_messages.handle("fatal", "boom")
        self.assertEqual([("error", "Qt fatal: boom")], self.lines)

    def test_warnings_once_each_and_capped(self):
        for _ in range(3):
            qt_messages.handle("warning", "QPainter::begin: Paint device returned engine == 0")
        self.assertEqual(1, len(self.lines))
        for index in range(qt_messages.MAX_WARNINGS + 50):
            qt_messages.handle("warning", f"w{index}")
        self.assertEqual(qt_messages.MAX_WARNINGS, len(self.lines))

    def test_debug_and_info_dropped(self):
        qt_messages.handle("info", "x")
        qt_messages.handle("debug", "y")
        self.assertEqual([], self.lines)

    def test_installed_handler_gets_real_qt_warnings(self):
        from PySide6.QtCore import qWarning

        qt_messages._state["installed"] = False
        self.assertTrue(qt_messages.install(None))
        qWarning("YES-BD2 test warning 1215")
        self.assertIn(("warning", "Qt warning: YES-BD2 test warning 1215"), [
            (kind, line.split(" (")[0]) for kind, line in self.lines
        ])


if __name__ == "__main__":
    unittest.main()
