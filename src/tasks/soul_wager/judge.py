"""How well a board fights: it is played against the enemies still to come."""

from __future__ import annotations

from dataclasses import replace
from functools import cached_property

from src.tasks.soul_wager.board import Board, Piece
from src.tasks.soul_wager.fight import Outcome, fight
from src.tasks.soul_wager.teams import our_team, season, their_team

FIGHTS = 12
CHECKS = 4  # times more to say what the chance is
CHECK_SEED = 10_000
QUICK = 4  # times fewer for a first look
# Our health in the fights of ``promise``, times what it is.  Against the last
# stage a young board loses every fight; with more health it still shows which
# unit brings it nearer.
HELPED = (1.0, 1.7, 2.8)
PROMISE_SEED = 500


def _key(pieces: tuple[Piece, ...]):
    return tuple(sorted((p.item_id, p.level, p.at, p.turns) for p in pieces if p.at is not None))


class Judge:
    """Of one stage; ``last`` is that of the board's last one."""

    def __init__(self, board: str, stage: int, fights: int | None = None):
        self.board = board
        self.stage = stage
        self.fights = fights or FIGHTS
        self.enemy = their_team(board, stage)
        self._ends: dict[tuple, list[Outcome]] = {}
        self._promises: dict[tuple, float] = {}

    @cached_property
    def last(self) -> Judge | None:
        """None on the last stage itself."""
        stages = season()["boards"][self.board]["stages"]
        return Judge(self.board, stages, self.fights) if self.stage < stages else None

    def _fought(self, pieces: tuple[Piece, ...], fights: int, first: int = 0) -> list[Outcome]:
        ends = self._ends.setdefault((first, _key(pieces)), [])
        if len(ends) < fights:
            ours = our_team(Board(pieces), self.stage)
            ends += [fight(ours, self.enemy, first + n) for n in range(len(ends), fights)]
        return ends[:fights]

    def score(self, pieces: tuple[Piece, ...], *, quick: bool = False) -> float:
        """fight.Outcome.score, averaged."""
        ends = self._fought(pieces, max(1, self.fights // QUICK) if quick else self.fights)
        return sum(end.score for end in ends) / len(ends)

    def chance(self, pieces: tuple[Piece, ...]) -> float:
        """Of winning this stage.  Not told by the fights the pieces were
        chosen on: a board picked for doing well in those does less well in
        others (4K clone 2026-12-26: "100 %" there, 82 % in 600 others)."""
        ends = self._fought(pieces, CHECKS * self.fights, CHECK_SEED)
        return sum(end.won for end in ends) / len(ends)

    def promise(self, pieces: tuple[Piece, ...], *, quick: bool = False) -> float:
        """The score, averaged over sides with more and more health (HELPED)."""
        key = (quick, _key(pieces))
        if key not in self._promises:
            ours = our_team(Board(pieces), self.stage)
            sides = [replace(ours, health=int(ours.health * more)) for more in HELPED]
            fights = 1 if quick else max(1, self.fights // 2)
            scores = [
                fight(side, self.enemy, PROMISE_SEED + n).score
                for side in sides
                for n in range(fights)
            ]
            self._promises[key] = sum(scores) / len(scores)
        return self._promises[key]
