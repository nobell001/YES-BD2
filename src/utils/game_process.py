"""Whether the game runs on this Windows session.

Used to tell a game that closed by itself (闪退) from a page the tool could
not read, to open the game before a run when it is closed, and to close it
after a clean 一键日常 when the player asked for that.
"""

from __future__ import annotations

import ctypes
import os
import time

from src.compat import real_pc_guard
from src.game_path import get_game_exe_names

CLOSE_WAIT_SECONDS = 15.0


def _game_processes() -> list | None:
    return _session_processes(get_game_exe_names())


def launcher_running() -> bool | None:
    from src.game_path import get_launcher_exe_names

    found = _session_processes(get_launcher_exe_names())
    return None if found is None else bool(found)


def _session_processes(exe_names) -> list | None:
    """The game's processes on this Windows session; None when it cannot tell."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        session_of = ctypes.windll.kernel32.ProcessIdToSessionId
    except AttributeError:
        return None
    names = {name.lower() for name in exe_names}
    own = ctypes.c_ulong(0)
    if not session_of(os.getpid(), ctypes.byref(own)):
        return None
    found = []
    for process in psutil.process_iter(["pid", "name"]):
        if (process.info.get("name") or "").lower() not in names:
            continue
        session = ctypes.c_ulong(0)
        if not session_of(process.info["pid"], ctypes.byref(session)):
            return None
        if session.value == own.value:
            found.append(process)
    return found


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


def close_game(
    wait: float = CLOSE_WAIT_SECONDS, *, expected_pids: frozenset[int] | None = None
) -> bool:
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
    if expected_pids is not None and pids != expected_pids:
        return False
    try:
        # 跑的时候静音: Windows remembers a mute for the game's next start.
        from src.utils import game_sound

        game_sound.before_close(pids)
    except Exception:
        pass
    if not _press_alt_f4(pids):
        return game_running() is False
    if expected_pids is not None:
        # Windows may allow SC_CLOSE but deny a wait handle to the game.
        # Observe session membership instead, including a replacement process.
        deadline = time.monotonic() + wait
        while True:
            running = game_running()
            if running is False:
                return True
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            time.sleep(min(0.25, left))
    _gone, alive = psutil.wait_procs(found, timeout=wait)
    return not alive
