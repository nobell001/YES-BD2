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
- Shimmer (player 2026-12-05 「两三分钟就会有1次无法确认角色，要手动确认」):
  a light sweeps over the 5★ cards (and some 4★ ones, 克莉) now and then.
  Proven on the 4K 桌面分身 (简中, 25 result pages x 6 frames, 1500 card
  looks): on the raw picture the right costume was always the best, but
  26 looks fell under 0.82 (5★ to 0.78, 雷比亚 to 0.71, 克莉 to 0.69), and
  a wanted costume read in such a frame stopped the run 「不够确定」 (or,
  under 0.72, was drawn away).  The light is smooth colour, the face's
  lines are not: both pictures are compared on their detail (the picture
  minus a blurred copy).  Same 1500 looks: right costume 0.75-0.91, the
  best other costume <= 0.49 (米凯拉 vs 奥利维耶 万圣), gap >= 0.40; no look
  under the bar.  A card still not sure is looked at on a few more frames
  before the player is asked.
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

# Scores (TM_CCOEFF_NORMED on the detail pictures, DETAIL_BLUR).  Live:
# right costume 0.75-0.91 under the light, other costumes <= 0.49 (raw-picture
# bars were 0.82/0.72/0.10).
DETAIL_BLUR = 4.0  # Gaussian sigma (work-image px) taken away from both pictures
MATCH_MIN = 0.60
MAYBE_MIN = 0.52  # between this and MATCH_MIN: looked at again, then asked
MATCH_MARGIN = 0.15  # ahead of every other costume of the list
RELOOK_FRAMES = 3  # more frames looked at before a 「not sure」 stops the run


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


def detail(picture: np.ndarray) -> np.ndarray:
    """The picture's lines without its smooth colour (the 5★ shimmer)."""
    image = picture.astype(np.float32)
    return image - cv2.GaussianBlur(image, (0, 0), DETAIL_BLUR)


@lru_cache(maxsize=1024)
def _detail_sized(costume_id: str, size: int) -> np.ndarray | None:
    picture = _sized(costume_id, size)
    return None if picture is None else detail(picture)


def portrait_sizes() -> tuple[int, ...]:
    return tuple(int(round(PORTRAIT_SIZE * WORK_SCALE * step)) for step in PORTRAIT_STEPS)


def score(art, costume_id: str, sizes: Iterable[int] | None = None, load=_detail_sized) -> float:
    """How well a card's face matches a costume's portrait (-1 … 1).

    ``art`` is one face or the same card's face on several frames (the
    best counts: the shimmer only takes away)."""
    faces = art if isinstance(art, (list, tuple)) else [art]
    best = -1.0
    for one in faces:
        if one.size == 0:
            continue
        lines = one if one.dtype == np.float32 else detail(one)
        for size in sizes or portrait_sizes():
            picture = load(costume_id, size)
            if picture is None or picture.shape[0] < lines.shape[0] or picture.shape[1] < lines.shape[1]:
                continue
            best = max(best, float(template_match_response(picture, lines, zero_mean=True).max()))
    return best


def card_faces(smalls: Iterable[np.ndarray], page: Page) -> list[list[np.ndarray]]:
    """Each card's face (detail picture) on every work image."""
    smalls = list(smalls)
    faces = [[face(small, card) for small in smalls] for card in page.cards]
    return [[detail(art) for art in arts if art.size] for arts in faces]


@dataclass(frozen=True)
class Found:
    costume: str
    card: int  # 0-based, left to right; -1 = not on the page
    score: float
    sure: bool  # passed the strict check against every costume
    maybe: bool = False  # close, not sure: look again / ask the player
    runner_up: str = ""
    runner_up_score: float = -1.0
    strict: bool = True  # False: close, but not checked against every costume (another wanted one is far)


def find_costume(
    small: np.ndarray,
    page: Page,
    costume_id: str,
    every: Callable[[], Iterable[str]],
    load=_detail_sized,
    taken: Iterable[int] = (),
    arts: list | None = None,
) -> Found:
    """Is ``costume_id`` on the page?  Its best card, checked strictly."""
    taken = set(taken)
    best, best_card = -1.0, -1
    if arts is None:
        arts = card_faces([small], page)
    for index, art in enumerate(arts):
        if index in taken or not card_can_be(page.cards[index], costume_id):
            continue
        value = score(art, costume_id, load=load)
        if value > best:
            best, best_card = value, index
    if best < MAYBE_MIN:
        return Found(costume_id, -1, best, False)
    # Strict: the card against every costume of its star count; the wanted
    # one must win clearly.
    art = arts[best_card]
    card = page.cards[best_card]
    rival, rival_score = "", -1.0
    for other in every():
        if other == costume_id or not card_can_be(card, other):
            continue
        value = score(art, other, load=load)
        if value > rival_score:
            rival, rival_score = other, value
    sure = best >= MATCH_MIN and best - rival_score >= MATCH_MARGIN
    return Found(costume_id, best_card, best, sure, maybe=not sure and best >= rival_score, runner_up=rival, runner_up_score=rival_score)


@dataclass(frozen=True)
class Goal:
    """What the player waits for; every part set must hold (Leo).

    ``wanted``: all of these on the page (at most MAX_WANTED).  ``pool`` +
    ``pool_min`` (player 2026-12-06 「选择一个想要的范围(几十套服装)，再限制
    至少抽到多少件才停止」): at least ``pool_min`` cards of the page are
    costumes of ``pool`` (each card counts, so a costume drawn twice counts
    twice: a page the player may want is never drawn away)."""

    wanted: tuple[str, ...] = ()
    min_ssr: int = 0
    pool: tuple[str, ...] = ()
    pool_min: int = 0

    @property
    def pool_on(self) -> bool:
        return bool(self.pool) and self.pool_min > 0

    @property
    def pool_need(self) -> int:
        return min(self.pool_min, CARD_COUNT) if self.pool_on else 0

    @property
    def empty(self) -> bool:
        return not self.wanted and self.min_ssr <= 0 and not self.pool_on


@dataclass(frozen=True)
class Verdict:
    met: bool
    maybe: bool  # a wanted costume looked close but not sure
    ssr: int
    found: tuple[Found, ...] = field(default_factory=tuple)
    pool_found: tuple[Found, ...] = field(default_factory=tuple)  # one per card that looked like a pool costume

    @property
    def pool_sure(self) -> int:
        return sum(1 for f in self.pool_found if f.sure)

    def missing(self) -> tuple[str, ...]:
        """Wanted costumes not near any card of the page."""
        return tuple(f.costume for f in self.found if f.card < 0)


def judge(
    frame: np.ndarray,
    page: Page,
    goal: Goal,
    every: Callable[[], Iterable[str]],
    load=_detail_sized,
    more: Iterable[np.ndarray] = (),
) -> Verdict:
    """Does a complete result page hold the goal?

    ``more``: the same page on later frames; each card counts its best
    look (the 5★ shimmer moves on)."""
    ssr = page.ssr_count
    ssr_ok = ssr >= goal.min_ssr
    if not ssr_ok or not (goal.wanted or goal.pool_on):  # no SSR enough: nothing to score (fast)
        return verdict_of((), ssr, goal)
    small = work_image(frame)
    smalls = [small] + [work_image(other) for other in more]
    arts = card_faces(smalls, page)
    quick: list[Found] = []
    if goal.wanted:
        # Quick pass first: one wanted costume nowhere near any card = not
        # met and not maybe, so no card is checked against every costume
        # (that strict check takes seconds; with two wanted costumes one of
        # them often shows alone, Leo 「速度要快」).
        far = False
        for costume_id in goal.wanted:
            # Only cards of the costume's own star count (Leo 2026-12-06 「好可以」
            # to the speed-up: a 5★ costume is not scored on 3★/4★ cards).
            scores = [
                score(art, costume_id, load=load) if card_can_be(card, costume_id) else -1.0
                for art, card in zip(arts, page.cards)
            ]
            best = max(scores, default=-1.0)
            if best < MAYBE_MIN:
                far = True
                quick.append(Found(costume_id, -1, best, False))
            else:
                quick.append(Found(costume_id, scores.index(best), best, False, strict=False))
        if far:
            return Verdict(False, False, ssr, tuple(quick))
    pool_quick: list[Found] = []
    if goal.pool_on:
        pool_quick = pool_candidates(page, arts, goal.pool, load=load)
        if len(pool_quick) < goal.pool_need:
            # Not enough cards even look like a pool costume: not met, no
            # strict check (the common page, fast).
            return Verdict(False, False, ssr, tuple(quick), tuple(pool_quick))
    found: list[Found] = []
    if goal.wanted:
        taken: set[int] = set()
        for costume_id in goal.wanted:
            hit = find_costume(small, page, costume_id, every, load=load, taken=taken, arts=arts)
            if hit.sure:
                taken.add(hit.card)
            found.append(hit)
    pool_found: list[Found] = []
    if goal.pool_on:
        pool_found = pool_strict(page, arts, pool_quick, goal.pool_need, every, load=load)
    return verdict_of(found, ssr, goal, pool_found)


@lru_cache(maxsize=1)
def _stars_by_costume() -> dict[str, int]:
    from src.tasks.fiend_hunt import costumes

    book = costumes.book()
    return {
        costume.id: int(character.star or 0)
        for character in book.characters
        for costume in book.costumes(character.name)
    }


def card_can_be(card: Card, costume_id: str) -> bool:
    """A card can only be a costume of its own star count (the list's 133
    5★ / 13 4★ / 16 3★ match the pull's odds table, and all 80 fixture
    cards' costumes have their card's stars).  A rainbow card may also be
    any 5★ one; an unknown star count rules nothing out."""
    star = _stars_by_costume().get(costume_id, 0)
    return not star or star == card.stars or (card.rainbow and star == 5)


def pool_candidates(page: Page, arts: list, pool: Iterable[str], load=_detail_sized) -> list[Found]:
    """Quick pass of the 范围 goal: each card's best costume of ``pool`` (only
    costumes of the card's star count are scored: a page of 3★/4★ cards
    against a 5★ range costs nothing), kept when it is close enough."""
    pool = tuple(pool)
    hits = []
    for index, card in enumerate(page.cards):
        best, best_id = -1.0, ""
        for costume_id in pool:
            if not card_can_be(card, costume_id):
                continue
            value = score(arts[index], costume_id, load=load)
            if value > best:
                best, best_id = value, costume_id
        if best >= MAYBE_MIN:
            hits.append(Found(best_id, index, best, False, strict=False))
    return hits


def pool_strict(
    page: Page,
    arts: list,
    candidates: list[Found],
    need: int,
    every: Callable[[], Iterable[str]],
    load=_detail_sized,
) -> list[Found]:
    """Each candidate card against every costume of its star count; the pool
    costume must win clearly (the same rule as a wanted costume).  Stops as
    soon as the answer is known (enough sure, or too few left)."""
    every_ids = tuple(every())
    done: list[Found] = []
    rest = sorted(candidates, key=lambda f: f.score, reverse=True)
    while rest:
        sure = sum(1 for f in done if f.sure)
        could = sum(1 for f in done if f.sure or f.maybe) + len(rest)
        if sure >= need or could < need:
            break
        f = rest.pop(0)
        card = page.cards[f.card]
        rival, rival_score = "", -1.0
        for other in every_ids:
            if other == f.costume or not card_can_be(card, other):
                continue
            value = score(arts[f.card], other, load=load)
            if value > rival_score:
                rival, rival_score = other, value
        sure_now = f.score >= MATCH_MIN and f.score - rival_score >= MATCH_MARGIN
        done.append(
            Found(
                f.costume,
                f.card,
                f.score,
                sure_now,
                maybe=not sure_now and f.score >= rival_score,
                runner_up=rival,
                runner_up_score=rival_score,
            )
        )
    return done + rest


def verdict_of(found: Iterable[Found], ssr: int, goal: Goal, pool_found: Iterable[Found] = ()) -> Verdict:
    """Met / maybe from each wanted costume's finding and the 范围 cards
    (also after a card's name was read)."""
    found = tuple(found)
    pool_found = tuple(pool_found)
    ssr_ok = ssr >= goal.min_ssr
    costumes_ok = all(f.sure for f in found) if goal.wanted else True
    wanted_ok = costumes_ok and (not goal.wanted or len(found) == len(goal.wanted))
    pool_sure = sum(1 for f in pool_found if f.sure)
    pool_close = sum(1 for f in pool_found if f.sure or f.maybe)
    pool_ok = not goal.pool_on or pool_sure >= goal.pool_need
    met = ssr_ok and wanted_ok and pool_ok
    wanted_could = not goal.wanted or (len(found) == len(goal.wanted) and all(f.sure or f.maybe for f in found))
    pool_could = not goal.pool_on or pool_close >= goal.pool_need
    any_maybe = any(f.maybe for f in found + pool_found)
    maybe = ssr_ok and not met and wanted_could and pool_could and any_maybe
    return Verdict(met, maybe, ssr, found, pool_found)


# The card's own name (Leo 2026-12-05 「不夠確定的服裝 你可以在抽卡結算畫面點開
# 該服裝看服裝名稱是否和目標服裝接近」): tapping a card's face opens its detail,
# costume name on the first line, character on the second, then 「服装」
# (4K 桌面分身 简中 2026-12-05: 热火涂鸦 / 安娜塔西亚, 卢戈猎人 / 君特).
# Names count only when exactly the same (no 「closest guess」, Leo).


def _plain(text: str) -> str:
    from src.utils.game_text import to_tool_text

    return "".join(ch for ch in to_tool_text(text, False) if ch.isalnum())


def _names_of(book, costume) -> tuple[set[str], set[str]]:
    character = next((c for c in book.characters if c.name == costume.character), None)
    costume_words = {_plain(costume.names.get(lang) or "") for lang in ("zh_cn", "zh_tw")} | {_plain(costume.name)}
    who_words = {_plain(costume.character)}
    if character is not None:
        who_words |= {_plain(character.names.get(lang) or "") for lang in ("zh_cn", "zh_tw")}
    costume_words.discard("")
    who_words.discard("")
    return costume_words, who_words


def _named(seen: str, book, costume) -> bool:
    costume_words, who_words = _names_of(book, costume)
    return any(word in seen for word in costume_words) and any(word in seen for word in who_words)


def name_says(text: str, costume_id: str) -> bool | None:
    """Does a card detail's text name ``costume_id``?

    True: its costume name and its character's name are both there, exactly
    (two characters can share a costume name).  False: the text names
    another costume of the list exactly.  None: nothing read, or a misread
    that names no costume (then the player is asked; a good result is never
    drawn away on a misread).  繁中 text is compared as tool text
    (game_text), so both clients' names count."""
    from src.tasks.fiend_hunt import costumes

    seen = _plain(text)
    if not seen:
        return None
    book = costumes.book()
    costume = book.costume(costume_id)
    if costume is not None and _named(seen, book, costume):
        return True
    for character in book.characters:
        for other in book.costumes(character.name):
            if other.id != costume_id and _named(seen, book, other):
                return False
    return None


# Leo 2026-12-04 「想要服裝最多5套」: the picker holds five, older settings
# with more are cut to the first five.
MAX_WANTED = 5

# Costumes the 特别无限抽抽乐 can't give (Leo 2026-12-04 「純白聖誕不要在裡面」,
# 2026-12-05 「點開抽卡池確認 不在卡池的服裝就把它從工具移除」): left out of the
# picker and of the look-alike check.  Read off the pull's 查看概率 list
# (4K 桌面分身 简中 2026-12-05, 162 costumes, 2026-12-03 ~ 2027-01-28).  The
# list names only the character; tapping a row opens that costume with its
# name, so the costumes below were read off the game itself (an icon guess
# had been proven wrong by live pulls: 伊柯利普斯 海滨度假, 墨菲亚 使徒 are in).
NOT_IN_POOL = frozenset(
    {
        "SacredJustia_2",  # 神圣悠丝缇亚 纯白圣诞
        # Collaboration characters, none in the list.
        "Roxy_1", "Roxy_2", "Eris_1", "Eris_2",
        "Yomi_1", "Yozakura_1", "Hikage_1", "Yumi_1",
        "GoblinSlayer_1", "Priestess_1", "HighElfArcher_1", "SwordMaiden_1",
        "Ikaruga_1", "KyoukaUzen_1", "TenkaIzumo_1", "RenYamashiro_1",
        # Characters in the list without this costume (rows tapped, names read).
        "Justia_5",  # 悠丝缇亚 泳池派对
        "Scheherazade_4",  # 莎赫拉查德 泳池派对
        "Rou_4",  # 鲁 流浪猫
        "Eclipse_2", "Eclipse_4",  # 伊柯利普斯 恶梦兔女郎 / 梦中的新娘
        "Teresse_3",  # 泰瑞丝 海滨天使
        "Celia_3",  # 西利亚 化妆舞会兔女郎
        "Dalvi_2",  # 达非 暑假
        "Loen_3",  # 罗安 名人兔女郎
        "Morpeah_2",  # 墨菲亚 白日梦兔女郎
        "Luvencia_3",  # 卢班希亚 海洋先锋
        "Wilhelmina_3",  # 威廉明娜 银雪凝光女王
        "Darian_2",  # 达丽安 半糖余韵兔女郎
        "Mamonir_3",  # 马莫尼勒 奇迹圣诞
    }
)

# The day the 查看概率 list above was read.  A costume the character-list job
# first saw after it (斐杰 禁忌圣诞 2026-12-18, and every later one the
# nightly update adds) came out after this pull started, so it is not in the
# pool: left out by its date, with no hand-kept entry above (2026-12-19:
# Valze_2 had joined the picker until it was listed by hand).
POOL_READ_ON = "2026-12-05"


def in_pool(costume) -> bool:
    if costume.temporary or costume.id in NOT_IN_POOL:
        return False
    return not (costume.added and costume.added > POOL_READ_ON)


def left_out(costume_id: str) -> bool:
    """A costume id the 抽抽乐 can't give: listed above, or in the tool's
    list with a first-seen date after the pool was read.  An id the list
    doesn't know is not judged here."""
    if costume_id in NOT_IN_POOL:
        return True
    from src.tasks.fiend_hunt import costumes

    costume = costumes.book().costume(costume_id)
    return costume is not None and not in_pool(costume)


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
