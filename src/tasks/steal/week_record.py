"""Which steal NPCs the game already showed done this game week (per account).

Written only after the game itself showed it: every steal card on the NPC has
its time (stolen now or before).  跑图时顺便偷窃 (Leo 2026-12-06 「跑圖結合偷竊」)
reads it so the catch-up after the map run only visits the NPCs left, and
the next days of the week do not walk all 13 again.

The game week is the map run's: Monday 08:00 (UTC+8).  Live 4K 2026-12-06
(Sunday): at 15:09 the used cards showed 「16:50」 left = Monday 08:00.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from src.compat.safe_json import write_text_atomic
from src.tasks.map_trade.progress import UTC_PLUS_8, weekly_cycle_key
from src.utils import accounts

DEFAULT_PATH = Path("configs") / "steal_week.json"


def _path() -> Path:
    return Path(accounts.scoped(DEFAULT_PATH))


def _week(now: datetime | None) -> str:
    return weekly_cycle_key(now or datetime.now(UTC_PLUS_8))


def done_names(now: datetime | None = None, path: Path | None = None) -> set[str]:
    try:
        raw = json.loads((path or _path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(raw, dict) or raw.get("week") != _week(now):
        return set()
    return {str(name) for name in raw.get("done", ()) if isinstance(name, str)}


def mark_done(name: str, now: datetime | None = None, path: Path | None = None) -> None:
    mark_done_many((name,), now, path)


def mark_done_many(names, now: datetime | None = None, path: Path | None = None) -> None:
    """``names`` done this week (week_check.py: the rest after two cartridges
    showed the week stolen elsewhere).  Nothing to add writes nothing."""
    target = path or _path()
    known = done_names(now, target)
    names = known | {str(name) for name in names}
    if names == known and target.exists():
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(
            target,
            json.dumps({"week": _week(now), "done": sorted(names)}, ensure_ascii=False),
        )
    except OSError:
        pass  # only a shortcut for the catch-up: the game decides anyway
