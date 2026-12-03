"""选游戏版本 card (Leo 2026-12-03): 原版 left, 独立客户端 right, each copy's folder
found by itself or picked by the player, 「點我下載安裝檔」 on the 独立客户端 side,
shown once while no version was picked."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src import game_path
from src.game_path import VersionChoice
from src.ui.shell import game_version_picker as picker


def make_game(root: Path, name: str) -> str:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / game_path.DEFAULT_GAME_EXE).write_bytes(b"")
    return str(folder)


class PickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.file = self.root / "configs" / "game_version.json"
        patcher = mock.patch("src.game_path.GAME_VERSION_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.temp.cleanup)

    def choices(self, first="", second=""):
        return [
            VersionChoice("10000001", first, "found" if first else ""),
            VersionChoice("10000002", second, "found" if second else ""),
        ]

    def test_original_left_liberated_right_with_download(self):
        dialog = picker.GameVersionPicker(None, self.choices("A", "B"))
        self.assertEqual([card.game_id for card in dialog.cards], ["10000001", "10000002"])
        self.assertIsNone(dialog.cards[0].download_button)
        self.assertIsNotNone(dialog.cards[1].download_button)
        self.assertIn("下载安装", dialog.cards[1].download_button.text().replace("載", "载").replace("裝", "装"))
        # Leo 12-03: the bundled installer, not the website.
        self.assertTrue(game_path.LIBERATED_INSTALLER.is_file())
        with mock.patch("src.ui.shell.game_version_picker.QDesktopServices.openUrl", return_value=True) as open_url:
            dialog.cards[1].download_button.click()
        self.assertEqual(1, open_url.call_count)
        self.assertEqual(open_url.call_args[0][0].toLocalFile().replace("\\", "/"), str(game_path.LIBERATED_INSTALLER).replace("\\", "/"))
        # Windows would not open it: the official site instead.
        with mock.patch("src.ui.shell.game_version_picker.QDesktopServices.openUrl", side_effect=[False, True]) as open_url:
            dialog.cards[1].download_button.click()
        self.assertEqual(open_url.call_args[0][0].toString(), game_path.LIBERATED_DOWNLOAD_URL)

    def test_found_copy_preselected_and_saved(self):
        dialog = picker.GameVersionPicker(None, self.choices("", r"C:\\x\\BrownDust2_10000002"))
        self.assertEqual(dialog.picked, "10000002")
        self.assertTrue(dialog.ok_button.isEnabled())
        dialog.save()
        self.assertEqual(game_path.chosen_game_id(self.file), "10000002")

    def test_side_without_a_game_cannot_be_confirmed(self):
        dialog = picker.GameVersionPicker(None, self.choices("A", ""))
        dialog.pick("10000002")
        self.assertFalse(dialog.ok_button.isEnabled())
        dialog.save()
        self.assertEqual(game_path.chosen_game_id(self.file), "")

    def test_picked_folder_is_checked_and_remembered(self):
        dialog = picker.GameVersionPicker(None, self.choices("", ""))
        card = dialog.cards[1]
        self.assertFalse(card.use_folder(str(self.root)))  # no BrownDust II.exe there
        folder = make_game(self.root, "Games/BD2 liberated")
        self.assertTrue(card.use_folder(folder))
        dialog.pick("10000002")
        self.assertTrue(dialog.ok_button.isEnabled())
        dialog.save()
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(saved["game_id"], "10000002")
        self.assertEqual(saved["paths"], {"10000002": folder})

    def test_exe_picked_instead_of_folder(self):
        folder = make_game(self.root, "BD2")
        self.assertEqual(game_path.game_folder(Path(folder) / game_path.DEFAULT_GAME_EXE), folder)
        self.assertEqual(game_path.game_folder(""), "")

    def test_asked_once_until_picked(self):
        self.assertTrue(picker.needs_asking())
        game_path.set_chosen_game_id("10000001")
        self.assertFalse(picker.needs_asking())


class ShownBeforeTheWalkThroughsTest(unittest.TestCase):
    def test_card_first_then_the_walk_throughs(self):
        from src.ui.shell import new_setting_notice

        done = []
        with (
            mock.patch.object(picker, "needs_asking", return_value=True),
            mock.patch.object(picker, "ask", side_effect=lambda window, cb: cb(True) or object()) as ask,
        ):
            self.assertTrue(new_setting_notice.show_game_version_card(mock.Mock(), lambda: done.append(1)))
        ask.assert_called_once()
        self.assertEqual(done, [1])
        with mock.patch.object(picker, "needs_asking", return_value=False):
            self.assertFalse(new_setting_notice.show_game_version_card(mock.Mock(), lambda: None))


class GamePathChoicesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.file = self.root / "configs" / "game_version.json"
        self.addCleanup(self.temp.cleanup)

    def test_picked_folder_beats_starter_and_choice_keeps_paths(self):
        starter = make_game(self.root, "Neowiz/Browndust2_10000001")
        picked = make_game(self.root, "Elsewhere/BD2")
        game_path.set_game_path("10000002", picked, self.file)
        game_path.set_chosen_game_id("10000002", self.file)
        with mock.patch(
            "src.game_path._neowiz_registered_games",
            return_value=[("10000001", starter, "BrownDust II.exe")],
        ):
            choices = game_path.version_choices(self.file)
        self.assertEqual([(c.game_id, c.path, c.source) for c in choices], [
            ("10000001", starter, "found"),
            ("10000002", picked, "picked"),
        ])
        self.assertEqual(game_path.saved_game_paths(self.file), {"10000002": picked})

    def test_launch_id_follows_a_picked_folder_the_starter_does_not_list(self):
        picked = make_game(self.root, "Elsewhere/BD2")
        with (
            mock.patch("src.game_path.GAME_VERSION_FILE", self.file),
            mock.patch("src.game_path._neowiz_registered_games", return_value=[]),
        ):
            game_path.set_game_path("10000002", picked)
            game_path.set_chosen_game_id("10000002")
            self.assertEqual(game_path.get_launch_game_id({}), "10000002")
            self.assertEqual([g.game_id for g in game_path.installed_games()], ["10000002"])


if __name__ == "__main__":
    unittest.main()
