"""When to press during the fishing minigame.

The bar is looked at as fast as frames come (20-60 a second, a screenshot is
already a few tens of ms old when it is read).  Each look gives the cursor's
x and the zones (src/tasks/fishing/bar.py); this file turns a run of looks
into one decision:

- the cursor already sits well inside blue/yellow (not green) → press now;
- its speed is measured from the last few looks (px per second, the sign is
  the direction), never assumed from a frame rate, so a fish skill that
  speeds it up or freezes it is followed within a look or two;
- a jump faster than any real run = the game threw it back to the left end:
  the measured speed is dropped and measured again;
- otherwise the time until it reaches the best zone (bouncing off the bar's
  ends when the zone is behind it) is worked out; only when that time is
  within one more look does the press wait for it, else the next look decides
  again (a prediction from long ago would press on a changed bar).

Yellow (a critical hit, double damage) is preferred while waiting for it
costs less than half a hit cycle more than the nearest blue (yellow_worth):
on the first map it sits in the middle of blue and the
cursor crosses it a fraction of a second after the blue (live 2K 桌面分身
2026-12-09).  Blue shrinks from its outer ends toward the yellow while the
round runs (~55 px/s per side), so a blue target is aimed at where its edge
will be when the cursor gets there.

Numbers measured on the live 2K 桌面分身 2026-12-09 (diag/fishing-1209):
cursor ends x ≈ 766-777 / 1228-1233, speed 220-345 px/s depending on the
fish, even, bouncing at the ends; after a hit the bar freezes ~0.45 s and the
cursor jumps back to the left end.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from src.tasks.fishing.bar import TORNADO_PAD, BarReading, Hold, Zone, subtract

# Bounce ends of the cursor (live 2K 2026-12-09: 766-777 and 1228-1233).
CURSOR_LEFT = 770.0
CURSOR_RIGHT = 1231.0

MAX_SPEED = 900.0  # reference px/s; real runs 220-345, a throw-back is far faster
STILL_SPEED = 30.0  # below this the cursor is frozen (fish skill)
STILL_SPAN = 0.15  # s of looks needed before calling it frozen
# Live 2K round 9e (天空 金框, n143/n189/n203): a hit holds the cursor ~0.5 s;
# the gold frame's lightning hid it two looks, the wait after the press ended
# early and 「游标停在blue里」 pressed the still-held cursor again (2 MISS).
# A still cursor is pressed only this long after the last press.
STILL_AFTER_PRESS = 1.0
# Live 2K round 9e (V3 n139, V1 n83, V3 n62): right after a hit the speed
# carried over (~300) gave way to a two-look reading of 468-603 (one look's
# time a little off), the press went early, MISS; n139 cost the 4600 cm fish.
# A two-look speed this far off the carried one waits for a third look.
SPEED_JUMP = 0.3
# Two sights this far apart read the speed well enough on their own (4K
# replay 天空 f107 9.88 s: sights 0.34 s apart gave 371, the carried 550 was
# kept, the press landed 3 px past the yellow, MISS).
SPEED_JUMP_SPAN = 0.15  # s
SPEED_LOOKS = 4  # looks the speed is measured over
SPEED_LINE_SECONDS = 0.3  # s of looks the speed's straight line goes through
# The whole run one way (round 12, 2,471 looks worked through again): the
# game moves the cursor in steps (~11 px at 350 px/s, ~30 a second) and a
# look's time is only known to ~15 ms, so one look is ~5.5 px off the line
# the cursor really runs on.  A straight line through every look of the run
# so far (up to LEG_SECONDS) put the cursor 0.1 s on within 4.6 px (median;
# p90 13.5) against 6.3 (p90 19.1) from the last look and the short speed;
# the 9 亞特 yellow MISSes had read the speed 3-32 % fast or the cursor up to
# 15 px ahead, early presses.
LEG_SECONDS = 1.0
LEG_MIN_LOOKS = 5
LEG_MIN_SPAN = 0.12  # s
LEG_TURN_PX = 3.0  # px back the other way: a new run
LEG_SPLIT_LOOKS = 8  # from this many looks: the two halves' speeds compared
LEG_SPLIT_CHANGE = 0.4  # this far apart: the speed changed (金框 halves it), the newer half only
LEG_MAX_OFF = 20.0  # px between the line and the look: trust the look
# One fish's cursor runs at one speed, or half of it under the 金框 (live 4K
# long1 亞特 經典, 5 big fish, 93 presses: 0.97-1.03 of the fish's own median
# on every press measured over a whole run).  Two or three looks after a hit
# or a MISS read it 35-63 % fast (game steps 11 px, look time ±15 ms): 3 of
# the 5 MISSes / unread presses of those fish, 3 s off each, the fish got
# away 40 cm short.  So until a run has its line, a short reading within
# reach of the fish's speed (or its half) is taken as that speed.
BASE_LEGS = 2  # runs measured over their line before the fish's speed is known
BASE_KEEP = 9  # runs it is the median of
BASE_HALF_LO = 0.3  # a short reading above this part of the half speed ...
BASE_HI = 1.8  # ... and below this many times the speed is one of the two
# 麻痺指针 (red cursor, 金框): the speed changes in one step when the cursor
# turns red and back when it turns white (live 4K long1: 天空 雷鳴鰻魚 4600 cm
# red ~0.87 s every ~4 s at 0.4x, 141 against 355 px/s; 亞特 gold fish ~0.5x).
# The 0.3 s line followed 0.1-0.6 s late: f034 white again at 903, still
# taken as 123 px/s, the yellow 932-966 went by, FAIL.  So a colour change
# starts a new run at once at the speed of that colour.
RED_RATIO = 0.45  # red speed / white speed until this fish's own red runs say
PRESS_DELAY = 0.08  # s from sending a press to the game taking it
WAIT_CAP = 5.0  # s: a longer wait means the bar changed under us
# Leo 12-09 「打不完通常是不夠穩不夠快」: a big fish is beaten by damage per
# second (damage = rod strength x 1 on blue, x 2 on yellow, 巴哈).  Letting a
# blue pass for a yellow costs the extra wait, and the other way round one
# more hit costs a whole cycle: the bar freezes HIT_FREEZE, the cursor is
# thrown back to the left end and runs to the zones again.  So a yellow is worth waiting for only while the extra
# wait stays under half that cycle (one blue's worth of time), kept inside
# YELLOW_WAIT_MIN..YELLOW_WAIT_MAX.  Before this it waited up to 1.5 s.
HIT_FREEZE = 0.45  # s the bar stands still after a hit (live 2K 2026-12-09)
# The whole cost of a hit for us is longer: the key's delay, the freeze and
# seeing the cursor thrown back (live 2K a22e8c3: press → ready again
# ~0.62 s on 4 maps).  Learned per run (Timing.cycle), starting here.
HIT_CYCLE = 0.62
CYCLE_MIN, CYCLE_MAX = HIT_FREEZE, 1.0
YELLOW_WAIT_MIN = 0.2
YELLOW_WAIT_MAX = 0.8
BLUE_AIM = 0.5  # aim point from the zone's entry edge (middle)
YELLOW_AIM = 0.5  # part of the width, for yellows narrower than 2 x YELLOW_ENTRY
# Leo 12-09 「我希望一碰到黃色區塊就可以釣起 現在好釣是因為我的釣竿是最好的」:
# press as the cursor enters a yellow, not in its middle (a weaker rod's
# yellow is narrow).  The aim is this far past the entry edge, the room a
# timing slip of ~TIMING_SLIP needs; a narrower yellow is aimed at its middle.
# Live 2K round 2: aimed 10 px in, the fast presses landed 8-19 px before
# the entry (HIT, not CRITICAL; 5 of 23 on 冰霜海峡): 18 px plus the jitter.
YELLOW_ENTRY = 18.0
TIMING_SLIP = 0.03  # s: frame age / key delay jitter
# A narrow yellow is aimed at its middle.  Tried on live 4K 天空島 經典竿
# (8fc9615/eec4d76): aiming 40 % in and not sending a timed press that came
# out later than the zone allows (Decision.slack) cut MISSes but left whole
# laps without a press (FAIL 15 → 27-33, 5/10 caught), so the late check is
# off (LATE_CHECK) and the aim is the middle again.
YELLOW_NARROW_AIM = 0.5
NARROW_MIDDLE = 5.0  # px: a line this thin is aimed at its middle
EXIT_ROOM = 3.0  # px kept from a zone's far edge
LATE_CHECK = False
FIRST_LOOK_MARGIN = 30.0  # reference px from a zone's edges while the speed is unknown
SHRINK_SPEED = 55.0  # px/s each outer blue edge moves in (live 2K 2026-12-09)
TOUCH_GAP = 18.0  # a blue edge this close to a yellow is the fixed inner edge
# A blue narrower than this when the cursor gets there is not aimed at: the
# reader drops it below 12 px (live replay: a 17 px blue tail was gone).
MIN_TARGET_WIDTH = 20.0
# A yellow on its own is a gamble: a press a little off it is a MISS (3 s),
# while one off a yellow against a blue still hits the blue.  Live 4K
# 天空島 經典竿: a181081 pressed only yellows inside the blue (MISS 3, 9/10
# caught); pressing lone 12-23 px lines too (e1ba846 7/10, f64d2c7 5/10)
# hit 74-85 % of the 12-15 px ones, MISS 16.  So a lone yellow narrower than
# this (wider for a faster cursor) is pressed only when no blue or other
# crit can be reached (a lap with no hit costs 2 s anyway).
# Leo 12-10 「感覺釣魚有時候容易錯過細的黃條」: on 經典竿 maps most yellows
# are lone 13-19 px lines (live 2K round 5: 197 of 314 presses went to a
# blue with one on the bar).  Round 3 (4K, all versions): lone lines 16-23
# px were CRITICAL 93 / MISS 16 (85 %), 12-15 px 97 / 45 (64 %).  So from
# 16 px a lone line is pressed like any yellow; below it stays a fallback.
RISKY_YELLOW_WIDTH = 16.0
RISKY_YELLOW_SPEED = 350.0
RISKY_TOUCH = 6.0  # px: a yellow this close to a blue is against it
# a181081 (9/10, MISS 3) never saw a yellow under 12 px at all (the reader
# dropped it); a4374c6 pressed such lines beside blue slivers: MISS 14.
RISKY_THIN = 12.0
# 維持命中區 (bar.Hold): the key goes down in the square the cursor reaches
# first and comes up in the other square, this far into it.  Live 4K
# 8fc9615 天空島: a 0.13 s hold let go in the band's middle was a MISS; the
# frames show the band filling bright behind the held cursor and stopping
# where the key came up.  Dustweave (shared/FishingPolicy.cs 145-151) holds
# from touching an end square until the cursor reaches the target end.
HOLD_RELEASE = 0.5
HOLD_ENABLED = True
HOLD_MIN = 0.05


# 反彈 (Leo 12-11 「面對反彈還是可以處理更好」): looks that run on to within
# this of an end are checked for a bounce; a still cursor (less trend than
# this) never is.
BOUNCE_NEAR = 30.0
BOUNCE_MIN_TREND = 10.0


# 芙拉薇亞's fast red cursor (4K s58-s68, 24 fights, her white run 362-375):
# every fight's red runs lie round 549 px/s, 1.49x the white one; a single
# run of 5-8 looks reads 490-640.  Learned from one such run the speed
# stayed 596 for a whole fight; keys planned at >585 px/s MISS 3 of 5,
# 565-585 1 of 24.  So a red speed read in that band is taken as 1.49x white.
HER_RED_RATIO = 1.49
HER_RED_LO, HER_RED_HI = 1.30, 1.75  # x white: read as the fast red


@dataclass
class Speed:
    """The cursor's speed from the last few looks (reference px/s).

    Live 2K round 9b: the speed from the first and last of 4 looks was off
    by more than 15 % on 30 % of yellow presses (most early MISSes read it
    13-35 % fast); a straight line through the looks of the last 0.3 s was
    as bad alone, the two averaged were off that much on 23 % (379 presses
    worked through again).  So the value is that average."""

    looks: int = SPEED_LOOKS

    def __post_init__(self):
        self._xs: list[float] = []
        self._ts: list[float] = []
        self._leg: list[tuple[float, float]] = []  # (t, x) of this run one way
        self._runs: list[float] = []  # |speed| of this fish's runs measured over their line
        self._red_runs: list[float] = []  # the same, while the cursor was red
        self.red = False  # the cursor reads red now (麻痺指针)
        self.her = False  # this is 芙拉薇亞 (decide sets it once RedPhase is armed)
        self._flip: tuple[float, float] | None = None  # the first look of the other colour
        self._raw_prior: float | None = None  # reset's prior before it was taken to the colour
        self._unsure = False  # this run has looks whose colour could not be seen
        # Known before any look: right after a hit the cursor restarts at the
        # left end running right at this fish's speed, so the first look can
        # already plan (two looks to measure it cost ~0.1 s every hit).
        self.prior: float | None = None
        self._ran_from: tuple[float, float] | None = None  # (x, t) it ran on from at reset (a MISS)
        self.covered_skips = 0  # looks in a row left out by covered_flip

    def add(self, x: float, t: float, walls=(), red: bool = False, colour_seen: bool = True, sure: bool = False) -> None:
        """``colour_seen``: False when the cursor's colour can't be told (a
        龍捲風 over it reads white: 天空 芙拉薇亚's red cursor at 550 px/s
        went into this fish's white runs and its speed read 478 for 371)."""
        if self._ts and float(t) <= self._ts[-1] + 1e-6:
            # The same frame again (same_frame): nothing new.
            return
        if not colour_seen:
            red = self.red
        elif not self._xs and self._flip is None and bool(red) != self.red:
            # The first look of a run (after a hit or a reset) shows the
            # colour: the carried speed is taken for that colour at once (4K
            # replay f107 9.88 s: pressed red, after the hit white again; the
            # prior stayed red 550 for two looks 0.34 s apart, MISS).
            self.red = bool(red)
            self.prior = self.snap(self._raw_prior)
            target = self._colour_speed() if sure else None
            if target is not None and self._raw_prior is not None and abs(self._raw_prior) >= STILL_SPEED:
                # The clock says the colour: this fish's speed for it.
                self.prior = math.copysign(target, self._raw_prior)
        if not self._xs and self._ran_from is not None and self.prior:
            # 4K s75 f39 21.9 s: a MISS at 1104, seen at 1199 running right,
            # at 1207 already back from the end: taken as running right still,
            # the next key went 0.09 s late, a second MISS.
            (x0, t0), self._ran_from = self._ran_from, None
            ahead = x0 + self.prior * (float(t) - t0)
            end = CURSOR_RIGHT if self.prior > 0 else CURSOR_LEFT
            past = ahead > end - BOUNCE_NEAR if self.prior > 0 else ahead < end + BOUNCE_NEAR
            if past and abs(2 * end - float(x) - ahead) < abs(float(x) - ahead):
                self.prior = -self.prior
                self._raw_prior = None if self._raw_prior is None else -self._raw_prior
        if bool(red) == self.red:
            self._flip = None
        elif self._flip is None and not sure:
            # One look of the other colour may be a misread: wait for a second.
            self._flip = (float(x), float(t))
            return
        else:
            # Turned red / white: the speed stepped; a new run from here.
            # ``sure`` (RedPhase: the rim shows the phase) turns at this look.
            first = self._flip
            self._flip = None
            way = self._ends() or (self.prior or 0.0)
            self._bank()
            self.red = bool(red)
            self._xs.clear()
            self._ts.clear()
            self._leg.clear()
            target = self._colour_speed()
            self.prior = None if target is None or abs(way) < STILL_SPEED else math.copysign(target, way)
            if first is not None:
                self._xs.append(first[0])
                self._ts.append(first[1])
                self._add_leg(first[0], first[1])
        xs = self._xs[-self.looks:]
        if len(xs) >= 2 and abs(xs[-1] - xs[0]) > BOUNCE_MIN_TREND:
            # 反彈: run on from the looks so far, the cursor would be past
            # an end by now, and this look fits the way back better.  The
            # looks before are mirrored about that end, so the speed gets
            # its new sign and full size at once (before, 2-3 looks after
            # each bounce measured a slow or wrong-way cursor, and zones near
            # the ends were passed by).
            v = self._ends()
            ahead = self._xs[-1] + v * (float(t) - self._ts[-1])
            last = self._xs[-1]
            if v > 0:
                end = min([CURSOR_RIGHT] + [w.centre for w in walls if w.centre > last - BOUNCE_NEAR])
            else:
                end = max([CURSOR_LEFT] + [w.centre for w in walls if w.centre < last + BOUNCE_NEAR])
            near = ahead > end - BOUNCE_NEAR if v > 0 else ahead < end + BOUNCE_NEAR
            if near and abs(2 * end - float(x) - ahead) < abs(float(x) - ahead):
                self._xs = [2 * end - p for p in self._xs]
                self._bank()
                self._leg.clear()  # turned at an end: the run starts again
        self._xs.append(float(x))
        self._ts.append(float(t))
        while len(self._xs) > self.looks and self._ts[-1] - self._ts[0] > SPEED_LINE_SECONDS:
            del self._xs[0], self._ts[0]
        self._add_leg(float(x), float(t))
        if not colour_seen:
            self._unsure = True  # after _add_leg: a run it ended is not this look's

    def _add_leg(self, x: float, t: float) -> None:
        leg = self._leg
        if leg and abs(x - leg[-1][1]) < 0.5:
            return  # the same game step again: its first time is the nearer one
        if len(leg) >= 2:
            way = leg[-1][1] - leg[0][1]
            if (x - leg[-1][1]) * way < 0 and abs(x - leg[-1][1]) > LEG_TURN_PX:
                self._bank()
                leg.clear()
        leg.append((t, x))
        while leg and leg[-1][0] - leg[0][0] > LEG_SECONDS:
            del leg[0]

    @staticmethod
    def _fit(points) -> tuple[float, float] | None:
        n = len(points)
        mt = sum(t for t, _ in points) / n
        mx = sum(x for _, x in points) / n
        var = sum((t - mt) ** 2 for t, _ in points)
        if var <= 1e-9:
            return None
        v = sum((t - mt) * (x - mx) for t, x in points) / var
        return v, mx - v * mt

    def leg_line(self, min_looks: int = LEG_MIN_LOOKS) -> tuple[float, float] | None:
        """(speed, x at t=0) of the straight line through this run's looks,
        once there are enough (``min_looks``) over long enough; None
        otherwise."""
        leg = self._leg
        if len(leg) >= LEG_SPLIT_LOOKS:
            half = len(leg) // 2
            old, new = self._fit(leg[:half]), self._fit(leg[half:])
            if old and new and abs(new[0] - old[0]) > LEG_SPLIT_CHANGE * max(abs(old[0]), 1.0):
                # 金框 halves the speed (a line through both would be neither):
                # the run goes on from the newer half.
                del leg[:half]
        if len(leg) < min_looks or leg[-1][0] - leg[0][0] < LEG_MIN_SPAN:
            return None
        line = self._fit(leg)
        if line is None or abs(line[0]) < STILL_SPEED:
            return None
        return line

    def position(self, t: float) -> float | None:
        """Where the run's line puts the cursor at ``t`` (None: no line)."""
        line = self.leg_line()
        return None if line is None else line[1] + line[0] * float(t)

    def _bank(self) -> None:
        """Keep this run's speed (over its line) for the fish's speed (not a
        run with looks of unseen colour: it may be either)."""
        line = self.leg_line()
        unsure, self._unsure = self._unsure, False
        # A throw-back to the left end is no run (4K replay 亞特 f160: 1416
        # banked, the fish's speed read 883).
        if line is not None and not unsure and abs(line[0]) <= MAX_SPEED:
            if self.red:
                self._red_runs = (self._red_runs + [abs(line[0])])[-BASE_KEEP:]
            else:
                self._runs = (self._runs + [abs(line[0])])[-BASE_KEEP:]

    @staticmethod
    def _median(values: list[float]) -> float:
        ordered = sorted(values)
        n = len(ordered)
        return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2

    def _her_red(self, size: float | None) -> float | None:
        """``size`` (a red speed read), or on 芙拉薇亞 1.49x the white one
        when it is read near that."""
        base = self.base
        if not self.her or size is None or base is None:
            return size
        return base * HER_RED_RATIO if HER_RED_LO * base <= size <= HER_RED_HI * base else size

    def _red_known(self) -> float | None:
        """This fish's red speed (None: no red run yet).  芙拉薇亞's is 1.49x
        her white one in every fight; runs read off (4K s77 f67: 429, 453,
        495) kept it at 429 for half a fight, MISS."""
        if not self._red_runs:
            return None
        if self.her and self.base is not None:
            return self.base * HER_RED_RATIO
        return self._median(self._red_runs)

    def _colour_speed(self) -> float | None:
        """This fish's speed for the cursor's colour now (None: not known).
        A red cursor is not always slow (天空 芙拉薇亞 6100 cm, red line
        round the bar: 548-563 px/s, 1.5x): until this fish's own red runs
        are measured, turning red gives no speed (measured from the looks)."""
        if self.red:
            return self._red_known()
        return self.base

    def colour_speed(self) -> float | None:
        """This fish's speed for the cursor's colour now (None: not known)."""
        return self._colour_speed()

    def colour_runs(self) -> list[float]:
        """This fish's measured run speeds for the cursor's colour now."""
        return list(self._red_runs if self.red else self._runs)

    def steady_colour_speed(self) -> float | None:
        """This fish's speed for the cursor's colour now when it can be
        counted on: white, its base; red, the median of ≥2 red runs that
        agree within MOUTH_RUNS_AGREE (芙拉薇亞's red runs can be 420 and 550:
        then None)."""
        if not self.red:
            return self.base
        runs = self._red_runs
        if len(runs) < 2 or max(runs) / max(min(runs), 1.0) - 1.0 > MOUTH_RUNS_AGREE:
            return None
        return self._her_red(self._median(runs))

    @property
    def shocky(self) -> bool:
        """This fish's cursor has turned red and slow (電擊 / 金框: ~0.4x)
        at least once: it can slow down again without warning."""
        base = self.base
        return bool(self._red_runs) and base is not None and self._median(self._red_runs) < SHOCK_RATIO * base

    @property
    def base(self) -> float | None:
        """This fish's cursor speed (median of its measured runs), or None."""
        if len(self._runs) < BASE_LEGS:
            return None
        return self._median(self._runs)

    def snap(self, v: float | None) -> float | None:
        """A short reading as this fish's speed for the cursor's colour (red:
        the slowed one), when it is within reach of it; else as read."""
        base = self.base
        if v is None or base is None or abs(v) < STILL_SPEED:
            return v
        size = abs(v)
        if not BASE_HALF_LO * base / 2 <= size <= BASE_HI * base:
            return v  # thrown back, frozen...: something else
        slow = self._red_known() or base * RED_RATIO
        if self.red:
            if not self._red_runs and size >= math.sqrt(base * slow):
                return math.copysign(self._her_red(size), v)  # red and not slow (芙拉薇亞's fast red): as read until learned
            target = slow
        else:
            # Read white but like the red speed: a red cursor not seen as red
            # (glow, frame).  The red one is not always the slower (芙拉薇亚:
            # 550 against 371; taken as slower, 371 and 550 were swapped).
            fast = size >= math.sqrt(base * slow)
            target = base if fast == (slow < base) else slow
        return math.copysign(target, v)

    def reset(self, prior: float | None = None, ran_from: tuple[float, float] | None = None) -> None:
        """``ran_from``: where and when a look saw it running on at ``prior``."""
        self._bank()
        self._ran_from = ran_from
        self._xs.clear()
        self._ts.clear()
        self._leg.clear()
        self._flip = None
        self._raw_prior = prior
        self.prior = self.snap(prior)
        self.covered_skips = 0

    def recent(self) -> tuple[float, float] | None:
        """(centre time, speed) over the last 3 looks, all steps one way and
        0.05-0.2 s in all (ShockClock), or None."""
        if len(self._xs) < 3:
            return None
        xs, ts = self._xs[-3:], self._ts[-3:]
        span = ts[-1] - ts[0]
        steps = (xs[1] - xs[0], xs[2] - xs[1])
        if not 0.05 <= span <= 0.2 or steps[0] * steps[1] <= 0:
            return None
        return (ts[0] + ts[-1]) / 2, (xs[-1] - xs[0]) / span

    @property
    def count(self) -> int:
        return min(len(self._xs), self.looks)

    @property
    def span(self) -> float:
        ts = self._ts[-self.looks:]
        return ts[-1] - ts[0] if len(ts) > 1 else 0.0

    @property
    def known(self) -> bool:
        return len(self._xs) >= 2 or self.prior is not None

    def _ends(self) -> float:
        xs, ts = self._xs[-self.looks:], self._ts[-self.looks:]
        if len(xs) < 2 or ts[-1] <= ts[0]:
            return self.prior or 0.0
        return (xs[-1] - xs[0]) / (ts[-1] - ts[0])

    def _line(self) -> float | None:
        t_end = self._ts[-1] if self._ts else 0.0
        pts = [(t, x) for t, x in zip(self._ts, self._xs) if t >= t_end - SPEED_LINE_SECONDS]
        if len(pts) < 3:
            return None
        mt = sum(t for t, _ in pts) / len(pts)
        mx = sum(x for _, x in pts) / len(pts)
        var = sum((t - mt) ** 2 for t, _ in pts)
        if var <= 1e-9:
            return None
        return sum((t - mt) * (x - mx) for t, x in pts) / var

    @property
    def value(self) -> float:
        line = self.leg_line()
        if line is not None:
            return math.copysign(self._her_red(abs(line[0])), line[0]) if self.red else line[0]
        return self.snap(self._short_value())

    def _short_value(self) -> float:
        ends = self._ends()
        if len(self._xs) < 2:
            return ends
        if (
            self.prior is not None
            and len(self._xs) < 3
            and ends * self.prior > 0
            and abs(ends) >= STILL_SPEED
            and abs(ends - self.prior) > SPEED_JUMP * abs(self.prior)
            and self._ts[-1] - self._ts[0] < SPEED_JUMP_SPAN
        ):
            # Same way, way off: the carried speed until a third look (a
            # stopped or turned cursor is taken as read).
            return self.prior
        line = self._line()
        return ends if line is None else (ends + line) / 2


# Live 4K long1 天空 芙拉薇亞 (H1/K1/M1/O1): 114 of 336 hits were followed
# by 「还在量游标速度」: one look with the cursor under ink / a 龍捲風 after
# the freeze wiped the speed carried from the hit (88 of the 114).  Thrown
# back to the left end it runs right at that speed until it can have
# reached the right end, seen or not.
CARRY_END_ROOM = 60.0  # px short of the right end the carried speed is kept to


def carried_prior(prior: float | None, since_ready: float | None) -> float | None:
    """The speed carried from a hit, still sure ``since_ready`` s after the
    freeze ended with the cursor unseen meanwhile; None once it may have
    turned."""
    if prior is None or prior <= 0 or since_ready is None or since_ready < 0:
        return None
    if CURSOR_LEFT + prior * since_ready >= CURSOR_RIGHT - CARRY_END_ROOM:
        return None
    return prior


def same_frame(before: BarReading | None, now: BarReading) -> bool:
    """The capture handed back the frame it had (live 2K round 9: ~15 % of
    looks; every zone and the cursor exactly as before, while a blue
    shrinks ~1.5 px a frame).  Taken as fresh, its cursor was 8-10 px
    behind and the speed read 180-380 px/s for a 260 px/s cursor."""
    return before is not None and before.cursor is not None and before == now


def travel_time(cursor: float, target: float, speed: float, left=CURSOR_LEFT, right=CURSOR_RIGHT) -> float | None:
    """Seconds until the cursor reaches ``target``, bouncing off the ends."""
    if abs(speed) < 1e-6 or not left <= target <= right:
        return None
    distance = target - cursor
    if speed > 0 and distance < 0:
        distance = (right - cursor) + (right - target)
    elif speed < 0 and distance > 0:
        distance = (cursor - left) + (target - left)
    return abs(distance) / abs(speed)


def _aim(zone: Zone, speed: float, part: float, entry: float | None = None) -> float:
    into = part * zone.width if entry is None else min(entry, max(zone.width * YELLOW_NARROW_AIM, min(zone.width / 2, NARROW_MIDDLE)))
    return zone.start + into if speed > 0 else zone.end - into


def entry_room(speed: float) -> float:
    return YELLOW_ENTRY + abs(speed) * TIMING_SLIP * 0.5


def shrunk(zone: Zone, seconds: float, yellows=(), hazards=()) -> Zone | None:
    """Where a blue zone will be after ``seconds``: its outer edges move in,
    an edge against a yellow stays (None once it is gone).  An edge that
    off_hazards cut HAZARD_EDGE_ROOM short of a 别按 thing over the blue
    moves in only once the real edge under the thing has come that far
    (live 4K long1 亞特 f257, Leo's screenshot: blue 1083-1113 showing
    beside the purple wings at the pass, the cut end shrank on as well and
    the blue was given up; FAIL)."""
    cut = SHRINK_SPEED * max(0.0, seconds)
    start_fixed = any(abs(zone.start - y.end) <= TOUCH_GAP for y in yellows)
    end_fixed = any(abs(zone.end - y.start) <= TOUCH_GAP for y in yellows)
    start_cut = any(abs(zone.start - (h.end + HAZARD_EDGE_ROOM)) <= 1.0 for h in hazards)
    end_cut = any(abs(zone.end - (h.start - HAZARD_EDGE_ROOM)) <= 1.0 for h in hazards)
    start = zone.start if start_fixed else zone.start + (max(0.0, cut - HAZARD_EDGE_ROOM) if start_cut else cut)
    end = zone.end if end_fixed else zone.end - (max(0.0, cut - HAZARD_EDGE_ROOM) if end_cut else cut)
    if end - start < 4:
        return None
    return Zone(start, end)


def _slack(zone: Zone, target: float, speed: float) -> float:
    """How late (s) a press aimed at ``target`` may land and still be in."""
    far = zone.end if speed > 0 else zone.start
    return max(0.0, abs(far - target) - min(EXIT_ROOM, zone.width / 4)) / max(abs(speed), 1.0)


def _nearest(zones, cursor: float, speed: float, part: float, left, right, yellows=None, entry=None, min_width: float = MIN_TARGET_WIDTH, hazards=(), earliest: float | None = None):
    best = None
    for zone in zones:
        aimed = zone
        target = _aim(zone, speed, part, entry)
        wait = travel_time(cursor, target, speed, left, right)
        if yellows is not None and wait is not None:
            # Blue: aim at where it will be when the cursor gets there.
            for _ in range(2):
                later = shrunk(zone, wait + PRESS_DELAY, yellows, hazards)
                if later is None or later.width < min_width:
                    wait = None
                    break
                target = _aim(later, speed, part)
                aimed = later
                wait = travel_time(cursor, target, speed, left, right)
                if wait is None:
                    break
        if wait is not None and earliest is not None and speed > 0 and cursor <= target < earliest:
            # Right after a hit (posthit_earliest): aimed further on in the
            # same zone, or not at all.
            for _ in range(2):
                later = zone if yellows is None else shrunk(zone, wait + PRESS_DELAY, yellows, hazards)
                if later is None or later.end - max(earliest, later.start) < POSTHIT_MIN_WIDTH:
                    wait = None
                    break
                aimed = Zone(max(earliest, later.start), later.end)
                target = aimed.centre
                wait = travel_time(cursor, target, speed, left, right)
                if wait is None:
                    break
        if wait is None or wait > WAIT_CAP:
            continue
        if best is None or wait < best[1]:
            best = (target, wait, 0.0, _slack(aimed, target, speed) if LATE_CHECK else None)
    return best


def risky(zone: Zone, speed: float, blue=(), lone: float = RISKY_YELLOW_WIDTH) -> bool:
    """A yellow pressed only when nothing else can be: narrower than
    RISKY_THIN, or on its own (no real blue against it) and narrower than
    ``lone`` (RISKY_YELLOW_WIDTH; RISKY_THIN when a big fish is behind
    pace, Pace); both wider for a faster cursor.  A blue sliver does not
    count (it shrinks away before the press lands)."""
    scale = max(1.0, abs(speed) / RISKY_YELLOW_SPEED)
    if zone.width < RISKY_THIN * scale:
        return True
    against = any(
        b.width >= MIN_TARGET_WIDTH and b.start - RISKY_TOUCH <= zone.end and zone.start <= b.end + RISKY_TOUCH
        for b in blue
    )
    return not against and zone.width < lone * scale


def safe_only(reading: BarReading, speed: float, lone: float = RISKY_YELLOW_WIDTH) -> BarReading:
    """``reading`` without its risky (lone, narrow) yellows."""
    keep = tuple(z for z in reading.yellow if not risky(z, speed, reading.blue, lone))
    if len(keep) == len(reading.yellow):
        return reading
    return replace(reading, yellow=keep)


def hold_entry(hold: Hold, speed: float) -> Zone:
    """The square of ``hold`` the cursor reaches first, running ``speed``."""
    return hold.left if speed > 0 else hold.right


def hold_release(hold: Hold, speed: float) -> float:
    """Where the key comes up: inside the far square."""
    far = hold.right if speed > 0 else hold.left
    return far.start + far.width * HOLD_RELEASE if speed > 0 else far.end - far.width * HOLD_RELEASE


def hold_seconds(hold: Hold, speed: float, land_x: float) -> float:
    return max(HOLD_MIN, abs(hold_release(hold, speed) - land_x) / max(abs(speed), 1.0))


# A hold's key comes up by watching the cursor, not by the clock (live 2K
# round 6, 深淵 經典竿, 6 real holds): the three MISSes held 0.29-0.40 s
# from a speed read 236-310 px/s, while the frames show the cursor ran
# ~20 % faster and was at or past the far square's end when the key came
# up; the three CRITICALs came up at the far square's start.  The far
# square is ~40 px and the run to it 100-150 px, so a 20 % speed error
# alone misses it.  hold_seconds stays the plan when the cursor cannot be
# seen while held; HOLD_CAP_EXTRA bounds a hold that is watched.
HOLD_CAP_FACTOR = 1.6
HOLD_CAP_EXTRA = 0.25


def hold_cap(planned: float) -> float:
    """The longest a watched hold may keep the key down (s)."""
    return planned * HOLD_CAP_FACTOR + HOLD_CAP_EXTRA


def release_in(cursor_now: float, speed: float, release_x: float, delay: float, look_gap: float) -> float | None:
    """Seconds from now to send the key-up of a hold so it lands at
    ``release_x`` (0: now, the cursor is there or past it), or None while
    the next look still comes in time."""
    if abs(speed) < 1.0:
        return None
    due = (release_x - cursor_now) / speed - delay
    if due <= look_gap:
        return max(0.0, due)
    return None


def yellow_worth(reading: BarReading, speed: float, left=CURSOR_LEFT, cycle: float = HIT_CYCLE) -> float:
    """How much longer than a blue a yellow may take to reach (s).

    Either way the cursor ends thrown back to the left end, so waiting w
    for the yellow buys one more damage for w seconds; worth it while w is
    under the time one damage takes from the left end at the best pace:
    a blue every (freeze + run to the first blue), or a yellow (two) every
    (freeze + run to the yellow)."""
    v = max(abs(speed), 1.0)
    per_damage = []
    yellows = [z.start + entry_room(v) for z in reading.yellow]
    if yellows:
        per_damage.append((cycle + max(0.0, min(yellows) - left) / v) / 2)
    blues = [z.start + 6 + v * TIMING_SLIP + SHRINK_SPEED * PRESS_DELAY for z in reading.blue]
    if blues:
        per_damage.append(cycle + max(0.0, min(blues) - left) / v)
    if not per_damage:
        return YELLOW_WAIT_MIN
    return min(YELLOW_WAIT_MAX, max(YELLOW_WAIT_MIN, min(per_damage)))


@dataclass(frozen=True)
class Plan:
    kind: str  # "blue" / "yellow" / "green" (a hold)
    target: float
    wait: float  # seconds from the look
    hold: float = 0.0  # s to keep the key down (green)
    slack: float | None = None  # s a press may come late and still land in
    release_x: float | None = None  # green: where the key should come up


def _nearest_hold(reading: BarReading, speed: float, left, right):
    best = None
    for hold in reading.holds:
        entry = hold_entry(hold, speed)
        target = _aim(entry, speed, YELLOW_AIM, entry_room(speed))
        wait = travel_time(reading.cursor, target, speed, left, right)
        if wait is None or wait > WAIT_CAP:
            continue
        if best is None or wait < best[1]:
            best = (target, wait, hold_seconds(hold, speed, target), hold_release(hold, speed))
    return best


# 一圈的时间 (live 2K round 7, 41 FAILs, 35 with the blue already 0-5 px):
# the blue shrinks from the moment it shows, and when it is gone the lap is
# a FAIL whatever else is left.  On 深淵 a lap only reaches the right end
# and ~120 px back.  A crit (yellow, green hold) the cursor cannot reach
# before then is not waited for (round 7: a green passed on the way right
# and pressed on the way back, 0.05 s before the FAIL).
# Live 2K round 9b 亞特 f8 (4850 cm, got away): a 12 px yellow 0.47 s
# ahead was waited for with the lap worked out at 0.38 s (+0.1 slack),
# the 42 px blue under way was let go, the lap was a FAIL; twice in one
# fish.  The cursor's speed reads ±15 % look to look, so a crit has to
# come before the blue is gone even if the cursor is that much slower.
LAP_SLACK = 0.0  # s a crit may be planned past the lap's worked-out end
LAP_SPEED_ERROR = 0.15  # of a wait the speed's error can add


def past_lap(wait: float, hold: float, lap: float | None) -> bool:
    """A press ``wait`` s away (holding ``hold`` s) comes after the blue is gone."""
    return lap is not None and wait * (1.0 + LAP_SPEED_ERROR) + hold > lap + LAP_SLACK
# A MISS costs 2.6 s (亞特) to 4.5 s (天空島), a FAIL ~2.5 s, a HIT ~1 s of
# pulling plus that FAIL: a narrow blue is worth it from ~40 % sure.
LAST_CHANCE_WIDTH = 6.0
# 2K s13-s31 芙拉薇亞 (diag long2k2 flavia_blind.md, flavia_timeouts.json):
# 2.0-2.4 s after the last press with none since, the timer drops ~2 s
# more (94 times in 63 fights, 3.1 s a fight).  In 68 of those 94 the
# cursor did cross a blue or yellow the tool could see, waiting for a crit
# or a later pass.  So the lap ends soon after the last press: a crit after
# that is dropped for a blue.
# 4K s58-s60 (diag long4k NO_PRESS_RULE_s58-s60.md, 7 芙拉薇亞 fights, 27
# FAILs read frame by frame): the clock runs from the last HIT/CRIT (a 大嘴
# press or a MISS does not start it again, 4 MISSes); the FAIL comes 1.83-
# 1.91 s after that key went down (18 of 19), 1.80-1.88 s after it came
# up (_last_press_at); no press landing 1.8-2.1 s after a hit went
# undocked (3, all docked), the longest undocked gap was 1.70 s.  After a
# FAIL with no hit the next comes 1.25-1.31 s later (8 of 8).
LAP_SECONDS = 1.75  # s from the hit's key-up a press may land
LAP_ROOM = 0.0  # s: the press lands this much before it
HIT_DOCK = 1.84  # s from the hit's key-up the FAIL comes
DOCK_LAP = 1.28  # s from a FAIL to the next one with no hit
LAP_AFTER_DOCK = 1.20  # s after a FAIL a press may land
DOCK_SEEN_EARLY = 0.15  # s before a FAIL is due a new layout counts as it


# 2K s34 f5 (4d8137b48): 「0.31s 后到yellow」 with the cursor in a blue, the
# next look came ~0.4 s later with the cursor on the yellow under ink: no
# press, the blue behind, the lap docked 2 s.  Near the lap's end a planned
# press is not left to the next look: within LAP_COMMIT of the deadline a
# press due within LAP_COMMIT is timed now (as a 大嘴's, MOUTH_COMMIT).
# 芙拉薇亞 only: on every fish (12a2868b0, 2K s36-s39) it timed ~1300 presses
# 0.2-0.4 s ahead, 18 % MISS against 2 % for presses <0.1 s ahead; MISS
# 0.6-1.4 → 4.1-4.3 per 100, escapes 7-13 → 17-20 per 200 fish.  Other fish
# are not covered by ink or a 龍捲風 at the next look, so it decides.
LAP_COMMIT = 0.4  # s


def lap_look_gap(p: "Plan", look_gap: float, delay: float, since_press: float | None, flavia: bool = False) -> float:
    """``look_gap`` for _towards: stretched to commit ``p`` now when the lap
    clock leaves no time for another look (芙拉薇亞 only)."""
    deadline = lap_deadline(since_press)
    if flavia and deadline is not None and p.wait <= LAP_COMMIT and deadline - p.wait < LAP_COMMIT:
        return max(look_gap, p.wait - delay)
    return look_gap


# Game v2.41.12 (2K s40, 12-17, diag long2k2/s40_177ee4bf6/posthit.md): the
# cursor still restarts from the left end ~0.58 s after a hit and runs at the
# speed worked out, but a key landing 0.10-0.30 s after that restart is now a
# MISS 11 % of the time (17/149; s31 1/165, s38 1/217); from 0.35 s on it is
# as before.  Of those 149 presses 141 had the same zone still ahead past
# restart + 0.35 s (a wide blue just entered), 7 had a later zone this run, 1
# had neither.  So right after a hit the part of the bar the cursor reaches
# sooner than POSTHIT_READY is left out: the same zone is aimed further on,
# else a later zone; with nothing past it the press is made as before (the
# bounce would run past the lap).
POSTHIT_READY = 0.35  # s after the restart a key may land
POSTHIT_WINDOW = 1.3  # s since the last press: still the run after a hit
POSTHIT_MIN_WIDTH = 12.0  # px a zone keeps past the ready point to be aimed at


# 4K s58-s76, keys landing sooner than that: yellows 114 hit, 1 MISS; blues 160
# hit, 14 MISS.  So on 芙拉薇亞 a yellow there is taken: in 54 fights 39 such
# yellows were let go for a blue (half the damage, 3 MISS), and one the limit
# freed only with the cursor already in it was pressed past its end (s76 f101
# 7.05 s, MISS).  Other fish: as before.


def posthit_earliest(cursor: float | None, v: float, since_press: float | None) -> float | None:
    """The first x a press may land on in the run right after a hit (None:
    no such limit now)."""
    if since_press is None or since_press >= POSTHIT_WINDOW or v <= 0 or cursor is None:
        return None
    ready = CURSOR_LEFT + POSTHIT_READY * v
    return ready if cursor < ready else None


# A lap with no hit ends by itself (the 2 s no-press dock); the next lap's
# clock starts there, not at the press.  2K s53 芙拉薇亞 f83: after one
# docked lap the clock kept counting from the press, every plan was past
# its "deadline" and a lone yellow the cursor ran through twice was let go:
# 5.7 s and 7.2 s with no press, 4 docks.  LapClock starts the clock again
# where the zones jump to a new layout with no hit, and where it missed
# that (a jump under ink) works the docks out (HIT_DOCK, then every
# DOCK_LAP).  It hands decide the seconds left as a ``since_lap`` on a
# LAP_SECONDS lap (LAP_SECONDS - left).
LAP_OVER = 0.5  # s past LAP_SECONDS: that lap is over, its clock no use


def lap_deadline(since_press: float | None) -> float | None:
    """Seconds left in this lap by the press clock (None: no press yet, or
    the lap already over by it)."""
    if since_press is None or since_press > LAP_SECONDS + LAP_OVER:
        return None
    return LAP_SECONDS - LAP_ROOM - since_press


class LapClock:
    """When the game's lap clock last started: the last hit (key-up), or
    the layout jump of a lap the game ended itself (a FAIL)."""

    def __init__(self):
        self.restart: float | None = None
        self.before: BarReading | None = None
        self.restarts = 0

    def _start(self, last_press: float | None) -> tuple[float, bool] | None:
        """(when, from a FAIL) of the clock's start."""
        if self.restart is not None and (last_press is None or self.restart > last_press):
            return self.restart, True
        return None if last_press is None else (last_press, False)

    def see(self, reading: BarReading, t: float, last_press: float | None) -> None:
        if not (reading.blue or reading.yellow):
            return  # (a reading with zones and no cursor counts: hidden under ink)
        start = self._start(last_press)
        if start is not None and layout_jumped(self.before, reading):
            since = t - start[0]
            due = DOCK_LAP if start[1] else HIT_DOCK
            if since > due - DOCK_SEEN_EARLY:
                self.restart = t
                self.restarts += 1
        self.before = reading

    def left(self, now: float, last_press: float | None) -> float | None:
        """Seconds a press may still land in this lap (< 0: past it)."""
        start = self._start(last_press)
        if start is None:
            return None
        since = now - start[0]
        first_due, first_room = (DOCK_LAP, LAP_AFTER_DOCK) if start[1] else (HIT_DOCK, LAP_SECONDS)
        if since < first_due:
            return first_room - since
        # FAILs not seen (under ink): every DOCK_LAP from the first.
        return LAP_AFTER_DOCK - (since - first_due) % DOCK_LAP

    def last_dock(self, now: float, last_press: float | None) -> float | None:
        """When the last FAIL came or was due by ``now`` (None: none yet in
        this lap's run)."""
        start = self._start(last_press)
        if start is None:
            return None
        since = now - start[0]
        first_due = DOCK_LAP if start[1] else HIT_DOCK
        if since < first_due:
            return start[0] if start[1] else None
        return start[0] + first_due + ((since - first_due) // DOCK_LAP) * DOCK_LAP

    def since(self, now: float, last_press: float | None) -> float | None:
        """The lap's seconds as decide's ``since_lap`` (LAP_SECONDS - left)."""
        left = self.left(now, last_press)
        return None if left is None else LAP_SECONDS - LAP_ROOM - left


def lap_left(reading: BarReading) -> float | None:
    """Seconds until the last blue has shrunk away (the lap's end), or None
    with no blue on the bar."""
    if not reading.blue or reading.green:
        # A green's blue band is cut out of the blue (round 7 n150): how
        # much blue is left cannot be told, so no end is worked out.
        return None
    covers = reading.ink + reading.mouths + ((reading.tornado,) if reading.tornado is not None else ())
    if any(_ink_edge(x, covers) is not None for z in reading.blue for x in (z.start, z.end)):
        # Cut off by a cover, the same (4K s69 芙拉薇亞 f54 3.2-3.6 s: 5 px
        # showing read as 0.09 s left, the yellow ahead given up, FAIL at
        # 4.2 s): the press clock's deadline alone counts.
        return None
    longest = 0.0
    for zone in reading.blue:
        start_fixed = any(abs(zone.start - y.end) <= TOUCH_GAP for y in reading.yellow)
        end_fixed = any(abs(zone.end - y.start) <= TOUCH_GAP for y in reading.yellow)
        edges = (0 if start_fixed else 1) + (0 if end_fixed else 1)
        if edges == 0:
            return None
        longest = max(longest, zone.width / (SHRINK_SPEED * edges))
    return longest


# Round 9d 天空島 f15 (6200 cm, got away): blue 1008-1037 with the purple
# mark from 1045 (a green between) was pressed, the cursor slid into the
# mark with 3.5 s left -> 0; a 3 px "against" missed it.
HAZARD_EDGE_ROOM = 20.0  # px a press keeps from a 别按 thing beside a zone (on top of its pad)
HAZARD_TOUCH = 15.0  # px: a zone edge this close to one is against it
MARK_YELLOW_WORTH = 0.15  # s later than the blue a yellow may be, with 别按 things on the bar
# Live 4K K1 天空 f31 (4600 cm, lost one hit short): twice a yellow 0.25 s
# past a blue was waited for, the 「!!!」 shock turned the cursor red at
# ~0.4x, the blue shrank away before it got there: two FAILs (5 s).  On a
# fish whose cursor has been slowed once, the nearer blue is taken the
# same way as with 别按 things on the bar.
SHOCK_RATIO = 0.8  # red runs slower than this part of the white speed: a shock fish
# Live 4K M1 天空 5f04bb5f6, 雷鳴鰻魚 4600 cm: held all fight the cap took
# FAILs 47 -> 29 but crits 82 % -> 51 % of hits, 3 of 27 lost 3-30 % short.
# The shocks come on a clock (4K scan of 94 gold fish H1/K1/M1, gold bar
# outline): first at 3.02-3.25 s from the bar's first look, then every
# 4.035 s (3.99-4.10 per fish), ~0.92 s each, never skipped, not paused by
# hits.  So the cap is only for a run that a shock window falls inside.
SHOCK_WORTH = True
SHOCK_FIRST = 3.08  # s from the bar's first look to the first shock
SHOCK_PERIOD = 4.035
SHOCK_LENGTH = 0.94
SHOCK_EARLY = 0.15  # s of room before a window
SHOCK_LATE = 0.1  # ... and after it


def shock_ahead(fight_t: float | None, wait: float, clock: "ShockClock | None" = None) -> bool:
    """A shock window (padded) overlaps the next ``wait`` s of the fight."""
    if fight_t is None:
        return False
    first, length = (SHOCK_FIRST, SHOCK_LENGTH) if clock is None else (clock.first, clock.length)
    start, end = fight_t, fight_t + max(0.0, wait)
    k = max(0, math.floor((start - first - length - SHOCK_LATE) / SHOCK_PERIOD))
    while True:
        on = first + k * SHOCK_PERIOD - SHOCK_EARLY
        off = first + k * SHOCK_PERIOD + length + SHOCK_LATE
        if on > end:
            return False
        if off >= start:
            return True
        k += 1


# 2K 天空 12-14 (long2k2 s6, 4600 cm lost 6 of 22, each 125-1020 cm short):
# on a fish known to shock, 2 MISS came from presses timed at the white
# speed that landed 0.08-0.11 s into a shock window (f168 19.33, f199
# 7.20): the cursor had slowed to ~0.4x on the way.  A timed press whose
# key would land across a shock's start or end waits for it (as at 芙拉薇亞's
# phase edges).
SHOCK_EDGES = True
SHOCK_EDGE_ROOM = 0.12


def shock_edge_between(start: float | None, end: float, clock: "ShockClock | None" = None) -> bool:
    """A shock window's start or end (fight time) falls in [start, end] ±
    SHOCK_EDGE_ROOM."""
    if start is None:
        return False
    first, length = (SHOCK_FIRST, SHOCK_LENGTH) if clock is None else (clock.first, clock.length)
    k = max(0, math.floor((start - first - length - SHOCK_EDGE_ROOM) / SHOCK_PERIOD))
    while True:
        on = first + k * SHOCK_PERIOD
        if on - SHOCK_EDGE_ROOM > end:
            return False
        for edge in (on, on + length):
            if start - SHOCK_EDGE_ROOM <= edge <= end + SHOCK_EDGE_ROOM:
                return True
        k += 1


# 2K 天空 12-14 (long2k2 s8+s9, 35 雷鳴鰻魚 4600 cm; cursor speed over 3
# looks against the fight's clock): slow (~130 against ~320 px/s) from
# 0.15 s BEFORE 3.08 + 4.035k s to ~0.85 s after, so ~1.0 s long and 0.15 s
# earlier than the 4K clock (where in its fade-in the bar is first seen
# differs per PC).  On the 4K clock the white speed was used into a window,
# and after one the run's line mixed slow and fast looks (s8 f2 17.03 s,
# f196 16.91 s: used 254-261 px/s, 353-363 real, MISS / FAIL 0.8-0.9 s after
# a window; 雷鳴鰻魚 MISS 3.0-3.7 / 100 presses against 0.8-1.2 on the rest).
# So the clock's start and length are learned on this PC from the
# slowdowns seen, and on a fish seen slowing on it the speed starts a new
# run at each window's start and end.
SHOCK_LEARN = True
SHOCK_LEARN_ROOM = 0.45  # s round the forecast edge a speed change counts for it
SHOCK_SURE_ROOM = 0.3  # ... and this close, the fish is a shocking one
SHOCK_LENGTH_ROOM = 0.2  # s a slowdown's length may be off the window's
SHOCK_TAIL_MIN = 0.3  # s slow at least, when its start was not seen
SHOCK_LENGTH_ROOM = 0.2  # s a slowdown's length may be off the window's
SHOCK_SLOW = (0.2, 0.6)  # a 3-look speed in this part of the fish's: slowed (0 = frozen)
SHOCK_FAST = 0.85  # ... over this part: not slowed
SHOCK_STEP_GAP = 0.2  # s at most between the last look of one speed and the first of the other
SHOCK_LEARN_KEEP = 9  # edges kept (over all fish) for the median


class ShockClock:
    """The 電擊 windows of 雷鳴鰻魚-like fish (fight time), learned per PC
    from where the cursor slowed and sped up again, and whether this fight's
    fish is seen slowing on it (``seen``)."""

    def __init__(self):
        self._on: list[float] = []  # seen onset - forecast onset (s), all fish
        self._len: list[float] = []  # window lengths seen
        self.start_fight()

    def start_fight(self) -> None:
        self.seen = False
        self._prev: tuple[float, bool] | None = None  # (t, slowed) of the last clear sample
        # (window, t, start seen) of the slowdown going on in this fight
        self._onset: tuple[int | None, float, bool] | None = None

    @staticmethod
    def _median(values: list[float]) -> float:
        ordered = sorted(values)
        n = len(ordered)
        return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2

    @property
    def first(self) -> float:
        return SHOCK_FIRST + (self._median(self._on) if self._on else 0.0)

    @property
    def length(self) -> float:
        return self._median(self._len) if self._len else SHOCK_LENGTH

    def inside(self, t: float | None) -> bool:
        """Fight time ``t`` is in a window."""
        if t is None or t < self.first:
            return False
        k = math.floor((t - self.first) / SHOCK_PERIOD)
        return t < self.first + k * SHOCK_PERIOD + self.length

    def see(self, t: float | None, v: float | None, base: float | None) -> None:
        """A 3-look speed ``v`` centred at fight time ``t``; ``base``: this
        fish's speed."""
        if not SHOCK_LEARN or t is None or v is None or not base:
            return
        ratio = abs(v) / base
        if SHOCK_SLOW[0] <= ratio <= SHOCK_SLOW[1]:
            slowed = True
        elif ratio >= SHOCK_FAST:
            slowed = False
        else:
            return  # across the change, or a turn
        prev, self._prev = self._prev, (t, slowed)
        if slowed:
            if prev is not None and not prev[1] and t - prev[0] <= SHOCK_STEP_GAP:
                edge = (prev[0] + t) / 2  # seen slowing down
                k = round((edge - self.first) / SHOCK_PERIOD)
                near = k >= 0 and abs(edge - (self.first + k * SHOCK_PERIOD)) <= SHOCK_LEARN_ROOM
                self._onset = (k, edge, True) if near else None
            elif self._onset is None and (prev is None or t - prev[0] > SHOCK_STEP_GAP):
                # Already slow when the cursor came back (2K s8 f6, f13: hit
                # 0.2-0.3 s before a window, the cursor restarted slow).
                self._onset = (None, t, False)
            return
        if prev is None or not prev[1] or t - prev[0] > SHOCK_STEP_GAP or self._onset is None:
            self._onset = None
            return
        edge = (prev[0] + t) / 2  # seen speeding up again
        k, on, whole = self._onset
        self._onset = None
        if whole:
            # Slow for a whole window: other fish slow down too (金框; 2K
            # s8+s9: 20 of 333 had a slowdown begin near a forecast start),
            # not for ~1 s.
            if abs(edge - on - self.length) > SHOCK_LENGTH_ROOM:
                return
            if abs(on - (self.first + k * SHOCK_PERIOD)) <= SHOCK_SURE_ROOM:
                self.seen = True
            self._on = (self._on + [on - SHOCK_FIRST - k * SHOCK_PERIOD])[-SHOCK_LEARN_KEEP:]
            self._len = (self._len + [edge - on])[-SHOCK_LEARN_KEEP:]
            return
        # Its start unseen: slow long enough and ending where a window ends.
        k = round((edge - self.first - self.length) / SHOCK_PERIOD)
        end = self.first + k * SHOCK_PERIOD + self.length
        if k >= 0 and edge - on >= SHOCK_TAIL_MIN and abs(edge - end) <= SHOCK_SURE_ROOM / 2:
            self.seen = True


def off_hazards(reading: BarReading) -> BarReading:
    """``reading`` with each blue / yellow edge against a 别按 thing moved
    HAZARD_EDGE_ROOM off it (live 2K round 9c n208: a 24 px blue ending at
    the purple mark, the press slid into the mark, 4 s off; a FAIL is
    ~2.5 s).  The same reading again gives the same."""
    if not reading.hazards:
        return reading

    def trim(zones):
        out = []
        for z in zones:
            start, end = z.start, z.end
            for h in reading.hazards:
                if h.start - HAZARD_TOUCH <= end <= h.start + HAZARD_EDGE_ROOM:
                    end = min(end, h.start - HAZARD_EDGE_ROOM)
                if h.end - HAZARD_EDGE_ROOM <= start <= h.end + HAZARD_TOUCH:
                    start = max(start, h.end + HAZARD_EDGE_ROOM)
            if end - start >= 1.0:
                out.append(Zone(start, end))
        return tuple(out)

    blue, yellow = trim(reading.blue), trim(reading.yellow)
    if blue == reading.blue and yellow == reading.yellow:
        return reading
    return replace(reading, blue=blue, yellow=yellow)


# 大嘴 (live 4K long1 天空島 芙拉薇亞 6100 cm, 0 of 12 caught on 命運之線):
# its count goes 5 -> 0 about one a second, at 0 it bites 2-5 s off the
# countdown (H1 f110: 17 -> 12 in 0.5 s), twice a fish; f261 ended 18 %
# short, ~3 crits, about what the bites took.  The game's own fishing
# skill objects (Dustweave notes, FishingPolicy.cs:215) call the teeth a
# target to press away, unlike the trap mark and the shells.  So with no
# zone press due first, the cursor's pass over it is used to press it.
MOUTH_POP = True
# 2K s13-s31 芙拉薇亞 (diag long2k2 flavia_mouths.md, 28 mouth presses): all
# 19 that popped were with the cursor going right, the key landing 3-21 px
# in from the teeth's left edge; the 6 pressed going left never popped
# (FAIL 2, MISS 1, nothing 3).  So a mouth is pressed going right only,
# aimed 12 px in from its left edge (±9 px).
MOUTH_AIM = 12.0  # px in from the mouth's left edge
MOUTH_AIM_ROOM = 9.0  # px either side of that
MOUTH_POP_GAP = 0.5  # s: before a planned zone press only this much ahead of it
# 芙拉薇亞: a popped mouth costs no time and the lap's next zone is still hit
# (game facts, 4K L1 6/6), while a bite takes 2-5 s off her 31 s.  s41-s48:
# 143 looks planned a yellow and 105 a blue with a mouth before it on the
# way (0-0.8 s), so the mouth was never pressed.  Her mouth goes first when
# it comes first, the zone after it still pressed when this much later.
FLAVIA_MOUTH_GAP = 0.25  # s
# Live 4K K1 天空 f45 (139e8deff): twice 「0.11s 后到mouth」 waited for one
# more sight, and the 龍捲風 riding on the red cursor hid it over the mouth
# for its last ~0.1 s: no press.  The mouth stands still and is ~65 px
# wide (±22 px of room at its middle), so the press is timed from this far.
MOUTH_COMMIT = 0.3  # s
MOUTH_TORNADO_ROOM = 10.0  # px round a 龍捲風 the cursor counts as inside it


# 2K 12-15 s13 f30 (芙拉薇亞): both mouth presses were MISS, the mouth there
# both times, the key landing 20-30 px past it: one speed from two looks
# 31 ms apart as the 龍捲風 left the cursor (-128 for ~+500), one from 4
# looks still climbing as the cursor came out from under ink (389 for
# ~555).  A mouth leaves ±22 px; a zone press has its own checks.
# 2K s15/s16 replay (diag long2k2 mouth_passes addendum 5): 5 looks let 1
# press through in 90 min; 8 of 13 confirmed mouth passes were blocked by
# the look count with the speed already right (s16 f33 24.4 s: 2-4 looks,
# 291 for 284-297), and the fish's colour median blocked a good one where
# this fish's red runs were 420 and 550 (s15 f195 12.66).  So: a run's line
# of 3 looks over 0.12 s; the speed used agrees with that line; once this
# fish's speed for the colour is known and its runs agree, near it too;
# runs that disagree (420 / 550) say nothing: then 5 looks as before (s15
# f195 12.57: 4 looks read 422 for 551).
MOUTH_SPEED_ROOM = 0.15
MOUTH_LEG_LOOKS = 3
MOUTH_RUNS_AGREE = 0.15  # spread of this colour's runs (max/min - 1) they agree within


# 芙拉薇亞's timed yellows (2K s41-s48, 35 fights, 160 「0.xx s 后到yellow」
# presses, MISS 41): at 480+ px/s (her red fast runs) 44 presses gave CRIT 20
# and MISS 21; under 300 px/s 42 gave CRIT 39, MISS 2.  Where the speed used
# was >10 % above the line through the looks just before, MISS 15 of 32
# (agreeing: 10 of 72).  A MISS takes ~2.6 s off her 31 s, about 3 of the
# 34 steps she needs, more than the crit's extra step: such a yellow is
# left for the blue (timed blues at 480+: MISS 4 of 32).  A yellow the
# cursor is already in (「进了yellow」, 64 presses, CRIT 61) is pressed as ever.
FLAVIA_FAST_YELLOW = 480.0  # px/s
FLAVIA_YELLOW_SPEED_ROOM = 0.10  # speed used vs the 3-look run line
FLAVIA_YELLOW_LOOKS = 3


# Her cursor runs ~260-290 white and ~410 / ~555 red (4K long1: red 553-557
# measured frame by frame).  A speed read above that is a 龍捲風 / restart
# misread (s51 f4 886 for ~350): 2K s41-s54 her presses at >600 px/s were
# MISS 14 of 36 (yellows 12 of 18) against 11 % below 480.
FLAVIA_MAX_SPEED = 600.0


def flavia_yellow_sure(speed: "Speed", v: float, reading: "BarReading | None" = None) -> bool:
    """A yellow on 芙拉薇亞 may be timed ahead: speed slow enough and agreeing
    with the line through this run's last looks, and the cursor not read in
    a 龍捲風 (2K s41-s51 芙拉薇亞: timed yellows with the cursor in the swirl
    MISS 21 of 73 vs 25 of 140 clear; s51 f4 the swirl look read 886 px/s,
    ~350 real, the key landed 62 px short)."""
    if abs(v) >= FLAVIA_FAST_YELLOW:
        return False
    if reading is not None and reading.tornado is not None and reading.cursor is not None:
        if reading.tornado.holds(reading.cursor, -MOUTH_TORNADO_ROOM):
            return False
    line = speed.leg_line(FLAVIA_YELLOW_LOOKS)
    if line is None or abs(line[0]) < 1e-6:
        return False
    return abs(abs(v) / abs(line[0]) - 1.0) <= FLAVIA_YELLOW_SPEED_ROOM


def mouth_speed_settled(speed: "Speed", v: float, flavia: bool = False) -> bool:
    line = speed.leg_line(MOUTH_LEG_LOOKS)
    if line is None or abs(line[0]) < 1e-6:
        return False
    if abs(abs(v) / abs(line[0]) - 1.0) > MOUTH_SPEED_ROOM:
        return False
    if flavia:
        # 2K s41-s48 芙拉薇亞 (35 fights, ~10 大嘴 each): 4 mouth presses in
        # all.  Her red runs are 410 and 555 within one fight, so the runs
        # never agree and the 5-look run line the check then wants rarely
        # forms between ink and 龍捲風 hides: 170 looks read 「前面没有能按的区」
        # with a mouth 0-0.8 s ahead.  The 3-look line through this run is
        # her speed now.
        return True
    runs = speed.colour_runs()
    if len(runs) >= 2 and max(runs) / max(min(runs), 1.0) - 1.0 > MOUTH_RUNS_AGREE:
        return speed.leg_line() is not None
    known = speed._colour_speed()
    return known is None or abs(abs(v) / known - 1.0) <= MOUTH_SPEED_ROOM


MOUTH_WIDE = (55.0, 100.0)  # px: a 别按 thing this wide on 芙拉薇亞 is a 大嘴


def _is_mouth(hazard: Zone, mouths) -> bool:
    return any(hazard.start <= m.end and m.start <= hazard.end for m in mouths)


# 2K s50 (789ac5cd) 芙拉薇亞 f92/f95: 2 mouths each, 7 passes, 0 and 1
# presses.  Her looks come 0.1-0.45 s apart round ink and the 龍捲風, so a
# 3-look line through the run is rare as the cursor nears a mouth (f95
# 12.23 s: 964 → 1128 with 「前面没有能按的区」, mouth 1021-1094 between).  A
# mouth is ~70 px and stands still: near it (≤ FLAVIA_MOUTH_NEAR s) the speed
# is good enough when it is one of this fish's measured runs for the
# colour (her red runs 410 / 555 are both real).  And on her the key aims
# further in with more room: 4K L1 鋸鯊 6/6 popped pressed at the middle;
# her 19 pops going right landed 3-21 px in (none pressed deeper).
FLAVIA_MOUTH_NEAR = 0.35  # s
FLAVIA_MOUTH_AIM = 0.3  # of the mouth's width in from its left edge
FLAVIA_MOUTH_ROOM = 0.25  # of its width either side


# Her red phase carries the 龍捲風 on the cursor and its speed reads jump
# look to look (2K s54 f61 大嘴 1025-1090, 3 passes: 777/559/524/447/723 and
# −580/809/770/508/417, 「前面没有能按的区」, never pressed; the mouth bit).
# A key due within FLAVIA_MOUTH_QUICK lands within ~15 px whatever the speed
# within her range (≤ FLAVIA_MAX_SPEED), inside the mouth's 25 % room.
FLAVIA_MOUTH_QUICK = 0.15  # s
FLAVIA_MIN_SPEED = 230.0  # px/s: her white cursor runs 250-370


def mouth_speed_ok(speed: "Speed", v: float, wait: float, flavia: bool = False) -> bool:
    if mouth_speed_settled(speed, v, flavia):
        return True
    if not flavia or wait > FLAVIA_MOUTH_NEAR or abs(v) < 1e-6:
        return False
    if wait <= FLAVIA_MOUTH_QUICK and FLAVIA_MIN_SPEED <= abs(v) <= FLAVIA_MAX_SPEED:
        return True
    return any(abs(abs(v) / run - 1.0) <= MOUTH_SPEED_ROOM for run in speed.colour_runs() if run > 0)


def mouth_plan(reading: BarReading, speed: float, left=CURSOR_LEFT, right=CURSOR_RIGHT, flavia: bool = False) -> Plan | None:
    """The cursor's next pass over a 大嘴's middle, or None."""
    if not MOUTH_POP or not reading.mouths or reading.cursor is None or abs(speed) < 1e-6:
        return None
    if not flavia and reading.tornado is not None and reading.tornado.holds(reading.cursor, -MOUTH_TORNADO_ROOM):
        # Live 4K M1 天空 f9 5.33 s: the swirl on the cursor, its speed read
        # 672 (~500 real), the press landed beside the mouth: MISS, 2 s.
        # Zones keep their own checks; a mouth press waits for a clean look.
        # (On 芙拉薇亞 the swirl rides the cursor all her red phase: speeds
        # over FLAVIA_MAX_SPEED are looked at again, and mouth_speed_ok
        # lets only a near press go with an unsettled speed.)
        return None
    best = None
    for mouth in reading.mouths:
        if mouth.width < 2 * MOUTH_AIM:
            continue
        aim, room = MOUTH_AIM, MOUTH_AIM_ROOM
        if flavia:
            aim, room = max(aim, FLAVIA_MOUTH_AIM * mouth.width), max(room, FLAVIA_MOUTH_ROOM * mouth.width)
        target = mouth.start + aim
        wait = rightward_time(reading.cursor, target, speed, left, right)
        if wait is None or wait > WAIT_CAP:
            continue
        if best is None or wait < best.wait:
            best = Plan("mouth", target, wait, slack=room / abs(speed))
    return best


def rightward_time(cursor: float, target: float, speed: float, left=CURSOR_LEFT, right=CURSOR_RIGHT) -> float | None:
    """Seconds until the cursor passes ``target`` going right (a leftward
    pass over it is skipped: bounce off the left end first)."""
    if abs(speed) < 1e-6 or not left <= target <= right:
        return None
    if speed > 0 and target >= cursor:
        distance = target - cursor
    elif speed < 0:
        distance = (cursor - left) + (target - left)
    else:
        distance = (right - cursor) + (right - left) + (target - left)
    return distance / abs(speed)


def plan(
    reading: BarReading, speed: float, left=CURSOR_LEFT, right=CURSOR_RIGHT, cycle: float = HIT_CYCLE, lone: float = RISKY_YELLOW_WIDTH,
    shocky: bool = False, fight_t: float | None = None, marks: bool = True, clock: "ShockClock | None" = None,
    deadline: float | None = None, earliest: float | None = None, timed_yellow: bool = True,
) -> Plan | None:
    """The zone to press on next: a crit (yellow, or a green hold) unless it
    takes more than yellow_worth longer to reach than the nearest blue; a
    risky thin yellow only when nothing else can be reached.  ``deadline``:
    s left before the game takes this lap as missed (lap_deadline)."""
    if not reading.valid or abs(speed) < 1e-6:
        return None
    reading = off_hazards(reading)
    safe = safe_only(reading, speed, lone)
    yellow = _nearest(safe.yellow, reading.cursor, speed, YELLOW_AIM, left, right, entry=entry_room(speed), earliest=earliest) if timed_yellow else None
    crit = Plan("yellow", *yellow) if yellow else None
    green = _nearest_hold(reading, speed, left, right) if HOLD_ENABLED else None
    if green and (crit is None or green[1] < crit.wait):
        crit = Plan("green", green[0], green[1], green[2], release_x=green[3])
    lap = lap_left(reading)
    if deadline is not None:
        lap = deadline if lap is None else min(lap, deadline)
    if crit is not None and past_lap(crit.wait, crit.hold, lap):
        crit = None
    blue = _nearest(reading.blue, reading.cursor, speed, BLUE_AIM, left, right, yellows=reading.yellow, hazards=reading.hazards, earliest=earliest)
    worth = yellow_worth(safe, speed, left, cycle)
    # Not on 芙拉薇亞 (``marks`` False): her 别按 things are 大嘴 that stay
    # where they came (2K 12-14 s1: 5 of 37 blue presses had a yellow
    # 0.17-0.54 s further inside the lap and so half the damage).
    if (marks and reading.hazards) or (shocky and crit is not None and shock_ahead(fight_t, crit.wait, clock)):
        # A fish that throws 别按 things: one can come down on the yellow
        # before the cursor gets there (live 4K long1 亞特, 5 laps, 3 of them
        # 獅子魚 3500 cm: a blue went by with 200-550 ms inside it while the
        # tool waited for a yellow, the wings covered the yellow, FAIL).
        worth = min(worth, MARK_YELLOW_WORTH)
    if crit and (blue is None or crit.wait - blue[1] <= worth):
        return crit
    if blue:
        return Plan("blue", *blue)
    # Not timed either when the yellow may not be timed (``timed_yellow``
    # False: 2K s51 芙拉薇亞 f4 / f21, the blue behind the cursor, a thin
    # yellow 0.08-0.12 s ahead at 886 / 504 px/s, both MISS); the cursor
    # pressed on reaching it (lands_in) is left.
    thin = _nearest(reading.yellow, reading.cursor, speed, YELLOW_AIM, left, right, entry=entry_room(speed), earliest=earliest) if timed_yellow else None
    if thin and not past_lap(thin[1], 0.0, lap):
        return Plan("yellow", *thin)
    # Nothing else this lap: a blue that will be narrow by the time the
    # cursor gets there beats a sure FAIL (live 2K round 9 天空島 n14: blue
    # 1003-1115 0.85 s ahead was given up, worked out at 10 px wide; it was
    # ~18 px when the cursor got there, and the lap ended in a FAIL).
    last = _nearest(reading.blue, reading.cursor, speed, BLUE_AIM, left, right, yellows=reading.yellow, min_width=LAST_CHANCE_WIDTH, hazards=reading.hazards, earliest=earliest)
    if last:
        return Plan("blue", *last)
    return None


def inside(reading: BarReading, margin: float, kinds=("yellow", "blue")) -> str | None:
    """"yellow"/"blue" when the cursor sits that far inside one (never on green).

    Blue keeps a little more room: its outer edges move in while the press
    travels."""
    if not reading.valid:
        return None
    x = reading.cursor
    if any(z.holds(x) for z in reading.green):
        return None
    if "yellow" in kinds and any(z.holds(x, margin) for z in reading.yellow):
        return "yellow"
    blue_margin = margin + SHRINK_SPEED * PRESS_DELAY
    if "blue" in kinds and any(z.holds(x, blue_margin) for z in reading.blue):
        return "blue"
    return None


# 白色方块 (bar._walls): the cursor turns back on touching one, so for the
# cursor running towards it, it is the end of the bar.
WALL_MEMORY = 0.4  # s a block is kept after it was last seen (it fades as it is touched)
WALL_LOOKS = 2  # looks a block needs before it counts (one stray frame is not a block)


def bounds(reading: BarReading, speed: float) -> tuple[float, float]:
    """The bar's ends for the cursor as it runs now: a block ahead is one."""
    left, right = CURSOR_LEFT, CURSOR_RIGHT
    x = reading.cursor
    if x is None:
        return left, right
    for wall in reading.walls:
        if speed > 0 and wall.centre > x:
            right = min(right, wall.centre)
        elif speed < 0 and wall.centre < x:
            left = max(left, wall.centre)
    return left, right


class WallMemory:
    """The white blocks seen lately (a touched one fades within a look or two).

    A block turns the cursor back once: once the cursor was seen on it and
    has left it, it is spent and no longer a bound (it can still be read
    while it fades)."""

    def __init__(self):
        self._walls: list[list] = []  # [zone, looks, last seen, touched]

    def clear(self) -> None:
        self._walls.clear()

    def update(self, reading: BarReading, now: float) -> BarReading:
        kept = [w for w in self._walls if now - w[2] <= WALL_MEMORY]
        for zone in reading.walls:
            for w in kept:
                if w[0].start - 4 <= zone.centre <= w[0].end + 4:
                    w[0], w[1], w[2] = zone, w[1] + 1, now
                    break
            else:
                kept.append([zone, 1, now, False])
        x = reading.cursor
        walls = []
        for w in kept:
            on = x is not None and touching(w[0], x)
            if on:
                w[3] = True
            if w[1] >= WALL_LOOKS and (on or not w[3]):
                walls.append(w[0])
        self._walls = kept
        walls = tuple(walls)
        if walls == reading.walls:
            return reading
        return replace(reading, walls=walls)


# 大嘴 over the looks (4K replay of ca8157911 over 350,854 long1 frames:
# read on every 芙拉薇亞 from ~3.7 s and on 亞特 3600 cm 咬人 fish, never
# on another fish; one false read, G2 f239, a 貝殼 bursting open, pink /
# white over 3 frames in 0.09 s; 3.5 % of frames inside a mouth's life
# unread, with ink, a 龍捲風 or the red cursor touching it).  It does not
# move: it counts once seen MOUTH_CONFIRM apart at the same place, and is
# kept MOUTH_HOLD past its last read while something 别按 (or the cursor)
# is still on that spot.
MOUTH_CONFIRM = 0.15  # s
MOUTH_HOLD = 0.3  # s
MOUTH_SAME = 8.0  # px between two reads' centres of one mouth


class MouthMemory:
    def __init__(self):
        self._mouths: list[list] = []  # [zone, first seen, last seen]

    def clear(self) -> None:
        self._mouths.clear()

    def see(self, reading: BarReading, now: float) -> None:
        """Every frame read, also those the planner does not look at: after
        a press (0.6-0.95 s) and with the cursor hidden (2K 12-14 s8-s12,
        芙拉薇亞: 66 of 69 frames before a pass read the mouth, but the
        planner's looks came 2-5 at a time between those gaps, never 0.15 s
        of them; 10 of 13 passes went unpressed)."""
        kept = [m for m in self._mouths if now - m[2] <= MOUTH_HOLD]
        for zone in reading.mouths:
            for m in kept:
                if abs(m[0].centre - zone.centre) <= MOUTH_SAME:
                    if now >= m[2]:
                        m[0], m[2] = zone, now
                    break
            else:
                kept.append([zone, now, now])
        self._mouths = kept

    def update(self, reading: BarReading, now: float) -> BarReading:
        self.see(reading, now)
        kept = self._mouths
        x = reading.cursor
        mouths = []
        for zone, first, last in kept:
            if last - first < MOUTH_CONFIRM:
                continue
            if last >= now or (x is not None and zone.holds(x)) or any(
                h.start < zone.end and zone.start < h.end for h in reading.hazards
            ):
                mouths.append(zone)
        mouths = tuple(mouths)
        if mouths == reading.mouths:
            return reading
        hazards = reading.hazards
        for zone in mouths:
            if not any(h.start <= zone.start and zone.end <= h.end for h in hazards):
                hazards = tuple(sorted(hazards + (Zone(zone.start - 4.0, zone.end + 4.0),), key=lambda z: z.start))
        return replace(reading, mouths=mouths, hazards=hazards)


# 墨汁 (4K long1 天空 芙拉薇亞, 90 lost laps labelled: ink the commonest
# cause, 30; 40 frames hand-read): the zones run on under a blot, blues
# shrinking as ever (both hidden edges came out within 1 px of where they
# were worked out, 4 of 4), yellows unchanged (4 of 4).  The tool read only
# the part outside the ink: a blue cut short, a yellow gone, so 「前面没有
# 能按的区」 while the cursor crossed them.  A zone last seen whole is kept
# through the blot over it, as it must be by now.
INK_KEEP = 3.2  # s a zone is kept from its last whole sight (a blot lasts 2.7-3.1 s)
# ... but never past its lap: a lap's zones live ~1.8 s, after it new ones
# are laid out (4K replay of 4405337cc: of 39 kept zones that could be
# checked once the blot went, 28 were from a lap already over).  The lap's
# end is worked out from the last look with no blot (lap_left); with no
# blue to work it out from, a zone is kept this long at most.
INK_NO_LAP = 0.5
# 龍捲風 too (90 lost 芙拉薇亞 laps: 25 tornado-hidden; the swirl drawn over
# a blue cut it short, 「前面没有能按的区」 with the cursor inside it): a
# zone runs on under the swirl as under a blot.
COVER_TORNADO = True
INK_LAP_ROOM = 0.1  # s before the worked-out end a kept zone is let go
INK_EDGE = 6.0  # px between a zone's edge and a blot: the zone may go on under it
INK_COVER = 0.6  # share of a kept zone under ink when nothing of it shows


def _under_ink(zone: Zone, ink) -> float:
    covered = sum(max(0.0, min(zone.end, b.end) - max(zone.start, b.start)) for b in ink)
    return covered / max(zone.width, 1e-6)


def _ink_edge(x: float, ink) -> Zone | None:
    for b in ink:
        if b.start - INK_EDGE <= x <= b.end + INK_EDGE:
            return b
    return None


class InkMemory:
    """Each zone as last seen whole (no blot at its edges), carried on under
    a blot: a blue shrinking (planner.shrunk), a yellow as it was."""

    def __init__(self):
        self._zones: list[tuple[str, Zone, float]] = []  # kind, zone, seen at
        self._lap_end: float | None = None  # when this lap's zones are gone

    def clear(self) -> None:
        self._zones.clear()
        self._lap_end = None

    def _lap_from(self, reading: BarReading, now: float) -> None:
        lap = lap_left(reading)
        self._lap_end = now + min(INK_KEEP, INK_NO_LAP if lap is None else lap)

    def _now(self, kind: str, zone: Zone, seen: float, now: float, yellows) -> Zone | None:
        if kind == "yellow":
            return zone
        return shrunk(zone, now - seen, yellows)

    def update(self, reading: BarReading, now: float) -> BarReading:
        ink = tuple(reading.ink)
        if COVER_TORNADO and reading.tornado is not None:
            swirl = reading.tornado
            ink += (Zone(swirl.start - TORNADO_PAD, swirl.end + TORNADO_PAD),)
        if not ink:
            self._zones = [("yellow", z, now) for z in reading.yellow] + [("blue", z, now) for z in reading.blue]
            self._lap_from(reading, now)
            return reading
        alive = self._lap_end is not None and now <= self._lap_end - INK_LAP_ROOM
        kept = [m for m in self._zones if now - m[2] <= INK_KEEP] if alive else []
        memory_yellows = [m[1] for m in kept if m[0] == "yellow"]
        out: dict[str, list[Zone]] = {"yellow": [], "blue": []}
        fresh: list[tuple[str, Zone, float]] = []
        used: set[int] = set()
        new_layout = False
        for kind in ("yellow", "blue"):
            yellows = tuple(reading.yellow) + tuple(memory_yellows)
            for zone in getattr(reading, kind):
                left = _ink_edge(zone.start, ink)
                right = _ink_edge(zone.end, ink)
                match = None
                for i, (k, z, seen) in enumerate(kept):
                    if k != kind or i in used:
                        continue
                    at = self._now(k, z, seen, now, yellows)
                    if at is not None and at.start - INK_EDGE <= zone.end and zone.start <= at.end + INK_EDGE:
                        match = (i, at)
                        break
                if left is None and right is None:
                    fresh.append((kind, zone, now))
                    if match is not None:
                        used.add(match[0])
                    else:
                        new_layout = True
                    out[kind].append(zone)
                    continue
                if match is None:
                    out[kind].append(zone)
                    continue
                used.add(match[0])
                fresh.append(kept[match[0]])
                at = match[1]
                start, end = zone.start, zone.end
                if left is not None and at.start < start:
                    start = max(at.start, left.start)
                if right is not None and at.end > end:
                    end = min(at.end, right.end)
                out[kind].append(Zone(start, end))
        if new_layout:
            # Laid out anew under the blots: this lap's end from what shows.
            self._lap_from(reading, now)
        else:
            # Nothing of it shows: kept while the blot still covers most of it.
            for i, (kind, zone, seen) in enumerate(kept):
                if i in used:
                    continue
                at = self._now(kind, zone, seen, now, tuple(reading.yellow) + tuple(memory_yellows))
                if at is None or _under_ink(at, ink) < INK_COVER:
                    continue
                fresh.append((kind, zone, seen))
                out[kind].append(at)
        self._zones = fresh
        yellow = tuple(sorted(out["yellow"], key=lambda z: z.start))
        blue = tuple(sorted(out["blue"], key=lambda z: z.start))
        if yellow == tuple(reading.yellow) and blue == tuple(reading.blue):
            return reading
        return replace(reading, yellow=yellow, blue=blue)


WALL_TOUCH = 6.0  # px from a block's edge to the cursor's centre that is touching it


def touching(wall: Zone, x: float) -> bool:
    return wall.start - WALL_TOUCH <= x <= wall.end + WALL_TOUCH


def lands_in(reading: BarReading, speed: float, kind: str, delay: float = PRESS_DELAY) -> bool:
    """A press now lands (PRESS_DELAY later) inside a ``kind`` zone, with
    the room a timing slip needs on both sides (a quarter of a narrow zone)
    and never on green ("green": inside the square a hold starts in)."""
    x, _v = bounce(reading.cursor, speed, delay, *bounds(reading, speed))
    room = 6 + abs(speed) * TIMING_SLIP
    if kind == "green":
        return land_hold(reading, speed, delay) is not None
    if any(z.holds(x) for z in reading.green):
        return False
    zones = reading.yellow if kind == "yellow" else reading.blue
    for z in zones:
        edge = min(room, z.width / 4)
        if kind == "blue":
            edge += SHRINK_SPEED * PRESS_DELAY
        if z.holds(x, edge):
            return True
    return False


def land_hold(reading: BarReading, speed: float, delay: float = PRESS_DELAY) -> Hold | None:
    """The hold a press now starts in (its first square), if any."""
    x = reading.cursor + speed * delay
    room = 6 + abs(speed) * TIMING_SLIP
    for hold in reading.holds:
        entry = hold_entry(hold, speed)
        if entry.holds(x, min(room, entry.width / 4)):
            return hold
    return None


@dataclass(frozen=True)
class Decision:
    action: str  # "press" / "press_after" / "look" / "remeasure"
    kind: str = ""
    wait: float = 0.0
    why: str = ""
    speed: float = 0.0  # px/s when decided
    send_x: float | None = None  # where the cursor is when the key goes
    hold: float = 0.0  # s to keep the key down (a green hold), else a tap
    slack: float | None = None  # press_after: s it may come late (else skip)
    release_x: float | None = None  # green: where the key should come up (release_in)
    planned: bool = False  # look: a zone press worked out, due in ``wait`` s


RECHECK_PX = 14.0  # px off the planned run that drops a timed key


def recheck_off(decision: "Decision", reading: BarReading, before: float, red_now: bool, red_then: bool) -> str:
    """The look just before a timed key (``before`` s before it, < 0): why
    the key should not go ('' = send it).  Off the run it was timed on, or
    the cursor turned colour (speed) meanwhile; a hidden cursor keeps it."""
    if red_now != red_then:
        return "变色了（速度变了）"
    if reading.cursor is None or decision.send_x is None:
        return ""
    expect, _v = bounce(decision.send_x, decision.speed, before)
    if abs(expect - reading.cursor) > RECHECK_PX:
        return f"游标在 {reading.cursor:.0f}，算的是 {expect:.0f}"
    return ""


TURNED_EDGE = 5.0  # px inside the zone a key sent at once must land


def recheck_turned(decision: "Decision", reading: BarReading, age: float, red: bool, delay: float) -> float | None:
    """The colour turned before a timed key on 芙拉薇亞: s from now it should
    go at the new colour's speed from that look (``age`` s old), or None: too
    late, or nothing to go by.  4K s72 f53 12.20 s: 29 px before a yellow's
    middle the key was dropped, the lap ended without one, 193 cm short."""
    if reading.cursor is None or decision.send_x is None or decision.hold or decision.kind not in ("yellow", "blue"):
        return None
    v = math.copysign(FLAVIA_RED if red else FLAVIA_WHITE, decision.speed)
    aim, way = bounce(decision.send_x, decision.speed, delay)
    if way * decision.speed <= 0:
        return None
    zones = [z for z in (reading.yellow if decision.kind == "yellow" else reading.blue) if z.start <= aim <= z.end]
    if not zones or any(z.start <= aim <= z.end for z in reading.hazards):
        return None
    if (aim - reading.cursor) * v <= 0:
        return None
    wait = (aim - reading.cursor) / v - age - delay
    if wait >= 0:
        return wait
    land, v_then = bounce(reading.cursor, v, age + delay)
    if v_then * v > 0 and zones[0].holds(land, TURNED_EDGE):
        return 0.0
    return None


def recheck_shift(decision: "Decision", reading: BarReading, before: float) -> float:
    """That look kept the key: how much later (s, < 0 earlier) it should go
    for the cursor to be where it was planned.  4K s65 f102 10.92 s: timed
    0.33 s ahead at 380 px/s, the white cursor runs 369; ~6 px behind at the
    key, MISS on the edge of a blue that had shrunk to ~30 px."""
    if reading.cursor is None or decision.send_x is None:
        return 0.0
    expect, v = bounce(decision.send_x, decision.speed, before)
    if v * decision.speed <= 0:
        return 0.0  # an end of the bar lies in between
    return (expect - reading.cursor) / v


# 照算好的按 (live 4K long1 天空 芙拉薇亞, 90 lost laps labelled from frames:
# ink 30 / 龍捲風 25 of them; the commonest saveable one: a look worked out
# 「0.17-0.29s 后到yellow」 at a steady speed, the next look had the cursor
# under ink, the press was dropped, and the frames show the cursor in the
# zone at the planned moment).  A plan that short is pressed on time when
# the cursor hides; a longer one is not (the old timed blind press from a
# followed ghost: 4 hit / 3 MISS in 10).
PLAN_KEEP = True
PLAN_KEEP_WAIT = 0.3  # s: plans at most this far ahead are kept through a hide
# Only from a plain speed (4K replay of b8cfff514 on recorded frames: other
# sky fish 27/31 presses in the zone, 芙拉薇亞 20/45: its planned speeds were
# 龍捲風-carried, median |v| 514 against 365, and changed during the hide).
# Kept only when the speed is within this share of the fish's own measured
# speed, the cursor is not red and no 龍捲風 is near it.
PLAN_KEEP_SPEED = 0.15
PLAN_KEEP_TORNADO_ROOM = 40.0  # px round the cursor


@dataclass(frozen=True)
class KeptPlan:
    made_at: float
    wait: float
    kind: str
    speed: float = 0.0


def plain_speed(v: float, base: float | None, red: bool = False, reading: "BarReading | None" = None) -> bool:
    """The cursor runs at this fish's own steady speed: the base is known, v
    is within PLAN_KEEP_SPEED of it, the cursor is not red and no 龍捲風
    is near it (a tornado carries it at another, changing speed)."""
    if base is None or base <= 0 or red:
        return False
    if abs(abs(v) - base) > PLAN_KEEP_SPEED * base:
        return False
    if reading is not None and reading.tornado is not None:
        if reading.cursor is None or reading.tornado.holds(reading.cursor, -PLAN_KEEP_TORNADO_ROOM):
            return False
    return True


def kept_plan(
    decision: "Decision", now: float, speed: float,
    base: float | None = None, red: bool = False, reading: "BarReading | None" = None,
) -> KeptPlan | None:
    if not PLAN_KEEP or decision.action != "look" or not decision.planned:
        return None
    if decision.kind not in ("yellow", "blue") or not 0 < decision.wait <= PLAN_KEEP_WAIT:
        return None
    if not plain_speed(speed, base, red, reading):
        return None
    return KeptPlan(now, decision.wait, decision.kind, speed)


def kept_press(
    plan: KeptPlan | None, now: float, delay: float = PRESS_DELAY, red_phase: "RedPhase | None" = None,
) -> "Decision | None":
    """The press a short plan asked for, with the cursor now hidden, or None
    when it is already too late or the key would land across 芙拉薇亞's
    phase edge (2K 12-14 f173 n2608: planned white 0.44 s ahead, the first
    red phase came on the way, MISS)."""
    if plan is None or not PLAN_KEEP:
        return None
    since = now - plan.made_at
    left = plan.wait - since - delay
    if left < -TIMING_SLIP / 2:
        return None
    if red_phase is not None and red_phase.edge_between(now, now + max(0.0, left) + delay):
        return None
    return Decision(
        "press_after", kind=plan.kind, wait=max(0.0, left), speed=plan.speed,
        why=f"游标被盖住，照 {since:.2f} 秒前算好的时间按{plan.kind}",
    )


def measured_delay(decision: Decision, frozen_x: float, front_took: float = 0.0) -> float | None:
    """From where a hit froze the cursor: how long the press really took
    (s), or None when it does not fit (a throw-back, a slow cursor).
    ``front_took``: s of it that went on getting the game in front."""
    if decision.send_x is None or abs(decision.speed) < 100:
        return None
    took = (frozen_x - decision.send_x) / decision.speed - front_took
    return took if 0.0 <= took <= 0.25 else None


# 大魚 (live 2K round 8): all 4 fish that got away were 3500 cm or more; one
# (4670 cm, 亞特) had only lone yellows of 13 px or less and was pressed on
# blues 14 times, 1205 cm short.  The fish on the line above the bar
# (bar.read_track) shows the distance left.  When the pace so far would not
# land it within PACE_BUDGET seconds (the shortest countdown 28 s less a
# MISS or two), lone 12-15 px yellows (CRITICAL 64 %) are pressed too.
PACE_FROM = 4.0  # s into the minigame before the pace counts
PACE_BUDGET = 24.0  # s the whole fish may take


class Pace:
    def __init__(self, started: float):
        self.started = started
        self.left: float | None = None  # part of the distance left, 1 = none done

    def see(self, left: float | None) -> None:
        if left is not None:
            self.left = left

    def hurry(self, now: float) -> bool:
        elapsed = now - self.started
        if self.left is None or elapsed < PACE_FROM:
            return False
        done = 1.0 - self.left
        return done <= 0.0 or elapsed / done > PACE_BUDGET


DELAY_MIN = 0.05
DELAY_UP_AFTER = 8  # reads before the learned delay goes up on its median (round 9f)
DELAY_UP_RUN = 3  # until then: this many reads in a row ...
DELAY_UP_MARGIN = 0.015  # ... each this much over it
DELAY_STEP = 0.005  # s the learned delay moves per hit at most
DELAY_FREE_SAMPLES = 5  # hits before that limit
DELAY_FIRST_SAMPLES = 3  # a median of fewer is one read
DELAY_FIRST_STEP = 0.01  # s it moves per hit until then
DELAY_MAX = 0.15  # live 2K round 2: single reads 54-293 ms, typical 66-81
DELAY_SAMPLES = 15
# Until a fish's first HIT the game takes a press ~30 ms later (live 4K long1,
# frozen cursor of every hit: 0.078 s before the first HIT of a fight, 218
# hits, against 0.047 s after it, 1218; the same step on 天空/亞特/深淵 runs,
# and after MISSes only it is still late).  With one learned delay every
# first press landed ~10 px far: 9 MISS in 270 first presses against 15 in
# 1958 later ones.  So until the first HIT the delay is this much longer
# (learned per PC from the first hits), and those hits do not teach the
# common delay.
FIRST_HIT_EXTRA = 0.03
FIRST_HIT_SAMPLES = 3  # first hits before their own extra is taken from them
FIRST_HIT_EXTRA_MAX = 0.06


class Timing:
    """The press delay, learned from each hit's frozen cursor (the game
    stops the bar where it took the press).  Starts at PRESS_DELAY; the
    median of the last few, inside DELAY_MIN..DELAY_MAX (one read jumps a
    lot: a frame a little late, a skill's effect)."""

    def __init__(self, delay: float = PRESS_DELAY):
        self.delay = delay
        self.samples = 0
        self._took: list[float] = []
        # A hit's whole cost (press → cursor running again), same median.
        self.cycle = HIT_CYCLE
        self._cycles: list[float] = []
        # How much later than the common delay a fish's first hit is taken
        # (FIRST_HIT_EXTRA until this PC's own first hits say otherwise).
        self.first_extra = FIRST_HIT_EXTRA
        self._firsts: list[float] = []

    def learn_first(self, took: float | None) -> None:
        """A fish's first hit teaches only its own extra over the common
        delay (taking the common delay from it, less a guessed extra, set
        it 10 ms off and an 8 px yellow was missed for ever)."""
        if took is None:
            return
        self._firsts = (self._firsts + [took - self.delay])[-DELAY_SAMPLES:]
        if len(self._firsts) >= FIRST_HIT_SAMPLES:
            ordered = sorted(self._firsts)
            self.first_extra = min(FIRST_HIT_EXTRA_MAX, max(0.0, ordered[len(ordered) // 2]))

    def learn_cycle(self, seconds: float | None) -> None:
        if seconds is None or not 0.2 <= seconds <= 2.0:
            return
        self._cycles = (self._cycles + [seconds])[-DELAY_SAMPLES:]
        ordered = sorted(self._cycles)
        self.cycle = min(CYCLE_MAX, max(CYCLE_MIN, ordered[len(ordered) // 2]))

    def learn(self, took: float | None) -> None:
        if took is None:
            return
        self.samples += 1
        self._took = (self._took + [took])[-DELAY_SAMPLES:]
        ordered = sorted(self._took)
        middle = ordered[len(ordered) // 2]
        # Live 2K round 7: single reads 40-123 ms while the real delay stayed
        # 71-85 ms; a learned delay that swung with them pressed late (low)
        # or early (high) on 11 of 22 yellow MISSes.  So it creeps.
        # The first few set it (a slow PC's 130 ms is learned within a fish).
        # Live 2K round 8: one 124 ms read as the first sample set the delay
        # to 124 ms for the next hits; a median of 1-2 reads is that read,
        # so those only nudge it.
        # Round 9c 天空島 f1: the first hits' reads pulled it 80 → 112 ms
        # (really ~63): 7 presses at 85 ms+ were early, 2 MISS, 1 FAIL.  A
        # delay set too long presses early on every zone, so it only ever
        # goes up a step a hit; down it may move freely after the first two.
        # Round 9f 天空 f1: reads of 122, 64, 159 ms still crept it 80 → 100
        # (really ~63) and n7 went 17 px early, MISS; the fish got away.  For
        # the first DELAY_UP_AFTER reads it goes up only when every one of
        # the last DELAY_UP_RUN reads is well over it (a slow PC reads slow
        # every time; the odd slow frame does not).
        step = middle - self.delay
        if step > 0:
            recent = self._took[-DELAY_UP_RUN:]
            steady = len(recent) >= DELAY_UP_RUN and min(recent) > self.delay + DELAY_UP_MARGIN
            step = min(DELAY_STEP, step) if self.samples > DELAY_UP_AFTER or steady else 0.0
        elif self.samples < DELAY_FIRST_SAMPLES:
            step = max(-DELAY_FIRST_STEP, step)
        elif self.samples > DELAY_FREE_SAMPLES:
            step = max(-DELAY_STEP, step)
        self.delay = min(DELAY_MAX, max(DELAY_MIN, self.delay + step))


# 芙拉薇亞's red phase (4K long1 flavia/tornado, 67 phases of 26 fish): the
# bar's rim, the cursor's colour and its speed (371 → 556 px/s) switch in the
# same frame, the 龍捲風 grows ~0.1 s later.  Read from the cursor, the colour
# switched 2 looks late, so the speed was the old colour's for 0.1-0.3 s at
# each edge (4K S4 12-13: 6 of 17 芙拉薇亞 MISS, 8-52 px).  A clock (4.245 +
# 8.037k s) was 0.1-0.6 s off on S4 (replay 0fc65722d): the rim is read
# instead, once a 龍捲風 has shown long enough to be no FAIL spark (A3b f6
# 羅澤亞: 3 frames of one).
RED_PHASE = True
RED_ARM_LOOKS = 5  # looks with a 龍捲風 ...
RED_ARM_SECONDS = 0.3  # ... over at least this long
RED_ARM_GAP = 0.25  # s between two of them at most
# The phases repeat (replay v12c, 13 fights: rim on 4.06-4.20 / 12.09-12.25 /
# 20.16-20.34, off 7.91-8.00 / 15.95-16.08 from the first bar frame): from the
# onset last seen, a timed press whose key would land across the coming edge
# waits for it (S4 n1263: planned at 371, red 0.05 s before the key, 15 px
# late; n189 52 px).
RED_FORECAST = True
RED_PERIOD = 8.04  # s from one onset to the next
RED_LENGTH = 3.80  # s from an onset to its end
RED_EDGE_ROOM = 0.12
# The first onset came before the 龍捲風 armed it (2K 12-14 s1, 6 fights:
# swirl first at 5.06-5.88 s, rim at 4.06-4.29 s from the first cursor
# frame), so the first red phase was never forecast: 3 of the 11 MISS /
# unanswered presses of those fights fell on it (f173 n2608 MISS, f185
# n2795-6 no answer then MISS, f49 n719 no answer).  Her 墨汁 shows first
# at 2.72-2.84 s, on no other fish (s2: 0 looks in 46 fights): ink seen
# before the onset arms the phase and forecasts the onset from the bar's
# first sight.
RED_FIRST_ONSET = 4.15  # s from the bar's first sight to the first rim
RED_FIRST_ROOM = 0.15
# Effects cover the rim: it reads dark and lit again up to a dozen times a
# phase, and each time counted as a new onset, so most edges were forecast
# for the wrong moment (4K s75 f85 12.17 s: the phase's start not foreseen, a
# key 0.38 s ahead went across it, MISS).  Yet the phases keep the fight's
# clock: 52 fights of s58-s75, rim first lit (median, 80 % within) 4.04
# (3.98-4.23), 12.08 (12.02-12.21), 20.11 (20.06-20.20) s from the bar's
# first sight, last lit 7.97, 16.01, 24.04.
RED_CLOCK_FIRST = 4.04
RED_CLOCK_PERIOD = 8.035
RED_CLOCK_LENGTH = 3.93
RED_CLOCK_EARLY = 0.35  # s before a phase's time its rim may be seen
RED_CLOCK_LATE = 0.25  # s after it a first sight still tells the onset
# When the cursor itself changes speed, worked out from its sights on both
# sides (4K s59-s75): into red -0.03 to +0.05 s from the phase's time (5),
# back to white 0.08-0.15 s after the rim is last lit (6).
RED_TURN_OFF = 0.12  # s after the rim goes out
RED_TURN_SLIP = 0.1  # s past the change a speed seen may still be the old one
RED_INK_LOOKS = 3  # looks with ink ...
RED_INK_SECONDS = 0.06  # ... over at least this long arm it


class RedPhase:
    """芙拉薇亞's red phases from the bar's rim (planner.decide)."""

    def __init__(self) -> None:
        self.armed = False
        self._seen: list[float] = []
        self._rim = False  # the rim at the last look
        self.onset: float | None = None  # when the rim last lit (look time)
        self.first: float | None = None  # the first onset, forecast from her ink
        self._ink: list[float] = []
        self._from: float | None = None  # the bar's first sight: the phases' clock

    def _phase(self, t: float) -> float | None:
        """The onset, by the clock, of the red phase ``t`` falls in."""
        if self._from is None:
            return None
        k = max(0, math.floor((t - self._from - RED_CLOCK_FIRST + RED_CLOCK_EARLY) / RED_CLOCK_PERIOD))
        onset = self._from + RED_CLOCK_FIRST + k * RED_CLOCK_PERIOD
        return onset if onset - RED_CLOCK_EARLY <= t <= onset + RED_CLOCK_LENGTH + RED_EDGE_ROOM else None

    def _lights(self, t: float) -> None:
        """The rim reads lit after a dark look."""
        if self._from is None:
            self.onset = t
            return
        onset = self._phase(t)
        if onset is None or (self.onset is not None and self.onset >= onset - RED_CLOCK_EARLY):
            return  # between the phases (a spark), or this phase's rim showing again
        self.onset = t if t <= onset + RED_CLOCK_LATE else onset

    def lit(self, reading: BarReading, t: float | None = None) -> bool:
        """The red phase shows on the frame: the rim above, or (once armed:
        芙拉薇亞) the line under the bar, which lights first.  That line
        alone does not count at a ``t`` her clock has between two phases: a
        hit's orange sparks fly over it (4K s77 f35 17.20 s: white, taken as
        549 px/s, the key 0.06 s early, MISS; 54 fights: 35 such looks in 14
        of them, the cursor at the white speed)."""
        if reading.rim:
            return True
        if not (self.armed and bool(getattr(reading, "rim_low", False))):
            return False
        return t is None or self._from is None or self._phase(float(t)) is not None

    def see(self, reading: BarReading, t: float, fight_from: float | None = None) -> None:
        if fight_from is not None:
            self._from = float(fight_from)
        lit = self.lit(reading, t)
        if lit and not self._rim:
            self._lights(float(t))
        self._rim = lit
        if not RED_PHASE or self.armed:
            return
        if reading.ink and fight_from is not None:
            self._ink.append(float(t))
            if len(self._ink) >= RED_INK_LOOKS and self._ink[-1] - self._ink[0] >= RED_INK_SECONDS:
                self.armed = True
                first = fight_from + RED_FIRST_ONSET
                if self.onset is None and float(t) < first:
                    self.first = first
                return
        if reading.tornado is None:
            return
        if self._seen and not 0 <= float(t) - self._seen[-1] <= RED_ARM_GAP:
            self._seen.clear()  # a swirl stays the whole phase: sightings in one go
        self._seen.append(float(t))
        if len(self._seen) >= RED_ARM_LOOKS and self._seen[-1] - self._seen[0] >= RED_ARM_SECONDS:
            self.armed = True

    def red(self, reading: BarReading, t: float | None = None) -> bool | None:
        """The phase as the rim shows it at ``t``; None until armed."""
        if not self.armed:
            return None
        return self.lit(reading, t) or reading.tornado is not None

    def turns(self, t: float, red: bool) -> float | None:
        """When the cursor, at the red or the white speed at ``t``, next
        changes it, by the clock (None: not known)."""
        if not self.armed or self._from is None:
            return None
        first = self._from + RED_CLOCK_FIRST + (RED_CLOCK_LENGTH + RED_TURN_OFF if red else 0.0)
        k = max(0, math.ceil((t - RED_TURN_SLIP - first) / RED_CLOCK_PERIOD))
        return first + k * RED_CLOCK_PERIOD

    def ended(self, t: float) -> float | None:
        """When the last red phase by the clock ended (None: not known)."""
        if not self.armed or self._from is None:
            return None
        first = self._from + RED_CLOCK_FIRST + RED_CLOCK_LENGTH + RED_TURN_OFF
        k = math.floor((t + RED_TURN_SLIP - first) / RED_CLOCK_PERIOD)
        return None if k < 0 else first + k * RED_CLOCK_PERIOD

    def edge_between(self, start: float, end: float) -> bool:
        """A phase edge forecast from the last onset seen (end after
        RED_LENGTH, the next onset after RED_PERIOD) falls in [start, end]
        ± RED_EDGE_ROOM."""
        if not RED_FORECAST or not self.armed:
            return False
        if self._from is not None:
            k = max(0, math.floor((start - RED_EDGE_ROOM - self._from - RED_CLOCK_FIRST - RED_CLOCK_LENGTH) / RED_CLOCK_PERIOD))
            on = self._from + RED_CLOCK_FIRST + k * RED_CLOCK_PERIOD
            off = on + RED_CLOCK_LENGTH
            return any(
                start - RED_EDGE_ROOM <= edge <= end + RED_EDGE_ROOM
                and (self.onset is None or self.onset < edge - RED_CLOCK_EARLY or edge == off)  # seen lit: it has come
                for edge in (on, off, on + RED_CLOCK_PERIOD, off + RED_CLOCK_PERIOD)
            )
        if self.onset is None:
            # Before the first rim: the onset forecast from her ink.
            first = self.first
            return first is not None and start - RED_FIRST_ROOM <= first <= end + RED_FIRST_ROOM
        for edge in (self.onset + RED_LENGTH, self.onset + RED_PERIOD):
            if start - RED_EDGE_ROOM <= edge <= end + RED_EDGE_ROOM:
                return True
        return False


# A look whose cursor sits on a 大嘴 or in a 龍捲風 and runs against the known
# speed is a misread (4K S4 f12 n155: teeth read at 920-984, speed −654 for
# +551, MISS 181 px; f151 n2069: inside the swirl, −624 for +558).  Replay
# 0fc65722d: with any held speed it left out 183 good reads of 321.
COVERED_FLIP_PX = 20.0  # that far behind where the speed puts it
# On a mouth either way (55 芙拉薇亞 fights, 74 such reads against the free
# ones round them: the cursor's own within -7..+10 px, the teeth's from 13 px;
# s79 f60 6.55 s: 22 px ahead, the key 0.04 s early, MISS).
COVERED_MOUTH_PX = 14.0
COVERED_MODEL_FRESH = 0.25  # s since the lap model's last sight
COVERED_FLIP_SPEED = (300.0, 650.0)  # only with a believable speed (white 371, red 556)
COVERED_FLIP_SKIPS = 2  # looks in a row left out; then it is believed (a real turn)


def covered_flip(reading: BarReading, speed: "Speed", t: float, model: "LapModel | None" = None) -> bool:
    """The cursor read on a mouth / in a tornado, against the known way."""
    x = reading.cursor
    if x is not None and model is not None and model.confirmed and 0.0 <= t - model.seen <= COVERED_MODEL_FRESH and any(
        z.start - 2 <= x <= z.end + 2 for z in reading.mouths
    ):
        # With two or three looks there is no run line yet, the lap model is.
        at = model.where(t)
        if at is not None and CURSOR_LEFT + BOUNCE_NEAR < at[0] < CURSOR_RIGHT - BOUNCE_NEAR and abs(x - at[0]) > COVERED_MOUTH_PX:
            return True
    if x is None or not speed.known or not COVERED_FLIP_SPEED[0] <= abs(speed.value) <= COVERED_FLIP_SPEED[1]:
        return False
    spans = list(reading.mouths) + ([reading.tornado] if reading.tornado is not None else [])
    if not any(z.start - 2 <= x <= z.end + 2 for z in spans):
        return False
    ahead = speed.position(t)  # a run line only (a held speed after a stop was −211 / 775: replay)
    if ahead is None or not CURSOR_LEFT + BOUNCE_NEAR < ahead < CURSOR_RIGHT - BOUNCE_NEAR:
        return False  # near an end it may have turned
    if any(abs(w.centre - ahead) < BOUNCE_NEAR for w in reading.walls):
        return False
    # px behind where the run puts it (was multiplied by the speed itself, so
    # any read a pixel behind counted: 2K s53/s54 her swirl looks left out).
    off = (x - ahead) * (1.0 if speed.value > 0 else -1.0)
    on_mouth = any(z.start - 2 <= x <= z.end + 2 for z in reading.mouths)
    return off < -COVERED_FLIP_PX or (on_mouth and abs(off) > COVERED_MOUTH_PX)


# A hit holds the cursor where it landed, then it starts again from the left
# end 0.58 s after the key (LAP_RESTART_AFTER_HIT).  Hidden for two looks
# meanwhile (ink, 龍捲風), the held cursor was taken as running when it
# showed again: 4K s60-s69, 5 such keys on 芙拉薇亞 (planned on a sight 4-7
# px from the landing), none a hit, 3 MISS.
HELD_SECONDS = 0.56  # s from the key-down
HELD_PX = 20.0  # from where the key was to land


class Held:
    """Whether the cursor still stands where the last zone key landed."""

    def __init__(self):
        self.clear()

    def key(self, t: float, x: float | None) -> None:
        """A zone key went down at ``t`` and was to land at ``x``."""
        self.t, self.x = t, x

    def clear(self) -> None:
        """Seen to run on, or no key yet."""
        self.t, self.x = 0.0, None

    def holds(self, x: float, t: float) -> bool:
        if self.x is None:
            return False
        # Read under a 龍捲風 a held cursor wobbles by up to 18 px; one that
        # ran on is >100 px away by then.
        if not 0.0 <= t - self.t < HELD_SECONDS or abs(x - self.x) > HELD_PX:
            self.clear()
            return False
        return True


STANDS_RAN_PX = 40.0  # a cursor running on would be at least this far from the look


def still_stands(x: float, land: float | None, speed: float | None, since_land: float) -> bool:
    """Whether a cursor seen at ``x`` still stands where the key landed,
    though it seemed to move.

    Under a 龍捲風 the held cursor reads up to 18 px to and fro, and two such
    looks said "ran on, a MISS": the hold was forgotten and the next key was
    planned on the standing cursor (4K s76 f72 14.72 s: 967, 984 at a landing
    of 977, key, MISS).  4K s59-s76, 48 fights: 27 HIT/CRIT keys had such a
    look where a cursor running on would have been 57-268 px away."""
    if land is None or speed is None or abs(speed) < 100 or since_land <= 0.0 or abs(x - land) > HELD_PX:
        return False
    return abs(bounce(land, speed, since_land)[0] - x) > STANDS_RAN_PX


# 芙拉薇亞: the next look counts as at least this far off, so a key due within
# it is set now (and checked once more before it goes).  4K s73 f47 2.6 s: a
# yellow 0.09 s ahead, the next look expected in 0.032 s came after 0.075 with
# ink over the cursor, too late for the key; the lap docked 2 s.  Of 2271
# looks with a plan 16 % came over 0.01 s later than expected, 1 in 10 over
# 0.062 s.
HER_LOOK_GAP = 0.06  # s


def decide(
    reading: BarReading,
    speed: Speed,
    now: float,
    age: float,
    look_gap: float,
    delay: float = PRESS_DELAY,
    cycle: float = HIT_CYCLE,
    hurry: bool = False,
    since_press: float | None = None,
    fight_from: float | None = None,
    red_phase: "RedPhase | None" = None,
    shock: "ShockClock | None" = None,
    since_lap: float | None = None,
    model: "LapModel | None" = None,
    held: "Held | None" = None,
) -> Decision:
    """One look → what to do.  ``age``: how old the frame is (s);
    ``look_gap``: how long the next look takes (s); ``delay``: from sending a
    press to the game taking it (Timing); ``hurry``: a big fish behind
    pace (Pace), lone 12-15 px yellows are pressed too; ``since_press``: s
    since the last press (None: none yet); ``since_lap``: s on the
    game's lap clock (LapClock; None: as ``since_press``)."""
    if not reading.valid:
        return Decision("look", why="没有进度条")
    # The 龍捲風 shows only in the red phase (4K long1 芙拉薇亞: 67 of 67;
    # cursor red, 1.5x fast, 553-557 px/s): red, seen or not under it.
    red, sure = reading.red or reading.tornado is not None, False
    if red_phase is not None:
        red_phase.see(reading, now - age, fight_from)
        phase = red_phase.red(reading, now - age)
        if phase is not None:
            red, sure = phase, True
    # Only on 芙拉薇亞 (replay 12c2b490e: on 亞特 鋸鯊 it skipped the look that
    # pressed its mouth away, a good read 4 px off).
    flavia = speed.her = red_phase is not None and red_phase.armed
    if flavia:
        look_gap = max(look_gap, HER_LOOK_GAP)
    if held is not None and held.holds(reading.cursor, now - age) and flavia:
        return Decision("look", why=f"游标 {reading.cursor:.0f} 还停在上一下按中的地方，等它弹回左端")
    if flavia and speed.covered_skips < COVERED_FLIP_SKIPS and covered_flip(reading, speed, now - age, model):
        speed.covered_skips += 1
        return Decision("look", why=f"游标读在大嘴／龙卷风上（{reading.cursor:.0f}）、方向反了，这一眼不算")
    speed.covered_skips = 0
    fight_t = None if fight_from is None else now - age - fight_from
    if shock is not None and shock.seen and not flavia and fight_t is not None:
        # A fish seen slowing on the shock clock: the windows are its colour
        # (a new run at each start and end, the slow speed carried in them).
        red, sure = shock.inside(fight_t), True
    speed.add(reading.cursor, now - age, walls=reading.walls, red=red, sure=sure)
    model_v = None
    if flavia and model is not None:
        model_v = model.check(reading.cursor, now - age, speed.colour_speed(), speed.red)
        if speed.leg_line() is not None and flavia_yellow_sure(speed, speed.value, reading):
            model_v = None  # a run line from the looks: as measured
    if shock is not None and not flavia and fight_from is not None:
        sample = speed.recent()
        if sample is not None:
            shock.see(sample[0] - fight_from, sample[1], speed.base)
    shocky = speed.shocky or (shock is not None and shock.seen)
    decision = _decide(
        reading, speed, now, age, look_gap, delay, cycle, hurry, since_press, fight_from, flavia, shock, shocky,
        since_press if since_lap is None else since_lap, model_v,
    )
    if flavia:
        decision = yellow_behind(decision, reading, look_gap, delay)
    if (
        red_phase is not None
        and decision.action == "press_after"
        and red_phase.edge_between(now, now + decision.wait + delay)
    ):
        return Decision("look", kind=decision.kind, why=f"{decision.why}，但红框期快换了，换完再按")
    if (
        SHOCK_EDGES
        and not flavia
        and fight_from is not None
        and decision.action == "press_after"
        and shocky
        and shock_edge_between(now - fight_from, now - fight_from + decision.wait + delay, shock)
    ):
        return Decision("look", kind=decision.kind, why=f"{decision.why}，但电击变慢／变回快到了，换完再按")
    return decision


def _decide(
    reading: BarReading,
    speed: Speed,
    now: float,
    age: float,
    look_gap: float,
    delay: float,
    cycle: float,
    hurry: bool,
    since_press: float | None,
    fight_from: float | None,
    flavia: bool = False,
    shock: "ShockClock | None" = None,
    shocky: bool | None = None,
    since_lap: float | None = None,
    model_v: float | None = None,
) -> Decision:
    if since_lap is None:
        since_lap = since_press
    lone = RISKY_THIN if hurry else RISKY_YELLOW_WIDTH
    v = speed.value if model_v is None else model_v
    if abs(v) > MAX_SPEED:
        return Decision("remeasure", why=f"游标跳回（速度 {v:.0f}）")
    if flavia and abs(v) > FLAVIA_MAX_SPEED:
        return Decision("look", why=f"速度读成 {v:.0f}，比芙拉薇亚最快的还快，再看一眼")
    # The frame is ``age`` old: where the cursor is now, bounced off an end
    # (or a white block).
    left, right = bounds(reading, v)
    at = speed.position(now - age) if model_v is None else None
    if at is not None and abs(at - reading.cursor) <= LEG_MAX_OFF:
        reading = replace(reading, cursor=at)
    cursor_now, v = bounce(reading.cursor, v, age, left, right)
    if flavia and v > 0 and reading.mouths:
        # On her a 大嘴 pressed going right pops with no cost (2K 19 of 19):
        # no room kept from it beside a blue (flavia_blind.md: blues cut
        # narrow by it were let go).  Going left a press on it is a MISS or
        # FAIL (0 of 6 popped), so the room stays.  Other fish: unmeasured.
        reading = replace(reading, hazards=tuple(h for h in reading.hazards if not _is_mouth(h, reading.mouths)))
    if flavia and v > 0 and reading.hazards:
        # One not confirmed yet is as harmless to a key in the blue before it
        # (4K s72 f53 20.85-20.97 s: the cursor ran 75 px of a blue that a
        # new one touched, no key, the lap was lost).
        reading = replace(reading, hazards=tuple(h for h in reading.hazards if not MOUTH_WIDE[0] <= h.width <= MOUTH_WIDE[1]))
    seen = off_hazards(replace(reading, cursor=cursor_now))
    left, right = bounds(seen, v)
    if any(touching(w, cursor_now) for w in seen.walls) or any(touching(w, reading.cursor) for w in reading.walls):
        # Live 2K round 8 n224: the cursor on a block (961 on 955-964) turns
        # back now or a moment later; a press aimed past it was a MISS.
        return Decision("look", why=f"游标 {cursor_now:.0f} 正碰到白块")
    if not speed.known and model_v is None:
        # Speed (and so direction) not known yet: only a sure yellow now.
        kind = inside(seen, FIRST_LOOK_MARGIN, kinds=("yellow",))
        if kind:
            return Decision("press", kind=kind, why=f"游标 {cursor_now:.0f} 在{kind}里", send_x=None)
        return Decision("look", why="还在量游标速度")
    if abs(v) < STILL_SPEED:
        if since_press is not None and since_press < STILL_AFTER_PRESS:
            return Decision("look", why=f"游标停住（离上一下 {since_press:.2f} 秒，可能还是命中后的停顿）")
        if speed.count >= 4 and speed.span >= STILL_SPAN:
            kind = inside(seen, 4)
            if kind:
                return Decision("press", kind=kind, why=f"游标停在{kind}里")
        return Decision("look", why="还在量游标速度")
    safe = safe_only(seen, v, lone)
    shocky = SHOCK_WORTH and (speed.shocky if shocky is None else shocky) and not speed.red
    fight_t = None if fight_from is None else now - fight_from
    # Right after a hit a key landing before posthit_earliest may not count
    # (game v2.41.12): a zone part further on this run is taken instead; with
    # none, as before (the bounce would run past the lap).
    timed_yellow = not flavia or model_v is not None or flavia_yellow_sure(speed, v, reading)
    late = None
    earliest = posthit_earliest(cursor_now, v, since_press)
    if flavia and earliest is not None:
        first = plan(
            seen, v, left, right, cycle=cycle, lone=lone, shocky=shocky, fight_t=fight_t, marks=False, clock=shock,
            deadline=lap_deadline(since_lap), timed_yellow=timed_yellow,
        )
        if first is not None and first.kind == "yellow" and cursor_now < first.target < earliest:
            earliest = None
    if earliest is not None and cursor_now + v * delay < earliest:
        late = plan(
            seen, v, left, right, cycle=cycle, lone=lone, shocky=shocky, fight_t=fight_t, marks=not flavia, clock=shock,
            deadline=lap_deadline(since_lap), earliest=earliest, timed_yellow=timed_yellow,
        )
        if late is not None and not (cursor_now < late.target and late.wait <= (right - cursor_now) / v):
            late = None
    if late is None and lands_in(safe, v, "yellow", delay):
        return Decision("press", kind="yellow", why=f"游标 {cursor_now:.0f} 进了yellow", speed=v, send_x=cursor_now)
    hold = land_hold(seen, v, delay) if HOLD_ENABLED and late is None else None
    if hold is not None:
        land = cursor_now + v * delay
        return Decision(
            "press", kind="green", why=f"游标 {cursor_now:.0f} 进了绿区，按住", speed=v, send_x=cursor_now,
            hold=hold_seconds(hold, v, land), release_x=hold_release(hold, v),
        )
    p = late or plan(
        seen, v, left, right, cycle=cycle, lone=lone, shocky=shocky, fight_t=fight_t, marks=not flavia, clock=shock,
        deadline=lap_deadline(since_lap), timed_yellow=timed_yellow,
    )
    mouth = mouth_plan(seen, v, left, right, flavia=flavia)
    if mouth is not None and not mouth_speed_ok(speed, v, mouth.wait, flavia):
        mouth = None
    if (
        flavia
        and mouth is not None
        and (p is None or mouth.wait + FLAVIA_MOUTH_GAP <= p.wait)
        and (earliest is None or cursor_now + v * mouth.wait >= earliest)
    ):
        return _towards(mouth, max(look_gap, MOUTH_COMMIT - delay), delay, v, cursor_now)
    soon = yellow_worth(safe, v, cycle=cycle)
    if shocky and p is not None and shock_ahead(fight_t, p.wait, shock):
        soon = min(soon, MARK_YELLOW_WORTH)
    if p is not None and p.kind in ("yellow", "green") and p.wait <= soon:
        # A crit is coming soon: let this blue pass for it (double damage).
        return _towards(p, lap_look_gap(p, look_gap, delay, since_lap, flavia), delay, v, cursor_now)
    if late is None and lands_in(seen, v, "blue", delay):
        return Decision("press", kind="blue", why=f"游标 {cursor_now:.0f} 在blue里", speed=v, send_x=cursor_now)
    if late is None and p is not None and p.kind == "yellow" and risky(min(seen.yellow, key=lambda z: abs(z.centre - p.target)), v, seen.blue, lone):
        # Nothing else on this lap: the thin yellow beats a FAIL.
        if lands_in(seen, v, "yellow", delay):
            return Decision("press", kind="yellow", why=f"游标 {cursor_now:.0f} 进了细黄", speed=v, send_x=cursor_now)
    if mouth is not None and (p is None or mouth.wait + MOUTH_POP_GAP <= p.wait):
        return _towards(mouth, max(look_gap, MOUTH_COMMIT - delay), delay, v, cursor_now)
    if flavia and p is None and late is None and lands_in(seen, v, "yellow", delay):
        # Nothing ahead to plan on, and the key lands in a lone yellow the
        # cursor is in now (2K s53 芙拉薇亞 f83 4.89-5.06 s: through the only
        # yellow 1149-1181 at 1185 → 1150 with 「前面没有能按的区」, no press
        # for 5.7 s): the yellow beats a FAIL.
        return Decision("press", kind="yellow", why=f"游标 {cursor_now:.0f} 进了单独的黄", speed=v, send_x=cursor_now)
    if p is None:
        return Decision("look", why="前面没有能按的区")
    return _towards(p, lap_look_gap(p, look_gap, delay, since_lap, flavia), delay, v, cursor_now)


# 芙拉薇亞's blues with a yellow close behind (4K s58-s68, 20 fights, keys
# with the cursor in sight): landing under 8 px from the blue's far edge, a
# yellow 18-60 px further on, MISS 6 of 9; her timed yellows MISS 3 of 134
# (1 of 40 at 480+ px/s).  The yellow does not shrink and pays double.
TAIL_ROOM = 8.0  # px left to the blue's far edge where the key lands
TAIL_YELLOW_NEAR, TAIL_YELLOW_FAR = 18.0, 60.0  # px from there to the yellow's centre
TAIL_YELLOW_WIDTH = 20.0


def yellow_behind(decision: "Decision", reading: BarReading, look_gap: float, delay: float = PRESS_DELAY) -> "Decision":
    """``decision``, or the yellow close behind its blue when the key would
    land on the blue's last TAIL_ROOM px (or past it)."""
    if decision.kind != "blue" or decision.action not in ("press", "press_after") or not decision.speed or decision.send_x is None:
        return decision
    v, way = decision.speed, 1.0 if decision.speed > 0 else -1.0
    land = decision.send_x + v * delay
    seen = off_hazards(reading)
    if not seen.blue:
        return decision
    blue = min(seen.blue, key=lambda z: max(z.start - land, land - z.end, 0.0))
    far = (blue.end if way > 0 else blue.start) - way * SHRINK_SPEED * (decision.wait + delay)
    if (far - land) * way >= TAIL_ROOM:
        return decision
    behind = [
        z for z in seen.yellow
        if z.width >= TAIL_YELLOW_WIDTH and TAIL_YELLOW_NEAR <= (z.centre - land) * way <= TAIL_YELLOW_FAR
    ]
    if not behind:
        return decision
    yellow = min(behind, key=lambda z: abs(z.centre - land))
    cursor_now = decision.send_x - v * decision.wait
    wait = (yellow.centre - cursor_now) / v
    return _towards(Plan("yellow", yellow.centre, wait, slack=_slack(yellow, yellow.centre, v)), look_gap, delay, v, cursor_now)


def _towards(p: Plan, look_gap: float, delay: float = PRESS_DELAY, v: float = 0.0, x: float = 0.0) -> Decision:
    if p.wait > delay + look_gap:
        return Decision("look", kind=p.kind, wait=p.wait, why=f"{p.wait:.2f}s 后到{p.kind}", planned=True)
    if p.slack is not None and delay - p.wait > p.slack:
        # Already too close: the key would land past the zone.
        return Decision("look", kind=p.kind, wait=p.wait, why=f"来不及按{p.kind}")
    wait = max(0.0, p.wait - delay)
    return Decision(
        "press_after", kind=p.kind, wait=wait, why=f"{p.wait:.2f}s 后到{p.kind}", speed=v, send_x=x + v * wait,
        hold=p.hold, slack=p.slack, release_x=p.release_x,
    )


# 游标看不到 (live 4K 2026-12-09): a fish skill hides the cursor for up to
# ~3 s (寒霜海峡 裸海蝶, right after a hit: a whole lap with no press = FAIL,
# 2 s), the purple shells hide it for ~0.3 s each pass (亞特蘭蒂斯).  The
# cursor keeps running at its speed, bouncing at the ends (a red cursor hid
# behind a shell at 806, 182 px/s, came out 0.41 s later at 881; worked
# out 880).  So an unseen cursor is followed from where it was last seen,
# or from the left end when the bar's zones jump to a new layout (a hit's
# throw-back or a lap's end start it there, running right), for GHOST_MAX
# at most, and pressed once (a MISS costs 3 s, more than the FAIL it saves)
# only well inside a zone: the room grows with the time it has not been seen.
GHOST_MAX = 1.5
GHOST_MIN_SPEED = 100.0
GHOST_ROOM = 20.0  # px kept from a zone's edges
GHOST_DRIFT = 0.04  # of the distance run since the last sight, more room
GHOST_DEPTH = 0.25  # of a zone's width kept from its edges
LAYOUT_JUMP = 10.0  # px a zone edge moves in one look: a new layout


def bounce(x: float, v: float, seconds: float, left=CURSOR_LEFT, right=CURSOR_RIGHT) -> tuple[float, float]:
    """Where a cursor at ``x`` running ``v`` is ``seconds`` later, and its
    speed then (bouncing off the ends)."""
    span = right - left
    if span <= 0:
        return x, v
    p = (x - left) + v * seconds
    period = 2 * span
    p %= period
    # Unfolded, the first span runs right and the second back left; a
    # cursor running left goes through them the other way.
    sign = 1.0 if v >= 0 else -1.0
    if p <= span:
        return left + p, sign * abs(v)
    return right - (p - span), -sign * abs(v)


# 4K s58-s61 芙拉薇亞 (diag long4k WHY_NO_PRESS_s58-s61.md, 10 fights, 38
# laps that ended in a FAIL): the cursor was hidden under ink / her 龍捲風
# a moment, the speed was wiped, and the 0.1-0.2 s spent measuring it again
# (「还在量游标速度」, 「速度读成 743…再看一眼」, 「游标跳回」) let the yellow
# right ahead go by.  Yet every lap is known from its start: the cursor
# leaves the left end running right 0.57-0.59 s after a HIT/CRIT key goes
# down, or as the FAIL shows (±0.02 s), at this fish's speed for its colour
# (white 366-372, red 534-564 px/s, the same in all 10 fights); bounced off
# the ends, 27 of the 38 laps had a zone it put the cursor in, 16 of the 18
# that could be checked right (error mostly 2-13 px).  So 芙拉薇亞's speed
# comes from this model whenever a sight agrees with it and the looks give
# no run line yet.
LAP_RESTART_AFTER_HIT = 0.58  # s from a HIT/CRIT key-down to the cursor leaving the left end
# Measured again on the live sights of 416 laps (4K s58-s73): median 0.55 s
# (80 % within 0.52-0.58), the same after HIT and CRITICAL, red and white.
# From 0.58 s a lap not seen yet was worked out 11 px (white) / 16 px (red)
# behind, half a yellow.
LAP_YOUNG = 0.9  # s a lap never ends before
LAP_YOUNG_SIGHT = 0.3  # s old the sight may be
REACH_EARLY = 0.15  # s a lap may begin before LAP_MODEL_START
LAP_HELD_PX = 100.0  # px from the left end: a cursor beyond is not thrown back yet
LAP_MODEL_START = 0.55  # s from the key-down to the lap the model follows
MODEL_MATCH_PX = 30.0  # px a sight may be off the model and still agree (re-anchored there)
# Her speeds when this fish's own runs are not measured yet (4K s58-s61,
# 10 fights; 4K 1920x1080 clone: white 366-372, red 534-564).
FLAVIA_WHITE, FLAVIA_RED = 369.0, 549.0  # px/s
MODEL_PAIR_PX = 9.0  # px two sights may be off her speed and still start the model
MODEL_BLIND_MAX = 0.9  # s since the last sight / the lap's start a hidden cursor is pressed for
MODEL_YELLOW_MIN, MODEL_BLUE_MIN = 22.0, 28.0  # px
# Another look at a hidden cursor tells nothing new: the key is set a little
# earlier than the last one that would do.  s69 f52 12.91 s: 0.004 s too
# early by the usual gap, the next look came 0.07 s later, too late.
MODEL_BLIND_EARLY = 0.04  # s on top of the look gap
START_AHEAD = 0.1  # s the worked-out start of a lap may be later than a running sight
MODEL_MAX = 2.4  # s from its last anchor a model is followed


# A blue only shrinks, yet under a 龍捲風 or its red glow one look can read
# it up to 60 px longer: 3 of the 4 keys on 芙拉薇亞 planned on such a part
# missed (4K s64 f50, s69 f52, s71 f16; the looks after read it short
# again).  In the red phase the new part counts from the second look on.
BLUE_GROWN = 12.0  # px an edge jumps out
BLUE_SAME = 8.0  # px the other edge may be off
BLUE_LOOK_GAP = 0.15  # s between two looks that are compared


class GrownBlue:
    """The blues of the look before, against one that jumps out."""

    def __init__(self):
        self.clear()

    def clear(self) -> None:
        self._blue, self._at = (), None

    def update(self, reading: BarReading, t: float) -> BarReading:
        before, at = self._blue, self._at
        self._blue, self._at = reading.blue, t
        red = reading.red or reading.rim or reading.rim_low or reading.tornado is not None
        if not red or at is None or t - at > BLUE_LOOK_GAP:
            return reading
        blue = []
        for zone in reading.blue:
            start, end = zone.start, zone.end
            for old in before:
                if abs(old.end - zone.end) <= BLUE_SAME and zone.start < old.start - BLUE_GROWN:
                    start = old.start
                elif abs(old.start - zone.start) <= BLUE_SAME and zone.end > old.end + BLUE_GROWN:
                    end = old.end
            blue.append(zone if (start, end) == (zone.start, zone.end) else Zone(start, end))
        blue = tuple(blue)
        return reading if blue == tuple(reading.blue) else replace(reading, blue=blue)


class LapModel:
    """The cursor worked out over a lap from its start (see above)."""

    def __init__(self):
        self.x: float | None = None
        self.v = 0.0
        self.t = 0.0
        self.confirmed = False  # a sight agreed with it this lap
        self.odd = None  # (x, t) of the last sight that did not fit
        self.seen = 0.0  # its last sight, or the lap's start

    def start(self, t: float, speed: float | None) -> None:
        """A lap begins: from the left end, running right."""
        if speed is None or not GHOST_MIN_SPEED <= abs(speed) <= MAX_SPEED:
            self.forget()
            return
        self.x, self.v, self.t, self.confirmed = CURSOR_LEFT, abs(speed), t, False
        self.seen = t

    def young(self, now: float) -> bool:
        """芙拉薇亞: this lap cannot have ended yet.  There and back takes
        her cursor 1.7 s or more, a lap 1.2-1.3 s: seen running right it is
        on its first way, and how far it is tells the lap's age.  4K s75 f58
        22.0 s: a lap seen five times, at 899 last, was started again from
        the left end 0.05 s later; the next hidden key went 0.1 s early, MISS."""
        if self.x is None or not self.confirmed or self.v <= 0 or not 0.0 <= now - self.seen <= LAP_YOUNG_SIGHT:
            return False
        return (self.x - CURSOR_LEFT) / self.v + now - self.t < LAP_YOUNG

    def thrown_back(self, x: float, t: float, red: bool) -> None:
        """A hit threw the cursor back and it was seen at ``x``: the lap is
        followed from that sight, not from the start worked out.  4K s73 f41
        5.16 s: seen at 801, worked out 45 px behind it, MISS."""
        self.x, self.v, self.t, self.confirmed = x, FLAVIA_RED if red else FLAVIA_WHITE, t, True
        self.seen = t

    def anchor(self, x: float, v: float | None, t: float) -> None:
        """Running on from a sight (a MISS: no new lap)."""
        if v is None or not GHOST_MIN_SPEED <= abs(v) <= MAX_SPEED:
            self.forget()
            return
        self.x, self.v, self.t, self.confirmed = x, v, t, False

    def run_on(self, x: float | None, v: float | None, t: float) -> None:
        """A key on a 大嘴 leaves the cursor alone (4K s58-s68, 45 keys: the
        first sight within 0.4 s after, 34 of 39 within 30 px of running
        straight on, median 5): the lap is followed on, or from the last
        sight (``x`` at ``t``) when it was not.  Forgotten at each such key,
        a cursor hidden next was not worked out (s68 f39 8.4-9.4 s: 2 s)."""
        # A start still ahead of a sight that runs was worked out from a key
        # that was no hit (s71 f16 12:23:19: the lap had just ended itself;
        # the next hidden key went 260 px off).
        if x is not None and (self.x is None or self.t > t + START_AHEAD):
            self.anchor(x, v, t)
            self.seen = t

    def forget(self) -> None:
        self.x = None
        self.confirmed = False

    def where(self, t: float) -> tuple[float, float] | None:
        if self.x is None or not -0.05 <= t - self.t <= MODEL_MAX:
            return None
        return bounce(self.x, self.v, max(0.0, t - self.t))

    def turn(self, red: bool, now: float, onset: float | None = None, ended: float | None = None) -> None:
        """The cursor is hidden and the bar shows the other colour: on at
        that colour's speed from when it really turned.  Into red that is
        RED_SPEED_LEAD before the rim was first seen lit (``onset``); out of
        red it turns with the rim, at ``ended`` by her clock.  A lap begun
        hidden after a hit in red ran on at the red speed up to the first
        look, 0.15-0.17 s, though the phase had ended while the hit held the
        cursor (4K s79 f62 16.7 s, f75 8.5 s: 30-40 px ahead, MISS both)."""
        size = FLAVIA_RED if red else FLAVIA_WHITE
        if self.x is None or abs(abs(self.v) - size) <= 90.0:
            return
        if now <= self.t:
            # The lap is yet to begin: worked backwards from its start it was
            # thrown off the left end and ran the other way (4K s79 f91
            # 5.31 s: −549, 10 ms before the start).
            self.v = math.copysign(size, self.v)
            return
        edge = onset - RED_SPEED_LEAD if red and onset is not None and now - onset <= RED_TURN_FRESH else now
        if not red and ended is not None and now - ended <= RED_ENDED_FRESH:
            edge = ended
        edge = min(max(edge, self.t), now)
        x, v = bounce(self.x, self.v, edge - self.t)
        self.x, self.v, self.t = x, math.copysign(size, v), edge

    def check(self, x: float, t: float, colour_speed: float | None, red: bool = False) -> float | None:
        """A sight at ``t``: the model's speed (signed, for the colour seen
        now) when it agrees, re-anchored there.  4K s58-s61 replay: a lap
        that turned colour drifted past MODEL_MATCH_PX and was dropped for
        good (59_056 21.16, 60_031 13.69, 61_009 4.54): anywhere between the
        two speeds' places fits, and one that does not is kept aside: two
        sights in a row at her speed start the model again there."""
        size = colour_speed if colour_speed is not None and GHOST_MIN_SPEED <= colour_speed <= MAX_SPEED else (FLAVIA_RED if red else FLAVIA_WHITE)
        last, self.odd = self.odd, None
        at = self.where(t)
        if at is not None:
            # The colour may have changed since the anchor: anywhere between
            # the two speeds' places fits.
            spots = [bounce(self.x, math.copysign(w, self.v), max(0.0, t - self.t)) for w in (abs(self.v), size)]
            lo, hi = min(p[0] for p in spots), max(p[0] for p in spots)
            if lo - MODEL_MATCH_PX <= x <= hi + MODEL_MATCH_PX:
                way = min(spots, key=lambda p: abs(p[0] - x))[1]
                v = math.copysign(size, way)
                self.x, self.v, self.t, self.confirmed = x, v, t, True; self.seen = t
                return v
        if last is not None and 0.015 <= t - last[1] <= 0.3:
            # Two sights that run at her speed: the model starts again there.
            for way in (1.0, -1.0):
                p, v = bounce(last[0], way * size, t - last[1])
                if abs(p - x) <= MODEL_PAIR_PX and abs(x - last[0]) > 4.0:
                    self.x, self.v, self.t, self.confirmed = x, v, t, True; self.seen = t
                    return v
        self.odd = (x, t)
        return None


# 4K s58-s65, 20 芙拉薇亞 fights: the cursor runs at the red speed 0.09-0.14 s
# before the rim is seen lit (the 5 best sampled of 18 onsets), and at the
# white one with the rim's end (0.00-0.02 s).  Turned only at the look, the
# model was 20-30 px behind: all 3 MISS of ~34 hidden keys (s64 f26, s65 f79
# twice, 7.8 s lost there) came within 0.4 s of a red onset.
RED_SPEED_LEAD = 0.1
# An onset up to this old is this red phase's (RED_LENGTH 3.80 s).  At 0.6 s a
# lap begun inside the phase at the white speed was taken as turning at the
# look: 0.1 s too slow, 18 px (4K s73 f41 5.16 s, MISS).
RED_TURN_FRESH = 3.9  # s
RED_ENDED_FRESH = 3.9  # s: the same, for the white speed after a phase's end


def reached_after_hit(x: float, red: bool, since_press: float) -> bool:
    """Whether 芙拉薇亞's cursor can be at ``x`` again ``since_press`` s after
    the key that hit (held LAP_MODEL_START s, REACH_EARLY less at most).
    4K s75 f51 8.75 s: a 大嘴 fading away read as a cursor at 870, 0.28 s
    after the key with the cursor still held at 928; the lap was followed
    from there, the next hidden key went about 0.25 s early, MISS."""
    ran = since_press - LAP_MODEL_START + REACH_EARLY
    return x <= CURSOR_LEFT + (FLAVIA_RED if red else FLAVIA_WHITE) * ran


def lap_from(cursor: float | None, now: float, pressed_at: float | None) -> float:
    """When the lap whose new zones are seen ``now`` begins.  A hit lays the
    zones out at once and holds the cursor till LAP_MODEL_START after the key:
    with the cursor still standing out on the bar the lap is yet to begin.
    4K s74 f52 14.1 s: taken as begun 0.18 s early, the next hidden key 95 px
    short, MISS."""
    if pressed_at is None or cursor is None or cursor < CURSOR_LEFT + LAP_HELD_PX:
        return now
    return max(now, pressed_at + LAP_MODEL_START)


def model_leads(model: "LapModel", ghost: Ghost, now: float) -> bool:
    """芙拉薇亞, cursor hidden: the ghost is to follow the lap model.  When
    the model agreed with a sight this lap, or when neither has seen it yet:
    the ghost then starts from the left end at the last lap's speed, the model
    at the colour's (4K s73 f65 10.1 s: 546 px/s kept on a white lap, the key
    came before the blue, MISS; 193 cm left)."""
    if model.x is None or model.where(now) is None:
        return False
    return model.confirmed or ghost.x == CURSOR_LEFT


def _run_with_turn(model: "LapModel", now: float, turn: float | None) -> tuple[float, float, float | None, float]:
    """The hidden cursor at ``now``: where, its speed, and when (s from now)
    it changes to which speed (None: no change to come).  4K s76 f101 12.2
    s: hidden from 11.76 on a white lap, red from 12.08; the key worked out
    at the white speed landed 30 px on, past the blue, MISS."""
    x, v = model.where(now)
    if turn is None:
        return x, v, None, v
    size = FLAVIA_WHITE if abs(model.v) > (FLAVIA_WHITE + FLAVIA_RED) / 2 else FLAVIA_RED
    if turn > now:
        return x, v, turn - now, size
    turn = max(turn, model.t)
    x, v = bounce(model.x, model.v, turn - model.t)
    x, v = bounce(x, math.copysign(size, v), now - turn)
    return x, v, None, v


def model_blind(
    reading: BarReading, model: "LapModel", now: float, delay: float, look_gap: float, onset: float | None = None,
    phase: "RedPhase | None" = None,
) -> "Decision | None":
    """芙拉薇亞 with the cursor hidden: the key timed for the middle of the
    next zone the lap model runs it into, when that comes before another look
    would (a lone 32 px yellow never has the 20 px a side ``blind`` keeps)."""
    if model.x is None:
        return None
    if model.where(now) is None:
        return None
    # The frame may have turned red / white while it was hidden.
    red = phase.red(reading, now) if phase is not None else None
    if red is None:
        red = bool(reading.rim) or bool(reading.rim_low) or reading.tornado is not None
    model.turn(red, now, onset, None if phase is None else phase.ended(now))
    if model.where(now) is None:
        return None
    if now - model.seen > MODEL_BLIND_MAX:
        return None
    turn = None if phase is None else phase.turns(model.t, abs(model.v) > (FLAVIA_WHITE + FLAVIA_RED) / 2)
    x, v, turn_in, size = _run_with_turn(model, now, turn)
    at = (x, v)
    best = None
    for kind, zones, least in (("yellow", reading.yellow, MODEL_YELLOW_MIN), ("blue", reading.blue, MODEL_BLUE_MIN)):
        for z in zones:
            if z.width < least or any(h.start - 8 <= z.centre <= h.end + 8 for h in reading.hazards):
                continue
            wait = travel_time(at[0], z.centre, at[1])
            if turn_in is not None and (wait is None or wait > turn_in):
                x, v = bounce(at[0], at[1], turn_in)
                rest = travel_time(x, z.centre, math.copysign(size, v))
                wait = None if rest is None else turn_in + rest
            if wait is None or wait < delay - 0.01 or wait - delay > look_gap + MODEL_BLIND_EARLY:
                continue
            if best is None or wait < best[0]:
                best = (wait, kind, z)
    if best is None:
        return None
    wait, kind, z = best
    return Decision(
        "press_after", kind=kind, wait=max(0.0, wait - delay), speed=at[1], send_x=z.centre - at[1] * delay,
        why=f"游标看不到，照这一圈推算 {wait:.2f}s 后到{kind}中间 {z.centre:.0f}",
    )


LAP_YELLOW_LOOKS = 3  # sights of it before it counts
LAP_YELLOW_JOIN = 12.0  # px between two parts of one
LAP_YELLOW_WIDTH = 24.0  # px taken round the middle of a part (a yellow is 26-33)
LAP_YELLOW_MAX = 36.0  # px: wider is not one
LAP_YELLOW_KEEP = 1.0  # s unseen, while something covers it
LAP_YELLOW_CURSOR = 12.0  # px round the cursor: its own glow
LAP_YELLOW_GONE = 2  # looks at its bare place without it


class LapYellows:
    """芙拉薇亞's yellows over a lap.  A yellow neither moves nor shrinks: its
    parts, read or showing through the ink (bar._peeks), are put together
    and kept while the ink, the 龍捲風 or the cursor covers it."""

    def __init__(self):
        self.clear()

    def clear(self) -> None:
        self._kept: list[list] = []  # [start, end, sights, last seen, looks gone]

    def update(self, reading: BarReading, t: float) -> BarReading:
        x = reading.cursor
        seen = set()
        for part, read in [(z, True) for z in reading.yellow] + [(z, False) for z in reading.peeks]:
            near = x is not None and part.start - LAP_YELLOW_CURSOR <= x <= part.end + LAP_YELLOW_CURSOR
            if part.width > LAP_YELLOW_MAX or near and (not read or part.width < LAP_YELLOW_CURSOR):
                continue
            for i, kept in enumerate(self._kept):
                start, end = min(kept[0], part.start), max(kept[1], part.end)
                if part.start <= kept[1] + LAP_YELLOW_JOIN and kept[0] <= part.end + LAP_YELLOW_JOIN and end - start <= LAP_YELLOW_MAX:
                    kept[0], kept[1] = start, end
                    break
            else:
                i = len(self._kept)
                self._kept.append([part.start, part.end, 0, t, 0])
            if i not in seen:
                seen.add(i)
                self._kept[i][2] += 1
                self._kept[i][3], self._kept[i][4] = t, 0
        covers = reading.ink + reading.hazards + ((reading.tornado,) if reading.tornado is not None else ())
        for i, kept in enumerate(self._kept):
            bare = not any(c.start - 4 <= kept[1] and kept[0] <= c.end + 4 for c in covers)
            if i not in seen and bare and x is not None and not kept[0] - 20 <= x <= kept[1] + 20:
                kept[4] += 1
        self._kept = [k for k in self._kept if k[4] < LAP_YELLOW_GONE and t - k[3] <= LAP_YELLOW_KEEP]
        yellow = list(reading.yellow)
        for start, end, sights, _t, _gone in self._kept:
            if sights < LAP_YELLOW_LOOKS:
                continue
            if end - start < LAP_YELLOW_WIDTH:
                middle = (start + end) / 2
                start, end = middle - LAP_YELLOW_WIDTH / 2, middle + LAP_YELLOW_WIDTH / 2
            if any(z.start < end and start < z.end and z.width >= end - start - 2 for z in yellow):
                continue  # read whole
            if any(g.start < end and start < g.end for g in reading.green + reading.mouths):
                continue
            yellow = [z for z in yellow if not (z.start < end and start < z.end)]
            yellow.append(Zone(start, end))
        if len(yellow) == len(reading.yellow) and all(a == b for a, b in zip(yellow, reading.yellow)):
            return reading
        yellow = tuple(sorted(yellow, key=lambda z: z.start))
        return replace(reading, yellow=yellow, blue=subtract(reading.blue, yellow))


@dataclass
class Ghost:
    """The cursor's last sight, to follow it while it cannot be seen."""

    x: float | None = None
    v: float = 0.0
    t: float = 0.0
    pressed: bool = False
    speed: float = 0.0  # last |speed| measured (kept over anchors)

    def see(self, x: float, v: float, t: float) -> None:
        if abs(v) < GHOST_MIN_SPEED or abs(v) > MAX_SPEED:
            return
        self.x, self.v, self.t, self.pressed = x, v, t, False
        self.speed = abs(v)

    def restart(self, t: float) -> bool:
        """The layout jumped: the cursor starts again at the left end."""
        if self.speed < GHOST_MIN_SPEED:
            return False
        self.x, self.v, self.t, self.pressed = CURSOR_LEFT, self.speed, t, False
        return True

    def forget(self) -> None:
        self.x = None

    def new_lap(self) -> None:
        """A key landed and a new lap began: one key while hidden is for one
        lap.  4K s73 f65 4.4 s: the next lap was hidden from its start, the
        mark of the key before stayed and no key could go all lap, FAIL."""
        self.x, self.pressed = None, False

    def straight(self, t: float) -> bool:
        """It has not turned at an end since the last sight (by ``t``)."""
        at = self.where(t)
        return at is not None and (at[1] > 0) == (self.v > 0)

    def where(self, t: float) -> tuple[float, float] | None:
        if self.x is None or not 0 <= t - self.t <= GHOST_MAX:
            return None
        return bounce(self.x, self.v, t - self.t)


# 细黄条 (live 2K round 7): as the cursor comes up to a lone yellow it covers
# part of it, and a 22 px line read 6-15 px: under RISKY_YELLOW_WIDTH, so it
# was let pass (9 times, 2 of them FAILs).  A yellow never shrinks, so within
# a lap each one is taken as wide as it was ever read.
YELLOW_MEMORY_SECONDS = 0.3  # a yellow not seen this long is forgotten
YELLOW_NEW_LOOKS = 2  # looks into a lap after which a yellow new by the cursor is not taken
YELLOW_CLEAN_ROOM = 30.0  # px from the cursor a yellow reads as it is (lightning ~25 px)


class YellowMemory:
    """Each yellow on the bar this lap as it was read with the cursor away.

    A yellow does not change within a lap, but near the cursor it reads
    wrong both ways: the cursor covers part of it (narrower), and the gold
    frame's red cursor throws yellow lightning that joins it (wider: live
    2K round 9b n160, yellow 1129-1163 read 1099-1163, the press went early,
    a 4600 cm fish got away 125 cm short).  So near the cursor the reading
    from the cursor away is used; with none (the cursor near since it
    showed) the widest reading this lap, as before."""

    def __init__(self):
        self._zones: list[tuple[float, float, float, bool]] = []  # start, end, last seen, read away
        self._looks = 0  # looks since the lap (or the memory) began

    def clear(self) -> None:
        self._zones.clear()
        self._looks = 0

    def see_hidden(self, reading: BarReading, now: float) -> None:
        """A look with the cursor hidden (墨水, 龍捲風): its yellows are still
        on the bar.  4K s58-s59 芙拉薇亞: hidden over YELLOW_MEMORY_SECONDS
        the memory dropped them, the cursor came out beside one and it was
        taken for the lightning (3 of 6 fights, a 2 s dock after each).
        Kept as read near the cursor (not clean), so a reading from the
        cursor away still wins."""
        if reading.cursor is not None:
            return
        kept = [z for z in self._zones if now - z[2] <= YELLOW_MEMORY_SECONDS]
        for zone in reading.yellow:
            overlap = [z for z in kept if z[0] <= zone.end and zone.start <= z[1]]
            if overlap:
                kept = [z for z in kept if z not in overlap] + [(z[0], z[1], now, z[3]) for z in overlap]
            else:
                kept.append((zone.start, zone.end, now, False))
        self._zones = kept

    def widen(self, reading: BarReading, now: float) -> BarReading:
        kept = [z for z in self._zones if now - z[2] <= YELLOW_MEMORY_SECONDS]
        x = reading.cursor
        self._looks += 1
        out = []
        for zone in reading.yellow:
            start, end = zone.start, zone.end
            near = x is not None and start - YELLOW_CLEAN_ROOM <= x <= end + YELLOW_CLEAN_ROOM
            overlap = [z for z in kept if z[0] <= end and start <= z[1]]
            rest = [z for z in kept if z not in overlap]
            clean = [z for z in overlap if z[3]]
            if near and not overlap and self._looks > YELLOW_NEW_LOOKS:
                # A yellow that shows up beside the cursor where none was
                # this lap is its lightning (round 9d n167: 962-977 at the
                # cursor 968, no yellow there; pressed, MISS).
                continue
            if not near:
                entry = (start, end, now, True)
            elif clean:
                best = max(clean, key=lambda z: z[2])
                entry = (best[0], best[1], now, True)
            else:
                for a, b, _t, _c in overlap:
                    start, end = min(start, a), max(end, b)
                entry = (start, end, now, False)
            kept = rest + [entry]
            out.append(Zone(entry[0], entry[1]))
        self._zones = kept
        if len(out) == len(reading.yellow) and all(a.start == b.start and a.end == b.end for a, b in zip(out, reading.yellow)):
            return reading
        return replace(reading, yellow=tuple(out))


def layout_jumped(before: BarReading | None, after: BarReading) -> bool:
    """The zones moved to a new place in one look (not the slow shrink)."""
    if before is None:
        return False

    def edges(r: BarReading) -> list[float]:
        return sorted([z.start for z in r.yellow] + [z.end for z in r.yellow])

    a, b = edges(before), edges(after)
    if a and b and len(a) == len(b):
        return any(abs(x - y) > LAYOUT_JUMP for x, y in zip(a, b))
    if bool(a) != bool(b):
        return False  # a yellow came or went: not enough to tell
    blues_a = sorted(z.start for z in before.blue)
    blues_b = sorted(z.start for z in after.blue)
    if blues_a and blues_b and len(blues_a) == len(blues_b):
        # A blue's left edge only creeps right as it shrinks.
        return any(y < x - LAYOUT_JUMP or y > x + 3 * LAYOUT_JUMP for x, y in zip(blues_a, blues_b))
    return False


GHOST_HAZARD_ROOM = 60.0  # px around a 别按 thing where a hidden cursor is not pressed for


# 墨水 / 龍捲風 / 大嘴 (4K long1 天空 芙拉薇亞 6100 cm, 3 of 3 lost): the
# cursor was unread in 34-47 % of the frames, for 0.1-0.4 s at a time, often
# right while it crossed a blue or a yellow; the press above, only when a
# look happens to fall deep inside a zone with 20 px kept from its edges,
# let those laps go (FAIL).  Right after a sight the worked-out place is
# off by the reading (±5 px) and the frame's age (±15 ms) only, as in a
# seen press, so a short hide keeps GHOST_ROOM_NEAR, growing with the run;
# the press is timed for the zone's middle like a seen one (a wait of at
# most the next look), not left to where a look falls.
# Hidden for one look only, the next look is as good (4K replay 天空 f2: a
# 0.03 s hide, the timed press took a blue where the tool went on to a CRIT).
BLIND_TIMED_AFTER = 0.06  # s since the last sight
# Off: live 4K H1 天空 (75dde1ab1) 10 timed blind presses = 4 HIT/CRIT, 3 MISS,
# 3 not judged, on 4 of the 11 fish lost (the old rule, a look deep inside a
# zone: 5 of 5 hit).  The worked-out place under a 龍捲風 / ink is not good
# enough to time a press for a zone's middle.
# Back on for wide blues only: 2K s13-s32 芙拉薇亞 (diag long2k2
# flavia_blind.md) a press timed from the worked-out place would have landed
# in 19 of 20 blues ≥30 px hidden ≤0.6 s (yellows 15 of 35); the worked-out
# place drifts ~16 px after 0.1 s hidden, ~52 px after 0.5-0.8 s.  Most
# unseen laps there ended in the 2 s no-press penalty (flavia_lapreplay:
# 52 of 94 had the press planned, then the cursor went unseen).
BLIND_TIMED = True
BLIND_TIMED_KINDS = ("blue",)
BLIND_TIMED_MIN_WIDTH = 30.0  # px (the blue where the press lands)
BLIND_TIMED_MAX_HIDDEN = 0.6  # s from the last sight to the press landing
GHOST_ROOM_NEAR = 8.0  # px kept from a zone's edges right after the last sight (a seen press on a 29 px yellow keeps 14)


def blind(reading: BarReading, ghost: Ghost, now: float, delay: float = PRESS_DELAY, look_gap: float = 0.0) -> Decision | None:
    """A press for an unseen cursor (``reading`` has zones, no cursor), or None.
    ``look_gap``: how long the next look takes (a press due later waits for it)."""
    if ghost.pressed or not (reading.blue or reading.yellow):
        return None
    at = ghost.where(now + delay)
    if at is None:
        return None
    x, v = at
    run = abs(ghost.v) * (now + delay - ghost.t)
    room = GHOST_ROOM + GHOST_DRIFT * run
    if any(z.holds(x) for z in reading.green):
        return None
    hidden = ghost.where(now)
    if any(
        z.holds(p, -GHOST_HAZARD_ROOM) for z in reading.hazards for p in (x, hidden[0] if hidden else x)
    ):
        # Live 2K round 9 亞特 n19/n22: the cursor hid behind the purple
        # mark and was really ~40 px from where it was worked out; both
        # blind presses touched the mark (3 s each).  Wait for it to show.
        return None
    for kind, zones, extra in (("yellow", reading.yellow, 0.0), ("blue", reading.blue, SHRINK_SPEED * delay)):
        for z in zones:
            # Deeper in a wide zone: the frame's age and the speed's error
            # both shift where the cursor really is.
            if z.holds(x, max(room, GHOST_DEPTH * z.width) + extra):
                return Decision(
                    "press", kind=kind, why=f"游标看不到，推算在 {x:.0f}（{kind}里）", speed=v,
                    send_x=x - v * delay,
                )
    return _blind_timed(reading, ghost, now, delay, look_gap, hidden)


def _blind_timed(reading: BarReading, ghost: Ghost, now: float, delay: float, look_gap: float, hidden) -> Decision | None:
    """The press for a zone's middle the unseen cursor gets to before the
    next look (``hidden``: where it is now), with GHOST_ROOM_NEAR + drift
    kept from the zone's edges there; None: none."""
    if not BLIND_TIMED or hidden is None or now - ghost.t < BLIND_TIMED_AFTER:
        return None
    x0, v0 = hidden
    best = None
    for kind, zones in (("yellow", reading.yellow), ("blue", reading.blue)):
        if kind not in BLIND_TIMED_KINDS:
            continue
        for z in zones:
            aimed = z
            wait = travel_time(x0, z.centre, v0)
            if kind == "blue":
                for _ in range(2):
                    if wait is None:
                        break
                    aimed = shrunk(z, wait, reading.yellow, reading.hazards)
                    wait = None if aimed is None else travel_time(x0, aimed.centre, v0)
            if wait is None or aimed is None or wait < delay or wait - delay > look_gap:
                continue  # passed already (the press above) / the next look decides
            landing = ghost.where(now + wait)
            if landing is None or (landing[1] > 0) != (v0 > 0):
                continue  # out of follow time, or turned at an end on the way
            run = abs(ghost.v) * (now + wait - ghost.t)
            if aimed.width / 2 < GHOST_ROOM_NEAR + GHOST_DRIFT * run:
                continue
            if aimed.width < BLIND_TIMED_MIN_WIDTH or now + wait - ghost.t > BLIND_TIMED_MAX_HIDDEN:
                continue
            if any(h.start - GHOST_HAZARD_ROOM < max(x0, aimed.centre) and min(x0, aimed.centre) < h.end + GHOST_HAZARD_ROOM for h in reading.hazards):
                continue  # passes a 别按 thing on the way (it may hide there longer)
            if any(g.holds(aimed.centre) for g in reading.green):
                continue
            if best is None or wait < best[0]:
                best = (wait, kind, aimed)
    if best is None:
        return None
    wait, kind, aimed = best
    return Decision(
        "press_after", kind=kind, wait=wait - delay, speed=v0,
        why=f"游标看不到，推算 {wait:.2f}s 后到{kind}中间 {aimed.centre:.0f}",
        send_x=aimed.centre - v0 * delay,
        slack=max(0.0, aimed.width / 2 - GHOST_ROOM_NEAR) / max(abs(v0), 1.0),
    )
