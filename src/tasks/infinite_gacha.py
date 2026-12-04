"""特别无限抽抽乐: reading the 10-pull result page (Leo 2026-12-04).

The 3.5 anniversary pull can be drawn again and again until the player buys
the result they like.  The task (src/tasks/InfiniteGachaTask.py) presses
再抽一次 until the page holds what the player asked for; this file only
reads a result page and says whether it is that.

What a result page shows (Leo's 2K frames, 繁中, 2026-12-04): ten costume
cards in one row, five on the left and five on the right with a wider gap
between them.  Each card has the costume's face, its stars in gold under it
and its element below; a 5★ card stands on a rainbow column, a 4★ one on a
violet one.  再抽一次 and 确定结果/购买 sit bottom right.

- Stars: the gold stars of one card touch each other, so they read as one
  gold bar ~14 px a star wide (1080p): 3★ 41-42, 4★ 55-56, 5★ 70.
  The bars also say where each card is, so no card place is written down.
- Rainbow: the column above a 5★ card has green/yellow/cyan colour; above
  every other card it is grey (saturation 3-11).  A card is SSR when its
  stars say 5 OR its column is rainbow (Leo: each check two ways, either is
  enough) — a missed SSR would be drawn away for good, a wrong one only
  stops the run for the player to look.
- Costume: the face is the costume's own art, the same picture as the
  tool's character list (fiend_hunt/data/costumes, souseha).  On Leo's two
  frames all 20 cards matched their costume at 0.89-0.99 while the next
  best costume reached 0.70 at most (傑登 漫畫研究社 vs 美少女信奉者), with
  the portrait at 380 px on a 1440 p game (285 px at 1080p).
  Leo 「辨識速度要快，服裝辨識可以嚴謹一點」: every look only scores the
  costumes the player wants (fast); a card that passes is then scored
  against every costume of the list and must win clearly (strict).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Iterable

import cv2
import numpy as np

from src.utils.image_utils import template_match_response

REFERENCE_WIDTH, REFERENCE_HEIGHT = 1920, 1080
# Everything is read on the frame shrunk to half of 1920x1080 (fast; the
# faces are large and the stars are bars, nothing small is read here).
WORK_SCALE = 0.5
CARD_COUNT = 10

# Stars (1080p reference): the band the gold bars stand in.
STAR_BAND = (640, 692)
STAR_PITCH = 14.0  # one star's width in a bar
STAR_MIN_WIDTH, STAR_MAX_WIDTH = 30, 82  # 3★ 41 … 5★ 70, with room
STAR_MIN_HEIGHT, STAR_MAX_HEIGHT = 5, 16
STAR_HUE = (15, 35)
STAR_MIN_SAT, STAR_MIN_VAL = 110, 170
# Gold pieces of one bar closer than this (a star drawn apart) are one bar.
STAR_JOIN_GAP = 6
# Cards stand ~120 px apart (139 across the middle gap).
CARD_MIN_GAP = 90
VALID_STARS = (3, 4, 5)

# Rainbow column above a card (reference px from the bar's centre).
RAINBOW_ABOVE = (350, 316)  # from bar y - 350 to bar y - 316
RAINBOW_HALF = 40
RAINBOW_MIN_SAT = 60
RAINBOW_HUE = (20, 130)  # yellow … green … cyan; violet (4★) is ~130-150
RAINBOW_MIN_SHARE = 0.12  # Leo's frames: 0.29-0.44 on 5★, 0.00 elsewhere

# The face (reference px from the bar's centre): above the stars, inside
# the card's frame.
FACE_TOP, FACE_BOTTOM = 219, 76
FACE_HALF = 34
PORTRAIT_SIZE = 285  # a portrait at 1080p, as big as the card's art
PORTRAIT_STEPS = (0.95, 1.0, 1.05)

# Scores (TM_CCOEFF_NORMED).  Right costume 0.89-0.99, wrong ones <= 0.70.
MATCH_MIN = 0.82
MAYBE_MIN = 0.72  # between this and MATCH_MIN: looked at again, then asked
MATCH_MARGIN = 0.10  # ahead of every other costume of the list


@dataclass(frozen=True)
class Card:
    x: float  # bar centre, 1080p reference
    y: float
    stars: int
    rainbow: bool

    @property
    def ssr(self) -> bool:
        return self.stars >= 5 or self.rainbow


@dataclass(frozen=True)
class Page:
    cards: tuple[Card, ...]

    @property
    def complete(self) -> bool:
        return len(self.cards) == CARD_COUNT and all(c.stars in VALID_STARS for c in self.cards)

    @property
    def ssr_count(self) -> int:
        return sum(1 for card in self.cards if card.ssr)

    def stars_line(self) -> str:
        return " ".join(f"{card.stars}★" + ("彩" if card.rainbow and card.stars < 5 else "") for card in self.cards)

    def same_cards(self, other: "Page | None") -> bool:
        """The same stars on the same places (the page stopped moving)."""
        if other is None or len(other.cards) != len(self.cards):
            return False
        return all(
            a.stars == b.stars and abs(a.x - b.x) <= 4 and abs(a.y - b.y) <= 4
            for a, b in zip(self.cards, other.cards)
        )


def work_image(frame: np.ndarray) -> np.ndarray:
    """The frame at WORK_SCALE of 1920x1080 (BGR)."""
    size = (round(REFERENCE_WIDTH * WORK_SCALE), round(REFERENCE_HEIGHT * WORK_SCALE))
    if frame.shape[1] == size[0] and frame.shape[0] == size[1]:
        return frame
    interpolation = cv2.INTER_AREA if frame.shape[1] > size[0] else cv2.INTER_LINEAR
    return cv2.resize(frame, size, interpolation=interpolation)


def _ref(value: float) -> int:
    return int(round(value * WORK_SCALE))


def star_bars(small: np.ndarray) -> list[tuple[float, float, float]]:
    """Gold bars in the star band: (x, y, width) in reference px, left to right."""
    top, bottom = _ref(STAR_BAND[0]), _ref(STAR_BAND[1])
    band = small[top:bottom]
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    mask = (
        (hsv[..., 0] >= STAR_HUE[0])
        & (hsv[..., 0] <= STAR_HUE[1])
        & (hsv[..., 1] >= STAR_MIN_SAT)
        & (hsv[..., 2] >= STAR_MIN_VAL)
    ).astype(np.uint8)
    count, _labels, stats, _centres = cv2.connectedComponentsWithStats(mask)
    pieces = []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        if area < 3:
            continue
        pieces.append([x, y, x + w, y + h])
    pieces.sort()
    joined: list[list[int]] = []
    gap = STAR_JOIN_GAP * WORK_SCALE
    for piece in pieces:
        if joined and piece[0] - joined[-1][2] <= gap and abs(piece[1] - joined[-1][1]) <= 4:
            last = joined[-1]
            last[1], last[2], last[3] = min(last[1], piece[1]), max(last[2], piece[2]), max(last[3], piece[3])
        else:
            joined.append(list(piece))
    bars = []
    for x0, y0, x1, y1 in joined:
        width, height = (x1 - x0) / WORK_SCALE, (y1 - y0) / WORK_SCALE
        if not (STAR_MIN_WIDTH <= width <= STAR_MAX_WIDTH and STAR_MIN_HEIGHT <= height <= STAR_MAX_HEIGHT):
            continue
        bars.append(((x0 + x1) / 2 / WORK_SCALE, top / WORK_SCALE + (y0 + y1) / 2 / WORK_SCALE, width))
    return bars


def stars_of(width: float) -> int:
    return int(round(width / STAR_PITCH))


def rainbow_at(small: np.ndarray, x: float, y: float) -> bool:
    top, bottom = _ref(y - RAINBOW_ABOVE[0]), _ref(y - RAINBOW_ABOVE[1])
    left, right = _ref(x - RAINBOW_HALF), _ref(x + RAINBOW_HALF)
    if top < 0 or left < 0 or right > small.shape[1]:
        return False
    strip = cv2.cvtColor(small[top:bottom, left:right], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    if not len(strip):
        return False
    coloured = strip[strip[:, 1] >= RAINBOW_MIN_SAT]
    if not len(coloured):
        return False
    warm = coloured[(coloured[:, 0] >= RAINBOW_HUE[0]) & (coloured[:, 0] <= RAINBOW_HUE[1])]
    return len(warm) / len(strip) >= RAINBOW_MIN_SHARE


def read_page(frame: np.ndarray) -> Page:
    """The cards on a result page (empty or short when it is not one)."""
    small = work_image(frame)
    cards: list[Card] = []
    for x, y, width in star_bars(small):
        if cards and x - cards[-1].x < CARD_MIN_GAP:
            return Page(())  # two bars on one card: not the result page
        cards.append(Card(x, y, stars_of(width), rainbow_at(small, x, y)))
    if cards and max(c.y for c in cards) - min(c.y for c in cards) > 8:
        return Page(())  # not one row
    return Page(tuple(cards))


def face(small: np.ndarray, card: Card) -> np.ndarray:
    top, bottom = _ref(card.y - FACE_TOP), _ref(card.y - FACE_BOTTOM)
    left, right = _ref(card.x - FACE_HALF), _ref(card.x + FACE_HALF)
    return small[max(0, top):bottom, max(0, left):right]


@lru_cache(maxsize=1024)
def _sized(costume_id: str, size: int) -> np.ndarray | None:
    from src.tasks.fiend_hunt import costumes

    picture = costumes.picture(costume_id)
    if picture is None:
        return None
    if picture.ndim == 2:
        picture = cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR)
    return cv2.resize(picture, (size, size), interpolation=cv2.INTER_AREA)


def portrait_sizes() -> tuple[int, ...]:
    return tuple(int(round(PORTRAIT_SIZE * WORK_SCALE * step)) for step in PORTRAIT_STEPS)


def score(art: np.ndarray, costume_id: str, sizes: Iterable[int] | None = None, load=_sized) -> float:
    """How well a card's face matches a costume's portrait (-1 … 1)."""
    best = -1.0
    if art.size == 0:
        return best
    for size in sizes or portrait_sizes():
        picture = load(costume_id, size)
        if picture is None or picture.shape[0] < art.shape[0] or picture.shape[1] < art.shape[1]:
            continue
        best = max(best, float(template_match_response(picture, art, zero_mean=True).max()))
    return best


@dataclass(frozen=True)
class Found:
    costume: str
    card: int  # 0-based, left to right; -1 = not on the page
    score: float
    sure: bool  # passed the strict check against every costume
    maybe: bool = False  # close, not sure: look again / ask the player
    runner_up: str = ""
    runner_up_score: float = -1.0


def find_costume(
    small: np.ndarray,
    page: Page,
    costume_id: str,
    every: Callable[[], Iterable[str]],
    load=_sized,
    taken: Iterable[int] = (),
) -> Found:
    """Is ``costume_id`` on the page?  Its best card, checked strictly."""
    taken = set(taken)
    best, best_card = -1.0, -1
    arts = [face(small, card) for card in page.cards]
    for index, art in enumerate(arts):
        if index in taken:
            continue
        value = score(art, costume_id, load=load)
        if value > best:
            best, best_card = value, index
    if best < MAYBE_MIN:
        return Found(costume_id, -1, best, False)
    # Strict: the card against every costume; the wanted one must win clearly.
    art = arts[best_card]
    rival, rival_score = "", -1.0
    for other in every():
        if other == costume_id:
            continue
        value = score(art, other, load=load)
        if value > rival_score:
            rival, rival_score = other, value
    sure = best >= MATCH_MIN and best - rival_score >= MATCH_MARGIN
    return Found(costume_id, best_card, best, sure, maybe=not sure and best >= rival_score, runner_up=rival, runner_up_score=rival_score)


@dataclass(frozen=True)
class Goal:
    """What the player waits for; both parts set = both must hold (Leo)."""

    wanted: tuple[str, ...] = ()
    min_ssr: int = 0

    @property
    def empty(self) -> bool:
        return not self.wanted and self.min_ssr <= 0


@dataclass(frozen=True)
class Verdict:
    met: bool
    maybe: bool  # a wanted costume looked close but not sure
    ssr: int
    found: tuple[Found, ...] = field(default_factory=tuple)

    def missing(self) -> tuple[str, ...]:
        return tuple(f.costume for f in self.found if not f.sure)


def judge(
    frame: np.ndarray,
    page: Page,
    goal: Goal,
    every: Callable[[], Iterable[str]],
    load=_sized,
) -> Verdict:
    """Does a complete result page hold the goal?"""
    ssr = page.ssr_count
    ssr_ok = ssr >= goal.min_ssr
    found: list[Found] = []
    if goal.wanted and ssr_ok:  # no SSR enough: nothing to score (fast)
        small = work_image(frame)
        # Quick pass first: one wanted costume nowhere near any card = not
        # met and not maybe, so no card is checked against every costume
        # (that strict check takes seconds; with two wanted costumes one of
        # them often shows alone, Leo 「速度要快」).
        arts = [face(small, card) for card in page.cards]
        far = []
        for costume_id in goal.wanted:
            best = max((score(art, costume_id, load=load) for art in arts), default=-1.0)
            if best < MAYBE_MIN:
                far.append(Found(costume_id, -1, best, False))
        if far:
            return Verdict(False, False, ssr, tuple(far))
        taken: set[int] = set()
        for costume_id in goal.wanted:
            hit = find_costume(small, page, costume_id, every, load=load, taken=taken)
            if hit.sure:
                taken.add(hit.card)
            found.append(hit)
    costumes_ok = all(f.sure for f in found) if goal.wanted else True
    met = ssr_ok and costumes_ok and (not goal.wanted or len(found) == len(goal.wanted))
    maybe = ssr_ok and not met and bool(found) and all(f.sure or f.maybe for f in found)
    return Verdict(met, maybe, ssr, tuple(found))


# Leo 2026-12-04 「想要服裝最多5套」: the picker holds five, older settings
# with more are cut to the first five.
MAX_WANTED = 5

# Costumes the 特别无限抽抽乐 can't give (Leo 2026-12-04 「純白聖誕不要在裡面」):
# left out of the picker and of the look-alike check.
NOT_IN_POOL = frozenset({"SacredJustia_2"})  # 朱斯缇亚 纯白圣诞


def in_pool(costume) -> bool:
    return not costume.temporary and costume.id not in NOT_IN_POOL


def every_costume() -> tuple[str, ...]:
    """Every costume of the tool's list the 抽抽乐 can give."""
    from src.tasks.fiend_hunt import costumes

    book = costumes.book()
    return tuple(
        costume.id
        for character in book.characters
        for costume in book.costumes(character.name)
        if in_pool(costume)
    )


def costume_label(costume_id: str, traditional: bool = True) -> str:
    """「角色 服装」 in the player's script, or the id when unknown."""
    from src.tasks.fiend_hunt import costumes

    book = costumes.book()
    costume = book.costume(costume_id)
    if costume is None:
        return costume_id
    lang = "zh_tw" if traditional else "zh_cn"
    character = next((c for c in book.characters if c.name == costume.character), None)
    who = (character.names.get(lang) if character else "") or costume.character
    return f"{who}「{costume.names.get(lang) or costume.name}」"
