"""Player via Leo 2026-12-05 (简中 1920x1080 全屏, 桌面分身, v0.5.16):
每周跑图 「每张图进去吸完第一面就在传送阵卡半天，一直艾琳→传送阵」, and 角色卡2
was skipped with 「疑似未开齐地图传送阵：废墟地道（前段）的传送页上没有可用的传送
阵」.  The player: 「传送阵都是开的」.  His report's small picture of that page
shows the circle's gold ring (gold share 0.21 where Leo's page has its circle;
an unopened page 0.00).

Live 4K clone 12-05 (简中, same page): the circle passed at pixel 0.916 against
the template's 0.90, and the same frame 10-15 % darker or brighter fell to
0.885-0.896 while match / zncc / bright did not move: the circle was dropped
and the card sent back by 艾琳.  The pixel score is an absolute difference, so
a dimmer or brighter screen lowers it while the shape still matches.

Now a circle whose shape passes and whose pixel score is only short (down to
TELEPORT_CIRCLE_GOLD_MIN_PIXEL) counts when its gold ring is seen; a grey
unopened circle (no gold ring, player v0.3.16 2026-11-15) is still refused.
The page is read by image only, so 繁中 (Leo's ch8 page) and 简中 (a player's
dark ch19 page) are both checked.
"""

import unittest
from pathlib import Path

import cv2
import numpy as np

from tests.test_teleport_page_circles_not_open import PLAYER_PAGE as GREY_PAGE
from tests.test_teleport_page_circles_not_open import _navigator, _read

FIXTURES = Path(__file__).resolve().parent / "fixtures/map_trade"
# Leo's 繁中 page (移動魔法陣, 戰鬥Ⅱ 盜賊的祕密基地), 1080p, circle at (892, 518).
TW_PAGE = FIXTURES / "loading_live/teleport_page_ch8_p95_33_p99_136.jpg"
# A player's 简中 page (战斗Ⅱ 通往神殿之路, dark scene), circle at (1062, 337).
CN_PAGE = FIXTURES / "map_pages/ch19_dark_teleport_page_player_summary.jpg"
# The reported page itself, 角色卡2 「战斗Ⅰ 废墟地道(前段)」, on Leo's 4K 简中
# 桌面分身 2026-12-05 (game 1920x1080): circle at (942, 561), pixel 0.915.
RUINS_PAGE = FIXTURES / "map_pages/ruins_front_teleport_page_cn_4k_clone_1080.jpg"


def _page(path):
    frame = cv2.imread(str(path))
    assert frame is not None, path
    if frame.shape[1] != 1920:
        frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_CUBIC)
    return frame


def _scaled(frame, factor):
    return np.clip(frame.astype(np.float32) * factor, 0, 255).astype(np.uint8)


def _shifted(frame, amount):
    return np.clip(frame.astype(np.int16) + amount, 0, 255).astype(np.uint8)


def _gamma(frame, gamma):
    table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
    return cv2.LUT(frame, table)


def _circles(frame):
    logs = []
    navigator = _navigator(frame)
    navigator._status = lambda name, value: logs.append(value)
    return navigator._teleport_map_teleports(frame), logs


class DimActivatedCircleTest(unittest.TestCase):
    def _assert_found(self, frame, center, why):
        found, logs = _circles(frame)
        self.assertEqual([center], [result.center for result in found], f"{why}: {logs}")
        return logs

    def test_tw_page_a_little_dimmer_or_brighter_still_has_its_circle(self):
        page = _page(TW_PAGE)
        for why, frame in (
            ("暗 20%", _scaled(page, 0.8)),
            ("亮 35%", _scaled(page, 1.35)),
            ("gamma 1.4", _gamma(page, 1.4)),
            ("减 20 灰阶", _shifted(page, -20)),
        ):
            with self.subTest(why):
                logs = self._assert_found(frame, (892, 518), why)
                # The pixel score really was under the template's 0.90.
                self.assertTrue(any("gold=" in line for line in logs), logs)

    def test_cn_player_page_a_little_dimmer_or_brighter_still_has_its_circle(self):
        page = _page(CN_PAGE)
        for why, frame in (
            ("暗 12%", _scaled(page, 0.88)),
            ("亮 20%", _scaled(page, 1.2)),
            ("gamma 1.4", _gamma(page, 1.4)),
            ("减 20 灰阶", _shifted(page, -20)),
        ):
            with self.subTest(why):
                self._assert_found(frame, (1062, 337), why)

    def test_the_reported_ruins_page_dimmer_or_brighter_still_has_its_circle(self):
        page = _page(RUINS_PAGE)
        for why, frame in (
            ("暗 12%", _scaled(page, 0.88)),
            ("暗 20%", _scaled(page, 0.8)),
            ("亮 20%", _scaled(page, 1.2)),
            ("gamma 1.2", _gamma(page, 1.2)),
            ("减 15 灰阶", _shifted(page, -15)),
        ):
            with self.subTest(why):
                self._assert_found(frame, (942, 561), why)

    def test_pages_as_they_are_keep_their_circles(self):
        self._assert_found(_page(RUINS_PAGE), (942, 561), "原图")
        self._assert_found(_page(TW_PAGE), (892, 518), "原图")
        self._assert_found(_page(CN_PAGE), (1062, 337), "原图")

    def test_a_grey_circle_without_gold_ring_is_still_refused(self):
        # The same dim circle with its ring made grey (unopened look): the
        # shape still passes and the pixel score is short, but no gold.
        frame = _scaled(_page(TW_PAGE), 0.8)
        x, y, reach = 892, 518, 40
        crop = frame[y - reach : y + reach, x - reach : x + reach]
        grey = cv2.cvtColor(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        frame[y - reach : y + reach, x - reach : x + reach] = grey
        found, logs = _circles(frame)
        self.assertEqual((), found, logs)

    def test_the_unopened_players_page_still_has_no_circle(self):
        frame = _read(GREY_PAGE)
        for why, page in (("原图", frame), ("暗 20%", _scaled(frame, 0.8)), ("亮 35%", _scaled(frame, 1.35))):
            with self.subTest(why):
                self.assertEqual((), _circles(page)[0])

    def test_gold_share_tells_open_from_grey(self):
        navigator = _navigator(_page(TW_PAGE))
        self.assertGreater(navigator._teleport_circle_gold_share(_page(TW_PAGE), (892, 518)), 0.2)
        self.assertGreater(navigator._teleport_circle_gold_share(_page(CN_PAGE), (1062, 337)), 0.05)
        grey = cv2.cvtColor(cv2.cvtColor(_page(TW_PAGE), cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        self.assertEqual(0.0, navigator._teleport_circle_gold_share(grey, (892, 518)))


if __name__ == "__main__":
    unittest.main()
