"""Walk by the minimap, not by the clock (Leo 2026-12-06 「固定計秒數的方式很不好」
「讓工具跟隨小地圖…相對位置」「maaend…依照地圖做精準尋路」).

The same three parts as MaaEnd's MapLocator / MapNavigator, for BD2's fixed
2D view (the camera never turns, so no heading is needed):

* ``BaseMap.locate``: where the character is on a town's base map.  The
  small minimap (top left; the character always at its centre) is matched
  on the base map after a local contrast normalisation (ZNCC on
  zero-mean / unit-variance local patches: brightness and the day/night
  tint do not change the score).  Near the last position first (the walk
  moves a few pixels a look), the whole map when that is unsure.
* The base maps are the game's own area maps (souseha BD2DB has every
  card's, Leo 2026-12-06), at minimap scale.
* ``walk_route``: waypoints on the base map.  Each look locates the
  character and holds the keys toward the next point for one short pulse;
  a lagging game only means more looks, never a wrong place.  The
  position is never guessed between looks (MaaEnd: the locator is the only
  truth).  ``arrived()`` (his 「F <name>」 on screen) ends the walk at any
  point.  No progress for a few pulses: one step to the side, then again;
  still nothing: the walk fails with where it stood.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from math import atan2, degrees, hypot
from typing import Callable, Sequence

import cv2
import numpy as np

from src.utils.image_utils import template_match_response

# The small minimap, 1080p reference (src/utils/stage_walk.py, live 2026-11).
MINIMAP_CENTRE = (207, 172)
MINIMAP_RADIUS = 64
# The character's own marker at the centre: never part of a match.
MINIMAP_PLAYER_RADIUS = 14
# Floor on the maps: greyish (beige) and light; the light cut is the
# picture's own within this range.
FLOOR_MAX_SATURATION = 70
FLOOR_MIN_VALUE = 150
FLOOR_CUT_RANGE = (90, 210)
# A match below this is "not here" (a different map, a page over it).
# Live 4K 2026-12-06 (盧戈鎮, Leo's two frames): 0.83 at the right place,
# 0.57 the best elsewhere; 41 town frames (diag/steal-minimap-1206): 0.80
# the lowest right place.  桌面分身 2026-12-06 round 1: 0.59-0.75 on the
# street map while he stood in the guild -- a wrong map can still score
# 0.9 elsewhere, so the walk compares a target's maps (runner) as well.
LOCATE_MIN_SCORE = 0.72
# Near the last place the search is small, so a lower score is still sure.
LOCATE_TRACK_MIN_SCORE = 0.5
# The best match must stand this far above the next best one elsewhere,
# else the place is ambiguous (two look-alike streets).
LOCATE_MIN_MARGIN = 0.08
# Search this far around the last position first (px of the base map).
TRACK_RADIUS = 40
# Tracking: score given up per px from the last position (40 px: 0.12).
TRACK_DISTANCE_PENALTY = 0.003


@dataclass(frozen=True)
class Circle:
    """The minimap's round frame on one screen frame (its pixels)."""

    cx: int
    cy: int
    r: int
    score: float = 1.0


# The minimap can be made bigger or smaller in the game (Leo 2026-12-06
# 「小地圖可以放大 縮小」): it grows from its top-left corner.  1080p reference,
# the round frame's bounding box corner: small (207,171) r 77 on ten player
# and clone frames; Leo's 4K big one (289,253) r 155 → the same corner.
# The map inside keeps its scale (凱洛鎮: 0.86 base px per 1080 px in both),
# only more of it shows.
MINIMAP_CORNER = (132, 96)
MINIMAP_R_RANGE = (45, 230)
# Share of the frame's rim that must stand out (a bright rim on a dark
# world, or a darker disc on snow / a light floor).
MINIMAP_MIN_RIM = 0.6
# The rim's own width, kept out of the match (1080 px).
MINIMAP_RIM_INSET = 6
_RIM_ANGLES = np.linspace(0, 2 * np.pi, 180, endpoint=False)


def _rim_grey(frame: np.ndarray) -> tuple[np.ndarray, float]:
    h, w = frame.shape[:2]
    k = h / 1080.0
    region = frame[0 : int(h * 0.5), 0 : int(w * 0.3), :3]
    grey = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    if k != 1.0:
        grey = cv2.resize(grey, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    return grey.astype(np.int16), k


def _rim_score(grey: np.ndarray, cx: float, cy: float, r: float) -> float:
    """Share of the circle (1080 px) whose rim stands out: a bright rim on
    a dark world, or a darker disc on snow / a light floor."""
    gh, gw = grey.shape
    cos, sin = np.cos(_RIM_ANGLES), np.sin(_RIM_ANGLES)
    xs = np.rint(cx + r * cos).astype(int)
    ys = np.rint(cy + r * sin).astype(int)
    inside = (xs >= 4) & (ys >= 4) & (xs < gw - 4) & (ys < gh - 4)
    if inside.mean() < 0.9:
        return 0.0
    xs, ys, cos, sin = xs[inside], ys[inside], cos[inside], sin[inside]
    on = grey[ys, xs]
    inner = grey[np.rint(cy + (r - 4) * sin).astype(int), np.rint(cx + (r - 4) * cos).astype(int)]
    outer = grey[np.rint(cy + (r + 4) * sin).astype(int), np.rint(cx + (r + 4) * cos).astype(int)]
    stands = ((on > inner + 12) & (on > outer + 12)) | (np.abs(inner - outer) > 20)
    return float(stands.mean())


def find_minimap(frame: np.ndarray, hint: Circle | None = None) -> Circle | None:
    """The minimap's frame, whatever its size, or None (no minimap shown).
    ``hint``: the last one found; kept when its rim still stands out (one
    check instead of the whole search, every look of a walk)."""
    grey, k = _rim_grey(frame)
    if hint is not None:
        score = _rim_score(grey, hint.cx / k, hint.cy / k, hint.r / k)
        if score >= MINIMAP_MIN_RIM:
            return Circle(hint.cx, hint.cy, hint.r, score)
    best = None
    # Coarse, then fine around the best.
    for r in range(MINIMAP_R_RANGE[0], MINIMAP_R_RANGE[1]):
        for dx in (-3, 0, 3):
            for dy in (-3, 0, 3):
                cx, cy = MINIMAP_CORNER[0] + r + dx, MINIMAP_CORNER[1] + r + dy
                score = _rim_score(grey, cx, cy, r)
                if best is None or score > best[0]:
                    best = (score, cx, cy, r)
    if best is None:
        return None
    _, bx, by, br = best
    for r in range(br - 2, br + 3):
        for cx in range(bx - 2, bx + 3):
            for cy in range(by - 2, by + 3):
                score = _rim_score(grey, cx, cy, r)
                if score > best[0]:
                    best = (score, cx, cy, r)
    if best[0] < MINIMAP_MIN_RIM:
        return None
    score, cx, cy, r = best
    return Circle(int(round(cx * k)), int(round(cy * k)), int(round(r * k)), score)


def crop_minimap(frame: np.ndarray, circle: Circle | None = None) -> np.ndarray | None:
    """The minimap's square (inside its rim), at the frame's own pixels."""
    if circle is None:
        circle = find_minimap(frame)
        if circle is None:
            return None
    k = frame.shape[0] / 1080.0
    r = circle.r - max(1, round(MINIMAP_RIM_INSET * k))
    patch = frame[circle.cy - r : circle.cy + r + 1, circle.cx - r : circle.cx + r + 1, :3]
    if patch.shape[:2] != (2 * r + 1, 2 * r + 1):
        return None
    return patch.copy()


def ring_mask(size: int, radius: int | None = None, inner: int | None = None) -> np.ndarray:
    """1 inside the minimap's circle and outside the character's marker
    (``inner``: its radius in the square's own px; the marker keeps its
    size when the minimap is made bigger)."""
    if radius is None:
        radius = size // 2 - 2
    if inner is None:
        inner = MINIMAP_PLAYER_RADIUS
    c = size // 2
    yy, xx = np.mgrid[0:size, 0:size]
    distance = np.hypot(xx - c, yy - c)
    return ((distance <= radius) & (distance >= inner)).astype(np.uint8)


def floor_mask(image: np.ndarray, where: np.ndarray | None = None) -> np.ndarray:
    """1 where the map shows floor: light and greyish.  The light/dark cut
    is the picture's own (Otsu on the light of its greyish pixels), so a
    darker or lighter minimap (day, night, the world showing through) cuts
    the same floor."""
    hsv = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2HSV)
    grey = hsv[:, :, 1] <= FLOOR_MAX_SATURATION
    pick = grey if where is None else grey & (where > 0)
    values = hsv[:, :, 2][pick]
    cut = FLOOR_MIN_VALUE
    if values.size > 50:
        otsu, _ = cv2.threshold(values.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cut = int(min(FLOOR_CUT_RANGE[1], max(FLOOR_CUT_RANGE[0], otsu)))
    floor = (grey & (hsv[:, :, 2] >= cut)).astype(np.uint8)
    # Icons and names drawn on the floor are floor too.
    return cv2.morphologyEx(floor, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def _light_floor(image: np.ndarray) -> np.ndarray:
    """``floor_mask`` without the closing: closing also fills the sharp
    inner corners of walls, and a path planned over those cuts the corner."""
    hsv = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2HSV)
    grey = hsv[:, :, 1] <= FLOOR_MAX_SATURATION
    values = hsv[:, :, 2][grey]
    cut = FLOOR_MIN_VALUE
    if values.size > 50:
        otsu, _ = cv2.threshold(values.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cut = int(min(FLOOR_CUT_RANGE[1], max(FLOOR_CUT_RANGE[0], otsu)))
    return (grey & (hsv[:, :, 2] >= cut)).astype(np.uint8)


# Two looks of the minimap ~0.5 s apart with the character standing still
# match at least this well (zero-mean, so the world showing through the
# minimap may get lighter or darker): 2K 桌面分身 2026-12-09 beside 丝路商团
# 商人, 0.9996 under drifting cloud shadows; walking 0.57-0.95 a look apart.
MINIMAP_STILL_ZNCC = 0.97
_SIGNATURE_SIDE = 96


def minimap_signature(frame: np.ndarray, hint: Circle | None = None):
    """(the minimap's grey square at a fixed size, its circle), or None:
    to tell whether the character moved between two looks without knowing
    the town (the minimap moves with him, clouds and passers-by do not)."""
    circle = find_minimap(frame, hint)
    if circle is None:
        return None
    crop = crop_minimap(frame, circle)
    if crop is None:
        return None
    grey = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    side = _SIGNATURE_SIDE
    return cv2.resize(grey, (side, side), interpolation=cv2.INTER_AREA).astype(np.float32), circle


def minimap_same_place(a: np.ndarray, b: np.ndarray) -> float:
    """How alike two minimap signatures are (zero-mean correlation, the
    character's own marker left out): near 1 when he has not moved."""
    ring = ring_mask(_SIGNATURE_SIDE, inner=12) > 0
    x = a[ring] - a[ring].mean()
    y = b[ring] - b[ring].mean()
    den = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return float((x * y).sum() / den) if den > 1e-6 else 0.0


@dataclass(frozen=True)
class Fix:
    """One located position on a base map (its pixels), with the match score."""

    x: float
    y: float
    score: float
    margin: float

    @property
    def point(self) -> tuple[float, float]:
        return self.x, self.y


@dataclass
class BaseMap:
    """A town's base map at minimap scale; ``known`` marks the pixels seen."""

    name: str
    image: np.ndarray
    known: np.ndarray | None = None
    _floor: np.ndarray | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.known is None:
            self.known = np.ones(self.image.shape[:2], np.uint8)
        if self.image.ndim == 2:  # already a floor mask (assets/steal_maps)
            self._floor = (self.image > 0).astype(np.float32)
        else:
            self._floor = floor_mask(self.image).astype(np.float32)
        self._floor[self.known == 0] = 0.0
        self.last_best = 0.0

    def locate(
        self,
        crop: np.ndarray,
        near: tuple[float, float] | None = None,
        scale: float = 1.0,
        frame_k: float = 1.0,
    ) -> Fix | None:
        """Where ``crop`` (a minimap square from ``crop_minimap``) lies: its
        centre on this map.  ``scale``: base-map px per 1080p minimap px;
        ``frame_k``: the frame's px per 1080p px (2.0 on 4K)."""
        fix = None
        if near is not None:
            fix = self._match(crop, near, TRACK_RADIUS, scale, frame_k)
        if fix is None:
            fix = self._match(crop, None, None, scale, frame_k)
        return fix

    def _template(self, crop, scale, frame_k):
        size = crop.shape[0]
        ring = ring_mask(size, inner=round(MINIMAP_PLAYER_RADIUS * frame_k))
        template = floor_mask(crop, ring).astype(np.float32)
        mask = ring.astype(np.float32)
        factor = scale / frame_k
        if abs(factor - 1.0) > 1e-3:
            side = max(9, int(round(size * factor)) | 1)
            template = cv2.resize(template, (side, side), interpolation=cv2.INTER_AREA)
            mask = cv2.resize(mask, (side, side), interpolation=cv2.INTER_NEAREST)
        return template, mask

    def _match(self, crop, near, radius, scale=1.0, frame_k=1.0) -> Fix | None:
        template, mask = self._template(crop, scale, frame_k)
        size = template.shape[0]
        half = size // 2
        # The minimap reaches past the map's edge near the edge of town:
        # dark ground (no floor) all round.
        floor = cv2.copyMakeBorder(self._floor, half, half, half, half, cv2.BORDER_CONSTANT, value=0)
        h, w = floor.shape
        if near is None:
            x0, y0, x1, y1 = 0, 0, w, h
        else:
            nx, ny = int(round(near[0])) + half, int(round(near[1])) + half
            x0, y0 = max(0, nx - half - radius), max(0, ny - half - radius)
            x1, y1 = min(w, nx + half + radius + 1), min(h, ny + half + radius + 1)
        area = floor[y0:y1, x0:x1]
        if area.shape[0] < size or area.shape[1] < size:
            return None
        # Sanitized: a masked, resized template can give scores past 1 on
        # flat floor (the variance under the mask near 0): not a match.
        scores = template_match_response(area, template, mask, zero_mean=True)
        if near is not None:
            # Tracking: of two look-alike places the nearer one, he moves
            # ~10 px between looks (桌面分身 2026-12-06 跑图+偷窃: in 布伦's
            # guild corridor the place jumped 42 px in 0.1 s and the walk
            # turned back twice).  The score kept is the match's own.
            ys, xs = np.mgrid[0 : scores.shape[0], 0 : scores.shape[1]]
            far = np.hypot(xs + x0 - near[0], ys + y0 - near[1]).astype(np.float32)
            _, _, _, (bx, by) = cv2.minMaxLoc(scores - TRACK_DISTANCE_PENALTY * far)
            best = float(scores[by, bx])
        else:
            _, best, _, (bx, by) = cv2.minMaxLoc(scores)
        self.last_best = max(self.last_best, float(best))  # for the log when nothing counts
        if best < (LOCATE_TRACK_MIN_SCORE if near is not None else LOCATE_MIN_SCORE):
            return None
        # The best elsewhere (outside the peak's own neighbourhood).
        others = scores.copy()
        cv2.circle(others, (bx, by), max(6, size // 6), -1.0, -1)
        second = float(others.max()) if others.size else -1.0
        margin = float(best) - second
        if near is None and margin < LOCATE_MIN_MARGIN:
            return None
        return Fix(x0 + bx, y0 + by, float(best), margin)

    def find_scale(
        self, crop: np.ndarray, frame_k: float = 1.0, scales: Sequence[float] = ()
    ) -> tuple[float, Fix] | None:
        """The scale (base px per 1080p minimap px) the minimap matches best
        at, with that fix; None when no scale gives a sure place."""
        best = None
        for scale in scales or SCALE_STEPS:
            fix = self._match(crop, None, None, scale, frame_k)
            if fix is not None and (best is None or fix.score > best[1].score):
                best = (scale, fix)
        if best is None:
            return None
        # Finer around the best.
        coarse = best[0]
        for scale in np.arange(coarse - SCALE_STEP / 2, coarse + SCALE_STEP / 2 + 1e-6, SCALE_STEP / 4):
            fix = self._match(crop, None, None, float(scale), frame_k)
            if fix is not None and fix.score > best[1].score:
                best = (float(scale), fix)
        return best


# souseha's maps are the game's area map shrunk 0.8-1.2× to 512 px
# (diag/steal-minimap-1206, 13 towns); 凱洛鎮 0.86 on both minimap sizes.
SCALE_STEP = 0.04
SCALE_STEPS = tuple(round(0.66 + SCALE_STEP * i, 2) for i in range(17))  # 0.66 … 1.30
# Around a measured scale: ±3 steps (±0.12).
SCALE_NEAR_STEPS = 3


class MinimapLocator:
    """Locates the character from whole screen frames on one base map: finds
    the minimap (any size), measures the scale once, then tracks."""

    def __init__(self, base: BaseMap, scale: float | None = None) -> None:
        self.base = base
        self.scale = scale
        self.known_scale = scale
        self.last: Fix | None = None
        self.misses = 0
        self.circle: Circle | None = None

    def __call__(self, frame: np.ndarray, near: tuple[float, float] | None = None) -> Fix | None:
        self.base.last_best = 0.0
        circle = find_minimap(frame, self.circle)
        if circle is not None:
            self.circle = circle
        crop = crop_minimap(frame, circle) if circle is not None else None
        if crop is None:
            self.misses += 1
            return None
        frame_k = frame.shape[0] / 1080.0
        if near is None and self.last is not None:
            near = self.last.point
        fix = None
        if self.scale is not None:
            fix = self.base.locate(crop, near, self.scale, frame_k)
        if fix is None and (self.scale is None or self.misses >= RESCALE_AFTER_MISSES):
            # Near the measured scale only (the minimap's zoom keeps it): a
            # wide search can fit a wrong place at a wrong scale.
            scales = ()
            if self.known_scale is not None:
                scales = tuple(
                    round(self.known_scale + SCALE_STEP * i, 3) for i in range(-SCALE_NEAR_STEPS, SCALE_NEAR_STEPS + 1)
                )
            found = self.base.find_scale(crop, frame_k, scales)
            if found is not None:
                self.scale, fix = found
        if fix is None:
            self.misses += 1
            return None
        self.misses = 0
        self.last = fix
        return fix


# Misses in a row before the scale is measured again (the minimap's zoom
# might have changed the scale after all).
RESCALE_AFTER_MISSES = 3


# ------------------------------------------------------------------ walking

# One pulse of keys between two looks (s).  Short: the look decides again.
PULSE_SECONDS = 0.3
# Close enough to a waypoint (base-map px).
ARRIVE_RADIUS = 4.0
# Pulses without this much progress (px) count as stuck.
STUCK_PIXELS = 1.5
STUCK_PULSES = 3
# Side steps tried before the walk gives up.
SIDE_STEPS_MAX = 3
# Looks that may fail to locate in a row (a passer-by over the minimap, a
# loading frame) before the walk stops.
LOST_LOOKS_MAX = 6
# Upper bound on pulses for the whole route: a safety net only (each one
# is a look, so the walk itself is not timed).
PULSES_MAX = 400
# Short steps onto the last waypoint while the goal is not seen yet.
FINAL_NUDGES = 6

# Screen/minimap: up is W, right is D (fixed 2D view; to be confirmed live).


def keys_toward(dx: float, dy: float) -> str:
    """The WASD keys (one or two) nearest to the direction (dx, dy)."""
    angle = degrees(atan2(dy, dx))
    best = min(_DIRECTIONS, key=lambda item: abs((angle - item[0] + 180) % 360 - 180))
    return best[1]


_DIRECTIONS = (
    (0, "d"),
    (45, "sd"),
    (90, "s"),
    (135, "sa"),
    (180, "a"),
    (-135, "wa"),
    (-90, "w"),
    (-45, "wd"),
)


def steps_toward(dx: float, dy: float, seconds: float) -> list[tuple[str, float]]:
    """Keys and how long each, held together, to go the way (dx, dy): the
    longer axis for ``seconds``, the other for its share, so the walk goes
    at the real angle, not the nearest of eight."""
    ax, ay = abs(dx), abs(dy)
    longest = max(ax, ay)
    if longest <= 0:
        return []
    steps = []
    if ax > 0.05 * longest:
        steps.append(("d" if dx > 0 else "a", seconds * ax / longest))
    if ay > 0.05 * longest:
        steps.append(("s" if dy > 0 else "w", seconds * ay / longest))
    return steps


@dataclass(frozen=True)
class Waypoint:
    x: float
    y: float
    radius: float = ARRIVE_RADIUS
    # A door: walking into ``(x, y)`` changes the map; the next waypoints
    # are on ``next_map`` (the walker is given a new locate function).
    next_map: str = ""


@dataclass
class WalkResult:
    arrived: bool
    reason: str = ""
    last: tuple[float, float] | None = None
    pulses: int = 0
    looks: list[tuple[float, float]] = field(default_factory=list)


def walk_route(
    route: Sequence[Waypoint],
    locate: Callable[[str, tuple[float, float] | None], tuple[float, float] | None],
    hold: Callable[[list[tuple[str, float]]], bool],
    arrived: Callable[[], bool],
    start_map: str,
    *,
    pulse: float = PULSE_SECONDS,
) -> WalkResult:
    """Walk ``route`` by looking: ``locate(map_name, near)`` gives the
    character's place on that map (or None), ``hold(steps)`` presses the
    keys together, each ``(key, seconds)`` (BaseBD2Task.hold_keys),
    ``arrived()`` is the goal seen on screen (his name)."""
    current_map = start_map
    position = None
    looks: list[tuple[float, float]] = []
    pulses = 0
    lost = 0
    if arrived():
        return WalkResult(True, "已经在旁边", None, 0, looks)
    for index, point in enumerate(route):
        stuck = 0
        side_steps = 0
        best_distance = None
        while True:
            if pulses >= PULSES_MAX:
                return WalkResult(
                    False, f"走了 {pulses} 次还没到第 {index + 1} 个路标", position, pulses, looks
                )
            found = locate(current_map, position)
            if found is None:
                lost += 1
                if lost > LOST_LOOKS_MAX:
                    return WalkResult(
                        False, f"小地图连续 {lost} 次认不出位置", position, pulses, looks
                    )
                if point.next_map:
                    # Through the door already: the next map's points.
                    other = locate(point.next_map, None)
                    if other is not None:
                        current_map, position, lost = point.next_map, other, 0
                        looks.append(other)
                        break
                if (
                    position is not None
                    and best_distance is not None
                    and best_distance <= point.radius * 3
                ):
                    # Close and the look failed (a passer-by on the minimap):
                    # one short push the same way.
                    hold(steps_toward(point.x - position[0], point.y - position[1], pulse / 2))
                    pulses += 1
                if arrived():
                    return WalkResult(True, "看到目标", position, pulses, looks)
                continue
            lost = 0
            position = found
            looks.append(found)
            if arrived():
                return WalkResult(True, "看到目标", position, pulses, looks)
            dx, dy = point.x - position[0], point.y - position[1]
            distance = hypot(dx, dy)
            if distance <= point.radius and not point.next_map:
                break
            if best_distance is None or distance < best_distance - STUCK_PIXELS:
                best_distance = distance
                stuck = 0
            else:
                stuck += 1
            way = (dx, dy)
            if stuck >= STUCK_PULSES:
                if side_steps >= SIDE_STEPS_MAX:
                    return WalkResult(
                        False,
                        f"往第 {index + 1} 个路标走不动（停在 {position[0]:.0f},{position[1]:.0f}）",
                        position,
                        pulses,
                        looks,
                    )
                side_steps += 1
                # A quarter turn, one side then the other.
                turn = 1 if side_steps % 2 else -1
                way = (-dy * turn, dx * turn)
                stuck = 0
                best_distance = None
            # A short pulse when close: no overshoot past a small radius.
            seconds = pulse if distance > point.radius * 4 else pulse / 2
            hold(steps_toward(way[0], way[1], seconds))
            pulses += 1
    # Every waypoint reached: the goal is his name.  A few short steps onto
    # the last point (a look is good to a pixel or two; his name shows
    # only that close in some places).
    last = route[-1] if route else None
    for _ in range(FINAL_NUDGES):
        if arrived():
            return WalkResult(True, "看到目标", position, pulses, looks)
        if last is None:
            break
        found = locate(current_map, position)
        if found is not None:
            position = found
            looks.append(found)
        if position is None:
            break
        dx, dy = last.x - position[0], last.y - position[1]
        if hypot(dx, dy) < 0.75:
            break
        hold(steps_toward(dx, dy, pulse / 3))
        pulses += 1
    if arrived():
        return WalkResult(True, "看到目标", position, pulses, looks)
    return WalkResult(False, "走到最后一个路标还没看到目标", position, pulses, looks)


# ------------------------------------------------------------------ planning
# MaaEnd plans on a navmesh; the area map itself is BD2's: its light floor
# is where the character can walk.  A* on that floor, kept off the walls,
# then cut to the few points that see each other in a straight line.

# Keep this far off the walls when planning (px of the base map).
WALL_MARGIN = 3
# An icon is at most this share of the area map's shorter side across.
ICON_SHARE = 0.045


def walkable_from_area_map(image: np.ndarray) -> np.ndarray:
    """1 where the area map shows floor (where the character can walk).

    Icons, smileys and names drawn on the floor are small patches the floor
    goes all round: they count as floor.  Anything bigger, or anything that
    reaches the ground outside (a wall's corner), stays out."""
    floor = _light_floor(image)
    h, w = floor.shape
    biggest_icon = max(6, round(min(h, w) * ICON_SHARE))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        (floor == 0).astype(np.uint8), connectivity=4
    )
    for i in range(1, count):
        x, y, bw, bh, _area = stats[i]
        touches_edge = x == 0 or y == 0 or x + bw >= w or y + bh >= h
        if not touches_edge and bw <= biggest_icon and bh <= biggest_icon:
            floor[labels == i] = 1
    return floor


def _nearest_free(free: np.ndarray, point: tuple[float, float]) -> tuple[int, int] | None:
    x, y = int(round(point[0])), int(round(point[1]))
    h, w = free.shape
    for r in range(0, 40):
        for yy in range(max(0, y - r), min(h, y + r + 1)):
            for xx in range(max(0, x - r), min(w, x + r + 1)):
                if free[yy, xx]:
                    return xx, yy
    return None


# How far (base px) the start may move to reach floor that joins the goal.
JOIN_RADIUS = 12


def _nearest_joined(free: np.ndarray, s: tuple[int, int], g: tuple[int, int]) -> tuple[int, int] | None:
    """``s`` itself when it joins ``g`` over ``free``; else the nearest point
    within JOIN_RADIUS that does; None when none does."""
    count, labels = cv2.connectedComponents(free.astype(np.uint8), connectivity=8)
    if count <= 1:
        return None
    want = labels[g[1], g[0]]
    if want == 0 or labels[s[1], s[0]] == want:
        return None
    h, w = free.shape
    x0, x1 = max(0, s[0] - JOIN_RADIUS), min(w, s[0] + JOIN_RADIUS + 1)
    y0, y1 = max(0, s[1] - JOIN_RADIUS), min(h, s[1] + JOIN_RADIUS + 1)
    ys, xs = np.nonzero(labels[y0:y1, x0:x1] == want)
    if xs.size == 0:
        return None
    d = (xs + x0 - s[0]) ** 2 + (ys + y0 - s[1]) ** 2
    i = int(np.argmin(d))
    if d[i] > JOIN_RADIUS**2:
        return None
    return int(xs[i] + x0), int(ys[i] + y0)


def _sees(free: np.ndarray, a: tuple[int, int], b: tuple[int, int]) -> bool:
    steps = int(max(abs(b[0] - a[0]), abs(b[1] - a[1]))) + 1
    for i in range(steps + 1):
        t = i / max(1, steps)
        x = int(round(a[0] + (b[0] - a[0]) * t))
        y = int(round(a[1] + (b[1] - a[1]) * t))
        if not free[y, x]:
            return False
    return True


def plan_path(
    walkable: np.ndarray,
    start: tuple[float, float],
    goal: tuple[float, float],
    margin: int = WALL_MARGIN,
    avoid: Sequence[tuple[float, float, float]] = (),
) -> list[tuple[float, float]] | None:
    """Waypoints from ``start`` to ``goal`` over the floor (goal last), or
    None when the floor does not join them."""
    distance = cv2.distanceTransform((walkable > 0).astype(np.uint8), cv2.DIST_L2, 3)
    free = distance >= margin
    # Doors and other entrances on the way that are not the goal: walking
    # over one loads another map (第6章: the stair door by 见习魔法师).
    if avoid:
        blocked = np.zeros(free.shape, np.uint8)
        for ax, ay, ar in avoid:
            cv2.circle(blocked, (int(round(ax)), int(round(ay))), int(round(ar)), 1, -1)
        free &= blocked == 0
    if not free.any():
        return None
    s = _nearest_free(free, start) or _nearest_free(walkable > 0, start)
    g = _nearest_free(free, goal) or _nearest_free(walkable > 0, goal)
    if s is None or g is None:
        return None
    # The nearest free point can sit in a pocket cut off by the wall margin
    # or a door's keep-off circle (2K 桌面分身 2026-12-09: in 布伦's guild,
    # arrivals at (234,281) found no way 2 of 9 times while (236,276) did,
    # and the whole walk was made again, +66 s).  Then start from the
    # nearest free point that joins the goal, when it is close.
    joined = _nearest_joined(free, s, g)
    if joined is not None:
        s = joined
    free = free.copy()
    free[s[1], s[0]] = free[g[1], g[0]] = True
    h, w = free.shape
    # Walls cost more nearby: the path keeps to the middle of a street.
    penalty = 1.0 + 4.0 / (1.0 + distance)
    moves = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0)] + [
        (dx, dy, 1.4142) for dx in (-1, 1) for dy in (-1, 1)
    ]
    best = {s: 0.0}
    came: dict[tuple[int, int], tuple[int, int]] = {}
    queue = [(hypot(g[0] - s[0], g[1] - s[1]), 0.0, s)]
    while queue:
        _, cost, node = heapq.heappop(queue)
        if node == g:
            break
        if cost > best.get(node, float("inf")):
            continue
        x, y = node
        for dx, dy, step in moves:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w and 0 <= ny < h) or not free[ny, nx]:
                continue
            new = cost + step * penalty[ny, nx]
            if new < best.get((nx, ny), float("inf")):
                best[(nx, ny)] = new
                came[(nx, ny)] = node
                heapq.heappush(queue, (new + hypot(g[0] - nx, g[1] - ny), new, (nx, ny)))
    if g not in best:
        return None
    cells = [g]
    while cells[-1] != s:
        cells.append(came[cells[-1]])
    cells.reverse()
    # Only the turns: the furthest cell still seen in a straight line.
    points = []
    anchor = 0
    while anchor < len(cells) - 1:
        reach = len(cells) - 1
        while reach > anchor + 1 and not _sees(free, cells[anchor], cells[reach]):
            reach -= 1
        points.append(cells[reach])
        anchor = reach
    path = [(float(x), float(y)) for x, y in points]
    path[-1] = (float(goal[0]), float(goal[1]))
    if joined is not None:
        # First the step onto the floor that joins the goal.
        path.insert(0, (float(joined[0]), float(joined[1])))
    return path
