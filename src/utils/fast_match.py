"""Template search that looks closely only where the picture can match.

A full-size normalized match costs the same whether the icon is on the
screen or not: the loading logo over a 2560x1440 frame took ~140 ms a scale,
a 料理 icon ~55 ms, and one screen classify ran five to ten of them.  Here a
shrunk copy of the picture is matched first (1/2 or 1/3 each way, 4-9 times
fewer positions and template pixels), and the full-size match then runs only
around the spots whose shrunk score comes near the wanted one.

The answer is the one the full match gives: callers pass the lowest score
they accept (``floor``), every position whose shrunk score comes near it is
matched at full size, and everything else is -1, which they already treat as
no match.  When the shrunk look can't narrow the picture down, the plain full
match runs.

Measured 2026-12-22: 3,080 icon searches on 220 saved real frames gave the
same place and score as the full match (254 hits) in a third of the time.
How near is near enough: planted icons (moved, faded to 60 %, noisy, 720p-4K),
about 1,170 hits, scored at worst 0.23 (plain) and 0.18 (masked) under the
wanted score when shrunk 3x; the margins leave half as much again and more.  At 4x the worst
was 0.38, so 3 is the limit.
"""

from __future__ import annotations

import cv2
import numpy as np

from src.utils.image_utils import zero_mean_response

# Below this many positions the full match is already cheap.
MIN_POSITIONS = 20_000
# The shrunk template keeps at least this many pixels on its shorter side.
MIN_COARSE_SIDE = 14
MAX_FACTOR = 3
# A masked icon keeps at least this many whole cells inside its mask.
MIN_MASK_CELLS = 60
# How far under the wanted score a true hit may look when shrunk.
PLAIN_MARGIN = 0.35
MASKED_MARGIN = 0.40
# Floors under this leave too little to tell a spot from the background.
MIN_FLOOR = 0.60
# More of the picture than this near the wanted score: match it all.
MAX_AREA_SHARE = 0.35
# One more spot costs about as much as this many more positions.
SPOT_OVERHEAD = 800


def shrink_factor(template_shape: tuple[int, ...]) -> int:
    return max(1, min(MAX_FACTOR, min(template_shape[:2]) // MIN_COARSE_SIDE))


def _shrunk(image: np.ndarray, factor: int) -> np.ndarray:
    height, width = image.shape[:2]
    # Whole cells only, so a cell is exactly ``factor`` pixels everywhere.
    whole = image[: height // factor * factor, : width // factor * factor]
    return cv2.resize(
        whole, (width // factor, height // factor), interpolation=cv2.INTER_AREA
    )


def spots(
    search: np.ndarray,
    template: np.ndarray,
    mask: np.ndarray | None,
    floor: float,
    shape_floor: float | None = None,
) -> list[tuple[int, int, int, int]] | None:
    """Position rectangles (left, top, right, bottom) that can hold a match
    of at least ``floor``; ``[]`` when nothing can, None when the shrunk look
    does not help.

    ``shape_floor`` is the caller's own lowest zero-mean correlation
    (``min_zncc_score``).  The masked score alone hardly narrows anything:
    without mean removal most of a dark bar passes 0.88."""

    rows = search.shape[0] - template.shape[0] + 1
    columns = search.shape[1] - template.shape[1] + 1
    factor = shrink_factor(template.shape)
    if mask is not None and shape_floor is None:
        return None
    if factor < 2 or floor < MIN_FLOOR or rows * columns < MIN_POSITIONS:
        return None
    small_mask = None
    if mask is not None:
        # Only cells wholly inside the mask: a cell on its edge mixes in the
        # scenery around the icon.  A thin icon gets a finer look.
        while True:
            small_mask = np.where(_shrunk(mask, factor) == 255, 255, 0).astype(np.uint8)
            if cv2.countNonZero(small_mask) >= MIN_MASK_CELLS:
                break
            factor -= 1
            if factor < 2:
                return None
    small_template = _shrunk(template, factor)
    if float(cv2.meanStdDev(small_template, mask=small_mask)[1][0, 0]) < 1.0:
        return None
    # Not sanitized: a shrunk score a hair over 1 is a perfect spot, not an
    # invalid one.  An undefined score (flat black) compares False: no match.
    small_search = _shrunk(search, factor)
    if mask is None:
        wanted = floor - PLAIN_MARGIN
    else:
        wanted = shape_floor - MASKED_MARGIN
    scores = zero_mean_response(small_search, small_template, small_mask)
    near = (scores >= wanted).astype(np.uint8)
    if not near.any():
        return []
    # A cell on each side: the icon seldom starts on a cell edge.
    near = cv2.dilate(near, np.ones((3, 3), np.uint8))
    if cv2.countNonZero(near) > near.size * MAX_AREA_SHARE:
        return None
    most = rows * columns * MAX_AREA_SHARE
    _count, _labels, stats, _centres = cv2.connectedComponentsWithStats(near, connectivity=8)
    found = []
    cost = 0
    for left, top, width, height, _size in stats[1:]:
        # The last cell also stands for the pixels the whole-cell cut left.
        right = columns if left + width >= near.shape[1] else min(columns, (left + width) * factor)
        bottom = rows if top + height >= near.shape[0] else min(rows, (top + height) * factor)
        rect = (int(left) * factor, int(top) * factor, int(right), int(bottom))
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            continue
        cost += (rect[2] - rect[0]) * (rect[3] - rect[1]) + SPOT_OVERHEAD
        if cost > most:
            return None
        found.append(rect)
    return found


def response_above(
    search: np.ndarray,
    template: np.ndarray,
    mask: np.ndarray | None,
    floor: float,
    match,
    shape_floor: float | None = None,
) -> np.ndarray | None:
    """The match response with every score of ``floor`` or more in place and
    -1 where the picture cannot reach it; None when nothing can."""

    rects = spots(search, template, mask, floor, shape_floor)
    if rects is None:
        return match(search, template, mask)
    if not rects:
        return None
    height, width = template.shape[:2]
    response = np.full(
        (search.shape[0] - height + 1, search.shape[1] - width + 1), -1.0, dtype=np.float32
    )
    for left, top, right, bottom in rects:
        part = match(search[top : bottom + height - 1, left : right + width - 1], template, mask)
        place = response[top:bottom, left:right]
        # Two spots' rectangles may overlap.
        np.maximum(place, part, out=place)
    return response
