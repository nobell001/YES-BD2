"""Locate the PVP stage and plan WASD steps onto its centre.

For players who move with WASD instead of mouse clicks (click-to-move off),
the mirror-battle stage must be reached by walking.  The camera keeps the
player character at the screen centre, so the red stage's position on screen
is the offset still to walk.  Calibrated 2026-09-26 on the live client
(1920x1080 reference): the pre-battle screen opens once the character stands
on the stage centre, which is then about (-35, +25) px from the sprite at
(955, 500); S moved the view ~390 px/s vertically, A/D ~550 px/s (650 on
11-05, see PIXELS_PER_SECOND).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NamedTuple
from pathlib import Path

import cv2
import numpy as np

from src.utils.image_utils import template_match_response

# Where the stage centre sits on screen when the character stands on it.
STAGE_TARGET = (925, 535)
# The stage is told from the other red things by its shape, not by where it
# is: a flat ellipse about 190-270 x 100-150 px (1080p).  The bar's red
# carpet is a far bigger block (about 450-550 x 280-330); the crossed-swords
# marker, stools and HUD badges are far smaller or not flat.  A search area
# around the character used to keep those out, but it also kept out a stage
# that stood farther away: the carpet was then the largest red patch inside
# and the walk headed for it (screen library b3f20b3bac46: stage at
# (319, 683), outside the old area; 4K PC clone 11-05: W 0.6 s put the
# stage at (754, 962)).  Measured on six PVP hall frames (1080p/2K/4K):
# stage area 13 300-25 000, width 185-270, height 103-147, width/height
# 1.65-2.11; carpet area 57 000-74 000, 444-547 x 279-331.
STAGE_AREA = (6000, 40000)
STAGE_MAX_SIZE = (400, 220)
STAGE_ASPECT = (1.35, 2.8)
# A red patch whose box comes this close to the screen edge is cut by it.
EDGE_PIXELS = 2
# The PVP hall's HUD (1080 reference, player frame 11-18).  A red patch whose
# centre lies here is under buttons and text: like one cut by the screen edge
# it is only taken where the walk expects the stage, never walked to or
# clicked on its own (the red curtain at the top right sits under 主页).
STAGE_HUD_BOXES = (
    (0, 0, 730, 270),  # minimap, season/rank text, chat lines
    (790, 0, 1130, 70),  # resources bar
    (1530, 0, 1920, 185),  # top-right icons and the quest line
    (1480, 680, 1920, 1080),  # skill wheel and cooking button
    (170, 770, 400, 1000),  # on-screen arrow pad
    (790, 950, 1130, 1080),  # bottom buttons
)
# Something in front of the stage cuts a piece off its red top and changes
# its shape: player 11-18, the bar's pillar covered the lower-left corner,
# 254 x 88 (width/height 2.89).  Near where the stage should be, a red patch
# of the stage's area with a looser shape still counts.
COVERED_ASPECT = (1.0, 3.6)
ARRIVED_DISTANCE = 30.0
# A red patch that does not come this much nearer in this many steps is not
# the stage (a cut-off piece of the bar carpet, clone 11-05 W 1.2 s); the
# game's 「定位修正」 is pressed at most this often in one walk.
STAGE_PROGRESS_PIXELS = 20.0
STAGE_NO_PROGRESS_STEPS = 4
STAGE_RESETS_PER_WALK = 2
# Nothing red right after a step that should have ended this near the
# target: the line-up stands on the stage and hides it.
STAGE_HIDDEN_NEAR = 80.0
# A/D measured again on the 4K PC 1080p clone 2026-11-05: about 650 px/s
# (550 overshot, the walk went left and right 7 times).
PIXELS_PER_SECOND = {"x": 650.0, "y": 390.0}
MIN_STEP_SECONDS = 0.06
MAX_STEP_SECONDS = 0.35


class StagePatch(NamedTuple):
    centre: tuple[int, int]
    area: int
    cut: bool  # cut by the screen edge, or under the HUD (STAGE_HUD_BOXES)
    shaped: bool  # the stage's full shape (False: only near the expected spot)


@dataclass(frozen=True)
class WalkStep:
    key: str
    seconds: float


def stage_shaped(area: int, width: int, height: int) -> bool:
    """A red patch the size and shape of the stage's top."""
    if not STAGE_AREA[0] <= area <= STAGE_AREA[1]:
        return False
    if width > STAGE_MAX_SIZE[0] or height > STAGE_MAX_SIZE[1] or height <= 0:
        return False
    return STAGE_ASPECT[0] <= width / height <= STAGE_ASPECT[1]


def _touches_edge(x: int, y: int, width: int, height: int, frame_size: tuple[int, int]) -> bool:
    frame_width, frame_height = frame_size
    return x <= EDGE_PIXELS or y <= EDGE_PIXELS or (
        x + width >= frame_width - EDGE_PIXELS
    ) or y + height >= frame_height - EDGE_PIXELS


def covered_stage_shaped(area: int, width: int, height: int) -> bool:
    """A red patch that can be the stage's top with a piece covered."""
    if not STAGE_AREA[0] <= area <= STAGE_AREA[1]:
        return False
    if width > STAGE_MAX_SIZE[0] or height > STAGE_MAX_SIZE[1] or height <= 0:
        return False
    return COVERED_ASPECT[0] <= width / height <= COVERED_ASPECT[1]


def _under_hud(centre: tuple[int, int]) -> bool:
    return any(x0 <= centre[0] < x1 and y0 <= centre[1] < y1 for x0, y0, x1, y1 in STAGE_HUD_BOXES)


def find_stages(frame_1080: np.ndarray) -> list[StagePatch]:
    """Every red patch in a 1920x1080 BGR frame that can be the stage's top,
    largest first: the full shape, or (``shaped`` False) the stage's area
    with a piece covered."""
    hsv = cv2.cvtColor(frame_1080[:, :, :3], cv2.COLOR_BGR2HSV)
    hue, saturation, value = cv2.split(hsv)
    red = ((hue <= 8) | (hue >= 168)) & (saturation >= 120) & (value >= 50)
    mask = red.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    count, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask)
    size = (frame_1080.shape[1], frame_1080.shape[0])
    found = []
    for index in range(1, count):
        x = int(stats[index][cv2.CC_STAT_LEFT])
        y = int(stats[index][cv2.CC_STAT_TOP])
        area = int(stats[index][cv2.CC_STAT_AREA])
        width = int(stats[index][cv2.CC_STAT_WIDTH])
        height = int(stats[index][cv2.CC_STAT_HEIGHT])
        if not covered_stage_shaped(area, width, height):
            continue
        centre = (int(centroids[index][0]), int(centroids[index][1]))
        cut = _touches_edge(x, y, width, height, size) or _under_hud(centre)
        found.append(StagePatch(centre, area, cut, stage_shaped(area, width, height)))
    found.sort(key=lambda patch: -patch.area)
    return found


def find_stage(
    frame_1080: np.ndarray, near: tuple[int, int] | None = None
) -> tuple[int, int] | None:
    """Centre of the red stage top in a 1920x1080 BGR frame, or None.

    Several red patches can have the stage's shape: a player's 1080p frame
    (v0.3.24, 11-18) had the red curtain at the top-right corner, cut by the
    screen edge under the HUD icons, at (1793, 48) and larger than the stage
    at (1238, 409).  Taking only the largest one returned the curtain every
    time; the walk then threw it away as too far and took the stage as lost.
    So every candidate is kept:
    - ``near`` (where the stage should be after the last step): the
      candidate closest to it, cut by the edge or partly covered (a pillar
      or someone in front, see COVERED_ASPECT) or not; the caller still
      checks the distance;
    - no ``near``: the largest one that the screen edge does not cut, the
      full shape before a covered one.  A patch cut by the edge has no
      reliable shape and sits under the HUD corners; it is never walked to
      or clicked first.
    """
    return pick_stage(find_stages(frame_1080), near)


def pick_stage(
    candidates: list[StagePatch], near: tuple[int, int] | None = None
) -> tuple[int, int] | None:
    """The stage among ``candidates`` (see find_stage)."""
    if near is not None:
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda patch: (patch.centre[0] - near[0]) ** 2 + (patch.centre[1] - near[1]) ** 2,
        ).centre
    whole = [patch for patch in candidates if not patch.cut]
    whole.sort(key=lambda patch: not patch.shaped)  # stable: largest first within each
    return whole[0].centre if whole else None


def describe_stages(candidates: list[StagePatch], chosen: tuple[int, int] | None) -> str:
    """Short text of every candidate for the problem summary."""
    if not candidates:
        return "没有红色舞台形状"
    parts = []
    for patch in candidates[:4]:
        kind = "边缘/介面" if patch.cut else ("完整" if patch.shaped else "被挡一角")
        mark = "←选" if patch.centre == chosen else ""
        parts.append(f"{patch.centre}{kind}{mark}")
    return " ".join(parts)


def plan_move(
    stage: tuple[int, int], target: tuple[int, int] = STAGE_TARGET
) -> tuple[WalkStep, ...] | None:
    """Keys to hold together so the character walks straight at the stage
    (None: arrived).  Leo 11-18 「根據人物和舞台位置去調整方向鍵」: one key
    at a time walks a staircase off the straight line; W+D together walks
    the line.  Each key is held for its axis's share of the way, and both are
    shortened by the same factor to MAX_STEP_SECONDS so the direction stays.
    A key whose share is below MIN_STEP_SECONDS is left out."""
    dx = stage[0] - target[0]
    dy = stage[1] - target[1]
    if (dx * dx + dy * dy) ** 0.5 <= ARRIVED_DISTANCE:
        return None
    x_time = abs(dx) / PIXELS_PER_SECOND["x"]
    y_time = abs(dy) / PIXELS_PER_SECOND["y"]
    scale = min(1.0, MAX_STEP_SECONDS / max(x_time, y_time))
    steps = []
    for key, seconds in (("a" if dx < 0 else "d", x_time * scale), ("s" if dy > 0 else "w", y_time * scale)):
        if seconds >= MIN_STEP_SECONDS:
            steps.append(WalkStep(key, round(seconds, 3)))
    if not steps:
        single = plan_step(stage, target)
        return None if single is None else (single,)
    return tuple(steps)


def predict_after_move(position: tuple[int, int], steps) -> tuple[int, int]:
    """Where a ground point moves on screen after all ``steps``."""
    for step in steps:
        position = predict_after_step(position, step)
    return position


def plan_step(stage: tuple[int, int], target: tuple[int, int] = STAGE_TARGET) -> WalkStep | None:
    """Next key press that brings the stage toward ``target`` (None: arrived).

    The camera follows the character, so walking left moves the stage right on
    screen: a stage left of the target means walk left (A), below means S.
    """
    dx = stage[0] - target[0]
    dy = stage[1] - target[1]
    if (dx * dx + dy * dy) ** 0.5 <= ARRIVED_DISTANCE:
        return None
    if abs(dx) / PIXELS_PER_SECOND["x"] >= abs(dy) / PIXELS_PER_SECOND["y"]:
        key, distance, speed = ("a" if dx < 0 else "d"), abs(dx), PIXELS_PER_SECOND["x"]
    else:
        key, distance, speed = ("s" if dy > 0 else "w"), abs(dy), PIXELS_PER_SECOND["y"]
    seconds = min(MAX_STEP_SECONDS, max(MIN_STEP_SECONDS, distance / speed))
    return WalkStep(key, round(seconds, 3))


# A step moves the stage on screen by about the step's walk (speeds above;
# measured 2026-11-05 at 1080p: W/S ~420, A/D ~650 px/s).  A red patch this
# far from where the stage should be after a step is something else: the
# bar's red carpet, 500+ px away (4K PC 1080p clone 2026-11-05).
STAGE_JUMP_LIMIT = 250.0
OPPOSITE_KEYS = {"w": "s", "s": "w", "a": "d", "d": "a"}

# Short taps tried around the centre when the stage is reached but the
# pre-battle screen has not opened yet (occlusion biases the stage centroid).
NUDGE_SEQUENCE = (
    WalkStep("s", 0.08),
    WalkStep("a", 0.08),
    WalkStep("w", 0.08),
    WalkStep("w", 0.08),
    WalkStep("d", 0.08),
    WalkStep("d", 0.08),
    WalkStep("s", 0.08),
    WalkStep("s", 0.08),
)


# 末日之书 (LAST NIGHT) field: the red crossed-swords battle marker, about
# 30x28 px and 420 red pixels (live 2026-09-26).  Walking onto it opens the
# boss page.  The whole screen is searched (the field keeps the character's
# last position, so the marker can sit at the very edge, live (1877, 133))
# except the HUD parts that carry red: minimap with its own small marker,
# the event logo, the red "!" badges of the top-right icons.
MARKER_HUD_MASKS = (
    (115, 85, 180, 175),  # minimap
    (1560, 100, 285, 115),  # event logo
    (1540, 10, 350, 95),  # top-right icons and their badges
)
MARKER_AREA = (250, 900)
MARKER_SIDE = (18, 48)
# The character's feet: the marker sits here when the character stands on it.
MARKER_TARGET = (955, 545)


# Buttons and text lying over a cartridge field (x0, y0, x1, y1 at 1080): the
# ground under them cannot be clicked.  YES-BD2 #221: the 魔王城 marker stood
# at (963, 82), its click opened the gold's own window, the next one closed
# it, six times over (70 s).
FIELD_HUD_BOXES = (
    (0, 0, 330, 270),  # buffs, minimap, quick hunt
    (630, 0, 1290, 110),  # diamonds, gold and the other two counts
    (1530, 0, 1920, 115),  # top-right icons
    (1350, 680, 1920, 1080),  # skill wheel
    (180, 770, 400, 990),  # on-screen arrow pad
    (800, 950, 1130, 1080),  # bottom buttons
)
FIELD_HUD_MARGIN = 20
FIELD_CLICK_STEP = 10.0


def ground_point(target: tuple[int, int]) -> tuple[int, int]:
    """Where to click to walk to ``target``: the spot itself, or when a button
    lies over it the nearest free ground on the way there.  That walk brings
    the spot out from under the button, for the next look to find."""

    def covered(x: float, y: float) -> bool:
        margin = FIELD_HUD_MARGIN
        return any(
            x0 - margin <= x < x1 + margin and y0 - margin <= y < y1 + margin
            for x0, y0, x1, y1 in FIELD_HUD_BOXES
        )

    x, y = target
    if not covered(x, y):
        return target
    dx, dy = MARKER_TARGET[0] - x, MARKER_TARGET[1] - y
    steps = max(1, int(math.hypot(dx, dy) / FIELD_CLICK_STEP))
    for step in range(1, steps + 1):
        spot = x + dx * step / steps, y + dy * step / steps
        if not covered(*spot):
            return round(spot[0]), round(spot[1])
    return target


# The crossed swords' shape (cut from the 魔王城 altar marker, the same icon
# on the 末日之书 field; alpha = its red pixels).  Colour and size alone also
# take red clothes on the party: a player's 2560x1440 frame (11-09) had a red
# skirt at (907, 521), 469 px against the marker's 466, so the walk went for
# the skirt, which moves with the character, and never got anywhere.  On that
# frame the shape scores 0.79 on the marker and at most 0.45 elsewhere.
MARKER_TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "recognition-assets" / "template-assets" / "evil_castle" / "castle_marker.png"
)
# A red patch with this crossed-swords score is the marker for sure.
MARKER_SHAPE_SCORE = 0.6
# The shape alone, without a red patch of the right size (e.g. partly
# covered): needs a higher score and mostly marker-red pixels.
MARKER_SHAPE_ONLY_SCORE = 0.8
MARKER_SHAPE_ONLY_RED = 0.6
# Where the character and the party following it stand (the camera keeps
# the character at the centre).  A red patch here that does not have the
# crossed-swords shape is someone's clothes, not the marker.
PARTY_BOX = (830, 340, 1090, 600)
_marker_template: list = []


def _marker_shape() -> tuple[np.ndarray, np.ndarray] | None:
    if not _marker_template:
        image = cv2.imdecode(np.fromfile(str(MARKER_TEMPLATE), np.uint8), cv2.IMREAD_UNCHANGED)
        if image is None or image.ndim != 3 or image.shape[2] != 4:
            _marker_template.append(None)
        else:
            _marker_template.append(
                (cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2GRAY), image[:, :, 3])
            )
    return _marker_template[0]


def _shape_response(grey: np.ndarray, box: tuple[int, int, int, int]) -> tuple[float, tuple[int, int]]:
    """Best crossed-swords score inside ``box`` (x0, y0, x1, y1) and its centre."""
    shape = _marker_shape()
    if shape is None:
        return 0.0, (0, 0)
    template, mask = shape
    height, width = template.shape
    x0, y0 = max(0, box[0] - width // 2), max(0, box[1] - height // 2)
    x1 = min(grey.shape[1], box[2] + width - width // 2)
    y1 = min(grey.shape[0], box[3] + height - height // 2)
    if x1 - x0 < width or y1 - y0 < height:
        return 0.0, (0, 0)
    response = np.nan_to_num(
        template_match_response(grey[y0:y1, x0:x1], template, mask, zero_mean=True),
        nan=-1.0, posinf=-1.0, neginf=-1.0,
    )
    _low, score, _where, (x, y) = cv2.minMaxLoc(response)
    return float(score), (x0 + x + width // 2, y0 + y + height // 2)


def marker_shape_score(frame_1080: np.ndarray, centre: tuple[int, int], reach: int = 8) -> float:
    """How much the spot around ``centre`` looks like the crossed swords."""
    grey = cv2.cvtColor(frame_1080[:, :, :3], cv2.COLOR_BGR2GRAY)
    x, y = centre
    return _shape_response(grey, (x - reach, y - reach, x + reach, y + reach))[0]


def _in_party_box(point: tuple[int, int]) -> bool:
    x0, y0, x1, y1 = PARTY_BOX
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1


def _red_mask(frame_1080: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame_1080[:, :, :3], cv2.COLOR_BGR2HSV)
    hue, saturation, value = cv2.split(hsv)
    return ((hue <= 8) | (hue >= 168)) & (saturation >= 120) & (value >= 50)


# A spot that stays this close after a step that should have moved it at
# least FOLLOW_MIN_SHIFT is on the party (moves with the camera), not on the
# ground; IGNORE_RADIUS around such a spot is left out afterwards.
FOLLOW_STILL_PIXELS = 12.0
FOLLOW_MIN_SHIFT = 25.0
IGNORE_RADIUS = 20.0


def follows_character(
    before: tuple[int, int], after: tuple[int, int], step: "WalkStep"
) -> bool:
    """True when a red spot did not move although ``step`` moved the view."""
    expected = predict_after_step(before, step)
    shift = ((expected[0] - before[0]) ** 2 + (expected[1] - before[1]) ** 2) ** 0.5
    still = ((after[0] - before[0]) ** 2 + (after[1] - before[1]) ** 2) ** 0.5
    return shift >= FOLLOW_MIN_SHIFT and still <= FOLLOW_STILL_PIXELS


# The view counts as moved after a step when the scene shifted this much
# (1080 reference); walking into a wall leaves it still, and then a red spot
# that stayed put proves nothing.
VIEW_MOVED_PIXELS = 10.0
# Only the play area is compared (x0, y0, x1, y1 at 1080): the HUD stands
# still while the scene moves, and over the whole screen it won.  2K clone
# 11-18, PVP hub: the whole-screen shift read 0-3 px after every step while
# the stage moved 100-160 px, so every step was written down as 「画面没动」;
# this box read 20-45 px for 0.08 s taps.
VIEW_BOX = (400, 280, 1520, 940)


def scene_offset(before_1080: np.ndarray, after_1080: np.ndarray) -> tuple[float, float]:
    """How far the scene moved on screen between two 1080 frames (dx, dy):
    walking left moves it right (+dx)."""
    x0, y0, x1, y1 = VIEW_BOX
    small = []
    for frame in (before_1080, after_1080):
        crop = frame[y0:y1, x0:x1, :3]
        grey = cv2.cvtColor(cv2.resize(crop, ((x1 - x0) // 4, (y1 - y0) // 4)), cv2.COLOR_BGR2GRAY)
        small.append(np.float32(grey))
    window = cv2.createHanningWindow((small[0].shape[1], small[0].shape[0]), cv2.CV_32F)
    (dx, dy), _response = cv2.phaseCorrelate(small[0], small[1], window)
    return 4.0 * dx, 4.0 * dy


def view_shift(before_1080: np.ndarray, after_1080: np.ndarray) -> float:
    """How far the scene moved between two 1080 frames, in pixels."""
    dx, dy = scene_offset(before_1080, after_1080)
    return (dx * dx + dy * dy) ** 0.5


# PVP hub: the red ✕ hangs above the stage (the game's 定位修正 template is
# this ✕).  Player 11-18 frame: ✕ (1238, 270), stage centre (1237, 410);
# 2K clone 11-18 the ✕ alone at the bottom-left edge while the character was
# at the bar.  The stage-shaped red near the bar (a cut piece of its carpet)
# is then not where the ✕ says.  Its crossed-swords shape scores 0.88-0.97,
# anything else in the hub at most 0.51.
STAGE_BELOW_MARKER = 140
# A stage-shaped red patch this near the ✕'s stage is that stage.
MARKER_MATCH_PIXELS = 120.0
# Where the ✕ is on screen when the character stands on the stage.  Next to
# the stage the party covers part of its red top and its centre reads 60-70
# px left of the ✕; the ✕ itself is never covered.  2K clone 11-18, 14 walks:
# the pre-battle screen opened with the ✕ at x 880-1000, y 395-460, and not
# yet at y 375-395 (one W tap later it opened).
STAGE_MARKER_TARGET = (950, 425)


def find_stage_marker(frame_1080: np.ndarray) -> tuple[int, int] | None:
    """Centre of the PVP hub's ✕ over the stage (by its shape), or None."""
    return _marker_by_shape(frame_1080, _red_mask(frame_1080))


def stage_from_marker(marker: tuple[int, int]) -> tuple[int, int]:
    """Where the stage centre is on screen when its ✕ is at ``marker``."""
    return marker[0], marker[1] + STAGE_BELOW_MARKER


def sure_stage(frame_1080: np.ndarray) -> tuple[int, int] | None:
    """Where to click the stage when two cues agree, anywhere on screen
    (None: not both seen): a stage-shaped red patch, and

    - the ✕ right above it, or
    - no ✕ (the party stands in front of it, 4K clone 12-27) but the minimap
      shows open floor all around the character.  Where the bar's carpet
      shows a stage-shaped piece the floor lies on one side only: share
      0.38-0.49 on four frames there, 0.84-0.87 on eleven at the stage.

    YES-BD2 #190: the hub opens where the player last stood, the stage was at
    (1170, 471) and the stage picture was only looked for left of x 1090."""
    stages = find_stages(frame_1080)
    if not stages:
        return None
    marker = find_stage_marker(frame_1080)
    if marker is not None:
        below = stage_from_marker(marker)
        near = [patch for patch in stages if _spread(patch.centre, below) <= MARKER_MATCH_PIXELS]
        if not near:
            return None
        return _clear_of_hud(frame_1080, min(near, key=lambda patch: _spread(patch.centre, below)).centre)
    if floor_share(frame_1080) < FLOOR_OPEN_SHARE:
        return None
    whole = [patch for patch in stages if patch.shaped and not patch.cut]
    return whole[0].centre if len(whole) == 1 else None


def _clear_of_hud(frame_1080: np.ndarray, centre: tuple[int, int]) -> tuple[int, int] | None:
    """A spot of the stage no button lies on: its centre, or beside it.  The
    on-screen arrow pad covers a stage at the bottom left; a click there
    would press an arrow (4K clone 12-27: centre (383, 855))."""
    red = _red_mask(frame_1080)
    height, width = red.shape
    for dx, dy in ((0, 0), (60, 0), (-60, 0), (90, 0), (-90, 0), (0, -40), (0, 40)):
        x, y = centre[0] + dx, centre[1] + dy
        if not (10 <= x < width - 10 and 10 <= y < height - 10):
            continue
        if any(x0 - 10 <= x < x1 + 10 and y0 - 10 <= y < y1 + 10 for x0, y0, x1, y1 in STAGE_HUD_BOXES):
            continue
        if red[y - 5 : y + 6, x - 5 : x + 6].mean() > 0.6:
            return x, y
    return None


def _spread(a: tuple[int, int], b: tuple[int, int]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


# The minimap (top left, 1080 reference): the player sits at its centre, the
# hub's floor is light grey, walls and the bar dark.  At the stage the floor
# is all around (share 0.84-0.86 on three player frames); at the bar (2K
# clone 11-18) about half of it, lying toward the stage (lower left).  When
# neither the stage nor its ✕ is on screen the walk goes that way.
MINIMAP_CENTRE = (207, 172)
MINIMAP_RADIUS = 64
MINIMAP_PLAYER_RADIUS = 14
FLOOR_OPEN_SHARE = 0.75
FLOOR_LEAN_PIXELS = 6.0
# How far away the search walks toward: off screen, so a step is full length.
SEARCH_REACH = 700


def _minimap_floor(frame_1080: np.ndarray):
    """(floor mask, its share of the ring, xx, yy) on the minimap, or None."""
    cx, cy = MINIMAP_CENTRE
    r = MINIMAP_RADIUS
    patch = frame_1080[cy - r : cy + r + 1, cx - r : cx + r + 1, :3]
    if patch.shape[:2] != (2 * r + 1, 2 * r + 1):
        return None
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    distance = np.hypot(xx, yy)
    ring = (distance <= r) & (distance >= MINIMAP_PLAYER_RADIUS)
    floor = ring & (hsv[:, :, 2] > 140) & (hsv[:, :, 1] < 45)
    return floor, int(floor.sum()) / max(1, int(ring.sum())), xx, yy


def floor_share(frame_1080: np.ndarray) -> float:
    """How much of the minimap around the character is floor (0: no minimap)."""
    seen = _minimap_floor(frame_1080)
    return 0.0 if seen is None else seen[1]


# Less floor than this is no hub minimap at all: the pre-battle page read 0.08.
FLOOR_HUB_SHARE = 0.2


def beside_the_floor(frame_1080: np.ndarray) -> bool:
    """The character stands at the side of the hub: at the bar, by a wall."""
    return floor_share(frame_1080) >= FLOOR_HUB_SHARE and floor_direction(frame_1080) is not None


def floor_direction(frame_1080: np.ndarray) -> tuple[float, float] | None:
    """Unit vector toward the open floor on the minimap, or None (floor all
    around, or no minimap)."""
    seen = _minimap_floor(frame_1080)
    if seen is None:
        return None
    floor, share, xx, yy = seen
    if share == 0 or share >= FLOOR_OPEN_SHARE:
        return None
    dx, dy = float(xx[floor].mean()), float(yy[floor].mean())
    length = (dx * dx + dy * dy) ** 0.5
    if length < FLOOR_LEAN_PIXELS:
        return None
    return dx / length, dy / length


def search_point(direction: tuple[float, float], target: tuple[int, int] = STAGE_TARGET) -> tuple[int, int]:
    """A point SEARCH_REACH off the target toward ``direction``, walked to
    like a stage there."""
    return round(target[0] + direction[0] * SEARCH_REACH), round(target[1] + direction[1] * SEARCH_REACH)


def _ignored(point: tuple[int, int], ignore) -> bool:
    return any(
        ((point[0] - x) ** 2 + (point[1] - y) ** 2) ** 0.5 <= IGNORE_RADIUS for x, y in ignore
    )


def find_marker(
    frame_1080: np.ndarray, ignore: tuple[tuple[int, int], ...] = ()
) -> tuple[int, int] | None:
    """Centre of the red crossed-swords battle marker, or None.

    Three cues, any one can find it; the shape decides between them:
    1. a red patch of the marker's size that has the crossed-swords shape;
    2. the shape alone, mostly marker red (a patch cut by something);
    3. a red patch of the marker's size away from the party (the shape can
       be blurred on a low-quality capture), the largest one.
    A red patch on the party without the shape is never taken.  ``ignore``
    (spots seen to move with the character, see follows_character) only
    drops cue 3: a patch with the crossed-swords shape is always the marker.
    """
    red = _red_mask(frame_1080)
    mask = red.astype(np.uint8) * 255
    for x, y, w, h in MARKER_HUD_MASKS:
        mask[y : y + h, x : x + w] = 0
    count, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask)
    patches = []
    for index in range(1, count):
        area = int(stats[index][cv2.CC_STAT_AREA])
        width = int(stats[index][cv2.CC_STAT_WIDTH])
        height = int(stats[index][cv2.CC_STAT_HEIGHT])
        if not MARKER_AREA[0] <= area <= MARKER_AREA[1]:
            continue
        low, high = MARKER_SIDE
        if not (low <= width <= high and low <= height <= high):
            continue
        patches.append((area, (int(centroids[index][0]), int(centroids[index][1]))))
    shaped = []
    for area, centre in patches:
        score = marker_shape_score(frame_1080, centre)
        if score >= MARKER_SHAPE_SCORE:
            shaped.append((score, centre))
    if shaped:
        return max(shaped)[1]
    shape_only = _marker_by_shape(frame_1080, red)
    if shape_only is not None:
        return shape_only
    away = [
        (area, centre)
        for area, centre in patches
        if not _in_party_box(centre) and not _ignored(centre, ignore)
    ]
    return max(away)[1] if away else None


def _marker_by_shape(frame_1080: np.ndarray, red: np.ndarray) -> tuple[int, int] | None:
    """The crossed swords found by shape over the whole screen, or None."""
    shape = _marker_shape()
    if shape is None:
        return None
    _template, mask = shape
    height, width = mask.shape
    grey = cv2.cvtColor(frame_1080[:, :, :3], cv2.COLOR_BGR2GRAY)
    response = np.nan_to_num(
        template_match_response(grey, _template, mask, zero_mean=True),
        nan=-1.0, posinf=-1.0, neginf=-1.0,
    )
    for x, y, w, h in MARKER_HUD_MASKS:
        response[max(0, y - height) : y + h, max(0, x - width) : x + w] = -1.0
    inside = mask > 0
    for _candidate in range(3):
        _low, score, _where, (x, y) = cv2.minMaxLoc(response)
        if score < MARKER_SHAPE_ONLY_SCORE:
            return None
        patch = red[y : y + height, x : x + width]
        if patch.shape == mask.shape and float(patch[inside].mean()) >= MARKER_SHAPE_ONLY_RED:
            return x + width // 2, y + height // 2
        response[max(0, y - 10) : y + 10, max(0, x - 10) : x + 10] = -1.0
    return None


def predict_after_step(position: tuple[int, int], step: WalkStep) -> tuple[int, int]:
    """Where a ground point moves on screen after ``step``.

    Used while the marker hides behind a masked HUD area (live: it slid under
    the event logo after one D step): walking right moves the view right, so
    the point moves left on screen, and so on.
    """
    x, y = position
    if step.key in ("a", "d"):
        shift = round(PIXELS_PER_SECOND["x"] * step.seconds)
        x += shift if step.key == "a" else -shift
    else:
        shift = round(PIXELS_PER_SECOND["y"] * step.seconds)
        y += shift if step.key == "w" else -shift
    return x, y
