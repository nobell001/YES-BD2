"""Sidebar page switches start at once (Leo 2026-12-16 「側邊攔頁面在切換的時候會卡頓
載入也鈍鈍的」).

Offscreen at 175 % a switch covered the page with plain ground for a whole
turn of the event loop before its picture was taken, then faded for 220 ms;
every page built its rows the first time it was opened (任务设定 ~0.25 s to
appear), and 抽卡 read 60 portraits during its own entrance.
"""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QElapsedTimer
from PySide6.QtWidgets import QApplication, QLabel, QStackedWidget, QVBoxLayout, QWidget

from src.ui.shell import motion
from src.ui.shell.install import Shell
from src.ui.shell.motion import PageCover, waiting_to_show
from src.ui.shell.page import Page


def _app():
    return QApplication.instance() or QApplication([])


class _Stack:
    def __init__(self):
        self.app = _app()
        self.stack = QStackedWidget()
        self.stack.resize(400, 300)
        self.page = QWidget()
        self.layout = QVBoxLayout(self.page)
        self.layout.addWidget(QLabel("first"))
        self.stack.addWidget(self.page)
        self.stack.show()
        self.app.processEvents()

    def close(self):
        self.stack.close()
        self.stack.deleteLater()


class WaitingToShowTest(unittest.TestCase):
    def setUp(self):
        self.s = _Stack()

    def tearDown(self):
        self.s.close()

    def test_shown_page_has_nothing_waiting(self):
        self.assertFalse(waiting_to_show(self.s.page))

    def test_a_row_added_to_a_shown_page_waits_one_turn(self):
        self.s.layout.addWidget(QLabel("new row"))
        self.assertTrue(waiting_to_show(self.s.page))
        self.s.app.processEvents()
        self.assertFalse(waiting_to_show(self.s.page))

    def test_a_part_hidden_on_purpose_is_not_waiting(self):
        hidden = QLabel("closed panel")
        hidden.hide()
        self.s.layout.addWidget(hidden)
        self.s.app.processEvents()
        self.assertFalse(waiting_to_show(self.s.page))

    def test_parts_of_a_hidden_panel_are_not_waiting(self):
        panel = QWidget()
        QVBoxLayout(panel).addWidget(QLabel("inside"))
        panel.hide()
        self.s.layout.addWidget(panel)
        self.s.app.processEvents()
        panel.layout().addWidget(QLabel("added inside later"))
        self.assertFalse(waiting_to_show(self.s.page))


class CoverPictureTest(unittest.TestCase):
    def setUp(self):
        self.s = _Stack()
        self.cover = PageCover(self.s.stack)

    def tearDown(self):
        self.cover._anim.stop()
        self.s.close()

    def _wait(self, done, limit_ms=2000):
        timer = QElapsedTimer()
        timer.start()
        while not done() and timer.elapsed() < limit_ms:
            self.s.app.processEvents()

    def test_picture_is_taken_in_the_same_turn(self):
        self.cover.play(self.s.page)
        self.assertFalse(self.cover._shot.isNull())
        self.assertEqual(self.cover.geometry(), self.s.page.geometry())

    def test_picture_waits_for_new_rows_to_show(self):
        self.s.layout.addWidget(QLabel("built on first show"))
        self.cover.play(self.s.page)
        self.assertTrue(self.cover.isVisible())
        self.assertTrue(self.cover._shot.isNull())
        self._wait(lambda: not self.cover._shot.isNull())
        self.assertFalse(self.cover._shot.isNull())
        self.assertFalse(waiting_to_show(self.s.page))

    def test_motion_is_short(self):
        # 220 ms felt slow; the page's picture now shows at once.
        self.assertLessEqual(motion.DURATION_MS, 180)


class _CountingPage(Page):
    def __init__(self):
        super().__init__("countingPage", "title")
        self.refreshes = 0

    def refresh(self):
        self.refreshes += 1


class PageWarmTest(unittest.TestCase):
    def setUp(self):
        self.app = _app()

    def test_hidden_page_fills_once_before_it_is_opened(self):
        page = _CountingPage()
        page.warm()
        self.assertEqual(page.refreshes, 1)
        page.deleteLater()

    def test_a_shown_page_is_left_to_its_own_refresh(self):
        page = _CountingPage()
        page.show()
        self.app.processEvents()
        shown = page.refreshes
        page.warm()
        self.assertEqual(page.refreshes, shown)
        page.close()
        page.deleteLater()

    def test_a_failing_refresh_does_not_escape(self):
        page = _CountingPage()
        with mock.patch.object(page, "refresh", side_effect=ValueError("boom")):
            page.warm()
        self.assertTrue(page._failed)
        page.deleteLater()


class ShellWarmsPagesTest(unittest.TestCase):
    def _shell(self, pages):
        shell = SimpleNamespace(pages=pages, _warm_waiting=None)
        shell._warm_next_page = lambda: Shell._warm_next_page(shell)
        return shell

    def _page(self, visible=False, fails=False):
        page = mock.Mock()
        page.isVisible.return_value = visible
        if fails:
            page.warm.side_effect = RuntimeError("deleted")
        return page

    def test_one_page_per_turn_home_and_shown_pages_skipped(self):
        pages = {
            "home": self._page(),
            "daily": self._page(),
            "trade": self._page(visible=True),
            "map": self._page(),
        }
        shell = self._shell(pages)
        with mock.patch("src.ui.shell.install.QTimer.singleShot") as later:
            Shell._warm_next_page(shell)
            self.assertEqual(pages["daily"].warm.call_count, 1)
            self.assertEqual(pages["map"].warm.call_count, 0)
            self.assertEqual(later.call_count, 1)
            Shell._warm_next_page(shell)
        pages["home"].warm.assert_not_called()
        pages["trade"].warm.assert_not_called()
        self.assertEqual(pages["map"].warm.call_count, 1)
        self.assertEqual(shell._warm_waiting, [])

    def test_a_page_that_fails_does_not_stop_the_rest(self):
        pages = {"home": self._page(), "bad": self._page(fails=True), "good": self._page()}
        shell = self._shell(pages)
        with mock.patch("src.ui.shell.install.QTimer.singleShot"):
            Shell._warm_next_page(shell)
            Shell._warm_next_page(shell)
        pages["good"].warm.assert_called_once()


class GachaPortraitsAfterEntranceTest(unittest.TestCase):
    def test_portraits_are_read_after_the_switch_plays(self):
        from src.ui.shell import gacha_page

        _app()
        page = gacha_page.GachaPage()
        with (
            mock.patch("src.ui.shell.costume_picker.warm_up") as warm_up,
            mock.patch.object(gacha_page.QTimer, "singleShot") as later,
        ):
            page.show()
            QApplication.processEvents()
        warm_up.assert_not_called()
        delays = [call.args[0] for call in later.call_args_list]
        self.assertTrue(any(delay >= motion.DURATION_MS for delay in delays), delays)
        page.close()
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
