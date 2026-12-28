"""The game in the 桌面分身 froze when the clone's connection dropped.

The clone is a Remote Desktop session of this PC to itself.  When that
connection drops (2K 2026-12-24 13:03: Windows' own timeout 0x8007274C) the
viewer connects again within seconds and the clone's desktop draws on, but the
game does not: measured on the 2K PC the same night, in every drop with the
game open (its threads stop at the disconnect, the window is 「没有响应」 and
stays so; front, resize, minimise, a display mode change and a second
reconnect do nothing, Alt+F4 neither).  Without the game a drop does no harm,
and a game opened after it runs normally.  So the only way on is to end that
game and open it again.

``FrozenGameWatch`` ends it only when both are true, so a game that is just
busy (loading, 5 s without an answer) is never touched:

* the clone's session was disconnected after this game had started;
* its window went 「没有响应」 within ``UNHARMED_SECONDS`` of the reconnect and
  has been so for ``STUCK_SECONDS`` without a break.

It runs on a thread of its own: the calls that bring the game to front wait
for a frozen window, so the tool's window thread and the run stand still with
it until the game is gone (13:03: the tool's log stopped 10 s after the drop).
Only in the clone; the game on the player's own desktop is never ended.
"""

from __future__ import annotations

import ctypes
import threading
import time
from typing import NamedTuple

from src.utils.wait_limits import STUCK_SECONDS

LOOK_SECONDS = 1.0
# The window is 「没有响应」 about 2 s after the reconnect.  A game that has
# answered this long came through that drop; what it does later is no freeze
# of this kind.
UNHARMED_SECONDS = 60.0
WTS_CURRENT_SESSION = 0xFFFFFFFF
WTS_SESSION_INFO = 24  # WTS_INFO_CLASS.WTSSessionInfo
WTS_DISCONNECTED = 4  # WTS_CONNECTSTATE_CLASS.WTSDisconnected
FILETIME_UNIX_EPOCH = 116444736000000000


class FrozenGame(NamedTuple):
    pid: int
    started: float  # time.time() when its process started


class _WtsInfo(ctypes.Structure):
    """WTSINFOW"""

    _fields_ = [
        ("state", ctypes.c_uint32),
        ("session", ctypes.c_uint32),
        ("counters", ctypes.c_uint32 * 6),
        ("station", ctypes.c_uint16 * 32),
        ("domain", ctypes.c_uint16 * 17),
        ("user", ctypes.c_uint16 * 21),
        ("connect_time", ctypes.c_int64),
        ("disconnect_time", ctypes.c_int64),
        ("last_input_time", ctypes.c_int64),
        ("logon_time", ctypes.c_int64),
        ("current_time", ctypes.c_int64),
    ]


def session_state() -> tuple[bool, float | None] | None:
    """(this session is disconnected now, ``time.time()`` of its last
    disconnect or None); None when Windows will not say."""
    try:
        wtsapi32 = ctypes.windll.wtsapi32
    except AttributeError:
        return None
    pointer = ctypes.c_void_p()
    size = ctypes.c_ulong(0)
    try:
        if not wtsapi32.WTSQuerySessionInformationW(
            None, WTS_CURRENT_SESSION, WTS_SESSION_INFO, ctypes.byref(pointer), ctypes.byref(size)
        ):
            return None
    except OSError:
        return None
    try:
        if size.value < ctypes.sizeof(_WtsInfo):
            return None
        info = ctypes.cast(pointer, ctypes.POINTER(_WtsInfo)).contents
        return info.state == WTS_DISCONNECTED, _unix_time(info.disconnect_time)
    finally:
        wtsapi32.WTSFreeMemory(pointer)


def just_dropped(seconds: float = STUCK_SECONDS) -> bool:
    """This session is disconnected, or was within the last ``seconds``."""
    state = session_state()
    if state is None:
        return False
    disconnected, last = state
    return disconnected or (last is not None and 0 <= time.time() - last <= seconds)


def _unix_time(filetime: int) -> float | None:
    if filetime <= FILETIME_UNIX_EPOCH:
        return None
    return (filetime - FILETIME_UNIX_EPOCH) / 1e7


def hung_game() -> FrozenGame | None:
    """The game of this session whose main window is 「没有响应」."""
    from src.utils import game_process

    processes = {process.pid: process for process in game_process._game_processes() or ()}
    if not processes:
        return None
    import win32gui
    import win32process

    hung: list[int] = []
    is_hung = ctypes.windll.user32.IsHungAppWindow

    def visit(hwnd, _):
        if win32gui.GetClassName(hwnd) != "UnityWndClass":
            return
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        if pid in processes and is_hung(hwnd):
            hung.append(pid)

    win32gui.EnumWindows(visit, None)
    if not hung:
        return None
    return FrozenGame(hung[0], float(processes[hung[0]].create_time()))


class FrozenGameWatch:
    """``look`` once a second; the frozen game once it is proven, else None."""

    def __init__(self, state=session_state, hung=hung_game, clock=time.monotonic, now=time.time):
        self._state = state
        self._hung = hung
        self._clock = clock
        self._now = now
        self.dropped_at: float | None = None
        self._unharmed_by: float | None = None  # the drop the game came through
        self._answers_since: float | None = None
        self._game: FrozenGame | None = None
        self._since = 0.0

    def look(self) -> FrozenGame | None:
        state = self._state()
        if state is not None:
            disconnected, last = state
            if disconnected:
                self.dropped_at = self._now()
                self._game = self._answers_since = None
                return None
            if last is not None and last > (self.dropped_at or 0.0):
                self.dropped_at = last
                self._game = self._answers_since = None
        if self.dropped_at is None or self.dropped_at == self._unharmed_by:
            return None
        game = self._hung()
        clock = self._clock()
        if game is None or self.dropped_at < game.started:
            self._game = None
            if self._answers_since is None:
                self._answers_since = clock
            elif clock - self._answers_since >= UNHARMED_SECONDS:
                self._unharmed_by = self.dropped_at
            return None
        self._answers_since = None
        if game != self._game:
            self._game, self._since = game, clock
            return None
        return game if clock - self._since >= STUCK_SECONDS else None


def watch(on_look, on_frozen, ended, log, watch_=None, sleep=time.sleep) -> None:
    """The thread's loop.  ``on_look()`` every time; for a frozen game
    ``on_frozen(game, dropped_at)`` notes what was running, then the game is
    ended and ``ended(gone)`` told whether it is really gone.  One that cannot
    be ended is tried once only."""
    from src.utils import game_process

    watch_ = watch_ or FrozenGameWatch()
    left: set[FrozenGame] = set()
    failed = ""
    while True:
        try:
            on_look()
            game = watch_.look()
            if game is not None and game not in left:
                on_frozen(game, watch_.dropped_at)
                gone = game_process.end_frozen_game(game.pid)
                if not gone:
                    left.add(game)
                ended(gone)
            failed = ""
        except Exception as exc:
            if repr(exc) != failed:  # once, not every second
                failed = repr(exc)
                log(f"clone: the frozen-game watch failed ({failed})")
        sleep(LOOK_SECONDS)


def start(on_look, on_frozen, ended, log) -> threading.Thread:
    thread = threading.Thread(
        target=watch, args=(on_look, on_frozen, ended, log), name="clone-frozen-game", daemon=True
    )
    thread.start()
    return thread
