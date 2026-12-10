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


def _forget_remote_tools():
    clone_desktop._remote_closed_at.clear()
    clone_desktop.remote_tools_left_open.clear()


class _CloseBase(unittest.TestCase):
    def setUp(self):
        _forget_remote_tools()
        self.addCleanup(_forget_remote_tools)

    def _close(self, processes, sessions, in_clone=True, left=None, now=None):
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
            mock.patch.object(clone_desktop.time, "time", lambda: 1000.0 if now is None else now),
        ):
            return clone_desktop.close_remote_tools(left)


class CloseRemoteToolsTest(_CloseBase):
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


UU_SERVER = r"C:\Program Files\Netease\GameViewer\bin\GameViewerServer.exe"


class RemoteToolServiceRestartsItTest(_CloseBase):
    """YES-BD2 #116 (UU远程 4.48, 2026-12-08): UU's service started
    GameViewerServer.exe in the clone again each time the tool closed it, so
    the PC showed 离线 on every other device while the clone was open."""

    def _look(self, at, pid, **kwargs):
        server = _Process(pid, "GameViewerServer.exe", UU_SERVER)
        return server, self._close([server], {pid: CLONE}, now=at, **kwargs)

    def test_brought_back_twice_it_is_left_open(self):
        left = []
        first, closed = self._look(1000.0, 60, left=left)
        self.assertTrue(first.terminated)
        second, closed = self._look(1005.0, 61, left=left)
        self.assertTrue(second.terminated)
        self.assertEqual([], left)
        third, closed = self._look(1010.0, 62, left=left)
        self.assertFalse(third.terminated)  # before: closed again, the PC stayed 离线
        self.assertEqual([], closed)
        self.assertEqual(["gameviewerserver.exe"], left)
        # Later looks leave it alone and say nothing more.
        again = []
        fourth, closed = self._look(1015.0, 63, left=again)
        self.assertFalse(fourth.terminated)
        self.assertEqual([], again)

    def test_every_program_of_that_tool_is_left_open(self):
        for at, pid in ((1000.0, 70), (1005.0, 71), (1010.0, 72)):
            self._look(at, pid)
        ui = _Process(73, "GameViewer.exe", r"C:\Program Files\Netease\GameViewer\bin\GameViewer.exe")
        todesk = _Process(74, "ToDesk.exe", r"C:\Program Files\ToDesk\ToDesk.exe")
        closed = self._close([ui, todesk], {73: CLONE, 74: CLONE}, now=1020.0)
        self.assertFalse(ui.terminated)
        self.assertTrue(todesk.terminated)  # another tool is still closed
        self.assertEqual(["todesk.exe"], closed)

    def test_closed_once_by_the_sign_in_stays_closed(self):
        """The 12-04 case: started once by the clone's own sign-in, closed,
        not back.  Coming back long after is a new start, closed again."""
        first, _ = self._look(1000.0, 80)
        later, _ = self._look(1000.0 + clone_desktop.REMOTE_RESPAWN_SECONDS + 10, 81)
        last, _ = self._look(1000.0 + 2 * clone_desktop.REMOTE_RESPAWN_SECONDS + 20, 82)
        self.assertTrue(first.terminated and later.terminated and last.terminated)

    def test_two_programs_on_one_look_count_once(self):
        server = _Process(90, "GameViewerServer.exe", UU_SERVER)
        health = _Process(91, "GameViewerHealthd.exe", r"C:\Program Files\Netease\GameViewer\bin\GameViewerHealthd.exe")
        closed = self._close([server, health], {90: CLONE, 91: CLONE}, now=1000.0)
        self.assertEqual(["gameviewerserver.exe", "gameviewerhealthd.exe"], closed)
        self.assertEqual([1000.0], clone_desktop._remote_closed_at["gameviewer"])

    def test_player_is_told_once(self):
        from src.ui.shell import clone_flow

        told = []
        clone_flow._remote_tool_check["at"] = 0.0
        with (
            mock.patch.object(clone_flow.clone_desktop, "close_remote_tools", lambda left: left.append("gameviewerserver.exe") or []),
            mock.patch.object(clone_flow, "remember_notice", lambda *args: told.append(args)),
        ):
            clone_flow._close_remote_tools()
        self.assertEqual(1, len(told))
        message, _title, error, tray = told[0]
        self.assertIn("gameviewerserver.exe", message)
        self.assertIn("离线", message)
        self.assertTrue(tray)
        self.assertFalse(error)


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
