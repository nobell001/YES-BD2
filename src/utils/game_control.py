"""Can the tool control the open game window at all?

YES-BD2 #123 (v0.5.45 and v0.5.49, Windows 11 26300, 2026-12-14/15): the game
stood on 主页 and the tool was connected to its window, but Windows refused
the tool everything: WGC CreateForWindow 0x80070005, SetWindowPos 5,
SetCursorPos 232 / 0.  Every start ended in 「游戏没开」 or a press that
failed.  #831 took it for an elevated game with a tool that is not; the
player then checked the tool WAS elevated, and a game the tool opened itself
(15:23, new window) was refused the same way, as was opening the tool's own
log folder.  So the tool's own process was the restricted one.  Why is not
known.

``control_refused`` therefore asks Windows instead of guessing the reason:
a SetWindowPos that changes nothing.  Error 5 means no click or key of the
tool gets through either.  ``facts`` puts into the log what the next such
report needs to find the reason (no user names).
"""

from __future__ import annotations

import os

from src.utils import player_fix

ERROR_ACCESS_DENIED = 5
TOKEN_ELEVATION_TYPE = 18
TOKEN_INTEGRITY_LEVEL = 25
TOKEN_IS_APP_CONTAINER = 29

CONTROL_REFUSED_MESSAGE = player_fix.mark(
    "Windows 不让 YES-BD2 操作现在这个游戏窗口，点击和按键都会被挡掉。"
    "请完全关掉 YES-BD2，再从桌面图标重新打开（不要从别的程序里启动）；还是这样就重新开机再试。"
    "要照样跑，就再按一次开始"
)

# The game windows a start was already refused for: the next press starts
# anyway, so a wrong answer here can never lock the player out.
_told: set[int] = set()


def game_window() -> int | None:
    """The game's visible top-level window on this desktop."""
    from src.utils import game_process

    try:
        import win32gui
        import win32process
    except ImportError:
        return None
    pids = {process.pid for process in game_process._game_processes() or ()}
    if not pids:
        return None
    found: list[int] = []

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            found.append(((right - left) * (bottom - top), hwnd))

    win32gui.EnumWindows(visit, None)
    return max(found)[1] if found else None


def control_refused(hwnd: int) -> bool:
    """Windows answers 「拒绝访问」 to a change of ``hwnd`` that changes nothing.

    Any other error, and a game that does not answer (the call would wait for
    it), is "cannot tell": False."""
    import ctypes

    import pywintypes
    import win32con
    import win32gui

    if ctypes.windll.user32.IsHungAppWindow(hwnd):
        return False
    flags = (
        win32con.SWP_NOMOVE
        | win32con.SWP_NOSIZE
        | win32con.SWP_NOZORDER
        | win32con.SWP_NOOWNERZORDER
        | win32con.SWP_NOACTIVATE
    )
    try:
        win32gui.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
    except pywintypes.error as exc:
        return getattr(exc, "winerror", None) == ERROR_ACCESS_DENIED
    return False


def start_refusal() -> str | None:
    """Why this press of 开始 should not start, None to go on.  Said once per
    game window; the facts go to the log each time."""
    hwnd = game_window()
    if hwnd is None or not control_refused(hwnd):
        return None
    _log(f"Windows refuses control of the game window {hwnd}: {facts(hwnd)}")
    if hwnd in _told:
        return None
    _told.add(hwnd)
    return CONTROL_REFUSED_MESSAGE


def _log(line: str) -> None:
    from ok import Logger

    Logger.get_logger(__name__).warning(line)


def facts(hwnd: int) -> str:
    """「admin=True; integrity=12288; …」 for the log; 「?」 for what Windows
    will not say.  Only yes/no for accounts, never their names."""
    asked = {
        "admin": _admin,
        "elevation_type": lambda: _own_number(TOKEN_ELEVATION_TYPE),
        "integrity": _integrity,
        "restricted": _restricted,
        "app_container": lambda: _own_number(TOKEN_IS_APP_CONTAINER),
        "in_job": _in_job,
        "session": lambda: _session(os.getpid()),
        "game_session": lambda: _session(_pid_of(hwnd)),
        "same_user_as_desktop": _same_user_as_desktop,
        "started_by": _started_by,
    }
    said = []
    for name, ask in asked.items():
        try:
            value = ask()
        except Exception as exc:
            value = f"? ({type(exc).__name__} {getattr(exc, 'winerror', '')})".replace(" )", ")")
        said.append(f"{name}={value}")
    return "; ".join(said)


def _admin() -> bool:
    from src.utils import game_process

    return game_process._tool_is_admin()


def _own_token():
    import win32api
    import win32con
    import win32security

    return win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)


def _own_number(kind: int) -> int | None:
    # ctypes: pywin32 does not know TokenIsAppContainer (NotImplementedError,
    # 2K 2026-12-22).
    from src.utils import game_process

    return game_process.token_number(os.getpid(), kind)


def _integrity() -> int:
    """8192 medium, 12288 high, 16384 system."""
    import win32security

    sid = win32security.GetTokenInformation(_own_token(), TOKEN_INTEGRITY_LEVEL)[0]
    return sid.GetSubAuthority(sid.GetSubAuthorityCount() - 1)


def _restricted() -> bool:
    import win32security

    return bool(win32security.IsTokenRestricted(_own_token()))


def _in_job() -> bool:
    import win32api
    import win32job

    return bool(win32job.IsProcessInJob(win32api.GetCurrentProcess(), None))


def _session(pid: int) -> int:
    import win32ts

    return win32ts.ProcessIdToSessionId(pid)


def _pid_of(hwnd: int) -> int:
    import win32process

    return win32process.GetWindowThreadProcessId(hwnd)[1]


def _same_user_as_desktop() -> bool:
    """The tool runs as the account whose desktop this is (the shell's)."""
    import ctypes

    import psutil

    # pywin32 has no GetShellWindow.
    get_shell_window = ctypes.windll.user32.GetShellWindow
    get_shell_window.restype = ctypes.c_void_p
    shell = _pid_of(get_shell_window())
    return psutil.Process(shell).username() == psutil.Process().username()


def _started_by() -> str:
    import psutil

    return " < ".join(process.name() for process in psutil.Process().parents()[:4]) or "gone"
