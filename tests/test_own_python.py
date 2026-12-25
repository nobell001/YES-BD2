"""The player's own Python setup stays out of the tool (player report
2026-12-24 「安装的时候遇到冲突」): 定时启动 and the 桌面分身 are started by
Windows itself, not by the launcher that clears those settings, and pip read
the player's pip.ini."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from src.compat import dependency_guard, elevate, own_python
from src.utils import clone_desktop, scheduled_start

ROOT = Path(__file__).resolve().parents[1]


class PipEnvironTest(unittest.TestCase):
    def test_no_player_pip_or_python_setting_is_left(self):
        environ = own_python.pip_environ(
            {
                "Pip_Target": "D:\\mine",
                "PIP_CONFIG_FILE": "D:\\pip.ini",
                "PYTHONHOME": "D:\\py",
                "PYTHONPATH": "D:\\lib",
                "HTTPS_PROXY": "http://127.0.0.1:7890",
                "PIP_CACHE_DIR": "D:\\yes-bd2\\cache\\pip",
            }
        )
        self.assertEqual(
            {
                "HTTPS_PROXY": "http://127.0.0.1:7890",
                "PIP_CACHE_DIR": "D:\\yes-bd2\\cache\\pip",
                "PIP_CONFIG_FILE": os.devnull,
                "PYTHONNOUSERSITE": "1",
            },
            environ,
        )

    def test_repair_runs_pip_with_it(self):
        with (
            mock.patch.object(dependency_guard, "_log"),
            mock.patch.dict(os.environ, {"PIP_TARGET": "D:\\mine"}),
            mock.patch.object(
                dependency_guard.subprocess, "run", return_value=mock.Mock(returncode=0)
            ) as run,
        ):
            self.assertTrue(dependency_guard.force_reinstall("pywin32", "311"))
        env = run.call_args.kwargs["env"]
        self.assertNotIn("PIP_TARGET", env)
        self.assertEqual(os.devnull, env["PIP_CONFIG_FILE"])

    def test_real_pip_does_not_read_the_players_file(self):
        # The file is named by PIP_CONFIG_FILE, never the real one of the PC the
        # tests run on (Windows gives pip its own %APPDATA%, not the variable).
        with tempfile.TemporaryDirectory() as home:
            players_file = Path(home) / "pip.ini"
            players_file.write_text("[install]\ntarget = elsewhere\n", encoding="utf-8")
            player = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
            player["PIP_CONFIG_FILE"] = str(players_file)

            def config(env):
                result = subprocess.run(
                    [sys.executable, "-m", "pip", "config", "list"],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                return result.stdout

            self.assertIn("elsewhere", config(player))
            self.assertNotIn("elsewhere", config(own_python.pip_environ(player)))


class StartedByWindowsTest(unittest.TestCase):
    def test_every_direct_start_leaves_the_players_python_out(self):
        with mock.patch.object(sys, "argv", ["main.py"]):
            scheduled = scheduled_start.tool_command()[1]
            clone = clone_desktop._tool_command()[1]
        for arguments in (scheduled, clone):
            self.assertTrue(arguments.startswith("-E -s "), arguments)
        shell = mock.MagicMock()
        shell.shell32.ShellExecuteW.return_value = 42
        with (
            mock.patch.object(sys, "argv", ["main.py"]),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(elevate, "_is_admin", return_value=False),
            mock.patch.object(elevate, "_in_clone", return_value=False),
            mock.patch.object(elevate.ctypes, "windll", shell, create=True),
        ):
            self.assertTrue(elevate.relaunch_as_admin())
        self.assertTrue(shell.shell32.ShellExecuteW.call_args.args[3].startswith("-E -s "))

    def test_python_started_that_way_ignores_them(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "main.py"
            script.write_text("import sys; print(sys.path)", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, *own_python.PYTHON_FLAGS, str(script)],
                env={
                    **os.environ,
                    "PYTHONHOME": os.path.join(folder, "other-python"),
                    "PYTHONPATH": os.path.join(folder, "player-packages"),
                },
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("player-packages", result.stdout)
        self.assertIn(os.path.basename(folder), result.stdout)  # main.py's own folder


class OwnPackagesTest(unittest.TestCase):
    """A 定时启动 made by an older version still starts without the flags."""

    def run_it(self, path, environ, user_folders=()):
        return own_python.use_own_packages(
            os.path.abspath("tool"),
            environ=environ,
            path=path,
            user_folders=list(user_folders),
            prefix=os.path.abspath("python"),
        )

    def test_players_folders_go_own_ones_stay(self):
        tool, own = os.path.abspath("tool"), os.path.abspath(os.path.join("python", "Lib"))
        mine, user = os.path.abspath("mine"), os.path.abspath("user-site")
        under = os.path.join(user, "win32")  # added by a .pth file there
        path = [tool, mine, own, user, under]
        environ = {"PYTHONPATH": os.pathsep.join([mine, tool, own]), "PYTHONHOME": "x", "A": "1"}
        self.assertEqual([mine, user, under], self.run_it(path, environ, [user]))
        self.assertEqual([tool, own], path)
        self.assertEqual({"A": "1", "PYTHONNOUSERSITE": "1"}, environ)

    def test_nothing_set_changes_no_path(self):
        path = [os.path.abspath("tool"), os.path.abspath("elsewhere")]
        self.assertEqual([], self.run_it(path, {}))
        self.assertEqual(2, len(path))

    def test_main_does_it_before_any_import_of_the_tool(self):
        body = (ROOT / "main.py").read_text(encoding="utf-8")
        body = body[body.index('if __name__ == "__main__"') :]
        self.assertLess(body.index("use_own_packages()"), body.index("quiet_pyside_source_scan()"))
        self.assertLess(body.index("use_own_packages()"), body.index("from src"))
        self.assertTrue(callable(main.use_own_packages))


class LauncherPatchTest(unittest.TestCase):
    def test_launcher_install_leaves_the_players_pip_settings_out(self):
        script = (ROOT / "scripts" / "prepare_pyappify_launcher.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('starts_with("PIP_")', script)
        # Lowercase: pip compares it with os.devnull, "nul" on Windows.
        self.assertRegex(script, re.escape('pip_install_cmd.env("PIP_CONFIG_FILE", "nul");'))


if __name__ == "__main__":
    unittest.main()
