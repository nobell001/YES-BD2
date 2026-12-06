"""Brightness stress batch 2 (2026-12-06), only checks 一鍵日常 still uses
(Leo 「會用到的就修 但不要修壞」).  Each test replays real fixtures at the
same nine brightness variants as tests/test_brightness_stress_1205.py and
checks both "still found" and "still not found" frames.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade.data import SHOP_FAVORITE_POINTS
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_constants import BUY_TO_SELL_SOLD_OUT_TEMPLATE
from src.tasks.map_trade.vision import Vision
from tests.test_brightness_stress_1205 import VARIANTS, shifted, variant_name

FIXTURES = Path(__file__).parent / "fixtures"
SHOP = FIXTURES / "map_trade" / "trade_shop"


def _task():
    return SimpleNamespace(
        config={"跑商识图阈值": 0.72},
        vision_threshold_key="跑商识图阈值",
        info_set=lambda *args: None,
    )


def _at_1080(frame):
    if frame.shape[1] == 1920:
        return frame
    height = round(frame.shape[0] * 1920 / frame.shape[1])
    return cv2.resize(frame, (1920, height), interpolation=cv2.INTER_AREA)


def _read(path):
    frame = cv2.imread(str(path))
    assert frame is not None, path
    return frame


class SoldOutStampTest(unittest.TestCase):
    """跑商 買完回賣頁的「售罄」章: raw pixel fell to 0.90-0.92 (gate 0.93) on
    a darker capture, so a bought-out page was not seen as bought out.  The
    stamp is now also compared brightness-matched (it says nothing by its
    brightness), with its own lower share guard."""

    def setUp(self):
        self.vision = Vision(_task())

    def _seen(self, frame):
        spec = BUY_TO_SELL_SOLD_OUT_TEMPLATE
        return self.vision.passes(self.vision.match(frame, spec), spec)

    def test_bought_out_pages_keep_the_stamp(self):
        for name in ("after_purchase.png", "bought_page_player_1080_v0227.jpg"):
            frame = _at_1080(_read(SHOP / name))
            for kind, value in VARIANTS:
                with self.subTest(name=name, variant=variant_name(kind, value)):
                    self.assertTrue(self._seen(shifted(frame, kind, value)))

    def test_no_other_picture_gets_a_stamp(self):
        stamped = {"after_purchase.png", "bought_page_player_1080_v0227.jpg"}
        for path in sorted(FIXTURES.rglob("*")):
            if path.suffix.lower() not in (".png", ".jpg") or path.name in stamped:
                continue
            frame = cv2.imread(str(path))
            if frame is None or frame.ndim != 3 or frame.shape[1] < 1280:
                continue
            if abs(frame.shape[1] / frame.shape[0] - 16 / 9) > 0.02:
                continue
            for kind, value in VARIANTS:
                with self.subTest(name=path.name, variant=variant_name(kind, value)):
                    self.assertFalse(self._seen(shifted(frame, kind, value)))


class FavouriteStarTest(unittest.TestCase):
    """跑商 收藏星: the template is the grey star, so on a brighter capture
    yellow stars were not found and a page of favourites could read as all
    grey (= no favourites, leave the shop)."""

    def setUp(self):
        trader = object.__new__(Trader)
        trader.task = _task()
        trader.vision = Vision(trader.task)
        trader._status = lambda *args: None
        self.trader = trader

    def _states(self, frame):
        return [
            self.trader._star_state(frame, slot, point)
            for slot, point in SHOP_FAVORITE_POINTS.items()
        ]

    def test_favourite_pages_never_read_as_all_grey(self):
        for name in (
            "after_purchase.png",
            "before_purchase.png",
            "bought_page_player_1080_v0227.jpg",
        ):
            frame = _read(SHOP / name)
            plain = self._states(frame)
            for kind, value in VARIANTS:
                with self.subTest(name=name, variant=variant_name(kind, value)):
                    states = self._states(shifted(frame, kind, value))
                    self.assertIn("yellow", states)
                    for before, now in zip(plain, states):
                        if before != "gray":
                            # bought_page slot 7 (樱桃) is a real yellow star
                            # the plain frame misses; darker ones find it.
                            self.assertNotEqual("gray", now)

    def test_page_without_favourites_stays_grey(self):
        frame = _read(SHOP / "no_favorites_fhd.png")
        plain = self._states(frame)
        self.assertEqual(7, plain.count("gray"))
        for kind, value in VARIANTS:
            with self.subTest(variant=variant_name(kind, value)):
                self.assertEqual(plain, self._states(shifted(frame, kind, value)))

    def test_pages_without_stars_show_none(self):
        for name in (
            "sell_page.png",
            "sale_120_markers_fhd.png",
            "price_list_owned_only_leo_2k_as_1080.jpg",
        ):
            frame = _read(SHOP / name)
            for kind, value in VARIANTS:
                with self.subTest(name=name, variant=variant_name(kind, value)):
                    states = self._states(shifted(frame, kind, value))
                    self.assertEqual([None] * len(states), states)


class FieldCircleTest(unittest.TestCase):
    """每周跑图 走去畫面上的傳送陣: on a 10-20 % brighter capture the stone
    around the glow joined it and the disc shape failed (behind a pillar,
    the dark subway)."""

    POSITIVES = (
        ("map_trade/field_circle_behind_pillar_leo_tw.jpg", (1488, 523), None),
        ("map_trade/field_circle_snow_leo_tw.jpg", (486, 740), None),
        ("map_trade/field_circle_dungeon_leo_tw.jpg", (1519, 546), None),
        ("map_trade/field_circle_lava_rope_leo_tw.jpg", (1236, 572), None),
        ("map_trade/field_circle_subway_leo_tw.jpg", (1419, 622), None),
        ("map_trade/field_circle_office_leo_tw.jpg", (1218, 692), None),
        ("map_trade/ch14_town_beside_circle_player_summary.png", (783, 782), (1920, 1080)),
        ("main_story/npc_prompt_glow_live.jpg", (998, 829), None),
        ("main_story/talent_menu_live.jpg", (966, 934), None),
    )

    def test_circle_found_at_every_brightness(self):
        from src.tasks.map_trade.field_circle import find_field_circle

        for relative, centre, size in self.POSITIVES:
            frame = _read(FIXTURES / relative)
            if size:
                frame = cv2.resize(frame, size, interpolation=cv2.INTER_CUBIC)
            for kind, value in VARIANTS:
                with self.subTest(name=relative, variant=variant_name(kind, value)):
                    circle = find_field_circle(shifted(frame, kind, value))
                    self.assertIsNotNone(circle)
                    self.assertLess(abs(circle.center[0] - centre[0]), 12)
                    self.assertLess(abs(circle.center[1] - centre[1]), 12)

    def test_field_without_circle_stays_empty(self):
        from src.tasks.map_trade.field_circle import find_field_circle

        frame = _read(FIXTURES / "map_trade/ch14_town_field_leo_tw.jpg")
        for kind, value in VARIANTS:
            with self.subTest(variant=variant_name(kind, value)):
                self.assertIsNone(find_field_circle(shifted(frame, kind, value)))


if __name__ == "__main__":
    unittest.main()
