"""自动钓鱼 minigame (Leo 2026-12-09): reading the bar and when to press.

Real frames: bar crops and the readings of a whole passive minigame from the
live 2K 桌面分身 (繁中 and 简中, diag/fishing-1209, tests/fixtures/fishing).
Drawn frames cover what the live run did not show (green, other sizes).
"""

import csv
from dataclasses import replace
import unittest
from unittest import mock
from pathlib import Path

import cv2
import numpy as np

from src.tasks.fishing import bar as bar_file
from src.tasks.fishing import planner
from src.tasks.fishing.bar import BAR_ROI, BarReading, Hold, Zone, read_bar

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fishing"
BAR_CROP_AT = (700, 890)  # where the bar crops sit in a 1920x1080 frame


def hsv_bgr(h_deg, s, v):
    pixel = np.uint8([[[int(round(h_deg / 2)) % 180, s, v]]])
    return tuple(int(c) for c in cv2.cvtColor(pixel, cv2.COLOR_HSV2BGR)[0, 0])


FLOOR = hsv_bgr(210, 110, 70)  # the bar's dark inside (live V 50-80)
WATER = hsv_bgr(200, 170, 245)  # the bright water panel above the bar
BLUE = hsv_bgr(202, 200, 252)  # live H 198-206, S 140-250, V 250-255
YELLOW = hsv_bgr(50, 130, 240)  # live H 46-54, S 86-172, V 229-255
GREEN = hsv_bgr(150, 200, 210)
GREEN_BAND = hsv_bgr(150, 200, 130)  # live: the band between a hold's squares, V ~130
WHITE = (250, 252, 255)


def bar_frame(cursor=None, blue=(), yellow=(), green=(), size=(1920, 1080), marks=True, holds=()):
    """A game frame with the bar drawn in reference px, scaled to ``size``;
    a hold is two bright green squares and the darker band between."""
    ref = np.zeros((1080, 1920, 3), np.uint8)
    ref[:] = (40, 30, 20)
    x, y, w, h = BAR_ROI
    ref[y - 50 : y - 2, x - 60 : x + w + 60] = WATER
    ref[y : y + h, x : x + w] = FLOOR
    for colour, zones in ((BLUE, blue), (YELLOW, yellow), (GREEN, green)):
        for start, end in zones:
            ref[y : y + h, start:end] = colour
    for (a, b), (c, d) in holds:
        ref[y : y + h, b:c] = GREEN_BAND
        ref[y : y + h, a:b] = GREEN
        ref[y : y + h, c:d] = GREEN
    if marks:
        # Two fixed white marks inside the bar, a little shorter than it.
        for mx in (1084, 1113):
            ref[y + 3 : y + h - 3, mx : mx + 2] = WHITE
    if cursor is not None:
        ref[y - 6 : y + h + 6, cursor - 3 : cursor + 4] = WHITE
    if size != (1920, 1080):
        ref = cv2.resize(ref, size, interpolation=cv2.INTER_AREA)
    return ref


def real_bar(name, size=(1920, 1080)):
    crop = cv2.imread(str(FIXTURES / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    x, y = BAR_CROP_AT
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    if size != (1920, 1080):
        frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    return frame


def spans(zones):
    return [(round(z.start), round(z.end)) for z in zones]


class RealBarTest(unittest.TestCase):
    """Live 2K 桌面分身 frames, 2026-12-09."""

    def test_round_start_tw(self):
        reading = read_bar(real_bar("bar_tw_round_start.jpg"))
        self.assertAlmostEqual(reading.cursor, 838, delta=3)
        self.assertEqual(len(reading.blue), 2)
        self.assertEqual(len(reading.yellow), 1)
        self.assertAlmostEqual(reading.yellow[0].start, 940, delta=3)
        self.assertAlmostEqual(reading.yellow[0].end, 1036, delta=3)
        self.assertEqual(reading.green, ())

    def test_round_start_cn(self):
        reading = read_bar(real_bar("bar_cn_round_start.jpg"))
        self.assertAlmostEqual(reading.cursor, 794, delta=3)
        # (Faint end columns are cut: bar.read_bar solid.)
        self.assertEqual(spans(reading.yellow), [(1029, 1123)])
        self.assertEqual(len(reading.blue), 2)

    def test_yellow_left_alone_after_blue_shrank(self):
        reading = read_bar(real_bar("bar_tw_yellow_only.jpg"))
        self.assertTrue(reading.valid)
        # Only the 6 px sliver against the yellow is left of the blue (thin
        # zones are read since the weak rods' 5-10 px lines, live 4K).
        self.assertTrue(all(z.width < 12 for z in reading.blue))
        self.assertEqual(len(reading.yellow), 1)

    def test_cursor_glow_near_the_left_end_is_not_yellow(self):
        # The old reader took 800-813 here as a second yellow.
        reading = read_bar(real_bar("bar_tw_glow_yellow.jpg"))
        self.assertEqual(len(reading.yellow), 1)
        self.assertGreater(reading.yellow[0].width, 80)

    def test_real_bar_at_other_sizes(self):
        for size in ((2560, 1440), (1280, 720)):
            with self.subTest(size=size):
                reading = read_bar(real_bar("bar_tw_both_blues.jpg", size))
                self.assertAlmostEqual(reading.cursor, 872, delta=4)
                self.assertEqual(len(reading.yellow), 1)
                self.assertAlmostEqual(reading.yellow[0].centre, 1070, delta=4)


def load_readings():
    rows = []
    with open(FIXTURES / "bar_tw_readings.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):

            def zones(text):
                return tuple(Zone(*map(float, part.split("-"))) for part in text.split())

            cursor = float(row["cursor"]) if row["cursor"] else None
            rows.append((float(row["t"]), BarReading(cursor, zones(row["blue"]), zones(row["yellow"]), zones(row["green"]))))
    return rows


class RealReplayTest(unittest.TestCase):
    """Every decision over a whole passive minigame (繁中 2K, 27 s, nobody
    pressing): where the cursor really was when the press would land."""

    def test_every_press_lands_in_its_zone(self):
        rows = load_readings()

        def cursor_at(t):
            prev = None
            for tt, r in rows:
                if not r.valid:
                    continue
                if tt >= t:
                    if prev is None:
                        return r.cursor
                    pt, pr = prev
                    return pr.cursor + (r.cursor - pr.cursor) * (t - pt) / max(1e-6, tt - pt)
                prev = (tt, r)
            return None

        def zones_at(t, kind):
            for tt, r in rows:
                if tt >= t and r.valid:
                    return getattr(r, kind)
            return ()

        speed = planner.Speed()
        landed, missed, kinds = 0, [], set()
        for i, (t, reading) in enumerate(rows):
            gap = rows[i + 1][0] - t if i + 1 < len(rows) else 0.03
            d = planner.decide(reading, speed, now=t, age=0.0, look_gap=gap)
            if d.action == "remeasure":
                speed.reset()
            if d.action not in ("press", "press_after"):
                continue
            at = t + d.wait + planner.PRESS_DELAY
            x = cursor_at(at)
            if x is not None and any(z.holds(x) for z in zones_at(at, d.kind)):
                landed += 1
                kinds.add(d.kind)
            else:
                missed.append((t, d))
            speed.reset()
        self.assertGreater(landed, 40)
        self.assertEqual(missed, [])
        self.assertIn("yellow", kinds)


class WeakRodLinesTest(unittest.TestCase):
    """Live 4K 2026-12-09, 舊釣竿/經典竿 (简中): the yellow is a thin line of
    its own (5-22 px), apart from the blue.  Crops x700-1290 y920-980."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "weakrod" / name))
        frame[920 : 920 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_thin_lines_are_read_and_flash_and_sparks_are_not(self):
        with open(FIXTURES / "weakrod" / "lines.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertGreater(len(rows), 15)
        for row in rows:
            with self.subTest(file=row["file"]):
                reading = read_bar(self.frame(row["file"]))
                for want in row["yellow"].split():
                    a, b = (float(v) for v in want.split("-"))
                    self.assertTrue(
                        any(abs(z.start - a) <= 4 and abs(z.end - b) <= 4 for z in reading.yellow), reading.line()
                    )
                for unwanted in row["not_yellow"].split():
                    a, b = (float(v) for v in unwanted.split("-"))
                    self.assertFalse(any(z.start < b and a < z.end for z in reading.yellow), reading.line())


class SkillFramesTest(unittest.TestCase):
    """Fish skills on live 2K 天空島 frames (round 2, 繁中; the bar is the
    same on 简中).  Crops x700-1290 y920-980."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "skills" / name))
        frame[920 : 920 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_clone_cursors_are_not_taken_for_the_real_one(self):
        # 分身指针: three paler stars; the real one is pure white.
        for name, x in (
            ("clones_real_1088.png", 1088),
            ("clones_real_1067_hold.png", 1067),
            ("clones_real_1091_hold.png", 1091),
        ):
            with self.subTest(name=name):
                self.assertAlmostEqual(read_bar(self.frame(name)).cursor, x, delta=3)

    def test_only_clones_showing_reads_no_cursor(self):
        # The real star under the purple shells: no press on a copy.
        reading = read_bar(self.frame("clones_real_hidden.png"))
        self.assertIsNone(reading.cursor)
        self.assertFalse(reading.valid)

    def test_green_hold_zones(self):
        for name, left, right in (
            ("hold_green_only.png", (1071, 1112), (1161, 1202)),
            ("hold_beside_blue.png", (927, 968), (1015, 1059)),
            ("hold_cursor_on_square.png", (927, 968), (1014, 1059)),
            ("clones_real_1067_hold.png", (969, 1010), (1059, 1100)),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertTrue(reading.valid, reading.line())
                self.assertEqual(1, len(reading.holds), reading.line())
                hold = reading.holds[0]
                self.assertEqual(left, (round(hold.left.start), round(hold.left.end)), reading.line())
                self.assertAlmostEqual(right[0], hold.right.start, delta=3)
                self.assertAlmostEqual(right[1], hold.right.end, delta=3)
                # Never a blue or a yellow inside it.
                inside = [z for z in reading.blue + reading.yellow if hold.left.start < z.centre < hold.right.end]
                self.assertEqual([], inside, reading.line())

    def test_catch_splash_is_not_a_hold(self):
        # Live 2K round 5: a caught fish's splash read as a hold, 4 holds
        # pressed on nothing in the last second.
        for name in ("splash_not_hold_r2.png", "splash_not_hold_r4.png"):
            with self.subTest(name=name):
                self.assertEqual((), read_bar(self.frame(name)).holds)

    def test_blue_between_green_squares_is_not_blue(self):
        # Live 4K 8fc9615 天空島: 蓝 926-965 between 绿 874-925 and 966-1013,
        # two taps on it were MISS.
        for greens in (((874, 925), (966, 1013)), ((886, 925), (966, 1006))):
            with self.subTest(greens=greens):
                reading = read_bar(bar_frame(cursor=800, blue=((926, 966), (1100, 1160)), green=greens))
                self.assertEqual([(1100, 1160)], spans(reading.blue), reading.line())

    def test_green_squares_with_blue_between_are_a_hold(self):
        # Once taken for "not a hold" (no live proof either way).  Live 2K
        # round 7 深淵 n150 showed the same picture over a lap: a blue lying
        # over a hold's band shrinks away and leaves the dim green band.
        hold = read_bar(self.frame("green_blue_mix_no_hold.png")).holds
        self.assertEqual([(1070, 1114, 1158, 1201)], [(h.left.start, h.left.end, h.right.start, h.right.end) for h in hold])

    def test_locked_blue_is_not_blue(self):
        # 鎖一般命中區: the blue turns grey ~5 s, only the yellow counts.
        reading = read_bar(self.frame("locked_blue_grey.png"))
        self.assertEqual((), reading.blue)
        self.assertEqual([(1084, 1134)], spans(reading.yellow))

    def test_red_cursor_in_gold_frame(self):
        # 金框 (live 4K 亞特蘭蒂斯 經典竿 f5ef0c5, 3870 cm 「!!!」): the cursor
        # turns red / pink; before this it read as no cursor, 7 FAILs.  The
        # gold rim is not a yellow, the shells (828-875, 1080-1128) not blue.
        for name, x, blue, yellow in (
            ("red_cursor_789.png", 789, [(930, 1050)], [(1136, 1148)]),
            ("red_cursor_881.png", 881, [(961, 1019)], [(1136, 1148)]),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertTrue(reading.valid, reading.line())
                self.assertAlmostEqual(x, reading.cursor, delta=3)
                self.assertEqual(blue, spans(reading.blue), reading.line())
                self.assertEqual(yellow, spans(reading.yellow), reading.line())

    def test_red_cursor_beside_shells(self):
        reading = read_bar(self.frame("red_cursor_824_shells.png"))
        self.assertAlmostEqual(824, reading.cursor, delta=3)
        self.assertFalse(any(z.start < 1128 and 1080 < z.end for z in reading.blue), reading.line())

    def test_shells_are_not_blue(self):
        # Shell 1080-1128 with a real blue right of it: only the blue stays.
        reading = read_bar(self.frame("shells_blue_beside.png"))
        self.assertIsNone(reading.cursor)
        self.assertEqual(1, len(reading.blue), reading.blue)
        self.assertAlmostEqual(1126, reading.blue[0].start, delta=4)
        self.assertAlmostEqual(1161, reading.blue[0].end, delta=3)

    def test_red_ice_digit_is_not_a_cursor(self):
        # The red "1"-"3" on an ice crystal is shorter than a cursor.
        for name in ("ice_frost_3.png", "ice_frost_3_mid_bar.png", "ice_frost_3_shells.png"):
            with self.subTest(name=name):
                self.assertIsNone(read_bar(self.frame(name)).cursor)

    def test_layout_jump_while_the_cursor_is_hidden(self):
        # Live 4K 寒霜海峡 裸海蝶: after a hit the cursor stayed unseen; the
        # frozen zones jumped to a new layout when the run started again.
        frozen, jumped, run_a, run_b = (
            read_bar(self.frame(f"hidden_{n}.png")) for n in ("frozen", "jumped", "run_a", "run_b")
        )
        for r in (frozen, jumped, run_a, run_b):
            self.assertIsNone(r.cursor)
            self.assertTrue(r.blue)
        self.assertTrue(planner.layout_jumped(frozen, jumped))
        self.assertFalse(planner.layout_jumped(frozen, frozen))
        self.assertFalse(planner.layout_jumped(run_a, run_b))  # the blue only shrinks
        self.assertFalse(planner.layout_jumped(None, run_a))


class SkillPlanTest(unittest.TestCase):
    HOLD = Hold(Zone(970, 1010), Zone(1060, 1100))

    def test_lone_yellow_lets_a_blue_go_first(self):
        # Live 4K round 3: lone 12-15 px lines were CRITICAL only 64 %, a
        # MISS costs 3 s.
        for yellow in (Zone(1050, 1056), Zone(1050, 1064), Zone(1050, 1065)):
            with self.subTest(width=yellow.width):
                reading = BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(yellow,))
                self.assertEqual("blue", planner.plan(reading, 300).kind)

    def test_yellow_against_a_blue_still_first(self):
        for yellow in (Zone(950, 964), Zone(950, 970), Zone(1003, 1016)):
            with self.subTest(yellow=yellow):
                reading = BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(yellow,))
                self.assertEqual("yellow", planner.plan(reading, 300).kind)

    def test_yellow_under_12_px_or_by_a_blue_sliver_waits(self):
        # Live 4K a4374c6 天空島 經典竿: MISS 14 (a181081, which never read
        # yellows under 12 px: MISS 3).
        for blue, yellow in (
            ((Zone(900, 1000),), Zone(950, 958)),
            ((Zone(880, 960), Zone(1040, 1048)), Zone(1050, 1064)),
        ):
            with self.subTest(yellow=yellow):
                reading = BarReading(cursor=800, blue=blue, yellow=(yellow,))
                self.assertEqual("blue", planner.plan(reading, 300).kind)

    def test_lone_16_px_yellow_is_pressed(self):
        # Leo 12-10 「容易錯過細的黃條」: lone 16-23 px lines were CRITICAL
        # 85 % (round 3), so they are aimed at like any yellow.
        for yellow in (Zone(1020, 1036), Zone(1020, 1039), Zone(1020, 1043)):
            with self.subTest(width=yellow.width):
                reading = BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(yellow,))
                self.assertEqual("yellow", planner.plan(reading, 300).kind)

    def test_wide_lone_yellow_still_first(self):
        reading = BarReading(cursor=800, blue=(Zone(880, 1030),), yellow=(Zone(1050, 1080),))
        self.assertEqual("yellow", planner.plan(reading, 300).kind)

    def test_lone_yellow_alone_is_pressed(self):
        reading = BarReading(cursor=800, yellow=(Zone(950, 956),))
        self.assertEqual("yellow", planner.plan(reading, 300).kind)

    def test_faster_cursor_needs_a_wider_lone_yellow(self):
        # (The blue lasts past the yellow: planner.past_lap.)
        reading = BarReading(cursor=800, blue=(Zone(880, 1030),), yellow=(Zone(1050, 1080),))
        self.assertEqual("yellow", planner.plan(reading, 300).kind)
        self.assertEqual("blue", planner.plan(reading, 700).kind)

    @mock.patch.object(planner, "HOLD_ENABLED", False)
    def test_holds_off_are_not_pressed(self):
        reading = BarReading(cursor=800, blue=(Zone(880, 960),), green=(Zone(970, 1100),), holds=(self.HOLD,))
        self.assertEqual("blue", planner.plan(reading, 300).kind)
        speed = planner.Speed()
        speed.add(970, 0.0)
        speed.add(976, 0.02)
        on_square = BarReading(cursor=982, green=(Zone(970, 1100),), holds=(self.HOLD,))
        self.assertNotEqual("press", planner.decide(on_square, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.03).action)

    @mock.patch.object(planner, "HOLD_ENABLED", True)
    @mock.patch.object(planner, "lap_left", lambda reading: None)
    def test_hold_starts_in_the_square_reached_first(self):
        reading = BarReading(cursor=800, blue=(Zone(880, 960),), green=(Zone(970, 1100),), holds=(self.HOLD,))
        right = planner.plan(reading, 300)
        self.assertEqual("green", right.kind)
        self.assertTrue(970 <= right.target < 1010)
        # Down at the target, up in the middle of the far square (1080): live
        # 4K 8fc9615, let go half way across the band was a MISS.
        self.assertAlmostEqual(right.hold, (1080 - right.target) / 300, delta=0.01)
        back = planner.plan(BarReading(cursor=1200, green=(Zone(970, 1100),), holds=(self.HOLD,)), -300)
        self.assertEqual("green", back.kind)
        self.assertTrue(1060 < back.target <= 1100)
        self.assertAlmostEqual(back.hold, (back.target - 990) / 300, delta=0.01)

    @mock.patch.object(planner, "HOLD_ENABLED", True)
    def test_press_in_the_square_holds(self):
        speed = planner.Speed()
        speed.reset(prior=300.0)
        speed.add(970, 0.0)
        speed.add(976, 0.02)
        reading = BarReading(cursor=982, green=(Zone(970, 1100),), holds=(self.HOLD,))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.03)
        self.assertEqual(("press", "green"), (d.action, d.kind))
        self.assertGreater(d.hold, 0.1)

    def test_never_taps_inside_a_hold(self):
        speed = planner.Speed()
        speed.add(1030, 0.0)
        speed.add(1036, 0.02)
        reading = BarReading(cursor=1042, blue=(Zone(1100, 1200),), green=(Zone(970, 1100),), holds=(self.HOLD,))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.03)
        self.assertNotEqual("press", d.action)


class ReadBarTest(unittest.TestCase):
    def test_cursor_and_zones_at_each_size(self):
        for size in ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720)):
            with self.subTest(size=size):
                reading = read_bar(
                    bar_frame(
                        cursor=900, blue=((1000, 1100), (1190, 1220)), yellow=((1100, 1190),), green=((820, 880),), size=size
                    )
                )
                self.assertTrue(reading.valid)
                self.assertAlmostEqual(reading.cursor, 900.5, delta=2)
                self.assertEqual(len(reading.blue), 2)
                self.assertAlmostEqual(reading.blue[0].start, 1000, delta=2)
                self.assertAlmostEqual(reading.blue[0].end, 1100, delta=2)
                self.assertEqual(len(reading.yellow), 1)
                self.assertAlmostEqual(reading.yellow[0].centre, 1145, delta=2)
                self.assertEqual(len(reading.green), 1)

    def test_no_bar_is_not_valid(self):
        self.assertFalse(read_bar(np.zeros((1080, 1920, 3), np.uint8)).valid)
        self.assertFalse(read_bar(None).valid)
        # Bar floor only, no cursor: not a running minigame.
        self.assertFalse(read_bar(bar_frame(blue=((1000, 1100),))).valid)

    def test_short_white_marks_are_not_the_cursor(self):
        reading = read_bar(bar_frame(cursor=None, blue=((1000, 1100),)))
        self.assertIsNone(reading.cursor)

    def test_water_above_is_not_blue(self):
        reading = read_bar(bar_frame(cursor=900, yellow=((1100, 1190),)))
        self.assertEqual(reading.blue, ())

    def test_cursor_over_a_zone_keeps_it_whole(self):
        reading = read_bar(bar_frame(cursor=1050, blue=((1000, 1100),)))
        self.assertEqual(len(reading.blue), 1)
        self.assertAlmostEqual(reading.blue[0].width, 100, delta=3)

    def test_green_cuts_blue(self):
        reading = read_bar(bar_frame(cursor=900, blue=((1000, 1150),), green=((1040, 1090),)))
        self.assertEqual(spans(reading.blue), [(1000, 1040), (1090, 1150)])

    def test_narrow_green_glow_is_ignored(self):
        # Live: end glows read as 15-37 px of green.
        reading = read_bar(bar_frame(cursor=900, blue=((1000, 1100),), green=((1192, 1229),)))
        self.assertEqual(reading.green, ())

    def test_narrow_yellow_inside_blue_is_kept(self):
        reading = read_bar(bar_frame(cursor=900, blue=((1000, 1050), (1066, 1100)), yellow=((1050, 1066),)))
        self.assertEqual(spans(reading.yellow), [(1050, 1066)])

    def test_subtract_drops_slivers(self):
        out = bar_file.subtract((Zone(1000, 1100),), (Zone(1005, 1095),))
        self.assertEqual(out, ())


class PlannerTest(unittest.TestCase):
    def reading(self, cursor, blue=(), yellow=(), green=()):
        return BarReading(
            float(cursor),
            tuple(Zone(*z) for z in blue),
            tuple(Zone(*z) for z in yellow),
            tuple(Zone(*z) for z in green),
        )

    def speed(self, x, t=0.0):
        speed = planner.Speed()
        speed.add(x, t)
        return speed

    def test_ends_are_the_live_ones(self):
        self.assertAlmostEqual(planner.CURSOR_LEFT, 771, delta=6)
        self.assertAlmostEqual(planner.CURSOR_RIGHT, 1230, delta=4)

    def test_travel_time_straight_and_bounced(self):
        self.assertAlmostEqual(planner.travel_time(900, 1000, 100.0), 1.0)
        right = planner.CURSOR_RIGHT
        expected = ((right - 1000) + (right - 900)) / 100.0
        self.assertAlmostEqual(planner.travel_time(1000, 900, 100.0), expected)
        self.assertIsNone(planner.travel_time(900, 1000, 0.0))

    def test_press_when_inside_blue_with_no_yellow(self):
        d = planner.decide(self.reading(1050, blue=((950, 1150),)), self.speed(1040), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press", "blue"))

    def test_lets_blue_pass_for_a_yellow_ahead(self):
        # Live layout: blue | yellow | blue, cursor on the left blue moving right.
        r = self.reading(900, blue=((850, 1020), (1120, 1180)), yellow=((1022, 1118),))
        d = planner.decide(r, self.speed(893, 0.0), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual(d.action, "look")
        self.assertEqual(d.kind, "yellow")

    def test_presses_blue_when_the_yellow_is_far(self):
        # Leo 12-09 「打不完通常是不夠穩不夠快」: a yellow 1 s on is not worth a
        # blue now (one more hit cycle is ~0.75 s); it waited up to 1.5 s.
        r = self.reading(820, blue=((800, 950),), yellow=((1150, 1200),))
        d = planner.decide(r, self.speed(811, 0.0), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press", "blue"))

    def test_yellow_worth_is_half_a_cycle_at_most(self):
        r = self.reading(820, blue=((850, 1020), (1120, 1180)), yellow=((1022, 1118),))
        worth = planner.yellow_worth(r, 300.0)
        # A hit's cost (~0.62 s) + the run from the left end to the yellow, halved.
        run = (1022 + planner.entry_room(300) - planner.CURSOR_LEFT) / 300
        self.assertAlmostEqual(worth, (planner.HIT_CYCLE + run) / 2, places=3)
        # A longer measured cycle makes one more hit dearer: wait longer.
        self.assertGreater(planner.yellow_worth(r, 300.0, cycle=0.8), worth)
        fast = planner.yellow_worth(r, 700.0)
        self.assertLess(fast, worth)  # a fast cursor makes a cycle short
        self.assertGreaterEqual(fast, planner.YELLOW_WAIT_MIN)

    def test_plan_takes_the_blue_when_the_yellow_takes_much_longer(self):
        r = self.reading(780, blue=((850, 950),), yellow=((1180, 1220),))
        self.assertEqual(planner.plan(r, 300.0).kind, "blue")
        r = self.reading(780, blue=((850, 1020),), yellow=((1022, 1118),))
        self.assertEqual(planner.plan(r, 300.0).kind, "yellow")

    def test_hit_cycle_is_learned_from_the_presses(self):
        timing = planner.Timing()
        self.assertEqual(timing.cycle, planner.HIT_CYCLE)
        for seconds in (0.7, 0.72, 0.68, 5.0, None):  # 5 s / None: not a hit cycle
            timing.learn_cycle(seconds)
        self.assertAlmostEqual(timing.cycle, 0.7)
        for _ in range(9):
            timing.learn_cycle(1.8)
        self.assertEqual(timing.cycle, planner.CYCLE_MAX)

    def test_first_look_after_a_hit_uses_the_known_speed(self):
        # After a hit the cursor restarts at the left end running right at
        # this fish's speed: no two looks to measure it again.
        r = self.reading(970, blue=((850, 980), (1060, 1180)), yellow=((980, 1060),))
        unknown = planner.Speed()
        self.assertEqual(planner.decide(r, unknown, now=0.0, age=0.0, look_gap=0.03).action, "look")
        known = planner.Speed()
        known.reset(prior=300.0)
        d = planner.decide(r, known, now=0.0, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press_after", "yellow"))
        # Measured looks take over (a skill can change it): from the second
        # one when close, from the third when 30 % off (round 9e n139).
        known.add(990, 0.05)
        self.assertAlmostEqual(known.value, 300.0)
        known.add(1010, 0.10)
        self.assertAlmostEqual(known.value, 400.0, delta=1)

    def test_presses_yellow_when_inside(self):
        r = self.reading(1070, blue=((850, 1020), (1120, 1180)), yellow=((1022, 1118),))
        d = planner.decide(r, self.speed(1063, 0.0), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press", "yellow"))

    def test_presses_as_soon_as_the_cursor_enters_yellow(self):
        # Leo 12-09 「一碰到黃色區塊就可以釣起」: not in the yellow's middle.
        r = self.reading(1010, blue=((850, 1022), (1118, 1180)), yellow=((1022, 1118),))
        d = planner.decide(r, self.speed(1000, 0.0), now=0.03, age=0.0, look_gap=0.03)
        # 333 px/s: a press now lands ~17 px later, 5 px into the yellow: too
        # close to the edge, so a timed press a moment later, ~23 px in.
        self.assertEqual((d.action, d.kind), ("press_after", "yellow"))
        landing = 1010 + 333.3 * (d.wait + planner.PRESS_DELAY)
        self.assertLess(landing - 1022, 30)
        self.assertGreater(landing - 1022, 12)

    def test_narrow_yellow_is_aimed_at_its_middle(self):
        p = planner.plan(self.reading(1000, blue=((900, 1060), (1076, 1120)), yellow=((1060, 1076),)), 345.0)
        self.assertEqual(p.kind, "yellow")
        self.assertAlmostEqual(p.target, 1068, delta=0.5)
        self.assertIsNone(p.slack)  # LATE_CHECK off: 天空島 FAIL 15 → 27-33

    @mock.patch.object(planner, "LATE_CHECK", True)
    def test_late_check_slack(self):
        p = planner.plan(self.reading(1000, blue=((900, 1060), (1076, 1120)), yellow=((1060, 1076),)), 345.0)
        self.assertAlmostEqual(p.slack, (1076 - 3 - p.target) / 345.0, delta=0.001)

    def test_delay_is_learned_from_the_frozen_cursor(self):
        timing = planner.Timing()
        d = planner.Decision("press", "yellow", speed=300.0, send_x=1000.0)
        # A slow PC reads slow every time: it climbs a step a hit once three
        # reads in a row are well over it (round 9f; live 2K round 7: single
        # reads swung 40-123 ms).
        for _ in range(4):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.11))
        self.assertGreater(timing.delay, planner.PRESS_DELAY)
        for _ in range(8):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.11))
        self.assertAlmostEqual(timing.delay, 0.11, delta=0.001)
        # One odd read does not move it; a run of them moves it a step a hit.
        timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.05))
        self.assertAlmostEqual(timing.delay, 0.11, delta=0.001)
        for _ in range(8):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.05))
        self.assertGreaterEqual(timing.delay, 0.11 - 4 * planner.DELAY_STEP - 0.001)
        # A throw-back or a slow cursor teaches nothing.
        self.assertIsNone(planner.measured_delay(d, 800.0))
        self.assertIsNone(planner.measured_delay(planner.Decision("press", speed=40.0, send_x=1000.0), 1005.0))

    def test_one_odd_first_read_only_nudges_the_delay(self):
        # Live 2K round 8: a first read of 124 ms set the delay to 124 ms.
        timing = planner.Timing()
        d = planner.Decision("press", "yellow", speed=300.0, send_x=1000.0)
        timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.124))
        self.assertLessEqual(timing.delay, planner.PRESS_DELAY + planner.DELAY_FIRST_STEP + 0.001)
        timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.075))
        timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.078))
        self.assertAlmostEqual(timing.delay, 0.078, delta=0.002)

    def test_blue_when_yellow_is_far(self):
        # Moving left, away from the yellow: the yellow is >1.5 s away.
        r = self.reading(900, blue=((850, 1000),), yellow=((1150, 1200),))
        d = planner.decide(r, self.speed(907, 0.0), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press", "blue"))

    def test_first_look_presses_only_a_sure_yellow(self):
        speed = planner.Speed()
        d = planner.decide(self.reading(1050, blue=((1000, 1100),)), speed, now=0.0, age=0.0, look_gap=0.03)
        self.assertEqual(d.action, "look")
        speed = planner.Speed()
        d = planner.decide(self.reading(1070, yellow=((1020, 1120),)), speed, now=0.0, age=0.0, look_gap=0.03)
        self.assertEqual((d.action, d.kind), ("press", "yellow"))

    def test_never_press_on_green(self):
        # 333 px/s: a press now lands at ~1047, on the green.
        d = planner.decide(
            self.reading(1020, blue=((1000, 1100),), green=((1040, 1060),)), self.speed(1010), now=0.03, age=0.0, look_gap=0.03
        )
        self.assertNotEqual(d.action, "press")

    def test_shrinking_blue_is_aimed_where_it_will_be(self):
        # Blue 1100-1220 with a yellow against its right end: the left edge
        # moves in 55 px/s, the right one stays, so the aim moves right of
        # the middle-now (1160).
        target, wait, _hold, _slack = planner._nearest(
            (Zone(1100, 1220),), 1000.0, 300.0, planner.BLUE_AIM, planner.CURSOR_LEFT, planner.CURSOR_RIGHT, yellows=(Zone(1222, 1300),)
        )
        self.assertGreater(target, 1170)
        self.assertAlmostEqual(wait, (target - 1000) / 300.0, delta=0.01)
        # The edge against a yellow stays where it is.
        z = planner.shrunk(Zone(900, 1020), 1.0, (Zone(1022, 1118),))
        self.assertEqual((z.start, z.end), (955.0, 1020))

    def test_blue_tail_too_narrow_is_not_aimed_at(self):
        # Live replay: a 17 px tail vanished before the press landed.
        p = planner.plan(self.reading(1090, blue=((1120, 1137),), yellow=((1022, 1118),)), 230.0)
        self.assertTrue(p is None or p.kind != "blue" or p.wait > 1.0)

    def test_throw_back_is_remeasured(self):
        d = planner.decide(self.reading(800, blue=((1000, 1100),)), self.speed(1200), now=0.03, age=0.0, look_gap=0.03)
        self.assertEqual(d.action, "remeasure")

    def test_frozen_cursor_in_zone_presses(self):
        speed = planner.Speed()
        for i in range(4):
            speed.add(1050, i * 0.06)
        d = planner.decide(self.reading(1050, blue=((1030, 1070),)), speed, now=0.24, age=0.0, look_gap=0.03)
        self.assertEqual(d.action, "press")

    def test_frame_age_moves_the_cursor_on(self):
        # The frame is 0.1 s old at 330 px/s: the cursor is 33 px further.
        zone = ((1000, 1100),)
        d = planner.decide(self.reading(967, blue=zone), self.speed(957, -0.13), now=0.0, age=0.1, look_gap=0.03)
        self.assertEqual(d.action, "press")
        d = planner.decide(self.reading(967, blue=zone), self.speed(957, -0.03), now=0.0, age=0.0, look_gap=0.03)
        self.assertNotEqual(d.action, "press")


class TestHerRedAndTail(unittest.TestCase):
    """4K s58-s68 芙拉薇亞: a blue about to end with a yellow behind it, and her red speed."""

    @staticmethod
    def blue(x, speed, wait=0.0):
        return planner.Decision("press_after", kind="blue", wait=wait, why="t", speed=speed, send_x=x)

    def test_blue_tail_goes_to_the_yellow_behind(self):
        # s68 f11 15.03 s: MISS on the blue, the real cursor was at 1162 when this key counts.
        r = BarReading(cursor=1096.0, blue=(Zone(1087, 1128),), yellow=(Zone(1144, 1177),))
        d = planner.yellow_behind(self.blue(1105.0, 539.0), r, 0.06, 0.05)  # 1105: the key, the frame's age on
        self.assertEqual((d.action, d.kind), ("press_after", "yellow"))
        self.assertAlmostEqual(d.send_x + 539.0 * 0.05, 1160.5, delta=1.0)

    def test_blue_tail_going_left(self):
        r = BarReading(cursor=1090.0, blue=(Zone(1040, 1073),), yellow=(Zone(987, 1019),))
        d = planner.yellow_behind(self.blue(1070.0, -553.0), r, 0.02, 0.05)
        self.assertEqual(d.kind, "yellow")

    def test_room_or_no_yellow_keeps_the_blue(self):
        d = self.blue(1040.0, 539.0)
        wide = BarReading(cursor=1040.0, blue=(Zone(1040, 1128),), yellow=(Zone(1144, 1177),))
        self.assertIs(planner.yellow_behind(d, wide, 0.06, 0.05), d)
        d = self.blue(1096.0, 539.0)
        self.assertIs(planner.yellow_behind(d, BarReading(cursor=1096.0, blue=(Zone(1087, 1128),), yellow=()), 0.06, 0.05), d)
        thin = BarReading(cursor=1096.0, blue=(Zone(1087, 1128),), yellow=(Zone(1144, 1158),))
        self.assertIs(planner.yellow_behind(d, thin, 0.06, 0.05), d)

    def speed(self, red):
        s = planner.Speed()
        s._runs, s._red_runs, s.red, s.her = [369.0, 371.0, 370.0], [red], True, True
        return s

    def test_her_red_is_taken_from_the_white(self):
        for red in (500.0, 549.0, 596.0, 637.0):
            self.assertAlmostEqual(self.speed(red).colour_speed(), 551.3, delta=0.5)
            self.assertAlmostEqual(self.speed(red).snap(-600.0), -551.3, delta=0.5)

    def test_a_red_run_read_off_does_not_count(self):
        # 4K s77 f67: 429 px/s kept from one run, the red key 13 px on, MISS.
        self.assertAlmostEqual(self.speed(429.0).colour_speed(), 551.3, delta=0.5)
        self.assertAlmostEqual(self.speed(429.0).snap(540.0), 551.3, delta=0.5)

    def test_other_fish_as_measured(self):
        for red in (410.0, 596.0):
            s = self.speed(red)
            s.her = False
            self.assertEqual(s.colour_speed(), red)


if __name__ == "__main__":
    unittest.main()


class GhostTest(unittest.TestCase):
    """游标看不到: followed from its last sight."""

    def test_bounce(self):
        self.assertEqual((870.0, 200.0), planner.bounce(770.0, 200.0, 0.5))
        x, v = planner.bounce(1131.0, 200.0, 1.5)  # 100 to the end, 200 back
        self.assertAlmostEqual(1031.0, x)
        self.assertLess(v, 0)
        x, v = planner.bounce(800.0, -100.0, 0.5)
        self.assertAlmostEqual(790.0, x)
        self.assertGreater(v, 0)

    def test_red_cursor_behind_a_shell(self):
        # Live 4K 亞特蘭蒂斯: last seen 806 at 182 px/s, out again 0.41 s
        # later at 881.
        ghost = planner.Ghost()
        ghost.see(806.0, 182.0, 10.0)
        x, _v = ghost.where(10.406)
        self.assertAlmostEqual(881.0, x, delta=3)
        self.assertIsNone(ghost.where(10.0 + planner.GHOST_MAX + 0.1))

    def test_one_press_well_inside_a_zone(self):
        ghost = planner.Ghost()
        ghost.see(800.0, 300.0, 0.0)
        hidden = BarReading(None, (Zone(850, 1020),), (), (), ())
        # 0.1 s on: 830, not in the blue yet.
        self.assertIsNone(planner.blind(hidden, ghost, 0.1, delay=0.0))
        # Just inside the blue's edge: not deep enough.
        self.assertIsNone(planner.blind(hidden, ghost, 0.2, delay=0.0))
        d = planner.blind(hidden, ghost, 0.45, delay=0.0)  # 935
        self.assertIsNotNone(d)
        self.assertEqual(("press", "blue"), (d.action, d.kind))
        ghost.pressed = True
        self.assertIsNone(planner.blind(hidden, ghost, 0.46, delay=0.0))

    def test_never_on_green_and_not_without_a_speed(self):
        ghost = planner.Ghost()
        ghost.see(800.0, 20.0, 0.0)  # frozen: no speed to follow
        self.assertIsNone(ghost.where(0.1))
        self.assertFalse(ghost.restart(0.0))
        ghost.see(800.0, 300.0, 0.0)
        greens = BarReading(None, (Zone(850, 1020),), (), (Zone(900, 960),), ())
        self.assertIsNone(planner.blind(greens, ghost, 0.43, delay=0.0))  # 929, on green

    def test_a_ghost_that_turned_at_an_end_is_not_straight(self):
        # 4K replay 天空 f130 14.66 s: followed at 667 past the right end and
        # back; out of hiding the cursor still ran right.
        ghost = planner.Ghost()
        ghost.see(876.5, 667.0, 0.0)
        self.assertTrue(ghost.straight(0.3))  # 1076, still running right
        self.assertFalse(ghost.straight(0.6))  # past 1231 and back

    def test_restart_runs_right_from_the_left_end(self):
        ghost = planner.Ghost()
        ghost.see(1100.0, -300.0, 0.0)
        self.assertTrue(ghost.restart(5.0))
        x, v = ghost.where(5.2)
        self.assertAlmostEqual(planner.CURSOR_LEFT + 60, x)
        self.assertGreater(v, 0)


class ReleaseInTest(unittest.TestCase):
    def test_key_up_due_once_the_next_look_would_be_late(self):
        # 300 px/s, 0.08 s key delay, release at 1040.
        self.assertIsNone(planner.release_in(950, 300, 1040, 0.08, 0.03))
        self.assertAlmostEqual(0.02, planner.release_in(1010, 300, 1040, 0.08, 0.03), places=3)
        self.assertEqual(0.0, planner.release_in(1050, 300, 1040, 0.08, 0.03))

    def test_running_left_mirrors(self):
        self.assertIsNone(planner.release_in(1100, -300, 1010, 0.08, 0.03))
        self.assertEqual(0.0, planner.release_in(1030, -300, 1040, 0.08, 0.03))

    def test_hold_decisions_carry_their_release_point(self):
        hold = Hold(Zone(900, 940), Zone(1020, 1060))
        reading = BarReading(880.0, (), (), (Zone(900, 1060),), (hold,))
        p = planner.plan(reading, 300.0)
        self.assertEqual("green", p.kind)
        self.assertEqual(1040.0, p.release_x)


class BounceTest(unittest.TestCase):
    """反彈 (Leo 12-11): the speed and the presses right after an end."""

    def test_speed_turns_at_once_after_a_bounce(self):
        # 300 px/s, a look every 0.05 s, then one 0.1 s later: 1210 → the
        # end (1231) → back to 1222.  Still right of the last look, yet
        # already running left.
        speed = planner.Speed()
        for i, x in enumerate((1165, 1180, 1195, 1210)):
            speed.add(x, i * 0.05)
        speed.add(1222, 0.25)
        self.assertAlmostEqual(-300, speed.value, delta=15)

    def test_wide_turn_away_from_the_ends_is_not_a_bounce(self):
        speed = planner.Speed()
        for i, x in enumerate((900, 930, 960, 950)):
            speed.add(x, i * 0.1)
        self.assertGreater(speed.value, 0)

    def test_still_cursor_jitter_near_an_end_is_not_a_bounce(self):
        speed = planner.Speed()
        for i, x in enumerate((1229, 1230, 1231, 1229)):
            speed.add(x, i * 0.05)
        self.assertLess(abs(speed.value), planner.STILL_SPEED)

    def test_blue_by_the_right_end_is_pressed_on_the_way_back(self):
        # Running left again after the bounce, a blue at 1170-1215: the
        # look right after the turn already presses it (before, the speed
        # over the turn read slow and the press came late or not at all).
        reading_at = lambda x: BarReading(float(x), (Zone(1170, 1215),), (), (), ())
        speed = planner.Speed()
        t = 0.0
        decision = None
        for x in (1160, 1190, 1220, 1211):
            decision = planner.decide(reading_at(x), speed, now=t, age=0.0, look_gap=0.03, delay=0.08)
            t += 0.1
        self.assertEqual("press", decision.action)
        self.assertEqual("blue", decision.kind)
        self.assertLess(decision.speed, 0)

    def test_lands_in_folds_at_the_end(self):
        # 1225 running right at 300 px/s: 0.08 s later it is at 1213 (bounced).
        reading = BarReading(1225.0, (Zone(1195, 1231),), (), (), ())
        self.assertTrue(planner.lands_in(reading, 300.0, "blue", 0.08))


class Round7Test(unittest.TestCase):
    """Live 2K round 7 (深淵/亞特/冰霜 經典竿) misses."""

    def test_lap_ends_when_the_blue_is_gone(self):
        # 20 px of free-edged blue: 20 / (2 x 55) s.
        self.assertAlmostEqual(20 / 110, planner.lap_left(BarReading(900.0, (Zone(1000, 1020),))), places=3)
        # An edge against a yellow stays: half the pace.
        r = BarReading(900.0, (Zone(1000, 1040),), (Zone(1040, 1060),))
        self.assertAlmostEqual(40 / 55, planner.lap_left(r), places=3)
        self.assertIsNone(planner.lap_left(BarReading(900.0, (), (Zone(1040, 1060),))))

    def test_a_blue_cut_off_by_ink_does_not_tell_the_laps_end(self):
        # 4K s69 芙拉薇亞 f54 3.36 s: 5 px of the blue showing between a blot
        # and the yellow read as 0.09 s left, the yellow given up, FAIL.
        blue, yellow = (Zone(1107, 1112),), (Zone(1115, 1144),)
        cut = BarReading(928.0, blue, yellow, ink=(Zone(1010, 1105),))
        self.assertIsNone(planner.lap_left(cut))
        whole = BarReading(928.0, blue, yellow, ink=(Zone(950, 1050),))
        self.assertAlmostEqual(5 / 55, planner.lap_left(whole), places=3)
        self.assertEqual("yellow", planner.plan(cut, 365.0, deadline=0.8).kind)
        self.assertIsNone(planner.plan(cut, 365.0, deadline=0.3))  # (the press clock still ends it)

    def test_crit_after_the_lap_end_is_not_waited_for(self):
        # thin2 (V1b f19): running right, a lone 22 px yellow already behind,
        # little blue left: going round the end for the yellow is a FAIL.
        # The blue still in reach is pressed instead.
        r = BarReading(1100.0, (Zone(1140, 1190),), (Zone(1067, 1089),))
        p = planner.plan(r, 360.0)
        self.assertEqual("blue", p.kind)
        # Only the yellow, the blue a sliver far behind: nothing to wait for.
        late = BarReading(1150.0, (Zone(900, 906),), (Zone(1067, 1089),))
        self.assertIsNone(planner.plan(late, 360.0))

    def test_yellow_half_covered_by_the_cursor_keeps_its_width(self):
        # thin1 (V1b f9): 22 px (1127-1149) read 12 px under the cursor.
        memory = planner.YellowMemory()
        memory.widen(BarReading(1090.0, (), (Zone(1127, 1149),)), 0.0)
        covered = memory.widen(BarReading(1120.0, (), (Zone(1137, 1149),)), 0.06)
        self.assertEqual((1127, 1149), (covered.yellow[0].start, covered.yellow[0].end))
        self.assertFalse(planner.risky(covered.yellow[0], 360.0))

    def test_yellow_memory_forgets_a_gone_yellow(self):
        memory = planner.YellowMemory()
        memory.widen(BarReading(900.0, (), (Zone(1127, 1149),)), 0.0)
        later = memory.widen(BarReading(900.0, (), (Zone(1140, 1150),)), 1.0)
        self.assertEqual((1140, 1150), (later.yellow[0].start, later.yellow[0].end))


class Round7FramesTest(unittest.TestCase):
    """Live 2K round 7 深淵 frames (繁中, from jpg 85; the bar is the same
    on 简中).  Crops x700-1290 y920-980."""

    frame = staticmethod(SkillFramesTest.frame)

    def test_white_blocks_are_read(self):
        for name, start in (("wall_on_blue.png", 1095), ("wall_alone.png", 1023), ("wall_on_yellow.png", 1076)):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertEqual(1, len(reading.walls), reading.line())
                self.assertAlmostEqual(start, reading.walls[0].start, delta=3)
                self.assertLess(reading.walls[0].width, 14)
        # The star itself is never a block.
        for name in ("wall_faded_after.png", "hold_blue_band.png", "thin_covered.png"):
            with self.subTest(name=name):
                self.assertEqual((), read_bar(self.frame(name)).walls)

    def test_no_white_blocks_on_older_frames(self):
        for path in sorted((FIXTURES / "skills").glob("*.png")) + sorted((FIXTURES / "weakrod").glob("*.png")):
            if path.name.startswith("wall_"):
                continue
            with self.subTest(name=path.name):
                crop = cv2.imread(str(path))
                if crop.shape[:2] != (60, 590):
                    continue
                frame = np.zeros((1080, 1920, 3), np.uint8)
                frame[920:980, 700:1290] = crop
                self.assertEqual((), read_bar(frame).walls)

    def test_hold_with_a_blue_over_its_band(self):
        # n150: the band read blue-green, only the left square was a green
        # zone, the hold was not seen on the way right.
        reading = read_bar(self.frame("hold_blue_band.png"))
        self.assertEqual(1, len(reading.holds), reading.line())
        hold = reading.holds[0]
        self.assertAlmostEqual(962, hold.left.start, delta=4)
        self.assertAlmostEqual(1094, hold.right.end, delta=4)
        self.assertFalse(any(962 < b.centre < 1094 for b in reading.blue), reading.line())

    def test_yellow_under_the_cursor_reads_narrow(self):
        # thin1: 22 px (1127-1149) under the cursor; YellowMemory keeps it.
        reading = read_bar(self.frame("thin_covered.png"))
        self.assertLess(reading.yellow[0].width, 16)


class WallPlanTest(unittest.TestCase):
    WALL = (Zone(1095, 1104),)

    def test_blue_before_a_block_is_pressed_not_the_yellow_behind_it(self):
        # bounce4 (V1b f12, FAIL): running right, blue 1061-1094, a block at
        # 1095-1104 and a yellow behind it; the tool waited for the yellow
        # and the cursor turned back at the block.
        r = BarReading(1020.0, (Zone(1035, 1094), Zone(1140, 1160)), (Zone(1124, 1135),), walls=self.WALL)
        p = planner.plan(r, 360.0, *planner.bounds(r, 360.0))
        self.assertEqual("blue", p.kind)
        self.assertLess(p.target, 1095)

    def test_block_behind_does_not_bound(self):
        r = BarReading(1110.0, (Zone(1140, 1180),), walls=self.WALL)
        self.assertEqual((planner.CURSOR_LEFT, planner.CURSOR_RIGHT), planner.bounds(r, 300.0))
        self.assertEqual((1099.5, planner.CURSOR_RIGHT), planner.bounds(r, -300.0))

    def test_speed_turns_at_a_block(self):
        speed = planner.Speed()
        for i, x in enumerate((1040, 1055, 1070, 1085)):
            speed.add(x, i * 0.05, walls=self.WALL)
        # 1085 → 1099.5 → back to 1085 0.1 s later.
        speed.add(1084, 0.25, walls=self.WALL)
        self.assertAlmostEqual(-300, speed.value, delta=20)

    def test_wall_memory_needs_two_looks_and_keeps_a_fading_block(self):
        memory = planner.WallMemory()
        one = memory.update(BarReading(1000.0, walls=self.WALL), 0.0)
        self.assertEqual((), one.walls)
        two = memory.update(BarReading(1020.0, walls=self.WALL), 0.03)
        self.assertEqual(self.WALL, two.walls)
        faded = memory.update(BarReading(1090.0), 0.2)
        self.assertEqual(self.WALL, faded.walls)
        gone = memory.update(BarReading(1000.0), 0.7)
        self.assertEqual((), gone.walls)


    def test_no_press_while_the_cursor_is_on_a_block(self):
        # Live 2K round 8 n224 (深淵, MISS): block 955-964 at a blue's near
        # edge, cursor 961 on it; the press aimed past it and the cursor
        # turned back.
        wall = (Zone(955, 964),)
        speed = planner.Speed()
        for i, x in enumerate((871, 886, 901, 916, 931, 946)):
            speed.add(x, i * 0.05, walls=wall)
        r = BarReading(961.0, (Zone(966, 1050),), walls=wall)
        d = planner.decide(r, speed, now=0.30, age=0.0, look_gap=0.03)
        self.assertEqual("look", d.action, d.why)
        self.assertIn("白块", d.why)

    def test_a_touched_block_is_spent_once_the_cursor_leaves(self):
        memory = planner.WallMemory()
        memory.update(BarReading(900.0, walls=self.WALL), 0.0)
        self.assertEqual(self.WALL, memory.update(BarReading(1060.0, walls=self.WALL), 0.05).walls)
        # On it: still a block (it turns the cursor now).
        self.assertEqual(self.WALL, memory.update(BarReading(1098.0, walls=self.WALL), 0.10).walls)
        # Back off it, the block still fading on screen: no longer a bound.
        left = memory.update(BarReading(1080.0, walls=self.WALL), 0.15)
        self.assertEqual((), left.walls)
        self.assertEqual((planner.CURSOR_LEFT, planner.CURSOR_RIGHT), planner.bounds(left, 300.0))


class HazardFramesTest(unittest.TestCase):
    """Live 2K round 8 亞特蘭蒂斯 (經典竿) frames, crops x700-1290 y920-980:
    a press on the 圓球 did nothing, on the purple mark cost 3 s, the 大嘴
    bites.  繁中 game; the bar has no text, 简中 is the same picture."""

    frame = staticmethod(SkillFramesTest.frame)
    CASES = (
        # name, a hazard that must be read (start, end), blue that must stay
        ("hazard_ball_on_blue.png", (965, 1005), Zone(1146, 1176)),
        ("hazard_mouth_on_blue.png", (1095, 1158), Zone(1043, 1090)),
        ("hazard_purple_on_blue.png", (890, 934), Zone(799, 885)),
        ("hazard_mouth_beside_blue.png", (795, 860), Zone(864, 978)),
        ("hazard_purple_between_green.png", (1083, 1130), Zone(831, 954)),
    )

    def test_hazards_are_read_and_cut_out(self):
        for name, (start, end), blue in self.CASES:
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertTrue(any(z.start <= start and end <= z.end for z in reading.hazards), reading.line())
                # ±3 px: the rim rows are left out of a hazard (round 11)
                self.assertTrue(
                    any(abs(z.start - blue.start) <= 3 and abs(z.end - blue.end) <= 3 for z in reading.blue), reading.line()
                )
                for zone in reading.blue + reading.yellow:
                    for hazard in reading.hazards:
                        self.assertFalse(zone.start < hazard.end and hazard.start < zone.end, reading.line())

    def test_mouth_splits_its_blue(self):
        # The mouth sits in the middle of one blue: both ends stay.
        reading = read_bar(self.frame("hazard_mouth_on_blue.png"))
        self.assertEqual(2, len(reading.blue), reading.line())

    def test_green_square_edge_is_not_a_leaf(self):
        # A green square's dark edge matches the ball's olive leaves; the
        # purple mark between two squares is cut alone.
        reading = read_bar(self.frame("hazard_purple_between_green.png"))
        self.assertEqual(1, len(reading.hazards), reading.line())
        self.assertGreater(reading.hazards[0].start, 1070, reading.line())

    def test_plan_never_aims_at_a_hazard(self):
        for name, _hazard, _blue in self.CASES:
            reading = read_bar(self.frame(name))
            for speed in (300, -300, 600, -600):
                with self.subTest(name=name, speed=speed):
                    plan = planner.plan(reading, speed)
                    if plan is None:
                        continue
                    for hazard in reading.hazards:
                        self.assertFalse(hazard.start <= plan.target <= hazard.end, (reading.line(), plan))

    def test_cursor_glow_is_not_a_hazard(self):
        # The gold frame's red cursor glows purple and pink 12 px each side.
        for name in ("red_cursor_789.png", "red_cursor_881.png", "red_cursor_824_shells.png"):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertIsNotNone(reading.cursor)
                for hazard in reading.hazards:
                    self.assertFalse(hazard.holds(reading.cursor, -6), reading.line())

    def test_no_hazards_on_plain_frames(self):
        for path in sorted((FIXTURES / "weakrod").glob("*.png")) + [
            FIXTURES / "skills" / n for n in ("wall_on_blue.png", "wall_alone.png", "wall_on_yellow.png", "hold_blue_band.png", "thin_covered.png")
        ]:
            with self.subTest(name=path.name):
                crop = cv2.imread(str(path))
                if crop.shape[:2] != (60, 590):
                    continue
                frame = np.zeros((1080, 1920, 3), np.uint8)
                frame[920:980, 700:1290] = crop
                self.assertEqual((), read_bar(frame).hazards)


class TrackPaceTest(unittest.TestCase):
    """The fish on the line above the bar (live 2K round 8, 繁中; no text,
    简中 the same).  Crops x700-1290 y880-920."""

    @staticmethod
    def frame(name):
        crop = cv2.imread(str(FIXTURES / "track" / name))
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[880:920, 700:1290] = crop
        return frame

    def test_distance_left_is_read(self):
        from src.tasks.fishing.bar import read_track

        for name, left in (
            # Ends fitted on round 9 (447 looks against the distance shown).
            ("start_4200cm.png", 0.975),
            ("f7_4670cm_8s.png", 0.81),
            ("f22_3560cm_16s.png", 0.39),
            # Got away 2220 of 4200 cm short (53 %).
            ("f8_4200cm_18s.png", 0.53),
            ("last_hit.png", 0.03),
        ):
            with self.subTest(name=name):
                self.assertAlmostEqual(left, read_track(self.frame(name)), delta=0.03)
        self.assertIsNone(read_track(np.zeros((1080, 1920, 3), np.uint8)))
        self.assertIsNone(read_track(SkillFramesTest.frame("wall_alone.png")))

    def test_pace(self):
        pace = planner.Pace(0.0)
        pace.see(None)
        self.assertFalse(pace.hurry(10.0))
        # f7 (4670 cm, got away): 18 % done in 8 s.
        pace.see(0.82)
        self.assertFalse(pace.hurry(3.0))
        self.assertTrue(pace.hurry(8.0))
        # A 深淵 fish caught in 14 s: 59 % done at 9 s.
        pace = planner.Pace(0.0)
        pace.see(0.41)
        self.assertFalse(pace.hurry(9.0))
        # f22 (3560 cm, got away): 61 % done at 16 s.
        pace = planner.Pace(0.0)
        pace.see(0.39)
        self.assertTrue(pace.hurry(16.0))
        # Nothing done after 4 s.
        pace = planner.Pace(0.0)
        pace.see(1.0)
        self.assertTrue(pace.hurry(4.5))

    def test_hurry_presses_a_lone_13_px_yellow(self):
        reading = BarReading(cursor=800, blue=(Zone(880, 1030),), yellow=(Zone(1050, 1063),))
        self.assertEqual("blue", planner.plan(reading, 300).kind)
        self.assertEqual("yellow", planner.plan(reading, 300, lone=planner.RISKY_THIN).kind)
        # Under 12 px stays a fallback even then.
        thin = BarReading(cursor=800, blue=(Zone(880, 1030),), yellow=(Zone(1050, 1060),))
        self.assertEqual("blue", planner.plan(thin, 300, lone=planner.RISKY_THIN).kind)

    def test_decide_with_hurry(self):
        def speed():
            s = planner.Speed()
            for i, x in enumerate((830, 845, 860, 875, 890)):
                s.add(x, i * 0.05)
            return s

        reading = BarReading(cursor=905, blue=(Zone(1000, 1100),), yellow=(Zone(925, 938),))
        calm = planner.decide(reading, speed(), now=0.25, age=0.0, look_gap=0.03)
        self.assertNotEqual("yellow", calm.kind, calm.why)
        rushed = planner.decide(reading, speed(), now=0.25, age=0.0, look_gap=0.03, hurry=True)
        self.assertEqual("yellow", rushed.kind, rushed.why)


class Round9Test(unittest.TestCase):
    """Live 2K round 9 (天空島 / 亞特, 經典竿)."""

    def test_same_frame_adds_nothing_to_the_speed(self):
        before = BarReading(1036.0, (Zone(1078, 1112),), (Zone(1148, 1161),))
        self.assertTrue(planner.same_frame(before, BarReading(1036.0, (Zone(1078, 1112),), (Zone(1148, 1161),))))
        # The blue shrank: a new frame, even with the cursor where it was.
        self.assertFalse(planner.same_frame(before, BarReading(1036.0, (Zone(1080, 1110),), (Zone(1148, 1161),))))
        self.assertFalse(planner.same_frame(None, before))
        speed = planner.Speed()
        for t, x in ((0.0, 966.5), (0.031, 977.5), (0.094, 990.0), (0.125, 1001.0)):
            speed.add(x, t)
        v = speed.value
        speed.add(1001.0, 0.125)  # the repeat, taken when the first copy was
        self.assertEqual(v, speed.value)
        self.assertEqual(4, speed.count)

    def test_a_narrow_blue_beats_a_sure_fail(self):
        # 天空島 n14 10.0 s: blue 1003-1115 0.85 s ahead, nothing else; it was
        # given up (10 px at arrival by the worked-out shrink) and the lap
        # was a FAIL.
        r = BarReading(cursor=812.0, blue=(Zone(1003, 1115),))
        p = planner.plan(r, 289.0)
        self.assertIsNotNone(p)
        self.assertEqual("blue", p.kind)
        self.assertAlmostEqual(1059, p.target, delta=6)
        # One gone by then is not aimed at.
        self.assertIsNone(planner.plan(BarReading(cursor=812.0, blue=(Zone(1080, 1110),)), 289.0))

    def test_no_blind_press_by_a_hazard(self):
        # 亞特 n19: hidden behind the purple mark (1040-1075), worked out at
        # 1117, really ~1078 -> the press touched the mark (3 s).
        ghost = planner.Ghost()
        ghost.see(1000.0, 300.0, 0.0)
        reading = BarReading(blue=(Zone(1060, 1180),), hazards=(Zone(1040, 1075),))
        self.assertIsNone(planner.blind(reading, ghost, now=0.30))
        far = BarReading(blue=(Zone(1060, 1180),), hazards=(Zone(800, 830),))
        d = planner.blind(far, planner_ghost(), now=0.30)
        self.assertIsNotNone(d)
        self.assertEqual("blue", d.kind)


class RedCursorReadAsMarkTest(unittest.TestCase):
    """4K long1: the red cursor beside another red run (the mouth's glow or
    counter, the lightning) gave no cursor and its own glow read as a narrow
    别按 that ran along with it; never pressed, the cursor ran to the end."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "red_as_mark" / name))
        frame[900 : 900 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_the_mark_under_the_red_star_is_the_cursor(self):
        for name, x in (
            ("E2_f241_10.593_x845.webp", 845),  # 亞特 gold frame, shells
            ("F1_f130_12.563_x852.webp", 852),  # 天空 芙拉薇亞, mouth + ink
            ("F1_f107_4.656_x1185.webp", 1185),  # mouth + tornado foot
            ("F1_f12_11.985_x842.webp", 842),  # 雷鳴鰻魚 lightning
            ("F1_f34_11.969_x865.webp", 865),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertTrue(reading.valid, reading.line())
                self.assertAlmostEqual(x, reading.cursor, delta=3)
                self.assertTrue(reading.red)
                for hazard in reading.hazards:
                    self.assertFalse(hazard.holds(reading.cursor), reading.line())

    def test_no_star_no_cursor(self):
        # The same frame with the star's tip blacked out: the mark stays a mark.
        frame = self.frame("F1_f130_12.563_x852.webp")
        frame[900:927, 820:885] = 0
        with mock.patch.object(bar_file, "RED_LOOSE", False):
            self.assertIsNone(read_bar(frame).cursor)
        # The red line inside the bar is still there (bar._loose_red).
        self.assertAlmostEqual(852, read_bar(frame).cursor, delta=3)


@unittest.skipUnless(planner.BLIND_TIMED, "timed blind presses are off (live 4K H1: 3 MISS of 7 judged)")
class TimedBlindPressTest(unittest.TestCase):
    """4K long1 天空 芙拉薇亞 f107 9.52 s: seen once at 789 after a hit
    (371 px/s, the fish's speed), then hidden 0.35 s under the ink while it
    crossed the yellow 911-940; no press, the lap ended in a FAIL."""

    def ghost(self):
        ghost = planner.Ghost()
        ghost.see(789.0, 371.0, 0.0)
        return ghost

    def test_a_hidden_yellow_is_not_timed(self):
        # 2K 芙拉薇亞 (flavia_blind.md): a timed press would have landed in
        # 15 of 35 hidden yellows, in 19 of 20 blues ≥30 px.
        reading = BarReading(yellow=(Zone(911, 940),))
        ghost = self.ghost()
        self.assertIsNone(planner._blind_timed(reading, ghost, 0.30, 0.05, 0.04, ghost.where(0.30)))
        with mock.patch.object(planner, "BLIND_TIMED_KINDS", ("yellow", "blue")), mock.patch.object(planner, "BLIND_TIMED_MIN_WIDTH", 0.0):
            self.assertIsNotNone(planner._blind_timed(reading, ghost, 0.30, 0.05, 0.04, ghost.where(0.30)))

    def test_the_hidden_cursor_is_pressed_for_a_wide_blue_middle(self):
        reading = BarReading(blue=(Zone(900, 940),))
        d = planner.blind(reading, self.ghost(), now=0.28, delay=0.05, look_gap=0.04)
        self.assertIsNotNone(d)
        self.assertEqual(("press_after", "blue"), (d.action, d.kind))
        land = 789.0 + 371.0 * (0.28 + d.wait + 0.05)
        self.assertAlmostEqual(920.0, land, delta=2.0)

    def test_not_after_hidden_too_long(self):
        ghost = planner.Ghost()
        ghost.see(789.0, 371.0, 0.0)
        # A blue held between two yellows (it does not shrink), its middle
        # reached 0.70 s after the last sight.
        reading = BarReading(blue=(Zone(1030, 1070),), yellow=(Zone(1020, 1030), Zone(1070, 1080)))
        timed = planner._blind_timed(reading, ghost, 0.63, 0.05, 0.04, ghost.where(0.63))
        self.assertIsNone(timed)
        with mock.patch.object(planner, "BLIND_TIMED_MAX_HIDDEN", 9.0):
            self.assertIsNotNone(planner._blind_timed(reading, ghost, 0.63, 0.05, 0.04, ghost.where(0.63)))

    def test_a_one_look_hide_is_waited_out(self):
        # 4K replay 天空 f2: hidden 0.03 s, the timed press took a blue
        # where the next look went on to a CRIT.
        ghost = planner.Ghost()
        ghost.see(900.3, 371.0, 0.27)
        reading = BarReading(yellow=(Zone(911, 940),))
        self.assertIsNone(planner.blind(reading, ghost, now=0.30, delay=0.05, look_gap=0.04))

    def test_not_for_a_zone_too_narrow_for_the_guess(self):
        reading = BarReading(yellow=(Zone(916, 935),))
        for now in (0.25, 0.28, 0.30, 0.32):
            self.assertIsNone(planner.blind(reading, self.ghost(), now=now, delay=0.05, look_gap=0.04))

    def test_not_past_a_hazard_or_round_an_end(self):
        marked = BarReading(yellow=(Zone(911, 940),), hazards=(Zone(870, 890),))
        self.assertIsNone(planner.blind(marked, self.ghost(), now=0.30, delay=0.05, look_gap=0.04))
        ghost = planner.Ghost()
        ghost.see(1200.0, 371.0, 0.0)
        back = BarReading(yellow=(Zone(1200, 1229),))  # reached only after the turn
        self.assertIsNone(planner.blind(back, ghost, now=0.10, delay=0.05, look_gap=0.04))

    def test_a_narrow_blue_is_aimed_at_its_middle(self):
        # 50 px, shrinking: never deep enough for a look to fall in with
        # 20 px kept, but its middle is there to time a press for.
        reading = BarReading(blue=(Zone(966, 1016),))
        ghost = planner.Ghost()
        ghost.see(800.0, 371.0, 0.0)
        self.assertIsNone(planner.blind(reading, ghost, now=0.40, delay=0.05, look_gap=0.04))
        d = planner.blind(reading, ghost, now=0.43, delay=0.05, look_gap=0.04)
        self.assertIsNotNone(d)
        self.assertEqual(("press_after", "blue"), (d.action, d.kind))
        land = 800.0 + 371.0 * (0.43 + d.wait + 0.05)
        self.assertAlmostEqual(991.0, land, delta=1.0)


def planner_ghost():
    ghost = planner.Ghost()
    ghost.see(1000.0, 300.0, 0.0)
    return ghost


class Round9bTest(unittest.TestCase):
    """Live 2K round 9b (天空島 經典/命運之線, 亞特 經典)."""

    def test_a_yellow_after_the_blue_is_gone_is_not_waited_for(self):
        # 亞特 f8 15.10 s (4850 cm, hurry): blue 1093-1135 (lap 0.38 s), a
        # 12 px yellow 1190-1202 0.47 s away; the blue was let go -> FAIL.
        r = BarReading(cursor=1045.5, blue=(Zone(1093, 1135),), yellow=(Zone(1190, 1202),))
        p = planner.plan(r, 317.0, lone=planner.RISKY_THIN)
        self.assertEqual("blue", p.kind)
        # Well inside the lap the yellow still comes first.
        r = BarReading(cursor=1045.5, blue=(Zone(1060, 1180),), yellow=(Zone(1190, 1202),))
        self.assertEqual("yellow", planner.plan(r, 317.0, lone=planner.RISKY_THIN).kind)

    def test_lightning_joined_to_a_yellow_is_not_taken(self):
        # 命運之線 f9 n160: yellow 1129-1163 (cursor away), then the red
        # cursor's lightning joined it: 1099-1163 with the cursor at 1107.
        memory = planner.YellowMemory()
        memory.widen(BarReading(1066.0, (Zone(1070, 1100),), (Zone(1129, 1163),)), 0.0)
        memory.widen(BarReading(1080.0, (Zone(1072, 1098),), (Zone(1129, 1163),)), 0.05)
        joined = memory.widen(BarReading(1107.0, (Zone(1081, 1100),), (Zone(1099, 1163),)), 0.10)
        self.assertEqual((Zone(1129, 1163),), joined.yellow)
        # Covered by the cursor: still the reading from away (as before).
        covered = memory.widen(BarReading(1140.0, (), (Zone(1146, 1163),)), 0.15)
        self.assertEqual((Zone(1129, 1163),), covered.yellow)
        # Near the cursor since it showed: the widest, as before.
        fresh = planner.YellowMemory()
        fresh.widen(BarReading(1140.0, (), (Zone(1146, 1163),)), 0.0)
        self.assertEqual((Zone(1129, 1163),), fresh.widen(BarReading(1120.0, (), (Zone(1129, 1163),)), 0.03).yellow)

    def test_a_yellow_seen_while_the_cursor_hid_is_kept(self):
        # 4K s58-s59 芙拉薇亞: hidden under ink over 0.3 s, the cursor came
        # out beside the yellow; the memory had dropped it and took it for
        # the lightning (3 of 6 fights, a 2 s dock each).
        memory = planner.YellowMemory()
        for i, t in enumerate((0.0, 0.05, 0.10)):
            memory.widen(BarReading(700.0 + 30 * i, (Zone(600, 650),), (Zone(900, 930),)), t)
        for t in (0.25, 0.40, 0.55, 0.70):
            memory.see_hidden(BarReading(None, (Zone(600, 650),), (Zone(900, 930),)), t)
        out = memory.widen(BarReading(885.0, (), (Zone(893, 930),)), 0.75)
        self.assertEqual((Zone(900, 930),), out.yellow)
        # Without those hidden looks it is still dropped as before.
        old = planner.YellowMemory()
        for i, t in enumerate((0.0, 0.05, 0.10)):
            old.widen(BarReading(700.0 + 30 * i, (Zone(600, 650),), (Zone(900, 930),)), t)
        self.assertEqual((), old.widen(BarReading(885.0, (), (Zone(893, 930),)), 0.75).yellow)

    def test_lightning_frames(self):
        # The same on the frames, through the memory as the task uses it.
        frames = [
            ("lightning_f09_23.55s_cur1094.png", 0.0),
            ("lightning_f09_23.67s_cur1107.png", 0.07),
        ]
        memory = planner.YellowMemory()
        last = None
        for name, t in frames:
            last = memory.widen(read_bar(SkillFramesTest.frame(name)), t)
        self.assertEqual(1, len(last.yellow), last.line())
        self.assertGreaterEqual(last.yellow[0].start, 1125, last.line())

    def test_cursor_glow_is_not_a_blue(self):
        from src.tasks.fishing.bar import without_glow

        # 經典 f14 n236: a 6 px blue 1150-1156 read 1139-1156 with the
        # cursor at 1142; the press was a MISS.
        self.assertEqual((Zone(1152, 1156),), without_glow((Zone(1139, 1156),), 1142.0))
        # 命運之線 f8 n131: a grey band's rim read as blue 972-991 at 974.
        self.assertTrue(all(z.width < planner.MIN_TARGET_WIDTH for z in without_glow((Zone(972, 991),), 974.0)))
        # A wide blue the cursor runs through, or one away from it, stays.
        self.assertEqual((Zone(900, 1000),), without_glow((Zone(900, 1000),), 950.0))
        self.assertEqual((Zone(1081, 1096),), without_glow((Zone(1081, 1096),), 1107.0))
        # The frame: blue 1081-1100 beside the cursor at 1107 loses its glow end.
        reading = read_bar(SkillFramesTest.frame("lightning_f09_23.67s_cur1107.png"))
        self.assertTrue(all(z.end <= 1098 for z in reading.blue), reading.line())


class SpeedLineTest(unittest.TestCase):
    def test_one_odd_look_moves_the_speed_less(self):
        # A 300 px/s cursor, looks every 30 ms, the last one read 8 px ahead
        # (round 9b: early MISSes read the speed 13-35 % fast).
        speed = planner.Speed()
        xs = [800 + 300 * i * 0.03 for i in range(10)]
        xs[-1] += 8
        for i, x in enumerate(xs):
            speed.add(x, i * 0.03)
        ends = (xs[-1] - xs[-4]) / 0.09
        self.assertLess(abs(speed.value - 300), abs(ends - 300))
        self.assertLess(abs(speed.value - 300), 0.7 * abs(ends - 300))

    def test_steady_cursor_and_bounce(self):
        speed = planner.Speed()
        for i in range(8):
            speed.add(900 + 300 * i * 0.03, i * 0.03)
        self.assertAlmostEqual(300, speed.value, delta=1)
        self.assertEqual(4, speed.count)
        # Turning at the right end: the sign flips at once.
        speed = planner.Speed()
        for i, x in enumerate((1150, 1180, 1210, 1220)):
            speed.add(x, i * 0.1)
        speed.add(1202, 0.5)
        self.assertLess(speed.value, -150)


class Round9cTest(unittest.TestCase):
    """Live 2K round 9c (天空島 命運之線, 亞特 經典)."""

    frame = staticmethod(SkillFramesTest.frame)

    def test_fail_sparks_are_not_part_of_a_yellow(self):
        # n42: after a FAIL an orange spark beside the yellow 884-915 was
        # bridged into it (866-915), the cursor far away; pressed early.
        reading = read_bar(self.frame("spark_f03_16.39s_cur800.png"))
        self.assertEqual(1, len(reading.yellow), reading.line())
        self.assertAlmostEqual(884, reading.yellow[0].start, delta=2)
        self.assertAlmostEqual(915, reading.yellow[0].end, delta=2)

    def test_ball_leaves_are_not_a_yellow(self):
        # 深淵 9b f2: the 圓球's leaves read as a 17 px yellow 977-994.
        reading = read_bar(self.frame("ball_leaves_f02_10.53s_cur941.png"))
        self.assertEqual((), reading.yellow, reading.line())

    def test_a_press_keeps_off_a_hazard_beside_a_zone(self):
        # n208: blue ended at the purple mark, 24 px left; the press slid
        # into the mark (4 s).
        r = BarReading(cursor=880.0, blue=(Zone(910, 934),), hazards=(Zone(934, 985),))
        off = planner.off_hazards(r)
        self.assertEqual((Zone(910, 914),), off.blue)
        self.assertEqual(off, planner.off_hazards(off))
        p = planner.plan(r, 300.0)
        self.assertTrue(p is None or p.target <= 934 - planner.HAZARD_EDGE_ROOM, p)
        # A zone away from it is left alone.
        far = BarReading(cursor=880.0, blue=(Zone(900, 960),), hazards=(Zone(1000, 1040),))
        self.assertIs(far, planner.off_hazards(far))

    def test_the_delay_goes_up_only_a_step_a_hit(self):
        # 天空島 f1: early reads of ~110 ms pulled the delay to 112 ms (real ~63).
        timing = planner.Timing()
        d = planner.Decision("press", "yellow", speed=300.0, send_x=1000.0)
        for _ in range(4):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.112))
        self.assertLessEqual(timing.delay, planner.PRESS_DELAY + 4 * planner.DELAY_STEP + 0.001)
        # Down it follows once the real reads are most of the last 15.
        for _ in range(12):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * 0.063))
        self.assertLessEqual(timing.delay, 0.08)


class Round9dTest(unittest.TestCase):
    """Live 2K round 9d (天空島 命運之線, 深淵 / 亞特 經典)."""

    def test_a_gap_before_the_purple_mark_is_still_against_it(self):
        # f15 n236 (6200 cm, got away): blue 1008-1037, purple from 1045
        # (a green between); pressed, slid into the mark with 3.5 s left.
        r = BarReading(cursor=900.0, blue=(Zone(1008, 1037),), hazards=(Zone(1045, 1090),))
        off = planner.off_hazards(r)
        self.assertEqual((Zone(1008, 1025),), off.blue)
        p = planner.plan(r, 300.0)
        self.assertTrue(p is None or p.target <= 1025, p)

    def test_gold_frame_end_is_not_part_of_a_yellow(self):
        reading = read_bar(SkillFramesTest.frame("gold_end_f03_8.12s_cur857.png"))
        right = [z for z in reading.yellow if z.start > 1100]
        self.assertEqual(1, len(right), reading.line())
        self.assertAlmostEqual(1226, right[0].end, delta=2)

    def test_lightning_alone_by_the_cursor_is_not_a_yellow(self):
        # n167: no yellow at 968; the lightning read 962-977 there, MISS.
        memory = planner.YellowMemory()
        for i, x in enumerate((900.0, 915.0, 930.0)):
            memory.widen(BarReading(x, (Zone(1000, 1080),), (Zone(1150, 1170),)), i * 0.03)
        r = memory.widen(BarReading(968.0, (Zone(1000, 1080),), (Zone(962, 977), Zone(1150, 1170))), 0.12)
        self.assertEqual((Zone(1150, 1170),), r.yellow)
        # At a lap's first looks a yellow by the cursor is taken.
        fresh = planner.YellowMemory()
        self.assertEqual((Zone(962, 977),), fresh.widen(BarReading(968.0, (), (Zone(962, 977),)), 0.0).yellow)


class Round9eTest(unittest.TestCase):
    """Live 2K round 9e (天空島 命運之線)."""

    def test_a_two_look_jump_waits_for_a_third_look(self):
        # V3 n139: carried 301 after a hit, the next look read 577 → early MISS.
        speed = planner.Speed()
        speed.reset(prior=301.0)
        speed.add(790.0, 0.0)
        speed.add(812.0, 0.038)  # 579 px/s over one odd gap
        self.assertEqual(301.0, speed.value)
        speed.add(823.0, 0.076)
        self.assertNotEqual(301.0, speed.value)

    def test_a_close_reading_or_a_stop_is_taken_as_read(self):
        speed = planner.Speed()
        speed.reset(prior=300.0)
        speed.add(790.0, 0.0)
        speed.add(801.0, 0.04)  # 275: within 30 %
        self.assertAlmostEqual(275.0, speed.value, delta=1)
        speed = planner.Speed()
        speed.reset(prior=300.0)
        speed.add(865.0, 0.0)
        speed.add(865.0, 0.04)  # held by a hit: not the carried speed
        self.assertLess(abs(speed.value), planner.STILL_SPEED)

    def test_a_still_cursor_right_after_a_press_is_not_pressed(self):
        # n143/n189/n203: 865 865 866 - - 865 after a hit, 「游标停在blue里」 → MISS.
        reading = BarReading(865.0, (Zone(851, 952),), (), (), ())

        def decide(since):
            speed = planner.Speed()
            for i in range(5):
                speed.add(865.0 + (i % 2) * 0.5, i * 0.05)
            return planner.decide(reading, speed, now=0.3, age=0.0, look_gap=0.04, since_press=since)

        self.assertEqual("look", decide(0.6).action)
        self.assertEqual("press", decide(planner.STILL_AFTER_PRESS + 0.1).action)
        self.assertEqual("press", decide(None).action)


class Round9fTest(unittest.TestCase):
    """Live 2K round 9f (天空島 命運之線 f1 4600 cm, f12 6100 cm)."""

    frame = staticmethod(SkillFramesTest.frame)

    def test_red_frame_end_and_mouth_edges_are_not_the_cursor(self):
        # f12: 墨漬 + 大嘴 + 龍捲風 under the 金框; 1250 (frame end), 1073 and
        # 1089 (mouth edges), 1081 (mouth body) were pressed as the cursor.
        for name in (
            "red_frame_end_f12_5.56s.png",
            "red_mouth_edge_f12_5.72s.png",
            "red_mouth_edge_f12_6.38s.png",
            "red_mouth_body_f12_4.00s.png",
        ):
            with self.subTest(name=name):
                self.assertIsNone(read_bar(self.frame(name)).cursor)

    def test_real_red_cursors_still_read(self):
        for name, x in (
            ("red_cursor_789.png", 789),
            ("red_cursor_824_shells.png", 824),
            ("red_cursor_881.png", 881),
            ("lightning_f09_23.55s_cur1094.png", 1094),
            ("lightning_f09_23.67s_cur1107.png", 1107),
            ("gold_end_f03_8.12s_cur857.png", 857),
        ):
            with self.subTest(name=name):
                self.assertAlmostEqual(x, read_bar(self.frame(name)).cursor, delta=3)

    def test_first_reads_never_raise_the_delay(self):
        # f1: reads of 122, 64, 159 ms crept it 80 → 100 (really ~63), n7
        # went 17 px early.
        timing = planner.Timing()
        d = planner.Decision("press", "yellow", speed=300.0, send_x=1000.0)
        for ms in (122, 64, 159, 70, 120):
            timing.learn(planner.measured_delay(d, 1000.0 + 300.0 * ms / 1000))
            self.assertLessEqual(timing.delay, planner.PRESS_DELAY + 1e-9)


class Round11Test(unittest.TestCase):
    """Live 4K 天空島 命運之線 6100 cm fish (rounds 10-11, frames downscaled
    to 1080): the 龍捲風 read as a blue around the cursor (pressed, MISS) and
    hid the cursor (the guess pressed 120 px off); the rim read as 别按."""

    @staticmethod
    def bar(name, size=(1920, 1080)):
        crop = cv2.imread(str(FIXTURES / "round11" / name))
        frame = np.zeros((1080, 1920, 3), np.uint8)
        x, y = BAR_CROP_AT
        frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
        if size != (1920, 1080):
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_CUBIC)
        return frame

    def test_a_mouth_away_from_the_swirl_is_not_the_cursor(self):
        # 4K s77 f67 15.6 s: 1006 read on the 大嘴's edge, the cursor in the
        # swirl.  Here a white line on the mouth stands for that edge.
        for name, x, line in (("tornado_ink_f04_13.70s.png", 830, 917), ("tornado_ink_f12_13.44s.png", 995, 1064)):
            with self.subTest(name=name):
                frame = self.bar(name)
                frame[927:972, x : x + 4] = 255
                reading = read_bar(frame)
                self.assertIsNotNone(reading.tornado, reading.line())
                self.assertAlmostEqual(line, reading.cursor, delta=6)
                self.assertTrue(reading.red)

    def test_the_swirl_is_not_a_blue_and_the_cursor_is_its_line(self):
        for name, line, swirl in (
            ("tornado_f04_6.28s.png", 957, (922, 991)),
            ("tornado_f04_6.88s.png", 1180, (1142, 1208)),
            ("tornado_ink_f04_13.70s.png", 917, (889, 945)),
            ("tornado_ink_f12_13.44s.png", 1064, (1042, 1087)),
        ):
            for size in ((1920, 1080), (3840, 2160)):
                with self.subTest(name=name, size=size):
                    reading = read_bar(self.bar(name, size))
                    self.assertIsNotNone(reading.tornado, reading.line())
                    self.assertAlmostEqual(swirl[0], reading.tornado.start, delta=6)
                    self.assertAlmostEqual(swirl[1], reading.tornado.end, delta=6)
                    self.assertAlmostEqual(line, reading.cursor, delta=6)
                    for zone in reading.blue:
                        self.assertFalse(zone.start < swirl[1] and swirl[0] < zone.end, reading.line())
                    self.assertIsNone(planner.inside(reading, 0.0, ("blue",)), reading.line())
                    self.assertIn("龙卷风", reading.line())

    def test_the_rim_is_not_a_hazard(self):
        # 5.97 s: rows 927-930 purple cut 1158-1192 off the blue; 6.50 s:
        # the lit rim (rows 931-934 pink) made 787-1042 and 1121-1226 别按.
        reading = read_bar(self.bar("rim_purple_f04_5.97s.png"))
        self.assertTrue(any(abs(z.start - 1042) <= 4 and abs(z.end - 1184) <= 4 for z in reading.blue), reading.line())
        for name in ("rim_purple_f04_5.97s.png", "rim_pink_f04_6.50s.png"):
            with self.subTest(name=name):
                reading = read_bar(self.bar(name))
                # Only the mouth (787-860) is left.
                self.assertTrue(reading.hazards, reading.line())
                for zone in reading.hazards:
                    self.assertTrue(780 <= zone.start and zone.end <= 870, reading.line())

    def test_pale_things_that_are_not_a_swirl(self):
        # The ball's glass (olive leaves inside): the cursor under it stays
        # unknown; a frame after the catch (no bar) gets no cursor.
        for name in ("ball_glass_not_tornado.png", "no_bar_after_catch.png"):
            with self.subTest(name=name):
                reading = read_bar(self.bar(name))
                self.assertIsNone(reading.cursor, reading.line())
        self.assertIsNone(read_bar(self.bar("ball_glass_not_tornado.png")).tornado)

    def test_ice_crystals_are_not_a_swirl(self):
        for name in ("ice_frost_3.png", "ice_frost_3_mid_bar.png", "ice_frost_3_shells.png", "ice_frost_2_right_low.png"):
            with self.subTest(name=name):
                frame = np.zeros((1080, 1920, 3), np.uint8)
                crop = cv2.imread(str(FIXTURES / "skills" / name))
                frame[860:990, 600 : 600 + crop.shape[1]] = crop
                self.assertIsNone(read_bar(frame).tornado)


class MarksOnTheBarTest(unittest.TestCase):
    """Live 4K long1 亞特 (Leo's screenshot 23:27, fish 257 獅子魚 3500 cm):
    purple wings over the right half of a blue and its yellow."""

    def test_a_blue_cut_at_the_wings_is_not_shrunk_twice(self):
        # Read from Leo's screenshot: cursor 1020, blue 1070-1113, wings
        # 1113-1179.  The end cut 20 px short of the wings shrank on as well:
        # the blue was given up, the lap ended in a FAIL.
        reading = BarReading(1020.0, blue=(Zone(1070, 1113),), hazards=(Zone(1113, 1179),))
        p = planner.plan(reading, 350.0)
        self.assertIsNotNone(p)
        self.assertEqual("blue", p.kind)
        self.assertLessEqual(p.target, 1113 - planner.HAZARD_EDGE_ROOM)

    def test_with_marks_on_the_bar_a_blue_now_beats_a_yellow_later(self):
        # 5 laps: a blue went by while the tool waited for a yellow, the
        # wings came down on the yellow.
        zones = dict(blue=(Zone(900, 1000),), yellow=(Zone(1050, 1070),))
        plain = planner.plan(BarReading(820.0, **zones), 350.0)
        marked = planner.plan(BarReading(820.0, hazards=(Zone(1180, 1220),), **zones), 350.0)
        self.assertEqual("yellow", plain.kind)
        self.assertEqual("blue", marked.kind)


class FishSpeedTest(unittest.TestCase):
    """Long1 亞特 經典 (5 big 金框 fish): every press over a whole run read
    0.97-1.03 of the fish's own speed; 2-3 looks after a hit or a MISS read
    it 35-63 % fast (f241: 493 then 582 for 365, two MISSes, 6 s off, the
    fish got away 40 cm short)."""

    @staticmethod
    def add_run(speed, v, start, t0, n=8, step=0.031):
        for i in range(n):
            speed.add(start + v * step * i, t0 + step * i)

    def fish(self, v=365.0):
        speed = planner.Speed()
        t = 0.0
        for _ in range(3):  # three hits, each a measured run to the right
            self.add_run(speed, v, 800.0, t)
            t += 1.0
            speed.reset(prior=abs(speed.value))
        return speed, t

    def test_the_fish_speed_is_kept(self):
        speed, _ = self.fish()
        self.assertAlmostEqual(365.0, speed.base, delta=2)

    def test_a_fast_short_reading_after_a_hit_is_the_fish_speed(self):
        speed, t = self.fish()
        speed.reset(prior=396.0)  # the press before read a little fast
        self.assertAlmostEqual(365.0, speed.prior, delta=2)
        speed.add(800.5, t)
        speed.add(812.0, t + 0.024)  # one 11 px step in 24 ms: 479 px/s
        self.assertAlmostEqual(365.0, speed.value, delta=2)
        speed.reset()
        speed.add(961.0, t + 1.0)
        speed.add(984.0, t + 1.04)  # 575 px/s
        self.assertAlmostEqual(365.0, speed.value, delta=2)

    def test_a_gold_frame_short_reading_is_half_the_speed(self):
        speed, t = self.fish()
        speed.reset()
        speed.add(900.0, t)
        speed.add(906.0, t + 0.031)  # 194 px/s, read white
        self.assertAlmostEqual(365.0 * planner.RED_RATIO, speed.value, delta=2)

    def test_turning_red_and_white_switches_the_speed_at_once(self):
        # 天空 雷鳴鰻魚 f034: white again at 903, still taken as 123 px/s,
        # the yellow just ahead went by.
        speed, t = self.fish(v=355.0)
        speed.reset(prior=355.0)
        self.add_run(speed, 355.0, 800.0, t, n=6)
        t += 0.2
        speed.add(880.0, t, red=True)
        speed.add(884.4, t + 0.031, red=True)  # 142 px/s, read over two looks
        self.assertAlmostEqual(355.0 * planner.RED_RATIO, abs(speed.value), delta=3)
        for i in range(2, 30):  # 0.87 s red at 141 px/s: its own speed is learned
            speed.add(880.0 + 141 * 0.031 * i, t + 0.031 * i, red=True)
        t += 0.031 * 30
        speed.add(1000.0, t)
        speed.add(1011.0, t + 0.031)
        self.assertAlmostEqual(355.0, speed.value, delta=3)
        speed.add(1022.0, t + 0.062, red=True)  # one red look: a misread
        self.assertAlmostEqual(355.0, speed.value, delta=3)
        speed.add(1033.0, t + 0.093)
        speed.add(1040.0, t + 0.2, red=True)
        speed.add(1044.4, t + 0.231, red=True)
        self.assertAlmostEqual(141.0, abs(speed.value), delta=5)

    def test_a_fast_red_cursor_is_read_as_it_is(self):
        # 天空 芙拉薇亞 6100 cm: red line round the bar, the red cursor runs
        # 1.5x (550 px/s); taken as slow it held 167 px/s for ~0.1 s.
        speed, t = self.fish(v=360.0)
        speed.reset()
        speed.add(900.0, t)
        speed.add(911.0, t + 0.031)
        speed.add(930.0, t + 0.062, red=True)
        speed.add(947.0, t + 0.093, red=True)  # 548 px/s
        self.assertGreater(abs(speed.value), 450)
        for i in range(2, 30):  # its red runs are learned
            speed.add(930.0 + 550 * 0.031 * i, t + 0.062 + 0.031 * i, red=True)
        self.assertAlmostEqual(550.0, abs(speed.value), delta=15)

    def red_fish(self):
        # 天空 芙拉薇亚: white 371, red frame 550 (its red runs learned).
        speed, t = self.fish(v=371.0)
        speed.reset()
        for i in range(30):
            speed.add(800.0 + 550 * 0.031 * i, t + 0.031 * i, red=True)
        return speed, t + 1.0

    def test_after_a_hit_pressed_red_the_first_white_look_takes_white(self):
        # 4K replay f107 9.88 s: pressed while red; after the hit white at 371,
        # the prior stayed 550 over two sights 0.34 s apart: MISS 3 px past.
        speed, t = self.red_fish()
        speed.reset(prior=speed.base)
        self.assertAlmostEqual(550.0, abs(speed.prior), delta=15)  # still red
        speed.add(789.0, t)
        self.assertAlmostEqual(371.0, speed.value, delta=5)

    def test_white_reading_is_not_swapped_with_a_fast_red(self):
        # 4K replay 0c4e7aeaa f107 9.63 s: white 371 taken as 550 (snap took
        # red for the slower one).
        speed, _t = self.red_fish()
        speed.reset()
        speed.red = False  # read white
        self.assertAlmostEqual(371.0, abs(speed.snap(380.0)), delta=1)
        self.assertAlmostEqual(550.0, abs(speed.snap(530.0)), delta=15)

    def test_two_sights_far_apart_beat_the_carried_speed(self):
        speed, t = self.fish(v=371.0)
        speed.reset(prior=550.0)
        speed.add(789.0, t)
        speed.add(789.0 + 371.0 * 0.34, t + 0.34)
        self.assertAlmostEqual(371.0, speed.value, delta=5)

    def test_a_throw_back_is_not_a_run(self):
        # 4K replay 亞特 f160: 1133 -> 766 banked at 1416, fish speed 883.
        speed, t = self.fish(v=350.0)
        speed.reset()
        for i in range(6):
            speed.add(1133.0 - 1416 * 0.031 * i, t + 0.031 * i)
        speed.reset()
        self.assertAlmostEqual(350.0, speed.base, delta=3)

    def test_runs_of_unseen_colour_are_not_the_fish_speed(self):
        # Under the 龍捲風 the red cursor reads white: those runs at 550 made
        # the white speed 478.
        speed, t = self.fish(v=371.0)
        for _ in range(4):
            speed.reset()
            for i in range(10):
                speed.add(800.0 + 550 * 0.031 * i, t + 0.031 * i, colour_seen=False)
            t += 1.0
        speed.reset()
        self.assertAlmostEqual(371.0, speed.base, delta=3)

    def test_a_throw_back_or_a_new_fish_is_read_as_it_is(self):
        speed, t = self.fish()
        speed.reset()
        speed.add(1200.0, t)
        speed.add(1170.0, t + 0.031)  # thrown back, ~970 px/s
        self.assertLess(speed.value, -900)
        fresh = planner.Speed()  # nothing known for a new fish
        fresh.add(800.0, 0.0)
        fresh.add(815.0, 0.031)
        self.assertAlmostEqual(15 / 0.031, fresh.value, delta=1)

    def test_a_whole_run_keeps_its_own_line(self):
        speed, t = self.fish()
        speed.reset()
        self.add_run(speed, 420.0, 800.0, t)  # a real change shows over a run
        self.assertAlmostEqual(420.0, speed.value, delta=10)


class RunLineTest(unittest.TestCase):
    """Round 12: one look's time is ~15 ms uncertain and the game moves the
    cursor in ~11 px steps, so a look is ~5.5 px off its true line; the 亞特
    yellow MISSes had read the speed fast / the cursor ahead."""

    @staticmethod
    def looks(v=350.0, start=800.0, n=12, step=0.031, jitter=(0.012, -0.010, 0.014, -0.012, 0.008, -0.014)):
        out = []
        for i in range(n):
            true_t = i * step
            x = start + v * true_t
            x = start + round((x - start) / 11.0) * 11.0  # game steps
            out.append((x, true_t + jitter[i % len(jitter)]))
        return out

    def test_the_run_line_beats_the_last_looks(self):
        speed = planner.Speed()
        for x, t in self.looks():
            speed.add(x, t)
        self.assertIsNotNone(speed.leg_line())
        self.assertAlmostEqual(350.0, speed.value, delta=350 * 0.05)
        t = 11 * 0.031
        self.assertAlmostEqual(800 + 350 * t, speed.position(t), delta=4)

    def test_a_turn_starts_a_new_run(self):
        speed = planner.Speed()
        for x, t in self.looks(n=8):
            speed.add(x, t)
        self.assertIsNotNone(speed.leg_line())
        last_x, last_t = self.looks(n=8)[-1]
        for i in range(1, 3):
            speed.add(last_x - 11 * i, last_t + 0.031 * i)
        self.assertIsNone(speed.leg_line())  # too few looks the new way yet

    def test_a_changed_speed_is_not_hidden_by_the_line(self):
        # 金框 halves the speed: the run's line follows the newer looks.
        speed = planner.Speed()
        looks = self.looks(n=8, jitter=(0.0,))
        for x, t in looks:
            speed.add(x, t)
        x0, t0 = looks[-1]
        for i in range(1, 9):
            speed.add(x0 + 175 * 0.031 * i, t0 + 0.031 * i)
        self.assertAlmostEqual(175.0, speed.value, delta=175 * 0.2)

    def test_decide_uses_the_line_for_where_the_cursor_is(self):
        speed = planner.Speed()
        looks = self.looks(n=10)
        for x, t in looks[:-1]:
            speed.add(x, t)
        x, t = looks[-1]
        line = speed.position(t)
        self.assertLess(abs(line - (800 + 350 * 9 * 0.031)), 6)
        # The last look reads 12 px ahead: the wait is worked out from the line.
        reading = BarReading(x + 12.0, yellow=(Zone(1000, 1040),), blue=(Zone(1040, 1200),))
        d = planner.decide(reading, speed, now=t + 0.02, age=0.02, look_gap=0.04, delay=0.06)
        v = speed.value
        aim = 1000 + min(planner.entry_room(v), 20.0)
        expected = (aim - (speed.position(t) + v * 0.02)) / v
        self.assertAlmostEqual(expected, d.wait, delta=0.02)


class MouthTest(unittest.TestCase):
    """大嘴 (live 4K 天空島 芙拉薇亞 6100 cm, round 10 raw/mouth, 简中; the
    bar has no text, 繁中 is the same picture): read as a mouth, pressed
    away on a pass with no zone press due first (planner.MOUTH_POP)."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "mouth" / name))
        frame[880 : 880 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_mouths_are_read(self):
        for name, (start, end) in (
            ("count_as_yellow_cur1160.png", (960, 1030)),
            ("cursor_on_mouth_875.png", (840, 898)),
            ("ink_mouth_cur1137.png", (795, 852)),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertEqual(1, len(reading.mouths), reading.line())
                mouth = reading.mouths[0]
                self.assertTrue(mouth.start <= start and end <= mouth.end, reading.line())
                self.assertTrue(any(h.start <= mouth.start and mouth.end <= h.end for h in reading.hazards), reading.line())

    def test_the_count_is_not_a_yellow(self):
        # Its gold digit read as a yellow 992-1001 (pressed on: the mouth).
        reading = read_bar(self.frame("count_as_yellow_cur1160.png"))
        self.assertFalse(any(990 <= z.centre <= 1005 for z in reading.yellow), reading.line())

    def test_round8_mouths_and_no_mouth_on_other_things(self):
        for name, want in (
            ("hazard_mouth_on_blue.png", True),
            ("hazard_mouth_beside_blue.png", True),
            ("red_mouth_body_f12_4.00s.png", True),
            ("hazard_ball_on_blue.png", False),
            ("hazard_purple_on_blue.png", False),
            ("hazard_purple_between_green.png", False),
            ("red_cursor_824_shells.png", False),
            ("lightning_f09_23.55s_cur1094.png", False),
        ):
            with self.subTest(name=name):
                reading = read_bar(SkillFramesTest.frame(name))
                self.assertEqual(want, bool(reading.mouths), reading.line())

    @staticmethod
    def running(v=300.0, x=800.0):
        """A settled run at ``v`` (its line: 6 looks over 0.15 s), the next
        look due at 0.04 with the cursor at ``x``."""
        speed = planner.Speed()
        speed.reset(prior=v)
        for i in range(6):
            t = -0.13 + 0.03 * i
            speed.add(x - v * (0.04 - t), t)
        return speed

    def test_no_mouth_press_on_an_unsettled_speed(self):
        # 2K 12-15 s13 f30 n455 / n458: speeds from 2 looks (wrong way) and
        # from 4 looks still climbing (389 for ~555 red): both MISS.
        reading = BarReading(cursor=971.0, blue=(Zone(770, 790),), hazards=(Zone(927, 1000),), mouths=(Zone(931, 996),))
        speed = planner.Speed()
        speed.reset(prior=500.0)
        speed.add(953.5, 0.0)
        speed.add(952.0, 0.031)
        d = planner.decide(reading, speed, now=0.06, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)
        reading = BarReading(cursor=968.5, blue=(Zone(770, 790),), hazards=(Zone(1035, 1107),), mouths=(Zone(1039, 1103),))
        speed = planner.Speed()
        speed._runs = [371.0, 370.0, 372.0]
        speed._red_runs = [553.0, 557.0]
        speed.red = True
        for t, x in ((0.0, 916.6), (0.06, 932.5), (0.105, 949.8)):
            speed.add(x, t, red=True)
        d = planner.decide(reading, speed, now=0.15, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)

    def test_a_mouth_is_pressed_on_a_short_run_whose_speed_agrees(self):
        # 2K 12-15 s16 f33 24.36-24.50: 3-4 looks at ~291 (real 284-297),
        # this fish's white runs ~290: the 5-look rule let it pass unpressed.
        reading = BarReading(cursor=900.0, blue=(Zone(770, 790),), hazards=(Zone(966, 1036),), mouths=(Zone(970, 1032),))
        speed = planner.Speed()
        speed._runs = [288.0, 292.0, 295.0]
        for i in range(3):  # with this look: 4
            t = 0.06 * i
            speed.add(900.0 - 291.0 * (0.16 - t), t)
        d = planner.decide(reading, speed, now=0.16, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("mouth", d.kind, d.why)

    def test_no_mouth_press_on_a_short_run_when_this_colours_runs_disagree(self):
        # 2K 12-15 s15 f195 12.57: red runs ~420 and ~550; 4 looks read 422
        # for a real 551 (key 38 px off the mouth).
        reading = BarReading(cursor=900.0, blue=(Zone(770, 790),), hazards=(Zone(966, 1036),), mouths=(Zone(970, 1032),))
        speed = planner.Speed()
        speed._runs = [300.0, 302.0]
        speed._red_runs = [420.0, 425.0, 551.0]
        speed.red = True
        for i in range(3):  # with this look: 4
            t = 0.06 * i
            speed.add(900.0 - 422.0 * (0.16 - t), t, red=True)
        d = planner.decide(reading, speed, now=0.16, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)

    def test_no_mouth_press_on_two_looks(self):
        # 2K 12-15 s13 f30 n455: two looks 31 ms apart read -128 for ~+500.
        reading = BarReading(cursor=900.0, blue=(Zone(770, 790),), hazards=(Zone(966, 1036),), mouths=(Zone(970, 1032),))
        speed = planner.Speed()
        speed._runs = [288.0, 292.0, 295.0]
        speed.add(900.0 - 291.0 * 0.15, 0.0)  # with this look: 2
        d = planner.decide(reading, speed, now=0.15, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)

    def test_a_mouth_with_nothing_else_ahead_is_pressed_near_its_left_edge(self):
        # 2K s13-s31 芙拉薇亞: the 19 presses that popped a mouth landed
        # 3-21 px in from its left edge, all going right.
        speed = self.running(300.0, 830.0)
        reading = BarReading(cursor=830.0, blue=(Zone(770, 790),), hazards=(Zone(836, 906),), mouths=(Zone(840, 902),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("press_after", d.action, d.why)
        self.assertEqual("mouth", d.kind)
        self.assertAlmostEqual(852.0, d.send_x + 300.0 * 0.05, delta=4)

    def test_a_mouth_is_not_pressed_going_left(self):
        # Same study: the 6 presses with the cursor going left never popped
        # one (FAIL 2, MISS 1, nothing 3).
        speed = self.running(-300.0, 1000.0)
        reading = BarReading(cursor=1000.0, blue=(Zone(1210, 1230),), hazards=(Zone(936, 1006),), mouths=(Zone(940, 1002),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("look", d.action, d.why)  # its turn comes after the bounce, going right
        self.assertNotIn("0.1", d.why)

    def test_a_zone_before_the_mouth_comes_first(self):
        speed = self.running(300.0, 800.0)
        reading = BarReading(cursor=806.0, blue=(Zone(820, 870),), hazards=(Zone(896, 966),), mouths=(Zone(900, 962),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("blue", d.kind, d.why)

    def test_a_zone_right_after_the_mouth_is_not_given_up_for_it(self):
        # Mouth 0.2 s ahead, the blue 0.45 s: the press goes to the blue.
        speed = self.running(300.0, 800.0)
        reading = BarReading(cursor=806.0, blue=(Zone(925, 990),), hazards=(Zone(836, 906),), mouths=(Zone(840, 902),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("blue", d.kind, d.why)

    def test_a_zone_far_after_the_mouth_waits_for_the_pop(self):
        speed = self.running(300.0, 800.0)
        reading = BarReading(cursor=806.0, blue=(Zone(1150, 1200),), hazards=(Zone(836, 906),), mouths=(Zone(840, 902),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("mouth", d.kind, d.why)

    def test_off_when_switched_off(self):
        speed = self.running(300.0, 800.0)
        reading = BarReading(cursor=806.0, blue=(Zone(1150, 1200),), hazards=(Zone(836, 906),), mouths=(Zone(840, 902),))
        with mock.patch.object(planner, "MOUTH_POP", False):
            d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)


class MouthMemoryTest(unittest.TestCase):
    MOUTH = Zone(900, 965)
    HAZ = (Zone(896, 969),)

    def seen(self, x=800.0, mouths=(MOUTH,), hazards=HAZ):
        return BarReading(cursor=x, blue=(Zone(1100, 1150),), hazards=hazards, mouths=mouths)

    def test_a_mouth_counts_once_seen_over_the_confirm_time(self):
        memory = planner.MouthMemory()
        self.assertEqual((), memory.update(self.seen(), 0.0).mouths)
        self.assertEqual((), memory.update(self.seen(), 0.1).mouths)
        self.assertEqual((self.MOUTH,), memory.update(self.seen(), 0.16).mouths)

    def test_a_shell_burst_over_three_frames_is_not_a_mouth(self):
        # 4K replay G2 f239 17.97-18.06 s: a 貝殼 bursting, read 883-926.
        memory = planner.MouthMemory()
        burst = Zone(883, 926)
        for t in (0.0, 0.045, 0.09):
            self.assertEqual((), memory.update(self.seen(mouths=(burst,), hazards=(Zone(879, 930),)), t).mouths)
        self.assertEqual((), memory.update(self.seen(mouths=(), hazards=()), 0.13).mouths)

    def test_held_while_covered_and_dropped_when_gone(self):
        memory = planner.MouthMemory()
        for t in (0.0, 0.1, 0.2):
            memory.update(self.seen(), t)
        # The red cursor through it: only pieces read, no mouth.
        on_it = memory.update(self.seen(x=930.0, mouths=(), hazards=(Zone(896, 915), Zone(945, 969))), 0.25)
        self.assertEqual((self.MOUTH,), on_it.mouths)
        # Nothing 别按 left there and the cursor away: gone (bitten / popped).
        self.assertEqual((), memory.update(self.seen(x=1000.0, mouths=(), hazards=()), 0.3).mouths)
        # And not past MOUTH_HOLD even under a cover.
        memory = planner.MouthMemory()
        for t in (0.0, 0.1, 0.2):
            memory.update(self.seen(), t)
        self.assertEqual((), memory.update(self.seen(mouths=()), 0.2 + planner.MOUTH_HOLD + 0.05).mouths)

    def test_a_held_mouth_is_a_hazard_too(self):
        memory = planner.MouthMemory()
        for t in (0.0, 0.1, 0.2):
            memory.update(self.seen(), t)
        held = memory.update(self.seen(x=930.0, mouths=(), hazards=(Zone(896, 915),)), 0.25)
        self.assertTrue(any(h.start <= 900 and 965 <= h.end for h in held.hazards), held.line())

    def test_frames_between_the_looks_confirm_it(self):
        # 2K 12-14 s12 f19 8.30: read on 11 of 12 looks, but the looks came
        # 2-5 at a time between 0.67-0.95 s press pauses; with only the
        # looks it never got 0.15 s of sightings in a row.
        looks_only = planner.MouthMemory()
        fed = planner.MouthMemory()
        t = 0.0
        for burst in range(3):
            for _ in range(2):  # two looks 0.05 s apart
                self.assertEqual((), looks_only.update(self.seen(), t).mouths)
                last = fed.update(self.seen(), t)
                t += 0.05
            # the press pause: frames read by _after_press only
            for _ in range(8):
                fed.see(self.seen(x=None), t)
                t += 0.08
        self.assertEqual((), looks_only.update(self.seen(), t).mouths)
        self.assertEqual((self.MOUTH,), fed.update(self.seen(), t).mouths)
        self.assertEqual((self.MOUTH,), last.mouths)

    def test_a_frame_seen_before_the_look_still_counts_as_this_look(self):
        # The loop sees every frame at its capture time; the look's own time
        # is a little earlier (the frame's age): the mouth is still "seen now".
        memory = planner.MouthMemory()
        for t in (0.0, 0.1, 0.2):
            memory.see(self.seen(), t + 0.01)
            memory.update(self.seen(), t)
        on_it = memory.update(self.seen(x=1000.0, hazards=()), 0.2)
        self.assertEqual((self.MOUTH,), on_it.mouths)

    def test_clear_forgets(self):
        memory = planner.MouthMemory()
        for t in (0.0, 0.1, 0.2):
            memory.update(self.seen(), t)
        memory.clear()
        self.assertEqual((), memory.update(self.seen(), 0.25).mouths)


class MouthCommitTest(unittest.TestCase):
    def test_a_mouth_0_2_s_ahead_is_timed_now(self):
        # Live 4K K1 f45: 「0.11s 后到mouth」 waited, the swirl hid the cursor.
        speed = MouthTest.running(500.0, 830.0)
        reading = BarReading(cursor=830.0, blue=(Zone(770, 790),), hazards=(Zone(926, 986),), mouths=(Zone(930, 982),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("press_after", d.action, d.why)
        self.assertEqual("mouth", d.kind)
        self.assertAlmostEqual(942.0, d.send_x + 500.0 * 0.05, delta=4)  # 12 px in from its left edge

    def test_a_zone_still_waits_for_a_closer_look(self):
        speed = MouthTest.running(500.0, 830.0)
        reading = BarReading(cursor=830.0, blue=(Zone(930, 982),))
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("look", d.action, d.why)


class ShockFishTest(unittest.TestCase):
    """Live 4K K1 天空 f31 4600 cm: blue 1066-1138 then yellow 1139-1167
    ahead of the white cursor at 834 (~370 px/s); the yellow was waited
    for, the shock slowed the cursor to ~140 px/s, the blue shrank away,
    FAIL, twice; lost one hit short.  Held all fight the nearer-blue rule
    cost crits (M1 82 -> 51 %): only when a shock window (3.08 s, then
    every 4.035 s, ~0.94 s) falls inside the run."""

    READING = BarReading(cursor=834.0, blue=(Zone(1000, 1138),), yellow=(Zone(1139, 1167),))

    def speed(self, red_runs):
        speed = MouthTest.running(370.0, 834.0)
        speed._runs = [370.0, 368.0, 372.0]
        speed._red_runs = list(red_runs)
        return speed

    def test_a_shock_coming_in_the_run_takes_the_nearer_blue(self):
        speed = self.speed([145.0])
        self.assertTrue(speed.shocky)
        p = planner.plan(self.READING, speed.value, shocky=speed.shocky, fight_t=2.3)
        self.assertEqual("blue", p.kind)

    def test_between_shocks_the_yellow_is_waited_for(self):
        speed = self.speed([145.0])
        p = planner.plan(self.READING, speed.value, shocky=speed.shocky, fight_t=4.3)
        self.assertEqual("yellow", p.kind)

    def test_before_any_shock_the_yellow_is_waited_for(self):
        speed = self.speed([])
        self.assertFalse(speed.shocky)
        p = planner.plan(self.READING, speed.value, shocky=speed.shocky, fight_t=2.3)
        self.assertEqual("yellow", p.kind)

    def test_a_fast_red_is_not_a_shock(self):
        # 芙拉薇亞's red frame: 550 against 371.
        self.assertFalse(self.speed([550.0]).shocky)

    def test_shock_windows(self):
        # 4K scan medians: onsets 3.09/7.12/11.16/15.20/19.22, ends 4.02/8.04/12.08/16.11/20.14.
        for t in (3.1, 7.12, 11.16, 15.2, 19.22, 20.1):
            self.assertTrue(planner.shock_ahead(t, 0.0), t)
        for t in (1.0, 4.3, 5.5, 8.3, 12.4, 18.9):
            self.assertFalse(planner.shock_ahead(t, 0.0), t)
        self.assertTrue(planner.shock_ahead(6.0, 1.0))  # runs into 7.12
        self.assertFalse(planner.shock_ahead(None, 1.0))

    def test_no_timed_press_across_a_shock_edge(self):
        # 2K 12-14 s6 f199 7.20 / f168 19.33: timed white, landed 0.08-0.11 s
        # into a shock window, MISS.
        reading = BarReading(cursor=1016, blue=(Zone(1022, 1062),))
        for fight_t, action in ((7.03, "look"), (8.0, "look"), (5.5, "press_after")):
            with self.subTest(fight_t=fight_t):
                speed = self.speed([145.0])
                speed.reset(prior=370.0)
                speed.add(994, 99.94)
                speed.add(1005, 99.97)
                d = planner.decide(reading, speed, now=100.0, age=0.0, look_gap=0.06, delay=0.05, fight_from=100.0 - fight_t)
                self.assertEqual(action, d.action, d.why)

    def test_a_fish_that_never_shocked_presses_at_the_edge(self):
        reading = BarReading(cursor=1016, blue=(Zone(1022, 1062),))
        speed = self.speed([])
        speed.reset(prior=370.0)
        speed.add(994, 99.94)
        speed.add(1005, 99.97)
        d = planner.decide(reading, speed, now=100.0, age=0.0, look_gap=0.06, delay=0.05, fight_from=100.0 - 7.03)
        self.assertEqual("press_after", d.action, d.why)

    def test_decide_uses_the_fight_clock(self):
        reading = self.READING
        d = planner.decide(reading, self.speed([145.0]), now=0.04, age=0.0, look_gap=0.03, delay=0.05, fight_from=0.04 - 2.3)
        self.assertEqual("blue", d.kind, d.why)
        d = planner.decide(reading, self.speed([145.0]), now=0.04, age=0.0, look_gap=0.03, delay=0.05, fight_from=0.04 - 4.3)
        self.assertEqual("yellow", d.kind, d.why)


class ShockClockTest(unittest.TestCase):
    """2K 12-14 long2k2 s8+s9, 35 雷鳴鰻魚: slow ~130 against ~320 px/s from
    0.15 s before 3.08 + 4.035k s to ~0.85 s after (the 4K clock: 3.08,
    0.94 s).  Run by the 4K clock, a speed line across a window's end read
    254-261 for 353-363 (s8 f2 17.03, f196 16.91: MISS / FAIL)."""

    BASE = 320.0

    def feed(self, clock, pieces, t=0.0, step=0.04):
        """pieces: (seconds, speed) runs of 3-look samples one after another."""
        for seconds, v in pieces:
            end = t + seconds
            while t < end - 1e-9:
                if v is not None:
                    clock.see(t, v, self.BASE)
                t += step
        return t

    def fight(self, clock, onsets, length=1.0, fast=330.0, slow=130.0):
        clock.start_fight()
        t = 0.0
        for on in onsets:
            t = self.feed(clock, [(on - t, fast), (length, slow)], t)
        self.feed(clock, [(0.5, fast)], t)

    def test_the_clock_is_learned_from_whole_windows(self):
        clock = planner.ShockClock()
        self.assertAlmostEqual(planner.SHOCK_FIRST, clock.first)
        for _ in range(3):
            self.fight(clock, [2.93, 2.93 + planner.SHOCK_PERIOD])
            self.assertTrue(clock.seen)
        self.assertAlmostEqual(2.93, clock.first, delta=0.05)
        self.assertAlmostEqual(1.0, clock.length, delta=0.05)
        self.assertTrue(clock.inside(2.95))
        self.assertTrue(clock.inside(3.9))
        self.assertFalse(clock.inside(4.0))
        self.assertFalse(clock.inside(2.85))

    def test_a_short_slowdown_is_no_shock(self):
        # 金框 or a frozen cursor near a forecast start: 2K s8+s9 had 20 such
        # slowdowns on 333 other fish.
        clock = planner.ShockClock()
        self.fight(clock, [3.0, 3.0 + planner.SHOCK_PERIOD], length=0.4)
        self.assertFalse(clock.seen)
        self.assertAlmostEqual(planner.SHOCK_FIRST, clock.first)
        clock.start_fight()
        self.feed(clock, [(3.0, self.BASE), (2.0, 0.0), (1.0, self.BASE)])  # frozen
        self.assertFalse(clock.seen)

    def test_already_slow_after_a_hit_and_speeding_up_at_the_window_end(self):
        # 2K s8 f6 / f13: a hit 0.2-0.3 s before the window, the cursor came
        # back slow; only its speeding up at ~4.0 s was seen.
        clock = planner.ShockClock()
        clock.start_fight()
        t = self.feed(clock, [(2.7, 330.0), (0.75, None), (0.55, 130.0), (0.4, 330.0)])
        self.assertTrue(clock.seen, t)

    def test_not_seen_on_a_fish_with_no_slowdown(self):
        clock = planner.ShockClock()
        self.fight(clock, [])
        self.assertFalse(clock.seen)

    def test_the_run_restarts_at_a_window_end_on_a_seen_fish(self):
        # Slow 130 px/s until the window's end, then 330 px/s: the speed of
        # the run on from the end, not a line through both.
        def run(shock):
            speed = planner.Speed()
            speed._runs = [330.0, 325.0, 335.0]
            speed._red_runs = [130.0]
            x, t, d = 800.0, 100.0, None
            reading = BarReading(cursor=x, blue=(Zone(1150, 1200),))
            for i in range(18):  # 0.12 s after the end
                v = 130.0 if t - 100.0 < 0.6 else 330.0
                x += v * 0.04
                t += 0.04
                d = planner.decide(
                    replace(reading, cursor=x), speed, now=t, age=0.0, look_gap=0.04, delay=0.05,
                    fight_from=100.0 - 3.3, shock=shock,
                )
            return speed.value, d

        clock = planner.ShockClock()
        clock.seen = True
        clock._on, clock._len = [0.0], [0.9]  # window 3.08-3.98: ends at 0.68 here
        new, _ = run(clock)
        old, _ = run(None)
        self.assertAlmostEqual(330.0, new, delta=15.0)
        self.assertLess(old, 300.0)

class MouthTornadoTest(unittest.TestCase):
    def test_no_mouth_press_with_the_swirl_on_the_cursor(self):
        # Live 4K M1 天空 f9 5.33 s: 游标 1046 龙卷风 1014-1082 大嘴 1104-1169, speed read 672: MISS.
        speed = MouthTest.running(500.0, 1046.0)
        reading = BarReading(
            cursor=1046.0, blue=(Zone(867, 951),), hazards=(Zone(1100, 1173),), tornado=Zone(1014, 1082), mouths=(Zone(1104, 1169),),
        )
        d = planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertNotEqual("mouth", d.kind, d.why)
        clean = replace(reading, tornado=Zone(800, 860))
        d = planner.decide(clean, MouthTest.running(500.0, 1046.0), now=0.04, age=0.0, look_gap=0.03, delay=0.05)
        self.assertEqual("mouth", d.kind, d.why)


class FlaviaMouthInSwirlTest(unittest.TestCase):
    """2K s54 f61: her red phase carries the 龍捲風 on the cursor and its
    speed reads jump (777/559/524/447/723); the mouth 1025-1090 went by
    three times unpressed and bit.  Within 0.15 s a press lands inside it."""

    reading = BarReading(
        cursor=1070.0, blue=(Zone(867, 951),), hazards=(Zone(1104, 1169),), tornado=Zone(1040, 1100),
        mouths=(Zone(1104, 1169),), rim=True,
    )

    def pick(self, xs, armed=True):
        speed = planner.Speed()
        speed.reset(prior=450.0)
        for i, x in enumerate(xs):
            speed.add(x, 0.03 * i, red=True, sure=True)
        phase = planner.RedPhase()
        phase.armed = armed
        return planner.decide(self.reading, speed, now=0.03 * len(xs), age=0.0, look_gap=0.03, delay=0.05, red_phase=phase)

    def test_her_near_mouth_in_the_swirl_is_pressed(self):
        d = self.pick([1003, 1016, 1031, 1047, 1061])  # ~480 px/s
        self.assertEqual(("press_after", "mouth"), (d.action, d.kind), d.why)
        d = self.pick([1003, 1016, 1031, 1047, 1061], armed=False)
        self.assertNotEqual("mouth", d.kind, d.why)

    def test_near_her_mouth_an_unsettled_speed_will_do(self):
        speed = planner.Speed()
        speed.reset(prior=None)
        speed.add(1000.0, 0.0, red=True, sure=True)
        self.assertTrue(planner.mouth_speed_ok(speed, 450.0, 0.12, flavia=True))
        self.assertFalse(planner.mouth_speed_ok(speed, 450.0, 0.30, flavia=True))
        self.assertFalse(planner.mouth_speed_ok(speed, 650.0, 0.12, flavia=True))
        self.assertFalse(planner.mouth_speed_ok(speed, 450.0, 0.12, flavia=False))

    def test_not_on_a_speed_faster_than_she_runs(self):
        d = self.pick([980, 1000, 1025, 1048, 1068])  # ~700 px/s at the end
        self.assertNotEqual("mouth", d.kind, d.why)


class CarriedPriorTest(unittest.TestCase):
    """Live 4K 天空 芙拉薇亞: 114 of 336 hits followed by 「还在量游标速度」,
    88 of them after one hidden look wiped the speed the hit carried."""

    def test_kept_while_it_cannot_have_turned(self):
        self.assertEqual(370.0, planner.carried_prior(370.0, 0.5))
        self.assertEqual(370.0, planner.carried_prior(370.0, 1.0))  # 770 + 370 = 1140 < 1171

    def test_dropped_once_it_may_have_reached_the_right_end(self):
        self.assertIsNone(planner.carried_prior(370.0, 1.2))
        self.assertIsNone(planner.carried_prior(550.0, 0.8))

    def test_nothing_to_carry(self):
        self.assertIsNone(planner.carried_prior(None, 0.2))
        self.assertIsNone(planner.carried_prior(-370.0, 0.2))
        self.assertIsNone(planner.carried_prior(370.0, None))


class KeptPlanTest(unittest.TestCase):
    def test_a_short_plan_is_kept_and_pressed_on_time(self):
        look = planner.Decision("look", kind="yellow", wait=0.25, why="0.25s 后到yellow", planned=True)
        kept = planner.kept_plan(look, 10.0, 370.0, 365.0)
        self.assertIsNotNone(kept)
        d = planner.kept_press(kept, 10.1, delay=0.05)
        self.assertEqual(("press_after", "yellow"), (d.action, d.kind))
        self.assertAlmostEqual(0.1, d.wait, places=6)

    def test_too_late_or_too_far_or_not_a_plan(self):
        look = planner.Decision("look", kind="yellow", wait=0.25, planned=True)
        self.assertIsNone(planner.kept_press(planner.kept_plan(look, 10.0, 370.0, 365.0), 10.3, delay=0.05))
        far = planner.Decision("look", kind="yellow", wait=0.6, planned=True)
        self.assertIsNone(planner.kept_plan(far, 10.0, 370.0, 365.0))
        late = planner.Decision("look", kind="yellow", wait=0.02, why="来不及按yellow")
        self.assertIsNone(planner.kept_plan(late, 10.0, 370.0, 365.0))
        mouth = planner.Decision("look", kind="mouth", wait=0.2, planned=True)
        self.assertIsNone(planner.kept_plan(mouth, 10.0, 370.0, 365.0))

    def test_only_a_plain_speed_is_kept(self):
        # 4K replay: 芙拉薇亞's kept plans (龍捲風-carried, |v| ~514 against
        # 365) landed in the zone 20/45; plain speeds 27/31.
        look = planner.Decision("look", kind="yellow", wait=0.25, planned=True)
        self.assertIsNotNone(planner.kept_plan(look, 10.0, -400.0, 365.0))
        self.assertIsNone(planner.kept_plan(look, 10.0, 514.0, 365.0))
        self.assertIsNone(planner.kept_plan(look, 10.0, 370.0, None))
        self.assertIsNone(planner.kept_plan(look, 10.0, 370.0, 365.0, red=True))

    def test_not_kept_with_a_tornado_by_the_cursor(self):
        look = planner.Decision("look", kind="yellow", wait=0.25, planned=True)
        near = BarReading(cursor=1000.0, tornado=Zone(1020.0, 1100.0))
        far = BarReading(cursor=900.0, tornado=Zone(1020.0, 1100.0))
        self.assertIsNone(planner.kept_plan(look, 10.0, 370.0, 365.0, reading=near))
        self.assertIsNotNone(planner.kept_plan(look, 10.0, 370.0, 365.0, reading=far))


class InkTest(unittest.TestCase):
    """墨汁 (4K long1 天空 芙拉薇亞 6100 cm, 40 frames hand-read): black
    blots over the bar; the zones and the cursor run on under them."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "ink" / name))
        frame[880 : 880 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_blots_are_read(self):
        for name, blots in (
            ("blue_left_yellow_free_cur928.png", ((855, 940), (1050, 1157))),
            ("blue_left_under_cur997.png", ((798, 838), (855, 959), (1064, 1161))),
            ("yellow_all_under_cur812.png", ((1065, 1265),)),
            ("cursor_under_cur1020.png", ((918, 1059),)),
            ("no_ink_cur939.png", ()),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertEqual(len(blots), len(reading.ink), reading.ink)
                for (a, b), blot in zip(blots, reading.ink):
                    self.assertLessEqual(abs(blot.start - a), 6, reading.ink)
                    self.assertLessEqual(abs(blot.end - b), 12, reading.ink)

    def test_a_yellow_under_a_blot_is_kept(self):
        # K1 f45 9.72: yellow 1077-1104 all under the blot, read none.
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=780, blue=(Zone(1107, 1193),), yellow=(Zone(1077, 1104),)), 9.4)
        reading = memory.update(read_bar(self.frame("yellow_all_under_cur812.png")), 9.72)
        self.assertEqual(1, len(reading.yellow), reading.line())
        self.assertAlmostEqual(1077, reading.yellow[0].start, delta=1)
        self.assertAlmostEqual(1104, reading.yellow[0].end, delta=1)

    def test_a_blue_cut_by_a_blot_goes_on_under_it_shrinking(self):
        # K1 f175: blue 890-1027 at 2.66, read 930-1005 at 3.00 beside the
        # blot 855-940; its hidden left edge came out at 937 at 3.375.
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=850, blue=(Zone(890, 1027),), yellow=(Zone(1193, 1220),)), 2.66)
        reading = memory.update(read_bar(self.frame("blue_left_yellow_free_cur928.png")), 3.00)
        blue = [z for z in reading.blue if z.end > 990]
        self.assertEqual(1, len(blue), reading.line())
        self.assertAlmostEqual(890 + planner.SHRINK_SPEED * 0.34, blue[0].start, delta=4)
        self.assertAlmostEqual(1005, blue[0].end, delta=4)

    def test_kept_only_while_the_blot_covers_it(self):
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(Zone(1100, 1127),)), 0.0)
        ink = (Zone(1080, 1180),)
        reading = memory.update(BarReading(cursor=850, blue=(Zone(905, 995),), ink=ink), 0.1)
        self.assertEqual((Zone(1100, 1127),), reading.yellow)
        # Gone with no blot over it: hit or ended, not kept.
        reading = memory.update(BarReading(cursor=870, blue=(Zone(908, 992),), ink=(Zone(780, 840),)), 0.2)
        self.assertEqual((), reading.yellow)

    def test_not_kept_past_a_blot_or_into_a_new_layout(self):
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(Zone(1100, 1127),)), 0.0)
        ink = (Zone(1080, 1180),)
        late = memory.update(BarReading(cursor=850, blue=(Zone(950, 960),), ink=ink), planner.INK_KEEP + 0.1)
        self.assertEqual((), late.yellow)
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(Zone(1100, 1127),)), 0.0)
        # A whole blue where none was: the zones were laid out anew.
        moved = memory.update(BarReading(cursor=780, blue=(Zone(790, 860),), ink=ink), 0.2)
        self.assertEqual((), moved.yellow)
        self.assertEqual((Zone(790, 860),), moved.blue)

    def test_no_blot_reads_as_it_is(self):
        memory = planner.InkMemory()
        reading = BarReading(cursor=800, blue=(Zone(900, 1000),), yellow=(Zone(1100, 1127),))
        self.assertIs(reading, memory.update(reading, 0.0))

    def test_not_kept_past_its_lap(self):
        # 4K replay of 4405337cc: 28 of 39 kept zones were from a lap
        # already over (a blot lasts ~2.9 s, a lap's zones ~1.8 s).
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, blue=(Zone(900, 960),), yellow=(Zone(1100, 1127),)), 0.0)
        lap = 60 / (2 * planner.SHRINK_SPEED)
        ink = (Zone(1080, 1180),)
        early = memory.update(BarReading(cursor=850, blue=(Zone(910, 950),), ink=ink), lap - planner.INK_LAP_ROOM - 0.05)
        self.assertEqual((Zone(1100, 1127),), early.yellow)
        late = memory.update(BarReading(cursor=850, ink=ink), lap)
        self.assertEqual((), late.yellow)
        # No blue to tell the lap by: kept INK_NO_LAP at most.
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, yellow=(Zone(1100, 1127),)), 0.0)
        self.assertEqual((), memory.update(BarReading(cursor=850, ink=ink), planner.INK_NO_LAP).yellow)

    def test_a_blue_runs_on_under_a_tornado(self):
        # 4K 芙拉薇亞 labels: the swirl over a blue cut it short, the cursor
        # inside it read 「前面没有能按的区」.
        memory = planner.InkMemory()
        memory.update(BarReading(cursor=800, blue=(Zone(900, 1010),)), 0.0)
        reading = memory.update(BarReading(cursor=930, blue=(Zone(960, 1004),), tornado=Zone(900, 955)), 0.1)
        self.assertAlmostEqual(900 + planner.SHRINK_SPEED * 0.1, reading.blue[0].start, delta=1)
        with mock.patch.object(planner, "COVER_TORNADO", False):
            memory = planner.InkMemory()
            memory.update(BarReading(cursor=800, blue=(Zone(900, 1010),)), 0.0)
            reading = memory.update(BarReading(cursor=930, blue=(Zone(960, 1004),), tornado=Zone(900, 955)), 0.1)
            self.assertEqual((Zone(960, 1004),), reading.blue)


class RedPhaseTest(unittest.TestCase):
    """龍捲風 = the red phase (4K long1 芙拉薇亞, 67 swirls): the cursor turns
    red and 1.5x fast (553-557 px/s against 371), the swirl grows on it."""

    @staticmethod
    def white_fish() -> planner.Speed:
        speed = planner.Speed()
        t = 0.0
        for _run in range(planner.BASE_LEGS):
            for i in range(9):
                speed.add(800 + 371 * 0.03 * i, t + 0.03 * i)
            t += 1.0
            speed.reset()
        return speed

    def test_the_cursor_under_a_swirl_runs_at_the_read_red_speed(self):
        speed = self.white_fish()
        self.assertAlmostEqual(371, speed.base, delta=2)
        for i, t in enumerate((5.0, 5.03)):
            x = 850 + 556 * 0.03 * i
            reading = BarReading(cursor=x, blue=(Zone(1100, 1160),), tornado=Zone(x - 30, x + 30))
            planner.decide(reading, speed, now=t, age=0.0, look_gap=0.03)
        self.assertTrue(speed.red)
        self.assertAlmostEqual(556, speed.value, delta=25)


class RedPhaseRimTest(unittest.TestCase):
    """芙拉薇亞's red phase from the rim: once her 龍捲風 has shown 0.3 s, the
    colour (and so the speed) turns at the look the rim turns, not 2 looks
    late (4K S4 12-13: 6 of 17 MISS, 8-52 px)."""

    @staticmethod
    def swirl(x, rim=True):
        return BarReading(cursor=x, blue=(Zone(1200, 1230),), tornado=Zone(x - 30, x + 30), rim=rim)

    def test_armed_only_by_a_swirl_that_stays(self):
        phase = planner.RedPhase()
        for i in range(3):  # a FAIL spark read as a swirl (A3b f6 羅澤亞, 3 frames)
            phase.see(self.swirl(900), 2.19 + 0.03 * i)
        self.assertFalse(phase.armed)
        self.assertIsNone(phase.red(BarReading(cursor=900, blue=(Zone(1000, 1050),), rim=True)))
        for i in range(12):
            phase.see(self.swirl(900), 4.4 + 0.03 * i)
        self.assertTrue(phase.armed)
        self.assertTrue(phase.red(BarReading(cursor=900, blue=(Zone(1000, 1050),), rim=True)))
        self.assertFalse(phase.red(BarReading(cursor=900, blue=(Zone(1000, 1050),))))

    @staticmethod
    def flavia(phase):
        """A 371 px/s fish with a learned red speed of 556, in a red phase."""
        speed = RedPhaseTest.white_fish()
        for i in range(14):
            x = 790 + 556 * 0.03 * i
            planner.decide(RedPhaseRimTest.swirl(x), speed, now=4.4 + 0.03 * i, age=0.0, look_gap=0.03, red_phase=phase)
        speed.reset(prior=556.0)
        return speed

    def test_white_at_once_when_the_rim_goes_off(self):
        phase = planner.RedPhase()
        speed = self.flavia(phase)
        self.assertTrue(phase.armed)
        planner.decide(BarReading(cursor=900, blue=(Zone(1150, 1200),)), speed, now=8.1, age=0.0, look_gap=0.03,
                       red_phase=phase)
        self.assertFalse(speed.red)
        self.assertAlmostEqual(371, speed.value, delta=15)

    def test_red_at_once_when_the_rim_lights(self):
        phase = planner.RedPhase()
        speed = self.flavia(phase)
        speed.reset(prior=371.0)
        planner.decide(BarReading(cursor=900, blue=(Zone(1150, 1200),)), speed, now=12.0, age=0.0, look_gap=0.03,
                       red_phase=phase)
        self.assertFalse(speed.red)
        # The rim lit, no swirl yet (it grows ~0.1 s later): red now.
        planner.decide(BarReading(cursor=1000, blue=(Zone(1150, 1200),), rim=True), speed, now=12.3, age=0.0,
                       look_gap=0.03, red_phase=phase)
        self.assertTrue(speed.red)
        self.assertAlmostEqual(556, abs(speed.value), delta=25)

    def test_no_timed_press_across_the_forecast_edge(self):
        phase = planner.RedPhase()
        speed = RedPhaseTest.white_fish()
        # Phase 1: rim lit from 4.1, swirl from 4.2 (armed).
        planner.decide(BarReading(cursor=850, blue=(Zone(1200, 1230),)), speed, now=4.07, age=0.0, look_gap=0.03,
                       red_phase=phase)
        for i in range(14):
            x = 860 + 556 * 0.03 * i
            reading = BarReading(cursor=x, blue=(Zone(1200, 1230),), rim=True,
                                 tornado=Zone(x - 30, x + 30) if i else None)
            planner.decide(reading, speed, now=4.1 + 0.03 * i, age=0.0, look_gap=0.03, red_phase=phase)
        self.assertTrue(phase.armed)
        self.assertAlmostEqual(4.1, phase.onset, places=2)
        speed.reset(prior=371.0)
        # 12.1 (onset 4.1 + 8.04 = 12.14 ahead), white, just short of a blue.
        reading = BarReading(cursor=1016, blue=(Zone(1030, 1100),))
        speed.add(991, 12.03)
        speed.add(1002, 12.06)
        decision = planner.decide(reading, speed, now=12.1, age=0.0, look_gap=0.06, red_phase=phase)
        self.assertEqual("look", decision.action)
        self.assertIn("红框期快换了", decision.why)
        # Far from the forecast edge the same look presses.
        speed.reset(prior=371.0)
        speed.add(991, 10.03)
        speed.add(1002, 10.06)
        self.assertEqual("press_after", planner.decide(reading, speed, now=10.1, age=0.0, look_gap=0.06, red_phase=phase).action)

    def test_the_rim_of_a_fish_with_no_swirl_changes_nothing(self):
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=371.0)
        phase = planner.RedPhase()
        planner.decide(BarReading(cursor=900, blue=(Zone(1150, 1200),), rim=True), speed, now=3.0, age=0.0,
                       look_gap=0.03, red_phase=phase)
        self.assertFalse(speed.red)


class RedFirstOnsetTest(unittest.TestCase):
    """The first red phase came before her 龍捲風 could arm it (2K 12-14 s1,
    6 fights: swirl 5.06-5.88 s, rim 4.06-4.29 s): her 墨汁 (first at
    2.72-2.84 s, on her alone) arms it and forecasts the first onset."""

    @staticmethod
    def inked(x, fight_t):
        return BarReading(cursor=x, blue=(Zone(1200, 1230),), ink=(Zone(800, 905),))

    def ink_seen(self, phase, speed, fight_from=0.0):
        for i in range(4):
            planner.decide(self.inked(860 + 11 * i, 2.75), speed, now=fight_from + 2.75 + 0.03 * i, age=0.0,
                           look_gap=0.03, fight_from=fight_from, red_phase=phase)

    def test_ink_before_the_first_onset_forecasts_it(self):
        phase = planner.RedPhase()
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=371.0)
        self.ink_seen(phase, speed)
        self.assertTrue(phase.armed)
        self.assertAlmostEqual(planner.RED_FIRST_ONSET, phase.first, places=2)
        # f173 n2608: white, a blue ahead whose key lands past 4.15.
        reading = BarReading(cursor=1016, blue=(Zone(1030, 1100),))
        speed.reset(prior=371.0)
        speed.add(991, 4.03)
        speed.add(1002, 4.06)
        decision = planner.decide(reading, speed, now=4.1, age=0.0, look_gap=0.06, fight_from=0.0, red_phase=phase)
        self.assertEqual("look", decision.action)
        self.assertIn("红框期快换了", decision.why)
        # Well before it the same look presses.
        speed.reset(prior=371.0)
        speed.add(991, 3.03)
        speed.add(1002, 3.06)
        self.assertEqual("press_after", planner.decide(reading, speed, now=3.1, age=0.0, look_gap=0.06, fight_from=0.0,
                                                       red_phase=phase).action)

    def test_sparks_on_the_line_below_are_no_red_phase(self):
        # 4K s77 f35 17.20 s: a hit's sparks under the bar between two
        # phases: the white cursor was taken at 549 px/s, MISS.
        sparks = BarReading(cursor=893, blue=(Zone(970, 1020),), rim_low=True)
        for now, red in ((17.2, False), (12.3, True)):
            with self.subTest(now=now):
                phase = planner.RedPhase()
                speed = RedPhaseTest.white_fish()
                self.ink_seen(phase, speed)
                speed.reset(prior=371.0)
                for i in range(4):
                    planner.decide(BarReading(cursor=849 + 11 * i, blue=(Zone(970, 1020),)), speed,
                                   now=now - 0.03 * (4 - i), age=0.0, look_gap=0.03, fight_from=0.0, red_phase=phase)
                planner.decide(sparks, speed, now=now, age=0.0, look_gap=0.03, fight_from=0.0, red_phase=phase)
                self.assertEqual(red, speed.red)
                self.assertEqual(red, phase.red(sparks, now))
        # The rim above still counts at any time.
        self.assertTrue(phase.red(BarReading(cursor=893, blue=(Zone(970, 1020),), rim=True), 17.2))

    def test_the_rim_once_lit_takes_over(self):
        phase = planner.RedPhase()
        speed = RedPhaseTest.white_fish()
        self.ink_seen(phase, speed)
        phase.see(BarReading(cursor=900, blue=(Zone(1200, 1230),), rim=True), 4.25, 0.0)
        self.assertAlmostEqual(4.25, phase.onset, places=2)
        self.assertFalse(phase.edge_between(4.3, 4.5))
        self.assertTrue(phase.edge_between(4.25 + planner.RED_LENGTH - 0.05, 4.25 + planner.RED_LENGTH))

    def test_a_blot_or_two_is_not_her(self):
        phase = planner.RedPhase()
        for i in range(2):
            phase.see(self.inked(900, 2.8), 2.8 + 0.03 * i, 0.0)
        self.assertFalse(phase.armed)
        self.assertIsNone(phase.first)

    def test_ink_after_the_onset_forecasts_no_first_one(self):
        phase = planner.RedPhase()
        for i in range(4):
            phase.see(self.inked(900, 7.0), 7.0 + 0.03 * i, 0.0)
        self.assertTrue(phase.armed)
        self.assertIsNone(phase.first)

    def test_a_kept_press_across_the_first_onset_is_dropped(self):
        phase = planner.RedPhase()
        for i in range(4):
            phase.see(self.inked(900, 2.8), 2.8 + 0.03 * i, 0.0)
        kept = planner.KeptPlan(3.7, 0.44, "blue", 371.0)
        self.assertIsNone(planner.kept_press(kept, 3.9, 0.06, red_phase=phase))
        self.assertIsNotNone(planner.kept_press(kept, 3.9, 0.06))
        early = planner.KeptPlan(3.0, 0.3, "blue", 371.0)
        self.assertIsNotNone(planner.kept_press(early, 3.1, 0.06, red_phase=phase))


class FlaviaMouthWorthTest(unittest.TestCase):
    """Her 别按 things are 大嘴 that stay where they came: a yellow a little
    further in the lap is still worth the wait on her (2K 12-14 s1: 5 of 37
    blue presses had a yellow 0.17-0.54 s further, half the damage)."""

    reading = BarReading(
        cursor=850, blue=(Zone(900, 960), Zone(1081, 1200)), yellow=(Zone(1050, 1080),),
        hazards=(Zone(760, 830),), mouths=(Zone(764, 826),),
    )

    def pick(self, armed, since_press=None):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=371.0)
        # A run of looks (her yellows are timed only on a settled speed).
        for x, t in ((806, 0.94), (817, 0.97), (828, 1.0), (839, 1.03)):
            speed.add(x, t)
        return planner.decide(self.reading, speed, now=1.06, age=0.0, look_gap=0.03, red_phase=phase, since_press=since_press)

    def test_her_mouth_lets_the_yellow_wait(self):
        self.assertEqual("yellow", self.pick(True).kind)
        self.assertEqual("yellow", self.pick(True, since_press=0.8).kind)

    def test_the_blue_is_taken_when_the_yellow_comes_after_the_lap_clock(self):
        # 2K s13-s31 芙拉薇亞 (flavia_timeouts.json): 2.0-2.4 s after the
        # last press with none since, ~2 s more off the timer (94 times);
        # in 68 a blue or yellow went by while the tool waited.
        self.assertEqual("blue", self.pick(True, since_press=1.7).kind)

    def test_other_fish_marks_still_take_the_blue(self):
        self.assertEqual("blue", self.pick(False).kind)


class FlaviaTimedYellowTest(unittest.TestCase):
    """2K s41-s48 芙拉薇亞: timed yellows at 480+ px/s MISS 21 of 44, and with
    the speed used >10 % off the run's last looks MISS 15 of 32; a MISS takes
    ~2.6 s of her 31 s.  Then the blue on the way is taken instead."""

    reading = BarReading(cursor=850, blue=(Zone(900, 960), Zone(1081, 1200)), yellow=(Zone(1050, 1080),))

    def pick(self, step, armed=True, looks=4):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=step / 0.03)
        for i in range(looks):
            speed.add(850 - step * (looks - i), 1.06 - 0.03 * (looks - i))
        return planner.decide(self.reading, speed, now=1.06, age=0.0, look_gap=0.03, red_phase=phase)

    def test_slow_and_settled_her_yellow_is_timed(self):
        self.assertEqual("yellow", self.pick(11).kind)  # ~367 px/s

    def test_fast_her_blue_is_taken(self):
        self.assertEqual("blue", self.pick(16).kind)  # ~533 px/s

    def test_without_a_run_of_looks_her_blue_is_taken(self):
        self.assertEqual("blue", self.pick(11, looks=1).kind)

    def test_other_fish_keep_the_yellow(self):
        self.assertEqual("yellow", self.pick(16, armed=False).kind)

    def test_a_speed_faster_than_she_runs_is_looked_at_again(self):
        # 2K s41-s54: her presses at >600 px/s MISS 14 of 36.
        d = self.pick(21)  # ~700 px/s
        self.assertEqual(("look", ""), (d.action, d.kind))
        self.assertIn(self.pick(21, armed=False).kind, ("yellow", "blue"))


class FlaviaThinYellowTest(unittest.TestCase):
    """2K s51 芙拉薇亞 f4 6.65 s / f21 15.84 s: the blue behind the cursor, a
    yellow 0.08-0.12 s ahead at 886 / 504 px/s, timed through the thin-yellow
    fallback (not gated): both MISS, 26-62 px short.  And s41-s51 timed
    yellows with the cursor read in a 龍捲風: MISS 21 of 73."""

    def pick(self, step, reading, armed=True):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=step / 0.03)
        for i in range(4):
            speed.add(850 - step * (4 - i), 1.06 - 0.03 * (4 - i))
        return planner.decide(reading, speed, now=1.06, age=0.0, look_gap=0.03, red_phase=phase)

    behind = BarReading(cursor=850, blue=(Zone(700, 790),), yellow=(Zone(905, 935),))

    def test_fast_her_lone_yellow_is_not_timed(self):
        self.assertNotEqual("yellow", self.pick(16, self.behind).kind)  # ~533 px/s

    def test_other_fish_keep_the_lone_yellow(self):
        self.assertEqual("yellow", self.pick(16, self.behind, armed=False).kind)

    def test_slow_her_lone_yellow_is_timed(self):
        self.assertEqual("yellow", self.pick(11, self.behind).kind)

    def sure(self, reading):
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=367.0)
        for i in range(4):
            speed.add(850 - 11 * (4 - i), 1.06 - 0.03 * (4 - i))
        speed.add(850, 1.06)
        return planner.flavia_yellow_sure(speed, speed.value, reading)

    def test_cursor_in_a_swirl_her_yellow_is_not_timed(self):
        self.assertFalse(self.sure(BarReading(cursor=850, yellow=(Zone(1050, 1080),), tornado=Zone(820, 880))))

    def test_swirl_away_from_the_cursor_keeps_it(self):
        self.assertTrue(self.sure(BarReading(cursor=850, yellow=(Zone(1050, 1080),), tornado=Zone(1000, 1040))))
        self.assertTrue(self.sure(BarReading(cursor=850, yellow=(Zone(1050, 1080),))))


class FlaviaMouthFirstTest(unittest.TestCase):
    """2K s41-s48 芙拉薇亞: ~10 大嘴 a fight, 4 mouth presses in 35 fights; a
    zone planned after the mouth (yellow 143 looks, blue 105) kept it from
    being pressed.  A popped mouth costs nothing and the zone after it is
    still hit, so on her the mouth goes first."""

    reading = BarReading(
        cursor=850, blue=(Zone(1081, 1200),), yellow=(Zone(1050, 1080),),
        hazards=(Zone(900, 965),), mouths=(Zone(900, 965),),
    )

    def pick(self, armed):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = RedPhaseTest.white_fish()
        speed.reset(prior=367.0)
        for x, t in ((806, 0.94), (817, 0.97), (828, 1.0), (839, 1.03)):
            speed.add(x, t)
        return planner.decide(self.reading, speed, now=1.06, age=0.0, look_gap=0.03, red_phase=phase)

    def test_her_mouth_before_the_yellow_is_pressed(self):
        self.assertEqual("mouth", self.pick(True).kind)

    def test_other_fish_keep_the_half_second_gap(self):
        self.assertNotEqual("mouth", self.pick(False).kind)


class FlaviaMouthSparseLooksTest(unittest.TestCase):
    """2K s50 f95 12.23 s: her looks 0.1-0.45 s apart, no 3-look line as the
    cursor neared the mouth 1021-1094: 「前面没有能按的区」, not pressed.  Near
    a mouth one of her measured runs for the colour is speed enough."""

    # ~0.19 s from the mouth's aim: past FLAVIA_MOUTH_QUICK, so a run counts.
    reading = BarReading(
        cursor=975, blue=(Zone(1150, 1220),), yellow=(), hazards=(Zone(1021, 1094),), mouths=(Zone(1021, 1094),),
    )

    def pick(self, armed, runs=(365.0,)):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = RedPhaseTest.white_fish()
        speed._runs = list(runs)
        speed.reset(prior=None)
        speed.add(953, 1.0)
        return planner.decide(self.reading, speed, now=1.06, age=0.0, look_gap=0.03, red_phase=phase)

    def test_her_near_mouth_is_pressed_on_a_known_run(self):
        self.assertEqual("mouth", self.pick(True).kind)

    def test_not_on_a_speed_none_of_her_runs_had(self):
        self.assertNotEqual("mouth", self.pick(True, runs=(600.0,)).kind)

    def test_other_fish_wait_for_the_line(self):
        self.assertNotEqual("mouth", self.pick(False).kind)


class SteadyColourSpeedTest(unittest.TestCase):
    def test_white_is_the_base_red_needs_agreeing_runs(self):
        speed = planner.Speed()
        speed._runs = [370.0, 372.0]
        self.assertAlmostEqual(371.0, speed.steady_colour_speed())
        speed.red = True
        self.assertIsNone(speed.steady_colour_speed())  # no red runs yet
        speed._red_runs = [548.0, 556.0]
        self.assertAlmostEqual(552.0, speed.steady_colour_speed())
        speed._red_runs = [420.0, 551.0]  # 2K s15 f195: two red speeds
        self.assertIsNone(speed.steady_colour_speed())

    def test_a_red_plan_is_kept_at_a_steady_red_speed(self):
        # 2K s34 f29 +1.41: 「0.19s 后到yellow」 at ~410 red, then ink.
        planned = planner.Decision("look", kind="yellow", wait=0.19, why="0.19s 后到yellow", planned=True)
        reading = BarReading(cursor=1120.0, yellow=(Zone(1189, 1222),))
        self.assertIsNotNone(planner.kept_plan(planned, 1.41, 410.0, 405.0, False, reading))
        self.assertIsNone(planner.kept_plan(planned, 1.41, 410.0, None, True, reading))


class LapCommitTest(unittest.TestCase):
    """2K s34 f5: a press 0.31 s ahead left to the next look, which came
    ~0.4 s later under ink: the lap ran out (2 s docked).  Near the lap
    clock's end it is timed now."""

    reading = BarReading(cursor=800.0, blue=(Zone(860, 930),))

    def pick(self, since_press, flavia=True):
        speed = MouthTest.running(300.0, 800.0)
        phase = planner.RedPhase()
        phase.armed = flavia
        return planner.decide(
            self.reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05, since_press=since_press, red_phase=phase,
        )

    def test_early_in_the_lap_the_next_look_decides(self):
        self.assertEqual("look", self.pick(0.5).action)
        self.assertEqual("look", self.pick(None).action)

    def test_near_the_lap_end_the_press_is_timed_now(self):
        d = self.pick(1.6)
        self.assertEqual(("press_after", "blue"), (d.action, d.kind))
        self.assertAlmostEqual(895.0, d.send_x + 300.0 * 0.05, delta=4)

    def test_other_fish_leave_it_to_the_next_look(self):
        # 12a2868b0 2K s36-s39: timed 0.2-0.4 s ahead on every fish, 18 % MISS.
        self.assertEqual("look", self.pick(1.6, flavia=False).action)


class LapClockTest(unittest.TestCase):
    """2K s53 芙拉薇亞 f83: after one docked lap (no press for 2 s) the lap
    clock kept counting from the last press, every plan was past its
    deadline, a lone yellow the cursor ran through twice was let go: 5.7 s
    and 7.2 s with no press.  The game starts the next lap's clock there."""

    reading = BarReading(cursor=800.0, yellow=(Zone(900, 932),))

    def pick(self, since_press, since_lap=None):
        speed = MouthTest.running(300.0, 800.0)
        return planner.decide(
            self.reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05,
            since_press=since_press, since_lap=since_lap,
        )

    def test_a_lone_yellow_after_a_docked_lap_is_planned(self):
        self.assertEqual("yellow", self.pick(3.3).kind)
        self.assertEqual("yellow", self.pick(3.3, since_lap=0.4).kind)

    def test_inside_the_lap_the_deadline_still_holds(self):
        # 0.33 s to the yellow, 1.6 s into the lap: past its 1.75 s.
        self.assertNotEqual("yellow", self.pick(1.6).kind)
        self.assertNotEqual("yellow", self.pick(3.3, since_lap=1.6).kind)
        self.assertEqual("yellow", self.pick(1.2).kind)

    def test_the_clock_restarts_where_the_zones_jump_with_no_hit(self):
        lap = planner.LapClock()
        a = BarReading(cursor=900.0, blue=(Zone(950, 1000),), yellow=(Zone(1001, 1030),))
        b = BarReading(cursor=None, blue=(Zone(820, 870),), yellow=(Zone(1150, 1180),))
        lap.see(a, 1.0, last_press=0.0)
        lap.see(b, 1.5, last_press=0.0)  # a new layout well inside the lap: no restart
        self.assertEqual(0, lap.restarts)
        self.assertAlmostEqual(planner.LAP_SECONDS - 1.0, lap.left(1.0, last_press=0.0))
        lap.see(a, 1.86, last_press=0.0)  # the FAIL's new layout
        self.assertEqual(1, lap.restarts)
        # The lap after a FAIL is DOCK_LAP long (4K s58-s60: 1.25-1.31 s).
        self.assertAlmostEqual(planner.LAP_AFTER_DOCK - 0.5, lap.left(2.36, last_press=0.0))
        # A hit since starts it again.
        self.assertAlmostEqual(planner.LAP_SECONDS - 0.2, lap.left(3.0, last_press=2.8))
        self.assertAlmostEqual(0.2, lap.since(3.0, last_press=2.8))

    def test_unseen_fails_are_worked_out(self):
        # 4K s58-s60: FAIL 1.84 s after the hit, then every 1.28 s with no hit.
        lap = planner.LapClock()
        self.assertAlmostEqual(planner.LAP_AFTER_DOCK - 0.16, lap.left(2.0, last_press=0.0))
        self.assertAlmostEqual(planner.LAP_AFTER_DOCK - 0.08, lap.left(1.84 + 1.28 + 0.08, last_press=0.0))
        self.assertIsNone(lap.left(5.0, last_press=None))


class PostHitReadyTest(unittest.TestCase):
    """Game v2.41.12 (2K s40): a key landing 0.10-0.30 s after the cursor
    restarts from the left end after a hit is a MISS 11 % of the time (was
    0.4 %); from 0.35 s on as before.  Ready here: 770 + 0.35 x 300 = 875."""

    def pick(self, reading, since_press=0.65, v=300.0):
        speed = MouthTest.running(v, reading.cursor)
        return planner.decide(reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05, since_press=since_press)

    @staticmethod
    def lands(d, v=300.0):
        return d.send_x + v * 0.05 if d.action == "press_after" else None

    def test_a_wide_blue_just_entered_is_pressed_further_on(self):
        reading = BarReading(cursor=790.0, blue=(Zone(780, 1000),))
        self.assertEqual("press", self.pick(reading, since_press=2.5).action)
        d = self.pick(reading)
        self.assertNotEqual("press", d.action)
        self.assertEqual("blue", d.kind)
        self.assertGreater(790 + 300.0 * d.wait, 875)

    def test_a_blue_ending_too_soon_gives_way_to_a_later_one(self):
        reading = BarReading(cursor=800.0, blue=(Zone(810, 860), Zone(950, 1150)))
        self.assertLess(self.pick(reading, since_press=2.5).wait, 0.3)
        d = self.pick(reading)
        self.assertEqual("blue", d.kind)
        self.assertGreater(800 + 300.0 * d.wait, 950)

    def test_with_nothing_past_it_the_early_blue_is_still_taken(self):
        reading = BarReading(cursor=800.0, blue=(Zone(810, 860),))
        before = self.pick(reading, since_press=2.5)
        d = self.pick(reading)
        self.assertEqual((before.action, before.kind), (d.action, d.kind))
        self.assertAlmostEqual(before.wait, d.wait, places=3)


class FlaviaMouthBesideBlueTest(unittest.TestCase):
    """On 芙拉薇亞 a blue beside a 大嘴 keeps its width going right (a press
    on the teeth going right pops them at no cost: 19 of 19)."""

    reading = BarReading(cursor=800.0, blue=(Zone(840, 880),), hazards=(Zone(880, 950),), mouths=(Zone(884, 946),))

    def pick(self, armed, v=300.0):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = MouthTest.running(v, 800.0)
        return planner.decide(self.reading, speed, now=0.04, age=0.0, look_gap=0.03, delay=0.05, red_phase=phase)

    def test_her_blue_beside_a_mouth_is_kept(self):
        self.assertEqual("blue", self.pick(True).kind)

    def test_other_fish_keep_the_room(self):
        self.assertNotEqual("blue", self.pick(False).kind)


class CoveredFlipTest(unittest.TestCase):
    """A cursor read on a 大嘴's teeth or in a 龍捲風 against the known way is
    left out (4K S4 f12 n155: −654 for +551, MISS 181 px), twice at most."""

    def setUp(self):
        self.phase = planner.RedPhase()
        self.phase.armed = True  # 芙拉薇亞

    def decide(self, reading, speed, **kw):
        return planner.decide(reading, speed, red_phase=self.phase, **kw)

    def running(self):
        speed = planner.Speed()
        for i in range(6):
            speed.add(850 + 371 * 0.03 * i, 1.0 + 0.03 * i)
        return speed

    def test_a_backwards_read_on_a_mouth_is_left_out(self):
        speed = self.running()
        # Expected ~930 at 1.21 s; read at 900 on the teeth (890-950).
        reading = BarReading(cursor=900, blue=(Zone(1100, 1160),), mouths=(Zone(890, 950),), hazards=(Zone(890, 950),))
        decision = self.decide(reading, speed, now=1.21, age=0.0, look_gap=0.03)
        self.assertEqual("look", decision.action)
        self.assertIn("方向反了", decision.why)
        self.assertGreater(speed.value, 300)

    def test_a_read_far_ahead_on_a_mouth_is_left_out(self):
        # 4K s77 f67 15.75 s: expected ~930, the mouth's edge read at 1006.
        # (s79: 14 px ahead is enough, her own reads are within 10.)
        for x, out in ((1006, True), (960, True), (938, False)):
            with self.subTest(x=x):
                reading = BarReading(cursor=x, blue=(Zone(1100, 1160),), mouths=(Zone(935, 1029),), hazards=(Zone(935, 1029),))
                decision = self.decide(reading, self.running(), now=1.21, age=0.0, look_gap=0.03)
                self.assertEqual(out, "方向反了" in decision.why)

    def test_believed_after_two(self):
        speed = self.running()
        reading = BarReading(cursor=900, blue=(Zone(1100, 1160),), mouths=(Zone(890, 950),), hazards=(Zone(890, 950),))
        whys = [self.decide(reading, speed, now=1.21 + 0.03 * i, age=0.0, look_gap=0.03).why for i in range(3)]
        self.assertIn("方向反了", whys[1])
        self.assertNotIn("方向反了", whys[2])

    def test_not_without_a_run_line(self):
        # Replay 0fc65722d: a held speed after a stop (−211, 775) left out good reads.
        speed = self.running()
        speed.reset(prior=371.0)
        reading = BarReading(cursor=800, blue=(Zone(1100, 1160),), mouths=(Zone(790, 850),), hazards=(Zone(790, 850),))
        self.decide(BarReading(cursor=900, blue=(Zone(1100, 1160),)), speed, now=2.0, age=0.0, look_gap=0.03)
        decision = self.decide(reading, speed, now=2.03, age=0.0, look_gap=0.03)
        self.assertNotIn("方向反了", decision.why)

    def test_not_on_other_fish(self):
        speed = self.running()
        reading = BarReading(cursor=900, blue=(Zone(1100, 1160),), mouths=(Zone(890, 950),), hazards=(Zone(890, 950),))
        decision = planner.decide(reading, speed, now=1.21, age=0.0, look_gap=0.03)
        self.assertNotIn("方向反了", decision.why)

    def test_a_read_a_few_px_behind_on_the_teeth_counts(self):
        # Expected ~930; 925 is the reading's own noise, not a turn (the
        # check once multiplied the gap by the speed: any px behind counted).
        speed = self.running()
        reading = BarReading(cursor=925, blue=(Zone(1100, 1160),), mouths=(Zone(890, 950),), hazards=(Zone(890, 950),))
        decision = self.decide(reading, speed, now=1.21, age=0.0, look_gap=0.03)
        self.assertNotIn("方向反了", decision.why)

    def test_against_the_lap_model_when_there_is_no_run_line(self):
        # 4K s79 芙拉薇亞 f60 6.55 s: the mouth's edge read 22 px ahead and
        # then 25 px behind, the lap followed from there, the key 0.04 s early.
        model = planner.LapModel()
        model.thrown_back(905.0, 6.516, True)
        mouth = BarReading(cursor=946, mouths=(Zone(909, 971),), hazards=(Zone(905, 975),))
        speed = planner.Speed()
        self.assertFalse(planner.covered_flip(mouth, speed, 6.547))
        self.assertTrue(planner.covered_flip(mouth, speed, 6.547, model))
        self.assertTrue(planner.covered_flip(replace(mouth, cursor=930), speed, 6.609, model))
        self.assertFalse(planner.covered_flip(replace(mouth, cursor=928), speed, 6.547, model))  # (its own place)
        self.assertFalse(planner.covered_flip(mouth, speed, 6.516 + 0.4, model))  # (too old to tell)

    def test_a_lap_begun_after_the_red_phase_runs_at_the_white_speed(self):
        # 4K s79 f75 8.5 s: hit in red at 7.64 s, the phase over at 8.09 s by
        # her clock, the lap begun hidden at 8.19 s; first looked at 8.36 s.
        phase = planner.RedPhase()
        phase.armed, phase._from = True, 0.0
        self.assertIsNone(phase.ended(5.0))
        self.assertAlmostEqual(8.09, phase.ended(8.36), places=2)
        model = planner.LapModel()
        model.start(8.19, 549.0)
        model.turn(False, 8.36, 4.0, phase.ended(8.36))
        self.assertAlmostEqual(planner.CURSOR_LEFT + 369 * 0.325, model.where(8.515)[0], delta=2)
        # Looked at 10 ms before it begins (s79 f91 5.31 s: −549 from there).
        model.start(5.32, 372.0)
        model.turn(True, 5.31, 4.04)
        self.assertEqual(planner.FLAVIA_RED, model.v)
        self.assertAlmostEqual(planner.CURSOR_LEFT + 549 * 0.03, model.where(5.35)[0], delta=2)
        # Begun in red and hidden as it ends: red up to the end, then white.
        model.start(7.9, 549.0)
        model.turn(False, 8.36, 4.0, phase.ended(8.36))
        self.assertAlmostEqual(planner.CURSOR_LEFT + 549 * 0.19 + 369 * 0.27, model.where(8.36)[0], delta=2)

    def test_a_read_off_the_mouth_counts(self):
        speed = self.running()
        reading = BarReading(cursor=900, blue=(Zone(1100, 1160),))
        decision = self.decide(reading, speed, now=1.21, age=0.0, look_gap=0.03)
        self.assertNotIn("方向反了", decision.why)


class RedPhaseCursorTest(unittest.TestCase):
    """The red phase's cursor (4K long1 芙拉薇亞, frames hand-read): a pink-
    white core or a mouth beside it left it unread (569 frames)."""

    @staticmethod
    def frame(name):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        crop = cv2.imread(str(FIXTURES / "redcursor" / name))
        frame[880 : 880 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
        return frame

    def test_the_red_cursor_is_read(self):
        for name, x in (
            ("H1_f261_20.91_lowcore.png", 1043.3),
            ("M1_f45_4.78_lowcore.png", 1165.2),
            ("O1_f6_15.31_lowcore.png", 765.5),
            ("O1_f179_12.53_mouthruns.png", 1113.0),
            ("K1_f175_4.31_mouthruns.png", 782.7),
            ("O1_f3_12.75_mouthruns.png", 1153.0),
            ("H1_f110_4.88_nocol.png", 1148.0),
        ):
            with self.subTest(name=name):
                reading = read_bar(self.frame(name))
                self.assertIsNotNone(reading.cursor, reading.line())
                self.assertAlmostEqual(x, reading.cursor, delta=3)
                self.assertTrue(reading.red)

    def test_no_cursor_made_up_from_the_mouth_or_the_rim(self):
        for name in (
            "H1_f259_3.92_neg_mouth_inkhidden.png",
            "M1_f9_4.56_neg_mouth_tornadofoot.png",
            "M1_f164_4.88_neg_mouth_tornadofoot.png",
            "H1_f110_4.44_neg_rimonset_inkhidden.png",
            "M1_f164_4.34_neg_rimonset_inkhidden.png",
        ):
            with self.subTest(name=name):
                self.assertIsNone(read_bar(self.frame(name)).cursor)
        self.assertAlmostEqual(846.4, read_bar(self.frame("O1_f141_16.11_neg_white.png")).cursor, delta=2)

    def test_only_in_the_red_phase(self):
        # 4K replay: 亞特 羅澤亞 / 艾里斯's bubble-ball digit read as the
        # cursor 36 of 37 times; no red rim there.  The same frame with the
        # rim band blacked out reads no red cursor.
        frame = self.frame("K1_f175_4.31_mouthruns.png")
        self.assertIsNotNone(read_bar(frame).cursor)
        frame[914:926, 700:1290] = 0
        self.assertIsNone(read_bar(frame).cursor)

    def test_with_a_swirl_only_its_middle(self):
        # Replay of 2d83d5aad: a mouth's red 38-42 px from the swirl's
        # middle was read; a cursor 23 px off (a zone widening the swirl) is real.
        hsv = np.zeros((45, 525, 3), np.uint8)
        hsv[:, :, 2] = 80
        for x in (1000, 1040):  # the cursor / a red column out by the swirl's edge
            i = x - bar_file.BAR_ROI[0]
            hsv[:, i : i + 3] = (0, 200, 230)
        for swirl in (Zone(975, 1031), Zone(966, 1040), Zone(980, 1040)):
            got = bar_file._loose_red(hsv, bar_file.BAR_ROI[0], 1.0, np.zeros((45, 525), bool), swirl)
            self.assertIsNotNone(got, str(swirl))
            self.assertAlmostEqual(1001.5, got, delta=1, msg=str(swirl))


class LapModelTest(unittest.TestCase):
    """4K s58-s61 芙拉薇亞 (WHY_NO_PRESS_s58-s61.md): after a hide the speed
    was measured again from nothing and the yellow right ahead went by;
    each lap starts at the left end at a known moment, at the colour's
    speed, so the cursor is worked out from there."""

    def test_follows_the_lap_and_bounces(self):
        model = planner.LapModel()
        model.start(10.0, 371.0)
        x, v = model.where(10.5)
        self.assertAlmostEqual(planner.CURSOR_LEFT + 185.5, x)
        self.assertGreater(v, 0)
        # Past the right end (461 px at 371 px/s = 1.24 s): on the way back.
        x, v = model.where(11.5)
        self.assertLess(v, 0)
        self.assertAlmostEqual(planner.CURSOR_RIGHT - (371.0 * 1.5 - 461.0), x)

    def test_a_sight_that_agrees_re_anchors_one_that_does_not_waits(self):
        model = planner.LapModel()
        model.start(10.0, 371.0)
        v = model.check(planner.CURSOR_LEFT + 200.0, 10.5, 371.0)
        self.assertAlmostEqual(371.0, v)
        self.assertTrue(model.confirmed)
        self.assertAlmostEqual(planner.CURSOR_LEFT + 200.0, model.where(10.5)[0])
        # Red now: the red speed, the same way.
        self.assertAlmostEqual(556.0, model.check(planner.CURSOR_LEFT + 237.0, 10.6, 556.0))
        # Off both speeds' places: not taken, kept aside...
        self.assertIsNone(model.check(planner.CURSOR_LEFT + 400.0, 10.7, 556.0))
        # ...and a second sight at her speed from there starts it again.
        self.assertAlmostEqual(556.0, model.check(planner.CURSOR_LEFT + 400.0 + 556.0 * 0.05, 10.75, 556.0))
        self.assertTrue(model.confirmed)

    def test_a_lap_that_turned_colour_still_fits(self):
        # 4K replay 59_056 21.16: white from the lap's start, red mid-lap;
        # the sight sits between the two speeds' places.
        model = planner.LapModel()
        model.start(10.0, 371.0)
        x = planner.CURSOR_LEFT + (371.0 + 556.0) / 2 * 0.6
        self.assertAlmostEqual(556.0, model.check(x, 10.6, 556.0, red=True))

    def test_model_turns_red_before_the_rim_is_seen(self):
        """4K s65 f79 4.39 s: last seen white at 928 (4.12 s), the rim seen lit
        at 4.22 s; the cursor was at the red speed from 4.12 s on (next sight
        1209 at 4.62 s), the model 18 px behind, MISS on a 33 px yellow."""
        model = planner.LapModel()
        model.x, model.v, model.t, model.seen, model.confirmed = 928.5, planner.FLAVIA_WHITE, 4.12, 4.12, True
        model.turn(True, 4.32, onset=4.22)
        self.assertAlmostEqual(928.5 + planner.FLAVIA_RED * 0.2, model.where(4.32)[0], delta=1.0)
        # An old onset (the rim flickered, a 龍捲風) is not the turn just seen.
        model.x, model.v, model.t = 900.0, planner.FLAVIA_WHITE, 20.0
        model.turn(True, 20.2, onset=12.2)
        self.assertAlmostEqual(900.0 + planner.FLAVIA_WHITE * 0.2, model.where(20.2)[0], delta=1.0)
        # Back to white: with the rim.
        model.x, model.v, model.t = 800.0, planner.FLAVIA_RED, 8.0
        model.turn(False, 8.1, onset=4.22)
        self.assertAlmostEqual(800.0 + planner.FLAVIA_RED * 0.1, model.where(8.1)[0], delta=1.0)
        self.assertEqual(planner.FLAVIA_WHITE, model.v)

    def test_hidden_the_key_is_timed_from_the_model(self):
        model = planner.LapModel()
        model.start(10.0, 371.0)
        # At 10.3 s the cursor is at 881, hidden; a lone 32 px yellow at 900-932.
        reading = BarReading(cursor=None, blue=(Zone(1150, 1200),), yellow=(Zone(900, 932),))
        got = planner.model_blind(reading, model, 10.3, delay=0.05, look_gap=0.05)
        self.assertIsNotNone(got)
        self.assertEqual(("press_after", "yellow"), (got.action, got.kind))
        self.assertAlmostEqual(916.0, got.send_x + got.speed * 0.05, delta=1.0)
        # Too long since the lap started / the last sight: no press.
        self.assertIsNone(planner.model_blind(reading, model, 11.0 + 0.05, delay=0.05, look_gap=0.05))

    def test_a_sight_after_a_hide_is_planned_from_the_model(self):
        phase = planner.RedPhase()
        speed = RedPhaseRimTest.flavia(phase)
        self.assertTrue(phase.armed)
        speed.reset()  # hidden a moment: the speed wiped
        x = 900.0
        reading = BarReading(cursor=x, blue=(Zone(1150, 1200),), yellow=(Zone(x + 10, x + 42),))
        without = planner.decide(reading, speed, now=12.0, age=0.0, look_gap=0.03, red_phase=phase)
        self.assertEqual("look", without.action)
        speed.reset()
        model = planner.LapModel()
        model.start(12.0 - (x - planner.CURSOR_LEFT) / 371.0, 371.0)
        got = planner.decide(reading, speed, now=12.0, age=0.0, look_gap=0.03, red_phase=phase, model=model)
        self.assertEqual(("press", "yellow"), (got.action, got.kind), got.why)

    def test_other_fish_keep_measuring(self):
        speed = planner.Speed()
        x = 900.0
        reading = BarReading(cursor=x, blue=(Zone(1150, 1200),), yellow=(Zone(x + 10, x + 42),))
        model = planner.LapModel()
        model.start(12.0 - (x - planner.CURSOR_LEFT) / 371.0, 371.0)
        got = planner.decide(reading, speed, now=12.0, age=0.0, look_gap=0.03, model=model)
        self.assertEqual("look", got.action)


class RedLowLineTest(unittest.TestCase):
    """4K s58-s64 (13 芙拉薇亞 fights): the frame line under the bar lights
    red first and all along; the band above missed 2,588 of 2,848 red
    frames.  Read for her only (other fish: 3 of 120 frames read it lit)."""

    def test_the_line_under_the_bar(self):
        from src.tasks.fishing import bar

        frame = np.zeros((1080, 1920, 3), np.uint8)
        self.assertFalse(bar._red_low(frame))
        frame[968:974, 750:1250] = (30, 30, 200)
        self.assertTrue(bar._red_low(frame))
        frame[968:974, 750:1250] = (200, 200, 210)  # white: not red
        self.assertFalse(bar._red_low(frame))

    def test_counts_once_she_is_known(self):
        phase = planner.RedPhase()
        low = BarReading(cursor=900.0, blue=(Zone(1000, 1050),), rim_low=True)
        self.assertFalse(phase.lit(low))
        self.assertIsNone(phase.red(low))
        phase.armed = True
        self.assertTrue(phase.lit(low))
        self.assertTrue(phase.red(low))
        phase.see(low, 12.2)
        self.assertAlmostEqual(12.2, phase.onset)
        self.assertFalse(phase.red(BarReading(cursor=900.0, blue=(Zone(1000, 1050),))))


class RecheckTest(unittest.TestCase):
    """4K s64 芙拉薇亞: keys timed ≥0.12 s ahead missed 27 %, 5 of 13 MISS a
    colour change in the wait: one look shortly before the key."""

    decision = planner.Decision("press_after", kind="yellow", wait=0.2, speed=371.0, send_x=950.0)

    def test_on_the_run_it_goes(self):
        reading = BarReading(cursor=950.0 - 371.0 * 0.05 + 3, yellow=(Zone(960, 992),))
        self.assertEqual("", planner.recheck_off(self.decision, reading, -0.05, False, False))
        self.assertEqual("", planner.recheck_off(self.decision, BarReading(cursor=None, yellow=(Zone(960, 992),)), -0.05, False, False))

    def test_off_the_run_or_turned_red_it_does_not(self):
        reading = BarReading(cursor=950.0, yellow=(Zone(960, 992),))  # 18 px ahead of the run
        self.assertIn("算的是", planner.recheck_off(self.decision, reading, -0.05, False, False))
        ok = BarReading(cursor=950.0 - 371.0 * 0.05, yellow=(Zone(960, 992),))
        self.assertIn("变色", planner.recheck_off(self.decision, ok, -0.05, True, False))

    def test_the_key_is_timed_again_from_that_look(self):
        # 4K s65 f102: 7 px behind the run it goes 7 px later, ahead earlier.
        run = 950.0 - 371.0 * 0.08
        zone = (Zone(960, 992),)
        shift = planner.recheck_shift(self.decision, BarReading(cursor=run - 7, yellow=zone), -0.08)
        self.assertAlmostEqual(7 / 371.0, shift, places=4)
        self.assertLess(planner.recheck_shift(self.decision, BarReading(cursor=run + 7, yellow=zone), -0.08), 0)
        self.assertEqual(0.0, planner.recheck_shift(self.decision, BarReading(cursor=None, yellow=zone), -0.08))
        back = planner.Decision("press_after", kind="yellow", wait=0.2, speed=-371.0, send_x=950.0)
        self.assertAlmostEqual(7 / 371.0, planner.recheck_shift(back, BarReading(cursor=950.0 + 371.0 * 0.08 + 7, yellow=zone), -0.08), places=4)


class TestMouthKeyKeepsTheLap(unittest.TestCase):
    """A key on a 大嘴 does not stop or throw back the cursor."""

    def test_the_lap_followed_before_runs_on(self):
        model = planner.LapModel()
        model.start(10.0, 369.0)
        model.run_on(900.0, 549.0, 10.3)
        self.assertEqual((planner.CURSOR_LEFT, 369.0, 10.0), (model.x, model.v, model.t))

    def test_not_followed_before_it_starts_at_the_sight(self):
        # 4K s68 f39: 801 at 8.37 s, then hidden; blue 1076-1105 at 9.03 s.
        model = planner.LapModel()
        model.run_on(801.0, 369.0, 8.37)
        reading = BarReading(cursor=None, blue=(Zone(1076, 1105),), yellow=())
        d = planner.model_blind(reading, model, 9.03, 0.05, 0.08)
        self.assertEqual(("press_after", "blue"), (d.action, d.kind))

    def test_nothing_seen_nothing_followed(self):
        model = planner.LapModel()
        model.run_on(None, 369.0, 8.37)
        self.assertIsNone(model.where(8.5))

    def test_a_start_still_ahead_gives_way_to_a_running_sight(self):
        # 4K s71 f16 12:23:19: the key before was no hit (the lap ended by
        # itself), yet the next start was put 0.58 s after it.
        model = planner.LapModel()
        model.start(14.84, 369.0)
        model.run_on(976.0, 550.5, 14.65)
        x, v = model.where(14.80)
        self.assertAlmostEqual(976.0 + 550.5 * 0.15, x, delta=1.0)
        self.assertGreater(v, 0)


class TestGrownBlue(unittest.TestCase):
    """A blue only shrinks: in the red phase one that jumps out waits a look."""

    @staticmethod
    def reading(*blue, red=True):
        return BarReading(cursor=974.0, blue=tuple(Zone(*z) for z in blue), yellow=(), red=red)

    def test_the_new_part_waits_one_look(self):
        # 4K s71 f16 12:23:10: 1012-1035, then 951-1035 for one look.
        grown = planner.GrownBlue()
        grown.update(self.reading((1012, 1035)), 5.00)
        self.assertEqual((Zone(1012, 1035),), grown.update(self.reading((951, 1035)), 5.05).blue)
        self.assertEqual((Zone(951, 1035),), grown.update(self.reading((951, 1035)), 5.09).blue)

    def test_left_alone(self):
        for before, after, red, gap in (
            ((1012, 1035), (1014, 1035), True, 0.05),  # shrinking
            ((1012, 1035), (850, 930), True, 0.05),  # another one
            ((1012, 1035), (951, 1035), False, 0.05),  # no red phase
            ((1012, 1035), (951, 1035), True, 0.30),  # too long ago
        ):
            grown = planner.GrownBlue()
            grown.update(self.reading(before, red=red), 5.0)
            self.assertEqual((Zone(*after),), grown.update(self.reading(after, red=red), 5.0 + gap).blue)

    def test_a_key_clears_it(self):
        grown = planner.GrownBlue()
        grown.update(self.reading((1012, 1035)), 5.00)
        grown.clear()
        self.assertEqual((Zone(951, 1035),), grown.update(self.reading((951, 1035)), 5.05).blue)


class TestHeldCursor(unittest.TestCase):
    """A cursor still held by the last hit is not one that runs (4K 芙拉薇亞)."""

    def test_live_misses_are_held(self):
        # (landing, sights as (s after the key-down, x)): s69 f47, s64 f53, f26, f80, s60 f31.
        for x, sights in (
            (1112, [(0.485, 1119)]), (998, [(0.47, 987), (0.50, 1004)]), (934, [(0.41, 945), (0.45, 927)]),
            (1015, [(0.30, 1000), (0.34, 1008)]), (1033, [(0.48, 1037)]),
        ):
            held = planner.Held()
            held.key(100.0, x)
            self.assertEqual([True] * len(sights), [held.holds(p, 100.0 + t) for t, p in sights])

    def test_back_at_the_left_end_or_run_on_it_is_free(self):
        held = planner.Held()
        held.key(100.0, 1032.0)
        self.assertFalse(held.holds(818.0, 100.67))
        # s64 f26 08:07:37: seen elsewhere first, then passing the landing.
        held.key(100.0, 987.0)
        self.assertEqual([False, False, False], [held.holds(x, 100.0 + t) for t, x in ((0.33, 922.0), (0.38, 957.0), (0.43, 974.0))])
        held.key(100.0, None)
        self.assertFalse(held.holds(900.0, 100.3))

    def test_decide_waits(self):
        def decided(held):
            speed = planner.Speed()
            speed.prior = -549.0
            phase = planner.RedPhase()
            phase.armed = True
            reading = BarReading(cursor=1119.0, blue=(Zone(1011, 1080),), yellow=())
            return planner.decide(reading, speed, now=100.5, age=0.015, look_gap=0.08, delay=0.05, red_phase=phase, held=held)

        self.assertEqual(("press_after", "blue"), (decided(None).action, decided(None).kind))  # the live MISS
        held = planner.Held()
        held.key(100.0, 1112.0)
        self.assertEqual("look", decided(held).action)


class TestStillStands(unittest.TestCase):
    """芙拉薇亞: a held cursor read to and fro under a 龍捲風 is no MISS running on."""

    def test_the_live_wobble_still_stands(self):
        # (landing, speed, s since the landing, read at): 4K s76 f72, s64 f80, s69 f54, s75 f58.
        for land, speed, since, x in ((977, 544, 0.42, 967), (977, 544, 0.46, 984), (1015, 549, 0.25, 999), (974, 372, 0.22, 973), (991, 546, 0.14, 975)):
            self.assertTrue(planner.still_stands(x, land, speed, since))

    def test_a_cursor_that_runs_on_does_not(self):
        for land, speed, since in ((977, 544, 0.15), (977, -544, 0.2), (1033, 365, 0.13), (900, 369, 0.4)):
            x = planner.bounce(land, speed, since)[0]
            self.assertFalse(planner.still_stands(x, land, speed, since))

    def test_back_at_the_landing_off_the_end_it_is_not_told(self):
        # 1180 at 549 px/s: at the right end after 0.09 s, back at 1180 after 0.186.
        self.assertFalse(planner.still_stands(1180.0, 1180.0, 549.0, 0.186))

    def test_without_a_landing_or_speed(self):
        self.assertFalse(planner.still_stands(977.0, None, 544.0, 0.4))
        self.assertFalse(planner.still_stands(977.0, 977.0, None, 0.4))
        self.assertFalse(planner.still_stands(977.0, 977.0, 0.0, 0.4))


class TestEarlyYellowAfterAHit(unittest.TestCase):
    """芙拉薇亞: a yellow soon after the restart is taken, a blue there still is not."""

    def decided(self, cursor, blue, yellow, her=True):
        speed = planner.Speed()
        speed.prior = 549.0
        speed.red = True
        phase = planner.RedPhase()
        phase.armed = her
        reading = BarReading(cursor=cursor, blue=tuple(Zone(*z) for z in blue), yellow=tuple(Zone(*z) for z in yellow), red=True, rim=True)
        model = planner.LapModel()
        model.thrown_back(cursor, 99.99, True)
        return planner.decide(
            reading, speed, now=100.0, age=0.0, look_gap=0.03, delay=0.05, since_press=0.69, red_phase=phase, model=model if her else None,
        )

    def test_the_live_yellow_is_waited_for_then_pressed(self):
        # 4K s76 f101 7.05 s: 924-956 let go for 1062-1192, then pressed at 938, MISS.
        far = self.decided(835.5, [(1062, 1192)], [(924, 956)])
        self.assertEqual(("look", "yellow"), (far.action, far.kind))
        near = self.decided(887.5, [(1068, 1186)], [(924, 956)])
        self.assertEqual("yellow", near.kind)
        self.assertIn(near.action, ("press", "press_after"))
        self.assertTrue(924 < near.send_x + near.speed * 0.05 < 956)

    def test_a_blue_there_is_still_left(self):
        out = self.decided(835.5, [(850, 940), (1062, 1192)], [])
        self.assertNotIn(out.action, ("press",))
        self.assertGreater(out.wait, 0.2)

    def test_other_fish_as_before(self):
        out = self.decided(835.5, [(1062, 1192)], [(924, 956)], her=False)
        self.assertEqual("blue", out.kind)


class TestHiddenTurn(unittest.TestCase):
    """芙拉薇亞, cursor hidden: the speed change of the fight clock is in the key."""

    def setup_at(self, x, v, t):
        phase = planner.RedPhase()
        phase.armed, phase._from = True, 100.0
        model = planner.LapModel()
        model.anchor(x, v, 100.0 + t)
        model.seen, model.confirmed = model.t, True
        return phase, model

    def test_the_clock(self):
        phase, _model = self.setup_at(800, 369, 1)
        for t, red, at in ((1.0, False, 4.04), (4.1, False, 4.04), (4.3, False, 12.075), (5.0, True, 8.09), (8.15, True, 8.09), (13.0, True, 16.125)):
            self.assertAlmostEqual(100.0 + at, phase.turns(100.0 + t, red), places=2)
        phase.armed = False
        self.assertIsNone(phase.turns(101.0, False))

    def pressed(self, phase, model, zones, t, with_clock=True):
        return planner.model_blind(
            BarReading(cursor=None, blue=tuple(Zone(*z) for z in zones)), model, 100.0 + t, 0.05, 0.06, phase=phase if with_clock else None,
        )

    def test_the_live_miss(self):
        # 4K s76 f101: 904 at 11.76, white; blue 1043-1110 at 12.08.
        phase, model = self.setup_at(904.5, 371.0, 11.76)
        out = self.pressed(phase, model, [(1043, 1110)], 12.05)
        self.assertIsNotNone(out)
        land = 12.05 + out.wait + 0.05
        x = 904.5 + 371 * (12.075 - 11.76) + 549 * (land - 12.075)
        self.assertLess(abs(x - 1076.5), 4)
        old = self.pressed(phase, model, [(1043, 1110)], 12.14, with_clock=False)
        x = 904.5 + 371 * (12.075 - 11.76) + 549 * (12.14 + old.wait + 0.05 - 12.075)
        self.assertGreater(x, 1098)

    def test_a_change_already_past(self):
        phase, model = self.setup_at(900.0, 371.0, 12.0)
        x, v, turn_in, _size = planner._run_with_turn(model, 112.2, phase.turns(model.t, False))
        self.assertIsNone(turn_in)
        self.assertAlmostEqual(900 + 371 * 0.075 + 549 * 0.125, x, delta=0.5)
        self.assertEqual(549.0, v)

    def test_far_from_a_change_as_before(self):
        phase, model = self.setup_at(900.0, 371.0, 9.0)
        a, b = (self.pressed(phase, model, [(940, 1000)], 9.1, with_clock=w) for w in (True, False))
        self.assertEqual(a, b)


class TestLapYellows(unittest.TestCase):
    """芙拉薇亞's yellows kept while the ink or a 龍捲風 covers them."""

    @staticmethod
    def reading(yellow=(), peeks=(), ink=(), hazards=(), green=(), blue=(), cursor=820.0):
        zones = lambda items: tuple(Zone(*z) for z in items)
        return BarReading(
            cursor=cursor, blue=zones(blue), yellow=zones(yellow), green=zones(green),
            peeks=zones(peeks), ink=zones(ink), hazards=zones(hazards),
        )

    def look(self, kept, n, start=5.0, **parts):
        for i in range(n):
            out = kept.update(self.reading(**parts), start + i * 0.04)
        return out

    def test_bits_under_the_ink_count_from_the_third_look(self):
        kept = planner.LapYellows()
        parts = dict(peeks=[(966, 972)], ink=[(930, 1010)])
        self.assertEqual((), self.look(kept, 2, **parts).yellow)
        self.assertEqual((Zone(957.0, 981.0),), self.look(kept, 1, start=5.08, **parts).yellow)

    def test_bits_of_one_yellow_are_put_together(self):
        # 4K s69 f52 13.72 s: two bits more than 8 px apart.
        kept = planner.LapYellows()
        out = self.look(kept, 3, peeks=[(970, 975), (986, 996)], ink=[(930, 1010)])
        self.assertEqual((Zone(970.0, 996.0),), out.yellow)

    def test_a_covered_yellow_stays(self):
        # 4K s69 f41 20.8 s: read whole, then cut short and gone under a 大嘴's red.
        kept = planner.LapYellows()
        self.look(kept, 4, yellow=[(1168, 1200)])
        self.assertEqual((Zone(1168, 1200),), self.look(kept, 1, start=5.2, yellow=[(1185, 1198)], hazards=[(1110, 1185)]).yellow)
        self.assertEqual((Zone(1168, 1200),), self.look(kept, 1, start=5.25, hazards=[(1105, 1191)]).yellow)

    def test_gone_from_a_bare_place_it_is_dropped(self):
        kept = planner.LapYellows()
        self.look(kept, 4, yellow=[(1168, 1200)])
        self.assertEqual((), self.look(kept, 2, start=5.2).yellow)

    def test_a_green_there_wins_and_a_whole_one_is_left_alone(self):
        kept = planner.LapYellows()
        out = self.look(kept, 3, peeks=[(966, 972)], ink=[(930, 1010)], green=[(950, 990)])
        self.assertEqual((), out.yellow)
        whole = self.reading(yellow=[(900, 932)])
        self.assertIs(whole, planner.LapYellows().update(whole, 5.0))

    def test_read_from_the_picture(self):
        frame = bar_frame(cursor=820, yellow=[(960, 992)])
        x0, y0, x1, y1 = BAR_ROI
        frame[y0:y1, 930:966] = 0
        frame[y0:y1, 976:1030] = 0
        reading = read_bar(frame)
        self.assertTrue(any(960 <= z.start and z.end <= 992 for z in reading.peeks + reading.yellow))


class TestHiddenKeyIsSetEarly(unittest.TestCase):
    def test_just_past_the_look_gap_it_goes_now(self):
        # 4K s69 f52 12.91 s: 0.004 s past it, the next look came too late.
        model = planner.LapModel()
        model.start(10.0, 549.0)
        reading = BarReading(cursor=None, blue=(), yellow=(Zone(969, 1000),), rim=True)
        arrives = 10.0 + (984.5 - planner.CURSOR_LEFT) / 549.0
        d = planner.model_blind(reading, model, arrives - 0.05 - 0.046 - 0.004, 0.05, 0.046)
        self.assertEqual(("press_after", "yellow"), (d.action, d.kind))
        self.assertIsNone(planner.model_blind(reading, model, arrives - 0.05 - 0.046 - 0.06, 0.05, 0.046))


class TestRecheckTurned(unittest.TestCase):
    """The colour turned just before a timed key: timed anew, not dropped."""

    @staticmethod
    def again(cursor, age=0.02, red=True, yellow=(1098, 1130), speed=364.0, send_x=1097.3, hazards=()):
        d = planner.Decision("press_after", kind="yellow", wait=0.35, speed=speed, send_x=send_x)
        reading = BarReading(
            cursor=cursor, blue=(), yellow=(Zone(*yellow),) if yellow else (), hazards=tuple(Zone(*h) for h in hazards), rim=red,
        )
        return planner.recheck_turned(d, reading, age, red, 0.05)

    def test_live_lap_lost_by_it(self):
        # 4K s72 f53 12.20 s: 1085, the middle of the yellow at 1114.
        self.assertEqual(0.0, self.again(1085.0))

    def test_still_time(self):
        self.assertAlmostEqual((1115.5 - 1050.0) / planner.FLAVIA_RED - 0.07, self.again(1050.0), places=3)
        # Out of red: slower, so later.
        self.assertAlmostEqual((1124.8 - 1060.0) / planner.FLAVIA_WHITE - 0.07, self.again(1060.0, red=False, speed=550.0), places=3)

    def test_given_up(self):
        self.assertIsNone(self.again(1085.0, age=0.05))  # would land past it
        self.assertIsNone(self.again(1120.0))  # past the aim
        self.assertIsNone(self.again(None))
        self.assertIsNone(self.again(1050.0, yellow=None))
        self.assertIsNone(self.again(1050.0, hazards=[(1100, 1170)]))


class TestBlueBeforeANewMouth(unittest.TestCase):
    def test_no_room_kept_from_it_running_right(self):
        # 4K s72 f53 20.85 s: a 大嘴 just come up, not confirmed, touches the blue.
        def decided(hazard):
            reading = BarReading(cursor=820.0, blue=(Zone(796, 893),), yellow=(), hazards=(Zone(*hazard),), red=True)
            return planner._decide(
                reading, planner.Speed(), 100.0, 0.039, 0.06, 0.05, planner.HIT_CYCLE, False, 0.65, None,
                flavia=True, since_lap=0.65, model_v=549.0,
            )

        self.assertEqual("blue", decided((893, 982)).kind)
        self.assertEqual("look", decided((893, 930)).action)  # not a 大嘴's width


class TestLapModelStart(unittest.TestCase):
    """Where a lap's hidden cursor is worked out from (4K s73 f41)."""

    def test_followed_from_the_sight_that_threw_it_back(self):
        # Seen at 801 at 4.89 s in the red phase, then hidden; yellow 904-936, the key went 45 px past it.
        model = planner.LapModel()
        model.start(4.89, 343.0)
        model.thrown_back(801.0, 4.89, True)
        self.assertTrue(model.confirmed)
        x, v = model.where(5.157)
        self.assertAlmostEqual(801.0 + planner.FLAVIA_RED * 0.267, x, delta=0.5)
        self.assertEqual(planner.FLAVIA_RED, v)
        model.thrown_back(790.0, 9.0, False)
        self.assertEqual(planner.FLAVIA_WHITE, model.v)

    def test_a_lap_begun_inside_the_red_phase_runs_red_from_its_start(self):
        model = planner.LapModel()
        model.start(4.89, planner.FLAVIA_WHITE)
        model.turn(True, 4.99, onset=4.2)
        self.assertAlmostEqual(planner.CURSOR_LEFT + planner.FLAVIA_RED * 0.1, model.where(4.99)[0], delta=0.5)

    def test_an_onset_of_the_phase_before_does_not_count(self):
        model = planner.LapModel()
        model.start(12.0, planner.FLAVIA_WHITE)
        model.turn(True, 12.3, onset=4.2)
        self.assertAlmostEqual(planner.CURSOR_LEFT + planner.FLAVIA_WHITE * 0.3, model.where(12.3)[0], delta=0.5)

    def test_a_lap_nobody_has_seen_runs_at_the_colours_speed(self):
        # 4K s73 f65 10.1 s: white lap after a red one, hidden; the ghost kept 546 px/s.
        ghost = planner.Ghost()
        ghost.see(900.0, 546.0, 8.3)
        self.assertTrue(ghost.restart(9.82))
        model = planner.LapModel()
        self.assertFalse(planner.model_leads(model, ghost, 9.9))  # no lap to follow
        model.start(9.82, planner.FLAVIA_WHITE)
        self.assertTrue(planner.model_leads(model, ghost, 9.9))

    def test_a_ghost_seen_this_lap_leads_an_unseen_model(self):
        ghost = planner.Ghost()
        model = planner.LapModel()
        model.start(9.82, planner.FLAVIA_WHITE)
        ghost.see(870.0, 366.0, 10.0)
        self.assertFalse(planner.model_leads(model, ghost, 10.1))
        model.confirmed = True
        self.assertTrue(planner.model_leads(model, ghost, 10.1))


class HerLateLookTest(unittest.TestCase):
    """芙拉薇亞: keys set before a look that may come late or blind (4K s73)."""

    reading = BarReading(cursor=893.5, yellow=(Zone(914, 946),), blue=(Zone(792, 891),))

    def pick(self, armed):
        phase = planner.RedPhase()
        phase.armed = armed
        speed = planner.Speed()
        for i in range(6):
            speed.add(893.5 - 365 * 0.03 * (6 - i), 1.0 + 0.03 * i)
        return planner.decide(self.reading, speed, now=1.196, age=0.016, look_gap=0.032, delay=0.05, red_phase=phase)

    def test_a_yellow_just_past_the_next_look_is_set_now(self):
        # f47 2.6 s: the next look came 0.075 s later, under ink; no key, 2 s docked.
        decision = self.pick(True)
        self.assertEqual(("press_after", "yellow"), (decision.action, decision.kind))

    def test_other_fish_look_once_more(self):
        self.assertEqual("look", self.pick(False).action)

    def test_a_hidden_key_bars_only_its_own_lap(self):
        # f65 4.4 s: the whole next lap was hidden and no key could go.
        ghost = planner.Ghost()
        ghost.see(900.0, 366.0, 1.0)
        ghost.pressed = True
        ghost.forget()
        self.assertTrue(ghost.pressed)  # the key may still be on its way
        ghost.new_lap()
        self.assertFalse(ghost.pressed)
        self.assertIsNone(ghost.where(1.1))


class LapFromTest(unittest.TestCase):
    """When a lap seen by its new zones begins (4K s74 f52 14.1 s)."""

    def test_a_cursor_still_held_by_the_hit_has_not_begun_it(self):
        # Key at 13.53, its zones laid out by 13.90 with the cursor at 1153: from 14.08.
        self.assertAlmostEqual(13.53 + planner.LAP_MODEL_START, planner.lap_from(1153.5, 13.90, 13.53))

    def test_thrown_back_or_hidden_or_long_after_it_begins_now(self):
        self.assertEqual(13.90, planner.lap_from(790.0, 13.90, 13.53))
        self.assertEqual(13.90, planner.lap_from(None, 13.90, 13.53))
        self.assertEqual(15.40, planner.lap_from(1153.5, 15.40, 13.53))
        self.assertEqual(13.90, planner.lap_from(1153.5, 13.90, None))

    def test_ink_over_the_cursor_makes_her_known(self):
        # f52 3.0-3.3 s: ink on every look, the cursor under it.
        phase = planner.RedPhase()
        hidden = BarReading(cursor=None, yellow=(Zone(920, 947),), ink=(Zone(800, 900),))
        for t in (3.12, 3.16, 3.19):
            phase.see(hidden, t, 0.0)
        self.assertTrue(phase.armed)
        self.assertAlmostEqual(planner.RED_FIRST_ONSET, phase.first)

    def test_after_a_miss_it_may_have_turned_at_the_end_by_the_next_look(self):
        # 4K s75 f39 21.9 s: seen at 1199 running right, then at 1207 on its way back.
        speed = planner.Speed()
        speed.reset(prior=552.0, ran_from=(1199.0, 10.00))
        speed.add(1207.5, 10.08)
        self.assertLess(speed.value, 0)

    def test_after_a_miss_it_runs_on_the_same_way_short_of_the_end(self):
        speed = planner.Speed()
        speed.reset(prior=552.0, ran_from=(1100.0, 10.00))
        speed.add(1144.0, 10.08)
        self.assertGreater(speed.value, 0)
        speed.reset(prior=552.0, ran_from=(1199.0, 10.00))
        speed.add(1222.0, 10.04)
        self.assertGreater(speed.value, 0)
        speed.reset(prior=552.0)
        speed.add(1207.5, 10.08)
        self.assertGreater(speed.value, 0)

    def test_a_sight_too_early_after_a_hit_is_no_throw_back(self):
        # 4K s75 f51: 870 read 0.28 s after the key, the cursor still held at 928.
        self.assertFalse(planner.reached_after_hit(870.0, False, 0.28))
        # 4K s73 f41: seen at 801, 0.55 s + 31 px of running later.
        self.assertTrue(planner.reached_after_hit(801.0, False, 0.63))
        self.assertTrue(planner.reached_after_hit(801.0, True, 0.50))

    def test_a_lap_just_seen_running_right_has_not_ended(self):
        # 4K s75 f58: 899 running right at 21.98, started again at 22.03.
        model = planner.LapModel()
        model.start(21.75, 549.0)
        self.assertFalse(model.young(21.80))  # not seen yet
        self.assertIsNotNone(model.check(899.5, 21.98, 549.0, red=True))
        self.assertTrue(model.young(22.03))
        self.assertFalse(model.young(22.40))  # the sight is too old
        # Far along its way, at the white speed, it may have ended.
        model.start(10.0, 369.0)
        self.assertIsNotNone(model.check(770.0 + 369.0, 11.0, 369.0))
        self.assertFalse(model.young(11.05))


class RedClockTest(unittest.TestCase):
    """Her red phases keep the fight's clock; the rim flickers under effects."""

    @staticmethod
    def lit(phase, *spans, start=100.0):
        for a, b in spans:
            phase.see(BarReading(cursor=900, blue=(Zone(1150, 1200),)), start + a - 0.05, start)
            t = a
            while t < b:
                phase.see(BarReading(cursor=900, blue=(Zone(1150, 1200),), rim=True), start + t, start)
                t += 0.05
        phase.see(BarReading(cursor=900, blue=(Zone(1150, 1200),)), start + b + 0.05, start)

    def test_the_rim_showing_again_is_no_new_onset(self):
        # 4K s75 f85: lit at 4.03, 4.88, 6.0, a spark at 8.62; next phase at 12.09.
        phase = planner.RedPhase()
        phase.armed = True
        self.lit(phase, (4.03, 4.7), (4.88, 5.9), (6.0, 7.95), (8.62, 8.66))
        self.assertAlmostEqual(104.03, phase.onset, places=2)
        # The key planned at 11.82 for 12.2 s lands past the phase's start.
        self.assertTrue(phase.edge_between(111.82, 112.25))
        self.assertFalse(phase.edge_between(109.7, 110.1))  # (6.0 + 3.8: no edge)
        self.lit(phase, (12.5, 12.6))  # its first 0.4 s not seen
        self.assertAlmostEqual(112.08, phase.onset, places=1)
        self.assertTrue(phase.edge_between(115.95, 116.0))

    def test_without_the_bars_first_sight_as_before(self):
        phase = planner.RedPhase()
        phase.armed = True
        dark, lit = BarReading(cursor=900), BarReading(cursor=900, rim=True)
        phase.see(dark, 4.0)
        phase.see(lit, 4.2)
        self.assertAlmostEqual(4.2, phase.onset)
        self.assertTrue(phase.edge_between(12.2, 12.3))
