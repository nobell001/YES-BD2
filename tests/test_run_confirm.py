import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.ui.shell import data
from src.ui.shell.run_confirm import MODE_LEFT, MODE_TICKED, RunConfirm, default_mode, will_run
from tests.qt_alive import close_if_alive


def _child(key, included=True, weekly=False):
    return data.Child(key, None, key, key, "mail", "claim", included, weekly)


class RunConfirmTest(unittest.TestCase):
    """Leo 2026-10-09: 一键日常 / 桌面分身 first ask 跑勾选的 or 跑没跑完的,
    with every 日常 and 周常 as a tile to tick; unticked never runs."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.children = [
            _child("a"),
            _child("b"),
            _child("c", included=False),
            _child("w", weekly=True),
        ]
        self.done = {"a": True, "b": False, "c": False, "w": False}

    def make(self):
        dialog = RunConfirm(self.children, self.done, {"a": "08:40"})
        dialog.resize(1335, 1020)
        dialog.show()
        self.addCleanup(close_if_alive, dialog)
        QApplication.processEvents()
        return dialog

    def test_unfinished_skips_done_and_unticked(self):
        ticks = {"a": True, "b": True, "c": False, "w": True}
        self.assertEqual(will_run(ticks, self.done, MODE_LEFT), ["b", "w"])

    def test_ticked_runs_done_ones_again(self):
        ticks = {"a": True, "b": True, "c": False, "w": True}
        self.assertEqual(will_run(ticks, self.done, MODE_TICKED), ["a", "b", "w"])

    def test_opens_on_unfinished_while_something_is_left(self):
        self.assertEqual(default_mode(self.children, self.done), MODE_LEFT)
        all_done = dict.fromkeys(self.done, True)
        self.assertEqual(default_mode(self.children, all_done), MODE_TICKED)

    def test_lists_daily_and_weekly_tiles(self):
        dialog = self.make()
        self.assertEqual(set(dialog.tiles), {"a", "b", "c", "w"})

    def test_steal_sits_among_today_like_on_home(self):
        # Leo 2026-12-07: 偷窃 is a card right behind 每周跑图 among today's;
        # the window grouped it with the 周常 still (child.weekly).
        from src.tasks.DailyBatchTask import MAP_CHILD_KEY, STEAL_CHILD_KEY

        self.children = [
            _child("a"),
            _child(MAP_CHILD_KEY),
            _child(STEAL_CHILD_KEY, weekly=True),
            _child("w", weekly=True),
        ]
        self.done = dict.fromkeys((c.key for c in self.children), False)
        dialog = self.make()
        today = dialog.tiles["a"].parentWidget()
        self.assertIs(today, dialog.tiles[STEAL_CHILD_KEY].parentWidget())
        self.assertIsNot(today, dialog.tiles["w"].parentWidget())
        self.assertTrue(data.in_week_box(self.children[3]))
        self.assertFalse(data.in_week_box(self.children[2]))

    def test_done_tile_has_no_check_in_unfinished_mode(self):
        dialog = self.make()
        self.assertFalse(dialog.tiles["a"].check.isVisible())
        dialog.switch.set_value(MODE_TICKED)
        dialog._set_mode(MODE_TICKED)
        self.assertTrue(dialog.tiles["a"].check.isVisible())
        self.assertTrue(dialog.tiles["a"].check.isChecked())

    def test_clicking_a_tile_flips_its_check(self):
        dialog = self.make()
        tile = dialog.tiles["c"]
        QTest.mouseClick(tile, Qt.LeftButton, Qt.NoModifier, QPoint(20, tile.height() - 12))
        self.assertTrue(dialog.ticks["c"])
        self.assertEqual(dialog.run_keys(), ["b", "c", "w"])

    def test_start_shows_the_count_and_is_off_at_zero(self):
        dialog = self.make()
        self.assertIn("2", dialog.start.text())
        for key in ("b", "w"):
            dialog.tiles[key].check.setChecked(False)
        self.assertFalse(dialog.start.isEnabled())

    def test_select_all_ticks_every_open_tile(self):
        dialog = self.make()
        dialog.select_all.setChecked(True)
        self.assertEqual(dialog.run_keys(), ["b", "c", "w"])
        self.assertTrue(dialog.select_all.isChecked())
        dialog.select_all.setChecked(False)
        self.assertEqual(dialog.run_keys(), [])
        self.assertTrue(dialog.ticks["a"])  # a done tile in 跑没跑完的 keeps its tick

    def test_ticked_option_is_on_the_left(self):
        dialog = self.make()
        buttons = dialog.switch._buttons
        self.assertLess(buttons[MODE_TICKED].x(), buttons[MODE_LEFT].x())


class CloneGuideButtonTest(unittest.TestCase):
    """Leo 2026-10-14 「這裡要可以引導到教學」: 在桌面分身跑 links to its page."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self, clone, open_guide):
        dialog = RunConfirm([_child("a")], {"a": False}, {}, clone, None, open_guide)
        self.addCleanup(close_if_alive, dialog)
        return dialog

    def _guide_buttons(self, dialog):
        from src.ui.shell.widgets import Button

        return [b for b in dialog.findChildren(Button) if b.text() == "进不去？看教学"]

    def test_the_clone_window_opens_the_guide_and_closes(self):
        opened = []
        dialog = self._dialog(True, lambda: opened.append(True))
        buttons = self._guide_buttons(dialog)
        self.assertEqual(1, len(buttons))
        buttons[0].click()
        self.assertEqual([True], opened)
        self.assertEqual(dialog.result(), dialog.DialogCode.Rejected)

    def test_the_normal_window_has_no_guide_button(self):
        self.assertEqual([], self._guide_buttons(self._dialog(False, lambda: None)))


if __name__ == "__main__":
    unittest.main()
