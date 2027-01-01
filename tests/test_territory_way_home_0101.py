"""The 领地 is a page the tool knows its way home from.

2K clone 2027-01-01 (繁中): after 自动采集 the last cartridge on 主页 is the
领地, so 每周跑图 landed there, its card shelf went back to it, and the way home
pressed nothing for 20 s: 「当前页面没有已确认的安全返回路径」.  The house at the
top right (and H) is the way out, as in any field."""

import unittest
from unittest import mock

from src.tasks.map_trade.models import ScreenState
from src.utils import territory_page
from tests import test_page_lookalikes as lookalikes
from tests.test_special_page_start_1229 import box, picture

SHAPE = (1080, 1920, 3)


class NameTest(unittest.TestCase):
    def test_either_script_english_and_the_mark_beside_it(self):
        for name in ("領地", "领地", "領地？", "领地 2", "领地 K?", "领地 C", "TERRITORY", "Territory ?"):
            with self.subTest(name=name):
                self.assertTrue(territory_page.named([box(name, 180, 38)], SHAPE))

    def test_its_own_pages_and_other_places_are_not_it(self):
        for name, x, y in (
            ("領地擴增", 180, 38), ("領地討伐", 120, 330), ("领地讨伐", 180, 38), ("領地", 900, 500),
            ("可体验广场钓鱼领地等", 180, 38), ("Territory Expansion", 180, 38), ("", 180, 38),
        ):  # fmt: skip
            with self.subTest(name=name):
                self.assertFalse(territory_page.named([box(name, x, y)], SHAPE))


@unittest.skipIf(lookalikes.ONNXPaddleOcr is None, "onnxocr not installed")
class WayHomeTest(unittest.TestCase):
    """The navigator's own steps on real pictures; its presses are counted."""

    def setUp(self):
        self.navigator = lookalikes.navigator_with_real_ocr()
        self.pressed = []

    def _go_home(self, states, name):
        nav, states = self.navigator, iter(states)
        nav.task.operate_click = lambda *a, **k: self.pressed.append("back")
        nav.task.log_info = lambda *a, **k: None
        frame = picture(name)
        with (
            mock.patch.object(nav.vision, "capture", lambda: frame),
            mock.patch.object(nav, "classify", lambda *_a: next(states)),
            mock.patch.object(nav, "_discount_close_dialog_shown", lambda: False),
            mock.patch.object(nav, "_shop_state_at_once", lambda: None),
            mock.patch.object(nav, "_cancel_auto_move_dialog", lambda: None, create=True),
            mock.patch.object(nav, "_merchant_menu_shown", lambda: False),
            mock.patch.object(nav, "_closed_npc_panel_left_open", lambda: False),
            mock.patch.object(nav, "wait_state", lambda *_a, **_k: self.pressed.append("waited") or ScreenState.UNKNOWN),
            mock.patch.object(nav, "_click_chapter_home_button", lambda *_a: self.pressed.append("house")),
            mock.patch.object(nav, "_wait_for_cartridge_home", lambda **_k: self.pressed[-1:] == ["house"]),
        ):
            return nav._return_home_pass()

    def test_the_house_is_pressed_at_once(self):
        for name in ("gather/quarry_tw.jpg", "gather/quarry_cn.jpg", "gather/no_site.jpg"):
            with self.subTest(picture=name):
                self.pressed.clear()
                self.assertTrue(self._go_home([ScreenState.UNKNOWN], name).success)
                self.assertEqual(["house"], self.pressed)

    def test_back_from_the_card_shelf_it_does_not_wait_for_a_field(self):
        self.assertTrue(self._go_home([ScreenState.CARD_MENU], "gather/quarry_tw.jpg").success)
        self.assertEqual(["back", "house"], self.pressed)

    def test_a_sign_read_beside_the_name_does_not_hide_it(self):
        # 2K clone 2027-01-01: 「6 领地」, 「领地 K?」 cost one more try (5 s).
        frame = picture("title/title_touch_2k_clone.jpg")
        for names, known in ((("6", "领地"), True), (("領地", "K?"), True), (("領地擴增",), False), (("領",), False)):
            boxes = [box(name, 180, 38) for name in names]
            with (
                self.subTest(names=names),
                mock.patch.object(self.navigator.vision, "capture", lambda: frame),
                mock.patch.object(self.navigator.vision, "ocr_boxes", lambda *_a, _boxes=boxes, **_k: _boxes),
            ):
                self.assertEqual(known, self.navigator._in_territory())

    def test_after_the_card_shelf_one_reading_of_the_name_is_enough(self):
        readings = iter([True])
        with mock.patch.object(self.navigator, "_in_territory", lambda: next(readings)):
            self.assertTrue(self._go_home([ScreenState.CARD_MENU], "gather/quarry_tw.jpg").success)
        self.assertEqual(["back", "house"], self.pressed)

    def test_another_unknown_page_still_gets_no_press(self):
        result = self._go_home([ScreenState.UNKNOWN], "title/title_touch_2k_clone.jpg")
        self.assertFalse(result.success)
        self.assertEqual([], self.pressed)

    def test_the_house_is_found_there(self):
        from src.tasks.map_trade.home_house import find_house

        for name in ("gather/quarry_tw.jpg", "gather/quarry_cn.jpg"):
            with self.subTest(picture=name):
                house = find_house(self.navigator.vision, picture(name))
                self.assertIsNotNone(house)
                self.assertLess(abs(house.center[0] - 1797) + abs(house.center[1] - 63), 25)


if __name__ == "__main__":
    unittest.main()
