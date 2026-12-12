"""How long a run sleeps for a fixed time, and where (Leo 2026-12-12 優化 4).

About 350 presses wait a fixed 0.5-2 s afterwards (``after_sleep``), and
other steps call ``sleep`` directly; many of those screens were ready long
before (Leo 2026-10-10 「不要有已經判斷到 又空等的情況」).  Before any of them
changes, this only measures: every task sleep is added to the place in the
tool's code that asked for it, and each 一键日常 item logs one line with its
total and the places that slept the most.  Nothing about the run changes.

Sleeps inside the wait for the player's mouse are not counted (the player's
time, not the tool's).
"""

from __future__ import annotations

import sys
import threading
from collections import defaultdict

# Files whose functions only pass a sleep on (the press helpers): the place
# that asked is further up.
PASS_ON_FILES = ("BaseBD2Task.py", "task_vision_mixin.py")
# Sleeps from inside these functions are not the tool's fixed waits.
NOT_COUNTED_FUNCTIONS = ("_wait_player_mouse",)
TOP_PLACES = 5

_lock = threading.Lock()
# thread id -> {place: [count, seconds]}
_tallies: dict[int, dict[str, list]] = {}


def begin() -> None:
    """Start counting the calling thread's sleeps."""
    with _lock:
        _tallies[threading.get_ident()] = defaultdict(lambda: [0, 0.0])


def end() -> dict[str, list] | None:
    """Stop counting; what was counted, or None when nothing was started."""
    with _lock:
        return _tallies.pop(threading.get_ident(), None)


def place(frame) -> str | None:
    """「navigator.py:2210」 for the tool's code that asked for this sleep, or
    None when it is not counted.  A press helper's own line is followed by
    the line that called it."""
    found = []
    while frame is not None:
        code = frame.f_code
        if code.co_name in NOT_COUNTED_FUNCTIONS:
            return None
        path = code.co_filename.replace("\\", "/")
        if "/src/" in path:
            name = path.rsplit("/", 1)[-1]
            if name not in PASS_ON_FILES:
                found.append(f"{name}:{frame.f_lineno}")
                if len(found) == 2:
                    break
        frame = frame.f_back
    if not found:
        return None
    return " ← ".join(found)


def note(seconds: float, frame=None) -> None:
    """A task slept ``seconds``; ``frame`` is where (default: the caller's caller)."""
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return
    if seconds <= 0:
        return
    with _lock:
        tally = _tallies.get(threading.get_ident())
    if tally is None:
        return
    where = place(frame if frame is not None else sys._getframe(2))
    if where is None:
        return
    with _lock:
        entry = tally[where]
        entry[0] += 1
        entry[1] += seconds


def summary(tally: dict[str, list] | None, top: int = TOP_PLACES) -> str:
    """One line: the total, then the places that slept the most."""
    if not tally:
        return "固定等待共 0 秒。"
    total = sum(seconds for _count, seconds in tally.values())
    count = sum(count for count, _seconds in tally.values())
    places = sorted(tally.items(), key=lambda item: item[1][1], reverse=True)[:top]
    listed = "；".join(f"{where} ×{n} 共 {seconds:.1f} 秒" for where, (n, seconds) in places)
    return f"固定等待共 {total:.1f} 秒（{count} 次）；最多：{listed}。"
