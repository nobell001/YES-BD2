"""After an update: the bell's orange dot (Leo 2026-12-22 「每次更新完的做一個
提醒的標示 點掉的話通知消失」「用個鈴鐺圖標做個小橘點就好了」)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.ui.shell import update_marks, update_notes
from src.ui.shell.sidebar import Sidebar

NOTES = {
    "v0.5.68": ["推剧情页换成新版面"],
    "v0.5.69": ["跑商：价目表打不开时会自己重试", "每周偷窃路上撞到怪会自己逃跑", "修正一些小问题"],
    "v0.5.70": ["自动钓鱼可以选「钓几小时」"],
}


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "configs" / "update_marks.json"
        notes = Path(folder.name) / "update_notes.json"
        versions = [{"version": key, "notes": lines} for key, lines in NOTES.items()]
        notes.write_text(json.dumps({"versions": versions}), encoding="utf-8")
        patch = mock.patch.object(update_notes, "NOTES_FILE", notes)
        patch.start()
        self.addCleanup(patch.stop)

    def marks(self, *start):
        marks = update_marks.UpdateMarks(self.path)
        if start:
            marks.start(*start)
        return marks


class MarksTest(Files):
    def test_a_first_install_has_nothing_unread(self):
        marks = self.marks("v0.5.69")
        self.assertFalse(marks.unread)
        self.assertEqual(("v0.5.69", NOTES["v0.5.69"]), marks.notes())

    def test_an_update_stays_unread_until_it_was_looked_at(self):
        self.marks("v0.5.68")
        self.assertTrue(self.marks("v0.5.69").unread)
        marks = self.marks("v0.5.69")
        self.assertTrue(marks.unread)
        marks.read()
        marks = self.marks("v0.5.69")
        self.assertFalse(marks.unread)
        # The bell still shows what that update brought.
        self.assertEqual(("v0.5.68 → v0.5.69", NOTES["v0.5.69"]), marks.notes())

    def test_the_first_update_to_a_tool_with_marks_goes_by_the_launcher(self):
        marks = self.marks("v0.5.69", "v0.5.67")
        self.assertTrue(marks.unread)
        self.assertEqual(
            ("v0.5.67 → v0.5.69", NOTES["v0.5.69"] + NOTES["v0.5.68"]), marks.notes()
        )

    def test_a_second_update_adds_to_one_nobody_looked_at(self):
        self.marks("v0.5.68")
        self.marks("v0.5.69")
        self.assertEqual("v0.5.68", self.marks("v0.5.70").since)

    def test_a_second_update_counts_from_the_one_looked_at(self):
        self.marks("v0.5.68")
        self.marks("v0.5.69").read()
        marks = self.marks("v0.5.70")
        self.assertTrue(marks.unread)
        self.assertEqual("v0.5.69", marks.since)

    def test_an_older_version_picked_on_purpose_is_no_news(self):
        self.marks("v0.5.68")
        self.marks("v0.5.69")
        marks = self.marks("v0.5.68")
        self.assertFalse(marks.unread)
        self.assertIsNone(marks.since)
        self.assertEqual("v0.5.68", self.marks().version)

    def test_a_version_the_notes_file_does_not_know_uses_the_launchers(self):
        self.marks("v0.5.99", "v0.5.70", ["塔洛斯更新了一期"])
        self.assertEqual(["塔洛斯更新了一期"], self.marks("v0.5.99").notes()[1])

    def test_a_source_checkout_and_a_broken_file_do_nothing(self):
        self.path.parent.mkdir()
        self.path.write_text("{", encoding="utf-8")
        marks = self.marks("release-tag-unset")
        self.assertFalse(marks.unread)
        self.assertEqual("", marks.version)


class SidebarTest(Files):
    def sidebar(self, marks):
        side = Sidebar()
        side.resize(216, 900)
        side.show_updates(marks)
        side.show()
        self.app.processEvents()
        self.addCleanup(side.close)
        return side

    def test_a_press_shows_the_notes_and_takes_the_dot_away(self):
        side = self.sidebar(self.marks("v0.5.69", "v0.5.67"))
        self.assertTrue(side.update_bell.unread())
        self.assertIn("v0.5.69", side.update_bell.toolTip())
        self.assertTrue(side.update_bell.ringing())
        with mock.patch("src.ui.shell.about_page.NotesDialog") as dialog:
            side.update_bell.click()
            side.update_bell.click()
        self.assertEqual(2, dialog.call_count)
        self.assertEqual("v0.5.67 → v0.5.69", dialog.call_args.args[0])
        self.assertEqual(NOTES["v0.5.69"] + NOTES["v0.5.68"], dialog.call_args.args[1])
        self.assertFalse(side.update_bell.unread())
        self.assertFalse(side.update_bell.ringing())
        self.assertAlmostEqual(0.0, side.update_bell.lean)
        self.assertFalse(self.marks().unread)

    def test_the_notes_pop_up_once_after_an_update(self):
        """Leo 2026-12-22 「更新內容改成每次更新完跳出好了」."""
        from src.ui.shell import new_setting_notice

        after = []
        shell = SimpleNamespace(sidebar=self.sidebar(self.marks("v0.5.69", "v0.5.68")))
        with mock.patch("src.ui.shell.about_page.NotesDialog") as dialog:
            show = new_setting_notice.show_update_notes
            self.assertTrue(show(shell, lambda: after.append(1)))
            self.assertEqual([], after)  # the next notice waits for the close
            dialog.return_value.finished.connect.call_args.args[0](0)
            self.assertEqual([1], after)
            self.assertFalse(show(shell, lambda: None))
        self.assertEqual(1, dialog.call_count)
        # The next open: nothing new either.
        self.assertFalse(self.sidebar(self.marks("v0.5.69")).show_update_notes())

    def test_no_notes_pop_up_in_the_clone_or_without_lines(self):
        from src.ui.shell import new_setting_notice
        from src.utils import clone_desktop

        shell = SimpleNamespace(sidebar=self.sidebar(self.marks("v0.5.69", "v0.5.68")))
        with mock.patch.object(clone_desktop, "in_clone", return_value=True):
            self.assertFalse(new_setting_notice.show_update_notes(shell, lambda: None))
        self.assertTrue(shell.sidebar.update_bell.unread())
        self.assertFalse(self.sidebar(self.marks("v0.5.99")).show_update_notes())

    def test_the_bell_swings_both_ways_and_comes_to_rest(self):
        bell = self.sidebar(self.marks("v0.5.69", "v0.5.67")).update_bell
        leans = []
        for step in range(101):
            bell._lean_to(step / 100)
            leans.append(bell.lean)
        self.assertGreater(max(leans), 12)
        self.assertLess(min(leans), -12)
        self.assertAlmostEqual(0.0, leans[-1])

    def test_no_dot_without_an_update(self):
        side = self.sidebar(self.marks("v0.5.69"))
        self.assertFalse(side.update_bell.unread())
        self.assertFalse(side.update_bell.ringing())


if __name__ == "__main__":
    unittest.main()
