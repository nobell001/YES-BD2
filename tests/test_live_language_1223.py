"""Another language without reopening the tool (Leo 2026-12-23 「有沒有辦法讓
切語言不要重開」)."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QLocale, QTranslator, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from src.ui import live_language, quest_theme
from src.ui.shell import hotkeys
from src.ui.shell.about_page import AboutHero
from src.ui.shell.install import LaterPages, Shell
from src.ui.shell.settings import LANGUAGE_LABELS, SettingsPage

ROOT = Path(__file__).resolve().parents[1]


class LoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        font = self.app.font()
        self.addCleanup(self.app.setFont, font)
        self.addCleanup(quest_theme.apply_app_font)
        self.addCleanup(self._drop_translators)
        here = os.getcwd()
        os.chdir(ROOT)
        self.addCleanup(os.chdir, here)

    def _drop_translators(self):
        for child in self.app.children():
            if isinstance(child, QTranslator):
                self.app.removeTranslator(child)
                child.deleteLater()

    def test_texts_and_fonts_follow(self):
        ok_app = SimpleNamespace(po_translation=None, locale=None)
        live_language.load(ok_app, QLocale("en_US"))
        self.assertEqual("Settings", ok_app.po_translation.gettext("设置"))
        self.assertEqual("en_US", ok_app.locale.name())
        self.assertEqual("YES-BD2 Round", self.app.font().families()[0])
        live_language.load(ok_app, QLocale("ja_JP"))
        self.assertEqual("設定", ok_app.po_translation.gettext("设置"))
        live_language.load(ok_app, QLocale("zh_TW"))
        self.assertNotIn("YES-BD2 Round", self.app.font().families())

    def test_a_language_without_a_catalog_is_marked_like_ok_does(self):
        ok_app = SimpleNamespace(po_translation=None, locale=None)
        with mock.patch("ok.core.translation.get_translations", side_effect=FileNotFoundError):
            live_language.load(ok_app, QLocale("zh_CN"))
        self.assertEqual("Failed", ok_app.po_translation)
        self.assertEqual("zh_CN", ok_app.locale.name())

    def test_translators_do_not_pile_up(self):
        ok_app = SimpleNamespace(po_translation=None, locale=None)
        for name in ("en_US", "ja_JP", "ko_KR", "zh_TW"):
            live_language.load(ok_app, QLocale(name))
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        left = [child for child in self.app.children() if isinstance(child, QTranslator)]
        self.assertLessEqual(len(left), 1)


class _Card(QWidget):
    """What 设置 uses of ok's UpdateCard."""

    check_started = Signal()
    update_available_changed = Signal(bool)
    words = {}

    def __init__(self):
        super().__init__()
        self.current_version = "v0.6.2"
        self.versions = []
        self._busy = False
        self.status_label = QLabel("", self)
        self.check_button = QPushButton(self.tr("Check for updates"), self)
        self.notes_edit = QWidget(self)

    def tr(self, text):
        return self.words.get(text, text)

    def check_for_updates(self):
        self.check_started.emit()
        self._set_busy(True)
        self._set_status(self.tr("Checking for updates…"))

    def _set_busy(self, busy, **_kwargs):
        self._busy = busy

    def _set_status(self, text, error=False):
        self.status_label.setText(text)

    def _selection_changed(self, *_args):
        pass

    def _set_notes(self, text):
        self.notes_edit.setVisible(bool(text))


class UpdateCardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_what_it_shows_is_said_again(self):
        card = _Card()
        card.words = {"Check for updates": "检查", "Failed to check for updates: {error}": "失败：{error}"}
        card.check_button.setText("检查")
        card.status_label.setText("失败：timeout")
        before = live_language.card_words(card)
        card.words = {"Check for updates": "検索"}
        live_language.retranslate_card(card, before)
        self.assertEqual("検索", card.check_button.text())
        self.assertEqual("Failed to check for updates: timeout", card.status_label.text())
        card.status_label.setText("v0.6.3")
        live_language.retranslate_card(card, before)
        self.assertEqual("v0.6.3", card.status_label.text())

    def test_a_check_going_on_moves_to_the_new_page(self):
        card = _Card()
        window = QWidget()
        self.addCleanup(window.close)
        window.about_tab = SimpleNamespace(update_card=card)
        old = AboutHero(window)
        card.check_for_updates()
        self.assertTrue(old._checking)
        old.hand_over()
        self.assertIsNone(old.update_card)
        for name in ("_set_status", "_set_busy", "_selection_changed", "_set_notes"):
            self.assertNotIn(name, card.__dict__)
        new = AboutHero(window)
        self.assertIs(new.update_card, card)
        self.assertTrue(new._checking)
        with mock.patch.object(old, "_show_status") as told:
            card._set_busy(False)
            card._set_status("No updates available.")
            card.update_available_changed.emit(True)
        told.assert_not_called()
        self.assertFalse(new._checking)
        self.assertTrue(new._available)
        self.assertFalse(old._available)


class ChangeLanguageTest(unittest.TestCase):
    """Shell.change_language with stand-ins for the window and the pages."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _shell(self):
        settings = mock.Mock()
        home, trade = mock.Mock(), mock.Mock()
        old = LaterPages(mock.Mock())
        old.update({"home": home, "trade": trade, "settings": settings})
        old.later("map", mock.Mock(side_effect=AssertionError("an old page was still built")))
        new = LaterPages(mock.Mock())
        new.update({"home": mock.Mock(), "trade": mock.Mock(), "settings": mock.Mock()})
        window = mock.Mock()
        window.about_tab.update_card = None
        window.stackedWidget.currentWidget.return_value = settings
        shell = SimpleNamespace(window=window, sidebar=mock.Mock(), pages=old, cover=mock.Mock())
        shell._put_in_window = mock.Mock()
        shell._make_next_page = mock.Mock()
        shell._retranslate_the_rest = mock.Mock()
        shell._drop = lambda sidebar, pages: Shell._drop(shell, sidebar, pages)
        shell._remake_pages = lambda: Shell._remake_pages(shell)
        return shell, old, new

    def _change(self, shell):
        app = SimpleNamespace(locale="old")
        with (
            mock.patch("ok.og.app", app, create=True),
            mock.patch.object(live_language, "saved_locale", return_value="new"),
            mock.patch.object(live_language, "load") as load,
        ):
            return Shell.change_language(shell), [call.args[1] for call in load.call_args_list]

    def test_new_pages_take_the_old_ones_place(self):
        shell, old, new = self._shell()
        sidebar = mock.Mock()

        def make(let_go):
            let_go()
            return sidebar, new

        shell._make_pages = make
        changed, loaded = self._change(shell)
        self.assertTrue(changed)
        self.assertEqual(["new"], loaded)
        self.assertIs(shell.pages, new)
        self.assertIs(shell.sidebar, sidebar)
        shell.window.switchTo.assert_called_once_with(new["settings"])
        sidebar.select.assert_called_once_with("settings")
        new["home"].carry_on.assert_called_once_with(old["home"])
        for key in ("home", "trade", "settings"):
            old[key].let_go.assert_called_once_with()
            old[key].deleteLater.assert_called_once_with()
        self.assertEqual([], old.waiting())
        new["settings"]._offer_relaunch.assert_not_called()
        shell.window.setUpdatesEnabled.assert_called_with(True)

    def test_when_it_fails_the_old_pages_stay_and_reopening_is_offered(self):
        shell, old, _new = self._shell()
        sidebar = shell.sidebar
        shell._make_pages = mock.Mock(side_effect=ValueError("boom"))
        changed, loaded = self._change(shell)
        self.assertFalse(changed)
        self.assertEqual(["new", "old"], loaded)
        self.assertIs(shell.pages, old)
        self.assertIs(shell.sidebar, sidebar)
        old["trade"].deleteLater.assert_not_called()
        self.assertEqual(["map"], old.waiting())
        old["settings"]._offer_relaunch.assert_called_once_with()
        shell.window.setUpdatesEnabled.assert_called_with(True)

    def test_when_it_fails_the_update_card_speaks_the_old_language_again(self):
        shell, old, _new = self._shell()
        card = _Card()
        card.words = {"Check for updates": "检查"}
        card.check_button.setText("检查")
        shell.window.about_tab.update_card = card

        def make(let_go):
            card.words = {"Check for updates": "検索"}  # what load() does
            let_go()
            raise ValueError("boom")

        def load(_app, locale):
            if locale == "old":
                card.words = {"Check for updates": "检查"}

        shell._make_pages = make
        with (
            mock.patch("ok.og.app", SimpleNamespace(locale="old"), create=True),
            mock.patch.object(live_language, "saved_locale", return_value="new"),
            mock.patch.object(live_language, "load", side_effect=load),
        ):
            self.assertFalse(Shell.change_language(shell))
        self.assertEqual("检查", card.check_button.text())

    def test_the_other_pages_are_made_one_at_a_time_then_filled(self):
        pages = LaterPages(mock.Mock())
        report, trade = mock.Mock(), mock.Mock()
        pages.later("report", report)
        pages.later("trade", trade)
        shell = SimpleNamespace(pages=pages, _warm_next_page=mock.Mock(), _warm_waiting=["old"])
        shell._make_next_page = lambda which: Shell._make_next_page(shell, which)
        with mock.patch("src.ui.shell.install.QTimer.singleShot") as later:
            Shell._make_next_page(shell, pages)
            report.assert_called_once_with()
            trade.assert_not_called()
            for _ in range(2):
                later.call_args.args[1]()
            trade.assert_called_once_with()
            self.assertIsNone(shell._warm_waiting)
            later.call_args.args[1]()
        shell._warm_next_page.assert_called_once_with(pages)
        # Pages of a language already left again are not made any more.
        gone = LaterPages(mock.Mock())
        gone.later("report", mock.Mock(side_effect=AssertionError))
        Shell._make_next_page(shell, gone)
        self.assertEqual(["report"], gone.waiting())

    def test_picking_a_language_changes_it_after_the_menu_is_done(self):
        shell = mock.Mock()
        page = mock.Mock()
        page.window.return_value = SimpleNamespace(_bd2_shell=shell)
        modes = list(LANGUAGE_LABELS)
        with (
            mock.patch("src.ui.shell.settings.set_language_mode") as kept,
            mock.patch("src.ui.shell.settings.QTimer.singleShot") as later,
        ):
            SettingsPage._language_picked(page, 1)
        kept.assert_called_once_with(modes[1])
        later.assert_called_once_with(0, shell, shell.change_language)
        page._offer_relaunch.assert_not_called()


class ListenersTest(unittest.TestCase):
    def test_a_page_thrown_away_hears_no_more_key_changes(self):
        with mock.patch.object(hotkeys, "_changed", []) as kept:
            heard = mock.Mock()
            hotkeys.on_changed(heard)
            hotkeys.off_changed(heard)
            hotkeys.off_changed(heard)
            self.assertEqual([], kept)


if __name__ == "__main__":
    unittest.main()
