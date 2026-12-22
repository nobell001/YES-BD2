"""Finds the characters that the small-size hinting would spoil.

Chlorophytum moves strokes to whole pixels; now and then two strokes fall on
the same row and a character turns into another one (虛 without its top stroke,
2026-12-22).  Both forms of every character are drawn at each size a screen
asks for, the plain one the way Windows does it (one yes or no per row), and
their strokes are counted down every pixel column.  Where the hinted form has
clearly fewer strokes, ends two rows off, misses the stub on top (虛, 處) or
falls apart where the plain one does not, that size keeps the plain form.
"""

from __future__ import annotations

import ctypes
from math import ceil, floor
from multiprocessing import Pool

import freetype
import numpy as np
from freetype.raw import FT_Outline_Transform
from scipy import ndimage

FINE = 8  # columns (and rows, to know the true strokes) drawn per pixel
PLAIN = freetype.FT_LOAD_NO_HINTING | freetype.FT_LOAD_NO_BITMAP
HINTED = freetype.FT_LOAD_TARGET_LCD | freetype.FT_LOAD_NO_AUTOHINT
MORE_LOST = 0.2  # of the character's width
STUB = 0.2  # of the character's width: what is narrower on top is a stub or a dot
BY_EYE = "長幫虛虚慮虑處虔"  # broken foot, split 王, lost stub: no rule finds all


def _draw(face, code: int, size: float, flags: int, rows: int = 1):
    """Black and white, like Windows' small text: FINE columns, ``rows`` rows per pixel."""
    face.set_char_size(0, round(size * 64), 72, 72)
    face.load_char(chr(code), flags)
    glyph = face.glyph
    wider = freetype.FT_Matrix(FINE << 16, 0, 0, rows << 16)
    FT_Outline_Transform(ctypes.byref(glyph.outline._FT_Outline), ctypes.byref(wider))
    glyph.render(freetype.FT_RENDER_MODE_MONO)
    bitmap = glyph.bitmap
    sheet = np.zeros((int(size * 1.6) * rows, (int(size) + 7) * FINE), bool)
    if bitmap.rows:
        ink = np.array(bitmap.buffer, np.uint8).reshape(bitmap.rows, bitmap.pitch)
        ink = np.unpackbits(ink, axis=1)[:, : bitmap.width].astype(bool)
        top = int(size * 1.2) * rows - glyph.bitmap_top
        left = 3 * FINE + glyph.bitmap_left
        ink = ink[: sheet.shape[0] - top, : sheet.shape[1] - left]
        sheet[top : top + ink.shape[0], left : left + ink.shape[1]] = ink
    return sheet


def _strokes(ink):
    return (ink[1:] & ~ink[:-1]).sum(0)


def _ends(ink) -> tuple[int, int]:
    rows = np.where(ink.any(1))[0]
    return (int(rows[0]), int(rows[-1])) if len(rows) else (0, 0)


def _stub_gone(true, hinted, size: float) -> bool:
    """A narrow top turned into a wide stroke: the stub or dot above it is gone."""
    top = _ends(true)[0]
    width = true[top : top + round(1.25 * FINE)].any(0).sum()  # taller than a pixel, surely seen
    narrow = STUB * size * FINE
    return width < narrow and hinted[_ends(hinted)[0]].sum() > width + narrow


def _parts(ink) -> int:
    """How many separate parts; specks of a stroke's slanted end do not count."""
    pieces, count = ndimage.label(ink, np.ones((3, 3)))
    return int((np.bincount(pieces.ravel())[1:] >= FINE).sum()) if count else 0


def _spoilt(job) -> list[tuple[int, float]]:
    font_path, codes, size = job
    face, found = freetype.Face(font_path), []
    for code in codes:
        true = _draw(face, code, size, PLAIN, FINE)
        plain, hinted = (_draw(face, code, size, flags) for flags in (PLAIN, HINTED))
        strokes = _strokes(true)
        lost = [np.clip(strokes - _strokes(ink), 0, None).sum() for ink in (hinted, plain)]
        off = max(abs(a - b) for a, b in zip(_ends(hinted), _ends(plain), strict=True))
        if (
            chr(code) in BY_EYE
            or lost[0] - lost[1] > MORE_LOST * size * FINE
            or off > 1
            or _stub_gone(true, hinted, size)
            or _parts(hinted) > max(_parts(true), _parts(plain))
        ):
            found.append((code, size))
    return found


def _seen_as(size: float) -> set[int]:
    return {ceil(size - 0.5), floor(size + 0.5)}


def spoilt_sizes(font_path: str, codes: list[int], sizes) -> dict[int, list[int]]:
    """{character: the whole sizes in pixels at which it must stay unhinted}.

    ``sizes`` may hold the 18.75 px of 15 px text at 125 %; a glyph's program only
    sees it rounded, and 22.5 may go either way.
    """
    result: dict[int, set[int]] = {}
    with Pool() as pool:
        for found in pool.imap_unordered(_spoilt, [(font_path, codes, size) for size in sizes]):
            for code, size in found:
                result.setdefault(code, set()).update(_seen_as(size))
    return {code: sorted(where) for code, where in result.items()}
