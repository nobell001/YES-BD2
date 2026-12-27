"""One 死魂之盘 battle, played out in numbers.

A board is worth what it wins, and most of that lies in how the pieces work
together, so the planner lets boards fight before it buys.  The rules come
from the game's own guide pages; the order of things inside one moment (a
block goes before health, 裂伤 raises the cost, a miss still costs stamina)
follows GlupyTerminal's battle engine (MIT, YuuseiP), which was checked
against the game.  Time runs in steps of STEP seconds, and dice are rolled,
so a result is only as good as the number of fights behind it.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

REGEN, HASTE, DRAIN, FOCUS, SP, STRENGTH, COUNTER = range(7)
POISON, FROST, DARK, BLEED = 7, 8, 9, 10
BLOCK = 12
BUFFS, DEBUFFS = range(REGEN, POISON), range(POISON, BLEED + 1)
STACKS = BLEED + 1

STEP = 0.1
STAMINA, STAMINA_BACK = 50.0, 10.0  # a side holds and gets back every second
END_GAME = 20  # seconds; from here both sides are hit every second
# Seconds: nothing outlives the end-game damage that long.  At 200 a boss team
# of 蜥蜴人巢穴 that wins after 210 s counted as beaten (4K clone 2026-12-26).
LONGEST = 400
NEAR = 1
BOTH_MARKS = {1: (), 2: ()}


def end_game(second: int) -> int:
    """What both sides lose in that second."""
    if second < END_GAME:
        return 0
    if second < 48:
        return max(1, second // 3 - 6)
    return math.ceil(1.11 ** (second // 3 + 6))


@dataclass(frozen=True)
class Fighter:
    """A unit on the board, with what its skill counts already looked up."""

    stats: tuple[float, ...]  # as items.Item.stats
    skill: Sequence = ()
    near: dict = field(default_factory=lambda: BOTH_MARKS)  # mark -> indexes of the counted units
    empty: int = 0  # free tiles on its marks
    # from the tile under it
    speed: float = 0.0  # %
    damage: float = 0.0
    saves: float = 0.0  # stamina an action

    @property
    def attacks(self) -> bool:
        return self.stats[2] > 0


@dataclass(frozen=True)
class Team:
    fighters: tuple[Fighter, ...]
    health: int
    block: int = 0
    random_buffs: int = 0


@dataclass(frozen=True)
class Outcome:
    won: bool
    seconds: float
    left: int  # our health at the end, below 0 when lost
    foe_left: int
    health: int  # of either side once the 「战斗开始」 skills are done
    foe_health: int
    foe_low: int  # the lowest their health ever was (they may heal back)
    dealt: int  # to them, by us

    @property
    def score(self) -> float:
        """From -1, never scratched them, over 0, all but won, to 1, not scratched."""
        if self.won:
            return 0.4 + 0.6 * min(1.0, max(0, self.left) / self.health)
        low = min(1.0, max(0, self.foe_low) / self.foe_health)
        # Against a side that heals at once the damage counts too: more of it wins one day.
        undone = self.foe_left / max(1, self.foe_left + self.dealt)
        return -(low + undone) / 2


@dataclass(slots=True)
class _Part:
    count: int  # every so many times
    chance: float
    limit: int
    pay: tuple[int, float] | None
    needs: list
    times: float
    per: list
    targets: list[int]
    foes: bool
    seconds: float
    actions: list
    owner: int
    seen: int = 0
    used: int = 0
    busy: bool = False


class _Side:
    def __init__(self, team: Team, rng: random.Random):
        self.rng = rng
        self.fighters = team.fighters
        self.hp = self.most = team.health
        self.block = team.block
        self.taken = 0.0  # damage, the end-game one left out
        self.stamina = STAMINA
        self.stacks = [0.0] * STACKS
        self.ending: list[tuple[float, str, int, float]] = []
        self.softer = 0.0
        self.stunned = self.safe = -1.0
        size = len(team.fighters)
        self.ready = [0.0] * size
        self.damage = [one.damage for one in team.fighters]
        self.speed = [one.speed / 100 for one in team.fighters]
        self.cost = [max(0.0, one.stats[4] - one.saves) for one in team.fighters]
        self.crit = [0.0] * size
        self.aim = [one.stats[3] / 100 for one in team.fighters]
        self.general, self.stale = 0.0, True
        self.pace: list[tuple[int, float]] = []
        self.start: list[_Part] = []
        self.act: list[list[_Part]] = [[] for _ in range(size)]
        self.hit: list[list[_Part]] = [[] for _ in range(size)]
        self.their_act: list[list[_Part]] = [[] for _ in range(size)]
        self.their_hit: list[list[_Part]] = [[] for _ in range(size)]
        self.always: list[list[_Part]] = [[] for _ in range(size)]
        self.struck: list[tuple[str, _Part]] = []
        self.told: dict[str, list[tuple[int, _Part]]] = {}
        self.watch: list[tuple[str, float, float, _Part]] = []
        self.foe_stunned: list[_Part] = []
        for index, one in enumerate(team.fighters):
            for trigger, conditions, actions in one.skill:
                self._learn(index, one, trigger, conditions, actions)
        # Someone's pace hangs on what either side holds.
        self.moody = any(
            action[0] == "speed"
            for parts in self.always
            for part in parts
            for action in part.actions
        )
        for _ in range(team.random_buffs):
            self.stacks[rng.randrange(POISON)] += 1

    def _learn(self, index: int, one: Fighter, trigger, conditions, actions) -> None:
        part = _Part(1, 1.0, 0, None, [], 1.0, [], [index], False, 0.0, actions, index)
        for condition in conditions:
            word, *rest = condition
            if word == "else":
                return  # 数量最多的 already means a random one when there is none
            if word == "chance":
                part.chance = rest[0] / 100
            elif word == "times":
                part.limit = int(rest[0])
            elif word == "pay":
                part.pay = (rest[0], rest[1])
            elif word == "for":
                part.seconds = rest[0]
            elif word == "per_unit":
                near = one.near[rest[0]]
                if rest[1]:
                    near = [i for i in near if self.fighters[i].attacks]
                part.times *= len(near)
            elif word == "per_empty":
                part.times *= one.empty
            elif word in ("per_mine", "per_foe"):
                part.per.append((word, rest[0]))
            elif word in ("if_mine", "if_foe"):
                part.needs.append((word, rest[0], rest[1]))
            elif word == "on":
                mark, attackers, itself = rest
                if mark == 0:
                    near = range(len(self.fighters))
                    part.foes = True
                elif mark < 0:
                    near = [index]
                else:
                    near = one.near[mark]
                part.targets = [i for i in near if not attackers or self.fighters[i].attacks]
                if itself and index not in part.targets:
                    part.targets.append(index)
        if not part.times:
            return
        word, *rest = trigger
        if word == "always" and any(action[0] in ("gain", "foe") for action in actions):
            word = "act"  # 「…达到20时，额外获得1」 goes with the action before it
        if word in ("start",):
            self.start.append(part)
        elif word in ("every", "act"):
            self.act[index].append(part)
        elif word == "hit":
            part.count = int(rest[0])
            self.hit[index].append(part)
        elif word == "always":
            self.always[index].append(part)
        elif word == "their_act":
            part.count = int(rest[1])
            for other in one.near[rest[0]]:
                self.their_act[other].append(part)
        elif word == "their_hit":
            for other in one.near[rest[0]]:
                self.their_hit[other].append(part)
        elif word == "struck":
            self.struck.append((rest[0], part))
        elif word == "foe_stunned":
            self.foe_stunned.append(part)
        elif word in ("removed", "gained", "applied"):
            kind, count = (None, rest[0]) if word == "removed" else rest
            part.count = int(count)
            self.told.setdefault(word, []).append((kind, part))
        else:  # low, foe_low, have, debuffed, foe_debuffed
            what, limit = rest if word == "have" else (0, rest[0])
            self.watch.append((word, what, limit, part))


class Battle:
    def __init__(self, ours: Team, theirs: Team, rng: random.Random):
        self.rng = rng
        self.sides = (_Side(ours, rng), _Side(theirs, rng))
        self.now = 0.0
        self.extra = False  # an attack given by a skill gives no further one
        self.depth = 0

    # -- the clock -------------------------------------------------------

    def run(self) -> Outcome:
        ours, theirs = self.sides
        for side, foe in ((ours, theirs), (theirs, ours)):
            for part in side.start:
                self._fire(side, foe, part)
        steps = round(1 / STEP)
        health = ours.hp, theirs.hp
        lowest = theirs.hp
        for step in range(1, LONGEST * steps):
            self.now = step * STEP
            whole = step % steps == 0
            if whole and (hurt := end_game(step // steps)):
                for side in (ours, theirs):
                    self._hurt(side, hurt)
                    side.taken -= hurt
                if ours.hp <= 0 or theirs.hp <= 0:
                    break
            lowest = min(lowest, theirs.hp)
            for side, foe in ((ours, theirs), (theirs, ours)):
                self._turn(side, foe, whole)
            if ours.hp <= 0 or theirs.hp <= 0:
                break
        return Outcome(
            won=theirs.hp <= 0,
            seconds=self.now,
            left=round(ours.hp),
            foe_left=round(theirs.hp),
            health=health[0],
            foe_health=health[1],
            foe_low=round(min(lowest, theirs.hp)),
            dealt=round(theirs.taken),
        )

    def _turn(self, side: _Side, foe: _Side, whole: bool) -> None:
        if side.ending:
            self._expire(side)
        if self.now >= side.stunned:
            general = side.stacks[HASTE] - side.stacks[FROST]
            if side.stale or general != side.general:
                self._set_pace(side, foe, general)
            ready = side.ready
            for index, pace in side.pace:
                ready[index] += pace
                if ready[index] >= 1:
                    ready[index] -= 1
                    self._action(side, foe, index)
                    # Its own stacks may have changed what the lines that count stacks give.
                    side.stale = side.stale or side.moody
        if side.watch:
            self._watch(side, foe)
        if whole:
            if side.stacks[REGEN]:
                self._heal(side, side.stacks[REGEN])
            if side.stacks[POISON]:
                self._hurt(side, side.stacks[POISON])
        side.stamina = min(STAMINA, side.stamina + STAMINA_BACK * STEP)

    def _set_pace(self, side: _Side, foe: _Side, general: float) -> None:
        """How far each unit gets towards its next action in one step."""
        side.general, side.stale, side.pace = general, False, []
        for index, one in enumerate(side.fighters):
            if not one.stats[0]:
                continue
            speed = general * 0.02 + side.speed[index]
            if side.always[index]:
                speed += self._now(side, foe, index, "speed") / 100
            slower = 1 - speed if speed < 0 else 1 / (1 + speed)
            side.pace.append((index, STEP / (one.stats[0] * max(0.1, slower))))

    def _expire(self, side: _Side) -> None:
        due = [entry for entry in side.ending if entry[0] <= self.now]
        if not due:
            return
        side.ending = [entry for entry in side.ending if entry[0] > self.now]
        for _at, what, index, amount in due:
            values = getattr(side, what)
            values[index] = values[index] - amount
            side.stale = True
            if what == "stacks":
                values[index] = max(0.0, values[index])

    def _now(self, side: _Side, foe: _Side, index: int, what: str) -> float:
        """What the lines that count stacks give right now."""
        total = 0.0
        for part in side.always[index]:
            for action in part.actions:
                if action[0] == what and self._met(side, foe, part):
                    total += action[2] * self._times(side, foe, part)
        return total

    # -- one unit --------------------------------------------------------

    def _action(self, side: _Side, foe: _Side, index: int) -> None:
        cost = side.cost[index]
        if cost or side.always[index]:
            cost = max(0.0, cost + self._now(side, foe, index, "cost"))
            cost *= 1 + 0.02 * side.stacks[BLEED]
        if side.stamina < cost:
            return
        side.stamina -= cost
        for part in side.act[index]:
            self._count(side, foe, part)
        hit = side.fighters[index].attacks and self._attack(side, foe, index)
        for part in side.their_act[index]:
            self._count(side, foe, part)
        if hit:
            for part in side.their_hit[index]:
                self._count(side, foe, part, cost)

    def _attack(self, side: _Side, foe: _Side, index: int) -> bool:
        rng = self.rng
        _seconds, low, high, _chance, _stamina, kind = side.fighters[index].stats
        stacks = side.stacks
        if rng.random() >= side.aim[index] + (stacks[FOCUS] - stacks[DARK]) * 0.05:
            return False
        dealt = low + rng.random() * (high - low) + side.damage[index]
        crit = side.crit[index]
        if side.always[index]:
            dealt += self._now(side, foe, index, "damage")
            crit += self._now(side, foe, index, "crit") / 100
        if crit > 0 and rng.random() < crit:
            dealt *= 1.5
        dealt = round(dealt) + stacks[STRENGTH]
        for how, part in foe.struck:
            if how == "any" or (how == "near") == (kind == NEAR):
                self._fire(foe, side, part)
        dealt = self._hurt(foe, dealt)
        for part in side.hit[index]:
            self._count(side, foe, part)
        if kind == NEAR:
            if stacks[DRAIN]:
                self._heal(side, min(dealt, stacks[DRAIN]))
            if foe.stacks[COUNTER]:
                self._hurt(side, min(dealt, foe.stacks[COUNTER]))
        return True

    # -- health ----------------------------------------------------------

    def _hurt(self, side: _Side, amount: float, *, straight: bool = False) -> float:
        if self.now < side.safe:
            return 0.0
        if side.softer:
            amount = max(0.0, amount - side.softer)
            side.softer = 0.0
        side.taken += amount
        if side.block and not straight:
            stopped = min(side.block, amount)
            side.block -= stopped
            side.hp -= amount - stopped
        else:
            side.hp -= amount
        return amount

    @staticmethod
    def _heal(side: _Side, amount: float) -> None:
        side.hp = min(side.most, side.hp + amount)

    # -- skills ----------------------------------------------------------

    def _count(self, side: _Side, foe: _Side, part: _Part, cost: float = 0.0) -> None:
        part.seen += 1
        if part.seen >= part.count:
            part.seen = 0
            self._fire(side, foe, part, cost)

    @staticmethod
    def _held(side: _Side, foe: _Side, word: str, what) -> float:
        stacks = side.stacks if word.endswith("mine") else foe.stacks
        if what == "buff":
            return sum(stacks[kind] for kind in BUFFS)
        if what == "debuff":
            return sum(stacks[kind] for kind in DEBUFFS)
        return stacks[what]

    def _met(self, side: _Side, foe: _Side, part: _Part) -> bool:
        return all(self._held(side, foe, word, what) >= least for word, what, least in part.needs)

    def _times(self, side: _Side, foe: _Side, part: _Part) -> float:
        times = part.times
        for word, what in part.per:
            times *= self._held(side, foe, word, what)
        return times

    def _fire(self, side: _Side, foe: _Side, part: _Part, cost: float = 0.0) -> None:
        if self.depth > 6 or (part.limit and part.used >= part.limit):
            return
        if part.needs and not self._met(side, foe, part):
            return
        if part.pay is not None and side.stacks[part.pay[0]] < part.pay[1]:
            return
        if part.chance < 1 and self.rng.random() >= part.chance:
            return
        times = self._times(side, foe, part) if part.per else part.times
        if times <= 0:
            return
        part.used += 1
        self.depth += 1
        if part.pay is not None:
            side.stacks[part.pay[0]] -= part.pay[1]
        for word, what, amount in part.actions:
            self._do(side, foe, part, word, what, amount * times, cost)
        self.depth -= 1

    def _do(
        self, side: _Side, foe: _Side, part: _Part, word: str, what, amount: float, cost: float
    ) -> None:
        if word in ("damage", "speed", "cost", "crit", "aim"):
            if word in ("speed", "crit", "aim"):
                amount /= 100
            for one in (side, foe) if part.foes else (side,):
                one.stale = one.stale or word == "speed"
                values = getattr(one, word)
                for index in part.targets:
                    if index >= len(values):
                        continue
                    values[index] += amount
                    if word == "cost" and values[index] < 0:
                        values[index] = 0.0
                    if part.seconds:
                        one.ending.append((self.now + part.seconds, word, index, amount))
        elif word == "gain":
            self._gain(side, foe, what, amount, part.seconds)
        elif word == "gain_random":
            for _ in range(int(amount)):
                self._gain(side, foe, self.rng.randrange(POISON), 1, part.seconds)
        elif word == "gain_one_of":
            self._gain(side, foe, self.rng.choice(what), amount, part.seconds)
        elif word == "gain_most":
            self._gain(side, foe, self._most(side, BUFFS), amount, part.seconds)
        elif word == "foe":
            self._weaken(side, foe, what, amount, part.seconds)
        elif word == "foe_random":
            for _ in range(int(amount)):
                self._weaken(side, foe, self.rng.choice(DEBUFFS), 1, part.seconds)
        elif word == "foe_most":
            self._weaken(side, foe, self._most(foe, DEBUFFS), amount, part.seconds)
        elif word == "heal":
            self._heal(side, amount)
        elif word == "stamina":
            side.stamina = min(STAMINA, side.stamina + amount)
        elif word == "max_hp":
            side.most += amount
            side.hp += amount
        elif word == "hurt_self":
            self._hurt(side, amount, straight=True)
        elif word == "fixed":
            self._hurt(foe, amount, straight=True)
        elif word == "soften":
            side.softer += amount
        elif word == "tire":
            foe.stamina = max(0.0, foe.stamina - amount)
        elif word == "break":
            foe.block = max(0, foe.block - amount)
        elif word == "cleanse":
            self._take(side, DEBUFFS, amount)
        elif word == "cleanse_one":
            side.stacks[what] = max(0.0, side.stacks[what] - amount)
        elif word in ("strip", "strip_one"):
            # A debuff can stand here too: some skills spend the ones they gave.
            kinds = BUFFS if word == "strip" else (what,)
            taken = self._take(foe, kinds, amount)
            keep = any(action[0] == "keep_stripped" for action in part.actions)
            for kind, count in taken.items():
                if kind in BUFFS:
                    self._tell(side, foe, "removed", None, count)
                    if keep:
                        self._gain(side, foe, kind, count, 0.0)
        elif word == "stun":
            foe.stunned = max(foe.stunned, self.now + amount)
            for other in side.foe_stunned:
                self._fire(side, foe, other)
        elif word == "attack":
            if not self.extra:
                self.extra = True
                for index in part.targets:
                    if side.fighters[index].attacks:
                        for _ in range(int(amount)):
                            self._attack(side, foe, index)
                self.extra = False
        elif word == "free":
            side.stamina = min(STAMINA, side.stamina + cost)
        elif word == "shield_time":
            side.safe = self.now + amount

    def _most(self, side: _Side, kinds: range) -> int:
        top = max(side.stacks[kind] for kind in kinds)
        return self.rng.choice([kind for kind in kinds if side.stacks[kind] == top])

    def _take(self, side: _Side, kinds: Iterable[int], amount: float) -> dict[int, float]:
        taken: dict[int, float] = {}
        while amount > 0:
            held = [kind for kind in kinds if side.stacks[kind] > 0]
            if not held:
                break
            kind = self.rng.choice(held)
            part = min(1.0, side.stacks[kind], amount)
            side.stacks[kind] -= part
            taken[kind] = taken.get(kind, 0) + part
            amount -= part
        return taken

    def _gain(self, side: _Side, foe: _Side, kind: int, amount: float, seconds: float) -> None:
        if kind == BLOCK:
            side.block += amount
            return
        side.stacks[kind] += amount
        if seconds:
            side.ending.append((self.now + seconds, "stacks", kind, amount))
        self._tell(side, foe, "gained", kind, amount)

    def _weaken(self, side: _Side, foe: _Side, kind: int, amount: float, seconds: float) -> None:
        foe.stacks[kind] += amount
        if seconds:
            foe.ending.append((self.now + seconds, "stacks", kind, amount))
        self._tell(side, foe, "applied", kind, amount)

    def _tell(self, side: _Side, foe: _Side, word: str, kind: int | None, amount: float) -> None:
        for wanted, part in side.told.get(word, ()):
            if part.busy or (wanted is not None and wanted != kind):
                continue
            part.seen += int(amount)
            part.busy = True  # what it gives itself does not set it off again
            while part.seen >= part.count:
                part.seen -= part.count
                self._fire(side, foe, part)
            part.busy = False

    def _watch(self, side: _Side, foe: _Side) -> None:
        for word, what, limit, part in side.watch:
            if part.limit and part.used >= part.limit:
                continue
            if word == "low":
                met = side.hp < side.most * limit / 100
            elif word == "foe_low":
                met = foe.hp < foe.most * limit / 100
            elif word == "have":
                met = side.stacks[what] >= limit
            else:
                stacks = (side if word == "debuffed" else foe).stacks
                met = sum(stacks[kind] for kind in DEBUFFS) >= limit
            if not met:
                part.seen = 0
            elif not part.seen:
                part.seen = 1  # once for each time it comes true
                self._fire(side, foe, part)


def fight(ours: Team, theirs: Team, seed: int = 0) -> Outcome:
    return Battle(ours, theirs, random.Random(seed)).run()
