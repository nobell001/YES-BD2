"""Player v0.5.31 (4K, 2026-12-08), 每周跑图 after a steal: the run went to
狩猎场 instead of the town's circle (+30 s).  2K clone 繁中 2026-12-08
(diag/circle-menu-1208 x1x2): one step south of the circle, outside its
orange ring, the field shows no hand; on the area map the character's own
marker covers the icon's lower half, the whole glyph scores 0.52, so no
circle was found.  The icon's uncovered edge, pressed by hand, opened the
魔法阵 menu each time: S (513,596), W (513,630), D (497,613); the
marker takes presses a bit past its drawing, so the press goes to the rim
(live 7bb2c80: 17 px off centre opened 1 in 10, the rim (513,591) 3/3).

Now one matching half finds the circle, and its press point moves to that
half, off the marker.  A circle covered past one half stays not found."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision

FIXTURES = Path(__file__).resolve().parent / "fixtures/map_trade/map_pages"
ICON = (513, 613)  # the circle icon's centre on the 2K clone frames
MARKER = ICON  # the own marker sat on it within a few pixels


def _navigator(frame):
    task = SimpleNamespace(config={}, ocr=lambda **_k: [], info_set=lambda *_a: None)
    vision = Vision(task)
    vision.capture = lambda: frame
    navigator = Navigator(task, vision)
    navigator._status = lambda *_args: None
    return navigator


def _teleport(name):
    frame = cv2.imread(str(FIXTURES / name))
    return _navigator(frame)._sandbox_navigation_teleport(frame)


class HalfCoveredCircleTwTest(unittest.TestCase):
    """繁中 達雷普鎮, the three spots of the 2K clone test."""

    def assertNear(self, got, want, tolerance=4):
        self.assertIsNotNone(got)
        self.assertLessEqual(abs(got.center[0] - want[0]), tolerance, got.center)
        self.assertLessEqual(abs(got.center[1] - want[1]), tolerance, got.center)

    def test_standing_south_presses_the_top_edge(self):
        # The spot of the player report: no hand on the field.
        self.assertNear(_teleport("circle_marker_south_tw_2k_as_1080.jpg"), (514, 591))

    def test_standing_north_presses_the_bottom_edge(self):
        # Its left half also reads a little better than its right (0.56 /
        # 0.38): a small lean that way, still on the lower rim.
        self.assertNear(_teleport("circle_marker_north_tw_2k_as_1080.jpg"), (507, 634))

    def test_standing_east_presses_the_left_edge(self):
        self.assertNear(_teleport("circle_marker_east_tw_2k_as_1080.jpg"), (492, 613))

    def test_marker_over_a_corner_presses_the_far_rim(self):
        # Live e5ae77b: the marker a little lower than one step S, and
        # diagonal SE.  The whole glyph still passed (0.78, 0.73), the press
        # on the centre opened nothing twice, the run went to 狩猎场.
        self.assertNear(_teleport("circle_marker_corner_south_tw_2k_as_1080.jpg"), (513, 591))
        self.assertNear(_teleport("circle_marker_corner_southeast_tw_2k_as_1080.jpg"), (498, 597))

    def test_uncovered_circles_are_pressed_on_the_centre(self):
        for name, centre in (
            ("ch14_town_map_leo_tw_fhd.jpg", (405, 504)),
            ("snow_large_map_player_fhd.jpg", (380, 445)),
            ("hunting_ground_map_player_fhd.jpg", (347, 533)),
            ("port_city_circle_over_inn_leo_4k_tw_fhd.jpg", (499, 455)),
            ("sandbox_large.png", (384, 464)),
        ):
            with self.subTest(name=name):
                self.assertNear(_teleport(name), centre, tolerance=2)

    def test_press_that_opened_nothing_goes_to_the_rim_next(self):
        # Live 6def897, one step S: the marker only touches the icon's
        # bottom-left, halves 0.06 apart, so the first press is the centre;
        # it opened nothing 3/3 (twice each), the top rim by hand 3/3.
        frame = cv2.imread(str(FIXTURES / "circle_marker_touching_south_tw_2k_as_1080.jpg"))
        navigator = _navigator(frame)
        self.assertNear(navigator._sandbox_navigation_teleport(frame), ICON, tolerance=2)
        again = navigator._sandbox_navigation_teleport(frame, rim=True)
        self.assertIsNotNone(again)
        x, y = again.center
        self.assertLess(y, ICON[1] - 15)  # the upper rim, away from the marker
        self.assertLess(x, ICON[0] + 2)
        self.assertGreater(np.hypot(x - ICON[0], y - ICON[1]), 19)
        self.assertLess(np.hypot(x - ICON[0], y - ICON[1]), 25)

    def test_retry_on_an_uncovered_circle_stays_on_the_icon(self):
        frame = cv2.imread(str(FIXTURES / "ch14_town_map_leo_tw_fhd.jpg"))
        again = _navigator(frame)._sandbox_navigation_teleport(frame, rim=True)
        self.assertIsNotNone(again)
        self.assertLess(np.hypot(again.center[0] - 405, again.center[1] - 504), 25)

    def test_the_retry_asks_for_the_rim(self):
        frame = cv2.imread(str(FIXTURES / "circle_marker_touching_south_tw_2k_as_1080.jpg"))
        navigator = _navigator(frame)
        navigator._sandbox_navigation_page_has_keyword = lambda _f: True
        navigator._sandbox_navigation_destination_button = lambda _f: None
        navigator._walk_text = lambda _f: ""
        navigator._auto_move_question_shown = lambda _t: False
        navigator._sandbox_navigation_menu_teleport_option = lambda _f: None
        again = navigator._circle_press_left_nothing(frame)
        self.assertIsNotNone(again)
        self.assertLess(again.center[1], ICON[1] - 15)

    def test_marker_on_the_circle_still_finds_none(self):
        # Standing on it: the hand opens the page; a press on the marker
        # opens nothing (live), so nothing is pressed here.
        self.assertIsNone(_teleport("circle_marker_on_centre_tw_2k_as_1080.jpg"))

    def test_the_whole_glyph_alone_did_not_find_it(self):
        # Why it failed before: the whole glyph is under the 0.70 floor.
        frame = cv2.imread(str(FIXTURES / "circle_marker_south_tw_2k_as_1080.jpg"))
        navigator = _navigator(frame)
        icon = min(
            navigator._round_map_icons(frame),
            key=lambda r: (r.center[0] - ICON[0]) ** 2 + (r.center[1] - ICON[1]) ** 2,
        )
        self.assertLess(navigator._teleport_glyph_score(frame, icon), 0.70)
        self.assertGreaterEqual(navigator._teleport_glyph_score(frame, icon, half="top"), 0.85)
        self.assertLess(navigator._teleport_glyph_score(frame, icon, half="bottom"), 0.40)


class HalfCoveredCircleCnTest(unittest.TestCase):
    """简中: the player's 华特波尔雪山 area map (YES-BD2 #24) with the own
    marker laid over its circle, as in test_map_circle_under_own_marker."""

    CIRCLE = (380, 445)
    MARKER_CENTRE, MARKER_RADIUS = (27, 37), 14

    def _frame(self, offset):
        frame = cv2.imread(str(FIXTURES / "snow_large_map_player_fhd.jpg"))
        marker = cv2.imread(str(FIXTURES / "ch14_town_map_own_marker.png"))
        r = self.MARKER_RADIUS
        yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
        disc = xx * xx + yy * yy <= r * r
        cx, cy = self.CIRCLE[0] + offset[0], self.CIRCLE[1] + offset[1]
        mx, my = self.MARKER_CENTRE
        frame[cy - r : cy + r + 1, cx - r : cx + r + 1][disc] = marker[
            my - r : my + r + 1, mx - r : mx + r + 1
        ][disc]
        return frame

    def test_press_lands_on_the_free_side_off_the_marker(self):
        for offset in ((0, 14), (0, -14), (14, 0), (-14, 0)):
            with self.subTest(offset=offset):
                frame = self._frame(offset)
                teleport = _navigator(frame)._sandbox_navigation_teleport(frame)
                self.assertIsNotNone(teleport)
                x, y = teleport.center
                marker = (self.CIRCLE[0] + offset[0], self.CIRCLE[1] + offset[1])
                # Off the marker, still on the icon (50 px wide, rim 22-25), on the
                # side away from the marker.
                self.assertGreater(np.hypot(x - marker[0], y - marker[1]), self.MARKER_RADIUS)
                self.assertLess(np.hypot(x - self.CIRCLE[0], y - self.CIRCLE[1]), 25)
                self.assertLess(
                    (x - self.CIRCLE[0]) * offset[0] + (y - self.CIRCLE[1]) * offset[1], 0
                )

    def test_marker_on_the_centre_finds_none(self):
        frame = self._frame((0, 0))
        self.assertIsNone(_navigator(frame)._sandbox_navigation_teleport(frame))


if __name__ == "__main__":
    unittest.main()
