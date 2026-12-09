"""设置「最小化到托盘」 (player 2026-12-04, relayed by Leo 「客户端和桌面分身最小化到托盘」):
off unless turned on; then a minimised tool window and 桌面分身 window lose
their taskbar button (the window stays minimised, so the clone keeps
drawing), and one click on the icon opens the window again."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from src.ui.shell import tray as tray_module
from src.ui.shell.widgets import t
from src.utils import tray_mode

REPO = Path(__file__).resolve().parents[1]
VIEWER_SOURCE = REPO / "tools" / "clone_desktop" / "CloneDesktop.cs"


class _Saved:
    """configs/tray_mode.json and the viewer's folder in a temp folder."""

    def __init__(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.settings = root / "configs" / "tray_mode.json"
        self.flag = root / "clone-desktop" / tray_mode.VIEWER_FLAG_NAME
        self.patches = [
            mock.patch.object(tray_mode, "SETTINGS_FILE", self.settings),
            mock.patch.object(tray_mode, "viewer_flag", lambda: self.flag),
        ]

    def __enter__(self):
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *_exc):
        for patch in reversed(self.patches):
            patch.stop()
        self.folder.cleanup()


class SettingTest(unittest.TestCase):
    def test_off_unless_turned_on(self):
        with _Saved():
            self.assertFalse(tray_mode.enabled())

    def test_turning_on_and_off_tells_the_clone_viewer(self):
        with _Saved() as saved:
            tray_mode.set_enabled(True)
            self.assertTrue(tray_mode.enabled())
            self.assertTrue(saved.flag.exists())
            tray_mode.set_enabled(False)
            self.assertFalse(tray_mode.enabled())
            self.assertFalse(saved.flag.exists())

    def test_sync_follows_a_setting_changed_elsewhere(self):
        # The tool in the 桌面分身 shares configs/: the next open syncs.
        with _Saved() as saved:
            saved.settings.parent.mkdir(parents=True)
            saved.settings.write_text('{"minimize_to_tray": true}', encoding="utf-8")
            tray_mode.sync_viewer()
            self.assertTrue(saved.flag.exists())

    def test_broken_file_reads_as_off(self):
        with _Saved() as saved:
            saved.settings.parent.mkdir(parents=True)
            saved.settings.write_text("{not json", encoding="utf-8")
            self.assertFalse(tray_mode.enabled())

    def test_tip_once(self):
        with _Saved():
            self.assertFalse(tray_mode.tip_shown())
            tray_mode.mark_tip_shown()
            self.assertTrue(tray_mode.tip_shown())

    def test_open_viewer_passes_the_setting(self):
        source = (REPO / "src" / "utils" / "clone_desktop.py").read_text(encoding="utf-8")
        body = source.split("def open_viewer", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("tray_mode.sync_viewer()", body)

    def test_taskbar_calls_do_nothing_off_windows(self):
        with mock.patch.object(tray_mode.sys, "platform", "linux"):
            self.assertFalse(tray_mode.hide_taskbar_button(123))
            self.assertFalse(tray_mode.show_taskbar_button(123))
        self.assertFalse(tray_mode.hide_taskbar_button(0))


class _Window(QWidget):
    def __init__(self):
        super().__init__()
        self.minimized = False
        self.fronted = 0
        self.tray = QSystemTrayIcon()
        menu = QMenu()
        menu.addAction("Exit")
        self.tray.setContextMenu(menu)
        self.tray.showMessage = mock.Mock()

    def isMinimized(self):
        return self.minimized

    def bring_to_front(self):
        self.fronted += 1


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.saved = _Saved().__enter__()
        self.addCleanup(self.saved.__exit__)
        clone = mock.patch.object(tray_module, "_in_clone", return_value=False)
        clone.start()
        self.addCleanup(clone.stop)
        self.on = True
        self.hidden, self.shown = [], []
        self.window = _Window()
        self.tray = tray_module.TrayMinimize(
            self.window,
            hide_button=lambda hwnd: self.hidden.append(hwnd) or True,
            show_button=lambda hwnd: self.shown.append(hwnd) or True,
            enabled=lambda: self.on,
        )

    def test_minimised_window_leaves_the_taskbar_and_comes_back(self):
        self.window.minimized = True
        self.tray.follow()
        self.assertEqual(1, len(self.hidden))
        self.assertTrue(self.tray.button_hidden)
        self.assertTrue(self.tray.recheck.isActive())
        self.window.minimized = False
        self.tray.follow()
        self.assertEqual(1, len(self.shown))
        self.assertFalse(self.tray.button_hidden)
        self.assertFalse(self.tray.recheck.isActive())

    def test_setting_off_keeps_the_taskbar_button(self):
        self.on = False
        self.window.minimized = True
        self.tray.follow()
        self.assertEqual([], self.hidden)
        self.assertEqual([], self.shown)

    def test_turning_off_while_minimised_puts_the_button_back(self):
        self.window.minimized = True
        self.tray.follow()
        self.on = False
        self.tray.follow()
        self.assertEqual(1, len(self.shown))

    def test_never_inside_the_clone(self):
        self.window.minimized = True
        with mock.patch.object(tray_module, "_in_clone", return_value=True):
            self.tray.follow()
        self.assertEqual([], self.hidden)

    def test_first_time_says_where_it_went_only_once(self):
        self.window.minimized = True
        self.tray.follow()
        self.window.minimized = False
        self.tray.follow()
        self.window.minimized = True
        self.tray.follow()
        self.window.tray.showMessage.assert_called_once_with("YES-BD2", t(tray_module.TIP_TEXT))

    def test_one_click_on_the_icon_opens_the_window(self):
        self.tray._clicked(QSystemTrayIcon.ActivationReason.Trigger)
        self.assertEqual(1, self.window.fronted)
        self.tray._clicked(QSystemTrayIcon.ActivationReason.Context)
        self.assertEqual(1, self.window.fronted)

    def test_icon_taken_off_when_the_tool_quits(self):
        """ok-script's exit watchdog can end with os._exit; a shown icon was then
        left as a ghost (2K 2026-12-09)."""
        self.window.tray.hide = mock.Mock()
        self.app.aboutToQuit.emit()
        self.window.tray.hide.assert_called()

    def test_menu_starts_with_show(self):
        actions = self.window.tray.contextMenu().actions()
        self.assertEqual(t("显示"), actions[0].text())
        self.assertTrue(actions[1].isSeparator())
        self.assertEqual("Exit", actions[-1].text())
        actions[0].trigger()
        self.assertEqual(1, self.window.fronted)


class WordsTest(unittest.TestCase):
    """简中 text in the source; 繁中 says 系統匣 / 工作列, not OpenCC's 托盤."""

    TEXTS = (
        "最小化到托盘",
        "最小化时收进右下角托盘、不占任务栏，点一下图标就打开；桌面分身窗口也一样，分身照样继续跑",
        tray_module.TIP_TEXT,
    )

    def test_source_is_simplified(self):
        settings = (REPO / "src" / "ui" / "shell" / "settings.py").read_text(encoding="utf-8")
        for text in self.TEXTS[:2]:
            self.assertIn(f'"{text}"', settings)
        for text in self.TEXTS:
            for taiwan in ("工作列", "視窗", "圖示", "系統匣"):
                self.assertNotIn(taiwan, text)

    def test_every_language_has_them(self):
        for language in ("zh_TW", "en_US", "ja_JP", "ko_KR"):
            catalog = (REPO / "i18n" / language / "LC_MESSAGES" / "ok.po").read_text(encoding="utf-8")
            for text in self.TEXTS:
                self.assertIn(f'msgid "{text}"', catalog, language)
        taiwan = (REPO / "i18n" / "zh_TW" / "LC_MESSAGES" / "ok.po").read_text(encoding="utf-8")
        self.assertIn('msgstr "最小化到系統匣"', taiwan)


class ViewerSourceTest(unittest.TestCase):
    """CloneDesktop.cs is built on the player's PC; its side is checked as text."""

    @classmethod
    def setUpClass(cls):
        cls.source = VIEWER_SOURCE.read_text(encoding="utf-8")

    def test_reads_the_same_flag_file(self):
        self.assertIn(f'"{tray_mode.VIEWER_FLAG_NAME}"', self.source)

    def test_window_stays_minimised_never_hidden(self):
        # Hiding would stop the clone's display; only the button goes.
        follow = self.source.split("Action followTray = delegate", 1)[1].split("};", 1)[0]
        self.assertIn("FormWindowState.Minimized", follow)
        self.assertNotIn("Hide()", follow)
        # Changing ShowInTaskbar makes WinForms build the window anew (the clone with it).
        self.assertNotIn("ShowInTaskbar", follow)

    def test_followed_on_resize_and_every_poll(self):
        self.assertIn("form.Resize += delegate", self.source)
        tick = self.source.split("timer.Tick += delegate", 1)[1]
        self.assertIn("followTray();", tick)

    def test_one_click_opens_the_clone_window(self):
        self.assertRegex(self.source, r"tray\.MouseClick \+= .*MouseButtons\.Left\) show\(\)")

    def test_c_sharp_5_only(self):
        # csc.exe of .NET Framework 4: no interpolated strings or ?. in the new code.
        added = self.source.split("static ITaskbarList taskbar;", 1)[1].split("static bool? simplified", 1)[0]
        self.assertIsNone(re.search(r'\$"|\?\.', added))


if __name__ == "__main__":
    unittest.main()
