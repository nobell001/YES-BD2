import os
import sys
import tempfile
import types
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from src.game_path import (
    _existing_game_path,
    _registry_install_values,
    _windows_drive_roots,
    GameInstall,
    calculate_pc_exe_path,
    chosen_game_id,
    get_launch_game_id,
    installed_games,
    running_game_label,
    set_chosen_game_id,
    get_launcher_exe_names,
    resolve_game_exe_path,
    resolve_launcher_exe_path,
    seed_device_manager_game_path,
    seed_device_manager_launch_path,
)


class LaunchGameIdTest(unittest.TestCase):
    def setUp(self):
        # A dev PC's configs/game_version.json must not leak into these.
        patcher = patch("src.game_path.chosen_game_id", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_env_override_wins(self):
        self.assertEqual(
            get_launch_game_id({"OK_BD2_LAUNCH_GAME_ID": "10000009"}),
            "10000009",
        )

    def test_falls_back_to_default_without_registration(self):
        with patch("src.game_path._neowiz_registered_games", return_value=[]):
            self.assertEqual(get_launch_game_id(env={}), "10000001")

    def test_prefers_registration_with_existing_install_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "BrownDust2_10000002"
            install_dir.mkdir()
            registrations = [
                ("10000001", r"D:\missing\Browndust2_10000001", "BrownDust II.exe"),
                ("10000002", str(install_dir), "BrownDust II.exe"),
            ]
            with patch("src.game_path._neowiz_registered_games", return_value=registrations):
                self.assertEqual(get_launch_game_id(env={}), "10000002")

    def test_uses_registration_even_when_path_missing(self):
        registrations = [
            ("10000002", r"E:\gone\Browndust2_10000002", "BrownDust II.exe"),
        ]
        with patch("src.game_path._neowiz_registered_games", return_value=registrations):
            self.assertEqual(get_launch_game_id(env={}), "10000002")

    def test_resolve_game_exe_path_uses_registered_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "Browndust2_10000002"
            install_dir.mkdir()
            game_path = install_dir / "BrownDust II.exe"
            game_path.write_bytes(b"")
            registrations = [
                ("10000002", str(install_dir), "BrownDust II.exe"),
            ]

            with (
                patch("src.game_path.find_running_game_path", return_value=""),
                patch("src.game_path._registry_install_values", return_value=[]),
                patch("src.game_path._neowiz_registered_games", return_value=registrations),
            ):
                self.assertEqual(
                    resolve_game_exe_path(env={}),
                    str(game_path),
                )


class GameVersionChoiceTest(unittest.TestCase):
    """原版 (10000001, GPG) and 独立客户端 (10000002) under one Starter, 2026-12-03."""

    def _two_installs(self, temp_dir):
        original = Path(temp_dir) / "Browndust2_10000001"
        uncensored = Path(temp_dir) / "BrownDust2_10000002"
        original.mkdir()
        uncensored.mkdir()
        return [
            ("10000001", str(original), "BrownDust II.exe"),
            ("10000002", str(uncensored), "BrownDust II.exe"),
        ]

    def test_without_a_choice_the_original_opens_as_before(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            games = self._two_installs(temp_dir)
            with (
                patch("src.game_path._neowiz_registered_games", return_value=games),
                patch("src.game_path.chosen_game_id", return_value=""),
            ):
                self.assertEqual("10000001", get_launch_game_id(env={}))

    def test_the_picked_version_opens(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            games = self._two_installs(temp_dir)
            with (
                patch("src.game_path._neowiz_registered_games", return_value=games),
                patch("src.game_path.chosen_game_id", return_value="10000002"),
            ):
                self.assertEqual("10000002", get_launch_game_id(env={}))

    def test_a_picked_version_that_was_uninstalled_falls_back(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            games = self._two_installs(temp_dir)
            games[1] = ("10000002", str(Path(temp_dir) / "gone"), "BrownDust II.exe")
            with (
                patch("src.game_path._neowiz_registered_games", return_value=games),
                patch("src.game_path.chosen_game_id", return_value="10000002"),
            ):
                self.assertEqual("10000001", get_launch_game_id(env={}))

    def test_env_override_still_wins_over_the_choice(self):
        with patch("src.game_path.chosen_game_id", return_value="10000002"):
            self.assertEqual(
                "10000009", get_launch_game_id({"OK_BD2_LAUNCH_GAME_ID": "10000009"})
            )

    def test_installed_games_lists_present_folders_with_names(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            games = self._two_installs(temp_dir)
            games.append(("10000003", str(Path(temp_dir) / "gone"), "BrownDust II.exe"))
            with (
                patch("src.game_path._neowiz_registered_games", return_value=games),
                patch(
                    "src.game_path._neowiz_registered_titles",
                    return_value={"10000001": "棕色塵埃2 (GPG)", "10000002": "棕色塵埃2"},
                ),
            ):
                installs = installed_games()
        self.assertEqual(["10000001", "10000002"], [i.game_id for i in installs])
        self.assertEqual(["原版", "独立客户端"], [i.label for i in installs])

    def test_an_unknown_id_is_named_by_the_starter_title(self):
        self.assertEqual("某版本", GameInstall("10000009", "x", "某版本").label)
        self.assertEqual("10000009", GameInstall("10000009", "x").label)

    def test_the_choice_is_saved_and_read_back(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Path(temp_dir) / "configs" / "game_version.json"
            self.assertEqual("", chosen_game_id(settings))
            set_chosen_game_id("10000002", settings)
            self.assertEqual("10000002", chosen_game_id(settings))
            settings.write_text("not json", encoding="utf-8")
            self.assertEqual("", chosen_game_id(settings))

    def test_the_new_install_folder_is_a_default_candidate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_path = Path(temp_dir) / "BrownDust2_10000002" / "BrownDust II.exe"
            game_path.parent.mkdir()
            game_path.write_bytes(b"")
            with (
                patch("src.game_path.find_running_game_path", return_value=""),
                patch("src.game_path._registry_install_values", return_value=[]),
                patch("src.game_path._neowiz_registered_games", return_value=[]),
            ):
                self.assertEqual(str(game_path), resolve_game_exe_path(temp_dir, env={}))


class RunningVersionTest(unittest.TestCase):
    def test_the_running_copy_is_named_by_its_folder(self):
        installs = [
            GameInstall("10000001", r"C:\Neowiz\Browndust2\Browndust2_10000001"),
            GameInstall("10000002", r"C:\Neowiz\Browndust2\BrownDust2_10000002"),
        ]
        cases = (
            (r"C:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II.exe", "独立客户端"),
            (r"C:\Neowiz\Browndust2\Browndust2_10000001\BrownDust II.exe", "原版"),
            (r"D:\elsewhere\BrownDust II.exe", ""),
            ("", ""),
        )
        for running, label in cases:
            with (
                self.subTest(running=running),
                patch("src.game_path.installed_games", return_value=installs),
                patch("src.game_path.find_running_game_path", return_value=running),
                patch("src.game_path.Path", PureWindowsPath),
            ):
                self.assertEqual(label, running_game_label())

    def test_setup_check_notes_the_version_only_with_two_copies(self):
        from types import SimpleNamespace

        from src.tasks import setup_check

        for count, expected in ((1, {}), (2, {"游戏版本": "独立客户端"})):
            infos = {}
            task = SimpleNamespace(info_set=infos.__setitem__)
            with (
                self.subTest(count=count),
                patch("src.game_path.installed_games", return_value=[object()] * count),
                patch("src.game_path.running_game_label", return_value="独立客户端"),
            ):
                setup_check._note_game_version(task)
            self.assertEqual(expected, infos)


class GamePathTest(unittest.TestCase):
    def test_resolve_game_exe_path_uses_existing_env_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_path = Path(temp_dir) / "BrownDust II.exe"
            game_path.write_bytes(b"")

            with patch.dict(os.environ, {"OK_BD2_GAME_PATH": str(game_path)}):
                self.assertEqual(resolve_game_exe_path(), str(game_path))

    def test_resolve_game_exe_path_uses_running_path_before_default_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_path = Path(temp_dir) / "BrownDust II.exe"
            game_path.write_bytes(b"")

            with patch("src.game_path.find_running_game_path", return_value=""):
                self.assertEqual(
                    resolve_game_exe_path(running_path=game_path, env={}),
                    str(game_path),
                )

    def test_seed_device_manager_game_path_sets_pc_full_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            game_path = Path(temp_dir) / "BrownDust II.exe"
            game_path.write_bytes(b"")

            class DeviceManager:
                config = {"pc_full_path": ""}

            with patch.dict(os.environ, {"OK_BD2_GAME_PATH": str(game_path)}):
                self.assertEqual(seed_device_manager_game_path(DeviceManager), str(game_path))

            self.assertEqual(DeviceManager.config["pc_full_path"], str(game_path))

    def test_resolve_launcher_exe_path_uses_existing_env_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            launcher_path = Path(temp_dir) / "Browndust2Starter.exe"
            launcher_path.write_bytes(b"")

            env = {"OK_BD2_LAUNCHER_PATH": str(launcher_path)}
            self.assertEqual(resolve_launcher_exe_path(env=env), str(launcher_path))

    def test_resolve_launcher_exe_path_prefers_running_starter(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            launcher_path = Path(temp_dir) / "Browndust2Starter.exe"
            launcher_path.write_bytes(b"")

            with patch(
                "src.game_path.find_running_launcher_path",
                return_value=str(launcher_path),
            ):
                self.assertEqual(resolve_launcher_exe_path(env={}), str(launcher_path))

    def test_launcher_exe_names_accept_comma_separated_overrides(self):
        self.assertEqual(
            ["PrimaryStarter.exe", "FallbackStarter.exe"],
            get_launcher_exe_names(
                {
                    "OK_BD2_LAUNCHER_EXE": (
                        " PrimaryStarter.exe, FallbackStarter.exe "
                    )
                }
            ),
        )

    def test_resolve_launcher_exe_path_uses_programdata_layout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            launcher_path = (
                Path(temp_dir)
                / "Neowiz"
                / "Browndust2Starter"
                / "Browndust2Starter.exe"
            )
            launcher_path.parent.mkdir(parents=True)
            launcher_path.write_bytes(b"")

            with (
                patch("src.game_path.find_running_launcher_path", return_value=""),
                patch("src.game_path._registry_install_values", return_value=[]),
            ):
                self.assertEqual(
                    resolve_launcher_exe_path(env={"PROGRAMDATA": temp_dir}),
                    str(launcher_path),
                )

    def test_resolve_launcher_exe_path_uses_registry_install_location(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            launcher_path = Path(temp_dir) / "Browndust2Starter.exe"
            launcher_path.write_bytes(b"")

            with (
                patch("src.game_path.find_running_launcher_path", return_value=""),
                patch(
                    "src.game_path._registry_install_values",
                    return_value=[str(launcher_path.parent)],
                ),
            ):
                self.assertEqual(
                    resolve_launcher_exe_path(env={"PROGRAMDATA": temp_dir + "-missing"}),
                    str(launcher_path),
                )

    def test_calculate_pc_exe_path_does_not_fall_back_to_game_executable(self):
        game_path = Path("D:/Games/BrownDust II.exe")
        with patch("src.game_path.resolve_launcher_exe_path", return_value=""):
            self.assertEqual(calculate_pc_exe_path(game_path), "")

    def test_registry_install_values_skips_keys_with_embedded_null(self):
        # 注册表键名是计长字符串，可能内嵌 \x00；winreg.OpenKey 对此类名称
        # 抛 ValueError，枚举必须跳过坏键继续读取其余卸载项。
        subkey_names = ["bad\x00key", "BrownDust2"]
        install_dir = r"D:\Games\Browndust2"

        class FakeKey:
            def __init__(self, values=None):
                self._values = values or {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def open_key(root, name, *args):
            if "\x00" in name:
                raise ValueError("embedded null character")
            if name.endswith("Uninstall"):
                return FakeKey()
            return FakeKey(
                {"DisplayName": "Brown Dust II", "InstallLocation": install_dir}
            )

        def query_value_ex(key, name):
            try:
                return key._values[name], 1
            except KeyError:
                raise OSError(name) from None

        fake_winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=object(),
            HKEY_LOCAL_MACHINE=object(),
            KEY_READ=0,
            KEY_WOW64_64KEY=0x100,
            KEY_WOW64_32KEY=0x200,
            OpenKey=open_key,
            QueryInfoKey=lambda key: (len(subkey_names),),
            EnumKey=lambda key, index: subkey_names[index],
            QueryValueEx=query_value_ex,
        )

        # the fake registry stands in for Windows, so run the Windows path
        # on any machine
        with (
            patch.dict(sys.modules, {"winreg": fake_winreg}),
            patch("src.game_path.os.name", "nt"),
        ):
            values = _registry_install_values()

        self.assertIn(install_dir, values)

    def test_seed_device_manager_launch_path_sets_pc_full_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            launcher_path = Path(temp_dir) / "Browndust2Starter.exe"
            launcher_path.write_bytes(b"")

            class DeviceManager:
                config = {"pc_full_path": ""}

            env = {"OK_BD2_LAUNCHER_PATH": str(launcher_path)}
            self.assertEqual(
                seed_device_manager_launch_path(DeviceManager, env=env),
                str(launcher_path),
            )
            self.assertEqual(DeviceManager.config["pc_full_path"], str(launcher_path))


class BrokenDriveTest(unittest.TestCase):
    """A player's start failed with 「[WinError 87] 参数错误。: 'F:\\'」
    (2026-10-17): Path.exists() lets that error through."""

    @staticmethod
    def _invalid_parameter(path):
        error = OSError(22, "参数错误。", str(path))
        error.winerror = 87
        return error

    def test_a_drive_that_errors_is_skipped(self):
        def exists(path):
            if str(path).upper().startswith("F:"):
                raise self._invalid_parameter(path)
            return str(path).upper().startswith(("C:", "D:"))

        with (
            patch("src.game_path.os.name", "nt"),
            patch("src.game_path.Path.exists", exists),
        ):
            roots = [str(root)[:1] for root in _windows_drive_roots()]

        self.assertEqual(["C", "D"], roots)

    def test_a_candidate_that_errors_is_skipped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            good = Path(temp_dir) / "BrownDust II.exe"
            good.write_bytes(b"")
            real_is_file = Path.is_file

            def is_file(path):
                if "broken" in str(path):
                    raise self._invalid_parameter(path)
                return real_is_file(path)

            with patch("src.game_path.Path.is_file", is_file):
                found = _existing_game_path(
                    [Path(temp_dir) / "broken" / "BrownDust II.exe", good],
                    ["BrownDust II.exe"],
                )

        self.assertEqual(str(good), found)


if __name__ == "__main__":
    unittest.main()
