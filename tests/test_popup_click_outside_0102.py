"""Leo 2027-01-02, two pictures of the 跑商 page: 「像這種彈窗 應該要我點主畫面
他就消失 而不是只能點x」 (循环砍价) and 「這個彈出來 主畫面沒有變黑 導致視覺不美觀」
(收藏清单).  Every window over the tool dims it and closes on a click outside."""

import ast
import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from src.ui.shell import theme
from src.ui.shell.ask_box import AskBox
from src.ui.shell.problem_page import GithubGuide
from src.ui.shell.trade import BargainDialog
from src.ui.shell.trade_favorites import FavoritesWindow
from tests.qt_alive import close_if_alive

SHELL = Path(__file__).resolve().parents[1] / "src" / "ui" / "shell"
CORNER = QPoint(12, 12)
app = QApplication.instance() or QApplication([])


def settle(rounds=10):
    for _ in range(rounds):
        app.processEvents()


def a_moment_later(overlay):
    """Past the double click and activation pauses, without waiting for them."""
    overlay._outside._quiet_until = 0.0


class Case(unittest.TestCase):
    def setUp(self):
        self.addCleanup(theme.set_theme_mode, theme.theme_mode())
        self.host = QWidget()
        self.host.setAttribute(Qt.WA_StyledBackground, True)
        self.host.setStyleSheet("background: #f4f4f8;")
        self.host.resize(1350, 876)
        self.host.show()
        self.addCleanup(self.host.deleteLater)
        self.addCleanup(self.host.close)
        settle()

    def open(self, dialog: QDialog) -> list[int]:
        answers: list[int] = []
        dialog.finished.connect(answers.append)
        dialog.open()
        self.addCleanup(close_if_alive, dialog)
        if hasattr(dialog, "_open"):
            dialog._open.go(1.0, animate=False)
        settle()
        return answers


class ClickOutsideTest(Case):
    def dialogs(self):
        yield BargainDialog(self.host, 10, 200, "按 F10 可随时停止")
        yield AskBox(self.host, "游戏还没开", "要帮你打开游戏吗？", "打开并开始")
        yield GithubGuide(self.host)

    def test_a_click_on_the_dimmed_tool_is_cancel(self):
        for dialog in self.dialogs():
            with self.subTest(type(dialog).__name__):
                answers = self.open(dialog)
                a_moment_later(dialog)
                QTest.mouseClick(dialog, Qt.LeftButton, pos=CORNER)
                settle()
                self.assertEqual([QDialog.Rejected], answers)

    def test_clicks_and_drags_from_the_panel_keep_it_open(self):
        for dialog in self.dialogs():
            with self.subTest(type(dialog).__name__):
                panel = getattr(dialog, "panel", None) or dialog.card
                answers = self.open(dialog)
                blank = panel.geometry().topLeft() + QPoint(30, 24)
                for press, release in ((blank, blank), (blank, CORNER), (CORNER, blank)):
                    a_moment_later(dialog)
                    QTest.mousePress(dialog, Qt.LeftButton, pos=press)
                    QTest.mouseRelease(dialog, Qt.LeftButton, pos=release)
                QTest.mouseClick(dialog, Qt.RightButton, pos=CORNER)
                settle()
                self.assertEqual([], answers)
                self.assertTrue(dialog.isVisible())

    def test_the_double_click_that_opened_it_does_not_close_it(self):
        dialog = BargainDialog(self.host, 10, 200, "")
        answers = self.open(dialog)
        QTest.mouseClick(dialog, Qt.LeftButton, pos=CORNER)
        settle()
        self.assertEqual([], answers)

    def test_coming_back_to_the_tool_or_closing_a_menu_does_not_close_it(self):
        dialog = BargainDialog(self.host, 10, 200, "")
        answers = self.open(dialog)
        for kind in (QEvent.WindowActivate, QEvent.Enter):
            a_moment_later(dialog)
            QApplication.sendEvent(dialog, QEvent(kind))
            self.assertGreater(dialog._outside._quiet_until, time.monotonic())
            QTest.mouseClick(dialog, Qt.LeftButton, pos=CORNER)
            settle()
            self.assertEqual([], answers)


class FavoritesDimmedTest(Case):
    def setUp(self):
        super().setUp()
        self.window = FavoritesWindow(self.host)
        self.shade = self.window.shade

    def light(self, point: QPoint) -> int:
        return QColor(self.host.grab().toImage().pixel(point)).lightness()

    def show_it(self):
        self.window.open_now()
        self.shade._shown.go(1.0, animate=False)
        self.window._shown.go(1.0, animate=False)
        settle()

    def test_the_tool_behind_is_dimmed_like_the_other_windows(self):
        for mode in ("light", "dark"):
            with self.subTest(mode):
                theme.set_theme_mode(mode)
                before = self.light(CORNER)
                self.show_it()
                chart = self.light(CORNER)
                self.assertEqual(self.host.rect(), self.shade.geometry())
                self.window.close_now()
                settle()
                self.assertEqual(before, self.light(CORNER))
                dialog = BargainDialog(self.host, 10, 200, "")
                self.open(dialog)
                over = self.host.grab()
                from PySide6.QtGui import QPainter

                painter = QPainter(over)
                painter.drawPixmap(0, 0, dialog.grab())
                painter.end()
                other = QColor(over.toImage().pixel(CORNER)).lightness()
                close_if_alive(dialog)
                self.assertLess(chart, before - 60)
                self.assertAlmostEqual(other, chart, delta=2)

    def test_it_covers_a_window_made_bigger(self):
        self.show_it()
        self.host.resize(1900, 1000)
        settle()
        self.assertEqual(self.host.rect(), self.shade.geometry())

    def test_a_click_outside_closes_it_once(self):
        closed = []
        self.window.closed.connect(lambda: closed.append(1))
        self.show_it()
        a_moment_later(self.shade)
        QTest.mouseClick(self.shade, Qt.LeftButton, pos=CORNER)
        settle()
        self.assertEqual([1], closed)
        self.assertFalse(self.window.isVisible() or self.shade.isVisible())

    def test_the_page_behind_gets_no_click(self):
        pressed = []
        self.host.mousePressEvent = lambda _event: pressed.append(1)
        self.show_it()
        at = self.host.childAt(CORNER)
        self.assertIs(self.shade, at)
        QTest.mouseClick(at, Qt.LeftButton, pos=CORNER)
        self.assertEqual([], pressed)
        # The chart itself stays on top of the dimming.
        inside = self.window.geometry().center()
        self.assertTrue(self.window.isAncestorOf(self.host.childAt(inside)))

    def test_it_goes_with_the_page(self):
        import shiboken6

        self.show_it()
        self.window.close_now()
        self.window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        settle()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertFalse(shiboken6.isValid(self.shade))


class LauncherNoticeTest(Case):
    def test_it_is_the_tools_own_window(self):
        from src.compat import launcher_update_notice as notice

        config = {"links": {"default": {"download": "https://example.com/setup"}}}
        for answer in (True, False):
            with (
                mock.patch.object(notice, "launcher_requires_reinstall", return_value=True),
                mock.patch.object(notice.QDesktopServices, "openUrl") as opened,
                mock.patch("src.ui.shell.ask_box.ask", return_value=answer) as asked,
            ):
                notice.show_launcher_update_notice(
                    self.host, SimpleNamespace(pyappify_version="v1"), config
                )
            self.assertEqual("需要更新启动器", asked.call_args[0][1])
            self.assertEqual(int(answer), opened.call_count)


class EveryWindowTest(unittest.TestCase):
    def test_every_dialog_has_the_click_outside(self):
        """A new QDialog of the tool is a Floating, or brings the rule itself."""
        for path in SHELL.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.ClassDef) and any(
                    isinstance(base, ast.Name) and base.id == "QDialog" for base in node.bases
                ):
                    with self.subTest(f"{path.name}: {node.name}"):
                        if node.name == "PictureDialog":
                            continue  # any click closes a picture
                        self.assertIn("OutsideClick(", ast.get_source_segment(source, node))


if __name__ == "__main__":
    unittest.main()
