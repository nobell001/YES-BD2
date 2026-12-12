"""跑商 presses 主页's recent card only when it is 梦幻广场.

Leo 2026-12-12 「不能點廣場卡帶 直接傳送到商人嗎」, after the 4K clone run where
the recent card was 钓鱼 (FISHING VOYAGE): the press opened the 码头, its
moving sea passed for loading for ~20 s, the trade's own way home refused
that page twice, and only then 游戏卡珍藏集 → 广场卡带 (22 s lost).

Now the F card's logo decides first: 「FANTASIA SQUARE」 → the recent card,
anything else → 游戏卡珍藏集's square card at once.  Real 主页 pictures from
Leo's PCs (tests/fixtures/home_recent, both clients, 1080p-4K).
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.utils.fantasia_square import recent_card_is_square

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOMES = FIXTURES / "home_recent"
SQUARE = ("square_cn_1920", "square_cn_3840", "square_tw_2560")
NOT_SQUARE = (
    "fishing_cn_1920",
    "fishing_cn_1920_2",
    "fishing_cn_1920_3",
    "story_tw_3840",
    "story_tw_2560",
    "story_cn_3840",
    "pvp_tw_2560",
    "pvp_cn_3840",
    "pvp_cn_1920",
    "other_diner_cn_3840",
    "other_evilcastle_tw_2560",
    "other_territory_cn_1920",  # FANTASIA TERRITORY: same first word
)
# 繁中 2K homes with 镜中之战 as the recent card (重复战斗 over it).
OTHER_TW = ("home_repeat/home_done_tw_2k.jpg", "home_repeat/home_running_tw_2k.jpg")


def home(name: str):
    frame = cv2.imread(str(HOMES / f"{name}.jpg"), cv2.IMREAD_COLOR)
    if frame is None:
        raise FileNotFoundError(name)
    return frame


class RecentCardLogoTest(unittest.TestCase):
    def test_square_on_every_resolution_both_clients(self):
        for name in SQUARE:
            for size in ((1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160)):
                with self.subTest(picture=name, size=size):
                    frame = cv2.resize(home(name), size, interpolation=cv2.INTER_AREA)
                    square, score = recent_card_is_square(frame, {}, {})
                    self.assertTrue(square, score)
                    self.assertGreaterEqual(score, 0.9)

    def test_no_other_recent_card_counts(self):
        for name in NOT_SQUARE:
            for size in ((1280, 720), (1920, 1080), (2560, 1440)):
                with self.subTest(picture=name, size=size):
                    frame = cv2.resize(home(name), size, interpolation=cv2.INTER_AREA)
                    square, score = recent_card_is_square(frame, {}, {})
                    self.assertFalse(square, score)
                    self.assertLess(score, 0.7)
        for path in OTHER_TW:
            with self.subTest(picture=path):
                frame = cv2.imread(str(FIXTURES / path), cv2.IMREAD_COLOR)
                self.assertFalse(recent_card_is_square(frame, {}, {})[0])

    def test_no_frame_is_not_the_square(self):
        self.assertEqual((False, -1.0), recent_card_is_square(None, {}, {}))


class EnterSquareTest(unittest.TestCase):
    """_enter_square on the real pictures: which way into the square."""

    def _enter(self, picture):
        events = []
        task = SimpleNamespace(
            config={},
            sleep=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
            info_set=lambda *_a: None,
            operate_click=lambda *point, **_k: events.append(("click", point)),
            _recent_cartridge_guard=lambda _label: "free",
            _square_by_collection=lambda _label, _home: events.append("collection") or True,
        )
        navigator = Navigator(task, SimpleNamespace(capture=lambda: picture))
        navigator._status = lambda *_a: None
        navigator.return_home = lambda: (
            events.append("home") or NavigationResult(True, ScreenState.HOME, "")
        )
        navigator._open_story_quick_switcher = lambda *_a, **_k: self.fail("no quick switch")
        navigator._wait_for_field_or_square = lambda: "square"
        navigator.classify = lambda *_a: ScreenState.UNKNOWN
        result = navigator._enter_square()
        self.assertTrue(result.success, result.message)
        return events

    def test_fishing_recent_card_is_never_pressed(self):
        for name in ("fishing_cn_1920", "fishing_cn_1920_2", "fishing_cn_1920_3"):
            with self.subTest(picture=name):
                self.assertEqual(["home", "collection"], self._enter(home(name)))

    def test_story_pvp_and_other_cards_go_straight_to_the_square_card(self):
        for name in ("story_tw_2560", "story_cn_3840", "pvp_tw_2560", "other_territory_cn_1920"):
            with self.subTest(picture=name):
                self.assertEqual(["home", "collection"], self._enter(home(name)))

    def test_square_recent_card_is_pressed_both_clients(self):
        from src.tasks.BaseBD2Task import CARTRIDGE_RECENT_ENTRY_POINT

        for name in SQUARE:
            with self.subTest(picture=name):
                self.assertEqual(
                    ["home", ("click", CARTRIDGE_RECENT_ENTRY_POINT)], self._enter(home(name))
                )


if __name__ == "__main__":
    unittest.main()
