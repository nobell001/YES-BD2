"""设置 → 游戏版本 (Leo 2026-12-03 「大尺度版本 原版本 兩個版本都要能運行」
「讓用戶選擇」): with 原版 (10000001) and 独立客户端 (10000002) both installed under
the Starter, the player picks which one the tool opens."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.game_path import GameInstall, chosen_game_id
from src.ui.shell import settings
from src.ui.shell.widgets import OptionSwitch

TWO = [
    GameInstall("10000001", r"C:\Neowiz\Browndust2\Browndust2_10000001", "棕色塵埃2 (GPG)"),
    GameInstall("10000002", r"C:\Neowiz\Browndust2\BrownDust2_10000002", "棕色塵埃2"),
]


class GameVersionSettingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_shows_the_version_the_tool_will_open(self):
        with mock.patch("src.game_path.get_launch_game_id", return_value="10000002"):
            self.assertEqual("10000002", settings.game_version(TWO))
        # An id outside the installed ones (env override, 国服 id): the first one.
        with mock.patch("src.game_path.get_launch_game_id", return_value="10000009"):
            self.assertEqual("10000001", settings.game_version(TWO))
        self.assertEqual("", settings.game_version([]))

    def test_picking_saves_the_choice_for_the_next_start(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "configs" / "game_version.json"
            with mock.patch("src.game_path.GAME_VERSION_FILE", target):
                settings.set_game_version("10000002")
                self.assertEqual("10000002", chosen_game_id(target))
                settings.set_game_version("10000001")
                self.assertEqual("10000001", chosen_game_id(target))

    def test_switch_says_the_version_and_flips(self):
        switch = OptionSwitch(
            "10000001",
            "10000002",
            "10000001",
            labels={install.game_id: install.label for install in TWO},
        )
        seen = []
        switch.changed.connect(seen.append)
        self.assertEqual("原版", switch.text())
        switch.click()
        self.assertEqual(["10000002"], seen)
        self.assertEqual("独立客户端", switch.text())

    def test_row_always_there_and_says_the_version(self):
        from src.ui.shell.settings import SettingsPage

        for installs, chosen, text in (([], "", "选择"), (TWO[:1], "", "原版"), (TWO, "10000002", "独立客户端")):
            with self.subTest(count=len(installs)):
                with (
                    mock.patch.object(settings, "game_versions", return_value=installs),
                    mock.patch("src.game_path.chosen_game_id", return_value=chosen),
                    mock.patch("src.game_path.get_launch_game_id", return_value="10000001"),
                ):
                    page = SettingsPage(None)
                    self.assertIn(text, page.version_button.text())
                page.deleteLater()

if __name__ == "__main__":
    unittest.main()
