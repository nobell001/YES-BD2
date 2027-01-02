"""Where the two sites of the 领地 are, read off one picture.

2K clone survey 2026-12-30 (branch scratch/territory-survey-1230): the camera
follows the character and never turns or zooms, so a building always looks the
same, only a little smaller towards the top of the screen.  Each site has one
notice board of its own, and its ores or trees always stand at the same places
from that board.  So the board is all that has to be found; where a player put
the site does not matter.  In 装饰 a site can be turned: it is then the mirror
picture of itself, ores and trees too, and so is everything looked for here.

"Ground pixels": 1920x1080, x to the right and y down as seen at the
character's feet; ``ground`` takes the perspective out.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from src.utils import image_io
from src.utils.image_utils import zero_mean_response

ASSETS = Path(__file__).resolve().parents[3] / "assets" / "gather"
QUARRY, FOREST = "quarry", "forest"
SITES = (QUARRY, FOREST)
KEYS = {QUARRY: "3", FOREST: "2"}

FEET = (960, 557)  # the character's feet are always here
# 58 pictures with both boards: this one number puts them 4.6 px (median)
# from the same distance to each other wherever they are on the screen.
PERSPECTIVE = -0.000345
# Up and down on the ground looks 0.58 times as long as left and right.
DEPTH = 0.58

# Where the board's middle was on the screen in the picture it was cut from.
BOARD_ROWS = {QUARRY: 377, FOREST: 411}
TURNED_BOARD_ROWS = {QUARRY: 226, FOREST: 257}
# 276 pictures: 0.60-1.0 with the site in sight, 0.55 at most without it.
FOREST_LEAST = 0.58
# The plain board: 0.60 and more where it is, 0.55 at most where it is not.
QUARRY_LEAST = 0.58
LEAST = {QUARRY: QUARRY_LEAST, FOREST: FOREST_LEAST}
# A turned site's board is a drawing of its own: 0.62-1.0 in 14 pictures, 0.50 at
# most in 400 without one.

# From the board to each ore or tree, in ground pixels.
_QUARRY_BOARD, _FOREST_BOARD = (-451, -316), (93, -609)
_ORES = (
    (-1370, -346), (-1145, -407), (-965, -545), (-1182, -284), (-946, -346), (-865, -445),
    (-1045, -222), (-905, -240), (-740, -340), (-665, -410), (-885, -140), (-655, -227),
)
_TREES = (
    (-730, -650), (-545, -562), (-362, -478), (-550, -740), (-370, -655), (-190, -562),
    (-380, -815), (-185, -745), (-20, -645),
)
PLACES = {
    QUARRY: tuple((x - _QUARRY_BOARD[0], y - _QUARRY_BOARD[1]) for x, y in _ORES),
    FOREST: tuple((x - _FOREST_BOARD[0], y - _FOREST_BOARD[1]) for x, y in _TREES),
}


class Board(NamedTuple):
    """One site's notice board: where it is from the character's feet (ground
    pixels), where on the screen, and how well it matched."""

    site: str
    x: float
    y: float
    screen: tuple[int, int]
    score: float
    mirrored: bool = False


def places(board: Board) -> tuple[tuple[float, float], ...]:
    """From this board to each of its ores or trees, ground pixels."""
    if board.mirrored:
        return tuple((-x, y) for x, y in PLACES[board.site])
    return PLACES[board.site]


def ground(x: float, y: float) -> tuple[float, float]:
    """A point of the screen as ground pixels from the character's feet."""
    dx, dy = x - FEET[0], y - FEET[1]
    far = dy / (1 - PERSPECTIVE * dy)
    return dx * (1 + PERSPECTIVE * far), far


def screen(x: float, y: float) -> tuple[float, float]:
    """The way back of :func:`ground`."""
    size = 1 + PERSPECTIVE * y
    return FEET[0] + x / size, FEET[1] + y / size


def size_at(row: float) -> float:
    """How big things are on this row, 1.0 at the character's feet."""
    return 1 - PERSPECTIVE * (row - FEET[1])


def distance(dx: float, dy: float) -> float:
    """How far that is for the character, in left/right pixels."""
    return float(np.hypot(dx, dy / DEPTH))


# Sites built close together: another one's fence and lamp post run through the
# drawing round the board, and the whole of it fell to 0.47 (YES-BD2 #225, two of
# each side by side: the second 采石场 was never seen, 2 minutes of looking for
# it each time).  Then the sign alone is looked for, the same drawing on both
# kinds, and what stands beside it says which: a 伐木场 has the stump with the axe
# on its left and the logs on its right.  1151 pictures of a 领地, sign 0.60 and
# more: stump or logs 0.58-0.98 beside a 伐木场's, 0.35 at most beside a 采石场's.
SIGN = (72, 4, 132, 72)  # left, top, right, bottom in board_forest.png
SIGN_BESIDE = ((18, 28, 98, 112), (112, 14, 198, 96))
SIGN_ROOM = 6  # px it may be off, half size
SIGN_TO_BOARD = {QUARRY: (41, 17), FOREST: (-2, 21)}  # from its middle to the whole drawing's
SIGN_LEAST = {QUARRY: 0.70, FOREST: 0.60}  # 0.68 at most on other pages and in a cave
SIGN_WOOD_LEAST, SIGN_WOOD_MOST = 0.55, 0.36


@lru_cache(maxsize=None)
def _board_picture(site: str, turned: bool = False) -> np.ndarray:
    return image_io.read(ASSETS / f"board_{site}{'_turned' * turned}.png")


@lru_cache(maxsize=None)
def _board_at(site: str, step: int, turned: bool) -> tuple[np.ndarray, np.ndarray]:
    """The board as it looks in that part of the screen, half and quarter size."""
    size = size_at(BANDS[step][0]) / size_at((TURNED_BOARD_ROWS if turned else BOARD_ROWS)[site]) / 2
    cut = _board_picture(site, turned)
    return tuple(cv2.resize(cut, None, fx=size / part, fy=size / part, interpolation=cv2.INTER_AREA) for part in (1, 2))


# The screen in rows: the board is looked for in the size it has there.
ROUGH_LESS, ROUGH_OFF = 0.18, 5  # how much less alike and how far off in quarter size
BANDS = tuple((row, row - 75, row + 75) for row in range(40, 1080, 100))


# A second 采石场 or 伐木场 (the game allows two of each) stands clear of the
# first: their boards are at least this far apart on the ground, but for a turned
# one beside a plain one (board to board).  801 pictures of a 领地 with one of
# each: not once a second board, the turned one 0.49 at most.
APART = 400


def find_boards(frame: np.ndarray, site: str) -> list[Board]:
    """That kind's boards in a 1920x1080 picture, the surest first, two at most."""
    small = frame if frame.shape[1] == 960 else cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
    boards: list[Board] = []
    peaks = [(*peak, turned) for turned in (False, True) for peak in _peaks(small, site, turned)]
    peaks += [
        (*sign, False)
        for sign in _signs(small, site)
        if all(abs(sign[1] - x) > 120 or abs(sign[2] - y) > 90 for _, x, y, _ in peaks)
    ]
    for score, x, y, mirrored in sorted(peaks, reverse=True):
        board = Board(site, *ground(x, y), (x, y), score, mirrored)
        if not boards:
            boards.append(board)
        elif board.mirrored != boards[0].mirrored or distance(board.x - boards[0].x, board.y - boards[0].y) >= APART:
            return [*boards, board]
    return boards


def _best_near(
    small: np.ndarray, cut: np.ndarray, x: int, y: int, room: int, in_open: bool = False
) -> tuple[float, int, int]:
    """(how alike, left, top) of ``cut`` within ``room`` px of that place; -1
    where it is off the screen or, with ``in_open``, where buttons lie."""
    high, wide = cut.shape[:2]
    if in_open:
        left, top, right, bottom = (edge / 2 for edge in SCENE_BOX)
        if x < left or y < top or x + wide > right or y + high > bottom:
            return -1.0, x, y
    left, over = max(0, x - room), max(0, y - room)
    part = small[over : max(0, y + high + room), left : max(0, x + wide + room)]
    if part.shape[0] < high or part.shape[1] < wide:
        return -1.0, x, y
    _low, score, _at, (px, py) = cv2.minMaxLoc(zero_mean_response(part, cut))
    return float(score), left + px, over + py


def _peaks(small: np.ndarray, site: str, turned: bool) -> list[tuple[float, int, int]]:
    """(how alike, x, y) wherever the board may be; ``small`` is half size.
    Looked for in a quarter size picture first: eight times as fast."""
    tiny = cv2.resize(small, (480, 270), interpolation=cv2.INTER_AREA)
    peaks = []
    for step, (_row, top, bottom) in enumerate(BANDS):
        cut, rough = _board_at(site, step, turned)
        high, wide = rough.shape[:2]
        first = max(0, round(top / 4 - high / 2))
        strip = tiny[first : min(270, round(bottom / 4 + high / 2))]
        if strip.shape[0] < high:
            continue
        match = zero_mean_response(strip, rough)
        for _peak in range(2):
            _low, score, _at, (x, y) = cv2.minMaxLoc(match)
            if score < LEAST[site] - ROUGH_LESS:
                break
            match[max(0, y - high) : y + high, max(0, x - wide) : x + wide] = -1
            left, over = max(0, 2 * x - ROUGH_OFF), max(0, 2 * (first + y) - ROUGH_OFF)
            part = small[over : 2 * (first + y) + cut.shape[0] + ROUGH_OFF, left : 2 * x + cut.shape[1] + ROUGH_OFF]
            if part.shape[0] < cut.shape[0] or part.shape[1] < cut.shape[1]:
                continue
            _low, score, _at, (px, py) = cv2.minMaxLoc(zero_mean_response(part, cut))
            if score >= LEAST[site]:
                peaks.append((float(score), round((left + px + cut.shape[1] / 2) * 2), round((over + py + cut.shape[0] / 2) * 2)))
    return peaks


@lru_cache(maxsize=None)
def _sign_at(step: int) -> tuple[float, np.ndarray, np.ndarray, tuple[np.ndarray, ...]]:
    """Its size in that part of the screen; the sign in half and quarter size,
    and what may stand beside it in half size."""
    size = size_at(BANDS[step][0]) / size_at(BOARD_ROWS[FOREST]) / 2
    whole = _board_picture(FOREST)

    def cut(box, part=1):
        left, top, right, bottom = box
        return cv2.resize(whole[top:bottom, left:right], None, fx=size / part, fy=size / part, interpolation=cv2.INTER_AREA)

    return size, cut(SIGN), cut(SIGN, 2), tuple(cut(box) for box in SIGN_BESIDE)


def _signs(small: np.ndarray, site: str) -> list[tuple[float, int, int]]:
    """As :func:`_peaks`, by the sign alone and what stands beside it."""
    tiny = cv2.resize(small, (480, 270), interpolation=cv2.INTER_AREA)
    found = []
    for step, (_row, top, bottom) in enumerate(BANDS):
        size, sign, rough, beside = _sign_at(step)
        high, wide = rough.shape[:2]
        first = max(0, round(top / 4 - high / 2))
        strip = tiny[first : min(270, round(bottom / 4 + high / 2))]
        if strip.shape[0] < high:
            continue
        match = zero_mean_response(strip, rough)
        for _peak in range(4):
            _low, score, _at, (x, y) = cv2.minMaxLoc(match)
            if score < SIGN_LEAST[FOREST] - ROUGH_LESS:
                break
            match[max(0, y - high) : y + high, max(0, x - wide) : x + wide] = -1
            score, x, y = _best_near(small, sign, 2 * x, 2 * (first + y), ROUGH_OFF)
            if score < SIGN_LEAST[site]:
                continue
            wood = []
            for (left, over, *_), part in zip(SIGN_BESIDE, beside):
                at = round(x + (left - SIGN[0]) * size), round(y + (over - SIGN[1]) * size)
                wood.append(_best_near(small, part, *at, SIGN_ROOM, in_open=site == QUARRY)[0])
            if site == FOREST and max(wood) < SIGN_WOOD_LEAST:
                continue
            # No wood beside it, and both places in the open: a 采石场.
            if site == QUARRY and not all(-1 < alike <= SIGN_WOOD_MOST for alike in wood):
                continue
            to_x, to_y = SIGN_TO_BOARD[site]
            middle = x + sign.shape[1] / 2 + to_x * size, y + sign.shape[0] / 2 + to_y * size
            found.append((score, round(2 * middle[0]), round(2 * middle[1])))
    return found


def find_board(frame: np.ndarray, site: str) -> Board | None:
    """The surest of :func:`find_boards`, or None."""
    return next(iter(find_boards(frame, site)), None)


# How far she walked, read off two pictures: bits of the ground, quarter size,
# found again in the second.  At the edge of the land and along a house she slides
# aside, so the keys do not tell.
STEP_CUT = 14  # half a bit's side
STEP_MARGINS = (110, 450)  # px around the way the keys should have led
STEP_ALIKE = 0.6
STEP_NEAR = 24
STEP_VOTES = 15  # 41 of 43 steps with the near margin: 31 and more agree, within 15 px


def step_picture(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (480, 270), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(small, (3, 3), 0)


def moved(before: np.ndarray, after: np.ndarray, guess: tuple[float, float]) -> tuple[float, float] | None:
    """The way between two :func:`step_picture`, ground pixels; ``guess`` is
    where the keys should have led.  None when it cannot be told."""
    for margin in STEP_MARGINS:
        ways = _ways(before, after, guess, margin)
        if len(ways) < STEP_VOTES:
            continue
        near = (np.abs(ways[:, None] - ways[None]) <= STEP_NEAR).all(axis=2)
        most = near[near.sum(axis=1).argmax()]
        if most.sum() >= STEP_VOTES:
            x, y = np.median(ways[most], axis=0)
            return float(x), float(y)
    return None


def _ways(before: np.ndarray, after: np.ndarray, guess: tuple[float, float], margin: int) -> np.ndarray:
    half, ways = STEP_CUT, []
    for y in range(180, 960, 90):
        for x in range(300, 1700, 120):
            if abs(x - FEET[0]) < 120 and 380 < y < 640:
                continue  # the character
            bit = before[y // 4 - half : y // 4 + half, x // 4 - half : x // 4 + half]
            if bit.std() < 9:
                continue
            gx, gy = ground(x, y)
            to_x, to_y = screen(gx - guess[0], gy - guess[1])
            size = size_at(min(1000, max(80, to_y))) / size_at(y)
            bit = cv2.resize(bit, None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
            left, top = (max(0, int((min(pair) - margin) / 4) - half) for pair in ((x, to_x), (y, to_y)))
            right, bottom = (max(0, int((max(pair) + margin) / 4) + half) for pair in ((x, to_x), (y, to_y)))
            part = after[top:bottom, left:right]
            if part.shape[0] < bit.shape[0] or part.shape[1] < bit.shape[1]:
                continue
            _low, alike, _at, (px, py) = cv2.minMaxLoc(zero_mean_response(part, bit))
            if alike >= STEP_ALIKE:
                now = ground((left + px + bit.shape[1] / 2) * 4, (top + py + bit.shape[0] / 2) * 4)
                ways.append((gx - now[0], gy - now[1]))
    return np.array(ways, dtype=float).reshape(-1, 2)


# The menu of the U key: a white sheet over the right side.  The keys do not walk
# while it is open.  Share of white in its top, its bottom and its left side:
# 0.56 and more with it, 0.23 at most in 650 pictures without.
MENU_BOXES = ((1450, 300, 1790, 330), (1450, 740, 1790, 785), (1408, 330, 1430, 780))
MENU_WHITE, MENU_LEAST = 205, 0.4


def menu_open(frame: np.ndarray) -> bool:
    return all(
        float((frame[top:bottom, left:right].min(axis=2) > MENU_WHITE).mean()) >= MENU_LEAST
        for left, top, right, bottom in MENU_BOXES
    )


# How a place looks: a box standing on it, half size.
PATCH = (48, 42)
SCENE_BOX = (240, 110, 1900, 1000)  # inside it no button lies over the ground
# 757 filled places: 0.53 at most (99 of 100); 1150 bare ones: 0.60 and more (9 of 10).
EMPTY_LEAST = 0.60
# One side alone: 0.73 at most with an ore there.
HALF_EMPTY_LEAST = 0.76
# Smoke from the helper house blows over the first (an ore under it: up to 0.78),
# a gate post stands before the second, the edge of the site in the third; the
# last lies in the shade behind the front trees (a tree there: 0.71).
EMPTY_LEAST_AT = {(QUARRY, 6): 0.82, (QUARRY, 10): 0.80, (FOREST, 0): 0.68, (FOREST, 6): 0.80}
# A turned 伐木场, 54 trees in nine pictures: 0.76 at most.  (A turned 采石场 reads
# like a plain one: bare 0.82-0.97, an ore there 0.57 at most.)
TURNED_TREES_EMPTY_LEAST = 0.80


def place_on_screen(board: Board, place: int) -> tuple[float, float]:
    x, y = places(board)[place]
    return screen(board.x + x, board.y + y)


def _place_box(board: Board, place: int) -> tuple[float, float, float, float]:
    x, y = place_on_screen(board, place)
    size = size_at(y)
    return x - 48 * size, y - 70 * size, x + 48 * size, y + 14 * size


def in_sight(board: Board, place: int) -> bool:
    """Neither off the screen nor under a button."""
    left, top, right, bottom = _place_box(board, place)
    return left >= SCENE_BOX[0] and top >= SCENE_BOX[1] and right <= SCENE_BOX[2] and bottom <= SCENE_BOX[3]


def place_picture(frame: np.ndarray, board: Board, place: int) -> np.ndarray | None:
    """The bit of a 1920x1080 picture where that ore or tree would stand;
    None when it is not in sight."""
    if not in_sight(board, place):
        return None
    left, top, right, bottom = _place_box(board, place)
    cut = frame[round(top) : round(bottom), round(left) : round(right)]
    if board.mirrored:
        cut = cv2.flip(cut, 1)
    return cv2.GaussianBlur(cv2.resize(cut, PATCH, interpolation=cv2.INTER_AREA), (3, 3), 0)


@lru_cache(maxsize=None)
def _empty_places(site: str) -> tuple[np.ndarray, ...]:
    strip = image_io.read(ASSETS / f"empty_{site}.png")
    return tuple(strip[:, n * PATCH[0] : (n + 1) * PATCH[0]] for n in range(len(PLACES[site])))


def under_gain_lines(board: Board, place: int) -> bool:
    """「堅硬的木材×1」 lies there for some seconds after a hit: a full tree under
    it read as bare ground (2K clone, one tree left standing)."""
    left, top, right, bottom = _place_box(board, place)
    return GAIN_LINES[0] < right and left < GAIN_LINES[2] and GAIN_LINES[1] < bottom and top < GAIN_LINES[3]


def surely_empty(frame: np.ndarray, board: Board, place: int) -> bool:
    """The bare ground of that very place shows.  False also when it cannot
    be told: a key press there costs one empty swing, a skipped ore is lost."""
    seen = place_picture(frame, board, place)
    bare = _empty_places(board.site)[place]
    if seen is None or not bare.any():
        return False
    match = zero_mean_response(seen, bare[8:-8, 10:-10])
    least = EMPTY_LEAST_AT.get((board.site, place))
    if board.mirrored and board.site == FOREST:
        least = TURNED_TREES_EMPTY_LEAST
    if float(match.max()) >= (least or EMPTY_LEAST):
        return True
    if least or board.site != QUARRY:
        return False
    # An ore fills the whole box: one side of it bare is enough (the character,
    # the pet or a countdown often hides the other).
    sides = ((seen[:, :27], bare[8:-8, 3:21]), (seen[:, 21:], bare[8:-8, 27:45]))
    return any(float(zero_mean_response(part, ground).max()) >= HALF_EMPTY_LEAST for part, ground in sides)


# How big a tree is: its lower half, 130x130 px around the foot, half size.  A
# tree grows in three steps, about 5 minutes in all; only the last gives 坚硬木材.
TREE_SIZES = ("small", "middle", "full")
TREE_BOX = (130, 240, 20)  # px beside the trunk, above the foot and below it
TREE_CUT = (slice(10, 61), slice(10, 55))  # the rows and columns compared
TREE_SHIFT = 3
TREE_SEEN = 0.35  # this much of it free of the character and the bubbles
# 65 felled trees, each against the pictures of the others: all 12 small ones and
# 8 of 12 middle ones told from the full ones, 1 of 41 full ones taken for smaller.


@lru_cache(maxsize=1)
def _tree_pictures() -> tuple[np.ndarray, ...]:
    strip = image_io.read(ASSETS / "tree_sizes.png").astype(np.float32)
    return tuple(strip[:, n * 65 : (n + 1) * 65][TREE_CUT] for n in range(len(TREE_SIZES)))


def _tree_picture(frame: np.ndarray, board: Board, place: int) -> tuple[np.ndarray, np.ndarray] | None:
    """That tree, and where nothing stands before it: the character shows as a
    bright green shape through the leaves, she and the bubbles are bright."""
    x, y = place_on_screen(board, place)
    size = size_at(y)
    left, right = round(x - TREE_BOX[0] * size), round(x + TREE_BOX[0] * size)
    top, bottom = round(y - TREE_BOX[1] * size), round(y + TREE_BOX[2] * size)
    if left < 0 or top < 0 or right > frame.shape[1] or bottom > frame.shape[0]:
        return None
    cut = cv2.resize(frame[top:bottom, left:right], (130, 130), interpolation=cv2.INTER_AREA).astype(np.int16)
    if board.mirrored:
        cut = cut[:, ::-1]
    blue, green, red = cut[..., 0], cut[..., 1], cut[..., 2]
    before = (green - red > 45) | (cut.min(axis=2) > 150) | ((red - blue > 50) & (red > 170))
    free = 1 - cv2.dilate(before.astype(np.uint8), np.ones((5, 5), np.uint8))
    soft = cv2.GaussianBlur(cut.astype(np.uint8), (5, 5), 0)
    half = cv2.resize(soft, (65, 65), interpolation=cv2.INTER_AREA).astype(np.float32)
    return half, cv2.resize(free, (65, 65), interpolation=cv2.INTER_NEAREST).astype(np.float32)


def _alike(seen: np.ndarray, free: np.ndarray, known: np.ndarray) -> float:
    """How alike two pictures are where ``free``, -1 to 1."""
    weight = free[..., None]
    share = float(free.sum())
    a = seen - (seen * weight).sum(axis=(0, 1)) / share
    b = known - (known * weight).sum(axis=(0, 1)) / share
    return float((a * b * weight).sum() / np.sqrt((a * a * weight).sum() * (b * b * weight).sum() + 1e-6))


def tree_size(frame: np.ndarray, board: Board, place: int) -> str | None:
    """How far the tree at that place has grown; None when it cannot be told."""
    picture = _tree_picture(frame, board, place)
    if picture is None:
        return None
    whole, free = picture
    rows, columns = TREE_CUT
    scores = [-1.0] * len(TREE_SIZES)
    for down in range(-TREE_SHIFT, TREE_SHIFT + 1):
        for along in range(-TREE_SHIFT, TREE_SHIFT + 1):
            at = (slice(rows.start + down, rows.stop + down), slice(columns.start + along, columns.stop + along))
            if free[at].mean() < TREE_SEEN:
                continue
            for n, known in enumerate(_tree_pictures()):
                scores[n] = max(scores[n], _alike(whole[at], free[at], known))
    best = max(range(len(scores)), key=scores.__getitem__)
    return TREE_SIZES[best] if scores[best] > 0 else None


def still_growing(frame: np.ndarray, board: Board, place: int) -> bool:
    """A tree that is worth waiting for.  In doubt it is felled."""
    return board.site == FOREST and tree_size(frame, board, place) in ("small", "middle")


# The gains at the left: 「鐵礦石×2」, one line each.
GAINS_ROI = (150, 420, 420, 340)
GAIN_LINES = (150, 420, 600, 760)  # what their blue bars cover: left, top, right, bottom
# The 简中 client's names; the 繁中 ones (碎石塊, 堅硬的木材) read the same here.
ITEMS = {
    "石头": ("碎石块", "石头", "碎石", "rock"),
    "铜矿石": ("铜矿", "copperore"),
    "铁矿石": ("铁矿", "ironore"),
    "银矿石": ("银矿", "silverore"),
    "金矿石": ("金矿", "goldore"),
    "树枝": ("树枝", "branch"),
    "坚硬木材": ("坚硬", "sturdy"),
    "普通木材": ("普通木", "lumber"),
}


def gain(text: str) -> tuple[str, int] | None:
    """One line of the gains: (item, how many)."""
    words = re.sub(r"\s", "", str(text)).lower()
    number = re.search(r"[x×X*＊✕]?(\d{1,3})$", words)
    if not number:
        return None
    for item, names in ITEMS.items():
        if any(name in words for name in names):
            return item, int(number.group(1))
    return None
