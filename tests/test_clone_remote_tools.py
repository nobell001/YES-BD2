"""遠控看到桌面分身 (player via Leo 2026-12-04).

「A电脑开着桌面分身，用B电脑远控A电脑，远控画面是A电脑的桌面分身」.  The clone
is a second signed-in session of the same user (2K probe 2026-12-04: console
= session 1, clone = session 12, both Active).  A remote-control program can
only show a desktop it has a process on, so its copy in the clone is closed
while the clone is open; the copy on the real desktop is never touched.
"""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from src.utils import clone_desktop

CLONE = 12
REAL = 1


class _Process:
    def __init__(self, pid, name, exe):
        self.info = {"pid": pid, "exe": exe, "name": name}
        self.terminated = False

    def terminate(self):
        self.terminated = True


class RemoteToolNameTest(unittest.TestCase):
    def test_known_remote_tools(self):
        for exe in (
            r"C:\Program Files\ToDesk\ToDesk.exe",
            r"C:\Program Files\ToDesk\ToDesk_Session.exe",
            r"C:\Program Files\Oray\SunLogin\SunloginClient\SunloginClient.exe",
            r"C:\Program Files\Oray\AweSun\AweSun.exe",
            r"C:\Program Files (x86)\向日葵\helper.exe",
            r"C:\Program Files\Netease\UURemote\UURemote.exe",
            # UU远程 (the player's): GameViewer inside, default and custom folder.
            r"C:\Program Files\Netease\GameViewer\bin\GameViewer.exe",
            r"C:\Program Files\Netease\GameViewer\bin\GameViewerServer.exe",
            r"C:\Program Files\Netease\GameViewer\bin\GameViewerHealthd.exe",
            r"C:\Program Files\Netease\GameViewer\bin\Upgrade.exe",
            r"D:\Soft\远控\GameViewerServer.exe",
            r"D:\Soft\远控\GameViewerLauncher.exe",
            r"C:\Program Files\RustDesk\rustdesk.exe",
            r"C:\Program Files (x86)\AnyDesk\AnyDesk.exe",
            r"C:\Program Files\TeamViewer\TeamViewer_Desktop.exe",
            r"C:\Program Files\Parsec\parsecd.exe",
            r"D:\Apps\Parsec\pservice.exe",
            r"C:\Program Files\Sunshine\sunshine.exe",
            r"C:\Program Files (x86)\Google\Chrome Remote Desktop\130.0\remoting_desktop.exe",
            r"D:\Apps\RayLink\RayLink.exe",
        ):
            with self.subTest(exe=exe):
                self.assertTrue(clone_desktop.remote_tool(exe))

    def test_other_programs_are_not_remote_tools(self):
        for exe in (
            r"C:\Program Files (x86)\Steam\steam.exe",
            r"C:\Program Files\BrownDust2\BrownDust II.exe",
            r"D:\Games\yes-bd2\python\pythonw.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\Discord\Discord.exe",
            r"C:\Windows\System32\mstsc.exe",
            # UU加速器 is another NetEase product, not a remote-control program.
            r"C:\Program Files (x86)\Netease\UU\uu.exe",
            r"C:\Program Files (x86)\Netease\UU\uu_launcher.exe",
            "",
        ):
            with self.subTest(exe=exe):
                self.assertFalse(clone_desktop.remote_tool(exe))


class CloseRemoteToolsTest(unittest.TestCase):
    def _close(self, processes, sessions, in_clone=True):
        psutil = types.SimpleNamespace(process_iter=lambda attrs: list(processes))
        own_pid = 1000
        sessions = dict(sessions)
        sessions[own_pid] = CLONE
        with (
            mock.patch.object(clone_desktop, "in_clone", lambda: in_clone),
            mock.patch.object(clone_desktop, "_session_of", lambda pid: sessions.get(pid)),
            mock.patch.object(clone_desktop.os, "getpid", lambda: own_pid),
            mock.patch.dict(sys.modules, {"psutil": psutil}),
            mock.patch.dict(clone_desktop.os.environ, {"SystemRoot": r"C:\Windows"}),
        ):
            return clone_desktop.close_remote_tools()

    def test_remote_tool_in_the_clone_is_closed(self):
        todesk = _Process(10, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        uu = _Process(12, "GameViewerServer.exe", r"C:\Program Files\Netease\GameViewer\bin\GameViewerServer.exe")
        sun = _Process(11, "SunloginClient.exe", r"C:\Program Files\Oray\SunLogin\SunloginClient\SunloginClient.exe")
        closed = self._close([todesk, sun, uu], {10: CLONE, 11: CLONE, 12: CLONE})
        self.assertEqual(["todesk.exe", "sunloginclient.exe", "gameviewerserver.exe"], closed)
        self.assertTrue(uu.terminated)
        self.assertTrue(todesk.terminated)
        self.assertTrue(sun.terminated)

    def test_remote_tool_on_the_real_desktop_stays(self):
        real = _Process(20, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        service = _Process(21, "ToDesk_Service.exe", r"C:\Program Files\ToDesk\ToDesk_Service.exe")
        clone = _Process(22, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        closed = self._close([real, service, clone], {20: REAL, 21: 0, 22: CLONE})
        self.assertEqual(["todesk.exe"], closed)
        self.assertFalse(real.terminated)
        self.assertFalse(service.terminated)
        self.assertTrue(clone.terminated)

    def test_tool_game_and_windows_in_the_clone_stay(self):
        processes = [
            _Process(30, "pythonw.exe", r"D:\Games\yes-bd2\python\pythonw.exe"),
            _Process(31, "BrownDust II.exe", r"C:\Program Files\BrownDust2\BrownDust II.exe"),
            _Process(32, "explorer.exe", r"C:\Windows\explorer.exe"),
            _Process(33, "steam.exe", r"C:\Program Files (x86)\Steam\steam.exe"),
        ]
        self.assertEqual([], self._close(processes, {p.info["pid"]: CLONE for p in processes}))
        self.assertFalse(any(p.terminated for p in processes))

    def test_outside_the_clone_nothing_is_closed(self):
        todesk = _Process(40, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        self.assertEqual([], self._close([todesk], {40: CLONE}, in_clone=False))
        self.assertFalse(todesk.terminated)

    def test_unknown_session_is_left_alone(self):
        todesk = _Process(50, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        self.assertEqual([], self._close([todesk], {}))
        self.assertFalse(todesk.terminated)


class CloneLooksForRemoteToolsTest(unittest.TestCase):
    def test_clone_publish_loop_closes_remote_tools(self):
        source = (Path(__file__).resolve().parents[1] / "src/ui/shell/clone_flow.py").read_text(encoding="utf-8")
        publish = source.split("def _publish() -> None:", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("_close_remote_tools()", publish)


class ViewerSweepRetryTest(unittest.TestCase):
    """2K viewer.log 2026-12-04: 3 of 4 sign-ins had no child session id at the
    first connected tick, so the startup sweep never started."""

    def test_viewer_looks_for_the_clone_session_again(self):
        source = (Path(__file__).resolve().parents[1] / "tools/clone_desktop/CloneDesktop.cs").read_text(encoding="utf-8")
        self.assertIn("sweepStarted", source)
        block = source.split("if (!sweepStarted", 1)[1].split("StartStartupSweep(sweepSession)", 1)[0]
        self.assertIn("WTSGetChildSessionId(out sweepSession)", block)
        self.assertIn("TotalSeconds < 60", block)


if __name__ == "__main__":
    unittest.main()
