"""The pieces of 死魂之盘, read from data/items.json (BD2DB).

``cells``, ``range`` and ``sockets`` are (x, y) from the piece's anchor cell,
x to the right and y down, before any turn.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "items.json"

UNIT, TILE, GEAR = "unit", "tile", "equipment"
MAX_LEVEL = 5

# The game's own tag numbers, as BD2DB lists them.
SUPPORT, HEAL, CURSE = 3005, 3006, 3007
COOLDOWN = 36
EMPTY_TILE = 999  # the skill counts tiles nobody stands on
ANY_UNIT = frozenset({10, 100})
GRADES = frozenset(range(1, 8))

Cell = tuple[int, int]
NO_STATS = (0.0, 0, 0, 100, 0.0, 0)


@dataclass(frozen=True)
class Item:
    id: int
    kind: str
    name: str  # 简中
    name_tw: str
    name_en: str
    grade: int  # 0 普通 … 5 神话, 6 the 16-coin ones
    price: int
    tags: frozenset[int]
    cells: tuple[Cell, ...]
    range: tuple[tuple[int, int, int], ...] = ()  # x, y, which mark (1 or 2)
    range_tags: frozenset[int] = frozenset()
    sockets: tuple[Cell, ...] = ()
    upgrades: tuple[int, ...] = ()  # coins for +1 … +5
    # +0 … +5 (one entry when they are all the same): seconds between two actions,
    # damage from, to, hit chance %, stamina an action, 1 near / 2 far
    stats: tuple[tuple[float, ...], ...] = ()
    skills: tuple = ()  # likewise: [trigger, conditions, actions] parts, see fight.py
    fits: int = 0  # gear: the tag of the unit it is made for

    @property
    def is_unit(self) -> bool:
        return self.kind == UNIT

    @property
    def is_tile(self) -> bool:
        return self.kind == TILE

    def at(self, level: int) -> tuple[float, ...]:
        return self.stats[min(level, len(self.stats) - 1)] if self.stats else NO_STATS

    def skill(self, level: int) -> list:
        return self.skills[min(level, len(self.skills) - 1)] if self.skills else []

    @property
    def attacks(self) -> bool:
        return self.at(0)[2] > 0

    @property
    def tires(self) -> bool:
        """An attacker that spends the shared stamina."""
        return self.attacks and self.at(0)[4] > 0

    def hit(self, level: int) -> tuple[float, float]:
        """Damage a second when every fight goes on average, and stamina a second."""
        seconds, low, high, chance, stamina, _kind = self.at(level)
        if not high:
            return 0.0, 0.0
        return (low + high) / 2 * chance / 100 / seconds, stamina / seconds

    def counts(self, other: Item) -> bool:
        """Does this one's skill count ``other`` on a marked cell?

        Several tags together narrow it down (an attacker that gives 寒气);
        grades are a choice (传说 or 神话).
        """
        wanted = self.range_tags - ANY_UNIT - {EMPTY_TILE}
        if not wanted:
            return EMPTY_TILE not in self.range_tags
        grades = wanted & GRADES
        if grades and not grades & other.tags:
            return False
        rest = wanted - GRADES
        if any(kind == 2 for *_cell, kind in self.range):
            # Two marks with a tag each; the data does not say which is whose.
            return not rest or bool(rest & other.tags)
        return rest <= other.tags


@lru_cache(maxsize=1)
def all_items() -> dict[int, Item]:
    raw = json.loads(DATA.read_text(encoding="utf-8"))["items"]
    return {
        entry["id"]: Item(
            id=entry["id"],
            kind=entry["kind"],
            name=entry["name"]["cn"],
            name_tw=entry["name"]["tw"],
            name_en=entry["name"]["en"],
            grade=entry["grade"],
            price=entry["price"],
            tags=frozenset(entry["tags"]),
            cells=tuple((x, y) for x, y in entry["cells"]),
            range=tuple((x, y, kind) for x, y, kind in entry.get("range", ())),
            range_tags=frozenset(entry.get("range_tags", ())),
            sockets=tuple((x, y) for x, y in entry.get("sockets", ())),
            upgrades=tuple(entry.get("upgrades", ())),
            stats=tuple(tuple(level) for level in entry.get("stats", ())),
            skills=tuple(entry.get("skills", ())),
            fits=entry.get("fits", 0),
        )
        for entry in raw
    }


def item(item_id: int) -> Item:
    return all_items()[item_id]
