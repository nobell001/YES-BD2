"""Unit tests never touch the real PC (Leo 2026-12-05 「測試絕不改你的電腦設定」).

Two things happened on Leo's PC: ``test_daily_batch_task`` read the real
定时启动 settings (做完关闭游戏 is on by default) and the real
``game_process.close_game`` sent Alt+F4 to his open game; and
``test_clone_sign_in_account`` opened the viewer with the real 桌面分身 folder
and startup programs (language file written, pause record cleared, startup
programs paused in the registry).

src/compat/real_pc_guard.py stands in for every such call while unit tests
run.  These tests check that it is on, that each kind is stopped without
touching anything, that the tool players run never has it, and (source scan)
that every Windows call in src/ is either guarded or known to only read.
"""

from __future__ import annotations

import ast
import ctypes
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.compat import real_pc_guard as guard

ROOT = Path(__file__).resolve().parents[1]

# Windows calls in src/ that only read, or only touch this process's own
# things.  A call that can change the PC goes into real_pc_guard instead.
KNOWN_SAFE = {
    # who / where / what runs
    "GetUserNameW",
    # does this Python run inside an app package (MSIX): its registry is a copy
    "GetCurrentPackageFullName",
    "GetCurrentThreadId",
    "GetCurrentProcess",  # its token is only read (YES-BD2 #123, game_control)
    "IsWow64Process2",  # is the PC's own CPU an ARM one (YES-BD2 #196, ocr_arm_pc)
    "GetLongPathNameW",
    "OpenProcess",
    "CloseHandle",
    "ProcessIdToSessionId",
    "OpenProcessToken",  # TOKEN_QUERY only: is the game elevated (YES-BD2 #123)
    "GetTokenInformation",
    # the desktop shell's token, copied to open the Starter like the icon
    # (the start itself, CreateProcessWithTokenW, is guarded)
    "GetShellWindow",
    "DuplicateTokenEx",
    # that user's SID, to read the Starter's version from their hive (#857)
    "ConvertSidToStringSidW",
    "LocalFree",  # frees the string above (this process's own memory)
    # the words in the Starter's error box, read without a message to it
    "EnumChildWindows",
    "InternalGetWindowText",
    "WTSGetActiveConsoleSessionId",
    "WTSGetChildSessionId",
    # is this session connected, when was it last disconnected (clone_frozen_game)
    "WTSQuerySessionInformationW",
    "WTSFreeMemory",  # frees that answer (this process's own memory)
    "WTSIsChildSessionsEnabled",
    "IsUserAnAdmin",
    "WaitForSingleObject",
    "OpenInputDesktop",
    "CloseDesktop",
    "GetSystemMetrics",
    "DisplayConfigGetDeviceInfo",
    "GetMonitorInfo",
    "MonitorFromWindow",
    "GetAsyncKeyState",
    "GetCursorPos",
    "MapVirtualKey",
    "MAKELONG",
    # reading windows
    "EnumWindows",
    "GetAncestor",
    "GetWindow",
    "GetWindowLong",
    "GetWindowLongW",
    "GetWindowRect",
    "GetClientRect",
    "ClientToScreen",
    "GetWindowText",
    "GetWindowTextW",
    "GetWindowTextLengthW",
    "GetWindowThreadProcessId",
    "GetClassName",
    "GetClassNameW",
    "GetMenu",
    "GetForegroundWindow",
    "GetWindowPlacement",
    "IsIconic",
    "IsWindow",
    "IsWindowVisible",
    "WindowFromPoint",
    "IsZoomed",
    "IsHungAppWindow",
    "GetDpiForWindow",
    "AdjustWindowRectEx",
    # reading the registry
    "OpenKey",
    "EnumKey",
    "EnumValue",
    "QueryInfoKey",
    "QueryValueEx",
    # this process only: its mutex, timers, hotkeys, message loop, own window,
    # taskbar id, staying awake while it runs, reading a system setting
    "CreateMutexW",
    "SetTimer",
    "KillTimer",
    "RegisterHotKey",
    "UnregisterHotKey",
    "GetMessageW",
    "PeekMessageW",
    "PostThreadMessageW",
    "SetWindowDisplayAffinity",
    "LoadImageW",
    "SetCurrentProcessExplicitAppUserModelID",
    "SetThreadExecutionState",
    "SystemParametersInfoW",
    # paired with SwitchToThisWindow (guarded) when bringing the game forward
    "AttachThreadInput",
}
DLLS = r"user32|kernel32|shell32|advapi32|wtsapi32|win32api|win32gui|win32process|winreg"
CALL = re.compile(rf"\b(?:{DLLS})\.([A-Za-z_]\w*)")
FROM_IMPORT = re.compile(rf"^\s*from\s+(?:{DLLS})\s+import\s+(.+)$", re.MULTILINE)
NOT_CALLS = {"HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE", "argtypes", "restype", "errcheck"}


def windows_calls(text: str) -> set[str]:
    names = set(CALL.findall(text))
    for group in FROM_IMPORT.findall(text):
        names.update(part.strip().split(" as ")[0] for part in group.strip("()").split(","))
    return {
        name
        for name in names
        if name
        and name not in NOT_CALLS
        and not name.isupper()
        and not name.startswith(("REG_", "KEY_"))
    }


class GuardIsOnTest(unittest.TestCase):
    def test_on_in_this_test_process(self):
        self.assertTrue(guard.installed())
        self.assertEqual("1", os.environ.get(guard.CHILD_ENV))

    def test_the_calls_that_change_the_pc_are_stand_ins(self):
        import winreg

        import win32api
        import win32gui

        mark = "__real_pc_guard__"
        for owner, name in (
            (ctypes.windll.user32, "SendInput"),
            (ctypes.windll.user32, "PostMessageW"),
            (ctypes.windll.user32, "SetWindowPos"),
            (ctypes.windll.shell32, "ShellExecuteW"),
            (win32api, "SetCursorPos"),
            (win32api, "keybd_event"),
            (win32gui, "PostMessage"),
            (win32gui, "SetForegroundWindow"),
            (winreg, "SetValueEx"),
            (winreg, "CreateKeyEx"),
        ):
            with self.subTest(name=name):
                # Read without calling: a broken guard must not press anything.
                self.assertTrue(
                    getattr(owner.__dict__.get(name, getattr(owner, name)), mark, False)
                )
        self.assertTrue(getattr(subprocess.Popen.__init__, mark, False))
        self.assertTrue(getattr(io.open, mark, False))

    def test_a_program_a_test_starts_is_guarded_too(self):
        code = "import src.compat.real_pc_guard as g; print(g.unit_test_process())"
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual("True", result.stdout.strip(), result.stderr)


class NeverInTheToolTest(unittest.TestCase):
    def _process(self, main, env_on=False):
        env = {k: v for k, v in os.environ.items() if k != guard.CHILD_ENV}
        if env_on:
            env[guard.CHILD_ENV] = "1"
        with (
            mock.patch.dict(sys.modules, {"__main__": main}),
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.dict(sys.modules, {"_pytest": None}),
        ):
            sys.modules.pop("_pytest")
            return guard.unit_test_process()

    def test_the_tool_main_py_is_not_a_test(self):
        for name in ("main.py", "main_debug.py"):
            with self.subTest(name=name):
                main = SimpleNamespace(__spec__=None, __file__=str(ROOT / name))
                self.assertFalse(self._process(main))

    def test_python_c_without_a_test_parent_is_not_a_test(self):
        self.assertFalse(self._process(SimpleNamespace(__spec__=None)))

    def test_unittest_and_a_test_file_are(self):
        self.assertTrue(
            self._process(SimpleNamespace(__spec__=SimpleNamespace(name="unittest.__main__")))
        )
        test_file = SimpleNamespace(__spec__=None, __file__=str(ROOT / "tests" / "test_x.py"))
        self.assertTrue(self._process(test_file))
        self.assertTrue(self._process(SimpleNamespace(__spec__=None), env_on=True))

    def test_refuse_does_nothing_when_not_installed(self):
        with mock.patch.object(guard, "_installed", False):
            self.assertFalse(guard.refuse("x"))


class StopsEachKindTest(unittest.TestCase):
    """Every call here goes to stand-ins made in the test, never the real PC."""

    def setUp(self):
        self.start = len(guard.blocked_calls())
        self.addCleanup(guard.forget_since, self.start)

    def tried(self):
        return guard.blocked_calls()[self.start :]

    def _fake_owner(self):
        calls = []
        owner = SimpleNamespace()
        for name in (
            "SendInput",
            "SetValueEx",
            "PostMessageW",
            "TerminateProcess",
            "GetWindowRect",
        ):
            setattr(owner, name, lambda *a, _n=name: calls.append(_n) or 7)
        guard._guard_names(owner, "fake", guard.GUARDED_CALLS)
        return owner, calls

    def test_keys_and_mouse_never_go_through(self):
        owner, calls = self._fake_owner()
        self.assertEqual(0, owner.SendInput(1, None, 0))
        self.assertEqual([], calls)
        self.assertIn("fake.SendInput", self.tried()[0])

    def test_registry_writes_raise_and_write_nothing(self):
        owner, calls = self._fake_owner()
        with self.assertRaises(PermissionError):
            owner.SetValueEx(1, "Screenmanager Fullscreen mode_h3630240806", 0, 4, 3)
        self.assertEqual([], calls)

    def test_another_programs_window_is_left_alone_and_ours_is_not(self):
        owner, calls = self._fake_owner()
        with mock.patch.object(guard, "_foreign_window", return_value=True):
            self.assertEqual(0, owner.PostMessageW(0x1234, 0x0112, 0xF060, 0))
        self.assertEqual([], calls)
        with mock.patch.object(guard, "_foreign_window", return_value=False):
            self.assertEqual(7, owner.PostMessageW(0x1234, 0x0112, 0xF060, 0))
        self.assertEqual(["PostMessageW"], calls)
        self.assertEqual(1, len(self.tried()))

    def test_reading_is_not_touched(self):
        owner, calls = self._fake_owner()
        self.assertEqual(7, owner.GetWindowRect(1))
        self.assertEqual([], self.tried())

    def test_ctypes_settings_reach_the_real_function(self):
        real = SimpleNamespace()
        wrapped = guard._Guarded(real, "user32", "SendMessageW")
        wrapped.argtypes = [ctypes.c_void_p]
        wrapped.restype = ctypes.c_ssize_t
        self.assertEqual([ctypes.c_void_p], real.argtypes)
        self.assertIs(ctypes.c_ssize_t, wrapped.restype)

    def test_commands_that_change_the_pc(self):
        windows = r"C:\Windows\System32"
        for command, word in (
            ([rf"{windows}\shutdown.exe", "/s", "/t", "60"], "shutdown"),
            (["schtasks", "/Create", "/TN", "YES-BD2"], "schtasks"),
            (["powercfg", "/SETACVALUEINDEX"], "powercfg"),
            (["reg", "add", r"HKCU\Software\Gamfs\BrownDust II"], "reg"),
            ("reg.exe import backup.reg", "reg.exe"),
            (["sc.exe", "config", "TermService"], "sc.exe"),
            ([r"D:\Tools\bd2-auto\clone-desktop\CloneDesktop.exe"], "clonedesktop"),
            ([r"D:\BrownDust2\BrownDust II.exe"], "browndust"),
            (["taskkill", "/IM", "steam.exe"], "taskkill"),
            (["mstsc", "/v:127.0.0.2"], "mstsc"),
            (
                ["powershell", "-Command", "Set-ItemProperty -Path HKCU:\\x -Name a -Value 1"],
                "set-itemproperty",
            ),
            (["explorer.exe", r"C:\x"], "explorer.exe"),
        ):
            with self.subTest(command=command):
                self.assertEqual(word, guard.dangerous_command(command))
        for command in (
            ["git", "status"],
            [sys.executable, "-c", "print(1)"],
            ["pwsh", "-File", "x.ps1"],
        ):
            with self.subTest(command=command):
                self.assertIsNone(guard.dangerous_command(command))

    def test_such_a_command_is_not_started(self):
        # Harmless even if the guard broke: only asks shutdown for its help.
        with self.assertRaises(PermissionError):
            subprocess.run(["shutdown.exe", "/?"], capture_output=True, timeout=10)
        self.assertIn("shutdown", self.tried()[0])

    def test_player_settings_files_are_not_written_or_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            target = root / "clone-desktop" / "language.txt"
            target.parent.mkdir()
            with mock.patch.object(guard, "_protected_roots", [root]):
                with self.assertRaises(PermissionError):
                    target.write_text("zh_TW", encoding="utf-8")
                self.assertFalse(target.exists())
                with guard.allowed():
                    target.write_text("zh_CN", encoding="utf-8")
                with self.assertRaises(PermissionError):
                    target.unlink()
                with self.assertRaises(PermissionError):
                    os.replace(root / "x", target)
                # Reading is fine.
                self.assertEqual("zh_CN", target.read_text(encoding="utf-8"))
            self.assertEqual(3, len(self.tried()))

    def test_player_folders_and_files_are_not_created(self):
        # Codex 12-06: Path.mkdir (clone-desktop folder) and os.open(O_CREAT)
        # (launcher_swap lock) used to get past the guard.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            kept = root / "kept"
            kept.mkdir()
            (kept / "a.txt").write_text("a", encoding="utf-8")
            lock = root / "yes-bd2.exe.updating"
            with mock.patch.object(guard, "_protected_roots", [root]):
                attempts = {
                    "Path.mkdir": lambda: (root / "clone-desktop").mkdir(parents=True),
                    "os.makedirs": lambda: os.makedirs(root / "a" / "b", exist_ok=True),
                    "os.mkdir": lambda: os.mkdir(root / "c"),
                    "os.open O_CREAT": lambda: os.close(
                        os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    ),
                    "Path.touch": lambda: (root / "t.txt").touch(),
                    "shutil.rmtree": lambda: shutil.rmtree(kept),
                    "shutil.copytree": lambda: shutil.copytree(kept, root / "copy"),
                    "shutil.move": lambda: shutil.move(str(kept), str(root / "moved")),
                    "os.truncate": lambda: os.truncate(kept / "a.txt", 0),
                }
                for what, attempt in attempts.items():
                    with self.subTest(what), self.assertRaises(PermissionError):
                        attempt()
                # Reading still works, a read-only os.open too.
                os.close(os.open(kept / "a.txt", os.O_RDONLY))
                self.assertEqual("a", (kept / "a.txt").read_text(encoding="utf-8"))
            self.assertEqual(["a.txt"], sorted(p.name for p in root.rglob("*") if p.is_file()))
            self.assertEqual(["kept"], sorted(p.name for p in root.iterdir()))
            # Path.touch tries os.utime first, then os.open: both written down.
            self.assertGreaterEqual(len(self.tried()), len(attempts), self.tried())

    def test_every_call_that_changes_a_file_is_guarded(self):
        for owner, name, _picks, _when in guard.FILE_CHANGES:
            real = getattr(owner, name, None)
            if real is None:
                continue  # not on this OS
            with self.subTest(f"{owner.__name__}.{name}"):
                self.assertTrue(getattr(real, guard._MARK, False))
        listed = {(owner.__name__, name) for owner, name, *_ in guard.FILE_CHANGES}
        for name in (
            "replace rename renames remove unlink rmdir removedirs mkdir makedirs open "
            "truncate chmod lchmod chown lchown chflags lchflags utime link symlink "
            "mkfifo mknod"
        ).split():
            self.assertIn(("os", name), listed)
        for name in ("rmtree", "move", "copytree"):
            self.assertIn(("shutil", name), listed)

    def test_the_protected_folders(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                roots = guard.protected_roots()
        names = {path.name for path in roots}
        self.assertTrue({"yes-bd2", "bd2-auto", "Gamfs"} <= names)

    def test_close_game_never_closes_the_real_game_in_a_test(self):
        from src.utils import game_process

        with mock.patch.object(game_process, "_press_alt_f4") as press:
            self.assertFalse(game_process.close_game(wait=0))
        press.assert_not_called()
        self.assertIn("close_game", self.tried()[0])

    def test_a_test_that_tried_fails_even_when_the_code_swallowed_it(self):
        class Inner(unittest.TestCase):
            def test_swallowed(self):
                try:
                    with self.assertRaises(PermissionError):
                        subprocess.run(["taskkill", "/IM", "x.exe"])
                except Exception:
                    pass

            def test_clean(self):
                pass

        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(Inner).run(result)
        self.assertEqual(1, len(result.failures))
        self.assertIn("test_swallowed", result.failures[0][0].id())
        self.assertIn("taskkill", result.failures[0][1])


class SourceScanTest(unittest.TestCase):
    def test_every_windows_call_in_src_is_guarded_or_known_safe(self):
        unknown = {}
        for path in sorted((ROOT / "src").rglob("*.py")):
            if path.name == "real_pc_guard.py":
                continue
            for name in windows_calls(path.read_text(encoding="utf-8")):
                if name not in guard.GUARDED_CALLS and name not in KNOWN_SAFE:
                    unknown.setdefault(name, []).append(str(path.relative_to(ROOT)))
        self.assertEqual(
            {},
            unknown,
            "新用到的 Windows 呼叫：會改到電腦的（按鍵、視窗、登錄檔、開關程式）加進 "
            "src/compat/real_pc_guard.py，只讀的加進本檔 KNOWN_SAFE",
        )

    def test_the_scan_sees_each_way_of_calling(self):
        text = (
            "ctypes.windll.user32.SendInput(1)\n"
            "keybd = ctypes.windll.user32.keybd_event\n"
            "win32gui.PostMessage(h, 1, 2, 3)\n"
            "from win32api import GetCursorPos, SetCursorPos\n"
            "winreg.SetValueEx(key, 'a', 0, winreg.REG_DWORD, 1)\n"
            "user32 = ctypes.WinDLL('user32'); user32.SetWindowPos.argtypes = []\n"
        )
        self.assertEqual(
            {
                "SendInput",
                "keybd_event",
                "PostMessage",
                "GetCursorPos",
                "SetCursorPos",
                "SetValueEx",
                "SetWindowPos",
            },
            windows_calls(text),
        )

    def test_the_guard_is_switched_on_before_anything_else_in_src(self):
        tree = ast.parse((ROOT / "src" / "__init__.py").read_text(encoding="utf-8"))
        first_src_import = next(
            node
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("src")
        )
        self.assertEqual("src.compat", first_src_import.module)
        self.assertEqual("real_pc_guard", first_src_import.names[0].name)

    def test_only_this_file_lets_calls_through(self):
        allowed = re.compile(
            r"real_pc_guard\.(allowed|forget_since|_installed|_protected_roots)|CHILD_ENV"
        )
        for path in sorted((ROOT / "tests").glob("*.py")):
            if path.name == "test_real_pc_guard.py":
                continue
            with self.subTest(path=path.name):
                self.assertIsNone(allowed.search(path.read_text(encoding="utf-8")))

    def test_live_test_tools_back_up_and_restore(self):
        # A repo tool that changes game or tool settings on the PC uses
        # tools/live_test_guard.py (backup before, put back after, also on failure).
        changes_settings = re.compile(
            r"Gamfs|Screenmanager|PCFullScreenMode|SetValueEx|Set-ItemProperty"
            r"|ui_config\.json|ok\.cli run_task"
        )
        uses_guard = re.compile(r"live_test_guard")
        skip = {"live_test_guard.py", "setup.ps1"}  # setup.ps1: 桌面分身 setup, run by the player
        for path in sorted((ROOT / "tools").rglob("*")):
            if (
                path.suffix not in (".py", ".ps1", ".bat")
                or path.name in skip
                or "linux_tests" in path.parts
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if changes_settings.search(text):
                with self.subTest(path=str(path.relative_to(ROOT))):
                    self.assertRegex(text, uses_guard)


if __name__ == "__main__":
    unittest.main()
