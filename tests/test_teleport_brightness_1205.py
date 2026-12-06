"""跑图's teleport steps on a dimmer or brighter screen (player via Leo
2026-12-05, 简中 1920x1080 全屏 桌面分身, v0.5.16: 「每张图进去吸完第一面就在传送
阵卡半天，一直艾琳→传送阵」, and 「传送阵都是开的」; Leo 「最穩最好的方法去修 我
不想再被這個困擾了」).

Every template the teleport steps use was measured on real frames made darker
and brighter (x0.8-1.3, gamma 0.8-1.4, -20..+20 grey levels).  The 2026-10-12
brightness check (test_brightness_margins) tried only brighter frames:

* the F-slot hand: on Leo's 4K 简中 clone frame (0.984/0.929/0.883 standing
  on the circle) it was lost at 10 % darker or brighter, on his 繁中 frame at
  15 % darker or 20 % brighter.  A lost hand after the walk to the circle
  waited the 45 s loading budget and then went round by 艾琳.
* the 技能生成 page header: lost at -15 grey levels.  Left as it is: that
  page comes from the portal skill, which 跑图 never presses (Leo 2026-10-10),
  and its dim icon fails the brightness-shift guard (ratio 0.65 < 0.75).
* the teleport page's circle: see test_teleport_circle_dim_1205.
* the area map's circle icon (its glyph decides) and the 交互直传 header
  (brightness_tolerant since 10-12) held on every variant.

The hand is now ``brightness_tolerant``: with the
shape matched, the pixel gate is taken after brightness matching.  What it
must refuse still is: the other F-slot buttons (talk, the 派遣 「!」, slots
2/3) and the other page kind.  The icons carry no game text, so the 简中
(clone) and 繁中 (Leo's) frames are both checked.
"""

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.tasks.map_trade.navigator_constants import (
    HAND_TEMPLATE,
    TELEPORT_MAP_DIRECT_HEADER_TEMPLATE,
    TELEPORT_MAP_GENERATE_HEADER_TEMPLATE,
)
from tests.test_field_followers import _frame as f_slot_frame
from tests.test_teleport_page_circles_not_open import _navigator

FIXTURES = Path(__file__).resolve().parent / "fixtures/map_trade"
# Leo's 4K 简中 桌面分身 2026-12-05 (game 1920x1080), on 避难所166's circle.
CN_HAND = FIXTURES / "field_circle_hand_cn_4k_clone_1080.jpg"
# Leo's 繁中 window, on the lava camp's circle.
TW_HAND = FIXTURES / "field_circle_lava_rope_leo_tw.jpg"
DIRECT_PAGES = (
    FIXTURES / "map_pages/direct.png",
    FIXTURES / "map_pages/ruins_front_teleport_page_cn_4k_clone_1080.jpg",
    FIXTURES / "loading_live/teleport_page_ch8_p95_33_p99_136.jpg",
)
GENERATE_PAGE = FIXTURES / "map_pages/generate.png"
OTHER_F_SLOTS = (
    "f_slot_talk_4k.png",
    "f_slot_followers_4k.png",
    "slot2_button_4k.png",
    "slot3_button_4k.png",
)


def _read(path):
    frame = cv2.imread(str(path))
    assert frame is not None, path
    return frame


def _variants(frame):
    yield "as captured", frame
    for factor in (0.8, 0.85, 0.9, 1.1, 1.2, 1.3):
        yield f"x{factor}", np.clip(frame.astype(np.float32) * factor, 0, 255).astype(np.uint8)
    for gamma in (0.8, 1.2, 1.4):
        table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
        yield f"gamma {gamma}", cv2.LUT(frame, table)
    for shift in (-20, -15, 15, 20):
        yield f"{shift:+d}", np.clip(frame.astype(np.int16) + shift, 0, 255).astype(np.uint8)


def _passes(frame, spec):
    vision = _navigator(frame).vision
    result = vision.match(frame, spec)
    return vision.passes(result, spec), result


class HandTest(unittest.TestCase):
    def test_hand_on_the_circle_is_read_dimmer_and_brighter(self):
        for name, path in (("简中 clone", CN_HAND), ("繁中", TW_HAND)):
            for why, frame in _variants(_read(path)):
                with self.subTest(client=name, variant=why):
                    passed, result = _passes(frame, HAND_TEMPLATE)
                    self.assertTrue(passed, result)

    def test_the_hand_is_where_the_f_slot_is(self):
        passed, result = _passes(_read(CN_HAND), HAND_TEMPLATE)
        self.assertTrue(passed)
        self.assertLess(abs(result.center[0] - 1412), 6)
        self.assertLess(abs(result.center[1] - 886), 6)

    def test_other_f_slot_buttons_are_still_not_the_hand(self):
        for crop in OTHER_F_SLOTS:
            for why, frame in _variants(f_slot_frame(crop, (1920, 1080))):
                with self.subTest(crop=crop, variant=why):
                    self.assertFalse(_passes(frame, HAND_TEMPLATE)[0])

    def test_the_hand_crop_itself_passes_dimmer_and_brighter(self):
        for why, frame in _variants(f_slot_frame("f_slot_circle_hand_4k.png", (1920, 1080))):
            with self.subTest(variant=why):
                self.assertTrue(_passes(frame, HAND_TEMPLATE)[0])


class PageHeaderTest(unittest.TestCase):
    def test_direct_pages_are_not_the_generate_page(self):
        for path in DIRECT_PAGES:
            for why, frame in _variants(_read(path)):
                with self.subTest(page=path.name, variant=why):
                    self.assertFalse(_passes(frame, TELEPORT_MAP_GENERATE_HEADER_TEMPLATE)[0])
                    self.assertTrue(_passes(frame, TELEPORT_MAP_DIRECT_HEADER_TEMPLATE)[0])

    def test_generate_page_is_not_a_direct_page(self):
        for why, frame in _variants(_read(GENERATE_PAGE)):
            with self.subTest(variant=why):
                self.assertFalse(_passes(frame, TELEPORT_MAP_DIRECT_HEADER_TEMPLATE)[0])


class AreaMapCircleTest(unittest.TestCase):
    """Held before this change too; kept so a later change cannot lose it."""

    MAPS = (
        "map_pages/ch14_town_map_leo_tw_fhd.jpg",
        "map_pages/hunting_ground_map_player_fhd.jpg",
        "map_pages/snow_large_map_player_fhd.jpg",
        "map_pages/port_city_circle_over_inn_leo_4k_tw_fhd.jpg",
    )

    def test_area_map_circle_icon_dimmer_and_brighter(self):
        for name in self.MAPS:
            for why, frame in _variants(_read(FIXTURES / name)):
                if why not in ("as captured", "x0.85", "x1.2", "-15", "+15"):
                    continue  # the glyph decides; a few variants are enough
                with self.subTest(map=name, variant=why):
                    navigator = _navigator(frame)
                    self.assertIsNotNone(navigator._sandbox_navigation_teleport(frame))


if __name__ == "__main__":
    unittest.main()
