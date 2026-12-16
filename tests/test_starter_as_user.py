"""The official Starter opens as the desktop user, like the desktop icon.

A player (2026-12-16): YES-BD2 opened the game → the Starter's own
「棕色塵埃2Starter启动器运行失败。（WEB UI加载失败）」; the desktop icon opened it
fine.  The tool runs as Administrator and the icon does not; the exe and the
``browndust2:games/<id>?usn=0`` are the same.
"""

import unittest
from unittest.mock import Mock, patch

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


if __name__ == "__main__":
    unittest.main()
