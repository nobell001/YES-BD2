"""What the 亲密度谈心 task remembers per account (configs/affinity_talk.json).

Leo 2026-10-21: a costume at LV20 with 谈心记录 15/15 is finished for good;
its name is kept so it is never opened again (costumes keep growing:
「進度完成的就不要再一個一個點進去浪費時間」).  Costumes below LV20 talked
today are kept with the game day (08:00 UTC+8), so a second run the same
day does not open them again.  Costumes found locked at LV15 are kept too:
they are talked last, and each costume's last seen 谈心记录 count, so a
locked costume at 15/15 waits behind one that still has talks to record
(player via Leo 2026-11-30).  A remembered lock is only what was last
seen: the player can awaken the costume or release its potential by hand at
any time (player via Leo 2026-12-04).  So the level the lock was seen at is
kept too: once the list shows the costume has gained affinity since, the
lock is forgotten without opening it (plan.unlocked_on_list), and a panel
opened for a talk always wins.  A broken or missing file only means opening
a few costumes again.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from src.compat.safe_json import read_text_retrying, write_text_atomic
from src.tasks.run_history import day_start_ts, game_day_key

RECORD_PATH = Path("configs") / "affinity_talk.json"


def game_day() -> str:
    return game_day_key(day_start_ts())


@dataclass
class TalkRecord:
    done: set[str] = field(default_factory=set)
    locked: set[str] = field(default_factory=set)
    day: str = ""
    talked: set[str] = field(default_factory=set)
    records: dict[str, int] = field(default_factory=dict)  # 谈心记录 n last seen
    locked_level: dict[str, int] = field(default_factory=dict)  # level the lock was seen at

    def talked_today(self, today: str) -> set[str]:
        return self.talked if self.day == today else set()

    def mark_talked(self, key: str, today: str) -> None:
        if self.day != today:
            self.day, self.talked = today, set()
        self.talked.add(key)

    def unlock(self, key: str) -> None:
        self.locked.discard(key)
        self.locked_level.pop(key, None)


def record_path() -> Path:
    from src.utils import accounts, test_run

    path = Path(accounts.scoped(RECORD_PATH))
    return test_run.scratch() / path if test_run.active() else path


def load(path: Path | None = None) -> TalkRecord:
    path = record_path() if path is None else path
    try:
        data = json.loads(read_text_retrying(path))
    except (OSError, ValueError):
        return TalkRecord()
    if not isinstance(data, dict):
        return TalkRecord()

    def keys(name: str) -> set[str]:
        value = data.get(name)
        return {str(v) for v in value} if isinstance(value, list) else set()

    def numbers(name: str) -> dict[str, int]:
        found = {}
        raw = data.get(name)
        if isinstance(raw, dict):
            for key, value in raw.items():
                if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 99:
                    found[str(key)] = value
        return found

    return TalkRecord(
        records=numbers("records"),
        done=keys("done"),
        locked=keys("locked"),
        day=str(data.get("day", "") or ""),
        talked=keys("talked"),
        locked_level=numbers("locked_level"),
    )


def _locked_only(values: dict, locked: set[str]) -> dict:
    return {k: v for k, v in sorted(values.items()) if k in locked}


def save(record: TalkRecord, path: Path | None = None) -> bool:
    path = record_path() if path is None else path
    data = {
        "done": sorted(record.done),
        "locked": sorted(record.locked),
        "day": record.day,
        "talked": sorted(record.talked),
        "records": dict(sorted(record.records.items())),
        # Only locked costumes need it.
        "locked_level": _locked_only(record.locked_level, record.locked),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=1))
    except OSError:
        return False
    return True
