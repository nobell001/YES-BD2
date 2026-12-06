"""Player via Leo 2026-12-05 「每张图进去吸完第一面就在传送阵卡半天，一直艾琳→
传送阵」; live 4K 简中 2026-12-06 (main desktop, 2 of 2 runs, frames on
scratch/live726-frames-1206 r2c / r2c2).

Standing a few steps beside the 废墟地道（后段） circle, the hand is not shown
and the area-map icon does not walk there.  The next way clicks the circle in
view on the field: the character walks onto it AND the game opens 移动魔法阵 by
itself ~2 s after the click.  The tool only waited for the hand (hidden by
the page), stepped by keys, then closed the page as one left over and went
round by 艾琳 (+60 s).

Now the page that opened by itself is used, after the click walk, the key
steps, and the area-map walk alike.  简中 page (the live one) and 繁中 page
(Leo's ch8 移動魔法陣) both; fields and area maps never count as the page.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision

FIXTURES = Path(__file__).resolve().parent / "fixtures/map_trade"
CN_FIELD = FIXTURES / "field_circle_ruins_back_beside_cn_live_1080.jpg"
CN_PAGE = FIXTURES / "map_pages/ruins_back_page_opened_by_itself_cn_live_1080.jpg"
TW_FIELD = FIXTURES / "field_circle_subway_leo_tw.jpg"
TW_PAGE = FIXTURES / "loading_live/teleport_page_ch8_p95_33_p99_136.jpg"
# Area maps / fields that must never be taken for the page.
NOT_PAGES = (
    CN_FIELD,
    TW_FIELD,
    FIXTURES / "ch14_town_field_leo_tw.jpg",
)


def _read(path):
    frame = cv2.imread(str(path))
    assert frame is not None, path
    if frame.shape[1] != 1920:
        frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_CUBIC)
    return frame


@mock.patch("src.tasks.map_trade.navigator_sandbox.FIELD_CIRCLE_STILL_SECONDS", 0.05)
class PageOpenedByItselfTest(unittest.TestCase):
    def _navigator(self, frames):
        calls = []
        looks = {"n": 0}
        task = SimpleNamespace(
            config={},
            ocr=lambda **_k: [],
            info_set=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            hold_key=lambda key, seconds, after_sleep=0.0: calls.append(("key", key)) or True,
            sleep=lambda *_a: None,
        )
        vision = Vision(task)

        def capture():
            looks["n"] += 1
            return frames[min(looks["n"], len(frames)) - 1]

        vision.capture = capture
        vision.click_client = lambda center, *_a, **_k: calls.append(("click", tuple(center)))
        navigator = Navigator(task, vision)
        navigator._status = lambda *_a: None
        navigator._click_sandbox_teleport_interaction = lambda **_k: False  # hidden by the page
        navigator._open_circle_page = lambda trigger: (
            calls.append(("page", trigger))
            or NavigationResult(True, ScreenState.AREA_MAP, trigger)
        )
        navigator._close_teleport_page_left_open = lambda: calls.append(("closed",)) or True
        return navigator, calls

    def _click_walk(self, field, page):
        # The click look, one look still on the field (walking), then the page.
        navigator, calls = self._navigator([_read(field), _read(field), _read(page)])
        result = navigator._walk_to_circle_in_view()
        self.assertIsNotNone(result)
        self.assertTrue(result.success, result.message)
        self.assertEqual("click", calls[0][0])
        self.assertEqual([], [c for c in calls if c[0] in ("key", "closed")])
        self.assertEqual("page", calls[-1][0])
        self.assertIn("传送页自己打开", calls[-1][1])

    def test_click_walk_page_opened_by_itself_cn(self):
        self._click_walk(CN_FIELD, CN_PAGE)

    def test_click_walk_page_opened_by_itself_tw(self):
        self._click_walk(TW_FIELD, TW_PAGE)

    def test_page_opening_during_key_steps_is_used(self):
        navigator, calls = self._navigator([_read(CN_FIELD)])
        navigator._follow_click_walk_to_circle = lambda *_a: "still"
        frames = iter([_read(CN_FIELD), _read(CN_PAGE)])
        last = {"f": None}

        def capture():
            last["f"] = next(frames, last["f"])
            return last["f"]

        navigator.vision.capture = capture
        result = navigator._walk_to_circle_in_view()
        self.assertTrue(result.success)
        self.assertNotIn(("closed",), calls)
        self.assertIn("传送页自己打开", calls[-1][1])

    def test_fields_and_area_maps_are_not_the_page(self):
        navigator, _calls = self._navigator([_read(CN_FIELD)])
        for path in NOT_PAGES:
            with self.subTest(path=path.name):
                self.assertFalse(navigator._map_page_marks(_read(path)))
        for path in (CN_PAGE, TW_PAGE):
            with self.subTest(path=path.name):
                self.assertTrue(navigator._map_page_marks(_read(path)))

    def test_no_page_still_ends_as_before(self):
        # The field on every look, no hand: keys tried, then the area map.
        navigator, calls = self._navigator([_read(CN_FIELD)])
        self.assertIsNone(navigator._walk_to_circle_in_view())
        self.assertNotIn("page", [c[0] for c in calls])


if __name__ == "__main__":
    unittest.main()
