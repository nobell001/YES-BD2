"""The game's server-wait ring: while it shows, the game takes no mouse click.

YES-BD2 #138 (v0.5.55, 桌面分身 1080p, 跑商 卖): for about 40 s the game
ignored every click (价目表 ×2, MAX, ✕ ×2, a goods card ×3) while Esc still
worked.  All five pictures of the report (15:33:04-15:33:13) show a small
ring in the middle of the screen, a little above centre (x 960, y 420 on
1920x1080): a navy disk with a white icon (a star, sometimes another one),
inside a light grey arc that turns.  Live 4K 桌面分身 2026-12-19: the ring
shows 0.1-0.3 s after pressing 商店 or 价目表; a click on 对话 while it was
up was ignored 6 of 6 times (the game's click ripple still showed), the same
click before it worked 3 of 4 times, and Esc closed the menu with the ring
still up.  So it is the game waiting for its server; a slow network keeps it
up (Leo 2026-12-19 「那是他太卡吧」).

The ring is found by colour and light only, no OCR, either way:

- navy in the inner disk, light grey in the arc's band, and no navy outside
  the arc (a navy page there is not it): the dark shop pages;
- its shape alone: a bright centre (the icon), and on enough rays from it a
  thin bright band (the arc) brighter than both its inside (the disk) and its
  outside.  The disk lets the scene through: beside 洛兹 in 梦幻广场 the
  orange house behind it left no navy at all (live 4K 桌面分身 2026-12-19,
  scores (0.0, 0.49, 0.0)), and a 主页 picture has as much light in the arc's
  band (0.47-0.51) with no ring, so the band alone is not enough.

The game draws it in fixed pixels, whatever the window's size: at 2560x1440
its centre is 120 px above the middle and its arc 21-23 px from there, the
same as at 1920x1080 (players YES-BD2 #152 and #182, both 2560x1440).  Looked
for at 160 px and 27-31 px, it was never seen on a 2K full screen.
"""

from __future__ import annotations

from itertools import combinations

import cv2
import numpy as np

# Its centre is this far above the middle of the picture (1920x1080: 960, 420)
# and the radii below are pixels, on every window size.
CENTRE_ABOVE = 120
REFERENCE_HEIGHT = 1080
DISK_RADII = (5, 13)  # navy (the white icon sits inside 5 px)
ARC_RADII = (18, 26)  # the turning arc
OUTSIDE_RADII = (30, 40)  # no navy here
DISK_NAVY_MIN = 0.40  # player frames: 0.55-0.65
ARC_LIGHT_MIN = 0.20  # player frames: 0.40-0.46 (the arc is never a full circle)
OUTSIDE_NAVY_MAX = 0.05  # player frames: 0.00
# Navy: blue well above red and green (the disk is about B 120, G 50, R 40).
NAVY_BLUE_OVER_RED = 35
NAVY_BLUE_OVER_GREEN = 20
NAVY_BLUE_RANGE = (60, 200)
# Light grey: bright, all three channels close.
LIGHT_MIN = 140
LIGHT_SPREAD_MAX = 25

# Shape: radii in pixels (median grey on the three pictures:
# icon 185-210 at r 0-2, disk 41-114 at r 8-14, arc 156-196 at r 20-23,
# outside 29-150 at r 28-31).
CENTRE_RADIUS = 2
INNER_BAND = (8, 14)
ARC_BAND = (20, 23)
OUTER_BAND = (28, 31)
RAYS = 72
ARC_OVER_SIDES_MIN = 40  # grey levels the arc stands above both sides on a ray
CENTRE_OVER_INNER_MIN = 50
RAY_SHARE_MIN = 0.35  # the arc is never a full circle

# Turning: what changes between two pictures.  The
# #171 pictures: band 0.09-0.41, disk 0.01-0.15, page around it 0.00-0.13.
PATCH_REACH = 44  # px each side of the centre
TURN_DIFF_MIN = 12  # grey levels a pixel must change
TURN_BAND_MIN = 0.07
TURN_DISK_RADII = (5, 14)
TURN_OUTSIDE_RADII = (30, 42)
TURN_ELSEWHERE_MAX = 0.6  # of the band's own share: more = the scene moves
TURN_SECTORS = 12
TURN_SECTOR_SHARE = 0.12
TURN_SECTORS_MIN = 3  # the arc moved, not one sparkle on the band
TURN_LOOKS = 4  # pictures, LOOK_EVERY_SECONDS apart
TURN_PAIRS_MIN = 2
# After a wait that ran out, the next presses look for the faint ring too
# (it costs TURN_LOOKS pictures) for this long.
STUCK_RECENT_SECONDS = 60.0

# A press on the spot of the press before it, this long after it (seconds),
# is most likely one the game did not take: the faint ring is looked for
# first (YES-BD2 #175: 付费商店 opened on a light banner, the ring up for 17 s;
# 「礼包」 ×3 and the back arrow were pressed into it).  Quicker ones are
# presses meant to repeat (skipping lines, 「+」).
REPEAT_PRESS_SECONDS = (1.2, 20.0)
REPEAT_SPOT_SHARE = 0.005  # of the window; whole numbers are pixels
REPEAT_SPOT_PIXELS = 8
QUICK_LOOKS = 3  # nothing turned in the first three pictures: no ring

# How long a click waits for the ring to go (Leo 2026-12-19 「那就改 但也不能
# 無限等下去吧」): the general stuck limit, 10 s.
WAIT_MAX_SECONDS = 10.0
LOOK_EVERY_SECONDS = 0.25
GIVE_UP_WORDS = "转圈等服务器"
GIVE_UP_NOTE = "游戏一直在转圈等服务器（可能网络卡），等了 {seconds:.0f} 秒还没好"


def places(height: int, width: int) -> list[tuple[float, float, float]]:
    """(centre x, centre y, scale) of each place the ring can be on a frame of
    this size: in the game's fixed pixels, and grown with the picture (a
    picture resized after it was taken)."""
    return [
        (width / 2, height / 2 - CENTRE_ABOVE * scale, scale)
        for scale in dict.fromkeys((1.0, height / REFERENCE_HEIGHT))
    ]


def scores(frame, place=None) -> tuple[float, float, float] | None:
    """(navy share in the disk, light share in the arc band, navy share
    outside) at ``place`` (the first of ``places``), or None when the frame
    cannot hold the ring."""
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        return None
    height, width = frame.shape[:2]
    cx, cy, scale = place or places(height, width)[0]
    reach = int(np.ceil(OUTSIDE_RADII[1] * scale)) + 1
    x0, x1 = int(cx) - reach, int(cx) + reach + 1
    y0, y1 = int(cy) - reach, int(cy) + reach + 1
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height or reach < 8:
        return None
    patch = frame[y0:y1, x0:x1, :3].astype(np.int16)
    blue, green, red = patch[..., 0], patch[..., 1], patch[..., 2]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    radius = np.hypot(yy + 0.5 - cy, xx + 0.5 - cx) / scale
    navy = (
        (blue - red > NAVY_BLUE_OVER_RED)
        & (blue - green > NAVY_BLUE_OVER_GREEN)
        & (blue >= NAVY_BLUE_RANGE[0])
        & (blue <= NAVY_BLUE_RANGE[1])
    )
    top = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    light = (low >= LIGHT_MIN) & (top - low <= LIGHT_SPREAD_MAX)

    def share(mask, radii):
        band = (radius >= radii[0]) & (radius < radii[1])
        return float(mask[band].mean()) if band.any() else 0.0

    return share(navy, DISK_RADII), share(light, ARC_RADII), share(navy, OUTSIDE_RADII)


def shape_share(frame, place=None) -> float | None:
    """Share of rays on which the arc's band stands out above both sides,
    0 when the centre is not the bright icon; None when the frame cannot
    hold the ring."""
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        return None
    height, width = frame.shape[:2]
    cx, cy, scale = place or places(height, width)[0]
    reach = OUTER_BAND[1] * scale + 1
    if cx - reach < 0 or cy - reach < 0 or cx + reach >= width or cy + reach >= height or scale < 0.3:
        return None
    angles = np.linspace(0.0, 2 * np.pi, RAYS, endpoint=False)

    def band(radii):
        radius = np.arange(radii[0], radii[1] + 1, dtype=np.float32) * scale
        xs = np.rint(cx + np.outer(np.cos(angles), radius)).astype(int)
        ys = np.rint(cy + np.outer(np.sin(angles), radius)).astype(int)
        # Only the pixels on the rays: a whole 4K frame in grey costs ~30 ms.
        return frame[ys, xs, :3].astype(np.float32).mean(axis=2).mean(axis=1)

    inner = band(INNER_BAND)
    centre = float(np.median(band((0, CENTRE_RADIUS))))
    if centre - float(np.median(inner)) < CENTRE_OVER_INNER_MIN:
        return 0.0
    arc = band(ARC_BAND)
    outer = band(OUTER_BAND)
    return float(np.mean(arc - np.maximum(inner, outer) >= ARC_OVER_SIDES_MIN))


def ring_shown(frame) -> bool:
    """The server-wait ring is on ``frame``."""
    if frame is None or getattr(frame, "ndim", 0) != 3:
        return False
    return any(_ring_at(frame, place) for place in places(*frame.shape[:2]))


def _ring_at(frame, place) -> bool:
    found = scores(frame, place)
    if found is None:
        return False
    disk, arc, outside = found
    if disk >= DISK_NAVY_MIN and arc >= ARC_LIGHT_MIN and outside <= OUTSIDE_NAVY_MAX:
        return True
    share = shape_share(frame, place)
    return share is not None and share >= RAY_SHARE_MIN


def ring_patch(frame):
    """The pictures around each of the ring's places, kept for turning; None
    when the frame cannot hold any."""
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] < 3:
        return None
    patches = tuple(_patch_at(frame, place) for place in places(*frame.shape[:2]))
    return patches if any(patch is not None for patch in patches) else None


def _patch_at(frame, place):
    height, width = frame.shape[:2]
    cx, cy, scale = place
    reach = PATCH_REACH * scale
    x0, x1 = round(cx - reach), round(cx + reach)
    y0, y1 = round(cy - reach), round(cy + reach)
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height or reach < 8:
        return None
    side = 2 * PATCH_REACH
    patch = np.ascontiguousarray(frame[y0:y1, x0:x1, :3])
    if patch.shape[:2] == (side, side):
        return patch.copy()
    way = cv2.INTER_AREA if patch.shape[0] > side else cv2.INTER_LINEAR
    return cv2.resize(patch, (side, side), interpolation=way)


def _arc_moved(before, after) -> bool:
    changed = cv2.absdiff(before, after).max(axis=2) > TURN_DIFF_MIN
    yy, xx = np.mgrid[0 : 2 * PATCH_REACH, 0 : 2 * PATCH_REACH] + 0.5 - PATCH_REACH
    radius = np.hypot(yy, xx)

    def share(radii):
        return float(changed[(radius >= radii[0]) & (radius < radii[1])].mean())

    band = share(ARC_RADII)
    if band < TURN_BAND_MIN:
        return False
    if max(share(TURN_DISK_RADII), share(TURN_OUTSIDE_RADII)) > TURN_ELSEWHERE_MAX * band:
        return False
    in_band = (radius >= ARC_RADII[0]) & (radius < ARC_RADII[1])
    sector = ((np.arctan2(yy, xx) + np.pi) / (2 * np.pi) * TURN_SECTORS).astype(int) % TURN_SECTORS
    moved = sum(
        float(changed[in_band & (sector == index)].mean()) >= TURN_SECTOR_SHARE
        for index in range(TURN_SECTORS)
    )
    return moved >= TURN_SECTORS_MIN


def same_spot(one, other) -> bool:
    """Two press points (window shares, or both pixels) are the same spot."""
    shares = all(0 <= value <= 1 for value in (*one, *other))
    reach = REPEAT_SPOT_SHARE if shares else REPEAT_SPOT_PIXELS
    return all(abs(a - b) <= reach for a, b in zip(one, other))


def _moved_pairs(patches) -> int:
    """Pairs of these pictures (ring_patch) that show the arc moving, at the
    place where most do."""
    patches = [patch for patch in patches if patch is not None]
    return max(
        (
            sum(
                _arc_moved(before, after)
                for before, after in combinations(at_place, 2)
                if before is not None and after is not None
            )
            for at_place in zip(*patches)
        ),
        default=0,
    )


def nothing_turned(patches) -> bool:
    """Not one pair of these pictures shows the arc moving."""
    return not _moved_pairs(patches)


def turning(patches) -> bool:
    """The arc turns in these pictures (ring_patch, oldest first) while
    everything beside it holds still."""
    return _moved_pairs(patches) >= TURN_PAIRS_MIN
