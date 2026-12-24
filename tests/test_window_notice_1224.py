"""The 「断掉了」 notice stays until closed, so it must not lie over the page.

2026-12-22 (v0.6.0): as an InfoBar it hid 回报问题's title and explanation and
the version number in 设置 for as long as nobody closed it.
"""

import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

from src.ui.shell.install import Shell

REPORT = {"label": "推剧情", "single": True, "pc_restarted": True}


class WindowNoticeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # As in qfluentwidgets' FluentWindow: the page stack alone in widgetLayout.
        self.window = QWidget()
        self.addCleanup(self.window.deleteLater)
        whole = QHBoxLayout(self.window)
        whole.setContentsMargins(0, 0, 0, 0)
        self.window.widgetLayout = QHBoxLayout()
        self.window.widgetLayout.setContentsMargins(0, 48, 0, 0)
        whole.addLayout(self.window.widgetLayout)
        self.stack = QWidget()
        self.window.widgetLayout.addWidget(self.stack)
        self.shell = SimpleNamespace(window=self.window)

    def _show(self, width: int, height: int = 600):
        self.window.resize(width, height)
        self.window.show()
        Shell._tell_single_cut_short(self.shell, REPORT)
        self._settle()
        return self.shell._cut_short[0]

    def _settle(self):
        for _ in range(8):
            self.app.processEvents()

    def _rect(self, widget) -> QRect:
        return QRect(widget.mapTo(self.window, QPoint(0, 0)), widget.size())

    def test_it_has_its_own_row_above_the_page(self):
        for width in (700, 1200):
            with self.subTest(width=width):
                notice = self._show(width)
                self.assertFalse(self._rect(notice).intersects(self._rect(self.stack)))
                self.assertGreaterEqual(self._rect(notice).top(), 48)  # below the title bar
                self.assertEqual(width, self.window.width())
                self.assertEqual(width, self.stack.width())
                body = notice.body
                self.assertGreaterEqual(body.height(), body.heightForWidth(body.width()))
                notice.close()
                self._settle()

    def test_closing_it_gives_the_page_its_room_back(self):
        notice = self._show(1200)
        self.assertGreater(self._rect(self.stack).top(), 48)
        notice.close_button.click()
        self._settle()
        self.assertEqual(QRect(0, 48, 1200, 552), self._rect(self.stack))


if __name__ == "__main__":
    unittest.main()
