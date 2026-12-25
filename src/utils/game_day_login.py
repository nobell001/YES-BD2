"""Whether the open game is still on yesterday's counts.

The game reads the day's counts when it logs in.  Left open over the 08:00
reset it goes on showing yesterday's: 2K 桌面分身, 2026-12-25, game open since
02:08: at 08:08 and 08:30 格鲁Talk still said 今日剩余相遇 0 and 快速狩猎 had
免费米饭 0/90 and 免费火把 0/120.  A new login turned them into 3, 90/90 and
120/120.  Every item then found 「nothing left to do」 and was counted as done.

The day counter of 主页's 付费商店 moves on by itself, so it proves nothing:
only the time of the login does.  That is the time of the game process, or a
later login from the title screen that the auto-login saw (``note_login``).
"""

from __future__ import annotations

import time

from src.utils import game_process

OLD_DAY_WHY = "游戏是早上 8 点前打开的，次数可能还是昨天的，关掉游戏重开再跑"

_login: tuple[frozenset[int], float] | None = None


def note_login(at: float | None = None) -> None:
    """The auto-login went in from the title screen at ``at`` (time.time())."""
    global _login
    opened = game_process.game_opened()
    if opened and opened[0]:
        _login = (opened[0], time.time() if at is None else float(at))


def reset() -> None:
    global _login
    _login = None


def opening_on_old_day(now: float | None = None) -> tuple[frozenset[int], float] | None:
    """(the game's pids, today's 08:00) when the open game last logged in
    before today's 08:00; None when it did not, or when it cannot be told."""
    from src.tasks.run_history import day_start_ts

    opened = game_process.game_opened()
    if not opened or not opened[0] or opened[1] is None:
        return None
    pids, started = opened
    today = day_start_ts(now)
    if started >= today:
        return None
    if _login is not None and _login[0] == pids and _login[1] >= today:
        return None
    return pids, today


def on_old_day(now: float | None = None) -> bool:
    return opening_on_old_day(now) is not None
