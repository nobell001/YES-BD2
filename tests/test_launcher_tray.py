"""关启动器前先拿掉它右下角的图示（Leo 2026-12-07 一排 YES-BD2 殘影）。"""

import tempfile
import types
import unittest
from pathlib import Path

from src.compat import launcher_tray


class FakeLog:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(text)

    warning = info


def fake_pyappify(pid=1234):
    calls = []
    module = types.SimpleNamespace(pid=pid)

    def kill_pyappify(timeout=30, exit_event=None):
        calls.append(("kill", module.pid, timeout))
        return True

    module.kill_pyappify = kill_pyappify
    module.kill_pyappify_exe = kill_pyappify
    return module, calls


class InstallTest(unittest.TestCase):
    def test_icon_removed_before_the_launcher_is_killed(self):
        module, calls = fake_pyappify()

        def hide(pid):
            calls.append(("hide", pid))
            return 1

        self.assertTrue(
            launcher_tray.install(module, is_ours=lambda pid: True, hide=hide, log=FakeLog())
        )
        self.assertTrue(module.kill_pyappify())
        # Before the fix the launcher was killed with its icon still up.
        self.assertEqual(calls, [("hide", 1234), ("kill", 1234, 30)])

    def test_kill_exe_goes_through_the_same_path(self):
        module, calls = fake_pyappify()
        launcher_tray.install(
            module,
            is_ours=lambda pid: True,
            hide=lambda pid: calls.append("hide") or 1,
            log=FakeLog(),
        )
        module.kill_pyappify_exe(5)
        self.assertEqual(calls, ["hide", ("kill", 1234, 5)])

    def test_reused_pid_is_not_killed(self):
        """Closing the tool kills the same PID again; by then it may be another program."""
        module, calls = fake_pyappify()
        log = FakeLog()
        launcher_tray.install(module, is_ours=lambda pid: False, hide=lambda pid: 1, log=log)
        self.assertFalse(module.kill_pyappify())
        self.assertEqual(calls, [])
        self.assertIsNone(module.pid)
        self.assertIn("no longer the launcher", log.lines[0])
        # A later call reaches pyappify with no PID, which closes nothing.
        module.kill_pyappify()
        self.assertEqual(calls, [("kill", None, 30)])

    def test_no_launcher_pid_keeps_the_old_behaviour(self):
        module, calls = fake_pyappify(pid=None)
        hidden = []
        launcher_tray.install(
            module, is_ours=lambda pid: True, hide=lambda pid: hidden.append(pid), log=FakeLog()
        )
        self.assertTrue(module.kill_pyappify())
        self.assertEqual(hidden, [])
        self.assertEqual(calls, [("kill", None, 30)])

    def test_hide_failure_still_closes_the_launcher(self):
        module, calls = fake_pyappify()

        def broken(pid):
            raise OSError("no window")

        launcher_tray.install(module, is_ours=lambda pid: True, hide=broken, log=FakeLog())
        self.assertTrue(module.kill_pyappify())
        self.assertEqual(calls, [("kill", 1234, 30)])

    def test_installed_once(self):
        module, _ = fake_pyappify()
        self.assertTrue(launcher_tray.install(module, is_ours=lambda pid: True, log=FakeLog()))
        self.assertFalse(launcher_tray.install(module, is_ours=lambda pid: True, log=FakeLog()))

    def test_missing_module_or_function(self):
        self.assertFalse(launcher_tray.install(types.SimpleNamespace(), log=FakeLog()))


class HideTrayIconTest(unittest.TestCase):
    def test_sends_to_every_tray_window(self):
        sent = []
        done = launcher_tray.hide_tray_icon(
            7,
            find=lambda pid: [11, 12],
            send=lambda hwnd: sent.append(hwnd) or True,
            remove=lambda pid: 0,
        )
        self.assertEqual(done, 2)
        self.assertEqual(sent, [11, 12])

    def test_failed_send_counts_nothing(self):
        def send(hwnd):
            raise OSError("hung")

        self.assertEqual(
            launcher_tray.hide_tray_icon(7, find=lambda pid: [11], send=send, remove=lambda p: 0),
            0,
        )

    def test_outside_delete_backs_up_the_message(self):
        """The launcher did not answer: NIM_DELETE from outside still takes the icon."""
        removed = []
        done = launcher_tray.hide_tray_icon(
            7,
            find=lambda pid: [],
            send=lambda hwnd: True,
            remove=lambda pid: removed.append(pid) or 1,
        )
        self.assertEqual(done, 1)
        self.assertEqual(removed, [7])

    def test_message_matches_tray_icon_crate(self):
        # tray-icon 0.23 (PyAppify launcher): WM_USER_HIDE_TRAYICON = 6006 on "tray_icon_app".
        self.assertEqual(launcher_tray.WM_USER_HIDE_TRAYICON, 6006)
        self.assertEqual(launcher_tray.TRAY_CLASS, "tray_icon_app")

    def test_not_windows_finds_nothing(self):
        if launcher_tray.tray_ghost.sys.platform != "win32":
            self.assertEqual(launcher_tray.tray_windows(1234), [])


class IsLauncherTest(unittest.TestCase):
    def test_same_exe_as_launcher(self):
        with tempfile.TemporaryDirectory() as root:
            exe = Path(root) / "yes-bd2.exe"
            exe.write_bytes(b"")
            env = {"PYAPPIFY_EXECUTABLE": str(exe)}
            self.assertTrue(launcher_tray.is_launcher(5, environ=env, exe_of=lambda pid: str(exe)))

    def test_install_folder_launcher(self):
        with tempfile.TemporaryDirectory() as root:
            exe = Path(root) / "yes-bd2.exe"
            exe.write_bytes(b"")
            working = Path(root) / "data" / "apps" / "yes-bd2" / "working"
            working.mkdir(parents=True)
            self.assertTrue(
                launcher_tray.is_launcher(
                    5, script_dir=working, environ={}, exe_of=lambda pid: str(exe)
                )
            )

    def test_other_program_or_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            exe = Path(root) / "yes-bd2.exe"
            other = Path(root) / "BrownDust II.exe"
            exe.write_bytes(b"")
            other.write_bytes(b"")
            env = {"PYAPPIFY_EXECUTABLE": str(exe)}
            self.assertFalse(
                launcher_tray.is_launcher(5, environ=env, exe_of=lambda pid: str(other))
            )
            self.assertFalse(launcher_tray.is_launcher(5, environ=env, exe_of=lambda pid: None))


class MainInstallsItTest(unittest.TestCase):
    def test_main_installs_before_the_tool_starts(self):
        source = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
        install_at = source.index("install_launcher_tray_fix(")
        self.assertLess(install_at, source.index("ok_instance.start()"))
        self.assertLess(source.index("ok_instance = ok.OK(config)"), install_at)


if __name__ == "__main__":
    unittest.main()
