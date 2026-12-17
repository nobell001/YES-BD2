"""Unit tests never touch the real PC.

Leo 2026-12-05 「測試絕不改你的電腦設定」: a test once sent a real Alt+F4 to
his open game (``test_daily_batch_task`` read the real 定时启动 settings, whose
做完关闭游戏 is on by default, and the real ``game_process.close_game`` ran).

Only inside a unit-test process (``python -m unittest``, pytest, or a file in
``tests/`` run directly) — never in the tool players run — ``install()``
swaps every Windows call that can change Leo's PC for a stand-in that does
nothing and writes down what the test tried:

- keys and mouse (SendInput, keybd_event, mouse_event, SetCursorPos);
- messages, moves, show/hide and focus for a window of another program
  (PostMessage, SendMessage, SetWindowPos, ShowWindow, SetForegroundWindow …);
  the tool's own Qt windows are left alone;
- registry writes (winreg / win32api);
- programs that shut down, close or start things (shutdown.exe, taskkill,
  reg, mstsc, CloneDesktop, the game …), os.startfile, ShellExecute, killing a
  process that is not the test's own child;
- creating, writing or deleting files and folders in the installed tool, the
  桌面分身 folder and the game's own settings (%LOCALAPPDATA%\\yes-bd2, %LOCALAPPDATA%\\bd2-auto,
  AppData\\LocalLow\\Gamfs).

A test that tried any of these fails at its end with the list, even when the
code under test swallowed the error.  Mocks a test puts in place are not
affected: a mocked call never reaches the guard.  ``tests/test_real_pc_guard.py``
checks that every such call in ``src/`` is covered.
"""

from __future__ import annotations

import builtins
import contextlib
import ctypes
import io
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

# Keys, mouse, the visible desktop and dialogs on Leo's screen: always the real PC.
INPUT_CALLS = frozenset(
    {
        "SendInput",
        "keybd_event",
        "mouse_event",
        "SetCursorPos",
        "BlockInput",
        "SwitchDesktop",
        "MessageBoxW",
        "MessageBoxA",
    }
)
# Window calls whose first argument is the window: blocked for another program's window.
WINDOW_CALLS = frozenset(
    {
        "PostMessage",
        "PostMessageA",
        "PostMessageW",
        "SendMessage",
        "SendMessageA",
        "SendMessageW",
        "SendMessageTimeout",
        "SendMessageTimeoutW",
        "SendNotifyMessageW",
        "SetWindowPos",
        "MoveWindow",
        "ShowWindow",
        "ShowWindowAsync",
        "SetForegroundWindow",
        "SwitchToThisWindow",
        "BringWindowToTop",
        "SetWindowLong",
        "SetWindowLongW",
        "SetWindowLongPtrW",
        "SetWindowPlacement",
        "CloseWindow",
        "DestroyWindow",
    }
)
# Processes and the shell.
PROCESS_CALLS = frozenset(
    {
        "TerminateProcess",
        "CreateProcessWithTokenW",
        "ShellExecuteW",
        "ShellExecuteExW",
        "ShellExecute",
        "ExitWindowsEx",
        "Shell_NotifyIconW",
    }
)
REGISTRY_CALLS = frozenset(
    {
        "SetValueEx",
        "SetValue",
        "CreateKey",
        "CreateKeyEx",
        "DeleteValue",
        "DeleteKey",
        "DeleteKeyEx",
        "RegSetValueEx",
        "RegSetValue",
        "RegCreateKey",
        "RegCreateKeyEx",
        "RegDeleteValue",
        "RegDeleteKey",
    }
)
GUARDED_CALLS = INPUT_CALLS | WINDOW_CALLS | PROCESS_CALLS | REGISTRY_CALLS

# Words in a command line that close, start or change something on the PC.
COMMAND_WORDS = (
    "shutdown",
    "taskkill",
    "tskill",
    "schtasks",
    "powercfg",
    "sc.exe",
    "csc.exe",
    "explorer.exe",
    "xdg-open",
    "logoff",
    "tscon",
    "mstsc",
    "clonedesktop",
    "browndust",
    "bd2starter",
    "yes-bd2.exe",
    "restart-computer",
    "stop-computer",
    "stop-process",
    "start-process",
    "set-itemproperty",
    "new-itemproperty",
    "remove-itemproperty",
    "remove-item ",
    "reg add",
    "reg delete",
    "reg import",
    "reg copy",
    "reg restore",
    "reg load",
)

_MARK = "__real_pc_guard__"
# Set by install(): a program a test starts (python -c …) is guarded too.
CHILD_ENV = "BD2_UNIT_TEST_REAL_PC_GUARD"
_state = threading.local()
_blocked: list[str] = []
_installed = False
_protected_roots: list[Path] = []


class RealPcTouched(AssertionError):
    """A unit test reached something that changes the real PC."""


def unit_test_process() -> bool:
    """This Python runs unit tests (not the tool players run), or was
    started by one."""
    if os.environ.get(CHILD_ENV) == "1":
        return True
    main = sys.modules.get("__main__")
    spec = getattr(main, "__spec__", None)
    name = getattr(spec, "name", "") or ""
    if name.startswith("unittest") or name.startswith("pytest"):
        return True
    if "_pytest" in sys.modules:
        return True
    path = getattr(main, "__file__", None)
    if not path:
        return False
    parent = Path(path).resolve().parent
    return parent.name == "tests" and parent.parent.joinpath("src").is_dir()


def installed() -> bool:
    return _installed


def blocked_calls() -> list[str]:
    """What tests in this process tried so far (newest last)."""
    return list(_blocked)


def forget_since(start: int) -> None:
    """Only for tests/test_real_pc_guard.py: drop what it tried on purpose."""
    del _blocked[start:]


@contextlib.contextmanager
def allowed():
    """Only for tests/test_real_pc_guard.py: let calls through to the stand-ins
    it hands in itself (never the real PC)."""
    depth = getattr(_state, "allowed", 0)
    _state.allowed = depth + 1
    try:
        yield
    finally:
        _state.allowed = depth


def _is_allowed() -> bool:
    return getattr(_state, "allowed", 0) > 0


def _block(what: str) -> None:
    _blocked.append(what)


def refuse(what: str) -> bool:
    """For a real action a unit test did not mock (e.g. closing the real
    game): True means do not do it; the test then fails with ``what``.
    Always False in the tool players run."""
    if not _installed or _is_allowed():
        return False
    _block(what)
    return True


# ---------------------------------------------------------------- windows ---


def _real_windows() -> bool:
    """Real Windows ctypes (not the Linux stand-ins, not a test that only
    pretends sys.platform is win32)."""
    return isinstance(getattr(ctypes, "WinDLL", None), type)


def _foreign_window(hwnd) -> bool:
    """A real window of another program (the game, Explorer …).

    Not a window at all (a test's made-up number) or one of this process's own
    (Qt) windows: False.  Off Windows nothing is a real window.
    """
    if _REAL_USER32 is None:
        return False
    try:
        handle = int(hwnd or 0)
    except (TypeError, ValueError):
        return False
    if handle in (0xFFFF, -1):  # HWND_BROADCAST: every window
        return True
    if handle == 0:
        return False
    user32 = _REAL_USER32
    if not user32.IsWindow(ctypes.c_void_p(handle)):
        return False
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(pid))
    return pid.value != os.getpid()


_REAL_USER32 = None


class _Guarded:
    """Stands in for one Windows call; forwards ctypes settings (argtypes,
    restype, errcheck) to the real one so allowed calls behave the same."""

    def __init__(self, real, owner: str, name: str):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_owner", owner)
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, _MARK, True)

    def __call__(self, *args, **kwargs):
        name = self._name
        if not _is_allowed():
            what = f"{self._owner}.{name}"
            if name in INPUT_CALLS:
                _block(f"{what}：按真的键盘/滑鼠")
                return 0
            if name in REGISTRY_CALLS:
                _block(f"{what}：写真的登录档 {args[1:2]}")
                raise PermissionError(f"单元测试不能写真的登录档（{what}）")
            if name in PROCESS_CALLS:
                _block(f"{what}：开/关真的程序 {args[:3]}")
                return 0
            if name in WINDOW_CALLS and args and _foreign_window(args[0]):
                _block(f"{what}：动到别的程序的窗口 {args[:2]}")
                return 0
        return self._real(*args, **kwargs)

    def __getattr__(self, attr):
        return getattr(self._real, attr)

    def __setattr__(self, attr, value):
        setattr(self._real, attr, value)


def _guard_names(owner_obj, owner: str, names) -> None:
    for name in names:
        try:
            real = getattr(owner_obj, name)
        except AttributeError:
            continue
        if getattr(real, _MARK, False):
            continue
        try:
            setattr(owner_obj, name, _Guarded(real, owner, name))
        except (AttributeError, TypeError):
            pass


def _guard_win32() -> None:
    global _REAL_USER32
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return
    if _real_windows():
        # Its own handle to user32 for the window check, never guarded.
        _REAL_USER32 = ctypes.WinDLL("user32")
        _REAL_USER32.IsWindow.argtypes = [ctypes.c_void_p]
        _REAL_USER32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        _guard_dll_class()
    for dll in ("user32", "kernel32", "shell32"):
        try:
            _guard_names(getattr(windll, dll), dll, GUARDED_CALLS)
        except (AttributeError, OSError):
            continue
    else:
        # Linux stand-in (tools/linux_tests): one shared object for every WinDLL(...).
        loaded = getattr(getattr(ctypes, "WinDLL", None), "return_value", None)
        if loaded is not None:
            _guard_names(loaded, "WinDLL", GUARDED_CALLS)
    for module_name in ("win32api", "win32gui", "win32process", "winreg", "_winreg"):
        try:
            module = __import__(module_name)
        except ImportError:
            continue
        _guard_names(module, module_name, GUARDED_CALLS)


def _guard_dll_class() -> None:
    """ctypes.WinDLL("user32") made later (manual_resolution, hdr_wgc …) is
    guarded too."""
    base = ctypes.WinDLL
    if getattr(base, _MARK, False):
        return

    class GuardedWinDLL(base):
        def __getattr__(self, name):
            func = super().__getattr__(name)
            if name in GUARDED_CALLS:
                dll = Path(str(getattr(self, "_name", "") or "")).stem.lower()
                guarded = _Guarded(func, dll or "WinDLL", name)
                setattr(self, name, guarded)
                return guarded
            return func

    setattr(GuardedWinDLL, _MARK, True)
    ctypes.WinDLL = GuardedWinDLL
    ctypes.windll._dlltype = GuardedWinDLL


# -------------------------------------------------------------- processes ---


def _command_text(args) -> str:
    if isinstance(args, (str, bytes, os.PathLike)):
        return os.fsdecode(args)
    try:
        return " ".join(os.fsdecode(part) for part in args)
    except TypeError:
        return str(args)


def dangerous_command(args) -> str | None:
    """The word that makes this command line change the real PC, if any."""
    text = " ".join(_command_text(args).lower().replace("\\", "/").split())
    first = text.split(" ", 1)[0].rsplit("/", 1)[-1] if text else ""
    if first in ("reg", "reg.exe", "sc", "explorer"):
        return first
    for word in COMMAND_WORDS:
        if word in text:
            return word.strip()
    return None


def _guard_processes() -> None:
    real_init = subprocess.Popen.__init__
    if getattr(real_init, _MARK, False):
        return

    def __init__(self, args, *rest, **kwargs):
        word = None if _is_allowed() else dangerous_command(args)
        if word:
            _block(f"subprocess：{word}（{_command_text(args)[:120]}）")
            raise PermissionError(f"单元测试不能执行会改动电脑的命令：{word}")
        return real_init(self, args, *rest, **kwargs)

    setattr(__init__, _MARK, True)
    subprocess.Popen.__init__ = __init__

    if hasattr(os, "startfile"):
        real_startfile = os.startfile

        def startfile(path, *rest, **kwargs):
            if _is_allowed():
                return real_startfile(path, *rest, **kwargs)
            _block(f"os.startfile：打开 {path}")

        setattr(startfile, _MARK, True)
        os.startfile = startfile

    try:
        import psutil
    except Exception:  # not installed, or a test pretends to be another OS
        return
    for name in ("kill", "terminate", "suspend", "resume", "send_signal"):
        real = getattr(psutil.Process, name, None)
        if real is None or getattr(real, _MARK, False):
            continue

        def make(real, name):
            def method(self, *args, **kwargs):
                if not _is_allowed() and not _own_child(self):
                    _block(f"psutil.Process.{name}：pid {getattr(self, 'pid', '?')}")
                    return None
                return real(self, *args, **kwargs)

            setattr(method, _MARK, True)
            return method

        setattr(psutil.Process, name, make(real, name))


def _own_child(process) -> bool:
    try:
        return process.ppid() == os.getpid()
    except Exception:
        return False


# ------------------------------------------------------------------ files ---


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def protected_roots() -> list[Path]:
    """The installed tool, the 桌面分身 folder and the game's own settings."""
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    roots = [
        local / "yes-bd2",
        local / "bd2-auto",
        Path.home() / "AppData" / "LocalLow" / "Gamfs",
    ]
    repo = _repo_root()
    keep = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        # A checkout that happens to live there is not the player's data.
        if repo == resolved or resolved in repo.parents:
            continue
        keep.append(resolved)
    return keep


def protected_path(path) -> Path | None:
    """The protected folder ``path`` is in, if any."""
    if isinstance(path, int) or not _protected_roots:
        return None
    try:
        target = Path(os.fsdecode(path)).resolve()
    except (TypeError, ValueError, OSError):
        return None
    for root in _protected_roots:
        if target == root or root in target.parents:
            return root
    return None


def _writes(mode) -> bool:
    return any(flag in str(mode) for flag in "wax+")


def _guard_files() -> None:
    real_open = io.open
    if getattr(real_open, _MARK, False):
        return

    def guarded_open(file, mode="r", *args, **kwargs):
        if _writes(mode) and not _is_allowed() and protected_path(file):
            _block(f"写入：{file}")
            raise PermissionError(f"单元测试不能写玩家的设定档：{file}")
        return real_open(file, mode, *args, **kwargs)

    setattr(guarded_open, _MARK, True)
    io.open = guarded_open
    builtins.open = guarded_open

    def wrap(owner, name, picks, writes=None):
        real = getattr(owner, name, None)
        if real is None or getattr(real, _MARK, False):
            return
        label = f"{owner.__name__}.{name}"

        def changed(*args, **kwargs):
            if not _is_allowed() and (writes is None or writes(args, kwargs)):
                for index, keyword in picks:
                    target = args[index] if index < len(args) else kwargs.get(keyword)
                    if target is not None and protected_path(target):
                        _block(f"{label}：{target}")
                        raise PermissionError(f"单元测试不能改玩家的设定档：{target}")
            return real(*args, **kwargs)

        setattr(changed, _MARK, True)
        setattr(owner, name, changed)

    for owner, name, picks, writes in FILE_CHANGES:
        wrap(owner, name, picks, writes)


def _open_writes(args, kwargs) -> bool:
    """os.open with flags that create, empty or write the file."""
    flags = args[1] if len(args) > 1 else kwargs.get("flags", 0)
    return bool(flags & _WRITE_FLAGS)


_WRITE_FLAGS = (
    os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND | getattr(os, "O_EXCL", 0)
)

# Every call that creates, changes or deletes a file or folder by path
# (owner, name, ((arg index, keyword), …), only-when).  Path.mkdir/touch/
# unlink/rename/chmod/symlink_to all end in these os calls; os.makedirs
# calls os.mkdir; shutil.copy* end in open().  Codex 12-06: Path.mkdir and
# os.open(O_CREAT) used to slip through (clone-desktop folder, launcher lock).
FILE_CHANGES = (
    (os, "replace", ((0, "src"), (1, "dst")), None),
    (os, "rename", ((0, "src"), (1, "dst")), None),
    (os, "renames", ((0, "old"), (1, "new")), None),
    (os, "remove", ((0, "path"),), None),
    (os, "unlink", ((0, "path"),), None),
    (os, "rmdir", ((0, "path"),), None),
    (os, "removedirs", ((0, "name"),), None),
    (os, "mkdir", ((0, "path"),), None),
    (os, "makedirs", ((0, "name"),), None),
    (os, "open", ((0, "path"),), _open_writes),
    (os, "truncate", ((0, "path"),), None),
    (os, "chmod", ((0, "path"),), None),
    (os, "utime", ((0, "path"),), None),
    (os, "lchmod", ((0, "path"),), None),
    (os, "chown", ((0, "path"),), None),
    (os, "lchown", ((0, "path"),), None),
    (os, "chflags", ((0, "path"),), None),
    (os, "lchflags", ((0, "path"),), None),
    (os, "mkfifo", ((0, "path"),), None),
    (os, "mknod", ((0, "path"),), None),
    (os, "link", ((1, "dst"),), None),
    (os, "symlink", ((1, "dst"),), None),
    (shutil, "rmtree", ((0, "path"),), None),
    (shutil, "move", ((0, "src"), (1, "dst")), None),
    (shutil, "copytree", ((1, "dst"),), None),
)


# ------------------------------------------------------------------ tests ---


def _hook_test_results() -> None:
    import unittest

    real_run = unittest.TestCase.run
    if getattr(real_run, _MARK, False):
        return

    def run(self, result=None):
        start = len(_blocked)
        outcome = real_run(self, result)
        tried = _blocked[start:]
        if tried and result is not None:
            message = (
                "单元测试动到了真的电脑（已拦下，没有真的执行）。"
                "请在测试里 mock 掉，或改用假的物件：\n  " + "\n  ".join(tried[:20])
            )
            try:
                raise RealPcTouched(message)
            except RealPcTouched:
                result.addFailure(self, sys.exc_info())
        return outcome

    setattr(run, _MARK, True)
    unittest.TestCase.run = run


def install(force: bool = False) -> bool:
    """Put the stand-ins in place; only in a unit-test process.  True when on."""
    global _installed
    if _installed:
        return True
    if not force and not unit_test_process():
        return False
    _protected_roots[:] = protected_roots()
    _guard_win32()
    _guard_processes()
    _guard_files()
    _hook_test_results()
    os.environ[CHILD_ENV] = "1"
    _installed = True
    return True
