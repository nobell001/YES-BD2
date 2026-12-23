"""自动补图鉴: which fish the 图鉴 still lacks, and where to go for them.

YES-BD2 #170, Leo 2026-12-23: 「170說的是補圖鑑，現在這樣做還要她一個一個點」「那選魚
就不用了吧」, and for a spot not unlocked yet 「就改成在原圖繼續釣，但要發提醒」.

选择钓鱼地区's side panel lists every fish of the picked spot under 「出现鱼种」,
in the order of species.FISH: a caught one in colour on a light tile, a missing
one as a black shape on a dark grey tile, tiles past the last fish pale and
empty.  A spot not bought yet says 「未解锁」 in place of its name, and the
button under it is 「购买进入许可证 20000」 where 「启航」 sits otherwise.
Measured on 6 spots x 6 real frames of both clients (all caught) and on a
player's frames with 13 and with 2 fish missing: tile border / paper 0.58
missing, 0.86 caught, 0.89 empty; the order is right for all 84.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from src.tasks.fishing import species
from src.tasks.fishing.scene import SPOTS
from src.tasks.fishing.species import DAY, NIGHT, Fish

# 1920x1080: 5 tiles a row, 82 px each, 95 px apart; the panel's own paper
# under them.
TILE_X, TILE_Y, TILE_STEP, TILE = 1387, 341, 95, 82
COLUMNS, TILES = 5, 15
PAPER = (1400, 640, 440, 40)
MISSING_BELOW = 0.70  # tile border against the paper
CAUGHT_FROM = 0.78
SOMETHING_ON_IT = 6.0  # spread of the greys on a tile; an empty one has 1-2
LOCKED_WORDS = ("未解锁",)

# The day-and-night dial: its white hand goes round once in two half hours and
# points up by day, down by night (middle of the dial, then the reach of the
# hand's even part).  Which half is lit does not tell: on the 码头, the map and
# just after sailing the sun's is lit at night too (2K 2026-12-09).
SCENE_DIAL = (172, 133, 28)
MAP_DIAL = (1413, 1020, 19)
HAND_WHITE = 185
HAND_LEAST = 0.10  # nearer to level than this (sine): it is just turning

# An hour (two days and two nights) without a new fish: another spot's turn.
DRY_SECONDS = 3600.0
REFUSED_MOST = 2  # sailing there went wrong this often: the other spots


def _reference(frame):
    frame = frame[..., :3]
    if frame.shape[:2] == (1080, 1920):
        return frame
    way = cv2.INTER_AREA if frame.shape[0] > 1080 else cv2.INTER_LINEAR
    return cv2.resize(frame, (1920, 1080), interpolation=way)


def tiles(frame) -> list[str]:
    """Each of the panel's 15 tiles: "caught", "missing", "empty" or "?"."""
    x, y, w, h = PAPER
    grey = cv2.cvtColor(_reference(frame), cv2.COLOR_BGR2GRAY)
    paper = float(np.median(grey[y : y + h, x : x + w]))
    out = []
    for index in range(TILES):
        left = TILE_X + TILE_STEP * (index % COLUMNS) + 4
        top = TILE_Y + TILE_STEP * (index // COLUMNS) + 4
        tile = grey[top : top + TILE - 8, left : left + TILE - 8].astype(np.float32)
        border = np.concatenate([part.ravel() for part in (tile[:8], tile[-8:], tile[:, :8], tile[:, -8:])])
        share = float(np.median(border)) / max(paper, 1.0)
        drawn = float(tile.std()) >= SOMETHING_ON_IT
        if share < MISSING_BELOW:
            out.append("missing" if drawn else "?")
        elif share >= CAUGHT_FROM:
            out.append("caught" if drawn else "empty")
        else:
            out.append("?")
    return out


def missing(frame, spot: int) -> frozenset[int] | None:
    """The numbers of ``spot``'s fish still missing, read off its panel; None
    when the tiles do not add up to that spot's fish."""
    fish = species.in_spot(spot)
    seen = tiles(frame)
    if any(tile not in ("caught", "missing") for tile in seen[: len(fish)]):
        return None
    if any(tile != "empty" for tile in seen[len(fish) :]):
        return None
    return frozenset(one.number for one, tile in zip(fish, seen) if tile == "missing")


def time_of_day(frame, dial=SCENE_DIAL) -> str:
    """DAY, NIGHT, or "" when the dial does not tell."""
    x, y, reach = dial
    white = _reference(frame)[y - 40 : y + 40, x - 40 : x + 40].min(axis=2)
    if white.shape != (80, 80):
        return ""
    turns = np.linspace(0, 2 * np.pi, 120, endpoint=False)
    steps = np.arange(reach // 3, reach + 1)
    columns = np.rint(40 + np.outer(np.cos(turns), steps)).astype(int)
    rows = np.rint(40 + np.outer(np.sin(turns), steps)).astype(int)
    along = np.percentile(white[rows, columns], 10, axis=1)  # white all the way out
    if along.max() < HAND_WHITE:
        return ""
    on_it = turns[along >= along.max() - 10]
    down = float(np.sin(on_it).mean())
    if abs(down) < HAND_LEAST:
        return ""
    return NIGHT if down > 0 else DAY


@dataclass
class Plan:
    """What is missing where, and which spot is next."""

    lacks: dict[int, set[int]] = field(default_factory=dict)  # spot -> fish numbers
    shut: set[int] = field(default_factory=set)  # not unlocked
    dry: dict[int, int] = field(default_factory=dict)  # spot -> hours fished there for nothing
    last_dry: int | None = None  # the last spot an hour was for nothing at
    refused: dict[int, int] = field(default_factory=dict)  # spot -> times sailing there went wrong
    told: set[int] = field(default_factory=set)  # shut spots the player was told about
    new: list[Fish] = field(default_factory=list)  # caught by this run

    def set_spot(self, spot: int, numbers) -> None:
        self.lacks[spot] = set(numbers)

    def unread(self) -> list[int]:
        """The spots whose fish were never read: nobody knows what they lack."""
        return [spot for spot in range(len(SPOTS)) if spot not in self.lacks]

    def left(self, spots=None) -> list[Fish]:
        """The missing fish, all of them or those of ``spots``."""
        return [
            fish
            for fish in species.FISH
            if fish.number in self.lacks.get(fish.spot, ()) and (spots is None or fish.spot in spots)
        ]

    def caught(self, fish: Fish) -> bool:
        """True when it was missing."""
        if fish.number not in self.lacks.get(fish.spot, ()):
            return False
        self.lacks[fish.spot].discard(fish.number)
        self.dry.pop(fish.spot, None)
        if self.last_dry == fish.spot:
            self.last_dry = None
        self.new.append(fish)
        return True

    def ran_dry(self, spot: int) -> None:
        self.dry[spot] = self.dry.get(spot, 0) + 1
        self.last_dry = spot

    def next_spot(self, here: int | None, now: str) -> int | None:
        """Where to fish; None when no open spot lacks any.

        Fish that come at this time of day first, then the spots not tried
        for an hour yet, then 一般/稀有 before 传说 (those take hours); among
        equals not the one whose hour is just up (2K 2026-12-23: with two
        spots it stayed a second hour), else where it is, else the easiest."""

        def rank(spot: int):
            fish = self.left({spot})
            comes = [one for one in fish if not now or one.when in ("", now)]
            common = any(one.shells < 3 for one in comes)
            return (not comes, self.dry.get(spot, 0), not common, spot == self.last_dry, spot != here, spot)

        open_spots = [
            spot
            for spot, numbers in self.lacks.items()
            if numbers and spot not in self.shut and self.refused.get(spot, 0) < REFUSED_MOST
        ]
        return min(open_spots, key=rank) if open_spots else None
