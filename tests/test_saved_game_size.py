"""The game size set with 首页「调整」 is remembered (player 2026-12-04).

「自选分辨率能加一个记忆功能吗，我习惯用2k分辨率…很多时候又要调一次2k」:
the list started at 1080p on each tool start and a game opened again came up
at its own size.  Now a size set with 「调整」 is saved, the list starts at it,
and each newly opened game window is set to it once while nothing runs.
"""

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.utils import game_size


class _SavedFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "configs" / "game_window_size.json"
        patcher = mock.patch.object(game_size, "SAVED_SIZE_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)


class SavedSizeFileTest(_SavedFile):
    def test_nothing_saved_yet(self):
        self.assertIsNone(game_size.saved_size())

    def test_a_remembered_size_comes_back(self):
        game_size.remember_size((2560, 1440))
        self.assertEqual((2560, 1440), game_size.saved_size())
        game_size.remember_size((3840, 2160))
        self.assertEqual((3840, 2160), game_size.saved_size())

    def test_untested_sizes_are_not_kept(self):
        game_size.remember_size((1600, 900))
        self.assertIsNone(game_size.saved_size())
        self.assertFalse(self.path.exists())

    def test_a_broken_file_reads_as_nothing_saved(self):
        self.path.parent.mkdir(parents=True)
        for text in ("{", "[]", '{"size": "2K"}', '{"size": [1600, 900]}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertIsNone(game_size.saved_size(), text)


class SavedSizeWatchTest(unittest.TestCase):
    SAVED = (2560, 1440)

    def setUp(self):
        self.watch = game_size.SavedSizeWatch()

    def due(self, now, hwnd=7, size=(1920, 1080), idle=True, saved=SAVED):
        return self.watch.due(hwnd, size, saved, idle, now)

    def test_a_fullscreen_game_is_left_alone(self):
        """Live 4K 2026-12-06 (player 「全屏游戏打开工具会掉帧」): the watch turned
        the game's own 全屏 into a window, the game went back to fullscreen
        3 s later, two hitches.  A fullscreen window has its turn at once."""
        for now in (0, 10, 20, 60):
            self.assertFalse(self.watch.due(7, (3840, 2160), self.SAVED, True, now, fullscreen=True))
        # Still left alone after the player makes it a window: it had its turn.
        self.assertFalse(self.due(70, size=(1920, 1080)))
        # Another window (the game opened again) gets its own turn.
        self.assertFalse(self.due(80, hwnd=8))
        self.assertTrue(self.due(90, hwnd=8))

    def test_a_new_window_is_set_once_after_it_settles(self):
        self.assertFalse(self.due(0))
        self.assertFalse(self.due(9))
        self.assertTrue(self.due(10))
        self.watch.done(7)
        self.assertFalse(self.due(20))
        # The game opened again: a new window gets its turn.
        self.assertFalse(self.due(30, hwnd=8))
        self.assertTrue(self.due(40, hwnd=8))

    def test_waits_while_the_game_still_changes_its_size(self):
        self.due(0, size=(1280, 720))
        self.assertFalse(self.due(10, size=(1920, 1080)))
        self.assertFalse(self.due(12))
        self.assertTrue(self.due(13))

    def test_not_while_a_run_goes_then_after_it(self):
        self.due(0)
        self.assertFalse(self.due(15, idle=False))
        self.assertTrue(self.due(300, idle=True))

    def test_a_window_already_at_the_saved_size_is_left_alone_after(self):
        self.due(0, size=self.SAVED)
        self.assertFalse(self.due(10, size=self.SAVED))
        # The player made it smaller by hand: it stays that way.
        self.due(11)
        self.assertFalse(self.due(30))

    def test_nothing_without_a_saved_size(self):
        self.due(0, saved=None)
        self.assertFalse(self.due(60, saved=None))

    def test_no_window_no_change(self):
        self.assertFalse(self.watch.due(0, None, self.SAVED, True, 0))
        self.assertFalse(self.watch.due(0, None, self.SAVED, True, 60))


class ControllerQuietTest(unittest.TestCase):
    """The watch's own resize shows no pop-ups; a 「调整」 press still does."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtWidgets import QWidget

        from src.ui.manual_resolution import ManualResolutionController

        self.widget = QWidget()
        self.addCleanup(self.widget.deleteLater)
        self.widget.apply_button = mock.Mock()
        self.widget.set_status = mock.Mock()
        self.widget.remember_resolution = mock.Mock()
        self.widget.selected_resolution = (2560, 1440)
        self.controller = ManualResolutionController(self.widget)
        import ok.ui.qt.util.Alert as alert

        self.info = mock.patch.object(alert, "alert_info").start()
        self.error = mock.patch.object(alert, "alert_error").start()
        self.addCleanup(mock.patch.stopall)

    def result(self, changed=True):
        from src.ui.manual_resolution import WindowResizeResult

        return WindowResizeResult(2560, 1440, changed=changed)

    def test_a_press_that_works_is_remembered_and_shown(self):
        self.controller._quiet = False
        self.controller._resize_succeeded(self.result())
        self.widget.remember_resolution.assert_called_once_with((2560, 1440))
        self.info.assert_called_once()

    def test_a_press_on_a_window_already_that_size_is_remembered_too(self):
        self.controller._quiet = False
        self.controller._resize_succeeded(self.result(changed=False))
        self.widget.remember_resolution.assert_called_once_with((2560, 1440))

    def test_the_watch_resize_shows_no_popup(self):
        self.controller._quiet = True
        self.controller._resize_succeeded(self.result())
        self.info.assert_not_called()
        self.assertIn("2560", self.widget.set_status.call_args[0][0])

    def test_the_watch_failure_shows_no_popup(self):
        self.controller._quiet = True
        self.controller._resize_failed("游戏窗口已最小化，请先恢复窗口。")
        self.error.assert_not_called()
        self.assertIn("最小化", self.widget.set_status.call_args[0][0])
        self.controller._quiet = False
        self.controller._resize_failed("游戏窗口已最小化，请先恢复窗口。")
        self.error.assert_called_once()

    def test_the_watch_does_not_start_while_a_task_runs(self):
        import ok

        og = SimpleNamespace(
            executor=SimpleNamespace(current_task=object(), paused=False),
            device_manager=object(),
        )
        with mock.patch.object(ok, "og", og):
            self.assertFalse(self.controller.apply_saved_resolution((2560, 1440)))
        self.error.assert_not_called()
        self.widget.set_status.assert_not_called()


class CardTest(_SavedFile):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def card(self, width=1920, height=1080, hwnd=7, task=None):
        import ok

        from src.ui.shell import game_size_card

        self.window = SimpleNamespace(exists=True, width=width, height=height, hwnd=hwnd)
        og = SimpleNamespace(
            device_manager=SimpleNamespace(hwnd_window=self.window),
            executor=SimpleNamespace(current_task=task, paused=False),
        )
        patcher = mock.patch.object(ok, "og", og)
        patcher.start()
        self.addCleanup(patcher.stop)
        clone = mock.patch("src.utils.clone_desktop.in_clone", return_value=False)
        clone.start()
        self.addCleanup(clone.stop)
        card = game_size_card.GameSizeCard()
        card._watch_timer.stop()
        self.addCleanup(card.deleteLater)
        return card

    def test_list_starts_at_the_saved_size_and_keeps_it(self):
        game_size.remember_size((2560, 1440))
        card = self.card(3840, 2160)
        card.refresh()
        self.assertEqual((2560, 1440), card.selected_resolution)
        self.assertIn("2560", card.words)

    def test_without_a_saved_size_the_list_still_follows_the_window(self):
        card = self.card(3840, 2160)
        card.refresh()
        self.assertEqual((3840, 2160), card.selected_resolution)

    def test_a_working_press_saves_the_size(self):
        card = self.card()
        card.remember_resolution((2560, 1440))
        self.assertEqual((2560, 1440), game_size.saved_size())

    def test_a_new_game_window_is_set_to_the_saved_size(self):
        game_size.remember_size((2560, 1440))
        card = self.card()
        apply = mock.patch.object(card.controller, "apply_saved_resolution").start()
        self.addCleanup(mock.patch.stopall)
        start = time.monotonic()
        with mock.patch.object(card_time(), "monotonic", return_value=start):
            card._watch_tick()
        with mock.patch.object(card_time(), "monotonic", return_value=start + 15):
            card._watch_tick()
            card._watch_tick()
        apply.assert_called_once_with((2560, 1440))

    def test_a_window_set_by_hand_is_left_alone(self):
        game_size.remember_size((2560, 1440))
        card = self.card()
        apply = mock.patch.object(card.controller, "apply_saved_resolution").start()
        self.addCleanup(mock.patch.stopall)
        card._pressed()
        start = time.monotonic()
        with mock.patch.object(card_time(), "monotonic", return_value=start):
            card._watch_tick()
        with mock.patch.object(card_time(), "monotonic", return_value=start + 15):
            card._watch_tick()
        apply.assert_not_called()

    def test_not_while_a_run_goes(self):
        game_size.remember_size((2560, 1440))
        card = self.card(task=object())
        apply = mock.patch.object(card.controller, "apply_saved_resolution").start()
        self.addCleanup(mock.patch.stopall)
        start = time.monotonic()
        with mock.patch.object(card_time(), "monotonic", return_value=start):
            card._watch_tick()
        with mock.patch.object(card_time(), "monotonic", return_value=start + 15):
            card._watch_tick()
        apply.assert_not_called()


def card_time():
    from src.ui.shell import game_size_card

    return game_size_card.time


class TextsTranslatedTest(unittest.TestCase):
    def test_new_texts_are_in_the_ui_workbook(self):
        import json

        folder = Path(__file__).resolve().parents[1] / "tools" / "i18n"
        keys = set(json.loads((folder / "ui_keys.json").read_text(encoding="utf-8")))
        for text in (
            "现在 {size} · 游戏打开时自动调成 {saved}",
            "已按上次的选择调成 {size}",
            "没能按上次的选择调整：{error}",
        ):
            self.assertIn(text, keys)
            for lang in ("en", "ja", "ko"):
                table = json.loads((folder / f"ui_{lang}.json").read_text(encoding="utf-8"))
                self.assertIn(text, table, lang)



class CoversMonitorTest(unittest.TestCase):
    """manual_resolution.covers_monitor: the game's own 全屏 told from a window."""

    MONITOR = (0, 0, 3840, 2160)

    def backend(self, rect, style=0):
        return SimpleNamespace(
            is_window=lambda _hwnd: True,
            get_style=lambda _hwnd: style,
            get_window_rect=lambda _hwnd: rect,
            get_monitor_bounds=lambda _hwnd: self.MONITOR,
        )

    def test_fullscreen_window(self):
        from src.ui.manual_resolution import covers_monitor

        self.assertTrue(covers_monitor(7, self.backend(self.MONITOR)))

    def test_windows_that_are_not_fullscreen(self):
        import win32con

        from src.ui.manual_resolution import covers_monitor

        self.assertFalse(covers_monitor(7, self.backend((100, 100, 2660, 1540))))
        # A framed window as large as the screen is a window the player sized.
        self.assertFalse(covers_monitor(7, self.backend(self.MONITOR, win32con.WS_CAPTION)))
        self.assertFalse(covers_monitor(0, self.backend(self.MONITOR)))
        self.assertFalse(covers_monitor(7, self.backend(())))

    def test_cannot_tell_is_not_fullscreen(self):
        from src.ui.manual_resolution import covers_monitor

        broken = self.backend(self.MONITOR)
        broken.get_window_rect = mock.Mock(side_effect=OSError("gone"))
        self.assertFalse(covers_monitor(7, broken))


if __name__ == "__main__":
    unittest.main()
