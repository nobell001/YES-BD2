"""拼圖活動 on the 繁中 client (Leo 12-23: 「拼圖活動為什麼消不掉」).

The 繁中 page words the open-every-tile button 「開啟全部」; the 简中 page says
「全部解锁」.  Its other button, a grey 「即時更新」, was already known, so the
page counted as handled with nothing pressed and the card kept its red badge.
"""

import unittest

import cv2

from src.tasks.EventRewardTask import find_badges
from tests import test_event_exchange_tw as exchange

_box = exchange.BothClientsTest._box
_lit = exchange.BothClientsTest._lit

CLIENTS = (("開啟全部", "即時更新", True), ("全部解锁", "即刻刷新", False))


class PuzzlePageTest(unittest.TestCase):
    def test_open_all_is_pressed_and_asks_confirm_on_both_clients(self):
        for unlock_text, refresh_text, traditional in CLIENTS:
            with self.subTest(text=unlock_text):
                unlock = _box(unlock_text, traditional, x=1434, y=730)
                refresh = _box(refresh_text, traditional, x=1231, y=744)
                frames = [_lit(unlock), _lit()]
                pressed, confirms = [], []
                task = exchange._task(frames[0], [refresh, unlock], pressed)
                task.capture_frame = lambda: frames[0]

                def press(box, **_k):
                    pressed.append(box.name)
                    frames.pop(0)

                task._click_reference_box = press
                task._confirm_dialog = lambda _label: confirms.append(pressed[-1]) or True
                self.assertTrue(task._press_what_is_lit("拼图活动"))
                self.assertEqual([unlock.name], pressed)
                self.assertEqual([unlock.name], confirms)

    def test_a_grey_open_all_is_left_alone(self):
        for unlock_text, refresh_text, traditional in CLIENTS:
            with self.subTest(text=unlock_text):
                boxes = [
                    _box(refresh_text, traditional, x=1231, y=744),
                    _box(unlock_text, traditional, x=1434, y=730),
                ]
                pressed = []
                exchange._task(_lit(), boxes, pressed)._press_what_is_lit("拼图活动")
                self.assertEqual([], pressed)


@unittest.skipIf(exchange.ONNXPaddleOcr is None, "onnxocr not installed")
class LivePuzzlePageTest(unittest.TestCase):
    """Leo's own 繁中 page, 2K PC clone 12-23, before and after the live run."""

    @staticmethod
    def _page(name):
        frame = cv2.imread(str(exchange.PAGE.with_name(name)))
        boxes = exchange._panel_boxes(frame)
        task = exchange._task(frame, boxes, [])
        return frame, {word: on for word, _box, on in task._page_buttons(frame, boxes, set())}

    def test_with_pens_only_open_all_is_lit(self):
        frame, lit = self._page("puzzle_page_tw_clone_1080.jpg")
        self.assertEqual({"开启全部": True, "即时更新": False}, lit)
        self.assertEqual(1, len(find_badges(frame)))

    def test_without_pens_nothing_is_lit_and_the_badge_is_gone(self):
        frame, lit = self._page("puzzle_page_no_pens_tw_clone_1080.jpg")
        self.assertEqual({"开启全部": False, "即时更新": False}, lit)
        self.assertEqual([], find_badges(frame))


if __name__ == "__main__":
    unittest.main()
