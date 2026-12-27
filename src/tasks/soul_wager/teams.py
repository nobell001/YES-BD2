"""Turns a board of ours, or a stage's enemy line-up, into a fight.Team.

What changes with a season stands in data/season.json: the boards by the name
the lobby shows, their enemies stage by stage, and what a run starts with.
docs/soul-wager-season.zh-CN.md says how to bring it up to date.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from src.tasks.soul_wager.board import Board, Piece
from src.tasks.soul_wager.fight import Fighter, Team
from src.tasks.soul_wager.items import EMPTY_TILE, Cell
from src.utils.game_text import to_tool_text

SEASON = Path(__file__).resolve().parent / "data" / "season.json"
FIRST_HEALTH, MORE_HEALTH = 50, 20  # both sides, stage 1 and each one after

# What the tiles do, to the units on them (items.json has no skill text for tiles).
FAST, LIVELY, LUCKY, SHIELD, BLESSED, CURSED, STRONG, LIGHT = range(20007, 20015)
ON_COOLDOWN = {
    BLESSED: [["act"], [["chance", 25]], [["gain_random", 0, 1]]],
    CURSED: [["act"], [["chance", 25]], [["foe_random", 0, 1]]],
}


def health(stage: int) -> int:
    return FIRST_HEALTH + MORE_HEALTH * (stage - 1)


def our_team(board: Board, stage: int) -> Team:
    units = [piece for piece in board.placed if piece.item.is_unit]
    order = {piece.uid: index for index, piece in enumerate(units)}
    under: dict[int, set[int]] = {piece.uid: set() for piece in units}
    extra_health = block = lucky = 0
    for tile in board.placed:
        if not tile.item.is_tile:
            continue
        on_it = {board.units[cell].uid for cell in board.cells(tile) if cell in board.units}
        for uid in on_it:
            under[uid].add(tile.uid)
        if tile.item_id == LIVELY:
            extra_health += 5 * len(on_it)
        elif tile.item_id == LUCKY:
            lucky += len(on_it)
        elif tile.item_id == SHIELD:
            block += 15
    kinds = {piece.uid: piece.item_id for piece in board.placed}
    fighters = []
    for piece in units:
        tiles = [kinds[uid] for uid in under[piece.uid]]
        near, empty = _near(board, piece, order)
        fighters.append(
            Fighter(
                stats=piece.item.at(piece.level),
                skill=(
                    *piece.item.skill(piece.level),
                    *(ON_COOLDOWN[kind] for kind in tiles if kind in ON_COOLDOWN),
                ),
                near=near,
                empty=empty,
                speed=10.0 * tiles.count(FAST),
                damage=2.0 * tiles.count(STRONG),
                saves=2.0 * tiles.count(LIGHT),
            )
        )
    return Team(tuple(fighters), health(stage) + extra_health, block, lucky)


def _near(board: Board, piece: Piece, order: dict[int, int]):
    near: dict[int, list[int]] = {1: [], 2: []}
    empty = 0
    wants_empty = EMPTY_TILE in piece.item.range_tags
    for cell, mark in board.marks(piece):
        other = board.units.get(cell)
        if other is None:
            empty += wants_empty and cell in board.tiles
        elif other.uid != piece.uid and (wants_empty or piece.item.counts(other.item)):
            index = order[other.uid]
            if index not in near[mark]:
                near[mark].append(index)
    return near, empty


@lru_cache(maxsize=1)
def season() -> dict:
    return json.loads(SEASON.read_text(encoding="utf-8"))


def _own_name(name: str) -> str:
    """What season.json calls the board: the 繁中 game has names of its own, not
    only other characters (「沒落的據點」 is 「废弃据点」, 4K clone 2026-12-26)."""
    for board, one in season()["boards"].items():
        if name in (one["tw"], to_tool_text(one["tw"], True)):
            return board
    return name


def known_board(name: str, stages: int) -> bool:
    """Is that the board whose enemies we have?  A new season may use a name again."""
    board = season()["boards"].get(_own_name(name))
    return board is not None and board["stages"] == stages


def closest_board(name: str, stages: int, place: int | None = None) -> str:
    """That board, or for one we do not know the known one most like it: as
    many stages (or the nearest count), then the nearest ``place`` in the list
    (from 1), or the later one of those."""
    if known_board(name, stages):
        return _own_name(name)
    boards = season()["boards"]
    order = {board: index for index, board in enumerate(boards, 1)}
    place = len(boards) if place is None else place
    return min(
        boards, key=lambda one: (abs(boards[one]["stages"] - stages), abs(order[one] - place))
    )


@lru_cache(maxsize=None)
def their_team(board: str, stage: int) -> Team:
    """The enemy of that stage, or of the last one we know before it."""
    grids = season()["boards"][board]["grids"]
    grid = grids[str(max((int(n) for n in grids if int(n) <= stage), default=min(grids)))]
    by_letter = {unit["letter"]: unit for unit in season()["units"].values()}
    stands: dict[Cell, int] = {}
    line = []
    for y, row in enumerate(grid):
        for x, letter in enumerate(row):
            if letter not in by_letter or (x, y) in stands:
                continue
            unit = by_letter[letter]
            wide, high = unit.get("size", (1, 1))
            stands |= {(x + dx, y + dy): len(line) for dx in range(wide) for dy in range(high)}
            line.append(((x, y), unit))
    fighters = []
    for (x, y), unit in line:
        near = {
            stands[at] for dx, dy in unit.get("marks", ()) if (at := (x + dx, y + dy)) in stands
        }
        fighters.append(Fighter(tuple(unit["stats"]), unit["skill"], {1: sorted(near), 2: ()}))
    return Team(tuple(fighters), health(stage))
