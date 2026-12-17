"""Tell from the game, before walking to all 13, that this week's steals are done.

Leo 2026-12-16 「你找有甚麼好方法可以判斷是否偷竊過 你找偷過的人可能是我在別台電腦做過」:
2K 桌面分身 v0.5.52 一键日常 walked to all 13 NPCs after the map run (22:53-23:03,
9 min 44 s) and every one showed 「本周已经偷完」.  The week record
(week_record.py) is per PC: steals made on another PC (or by hand) are not in
it.

The game keeps no list of who was stolen this week: a used card's 「N天/HH:MM」
is the time to Monday 08:00, the same on every NPC; the area map marks no
steal NPC; the Q talent list has no 偷窃.  Only the NPC's own panel tells.  So
the run looks at two NPCs of different cartridges first (the first on the
list, then the last): both with every steal card used and none stolen by this
run means the whole week was stolen somewhere else, and the rest are not
walked to (they are written to the week record).  Any NPC with a free steal
card means not done: the run goes on as before.  An NPC not reached says
nothing either way.
"""

from __future__ import annotations

# Cartridges whose NPC showed done before the run calls the week done.
CARDS_TO_DECIDE = 2


def skip_note(evidence: str, skipped: int) -> str:
    """Leo 2026-12-16: say it plainly 「已抽查兩位npc已偷竊過，判定本週已偷竊完，所以跳過」
    (the 繁中 tool shows it through OpenCC like every message)."""
    note = f"已抽查两位 NPC（{evidence}）都已偷窃过，判定本周已偷窃完"
    if skipped:
        note += f"，所以跳过其余 {skipped} 位"
    return note


def week_done_here(outcome) -> bool:
    """The panel showed every steal card used and this run stole nothing."""
    return bool(outcome.done and not outcome.stolen and not outcome.had_free)


def free_seen(outcome) -> bool:
    """A steal card was free on him (stolen now, or could have been)."""
    return bool(outcome.stolen or outcome.had_free)


class WeekDoneCheck:
    """One per run (a map run's town visits and its catch-up share one)."""

    def __init__(self) -> None:
        self.done_seen: list = []  # StealTarget
        self.free = False
        self.decided = False

    @property
    def cards(self) -> set[str]:
        return {target.card_id for target in self.done_seen}

    def note(self, outcome) -> bool:
        """Count one NPC; True once the week counts as done (the first time)."""
        if self.free or self.decided:
            return False
        if free_seen(outcome):
            self.free = True
            return False
        if week_done_here(outcome):
            self.done_seen.append(outcome.target)
            if len(self.cards) >= CARDS_TO_DECIDE:
                self.decided = True
                return True
        return False

    @property
    def wants_other_card(self) -> bool:
        """One cartridge's NPC showed done: look at another cartridge next."""
        return not self.free and not self.decided and len(self.cards) == 1

    def evidence(self) -> str:
        return "、".join(target.label for target in self.done_seen)


def next_probe(order: list, check: WeekDoneCheck) -> list:
    """``order`` with the last NPC of another cartridge first, when the check
    wants one (the other PC steals in the same order: its last one done means
    it got through the list)."""
    if not check.wants_other_card:
        return order
    seen = check.cards
    for index in range(len(order) - 1, -1, -1):
        if order[index].card_id not in seen:
            return [order[index], *order[:index], *order[index + 1 :]]
    return order
