"""推剧情 page: one press starts it, the chip of the step at work is lit."""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from src.ui.shell import story_page  # noqa: E402
from src.ui.shell.story_page import DOES, NOTES, StoryPage, lit_card  # noqa: E402


class StoryPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_each_step_lights_its_card(self):
        self.assertEqual(lit_card("跳过对话"), 0)
        self.assertEqual(lit_card("自动进行"), 1)
        self.assertEqual(lit_card("自动移动中"), 2)
        self.assertEqual(lit_card("按 F 互动"), 3)
        self.assertIsNone(lit_card("战斗中"))
        self.assertIsNone(lit_card("等你做完这一步"))

    def test_four_cards_each(self):
        self.assertEqual(len(DOES), 4)
        self.assertEqual(len(NOTES), 4)

    def test_running_lights_the_card_and_turns_the_switch_into_stop(self):
        task = mock.Mock(paused=False)
        page = StoryPage()
        with mock.patch.object(story_page.data, "task_by_class_name", return_value=task), \
                mock.patch.object(story_page.data, "busy", return_value=True), \
                mock.patch.object(story_page.data, "current_task", return_value=task), \
                mock.patch("src.tasks.BaseBD2Task.task_info_snapshot", return_value={"状态": "主线引导"}):
            page.refresh()
        self.assertEqual([chip._lit for chip in page.features], [False, False, True, False])
        self.assertIn("停止", page.switch.text())
        self.assertEqual("推剧情中", page.banner.title.full_text())
        self.assertIn("主线引导", page.now.full_text())

    def test_off_nothing_lit_and_the_switch_starts_it(self):
        page = StoryPage()
        with mock.patch.object(story_page.data, "task_by_class_name", return_value=mock.Mock()), \
                mock.patch.object(story_page.data, "busy", return_value=False):
            page.refresh()
        self.assertFalse(any(chip._lit for chip in page.features))
        self.assertIn("开始", page.switch.text())
        self.assertEqual(story_page.IDLE, page.banner.title.full_text())

    def test_one_press_starts_it(self):
        """Leo 2026-12-22 「開始要按兩下不直覺」: no window in between."""
        task = mock.Mock(paused=False)
        page = StoryPage()
        with mock.patch.object(story_page.data, "task_by_class_name", return_value=task), \
                mock.patch.object(story_page.data, "busy", return_value=False), \
                mock.patch.object(story_page.actions, "can_start", return_value=True), \
                mock.patch.object(story_page.start_place, "in_clone", return_value=False), \
                mock.patch.object(story_page.actions, "start") as start:
            page.refresh()
            page.switch.click()
        start.assert_called_once_with(task, page.window(), here=True)


class StoryPageWidthTest(unittest.TestCase):
    """2K live 2026-12-22: at the tool's smallest window (940 px) the page is
    716 px wide and its right 80 px were cut, the start button with them."""

    NARROW = 716

    @classmethod
    def setUpClass(cls):
        from src.ui.shell import theme

        cls.app = QApplication.instance() or QApplication([])
        before = cls.app.styleSheet()
        cls.app.setStyleSheet(theme.style_sheet())
        cls.addClassCleanup(cls.app.setStyleSheet, before)

    def _at(self, page, width):
        page.resize(width, 900)
        for _ in range(6):
            self.app.processEvents()

    def _cut_off(self, page):
        edge = page.viewport().width()
        return [
            widget
            for widget in page.view.findChildren(QWidget)
            if widget.isVisible() and widget.mapTo(page.view, QPoint(widget.width(), 0)).x() > edge
        ]

    def test_nothing_is_cut_off_and_wide_goes_back_side_by_side(self):
        page = StoryPage()
        self.addCleanup(page.deleteLater)
        page.show()
        for width in (1100, self.NARROW, 800, 1100, self.NARROW):
            self._at(page, width)
            with self.subTest(width=width):
                self.assertEqual([], self._cut_off(page))
                self.assertLessEqual(page.view.width(), width)
                beside = page.preset_card.mapTo(page.view, QPoint(0, 0)).x() > 300
                self.assertEqual(width == 1100, beside)

    def test_longer_words_stack_sooner_and_still_fit(self):
        """English / Japanese names are longer than the Chinese ones."""
        from src.ui.shell import widgets

        long = {"战斗前换回预设队伍": "Switch back to a preset team before each battle",
                "三个难度打完推下一张卡带": "After all three difficulties, go on to the next cartridge"}
        with mock.patch.object(widgets, "ui_text", side_effect=lambda text: long.get(text, text)):
            page = StoryPage()
            self.addCleanup(page.deleteLater)
            page.show()
            for width in (1100, 900, self.NARROW):
                self._at(page, width)
                with self.subTest(width=width):
                    self.assertEqual([], self._cut_off(page))


class StoryBarCardTest(unittest.TestCase):
    """Leo 2026-11-17 「過劇情功能的懸浮視窗可以隱藏嗎」: the page shows the
    capsule again, and 继续 here when paused (the capsule may be hidden)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import tempfile
        from pathlib import Path

        from src.utils import game_status_bar

        self.bar = game_status_bar
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(game_status_bar, "SETTINGS_FILE", Path(folder.name) / "bar.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_switch_follows_the_capsule_and_turns_it_back_on(self):
        page = StoryPage()
        self.assertTrue(page.bar_card.toggle.isChecked())
        self.bar.set_story_shown(False)  # the capsule's eye
        with mock.patch.object(story_page.data, "task_by_class_name", return_value=None):
            page.refresh()
        self.assertFalse(page.bar_card.toggle.isChecked())
        self.assertIn("F10", page.bar_card.note.full_text())
        page.bar_card.toggle.click()
        self.assertTrue(self.bar.story_shown())

    def test_paused_shows_continue(self):
        task = mock.Mock(paused=True)
        page = StoryPage()
        page.show()
        self.addCleanup(page.close)
        with mock.patch.object(story_page.data, "task_by_class_name", return_value=task), \
                mock.patch.object(story_page.data, "busy", return_value=True), \
                mock.patch.object(story_page.data, "current_task", return_value=task), \
                mock.patch("src.tasks.BaseBD2Task.task_info_snapshot", return_value={"状态": "已暂停"}):
            page.refresh()
            self.assertTrue(page.resume.isVisible())
            page.resume.click()
        task.unpause.assert_called_once()


if __name__ == "__main__":
    unittest.main()
