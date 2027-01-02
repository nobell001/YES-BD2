"""Every icon stands level with the words beside it, on every page and in
every floating window, in all 5 languages.

Leo 2027-01-02: 「警告頁面 驚嘆號圖沒有對齊 明顯偏高」, then 「整理一下ui看還有沒有
這種圖示都會水平或垂直跑掉的」.  A new page, or a new icon on an old one, is
measured here without a line of its own.  For Windows scaling and the windows
opened from the running tool, see tools/dev/render_shell.py (icons.jsonl).
"""

import importlib
import os
import re
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from src.ui import text_fit
from src.ui.shell.widgets import Button, IconLabel, Segmented, Text, hbox
from src.utils import accounts
from tests import test_floating_fit, test_schedule_dialog_fit
from tests.icon_align_audit import drawn, problems
from tests.qt_alive import close_if_alive
from tests.test_schedule_dialog_fit import LANGUAGES, _translator


def _nothing(*_args):
    pass


# Every page of the sidebar, and the sidebar itself: (file, class, arguments).
PAGES = (
    ("home", "HomePage", (_nothing, _nothing)),
    ("report_page", "ReportPage", ()),
    ("trade", "TradePage", ()),
    ("map_page", "MapPage", ()),
    ("story_page", "StoryPage", ()),
    ("talos_page", "TalosPage", ()),
    ("gacha_page", "GachaPage", ()),
    ("fishing_page", "FishingPage", ()),
    ("gather_page", "GatherPage", ()),
    ("powder_page", "PowderPage", ()),
    ("soul_wager_page", "SoulWagerPage", ()),
    ("guide_page", "GuidePage", ()),
    ("problem_page", "ProblemPage", ()),
    ("settings", "SettingsPage", (None,)),
    ("sidebar", "Sidebar", ()),
)


class _Looks(unittest.TestCase):
    """Own folder for what pages save, and the language's own font."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ok import og

        from src.ui.quest_theme import apply_app_font
        from src.ui.shell import theme

        patch = mock.patch.object(og, "app", SimpleNamespace(tr=lambda text: text), create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(apply_app_font)
        old = os.getcwd()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(accounts.reset_cache)
        self.addCleanup(os.chdir, old)
        os.chdir(folder.name)
        accounts.reset_cache()
        self.theme = theme

    def speak(self, language: str):
        from ok import og

        from src.ui.quest_theme import apply_app_font

        translate = _translator(language)
        # An empty label stays empty (gettext answers with its header).
        og.app.tr = lambda text: translate(text) if text else ""
        apply_app_font(language)
        return self.subTest(language=language)

    def host(self, width=980, height=800) -> QWidget:
        host = QWidget()
        host.resize(width, height)
        host.setStyleSheet(self.theme.style_sheet())
        # With QT_QPA_PLATFORM=windows (the player's own fonts) nothing pops up.
        host.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(close_if_alive, host)
        host.show()
        return host

    def settle(self):
        for _ in range(20):
            self.app.processEvents()


class PagesTest(_Looks):
    def test_the_list_has_every_page(self):
        from src.ui.shell import install

        with open(install.__file__, encoding="utf-8") as file:
            built = file.read()
        for name in set(re.findall(r"import (\w+Page|Sidebar)\b", built)):
            self.assertIn(name, [page[1] for page in PAGES])

    def test_icons_are_level_on_every_page(self):
        for language in LANGUAGES:
            with self.speak(language):
                for file, name, arguments in PAGES:
                    with self.subTest(page=name):
                        module = importlib.import_module(f"src.ui.shell.{file}")
                        page = getattr(module, name)(*arguments)
                        host = self.host()
                        page.setParent(host)
                        page.resize(host.size())
                        if name == "TradePage":
                            self._say_what_sells(page)
                        page.show()
                        self.settle()
                        self.assertTrue(drawn(page)[1], "no icon seen: the check sees nothing")
                        self.assertEqual([], problems(page))
                        page.hide()
                        host.close()

    def _say_what_sells(self, page):
        # The line under 招募书 is there as soon as the task is.
        from src.ui.shell.trade_assets import AssetBlock

        for block in page.findChildren(AssetBlock):
            block.state.set_text("不卖")


class PartsTest(_Looks):
    def test_buttons_choices_and_notes(self):
        for language in LANGUAGES:
            with self.speak(language):
                host = self.host(700, 300)
                row = hbox(host, (10, 10, 10, 10), 12)
                row.addWidget(Button("开始跑商", "primary", "play"))
                names = {"a": "这台桌面", "b": "桌面分身"}
                pictures = {"a": "mouse", "b": "monitor"}
                row.addWidget(Segmented(["a", "b"], "a", labels=names, icon_names=pictures))
                for role in ("h2", "h3", "", "sub", "muted"):
                    row.addWidget(IconLabel("circle-alert", 16, "warn"))
                    row.addWidget(Text("第 3 页 Runs", role))
                self.settle()
                self.assertEqual(8, len(drawn(host)[1]))
                self.assertEqual([], problems(host))
                host.close()

    def test_an_icon_out_of_place_is_found(self):
        """The check itself: 2 px off is seen, up, down and sideways."""
        self.speak("zh_CN")
        host = self.host(300, 120)
        text = Text("国国国国", "h3", parent=host)
        text.move(40, 20)
        icon = IconLabel("circle-alert", 16, "warn", parent=host)
        text.adjustSize()
        middle = text.y() + text.height() // 2 - 8
        alone = QWidget(host)
        alone.setGeometry(200, 60, 22, 22)
        inside = _Alone(alone)
        for widget in (text, icon, alone, inside):
            widget.show()
        for off in (0, -2, 2):
            with self.subTest(off=off):
                icon.move(16, middle + off)
                inside.move(off, 0)
                self.settle()
                found = problems(host)
                self.assertEqual(2 if off else 0, len(found), found)


class _Alone(QWidget):
    """A small button's icon, painted in its middle; moved, it is off."""

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(22, 22)
        self._off = 0

    def move(self, x, _y):
        self._off = x
        self.update()

    def paintEvent(self, _event):
        from src.ui.shell import icons

        painter = QPainter(self)
        icons.paint(painter, QRectF(4 + self._off, 4, 14, 14), "x", Qt.black)
        painter.end()


class LettersTest(_Looks):
    def test_the_letters_stand_in_the_middle_not_their_line(self):
        """text_fit.draw on real pixels: Chinese and capitals, each font."""
        for language in LANGUAGES:
            with self.speak(language):
                for size in (12, 14, 20, 30):
                    font = QFont(self.app.font())
                    font.setPixelSize(size)
                    offs = []
                    for words in ("国", "H"):
                        image = QImage(300, 300, QImage.Format_ARGB32)
                        image.fill(Qt.white)
                        image.setDevicePixelRatio(3)
                        painter = QPainter(image)
                        painter.setFont(font)
                        text_fit.draw(painter, QRectF(0, 0, 100, 100), Qt.AlignCenter, words)
                        painter.end()
                        rows = [
                            y
                            for y in range(300)
                            if any(image.pixelColor(x, y).lightness() < 128 for x in range(90, 210))
                        ]
                        offs.append((rows[0] + rows[-1] + 1) / 6 - 50)
                    # One lift for both, so words of a line keep one baseline.
                    off = sum(offs) / 2
                    self.assertLess(abs(off), 0.5, f"{language} {size} px: {offs}")


class _Icons:
    """The windows of another test, measured for icons instead of cut text."""

    module = None

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(self.module, "problems", problems)
        patch.start()
        self.addCleanup(patch.stop)


class FloatingWindowsTest(_Icons, test_floating_fit.FloatingFitTest):
    module = test_floating_fit


class ScheduleWindowsTest(_Icons, test_schedule_dialog_fit.ScheduleDialogFitTest):
    module = test_schedule_dialog_fit


def load_tests(loader, _tests, _pattern):
    """The two borrowed tests only where they look at a window."""
    suite = unittest.TestSuite()
    for case in (PagesTest, PartsTest, LettersTest):
        suite.addTests(loader.loadTestsFromTestCase(case))
    for name in ("test_run_notify_with_each_message", "test_map_week_restart",
                 "test_accounts_list_with_five_then_one_deleted", "test_account_mismatch"):
        suite.addTest(FloatingWindowsTest(name))
    suite.addTest(ScheduleWindowsTest("test_nothing_is_squashed_or_cut_in_any_language_or_look"))
    return suite


if __name__ == "__main__":
    unittest.main()
