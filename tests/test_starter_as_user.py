"""The official Starter opens as the desktop user, like the desktop icon.

A player (2026-12-16): YES-BD2 opened the game → the Starter's own
「棕色塵埃2Starter启动器运行失败。（WEB UI加载失败）」; the desktop icon opened it
fine.  The tool runs as Administrator and the icon does not; the exe and the
``browndust2:games/<id>?usn=0`` are the same.
"""

import sys
import types
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, Mock, patch

from src.compat import starter_as_user
from src.compat.starter_launch import wrap_starter_execute

STARTER = r"C:\ProgramData\Neowiz\Browndust2Starter\Browndust2Starter.exe"
URI = '"browndust2:games/10000001?usn=0"'


def uri():
    return patch("src.compat.starter_launch.get_launch_game_id", return_value="10000001")


class WrapperTest(unittest.TestCase):
    def test_starter_opens_as_desktop_user_on_the_players_desktop(self):
        original = Mock(return_value=True)
        opener = Mock(wanted=Mock(return_value=True), open_as_desktop_user=Mock(return_value=True))
        with uri():
            self.assertTrue(wrap_starter_execute(original, as_user=opener)(STARTER))
        opener.open_as_desktop_user.assert_called_once_with(
            STARTER, URI, r"C:\ProgramData\Neowiz\Browndust2Starter"
        )
        original.assert_not_called()

    def test_quoted_path_is_cleaned(self):
        opener = Mock(wanted=Mock(return_value=True), open_as_desktop_user=Mock(return_value=True))
        with uri():
            wrap_starter_execute(Mock(), as_user=opener)(f'"{STARTER}"')
        self.assertEqual(STARTER, opener.open_as_desktop_user.call_args[0][0])

    def test_refused_as_user_open_falls_back_to_the_old_start(self):
        original = Mock(return_value=True)
        opener = Mock(wanted=Mock(return_value=True), open_as_desktop_user=Mock(return_value=False))
        with uri():
            self.assertTrue(wrap_starter_execute(original, as_user=opener)(STARTER, start_method="start"))
        original.assert_called_once_with(STARTER, arguments=URI, start_method="start")

    def test_not_admin_keeps_the_old_start(self):
        original = Mock(return_value=True)
        opener = Mock(wanted=Mock(return_value=False))
        with uri():
            wrap_starter_execute(original, as_user=opener)(STARTER)
        opener.open_as_desktop_user.assert_not_called()
        original.assert_called_once()

    def test_other_programs_are_never_opened_as_user(self):
        original = Mock(return_value=True)
        opener = Mock(wanted=Mock(return_value=True))
        wrap_starter_execute(original, as_user=opener)(r"D:\Games\Other.exe", "--x")
        opener.open_as_desktop_user.assert_not_called()
        original.assert_called_once_with(r"D:\Games\Other.exe", arguments="--x", start_method="start")


class WantedTest(unittest.TestCase):
    def test_admin_tool(self):
        # Own desktop and 桌面分身 alike (the same player failed in both).
        self.assertTrue(starter_as_user.wanted(is_admin=lambda: True, environ={}))

    def test_not_when_tool_is_not_admin(self):
        self.assertFalse(starter_as_user.wanted(is_admin=lambda: False, environ={}))

    def test_switch_back_to_old_start(self):
        environ = {starter_as_user.ENV_STARTER_ELEVATED: "1"}
        self.assertFalse(starter_as_user.wanted(is_admin=lambda: True, environ=environ))
        environ = {starter_as_user.ENV_STARTER_ELEVATED: "0"}
        self.assertTrue(starter_as_user.wanted(is_admin=lambda: True, environ=environ))

    def test_a_failing_check_keeps_the_old_start(self):
        def boom():
            raise OSError("no")

        self.assertFalse(starter_as_user.wanted(is_admin=boom, environ={}))


class OpenTest(unittest.TestCase):
    def setUp(self):
        no_update = patch.object(starter_as_user, "update_pending", return_value="")
        no_update.start()
        self.addCleanup(no_update.stop)

    def test_command_line_quotes_path(self):
        self.assertEqual(f'"{STARTER}" {URI}', starter_as_user.command_line(f'"{STARTER}"', URI))
        self.assertEqual(f'"{STARTER}"', starter_as_user.command_line(STARTER, None))

    def test_open_reports_started(self):
        with patch.object(starter_as_user, "_create_with_shell_token", return_value="") as create:
            self.assertTrue(starter_as_user.open_as_desktop_user(STARTER, URI))
        create.assert_called_once_with(
            STARTER, f'"{STARTER}" {URI}', r"C:\ProgramData\Neowiz\Browndust2Starter"
        )

    def test_open_refused_says_why_and_returns_false(self):
        with patch.object(starter_as_user, "_create_with_shell_token", return_value="Windows 没有启动它，错误 1058"):
            with self.assertLogs(level="WARNING") as logs:
                self.assertFalse(starter_as_user.open_as_desktop_user(STARTER, URI))
        self.assertIn("错误 1058", "\n".join(logs.output))

    def test_open_error_returns_false(self):
        with patch.object(starter_as_user, "_create_with_shell_token", side_effect=AttributeError("x")):
            self.assertFalse(starter_as_user.open_as_desktop_user(STARTER, URI))



class UpdateDayTest(unittest.TestCase):
    """4K 桌面分身 2026-12-18: the Starter had an update, was opened as the
    desktop user, asked for UAC (nobody there), gave up after ~2 minutes with
    「棕色塵埃2Starter更新失敗，將開始重新安裝」.  On such a start it is opened at
    the tool's own level, as before 2026-12-16, and updates itself."""

    def pending(self, registered, own="1.13.2.1046", newest="1.13.2.1046"):
        server = Mock(return_value=newest)
        why = starter_as_user.update_pending(
            STARTER,
            file_version=lambda _path: own,
            registry_version=lambda: registered,
            server_version=server,
        )
        return why, server

    def test_newer_starter_on_the_server(self):
        why, _ = self.pending("1.13.2.1046", newest="1.13.3.1050")
        self.assertIn("1.13.3.1050", why)

    def test_registry_and_exe_disagree(self):
        why, server = self.pending("1.13.3.1050", own="1.13.2.1046")
        self.assertIn("1.13.2.1046", why)
        server.assert_not_called()  # no network when the local check decides

    def test_no_version_in_registry(self):
        # The Starter itself then wants an update too (first start in a new
        # Windows account, e.g. the clone's).
        self.assertTrue(self.pending("")[0])

    def test_everything_current(self):
        self.assertEqual("", self.pending("1.13.2.1046")[0])
        self.assertEqual("", self.pending(" 1.13.2.1046 ", own="1.13.2.1046 ")[0])

    def test_unknown_parts_do_not_decide(self):
        self.assertEqual("", self.pending(None)[0])  # registry unreadable
        self.assertEqual("", self.pending("1.13.2.1046", own="", newest="")[0])

    def test_update_day_falls_back_to_the_tools_own_level(self):
        original = Mock(return_value=True)
        with uri(), patch.object(starter_as_user, "wanted", return_value=True), patch.object(
            starter_as_user, "update_pending", return_value="本机是 1.13.2.1046，官方最新是 1.13.3.1050"
        ), patch.object(starter_as_user, "_create_with_shell_token") as create:
            with self.assertLogs(level="INFO") as logs:
                self.assertTrue(wrap_starter_execute(original)(STARTER, start_method="start"))
        create.assert_not_called()
        original.assert_called_once_with(STARTER, arguments=URI, start_method="start")
        self.assertIn("今天要更新自己", "\n".join(logs.output))

    def test_no_update_still_opens_as_desktop_user(self):
        original = Mock(return_value=True)
        with uri(), patch.object(starter_as_user, "wanted", return_value=True), patch.object(
            starter_as_user, "update_pending", return_value=""
        ), patch.object(starter_as_user, "_create_with_shell_token", return_value="") as create:
            self.assertTrue(wrap_starter_execute(original)(STARTER))
        create.assert_called_once()
        original.assert_not_called()

    def test_failing_check_keeps_the_desktop_user_open(self):
        with patch.object(starter_as_user, "update_pending", side_effect=OSError("x")), patch.object(
            starter_as_user, "_create_with_shell_token", return_value=""
        ) as create:
            self.assertTrue(starter_as_user.open_as_desktop_user(STARTER, URI))
        create.assert_called_once()


class ServerVersionTest(unittest.TestCase):
    def opener(self, body):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = body
        return Mock(return_value=response)

    def test_reads_the_top_level_version(self):
        # launcher_g.json as read on Leo's 4K PC 2026-12-18 (Starter 1.13.2.1046 installed).
        body = (
            b'{"version":"1.13.2.1062","env":"LIVE",'
            b'"update_url":"https://pc.bd2.pmang.cloud/browndust2starter/starter/update/Browndust2Starter.zip",'
            b'"setup_urls":{"10000001":"BD2StarterSetup_gpg.exe","10000002":"BD2StarterSetup.exe"},'
            b'"packages":[{"name":"QRU.dll","version":"1.0.2.2"},{"name":"QRLauncher.exe","version":"1.0.2.3"}],'
            b'"log_level":3}'
        )
        opener = self.opener(body)
        self.assertEqual("1.13.2.1062", starter_as_user._server_version(opener=opener))
        self.assertEqual(starter_as_user.STARTER_CONFIG_URL, opener.call_args[0][0])
        self.assertEqual(starter_as_user.STARTER_CONFIG_TIMEOUT, opener.call_args[1]["timeout"])

    def test_launcher_version_name_and_bom(self):
        body = '\ufeff{"launcherVersion": "1.14.0.1"}'.encode("utf-8")
        self.assertEqual("1.14.0.1", starter_as_user._server_version(opener=self.opener(body)))

    def test_package_versions_are_not_the_starters(self):
        body = b'{"packages": [{"name": "QRU.dll", "version": "1.0.2.2"}]}'
        self.assertEqual("", starter_as_user._server_version(opener=self.opener(body)))

    def test_unreachable_or_odd(self):
        self.assertEqual("", starter_as_user._server_version(opener=Mock(side_effect=OSError("timed out"))))
        self.assertEqual("", starter_as_user._server_version(opener=self.opener(b"<html>")))
        self.assertEqual("", starter_as_user._server_version(opener=self.opener(b'["1.1"]')))

    def test_4k_on_2026_12_18_is_an_update_day(self):
        why = starter_as_user.update_pending(
            STARTER,
            file_version=lambda _path: "1.13.2.1046",
            registry_version=lambda: "1.13.2.1046",
            server_version=lambda: "1.13.2.1062",
        )
        self.assertIn("1.13.2.1062", why)


class RegistryHiveTest(unittest.TestCase):
    """The Starter runs as the desktop user, so its version is read from that
    user's hive, not the tool's HKCU (Codex on #857: a tool elevated with
    another administrator's password has another HKCU)."""

    def winreg(self, values):
        fake = types.SimpleNamespace(HKEY_USERS="HKU", HKEY_CURRENT_USER="HKCU")
        opened = []

        @contextmanager
        def open_key(root, subkey):
            opened.append((root, subkey))
            if (root, subkey) not in values:
                raise FileNotFoundError(subkey)
            yield (root, subkey)

        fake.OpenKey = open_key
        fake.QueryValueEx = lambda key, name: (values[key], 1)
        return fake, opened

    def read(self, values, shell_sid):
        fake, opened = self.winreg(values)
        with patch.dict(sys.modules, {"winreg": fake}):
            return starter_as_user._registry_version(shell_sid=shell_sid), opened

    def test_reads_the_desktop_users_hive(self):
        key = ("HKU", r"S-1-5-21-1-2-3-1001\Software\Neowiz\BrownDust2Starter")
        value, opened = self.read({key: "1.13.2.1046", ("HKCU", starter_as_user.STARTER_VERSION_KEY): "1.13.2.1062"},
                                  lambda: "S-1-5-21-1-2-3-1001")
        self.assertEqual("1.13.2.1046", value)
        self.assertEqual([key], opened)

    def test_desktop_user_without_the_key_means_update(self):
        value, _ = self.read({("HKCU", starter_as_user.STARTER_VERSION_KEY): "1.13.2.1062"}, lambda: "S-1-5-21-9")
        self.assertEqual("", value)

    def test_no_shell_sid_falls_back_to_the_tools_hkcu(self):
        values = {("HKCU", starter_as_user.STARTER_VERSION_KEY): " 1.13.2.1062 "}
        self.assertEqual("1.13.2.1062", self.read(values, lambda: "")[0])

        def boom():
            raise OSError("no shell")

        self.assertEqual("1.13.2.1062", self.read(values, boom)[0])


if __name__ == "__main__":
    unittest.main()
