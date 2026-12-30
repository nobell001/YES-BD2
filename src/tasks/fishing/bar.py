"""Read the fishing minigame bar from one frame.

Leo 2026-12-09 「開發釣魚功能」.  After a fish bites, a long bar shows at the
bottom of the screen: a white star cursor runs left and right along it, and
the bar carries coloured stretches:

- blue: a hit (the fish loses HP);
- yellow: a critical hit (double damage), in the middle of the blue (83-102
  px on the first map, live 2K 2026-12-09; other tools' notes say narrower
  on harder maps);
- green: forbidden, a press while the cursor is on it costs time (not seen
  live yet: only 15-37 px glows read as green, so a real one must be wider).

A press (mouse or Space) while the cursor sits on blue/yellow is a hit; the
cursor then starts again.  The game sometimes throws the cursor back to the
left end and moves the yellow, and fish skills can speed it up or freeze it.

Where it is and its colours: public notes of a screen-based PC tool
(alkaidjin/Maa-Assistant-Browndust2, data/maintainer/agent/fishing/README.md,
measured on 720p frames 2026-10-01; facts only, none of its code): the bar's
inside is y 618-644 of 720 (the bright water panel right above it must stay
out, or every column reads blue), x 500-850; cursor near white, blue
H 190-220° with V >= 190 (the bar's own dark blue-grey floor is V 130-180),
yellow H 35-70°, green H 130-180°.  These are the starting values; the live
桌面分身 frames are what they get checked against.

Everything here is pure numpy on a frame of any size: ROIs and the returned
x positions are in 1920x1080 reference pixels.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080

# 720p (500, 618, 350, 30) x 1.5.
BAR_ROI = (750, 927, 525, 45)


@dataclass(frozen=True)
class HsvRange:
    """Hue in degrees (0-360), saturation and value 0-255 (inclusive)."""

    hue: tuple[float, float]
    sat: tuple[float, float]
    val: tuple[float, float]

    def mask(self, hsv: np.ndarray) -> np.ndarray:
        # OpenCV keeps hue as degrees / 2 (0-179) for 8-bit pictures.
        h = hsv[..., 0].astype(np.float32) * 2.0
        s = hsv[..., 1]
        v = hsv[..., 2]
        lo, hi = self.hue
        hue_ok = (h >= lo) & (h <= hi) if lo <= hi else (h >= lo) | (h <= hi)
        return (
            hue_ok
            & (s >= self.sat[0])
            & (s <= self.sat[1])
            & (v >= self.val[0])
            & (v <= self.val[1])
        )


@dataclass(frozen=True)
class BarColours:
    cursor: HsvRange = HsvRange((0, 360), (0, 60), (200, 255))
    blue: HsvRange = HsvRange((190, 220), (60, 255), (190, 255))
    yellow: HsvRange = HsvRange((35, 70), (90, 255), (140, 255))
    green: HsvRange = HsvRange((130, 180), (80, 255), (90, 255))
    # 金框 (a big fish's 「!!!」, live 4K 亞特蘭蒂斯 經典竿 2026-12-09): the
    # bar's rim turns gold and the cursor turns red / pink, same shape.
    red_cursor: HsvRange = HsvRange((330, 15), (50, 255), (110, 255))


DEFAULT_COLOURS = BarColours()

# Column rules, as parts of the bar's height or reference px.
# The star cursor crosses the whole bar; two fixed white marks inside the bar
# are a little shorter (~26 of 30 px at 720p), so a cursor column needs almost
# the full height.
CURSOR_COLUMN_PART = 0.9
# With more than one white star on the bar (分身指针), the real one is the
# purest white: mean saturation of its pixels at most this.
CURSOR_MAX_SAT = 35.0
# 金框: the gold rim is a yellow line along the bar's bottom rows (y 968-971,
# live 4K 亞特蘭蒂斯), read as one long yellow zone.  A yellow row lit over
# this part of the bar is rim, not a zone (the widest real yellow is ~100 of
# ~460 px).
RIM_ROW_PART = 0.5
# 貝殼 (a fish skill, 亞特蘭蒂斯 / 寒霜海峡 / 天空島): big purple shells sit
# on the bar; their pale cyan tops read as ~47 px of blue.  The shell's
# purple columns (45-61 px, live 2K + 4K) and a little room are cut out of
# the blue; a real blue beside or under a shell keeps the rest.
SHELL_PURPLE = HsvRange((240, 300), (50, 255), (110, 255))
SHELL_MIN_WIDTH = 35.0
SHELL_ROOM = 3.0
# The red cursor (金框) is read only when no white one is: its columns fill
# 41-45 of 45 rows (pink ones 34-37); the red "1"-"3" on an ice crystal
# fills at most 31, so a red column needs this much of the height.
RED_CURSOR_PART = 0.75
RED_CURSOR_MAX_WIDTH = 6  # px at 1080: a wider red run is the mouth (round 9f)
ZONE_COLUMN_PART = 0.07  # a coloured column needs this much of the height
MIN_ZONE_WIDTH = 12.0  # reference px; the cursor star's yellow glow is ~7
ZONE_GAP = 18.0  # reference px bridged inside one zone (the star covers it)
# Live 2K 2026-12-09: the end glows read as 15-37 px of green; no real green
# showed.  A real green is taken only from this wide.
MIN_GREEN_WIDTH = 45.0
# The best rod's yellow sits inside the blue.  A weaker rod's is a thin
# line of its own, apart from the blue (live 4K 2026-12-09: 舊釣竿 5-10 px,
# 經典竿 10-22 px; dropped before, so those laps went by with no press and
# the game took 2 s each, 63 times in 10 fish on 天空島).  Two yellow things
# are not zones: the flash at the left end after the cursor is thrown back
# (797-817, live 2K + 4K), and the star cursor's own glow right beside it.
# A thin yellow is taken unless it is either of those.
LONE_YELLOW_MIN_WIDTH = 24.0  # this wide, a lone yellow is always a zone
THIN_ZONE_WIDTH = 4.0  # reference px: the narrowest real line seen is 5
LEFT_FLASH = (790.0, 822.0)  # reference x of the left-end flash
# A yellow this narrow over the cursor's own columns is its glow (a real
# line beside the cursor stays: live 4K, 4-17 px lines 4-7 px from it).
GLOW_MAX_WIDTH = 8.0
GLOW_GAP = 3.0
# A FAIL throws orange sparks across the bar for ~0.3 s: thin slanted
# streaks a column of which is only a little yellow.  A real thin line
# fills its column (live 4K: real lines 0.4-0.8 of it, sparks 0.1-0.22).
THIN_FILL = 0.3
YELLOW_TRIM_CURSOR = 12.0  # px each side of the cursor where faint yellow columns stay
# Zones only inside the bar (a stray blue pixel run outside it, live 4K).
BAR_SPAN = (762.0, 1240.0)
# 維持命中區 (巴哈: some fish, no yellow that time, double damage): a green
# zone of two bright squares joined by a darker band (live 2K 天空島: squares
# 30-45 px at V 205-220, the band 45-55 px at V ~130).  Pressed and held in
# the square the cursor reaches first, let go once past it, before the
# other end ("中間也可").
GREEN_BRIGHT_V = 175.0
HOLD_END_MIN = 12.0  # reference px of a bright square
HOLD_GAP = 10.0  # the cursor cutting a square is bridged
# Live 2K round 5: the splash of a caught fish (blue-white streaks over the
# bar's place, the bar already gone) read as green 「squares」 119 and 86 px
# wide around a 16 px band, the right one 9 % filled: 4 holds pressed on
# nothing.  Real ones (live 2K/4K, 6 frames + fixtures): squares 41-54 px,
# 44-73 % of their columns green, the band 45-55 px, 51-60 % green.
HOLD_SQUARE_MAX = 70.0
HOLD_BAND_RANGE = (25.0, 90.0)
HOLD_FILL_MIN = 0.3


@dataclass(frozen=True)
class Zone:
    start: float  # reference x, inclusive
    end: float  # reference x, exclusive

    @property
    def width(self) -> float:
        return self.end - self.start

    @property
    def centre(self) -> float:
        return (self.start + self.end) / 2

    def holds(self, x: float, margin: float = 0.0) -> bool:
        return self.start + margin <= x < self.end - margin


@dataclass(frozen=True)
class Hold:
    """A green zone to press and hold: its two bright end squares."""

    left: Zone
    right: Zone

    @property
    def band(self) -> Zone:
        return Zone(self.left.end, self.right.start)


@dataclass(frozen=True)
class BarReading:
    cursor: float | None = None  # reference x of the star's middle
    blue: tuple[Zone, ...] = field(default_factory=tuple)
    yellow: tuple[Zone, ...] = field(default_factory=tuple)
    green: tuple[Zone, ...] = field(default_factory=tuple)
    holds: tuple[Hold, ...] = field(default_factory=tuple)
    # 白色方块 (反弹): the cursor turns back once on touching one.
    walls: tuple[Zone, ...] = field(default_factory=tuple)
    # 圓球 / 紫色記號 / 大嘴 (bar._hazards): never pressed on.
    hazards: tuple[Zone, ...] = field(default_factory=tuple)
    # 龍捲風 (bar._tornado): the pale swirl carried with the cursor.
    tornado: Zone | None = None
    # 大嘴 (pink teeth, a red count): also in hazards; planner may press it away.
    mouths: tuple[Zone, ...] = field(default_factory=tuple)
    # 金框 / 麻痺指针: the cursor was read red (it runs slower then).
    red: bool = False
    # 墨汁 (bar._ink): black blots the zones and the cursor run on under.
    ink: tuple[Zone, ...] = field(default_factory=tuple)
    # Bits of a yellow showing through the ink (bar._peeks), too little of
    # it to read as a zone.
    peeks: tuple[Zone, ...] = field(default_factory=tuple)
    # The rim above the bar lit red (芙拉薇亞's red phase, bar._red_rim).
    rim: bool = False
    # The frame line under the bar lit red (bar._red_low): it lights first
    # and all along; read for 芙拉薇亞 only (planner.RedPhase).
    rim_low: bool = False

    @property
    def valid(self) -> bool:
        """The bar is on screen: a cursor and something to hit."""
        return self.cursor is not None and bool(self.blue or self.yellow or self.holds)

    def line(self) -> str:
        if not self.valid:
            return "没有进度条"

        def zones(items) -> str:
            return ",".join(f"{z.start:.0f}-{z.end:.0f}" for z in items) or "-"

        line = f"游标 {self.cursor:.0f} 蓝 {zones(self.blue)} 黄 {zones(self.yellow)} 绿 {zones(self.green)}"
        if self.holds:
            line += " 按住 " + ",".join(f"{h.left.start:.0f}|{h.band.start:.0f}-{h.band.end:.0f}|{h.right.end:.0f}" for h in self.holds)
        if self.walls:
            line += " 白块 " + ",".join(f"{z.start:.0f}-{z.end:.0f}" for z in self.walls)
        if self.hazards:
            line += " 别按 " + ",".join(f"{z.start:.0f}-{z.end:.0f}" for z in self.hazards)
        if self.tornado is not None:
            line += f" 龙卷风 {self.tornado.start:.0f}-{self.tornado.end:.0f}"
        if self.mouths:
            line += " 大嘴 " + ",".join(f"{z.start:.0f}-{z.end:.0f}" for z in self.mouths)
        if self.ink:
            line += " 墨 " + ",".join(f"{z.start:.0f}-{z.end:.0f}" for z in self.ink)
        return line


def crop(frame: np.ndarray, roi) -> tuple[np.ndarray, float, float]:
    """The part of ``frame`` a reference ROI covers, with frame px per reference px."""
    height, width = frame.shape[:2]
    sx, sy = width / REFERENCE_WIDTH, height / REFERENCE_HEIGHT
    x, y, w, h = roi
    left, top = int(round(x * sx)), int(round(y * sy))
    right = min(width, int(round((x + w) * sx)))
    bottom = min(height, int(round((y + h) * sy)))
    return frame[max(0, top) : bottom, max(0, left) : right], sx, sy


def _runs(columns: np.ndarray, x0: float, scale: float, min_width: float, gap: float) -> list[Zone]:
    """Runs of True columns as reference zones; gaps up to ``gap`` are bridged."""
    out: list[Zone] = []
    gap_cols = max(0, int(round(gap * scale)))
    start = -1
    last = -1
    for i, on in enumerate(columns):
        if not on:
            continue
        if start < 0:
            start = i
        elif i - last - 1 > gap_cols:
            out.append(Zone(x0 + start / scale, x0 + (last + 1) / scale))
            start = i
        last = i
    if start >= 0:
        out.append(Zone(x0 + start / scale, x0 + (last + 1) / scale))
    return [z for z in out if z.width >= min_width]


def subtract(zones, cut, min_width: float = MIN_ZONE_WIDTH) -> tuple[Zone, ...]:
    """``zones`` without the parts ``cut`` covers (blue/yellow minus green)."""
    cuts = sorted(cut, key=lambda z: z.start)
    out: list[Zone] = []
    for zone in zones:
        pieces = [zone]
        for c in cuts:
            nxt = []
            for p in pieces:
                if c.end <= p.start or c.start >= p.end:
                    nxt.append(p)
                    continue
                if c.start > p.start:
                    nxt.append(Zone(p.start, c.start))
                if c.end < p.end:
                    nxt.append(Zone(c.end, p.end))
            pieces = nxt
        out.extend(p for p in pieces if p.width >= min_width)
    return tuple(out)


def _beside(zone: Zone, others, gap: float = ZONE_GAP) -> bool:
    return any(o.start - gap <= zone.end and zone.start <= o.end + gap for o in others)


def _real_yellow(zone: Zone, blue, cursor: float | None, upright: bool) -> bool:
    """A yellow run is a zone: wide, beside a blue, or a thin upright line
    that is neither the left-end flash, the cursor's glow nor a spark."""
    if zone.width >= LONE_YELLOW_MIN_WIDTH:
        return True
    if LEFT_FLASH[0] <= zone.start and zone.end <= LEFT_FLASH[1]:
        return False
    if _beside(zone, blue):
        return True
    if not upright:
        return False
    if zone.width < GLOW_MAX_WIDTH and cursor is not None and zone.start - GLOW_GAP <= cursor <= zone.end + GLOW_GAP:
        return False
    return True


def _between_greens(zone: Zone, greens, gap: float = 8.0) -> bool:
    left = any(abs(g.end - zone.start) <= gap for g in greens)
    right = any(abs(zone.end - g.start) <= gap for g in greens)
    return left and right


def _inside_bar(zones) -> tuple[Zone, ...]:
    return tuple(z for z in zones if z.end > BAR_SPAN[0] and z.start < BAR_SPAN[1])


def read_bar(frame: np.ndarray | None, roi=BAR_ROI, colours: BarColours = DEFAULT_COLOURS) -> BarReading:
    if frame is None or getattr(frame, "size", 0) == 0:
        return BarReading()
    part, sx, _sy = crop(frame, roi)
    if part.size == 0 or part.ndim != 3:
        return BarReading()
    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    height = hsv.shape[0]
    cursor_mask = colours.cursor.mask(hsv)
    yellow_mask = colours.yellow.mask(hsv) & ~cursor_mask
    rim = yellow_mask.sum(axis=1) >= (BAR_SPAN[1] - BAR_SPAN[0]) * sx * RIM_ROW_PART
    yellow_mask[rim] = False
    green_mask = colours.green.mask(hsv) & ~cursor_mask & ~yellow_mask
    blue_mask = colours.blue.mask(hsv) & ~cursor_mask & ~yellow_mask & ~green_mask

    cursor_hits = cursor_mask.sum(axis=0)
    need = max(1, int(np.ceil(height * CURSOR_COLUMN_PART)))
    cursor_cols = np.nonzero(cursor_hits >= need)[0]
    cursor = None
    if cursor_cols.size:
        runs = np.split(cursor_cols, np.nonzero(np.diff(cursor_cols) > 1)[0] + 1)
        # White past the bar's ends is scenery, not the star: 天空島 by day
        # from a small boat is white cloud or white float right of the bar
        # (x 1250-1275, live 2K 2026-12-30), the widest white run of all, so
        # the star was passed over and 322 of 365 looks read no bar.
        runs = [r for r in runs if BAR_SPAN[0] <= roi[0] + (float(r.mean()) + 0.5) / sx <= BAR_SPAN[1]]
        if len(runs) > 1:
            # 分身指针: three paler copies (live 2K 天空島: the real star's
            # white has saturation 10-19, the copies 48-51).  Only the
            # pure white ones; none = the real one is hidden, no cursor.
            sat = hsv[..., 1]
            runs = [r for r in runs if float(sat[:, r][cursor_mask[:, r]].mean()) <= CURSOR_MAX_SAT]
        if runs:
            # The widest run of white columns: a lone pale column where two
            # colours meet in a scaled frame is not the star.
            cursor_cols = max(runs, key=len)
        else:
            cursor_cols = cursor_cols[:0]
    red = False
    if not cursor_cols.size:
        cursor_hits, cursor_cols = _red_cursor(colours.red_cursor.mask(hsv), height)
        red = bool(cursor_cols.size)
    if cursor_cols.size:
        weights = cursor_hits[cursor_cols].astype(np.float64)
        cursor = roi[0] + float((cursor_cols * weights).sum() / weights.sum() + 0.5) / sx
        if not BAR_SPAN[0] <= cursor <= BAR_SPAN[1]:
            cursor = None  # past the bar's ends: the frame, not the cursor (round 9f: 1250)
    if cursor is None and not cursor_cols.size:
        # The red cursor next to another red run (the mouth's glow, its
        # counter, the lightning): no cursor above, and its own purple glow
        # then reads as a narrow 别按 that runs along with it (4K long1:
        # 天空 315 frames of 25 fish, 亞特 61 of 5, in the pass of 27 of 53
        # FAIL losses on 天空).  A narrow mark with the red star's tip
        # standing over it, above the bar, is the cursor (274 frames:
        # median 0.7 px off, worst 9.7).  The tip alone over the whole bar
        # is not enough (false tips on the mouth and the lightning).
        for mark in _hazards(hsv, None, roi[0], sx, green_mask):
            if RED_TIP_MARK[0] <= mark.width <= RED_TIP_MARK[1]:
                tip = _red_tip(frame, mark)
                if tip is not None and BAR_SPAN[0] <= tip <= BAR_SPAN[1]:
                    cursor, red = tip, True
                    break
    tornado = _tornado(hsv, roi[0], sx)
    if cursor is None and not cursor_cols.size and RED_LOOSE and (tornado is not None or _red_rim(frame)):
        loose = _loose_red(hsv, roi[0], sx, green_mask, tornado)
        if loose is not None:
            cursor, red = loose, True
    from_tornado = False
    if tornado is not None and cursor is not None and max(tornado.start - cursor, cursor - tornado.end) >= TORNADO_AWAY:
        # The swirl grows on the cursor, so one read on a 大嘴 elsewhere is
        # its edge or counter (4K s77 f67 15.6 s: 1006 for 0.2 s, the cursor
        # in the swirl 850-930, MISS; 55 fights: 53 such looks in 24).
        teeth: list[Zone] = []
        _hazards(hsv, None, roi[0], sx, green_mask, teeth)
        if any(m.start - RED_LOOSE_MOUTH <= cursor <= m.end + RED_LOOSE_MOUTH for m in teeth):
            cursor = None
    if tornado is not None and cursor is None:
        # The swirl grows on the red cursor (a timed red phase, 4K long1
        # 芙拉薇亞: 67 of 67 swirls, centre on the cursor ±5 px).  Its red
        # star tip above the bar stays visible; the white line in the
        # swirl's middle was read 5-15 px off on 27 % of 5,232 frames (the
        # edge of the swirl's lit block), so the tip first.  Where neither
        # shows, the swirl's middle (live 4K round 10: read as no cursor,
        # the guess from the left end pressed 120 px off).
        tip = _red_tip(frame, tornado) if TORNADO_TIP else None
        if tip is not None and tornado.start - TORNADO_TIP_ROOM <= tip <= tornado.end + TORNADO_TIP_ROOM:
            cursor = tip
        else:
            cursor = _tornado_line(cursor_mask, tornado, roi[0], sx)
        from_tornado = True
        red = True

    zone_need = max(2, int(np.ceil(height * ZONE_COLUMN_PART)))

    def zones(mask, min_width=MIN_ZONE_WIDTH) -> list[Zone]:
        return list(_inside_bar(_runs(mask.sum(axis=0) >= zone_need, roi[0], sx, min_width, ZONE_GAP)))

    green = tuple(z for z in zones(green_mask) if z.width >= MIN_GREEN_WIDTH)
    holds = _holds(green, green_mask, hsv[..., 2], roi[0], sx, zone_need, band_mask=green_mask | blue_mask)
    green = _with_holds(green, holds)
    blue = subtract(zones(blue_mask, THIN_ZONE_WIDTH), green, THIN_ZONE_WIDTH)
    # A blue between two green squares belongs to a 維持命中區: live 4K
    # 8fc9615 天空島, two taps on it were both MISS.
    squares = zones(green_mask, HOLD_END_MIN)
    blue = tuple(b for b in blue if not _between_greens(b, squares))
    shells = [
        Zone(z.start - SHELL_ROOM, z.end + SHELL_ROOM)
        for z in _runs(SHELL_PURPLE.mask(hsv).sum(axis=0) >= zone_need, roi[0], sx, SHELL_MIN_WIDTH, 4.0)
    ]
    blue = subtract(blue, shells, THIN_ZONE_WIDTH)
    mouths: list[Zone] = []
    hazards = _hazards(hsv, cursor, roi[0], sx, green_mask, mouths)
    if tornado is not None:
        # Its pale cyan read as a blue around the cursor (pressed: MISS, live
        # 4K rounds 10-11), its fringe over the red rim as pink / purple.
        swirl = (Zone(tornado.start - TORNADO_PAD, tornado.end + TORNADO_PAD),)
        blue = subtract(blue, swirl, THIN_ZONE_WIDTH)
        hazards = subtract(hazards, swirl, HAZARD_MIN)
    blue = subtract(blue, hazards, THIN_ZONE_WIDTH)
    blue = without_glow(blue, cursor)
    yellow_fill = yellow_mask.sum(axis=0) / float(height)

    def upright(zone: Zone) -> bool:
        a = max(0, int((zone.start - roi[0]) * sx))
        b = max(a + 1, int(np.ceil((zone.end - roi[0]) * sx)))
        return float(np.median(yellow_fill[a:b])) >= THIN_FILL

    def solid(zone: Zone) -> Zone | None:
        # A FAIL's orange sparks next to a yellow are bridged into it (live
        # 2K round 9c n42: 884-915 read 866-915 with the cursor far away,
        # pressed early, MISS): faint end columns (sparks 0.07-0.11 of the
        # height, a real line 0.6-0.8) are cut off, except by the cursor,
        # whose own columns and glow make a covered line look faint there
        # (planner.YellowMemory takes the reading from away then).
        # The gold frame's right end joins a yellow by it (round 9d:
        # 1192-1226 read 1192-1256); nothing past the bar's end is a zone.
        a = int(round((max(zone.start, BAR_SPAN[0]) - roi[0]) * sx))
        b = int(round((min(zone.end, BAR_SPAN[1]) - roi[0]) * sx))
        near = None if cursor is None else ((cursor - YELLOW_TRIM_CURSOR - roi[0]) * sx, (cursor + YELLOW_TRIM_CURSOR - roi[0]) * sx)
        def faint(i: int) -> bool:
            return yellow_fill[i] < THIN_FILL and not (near and near[0] <= i <= near[1])
        while a < b and faint(a):
            a += 1
        while b > a and faint(b - 1):
            b -= 1
        if b - a < THIN_ZONE_WIDTH * sx:
            return zone if near and near[0] <= (a + b) / 2 <= near[1] else None
        return Zone(roi[0] + a / sx, roi[0] + b / sx)

    yellow = tuple(
        z
        for z in (solid(z) for z in subtract(zones(yellow_mask, THIN_ZONE_WIDTH), tuple(green) + hazards, THIN_ZONE_WIDTH))
        if z is not None and _inside_bar((z,)) and _real_yellow(z, blue, cursor, upright(z))
    )
    blue = _deep_blues(blue, yellow, hsv, colours, roi[0], sx, tornado)
    ink = _ink(part, roi[0], sx)
    walls = _walls(hsv, cursor, roi[0], sx)
    if tornado is not None:
        walls = tuple(w for w in walls if not tornado.start <= w.centre <= tornado.end)
        if from_tornado and not (blue or yellow or holds):
            cursor = None  # nothing else of a bar: no cursor from a pale blob alone
    return BarReading(
        cursor=cursor, blue=blue, yellow=yellow, green=green, holds=holds, walls=walls, hazards=hazards, tornado=tornado,
        mouths=tuple(m for m in mouths if any(h.start < m.end and m.start < h.end for h in hazards)),
        red=red and cursor is not None, ink=ink, peeks=_peeks(yellow_mask, ink, roi[0], sx), rim=_red_rim(frame), rim_low=_red_low(frame),
    )


# 墨汁 (4K long1 天空 芙拉薇亞 6100 cm, 128 blots on 26 fish measured): black
# blots over the bar, max channel 0-12 (the empty bar 50-110, zones
# brighter); ~105 px wide (80-174, two touching up to 270), in waves of 1-3
# at fight t 2.70 s and every 4.53 s after, each 2.7-3.1 s, not moving.
# The zones and the cursor run on under them (planner.InkMemory); the
# blots are not solid, bits of what is under show through their gaps.
INK_DARK = 12  # max channel
INK_ROWS_PART = 0.22  # of the bar's rows dark in a column (10 of 46)
INK_GAP = 12.0  # px of gap inside one blot
INK_MIN_WIDTH = 20.0


def _ink(part: np.ndarray, x0: float, sx: float) -> tuple[Zone, ...]:
    dark = part[..., :3].max(axis=2) <= INK_DARK
    columns = dark.sum(axis=0) >= max(2, int(np.ceil(part.shape[0] * INK_ROWS_PART)))
    return tuple(_inside_bar(_runs(columns, x0, sx, INK_MIN_WIDTH, INK_GAP)))


PEEK_PIXELS = 12  # yellow ones (1080p) in one bit, at least
PEEK_COLUMN = 2  # of them in a column
PEEK_GAP = 4.0  # px between two bits
PEEK_WIDTH_MAX = 36.0  # a yellow is 26-33 px wide


def _peeks(yellow_mask: np.ndarray, ink, x0: float, sx: float) -> tuple[Zone, ...]:
    """The bits of yellow between the blots.  4K s58-s70, 34 芙拉薇亞 fights:
    the middle of such a bit lay in the yellow read whole in the same lap 52
    of 60 times, else 1-4 px beside it; 26 of 53 laps without a key showed one."""
    out = []
    for blot in ink:
        a, b = max(0, int((blot.start - x0) * sx)), int(np.ceil((blot.end - x0) * sx))
        count = yellow_mask[:, a:b].sum(axis=0)
        columns = np.nonzero(count >= max(1, PEEK_COLUMN * sx))[0]
        if not columns.size:
            continue
        for run in np.split(columns, np.nonzero(np.diff(columns) > PEEK_GAP * sx)[0] + 1):
            zone = Zone(x0 + (a + run[0]) / sx, x0 + (a + run[-1] + 1) / sx)
            if count[run].sum() >= PEEK_PIXELS * sx * sx and zone.width <= PEEK_WIDTH_MAX:
                out.append(zone)
    return _inside_bar(out)


# A real blue zone is deep blue: 75-98 % of its blue pixels have S >= 130
# (the hatch included).  Pale cyan read as blue is not a zone: the swirl's
# fringe beside a 龍捲風 (round 11 n120 966-1012: 6 %, pressed, MISS; n124,
# n125 slivers 0-35 %), the ball's glass and a shell's top at their edges,
# a catch's splash.  On 4,921 raw frames of rounds 8-10 every blue under 60 %
# was one of those.  A sliver against a yellow (its glow or the blue's rim
# round it, 50-60 %) stays as it was: the yellow's rules look at it.
BLUE_DEEP_S = 130
BLUE_DEEP_PART = 0.6
BLUE_YELLOW_TOUCH = 4.0  # px
# Right beside a swirl its fringe is deeper (round 11 n124: 1180-1192, 75 %,
# 6 px off it): a narrow blue there needs more, and no yellow excuses it.
BLUE_SWIRL_NEAR = 15.0  # px from the swirl's edge
BLUE_SWIRL_NARROW = 25.0  # px
BLUE_SWIRL_DEEP_PART = 0.85


def _deep_blues(blue, yellow, hsv: np.ndarray, colours: BarColours, x0: float, sx: float, tornado: Zone | None = None) -> tuple[Zone, ...]:
    mask = colours.blue.mask(hsv)
    sat = hsv[..., 1]
    out = []
    for z in blue:
        i = max(0, int((z.start - x0) * sx))
        j = min(hsv.shape[1], max(i + 1, int(np.ceil((z.end - x0) * sx))))
        picked = mask[:, i:j]
        deep = float((sat[:, i:j][picked] >= BLUE_DEEP_S).mean()) if picked.any() else 0.0
        swirl = (
            tornado is not None
            and z.width < BLUE_SWIRL_NARROW
            and tornado.start - BLUE_SWIRL_NEAR <= z.end
            and z.start <= tornado.end + BLUE_SWIRL_NEAR
        )
        if swirl:
            if deep >= BLUE_SWIRL_DEEP_PART:
                out.append(z)
            continue
        against = any(y.start - BLUE_YELLOW_TOUCH <= z.end and z.start <= y.end + BLUE_YELLOW_TOUCH for y in yellow)
        if deep >= BLUE_DEEP_PART or against:
            out.append(z)
    return tuple(out)


# 龍捲風 (天空島 6100 cm fish, live 4K rounds 10-11, 81 frames): a pale cyan
# swirl 46-95 px wide that moves with the cursor, whose white line stays in
# its middle (±5 px).  In the bar's rows 30-100 % of each of its columns is
# pale (S < 100, V >= 200); a real blue there is S ~180 (0 % pale).  The
# mouth's teeth are pale too but pink (17-29 % of its pixels, the swirl at
# most 8 %), the ball's glass has its olive leaves inside (10 %, a swirl
# 0.1 % at most) and a purple rim.  A catch's splash lights the whole bar
# (median V >= 200).  Checked on 4,921 raw frames of rounds 8-10: apart from
# real swirls only frames with no bar on screen.
TORNADO_PALE = HsvRange((0, 360), (0, 99), (200, 255))
TORNADO_COLUMN_PART = 0.3
TORNADO_WIDTH = (40.0, 130.0)
TORNADO_GAP = 6.0
TORNADO_PINK_MAX = 0.1
TORNADO_PURPLE_MAX = 0.15
TORNADO_OLIVE_MAX = 0.02
TORNADO_BAR_V = 200  # the bar's median brightness at most (no splash)
TORNADO_TIP = True  # the red star tip over the swirl as the cursor
TORNADO_TIP_ROOM = 4.0  # px past the swirl's ends the tip may be
TORNADO_MIDDLE = 0.4  # of the swirl's width from its centre a red cursor may be (+ TORNADO_TIP_ROOM)
TORNADO_PAD = 6.0  # px of its fringe cut from the blue beside it
TORNADO_LINE_PART = 0.5  # of the height a white line column needs
TORNADO_LINE_MAX = 6.0  # px: wider white is not the line
TORNADO_LINE_ROOM = 0.25  # of its width the line may be off its middle


def _tornado(hsv: np.ndarray, x0: float, sx: float) -> Zone | None:
    a = max(0, int(round((BAR_SPAN[0] - x0) * sx)))
    b = min(hsv.shape[1], int(round((BAR_SPAN[1] - x0) * sx)))
    if b <= a or float(np.median(hsv[:, a:b, 2])) >= TORNADO_BAR_V:
        return None
    pale = TORNADO_PALE.mask(hsv).mean(axis=0) >= TORNADO_COLUMN_PART
    purple = HAZARD_PURPLE.mask(hsv)
    pink = HAZARD_PINK.mask(hsv)
    olive = HAZARD_OLIVE.mask(hsv)
    found = []
    for z in _runs(pale, x0, sx, TORNADO_WIDTH[0], TORNADO_GAP):
        if z.width > TORNADO_WIDTH[1] or not (BAR_SPAN[0] <= z.centre <= BAR_SPAN[1]):
            continue
        i = max(0, int((z.start - x0) * sx))
        j = max(i + 1, int(np.ceil((z.end - x0) * sx)))
        if float(pink[:, i:j].mean()) > TORNADO_PINK_MAX or float(olive[:, i:j].mean()) > TORNADO_OLIVE_MAX:
            continue
        if float((purple[:, i:j].sum(axis=0) >= HAZARD_ROWS).mean()) > TORNADO_PURPLE_MAX:
            continue
        found.append(z)
    return max(found, key=lambda z: z.width) if found else None


def _tornado_line(cursor_mask: np.ndarray, tornado: Zone, x0: float, sx: float) -> float:
    i = max(0, int((tornado.start - x0) * sx))
    j = min(cursor_mask.shape[1], int(np.ceil((tornado.end - x0) * sx)))
    hits = cursor_mask[:, i:j].sum(axis=0)
    cols = np.nonzero(hits >= cursor_mask.shape[0] * TORNADO_LINE_PART)[0]
    if cols.size:
        runs = [r for r in np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1) if len(r) <= TORNADO_LINE_MAX * sx]
        runs = [r for r in runs if abs(x0 + (i + r.mean() + 0.5) / sx - tornado.centre) <= tornado.width * TORNADO_LINE_ROOM]
        if runs:
            r = max(runs, key=lambda r: hits[r].sum())
            weights = hits[r].astype(np.float64)
            return x0 + (i + float((r * weights).sum() / weights.sum()) + 0.5) / sx
    return tornado.centre


def without_glow(blue, cursor: float | None) -> tuple[Zone, ...]:
    """The star's blue glow (~10 px each side) reads as blue next to a
    sliver (live 2K round 9b n236: a 6 px blue read 1139-1156 with the
    cursor at 1142; n131: a grey band's rim beside the cursor read as a
    19 px blue; both pressed for nothing).  A narrow blue at the cursor
    keeps only what lies outside the glow."""
    if cursor is None:
        return tuple(blue)
    glow = Zone(cursor - CURSOR_GLOW, cursor + CURSOR_GLOW)
    out: list[Zone] = []
    for z in blue:
        if z.width <= GLOW_BLUE_MAX and z.start < glow.end and glow.start < z.end:
            out.extend(subtract((z,), (glow,), THIN_ZONE_WIDTH))
        else:
            out.append(z)
    return tuple(out)


# Things a fish puts on the bar (live 2K 亞特蘭蒂斯 round 8, raw frames):
# 圓球 (a bubble with a 5→1 count, purple rim, olive leaves): a press on it
# does nothing (no damage, the ball pops); 紫色的東西 (a three-petal mark on
# a blue): a press on it took 3 s off the countdown; 大嘴 (pink teeth over a
# zone, a red count): bites 2 s at 0.  None is blue or yellow, and a press
# is not aimed at one.  Measured: purple runs (H 250-320) on all three and
# the shells, pink 20-65 px (H 330-20, S 25-170, V >= 170) on the mouth;
# the ball's leaves (olive) only next to its purple rim.  None on 82
# green-hold or 33 white-block frames.
HAZARD_PURPLE = HsvRange((250, 320), (50, 255), (80, 255))
HAZARD_PINK = HsvRange((330, 20), (25, 170), (170, 255))
HAZARD_OLIVE = HsvRange((60, 150), (60, 255), (40, 169))
HAZARD_ROWS = 4  # rows a column needs
HAZARD_MIN = 3.0  # px of a purple run
HAZARD_PINK_MIN = 12.0  # px of a pink run (the pink cursor is ~5)
HAZARD_JOIN = 8.0  # px bridged inside one thing
HAZARD_PAD = 4.0  # px kept from one
CURSOR_GLOW = 10.0  # px each side of the cursor its blue glow reaches
GLOW_BLUE_MAX = 30.0  # px: a blue this narrow at the cursor may be mostly glow
HAZARD_CURSOR_ROOM = 13.0  # px each side of the cursor left out (its glow)
HAZARD_RIM_TOP = 3.0 / 45.0  # top rows of the bar not counted (the rim)
HAZARD_RIM_PINK_TOP = 8.0 / 45.0  # for pink: the lit rim reaches further down
# Pink in the last rows (y 967-971) alone is what is under the bar: a pale
# pink float read as 别按 966-1001 over a yellow there, and with the red rim
# lit on it as 别按 over most of the bar (芙拉薇亞, live 2K 天空島 by day
# 2026-12-30).  A column of it counts only beside pink higher up.
HAZARD_PINK_BOTTOM = 5.0 / 45.0
# The same float shows round the bar's rounded ends (750-775, 1222-1263) and
# hid a mouth beside it by joining it.
HAZARD_PINK_SPAN = (776.0, 1226.0)
# 大嘴 (live 4K 天空島 round 10 raw/mouth, 简中): the teeth read pink on
# both sides of its red / gold count (e.g. 960-980 and 1010-1030, the
# count's columns 993-1005 barely), ~70 px in all, with the cursor's glow
# left out of it when it passes.  The purple mark and the ball have no pink.
MOUTH_PIECE = 4.0  # px of a pink run that counts towards a mouth
MOUTH_GAP = 36.0  # px between the teeth pieces (the count, the cursor's glow)
MOUTH_WIDTH = (40.0, 95.0)  # px from the first tooth to the last
MOUTH_PINK = 24.0  # px of pink inside it at least


def _join_across(runs: list[Zone], cursor: float | None) -> list[Zone]:
    """Runs sorted and joined when HAZARD_JOIN apart, or on both sides of
    the cursor (its glow left out of one thing)."""
    if not runs:
        return []
    runs = sorted(runs, key=lambda z: z.start)
    merged = [runs[0]]
    for z in runs[1:]:
        last = merged[-1]
        across = cursor is not None and last.end < cursor < z.start and z.start - last.end <= 2 * HAZARD_CURSOR_ROOM + HAZARD_JOIN
        if z.start <= last.end + HAZARD_JOIN or across:
            merged[-1] = Zone(last.start, max(last.end, z.end))
        else:
            merged.append(z)
    return merged


def _mouths(pink_cols: np.ndarray, x0: float, sx: float) -> list[Zone]:
    """大嘴 from the bar's pink columns: teeth pieces up to MOUTH_GAP apart,
    MOUTH_WIDTH across with MOUTH_PINK of pink."""
    pieces = _runs(pink_cols, x0, sx, MOUTH_PIECE, 1.0)
    out = []
    group: list[Zone] = []
    for z in pieces + [None]:
        if z is not None and group and z.start - group[-1].end <= MOUTH_GAP:
            group.append(z)
            continue
        if group:
            whole = Zone(group[0].start, group[-1].end)
            pink = sum(p.width for p in group)
            if MOUTH_WIDTH[0] <= whole.width <= MOUTH_WIDTH[1] and pink >= MOUTH_PINK:
                out.append(whole)
        group = [z] if z is not None else []
    return out


def _hazards(
    hsv: np.ndarray, cursor: float | None, x0: float, sx: float, green_mask: np.ndarray | None = None, mouths: list | None = None
) -> tuple[Zone, ...]:
    # The cursor's own glow is purple / pink (the red cursor of the gold
    # frame: purple 12 px each side, pink 5 px; skills/red_cursor_*), so
    # its columns never count.  A thing under the cursor shows again once
    # it moves on.
    hide = np.zeros(hsv.shape[1], bool)
    if cursor is not None:
        a = max(0, int((cursor - HAZARD_CURSOR_ROOM - x0) * sx))
        b = min(hsv.shape[1], int(np.ceil((cursor + HAZARD_CURSOR_ROOM - x0) * sx)) + 1)
        hide[a:b] = True

    # The rim: its red against the blue water above blends purple (rows
    # 922-927) and lit up reads pink (rows 931-934; live 4K 天空島 round
    # 10: 30 of 600 frames, a blue zone cut in half, or one 别按 over the
    # whole bar).  A thing on the bar reaches further in.
    height = hsv.shape[0]

    def cols(rng: HsvRange, top_part: float = HAZARD_RIM_TOP) -> np.ndarray:
        # (the ball's purple rim lies in the bottom rows: those all count)
        top = max(1, int(round(height * top_part)))
        inner = hsv[top:] if height > top + HAZARD_ROWS else hsv
        return (rng.mask(inner).sum(axis=0) >= HAZARD_ROWS) & ~hide

    purple = _runs(cols(HAZARD_PURPLE), x0, sx, HAZARD_MIN, HAZARD_JOIN)
    pink_cols = cols(HAZARD_PINK, HAZARD_RIM_PINK_TOP)
    top, end = int(round(height * HAZARD_RIM_PINK_TOP)), height - int(round(height * HAZARD_PINK_BOTTOM))
    higher = HAZARD_PINK.mask(hsv[top:end]).any(axis=0)
    near = 2 * int(round(HAZARD_JOIN * sx)) + 1
    pink_cols &= np.convolve(higher, np.ones(near), "same") > 0
    pink_cols[: max(0, int(round((HAZARD_PINK_SPAN[0] - x0) * sx)))] = False
    pink_cols[max(0, int(round((HAZARD_PINK_SPAN[1] - x0) * sx))) :] = False
    pink = _runs(pink_cols, x0, sx, HAZARD_PINK_MIN, HAZARD_JOIN)
    teeth = _mouths(pink_cols, x0, sx)
    if mouths is not None:
        mouths.extend(teeth)
    found = purple + pink + teeth  # the count between the teeth is part of it
    if purple:
        # The ball's leaves, only right beside its rim.
        # The dark edge of a green square is olive too (purple mark
        # between two green squares, round 8 f7), so not where green is.
        olive = cols(HAZARD_OLIVE)
        if green_mask is not None:
            olive &= green_mask.sum(axis=0) < HAZARD_ROWS
        for z in _runs(olive, x0, sx, HAZARD_MIN, 3.0):
            if any(p.start - HAZARD_JOIN <= z.end and z.start <= p.end + HAZARD_JOIN for p in purple):
                found.append(z)
    # One thing on both sides of the cursor is one thing.
    return tuple(Zone(z.start - HAZARD_PAD, z.end + HAZARD_PAD) for z in _join_across(found, cursor))


# 反弹的白色方块 (live 2K 深淵 rounds 6-7): a pale block ~10 px wide over the
# zones' height (not the bar's: the star cursor reaches the bottom rows), on
# blue HSV ~207/33/253, alone S 2-5 V ~215, on yellow S ~32.  The cursor
# turns back once on touching it, then it fades in 0.1-0.2 s.  Measured on
# round 7 raw frames (from jpg 85): blocks 7-16 px, 34-40 of 45 rows, S
# median 2-44; the star 4 px, 45 rows, S <= 13; the blue's shine lines and
# a yellow's glow S >= 51.
WALL_SAT_MAX = 48
WALL_V_MIN = 200
WALL_ROWS_PART = 0.7
WALL_WIDTH = (6.0, 18.0)
WALL_BOTTOM_ROWS = 3  # a block never reaches the bar's last rows
WALL_CURSOR_ROOM = 4.0  # px off the star


def _walls(hsv: np.ndarray, cursor: float | None, x0: float, sx: float) -> tuple[Zone, ...]:
    height = hsv.shape[0]
    white = (hsv[..., 1] <= WALL_SAT_MAX) & (hsv[..., 2] >= WALL_V_MIN)
    tall = white.sum(axis=0) >= height * WALL_ROWS_PART
    low = white[height - WALL_BOTTOM_ROWS :].any(axis=0)
    out = []
    for zone in _runs(tall & ~low, x0, sx, WALL_WIDTH[0], 0.0):
        if zone.width > WALL_WIDTH[1]:
            continue
        if cursor is not None and zone.start - WALL_CURSOR_ROOM <= cursor <= zone.end + WALL_CURSOR_ROOM:
            continue
        out.append(zone)
    return tuple(out)


RED_TIP_MARK = (8.0, 30.0)  # px wide a 别按 the red cursor's glow makes
RED_TIP_ROWS = (908, 24)  # reference y and height of the star's top tip, above the bar
RED_TIP_HALF = 22.0  # px each side of the mark's middle looked at
RED_TIP_MIN = 25  # red pixels (at 1080)
RED_TIP_COLUMN = 8  # in one column (at 1080)


def _red_tip(frame: np.ndarray, mark: Zone) -> float | None:
    """The x of the red cursor's top star over ``mark`` (None: not there)."""
    left = mark.centre - RED_TIP_HALF
    part, sx, sy = crop(frame, (left, RED_TIP_ROWS[0], 2 * RED_TIP_HALF + 1, RED_TIP_ROWS[1]))
    if part.size == 0 or part.ndim != 3:
        return None
    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    h, sat, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red = ((h < 9) | (h > 171)) & (sat > 110) & (v > 150)
    cols = red.sum(axis=0)
    if red.sum() < RED_TIP_MIN * sx * sy or cols.max() < RED_TIP_COLUMN * sy:
        return None
    x = float((np.arange(cols.size) * cols).sum() / cols.sum() + 0.5)
    return round(left * sx) / sx + x / sx


# The red phase (4K long1 芙拉薇亞, 569 frames with a red cursor plainly
# there read as none): its core is pink-white (S < 50, ~21 of 45 rows), so
# too few rows pass red_cursor; or the mouth beside it adds more red runs.
# Counted on the bar's inside rows only (the red rim lights y 967-971 at
# the phase's start), red or pale over RED_LOOSE_PART of them with some
# real red, 1-8 px wide, never on a mouth.  36 hand-read frames: mouth 10/10,
# pink core 5/12 (the rest under ink), none of 10 negatives moved.
RED_LOOSE = True
RED_LOOSE_ROWS = 40.0 / 45.0  # of BAR_ROI's rows from the top (y 927-966)
RED_LOOSE_PART = 0.75
RED_LOOSE_RED = 0.15  # of those rows truly red
RED_LOOSE_WIDTH = 8.0
TORNADO_AWAY = 10.0  # px outside the swirl a cursor read on a mouth is not believed
RED_LOOSE_MOUTH = 3.0  # px kept from a mouth
RED_LOOSE_PALE = HsvRange((0, 360), (0, 49), (200, 255))
# Only in the red phase: the band over the bar (y 916-924) lit red along
# it (phase 10-59 % of its pixels with ink over part, else 1-2 %; the
# gold frame 1-2 %).  4K replay of df1639a87: 亞特 羅澤亞 / 艾里斯's 海草泡泡
# 球 count digit (white, red outline) read as the cursor 36 times of 37.
RED_RIM_ROWS = (916, 9)
RED_RIM_PART = 0.06
RED_RIM_COLOUR = HsvRange((330, 20), (100, 255), (150, 255))
# The frame line under the bar lights first and all along (4K s58-s64, 13
# 芙拉薇亞 fights, 4,900 frames: on at 4.14-4.42 / 12.17-12.44 / 20.23-20.34 s
# in every fight); the band above only 0.2-0.9 s later or never: it missed
# 2,588 of 2,848 red frames, so the speed was the white one's (s64 f30: two
# MISS, ~5 s, the fish got away 193 cm short).  On other fish 3 of 120
# frames read it lit: it counts only once 芙拉薇亞 is known (RedPhase.armed).
RED_LOW_ROWS = (968, 6)
RED_LOW_SPAN = (750.0, 500.0)  # x, width: clear of the dial and the ends
RED_LOW_OVER = 25  # red over the larger of green and blue
RED_LOW_PART = 0.3
# A red cursor with pink this close on both sides (beyond its own glow) is
# inside a mouth its reading missed (replay: 8 of 9 wrong 芙拉薇亞 reads on
# the mouth; a real cursor beside a mouth has it on one side only).
RED_LOOSE_SIDE = (6.0, 15.0)  # px each side looked at
RED_LOOSE_SIDE_PINK = 4  # columns of pink there that reject it


def _red_rim(frame: np.ndarray) -> bool:
    part, _sx, _sy = crop(frame, (BAR_SPAN[0], RED_RIM_ROWS[0], BAR_SPAN[1] - BAR_SPAN[0], RED_RIM_ROWS[1]))
    if part.size == 0 or part.ndim != 3:
        return False
    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    return float(RED_RIM_COLOUR.mask(hsv).mean()) >= RED_RIM_PART


def _red_low(frame: np.ndarray) -> bool:
    low, _sx, _sy = crop(frame, (RED_LOW_SPAN[0], RED_LOW_ROWS[0], RED_LOW_SPAN[1], RED_LOW_ROWS[1]))
    if low.size == 0 or low.ndim != 3:
        return False
    bgr = low[..., :3].astype(np.int16)
    return float((bgr[..., 2] - np.maximum(bgr[..., 0], bgr[..., 1]) > RED_LOW_OVER).mean()) >= RED_LOW_PART


def _loose_red(hsv: np.ndarray, x0: float, sx: float, green_mask: np.ndarray, tornado: Zone | None) -> float | None:
    rows = max(1, int(round(hsv.shape[0] * RED_LOOSE_ROWS)))
    inner = hsv[:rows]
    red = DEFAULT_COLOURS.red_cursor.mask(inner)
    lit = red | RED_LOOSE_PALE.mask(inner)
    ok = (lit.sum(axis=0) >= rows * RED_LOOSE_PART) & (red.sum(axis=0) >= rows * RED_LOOSE_RED)
    mouths: list[Zone] = []
    _hazards(hsv, None, x0, sx, green_mask, mouths)
    pink = HAZARD_PINK.mask(inner).sum(axis=0) >= HAZARD_ROWS
    found = []
    for run in _runs(ok, x0, sx, 0.0, 0.0):
        if run.width > RED_LOOSE_WIDTH or not BAR_SPAN[0] <= run.centre <= BAR_SPAN[1]:
            continue
        if any(m.start - RED_LOOSE_MOUTH <= run.centre <= m.end + RED_LOOSE_MOUTH for m in mouths):
            continue
        sides = []
        for sign in (-1, 1):
            a, b = sorted(run.centre + sign * d for d in RED_LOOSE_SIDE)
            i, j = max(0, int((a - x0) * sx)), min(pink.size, int(np.ceil((b - x0) * sx)))
            sides.append(int(pink[i:j].sum()))
        if min(sides) >= RED_LOOSE_SIDE_PINK * sx:
            continue  # inside teeth the mouth reading missed
        found.append(run.centre)
    if tornado is not None:
        # The swirl is centred on the cursor (2,555 frames: median 2.2, p99
        # 14 px; a zone touching it can widen it, 23 px seen; 55-74 px wide):
        # a red column further out is the mouth beside it (replay of
        # 2d83d5aad: 2 reads 38-42 px off, both by a mouth).
        room = TORNADO_MIDDLE * tornado.width + TORNADO_TIP_ROOM
        found = [x for x in found if abs(x - tornado.centre) <= room]
    return found[0] if len(found) == 1 else None


def _red_cursor(mask: np.ndarray, height: int) -> tuple[np.ndarray, np.ndarray]:
    """金框: the red cursor's columns (the one red run that fills
    RED_CURSOR_PART of the height), or none.

    Live 2K round 9f 天空 f12 (6100 cm, 墨漬 + 大嘴 + 龍捲風): the red frame's
    right end (1250, past the bar) and the mouth's edges (1072, 1087, with
    2-6 more red runs beside them; its body a 19-column run) were taken for
    the cursor, 5 presses all MISS.  The real pin is always the only red run
    on the bar, 1-3 columns (filling 34-45 of 45 rows under the lightning,
    so the fill does not tell them apart).  More than one run inside the
    bar, or one wider than RED_CURSOR_MAX_WIDTH: no cursor."""
    hits = mask.sum(axis=0)
    cols = np.nonzero(hits >= max(1, int(np.ceil(height * RED_CURSOR_PART))))[0]
    if cols.size:
        runs = np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1)
        scale = height / BAR_ROI[3]
        lo, hi = (BAR_SPAN[0] - BAR_ROI[0]) * scale, (BAR_SPAN[1] - BAR_ROI[0]) * scale
        runs = [r for r in runs if lo <= (r[0] + r[-1]) / 2 <= hi]
        if len(runs) == 1 and len(runs[0]) <= RED_CURSOR_MAX_WIDTH * max(1.0, scale):
            cols = runs[0]
        else:
            cols = cols[:0]
    return hits, cols


def _with_holds(green: tuple[Zone, ...], holds: tuple[Hold, ...]) -> tuple[Zone, ...]:
    """The green zones, each hold's whole span one zone."""
    out = list(green)
    for h in holds:
        start, end = h.left.start, h.right.end
        rest = []
        for z in out:
            if z.start < end and start < z.end:
                start, end = min(start, z.start), max(end, z.end)
            else:
                rest.append(z)
        out = rest + [Zone(start, end)]
    return tuple(sorted(out, key=lambda z: z.start))


def _holds(green, green_mask, value, x0: float, sx: float, need: int, band_mask=None) -> tuple[Hold, ...]:
    """The green zones that are two bright squares and a darker band.

    Live 2K round 7 (深淵 n150): a blue can lie over the band, which then
    reads blue-green; the two squares alone read as green zones, so the hold
    was only seen once that blue had shrunk away (the lap nearly over).  So
    two squares with a band of green or blue between are a hold too."""
    if not green:
        return ()
    counts = green_mask.sum(axis=0)
    bright = np.zeros(green_mask.shape[1], bool)
    for col in np.nonzero(counts >= need)[0]:
        bright[col] = float(np.median(value[:, col][green_mask[:, col]])) >= GREEN_BRIGHT_V
    squares = _runs(bright, x0, sx, HOLD_END_MIN, HOLD_GAP)
    out = []
    fill = green_mask.mean(axis=0)

    def filled(part: Zone) -> bool:
        a = max(0, int((part.start - x0) * sx))
        b = max(a + 1, int(np.ceil((part.end - x0) * sx)))
        return float(np.median(fill[a:b])) >= HOLD_FILL_MIN

    for zone in green:
        inside = [q for q in squares if zone.start - 2 <= q.start and q.end <= zone.end + 2]
        if len(inside) != 2:
            continue
        hold = Hold(inside[0], inside[1])
        band = hold.band
        if not HOLD_BAND_RANGE[0] <= band.width <= HOLD_BAND_RANGE[1]:
            continue
        if max(hold.left.width, hold.right.width) > HOLD_SQUARE_MAX:
            continue
        if all(filled(part) for part in (hold.left, band, hold.right)):
            out.append(hold)
    if band_mask is not None:
        band_fill = band_mask.mean(axis=0)
        for left, right in zip(squares, squares[1:]):
            if any(h.left.start <= left.centre <= h.right.end for h in out):
                continue
            hold = Hold(left, right)
            band = hold.band
            if not HOLD_BAND_RANGE[0] <= band.width <= HOLD_BAND_RANGE[1]:
                continue
            if max(left.width, right.width) > HOLD_SQUARE_MAX or not (filled(left) and filled(right)):
                continue
            a = max(0, int((band.start - x0) * sx))
            b = max(a + 1, int(np.ceil((band.end - x0) * sx)))
            if float(np.median(band_fill[a:b])) >= HOLD_FILL_MIN:
                out.append(hold)
    return tuple(out)


# The line above the bar (stars at 756 / 1000 / 1250, dots between) with a
# white fish on it: the fish starts at the right end and moves left with
# every hit (live 2K round 8: 4200 cm fish, a HIT moved it 19 px; it stood
# at 1012 when the fish got away 2220 cm short).  So its left edge tells
# the part of the distance still left.  Stars are at most 9 px wide, the
# fish 33-50; a white effect over the line can be wider (not read).
TRACK_ROI = (745, 876, 540, 34)
# Fitted on 447 looks against the distance on screen (live 2K round 9,
# 天空島 and 亞特, within 4 %).
TRACK_FULL = 1233.0  # the fish's left edge with the whole distance left
TRACK_END = 759.0  # where it would be with nothing left
TRACK_FISH_WIDTH = (25.0, 60.0)


def read_track(frame: np.ndarray | None) -> float | None:
    """The part of the fish's distance still left (1.0 = untouched), or None."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    part, sx, _sy = crop(frame, TRACK_ROI)
    if part.size == 0 or part.ndim != 3:
        return None
    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    white = (hsv[..., 1] < 60) & (hsv[..., 2] > 215)
    runs = [
        z for z in _runs(white.sum(axis=0) >= 4, TRACK_ROI[0], sx, TRACK_FISH_WIDTH[0], 2.0)
        if z.width <= TRACK_FISH_WIDTH[1]
    ]
    if len(runs) != 1:
        return None
    left = (runs[0].start - TRACK_END) / (TRACK_FULL - TRACK_END)
    return min(1.0, max(0.0, left))
