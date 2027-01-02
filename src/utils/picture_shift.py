"""Does the captured picture lie exactly over the game's window?

``find_shift`` compares the tool's picture with a second one of the same
window area, taken another way, and says by how many pixels the first is off.
It works from what is drawn, not from window sizes or states: whatever moves
the picture next is seen too (Leo 2027-01-02 「這種類似的感覺修很多次都修不好」).

Small pieces with much detail are looked up in the other picture.  A piece
that changed between two captures (the background walks by, an effect) says
nothing and is left out; the rest must agree.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from src.utils.image_utils import template_match_response

PIECE_W, PIECE_H = 160, 96
# Looked for this far around its own place.  Further off than that, or drawn
# at another scale, no piece is found: no answer.
REACH = 48
COLUMNS, ROWS = 6, 5
# A piece with less detail than this (grey levels' spread) fits anywhere.
DETAIL_LEAST = 14.0
# The same piece in two captures a moment apart: closer than this = standing still.
STILL_LEAST = 0.97
MATCH_LEAST = 0.80
# How much better the found place is than any other one.
CLEAR_LEAST = 0.06
PIECES_LEAST = 4
AGREE_SHARE = 0.75
# 1 px is a rounding of the window's edge; the smallest real one seen is 11.
OFF_LEAST = 2


@dataclass(frozen=True)
class Shift:
    """The picture's content sits ``dx``/``dy`` px right/below of where it is
    in the window (negative: left/above)."""

    dx: int
    dy: int
    pieces: int

    @property
    def off(self) -> bool:
        return max(abs(self.dx), abs(self.dy)) >= OFF_LEAST


def _grey(picture) -> np.ndarray | None:
    if not isinstance(picture, np.ndarray) or picture.ndim not in (2, 3) or picture.size == 0:
        return None
    if picture.ndim == 2:
        return picture
    return cv2.cvtColor(np.ascontiguousarray(picture[:, :, :3]), cv2.COLOR_BGR2GRAY)


def _score(one: np.ndarray, other: np.ndarray) -> float:
    return float(template_match_response(one, other)[0, 0])


def _find(piece: np.ndarray, around: np.ndarray, home: tuple[int, int]) -> tuple[int, int] | None:
    answer = template_match_response(around, piece)
    _low, best, _where, (x, y) = cv2.minMaxLoc(answer)
    if best < MATCH_LEAST:
        return None
    rest = answer.copy()
    rest[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3] = -1.0
    if best - float(rest.max()) < CLEAR_LEAST and best < 0.999:
        return None  # a repeating pattern, or a line that fits all along
    return x - home[0], y - home[1]


def _stands_still(piece: np.ndarray, later: np.ndarray, around: np.ndarray) -> bool:
    """A slowly passing background still looks alike at its old place, so the
    piece has to be found exactly there again."""
    if float(piece.std()) < 1.0 or _score(piece, later) < STILL_LEAST:
        return False
    return _find(piece, around, (REACH, REACH)) == (0, 0)


def find_shift(picture, window, later=None) -> Shift | None:
    """How far ``picture`` (the tool's) is off ``window`` (the other way);
    ``later``: the tool's next picture, to leave out what moves.  None: no
    answer (sizes differ, a dark or empty page, too few pieces agree)."""
    mine, other = _grey(picture), _grey(window)
    after = None if later is None else _grey(later)
    if mine is None or other is None or mine.shape != other.shape:
        return None
    if later is not None and (after is None or after.shape != mine.shape):
        return None
    height, width = mine.shape
    if width < 2 * (PIECE_W + 2 * REACH) or height < 2 * (PIECE_H + 2 * REACH):
        return None
    found: list[tuple[int, int]] = []
    for row in range(ROWS):
        top = REACH + round(row * (height - 2 * REACH - PIECE_H) / (ROWS - 1))
        for column in range(COLUMNS):
            left = REACH + round(column * (width - 2 * REACH - PIECE_W) / (COLUMNS - 1))
            box = np.s_[top : top + PIECE_H, left : left + PIECE_W]
            piece = other[box]
            if float(piece.std()) < DETAIL_LEAST:
                continue
            around_box = np.s_[
                top - REACH : top + PIECE_H + REACH, left - REACH : left + PIECE_W + REACH
            ]
            if after is not None and not _stands_still(mine[box], after[box], after[around_box]):
                continue
            around = mine[around_box]
            place = _find(piece, around, (REACH, REACH))
            if place is not None:
                found.append(place)
    if len(found) < PIECES_LEAST:
        return None
    middle = (int(np.median([x for x, _ in found])), int(np.median([y for _, y in found])))
    agree = [p for p in found if abs(p[0] - middle[0]) <= 1 and abs(p[1] - middle[1]) <= 1]
    if len(agree) < max(PIECES_LEAST, AGREE_SHARE * len(found)):
        return None
    return Shift(middle[0], middle[1], len(agree))
