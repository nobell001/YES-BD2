"""How much a piece is worth to us on each board of 死魂之盘.

The numbers in data/worths.json come from the battle model (fight.py): what
one more copy of the unit, at +0 and at +3, did for typical boards against
that board's enemies (tools/soul_wager_worths.py).  They pick what is looked
at; what is bought is then fought out by judge.py where the enemies are known.

One unit at a time misses the teams that only win together.  A board's
``core`` in data/season.json names the few cheap units its hard stages are
won with; the planner takes those wherever the shop shows them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from src.tasks.soul_wager.items import Item
from src.tasks.soul_wager.teams import season

WORTHS = Path(__file__).resolve().parent / "data" / "worths.json"
SCALE = 25.0  # one point of the battle model's score, in the planner's worths
KEEP_LEAST = 12.0  # a unit worth this much is reserved when the coins are short
LEARNED_LEVEL = 3


@dataclass(frozen=True)
class Build:
    worths: Mapping[int, tuple[float, float]] = field(default_factory=dict)  # item id -> +0, +3
    repeat: float = 0.8  # each further copy is worth this much of the last
    core: Mapping[int, int] = field(default_factory=dict)  # item id -> copies the board is won with

    def value(self, item: Item, level: int = 0) -> float:
        if not item.is_unit:
            return 0.0
        fresh, raised = self.worths.get(item.id, (0.0, 0.0))
        return SCALE * (fresh + (raised - fresh) * level / LEARNED_LEVEL)

    def keeps(self, item: Item) -> bool:
        return self.value(item) >= KEEP_LEAST


@lru_cache(maxsize=None)
def build_for(board: str) -> Build:
    """``board`` as teams.closest_board gives it; without numbers of its own
    it is played like the last one that has them."""
    known = json.loads(WORTHS.read_text(encoding="utf-8"))
    rows = known.get(board) or known[list(known)[-1]]
    core = season()["boards"].get(board, {}).get("core", {})
    return Build(
        {int(key): tuple(two) for key, two in rows.items()},
        core={int(key): int(copies) for key, copies in core.items()},
    )
