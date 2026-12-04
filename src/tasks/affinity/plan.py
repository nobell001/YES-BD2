"""Which costumes the 亲密度谈心 task opens (Leo 2026-10-21).

- LV20, not remembered as finished: talked until 谈心记录 15/15 (no daily
  limit at LV20), then remembered and never opened again.
- Below LV20: one talk per costume a day, 「今日剩余谈心次数」 (3) in all.
  Costumes whose answers are in the bank come first (souseha lags behind
  new costumes; Leo agreed 02:11Z), costumes found locked (LV15, or LV10
  on new costumes, until the potential is released) after them: a locked
  talk gives no affinity, only a 谈心记录 entry.  So among the locked ones
  those with 谈心记录 under 15/15 go first and those at 15/15 last: a
  talk there gives nothing at all (player via Leo 2026-11-30: new LV10
  costumes were left at a few talks while LV15 ones at 15/15 were talked
  again every day).
- A remembered lock can be lifted by hand at any time (觉醒 at LV10, 潜力释放
  at LV15; player via Leo 2026-12-04).  The list shows it for free once the
  costume has gained affinity (a level above the one the lock was seen at,
  or more than 0%: a locked costume gains none) (``unlocked_on_list``).
  Nothing is opened only to look (Leo 2026-12-04 「每日三次 把該談的談完
  後面不檢查也不要緊」): a locked costume's panel is read when its turn
  comes with talks left, and the panel wins then.
- A card whose level is not read is not owned (Leo 02:12Z): never opened.
- A card marked 「未拥有」 (greyed, still 「LV.1 (0%)」) is never opened
  either (Leo 2026-10-28 「看到未擁有就不要點 純浪費時間」).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.tasks.affinity.answers import find_costume
from src.tasks.affinity.record import TalkRecord
from src.tasks.affinity.screen import MAX_LEVEL, RECORD_FULL, Card

# How much a below-LV20 talk is worth, best first.
OPEN = 0  # affinity rises
LOCKED = 1  # locked: only 谈心记录 rises (or its count not seen yet)
LOCKED_FULL = 2  # locked and 谈心记录 15/15: the talk gives nothing


def tier(key: str, record: TalkRecord) -> int:
    """The worth of a talk on a costume from what was last seen of it."""
    if key not in record.locked:
        return OPEN
    seen = record.records.get(key)
    return LOCKED_FULL if seen is not None and seen >= RECORD_FULL else LOCKED


def unlocked_on_list(cards: list[Card], record: TalkRecord) -> list[Card]:
    """Remembered-locked costumes the list shows have gained affinity since:
    a level above the one the lock was seen at, or more than 0%."""
    found = []
    for card in cards:
        if card.key not in record.locked or card.level is None or not card.owned:
            continue
        seen_at = record.locked_level.get(card.key)
        if (card.percent or 0) > 0 or (seen_at is not None and card.level > seen_at):
            found.append(card)
    return found


def daily_order(
    cards: list[Card], record: TalkRecord, looked: set[str] | None = None
) -> list[Card]:
    """Below-LV20 costumes, best talk first; known answers first within a tier.

    ``looked``: the costumes whose panel was seen this run; a remembered lock
    not among them may have been lifted by hand, so it goes first among the
    rest to be opened (Leo 2026-12-04)."""

    def worth(card: Card) -> int:
        if looked is not None and card.key not in looked:
            return OPEN
        return tier(card.key, record)

    return sorted(
        cards,
        key=lambda c: (worth(c), find_costume(c.costume, c.character) is None),
    )


@dataclass(frozen=True)
class Plan:
    finish: list[Card]  # LV20 to talk up to 15/15
    daily: list[Card]  # below LV20, best first
    talks_left: int | None  # 今日剩余谈心次数, None when not read


def make_plan(cards: list[Card], record: TalkRecord, today: str, talks_left: int | None) -> Plan:
    seen = set()
    unique = []
    for card in cards:
        if card.key not in seen and card.level is not None and card.owned:
            seen.add(card.key)
            unique.append(card)
    finish = [c for c in unique if c.level >= MAX_LEVEL and c.key not in record.done]
    talked = record.talked_today(today)
    daily = []
    if talks_left is None or talks_left > 0:
        below = [c for c in unique if c.level < MAX_LEVEL and c.key not in talked]
        daily = daily_order(below, record)
    return Plan(finish=finish, daily=daily, talks_left=talks_left)
