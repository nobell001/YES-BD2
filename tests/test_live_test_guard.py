"""tools/live_test_guard.py: a live test leaves the game's and the tool's settings
as they were (Leo 2026-12-05 「測試絕不改你的電腦設定」: the #719 live test set
"Screenmanager Fullscreen mode" 1 → 3 and never put it back, and the 桌面分身
game drew one flat colour).  A fake registry and temp folders only."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import live_test_guard as lg  # noqa: E402

import src  # noqa: E402,F401  (switches on src/compat/real_pc_guard)

MODE = "Screenmanager Fullscreen mode_h3630240806"
WIDTH = "Screenmanager Resolution Width_h182942802"
SCREEN = "PCFullScreenMode_h1234"
LOGIN = "LoginToken_h99"


class FakeRegistry:
    """HKCU as {key path: {name: (type, data)}}."""

    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_DWORD = 4
    REG_BINARY = 3

    def __init__(self, keys):
        self.keys = keys

    class _Key:
        def __init__(self, path):
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def OpenKey(self, root, path, reserved=0, access=0):
        if path not in self.keys:
            raise FileNotFoundError(path)
        return self._Key(path)

    def EnumValue(self, key, index):
        items = list(self.keys[key.path].items())
        if index >= len(items):
            raise OSError("no more")
        name, (kind, data) = items[index]
        return name, data, kind

    def EnumKey(self, key, index):
        subs = [p[len(key.path) + 1 :] for p in self.keys if p.startswith(key.path + "\\")]
        subs = [s for s in subs if "\\" not in s]
        if index >= len(subs):
            raise OSError("no more")
        return subs[index]

    def CreateKeyEx(self, root, path, reserved, access):
        self.keys.setdefault(path, {})
        return self._Key(path)

    def SetValueEx(self, key, name, reserved, kind, data):
        self.keys[key.path][name] = (kind, data)

    def DeleteValue(self, key, name):
        if name not in self.keys[key.path]:
            raise FileNotFoundError(name)
        del self.keys[key.path][name]


class LiveTestGuardTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.tmp = Path(self.folder.name)
        patch = mock.patch.object(lg, "BACKUP_DIR", self.tmp / "backups")
        patch.start()
        self.addCleanup(patch.stop)
        self.reg = FakeRegistry(
            {
                lg.GAME_KEY: {
                    MODE: (4, 1),
                    WIDTH: (4, 3840),
                    SCREEN: (4, 1),
                    LOGIN: (3, b"old-token"),
                },
                lg.GAME_KEY + "\\Sub": {"Language_h5": (3, b"zh-Hant")},
            }
        )
        self.configs = self.tmp / "configs"
        self.configs.mkdir()
        (self.configs / "ui_config.json").write_text('{"Language": "zh_TW"}', encoding="utf-8")
        (self.configs / "DailyBatchTask.json").write_text('{"close_game": false}', encoding="utf-8")
        self.folders = {"checkout": self.configs}

    def _backup(self):
        with mock.patch.object(lg, "game_running", return_value=True):
            return lg.backup("719", folders=self.folders, winreg=self.reg)

    def _live(self, name, sub=""):
        return self.reg.keys[lg.GAME_KEY + sub][name][1]

    def test_the_719_change_is_put_back(self):
        target = self._backup()
        # The test sets windowed mode, the game refreshes its login.
        self.reg.keys[lg.GAME_KEY][MODE] = (4, 3)
        self.reg.keys[lg.GAME_KEY][LOGIN] = (3, b"new-token")
        result = lg.restore(target, winreg=self.reg, game_open=False)
        self.assertEqual([MODE], result["registry"])
        self.assertEqual(1, self._live(MODE))
        # Not a setting: listed, left as the game wrote it (an old login could sign Leo out).
        self.assertEqual([LOGIN], result["registry_left"])
        self.assertEqual(b"new-token", self._live(LOGIN))

    def test_all_puts_back_every_value(self):
        target = self._backup()
        self.reg.keys[lg.GAME_KEY][LOGIN] = (3, b"new-token")
        lg.restore(target, everything=True, winreg=self.reg, game_open=False)
        self.assertEqual(b"old-token", self._live(LOGIN))

    def test_nothing_while_the_game_is_open(self):
        # Unity writes its settings when it closes: a value put back now is lost.
        target = self._backup()
        self.reg.keys[lg.GAME_KEY][MODE] = (4, 3)
        self.assertEqual({"game_open": True}, lg.restore(target, winreg=self.reg, game_open=True))
        self.assertEqual(3, self._live(MODE))

    def test_subkeys_and_binary_values_survive_the_round_trip(self):
        target = self._backup()
        self.reg.keys[lg.GAME_KEY + "\\Sub"]["Language_h5"] = (3, b"zh-Hans")
        result = lg.restore(target, winreg=self.reg, game_open=False)
        self.assertEqual(["Sub\\Language_h5"], result["registry"])
        self.assertEqual(b"zh-Hant", self._live("Language_h5", "\\Sub"))
        saved = json.loads((target / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual([4, 1], saved[MODE])

    def test_check_names_what_differs(self):
        target = self._backup()
        self.reg.keys[lg.GAME_KEY][MODE] = (4, 3)
        (self.configs / "ui_config.json").write_text('{"Language": "zh_CN"}', encoding="utf-8")
        (self.configs / "new.json").write_text("{}", encoding="utf-8")
        report = lg.check(target, winreg=self.reg)
        self.assertEqual([MODE], report["registry"]["changed"])
        self.assertEqual(["ui_config.json"], report["configs:checkout"]["changed"])
        self.assertEqual(["new.json"], report["configs:checkout"]["added"])

    def test_tool_settings_come_back_and_files_the_test_added_go(self):
        target = self._backup()
        (self.configs / "ui_config.json").write_text('{"Language": "zh_CN"}', encoding="utf-8")
        (self.configs / "DailyBatchTask.json").unlink()
        (self.configs / "new.json").write_text("{}", encoding="utf-8")
        (self.configs / "sub").mkdir()
        (self.configs / "sub" / "x.json").write_text("{}", encoding="utf-8")
        result = lg.restore(target, winreg=self.reg, game_open=False)
        self.assertEqual(["ui_config.json", "DailyBatchTask.json"], result["configs"]["checkout"])
        self.assertIn("zh_TW", (self.configs / "ui_config.json").read_text(encoding="utf-8"))
        self.assertTrue((self.configs / "DailyBatchTask.json").exists())
        self.assertFalse((self.configs / "new.json").exists())
        self.assertFalse((self.configs / "sub" / "x.json").exists())
        self.assertEqual(["new.json", "sub/x.json"], result["configs_deleted"]["checkout"])
        self.assertTrue(lg._print_check(lg.check(target, winreg=self.reg)))

    def test_a_setting_the_game_added_during_the_test_is_deleted(self):
        # Codex 12-06: a setting first written during the test used to stay,
        # and check called the PC clean.
        target = self._backup()
        new_setting = "Screenmanager Window Position X_h77"
        self.reg.keys[lg.GAME_KEY][new_setting] = (4, 120)
        self.reg.keys[lg.GAME_KEY + "\\Sub"]["SoundVolume_h8"] = (4, 5)
        self.reg.keys[lg.GAME_KEY]["LastLoginTime_h3"] = (4, 99)
        self.assertFalse(lg._print_check(lg.check(target, winreg=self.reg)))
        result = lg.restore(target, winreg=self.reg, game_open=False)
        self.assertEqual(
            sorted([new_setting, "Sub\\SoundVolume_h8"]), sorted(result["registry_deleted"])
        )
        self.assertNotIn(new_setting, self.reg.keys[lg.GAME_KEY])
        self.assertNotIn("SoundVolume_h8", self.reg.keys[lg.GAME_KEY + "\\Sub"])
        # A new account / progress value stays (listed): deleting it could sign Leo out.
        self.assertEqual(99, self._live("LastLoginTime_h3"))
        self.assertEqual(["LastLoginTime_h3"], result["registry_left"])
        self.assertTrue(lg._print_check(lg.check(target, winreg=self.reg)))

    def test_all_also_deletes_every_value_the_game_added(self):
        target = self._backup()
        self.reg.keys[lg.GAME_KEY]["LastLoginTime_h3"] = (4, 99)
        result = lg.restore(target, everything=True, winreg=self.reg, game_open=False)
        self.assertEqual(["LastLoginTime_h3"], result["registry_deleted"])
        self.assertNotIn("LastLoginTime_h3", self.reg.keys[lg.GAME_KEY])
        self.assertEqual([], result["registry_left"])

    def test_no_game_registry_on_this_pc(self):
        empty = FakeRegistry({})
        with mock.patch.object(lg, "game_running", return_value=False):
            target = lg.backup("", folders=self.folders, winreg=empty)
        result = lg.restore(target, winreg=empty, game_open=False)
        self.assertEqual([], result["registry"])

    def test_which_values_are_settings(self):
        for name in (MODE, WIDTH, SCREEN, "Sub\\Language_h5", "BGMVolume_h1", "QualityLevel_h2"):
            with self.subTest(name=name):
                self.assertTrue(lg.is_setting(name))
        for name in (LOGIN, "LastLoginTime_h3", "TutorialStep_h4"):
            with self.subTest(name=name):
                self.assertFalse(lg.is_setting(name))

    def test_run_restores_even_when_the_command_fails(self):
        calls = []
        with (
            mock.patch.object(lg, "backup", return_value=self.tmp / "b") as backup,
            mock.patch.object(
                lg,
                "restore",
                side_effect=lambda *a, **k: calls.append("restore") or {"game_open": True},
            ),
            mock.patch.object(lg, "check", return_value={}),
            mock.patch.object(lg.subprocess, "call", side_effect=RuntimeError("boom")),
        ):
            with self.assertRaises(RuntimeError):
                lg.main(["run", "--name", "x", "--", "python", "-c", "pass"])
        backup.assert_called_once()
        self.assertEqual(["restore"], calls)

    def test_run_says_when_the_game_still_has_to_close(self):
        with (
            mock.patch.object(lg, "backup", return_value=self.tmp / "b"),
            mock.patch.object(lg, "restore", return_value={"game_open": True}),
            mock.patch.object(lg, "check", return_value={}),
            mock.patch.object(lg.subprocess, "call", return_value=0),
        ):
            self.assertEqual(lg.EXIT_GAME_OPEN, lg.main(["run", "--", "x"]))

    def test_a_game_in_the_clone_is_named_not_waited_for(self):
        # 2026-12-06 live test: --close-game waited 30 s and blamed a dialog
        # while the game ran in the 桌面分身, whose windows it cannot reach.
        with (
            mock.patch.object(lg, "game_running", return_value=True),
            mock.patch.object(lg, "game_sessions", return_value={40: 2}),
            mock.patch.object(lg, "_session_of", return_value=1),
        ):
            self.assertEqual(lg.IN_CLONE, lg.close_game(wait=0))
        self.assertIn("桌面分身", lg.CLOSE_MESSAGES[lg.IN_CLONE])

    def test_no_game_counts_as_closed(self):
        with mock.patch.object(lg, "game_running", return_value=False):
            self.assertEqual(lg.CLOSED, lg.close_game(wait=0))

    def test_keep_until_exit_puts_files_and_folders_back(self):
        single = self.tmp / "ui_config.json"
        single.write_text("before", encoding="utf-8")
        missing = self.tmp / "made-by-the-run"
        with mock.patch.object(lg.atexit, "register"):
            put_back = lg.keep_until_exit([self.configs, single, missing], name="t")
        (self.configs / "ui_config.json").write_text("changed", encoding="utf-8")
        (self.configs / "added.json").write_text("{}", encoding="utf-8")
        single.write_text("after", encoding="utf-8")
        missing.mkdir()
        put_back()
        self.assertIn("zh_TW", (self.configs / "ui_config.json").read_text(encoding="utf-8"))
        self.assertFalse((self.configs / "added.json").exists())
        self.assertEqual("before", single.read_text(encoding="utf-8"))
        self.assertFalse(missing.exists())
        put_back()  # once only: a second call (atexit after the helper) does nothing
        self.assertEqual("before", single.read_text(encoding="utf-8"))

    def test_after_exit_a_helper_puts_them_back_once_the_tool_ended(self):
        # render_shell leaves with os._exit while its app still uses configs/;
        # removing it then crashed the exit (0xC0000005, 2026-12-06 live test).
        single = self.tmp / "ui_config.json"
        single.write_text("before", encoding="utf-8")
        with (
            mock.patch.object(lg.atexit, "register"),
            mock.patch.object(lg, "_start_put_back_after") as start,
        ):
            lg.keep_until_exit([single], name="t", after_exit=True)
        saved, pid = start.call_args.args
        self.assertEqual(lg.os.getpid(), pid)
        single.write_text("after", encoding="utf-8")
        ended = lg.subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        self.assertEqual(0, lg.main(["put-back", str(saved), str(ended.pid)]))
        self.assertEqual("before", single.read_text(encoding="utf-8"))
        self.assertFalse(saved.exists())


if __name__ == "__main__":
    unittest.main()
