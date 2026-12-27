"""The 7×7 board of 死魂之盘: what lies where and what may go there.

Tiles go on empty board; a unit needs a tile under every one of its cells.
Holding a piece and pressing the right button turns it 90° clockwise, so
``turns`` is how many of those presses it takes.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import lru_cache

from src.tasks.soul_wager.items import EMPTY_TILE, Cell, Item, item

SIZE = 7


@dataclass(frozen=True)
class Piece:
    """One thing we own.  ``at`` is None while it lies in storage."""

    uid: int
    item_id: int
    level: int = 0
    at: Cell | None = None
    turns: int = 0

    @property
    def item(self) -> Item:
        return item(self.item_id)


def turn(x: int, y: int, turns: int) -> Cell:
    for _ in range(turns % 4):
        x, y = -y, x
    return x, y


@lru_cache(maxsize=None)
def _turned(item_id: int, turns: int) -> tuple[Cell, ...]:
    return tuple(turn(x, y, turns) for x, y in item(item_id).cells)


def turned_cells(piece: Piece, turns: int) -> tuple[Cell, ...]:
    """Its cells, seen from the one it is held by."""
    return _turned(piece.item_id, turns % 4)


@lru_cache(maxsize=None)
def cells_at(item_id: int, at: Cell, turns: int) -> frozenset[Cell] | None:
    """The board cells it covers, or None when it would stick out."""
    cells = frozenset((at[0] + x, at[1] + y) for x, y in _turned(item_id, turns))
    if all(0 <= x < SIZE and 0 <= y < SIZE for x, y in cells):
        return cells
    return None


def _touches(cells: Iterable[Cell], others: set[Cell]) -> bool:
    return any(
        (x + dx, y + dy) in others
        for x, y in cells
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
    )


class Board:
    """The placed pieces, with the cells they cover worked out."""

    def __init__(self, pieces: Iterable[Piece]):
        self.placed = tuple(piece for piece in pieces if piece.at is not None)
        self.tiles: set[Cell] = set()
        self.units: dict[Cell, Piece] = {}
        for piece in self.placed:
            cells = cells_at(piece.item_id, piece.at, piece.turns)
            if cells is None:
                raise ValueError(f"{piece.item.name} 超出棋盘：{piece.at}")
            if piece.item.is_tile:
                if cells & self.tiles:
                    raise ValueError(f"{piece.item.name} 和别的地块重叠：{piece.at}")
                self.tiles |= cells
        for piece in self.placed:
            if not piece.item.is_unit:
                continue
            cells = cells_at(piece.item_id, piece.at, piece.turns)
            if not cells <= self.tiles or any(cell in self.units for cell in cells):
                raise ValueError(f"{piece.item.name} 站的格子不对：{piece.at}")
            self.units.update(dict.fromkeys(cells, piece))

    @property
    def free(self) -> set[Cell]:
        """Tiles nobody stands on."""
        return self.tiles - self.units.keys()

    def allows(self, piece: Piece) -> bool:
        cells = cells_at(piece.item_id, piece.at, piece.turns)
        if cells is None:
            return False
        if piece.item.is_tile:
            # The game may allow islands; one patch of floor is what units need.
            return not cells & self.tiles and (not self.tiles or _touches(cells, self.tiles))
        return cells <= self.free

    def places(self, piece: Piece) -> Iterator[Piece]:
        """``piece`` at every spot it may go, each covering different cells
        or looking at different ones."""
        seen = set()
        for turns in range(4):
            for y in range(SIZE):
                for x in range(SIZE):
                    put = replace(piece, at=(x, y), turns=turns)
                    if not self.allows(put):
                        continue
                    key = (cells_at(put.item_id, put.at, turns), frozenset(self.marks(put)))
                    if key not in seen:
                        seen.add(key)
                        yield put

    @staticmethod
    def cells(piece: Piece) -> frozenset[Cell]:
        return cells_at(piece.item_id, piece.at, piece.turns) or frozenset()

    @staticmethod
    def marks(piece: Piece) -> list[tuple[Cell, int]]:
        """The cells its skill looks at, each with its mark (1 or 2)."""
        found = []
        for x, y, mark in piece.item.range:
            dx, dy = turn(x, y, piece.turns)
            cell = (piece.at[0] + dx, piece.at[1] + dy)
            if 0 <= cell[0] < SIZE and 0 <= cell[1] < SIZE:
                found.append((cell, mark))
        return found

    def links(self, piece: Piece) -> int:
        """How many units (or free tiles) the skill of ``piece`` counts here."""
        looked = [cell for cell, _mark in self.marks(piece)]
        if EMPTY_TILE in piece.item.range_tags:
            return sum(cell in self.free for cell in looked)
        met = {}
        for cell in looked:
            other = self.units.get(cell)
            if other is not None and other.uid != piece.uid and piece.item.counts(other.item):
                met[other.uid] = other
        return len(met)
