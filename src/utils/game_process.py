"""Whether the game runs on this Windows session.

Used to tell a game that closed by itself (闪退) from a page the tool could
not read, to open the game before a run when it is closed, and to close it
after a clean 一键日常 when the player asked for that.
"""

from __future__ import annotations

import ctypes
import os

from src.utils import player_fix
from src.compat import real_pc_guard
from src.game_path import get_game_exe_names

CLOSE_WAIT_SECONDS = 15.0


def _game_processes() -> list | None:
    """The game's processes on this Windows session; None when it cannot tell."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        session_of = ctypes.windll.kernel32.ProcessIdToSessionId
    except AttributeError:
        return None
    names = {name.lower() for name in get_game_exe_names()}
    own = ctypes.c_ulong(0)
    own_read = session_of(os.getpid(), ctypes.byref(own))
    found = []
    unread = []
    elsewhere = []
    for process in psutil.process_iter(["pid", "name"]):
        if (process.info.get("name") or "").lower() not in names:
            continue
        session = ctypes.c_ulong(0)
        if not own_read or not session_of(process.info["pid"], ctypes.byref(session)):
            unread.append(process)
        elif session.value == own.value:
            found.append(process)
        else:
            elsewhere.append(process)
    if not unread and not elsewhere:
        return found
    # Windows would not say the session of a game process (YES-BD2 #123,
    # 2026-12-14 推測: the game run as administrator, the tool not: WGC and
    # SetWindowPos were refused too).  Dropped, the game counted as closed:
    # 「游戏没开」 for 25 minutes with the game on 主页 and 一键日常 never
    # started.  A second way: a visible window of that process on this
    # desktop (EnumWindows lists only this session's) is this session's game.
    # Still unknown: "cannot tell", never "closed".
    # The same player on v0.5.49 (2026-12-15): still 「游戏没开」 with the
    # window connected, so the two session numbers were read and differed (or
    # the tool's own was not read, which counted as 0).  A window on this
    # desktop is the better proof: it wins over the numbers.
    shown = _pids_with_windows()
    if shown is not None:
        found.extend(process for process in unread + elsewhere if process.pid in shown)
    # An unread one without a window here (yet): maybe this session's game
    # still opening.  One read as another session's is not ours: closed.
    return found or (None if unread else [])


def _pids_with_windows() -> set[int] | None:
    """Processes owning a visible top-level window on this desktop; None when
    it cannot tell."""
    try:
        import win32gui
        import win32process
    except ImportError:
        return None
    pids: set[int] = set()

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            pids.add(win32process.GetWindowThreadProcessId(hwnd)[1])

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        return None
    return pids


TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20  # TOKEN_INFORMATION_CLASS.TokenElevation
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

GAME_ABOVE_TOOL_MESSAGE = player_fix.mark(
    "游戏是用管理员身份打开的，YES-BD2 这次没有管理员权限，点不到游戏、也调不了游戏窗口。"
    "请关掉 YES-BD2 再打开（Windows 问要不要允许时按「是」），或者先关掉游戏，让 YES-BD2 来打开"
)


def _tool_is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return True  # not Windows: nothing to compare


def _process_elevated(pid: int) -> bool | None:
    """The process runs as Administrator; None when Windows will not say."""
    elevated = token_number(pid, TOKEN_ELEVATION)
    return None if elevated is None else bool(elevated)


def token_number(pid: int, kind: int) -> int | None:
    """One number of the process's token; None when Windows will not say."""
    try:
        kernel32 = ctypes.windll.kernel32
        advapi32 = ctypes.windll.advapi32
    except AttributeError:
        return None
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    token = ctypes.c_void_p()
    try:
        if not advapi32.OpenProcessToken(ctypes.c_void_p(handle), TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            value = ctypes.c_ulong(0)
            size = ctypes.c_ulong(0)
            if not advapi32.GetTokenInformation(
                token, kind, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
            ):
                return None
            return int(value.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def game_above_tool() -> bool:
    """The game on this desktop runs as Administrator and the tool does not.

    YES-BD2 #123 (player 12-14, log): the same game window (hwnd 1443054)
    from 12:41 to 15:38.  Under v0.5.43 the tool captured it with WGC and
    resized it; after the auto-update to v0.5.45 (15:05) every start was
    refused by that same window: WGC CreateForWindow 0x80070005,
    SetWindowPos 「拒绝访问」, and the game's session unreadable (「游戏没开」
    for 25 minutes).  The game had been opened by the elevated tool before;
    the updated tool came up without Administrator.  Windows then drops
    every click and key the tool sends to the game (UIPI), so a run there
    only fails: say why instead.

    False when it cannot tell, and on a 桌面分身 (its tool is elevated, and a
    game on the player's desktop is not its game).
    """
    if _tool_is_admin():
        return False
    try:
        import psutil
    except ImportError:
        return False
    names = {name.lower() for name in get_game_exe_names()}
    pids = []
    try:
        for process in psutil.process_iter(["pid", "name"]):
            if (process.info.get("name") or "").lower() in names:
                pids.append(process.info["pid"])
    except Exception:
        return False
    if not pids:
        return False
    shown = _pids_with_windows()
    if not shown:
        return False  # only a game on this desktop counts
    for pid in pids:
        if pid not in shown:
            continue
        # Only Windows' own answer counts (a game it will not say anything
        # about runs as before: a wrong refusal would block every start).
        if _process_elevated(pid):
            return True
    return False


_REAL_GAME_PROCESSES = _game_processes


def game_running() -> bool | None:
    """BrownDust II runs on this Windows session (not only on a 桌面分身).

    None when it cannot tell (no psutil, not Windows).
    """
    found = _game_processes()
    return None if found is None else bool(found)


def game_opened() -> tuple[frozenset[int], float | None] | None:
    """Which game processes run on this Windows session, and since when.

    (pids, earliest start time as ``time.time()``); the time is None when
    Windows would not say.  None when it cannot tell at all (no psutil, not
    Windows).  The auto-login uses it to tell a game the player opened long
    ago from one still opening, and a new opening from the same game.
    """
    found = _game_processes()
    if found is None:
        return None
    pids = frozenset(process.pid for process in found)
    started = []
    for process in found:
        try:
            started.append(float(process.create_time()))
        except Exception:
            # Gone, or access refused: say "not known" rather than guess.
            return pids, None
    return pids, (min(started) if started else None)


def _press_alt_f4(pids: set[int]) -> int:
    """What Alt+F4 does (WM_SYSCOMMAND SC_CLOSE) to each visible game window;
    sent to the window, so it works without the focus and in a 桌面分身."""
    import win32con
    import win32gui
    import win32process

    pressed = []

    def visit(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid in pids:
            win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_CLOSE, 0)
            pressed.append(hwnd)

    win32gui.EnumWindows(visit, None)
    return len(pressed)


def close_game(wait: float = CLOSE_WAIT_SECONDS) -> bool:
    """Close BrownDust II on this Windows session with Alt+F4; True once it is gone.

    Leo 2026-10-20 「關閉就alt+f4就好」: the game is never ended by force; one
    that is still open after ``wait`` (a dialog of its own, say) is left as it
    is and False tells the player to close it.  Only the game on this session:
    a game on the player's own desktop is left alone when this runs in a 桌面分身.
    """
    if _game_processes is _REAL_GAME_PROCESSES and real_pc_guard.refuse(
        "game_process.close_game：会对真的游戏按 Alt+F4（测试没有 mock 掉）"
    ):
        # Only in unit tests (2026-12-05: a test closed Leo's open game).
        return False
    found = _game_processes()
    if not found:
        return found is not None
    import psutil

    pids = {process.pid for process in found}
    try:
        # 跑的时候静音: Windows remembers a mute for the game's next start.
        from src.utils import game_sound

        game_sound.before_close(pids)
    except Exception:
        pass
    if not _press_alt_f4(pids):
        return False
    _gone, alive = psutil.wait_procs(found, timeout=wait)
    return not alive


def end_frozen_game(pid: int, wait: float = CLOSE_WAIT_SECONDS) -> bool:
    """End the game process ``pid`` by force; True once it is gone.

    Only for the game that froze when the 桌面分身's connection dropped
    (clone_frozen_game.py proves it first): that one takes no Alt+F4 (2K
    2026-12-25, still open after 15 s), and until now the player had to close
    the whole clone, which ends it by force too.  Every other close stays
    ``close_game`` (Leo 2026-10-20 「關閉就alt+f4就好」).
    """
    if _game_processes is _REAL_GAME_PROCESSES and real_pc_guard.refuse(
        "game_process.end_frozen_game：会强制结束真的游戏（测试没有 mock 掉）"
    ):
        return False
    import psutil

    found = [process for process in _game_processes() or () if process.pid == pid]
    try:
        # 跑的时候静音: Windows remembers a mute for the game's next start.
        from src.utils import game_sound

        game_sound.before_close({pid})
    except Exception:
        pass
    for process in found:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            return False
    _gone, alive = psutil.wait_procs(found, timeout=wait)
    return not alive
