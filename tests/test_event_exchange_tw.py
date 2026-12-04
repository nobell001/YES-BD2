"""活動交換所 on the 繁中 client (Leo's 2K PC 12-04, v0.5.4, 「活動 交換頁他沒有按交換
100次 就關掉了」).

The 繁中 page words its buttons 「交換1次／交換100次」 and 「即時更新」; the 简中
page says 「兑换N次」 and 「即刻刷新」.  The tool only knew the 简中 words, so it
opened the badged 3.5th 活動交換所, found 「页面上没有认得的按钮」 and closed it
twice.  These tests read the player's own page with the real OCR, and both
clients' words the way the live tool sees them (game_text.to_tool_text).
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.EventRewardTask import PANEL_ROI, EventRewardTask
from src.utils import game_text

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

PAGE = Path(__file__).resolve().parent / "fixtures" / "event_reward" / "exchange_page_tw_2k_as_1080.jpg"
_ENGINE = None


def _panel_boxes(frame):
    """PANEL_ROI read the way the live tool reads it on the 繁中 client."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
    x, y, w, h = PANEL_ROI
    boxes = []
    for points, (text, _score) in _ENGINE.ocr(frame[y : y + h, x : x + w])[0] or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        boxes.append(
            SimpleNamespace(
                name=game_text.to_tool_text(text, True),
                x=x + min(xs),
                y=y + min(ys),
                width=max(xs) - min(xs),
                height=max(ys) - min(ys),
            )
        )
    return boxes


def _task(frame, boxes, pressed, confirm=True):
    task = object.__new__(EventRewardTask)
    task.capture_frame = lambda: frame
    task.info_set = lambda *a, **k: None
    task.log_info = lambda *a, **k: None
    task.sleep = lambda *_a: None
    task._save_flow_diagnostic = lambda *_a: None
    task._paid_now = lambda *_a: False
    task._reference_boxes = lambda _frame, roi, _name: boxes if roi == PANEL_ROI else []
    task._hand_points = lambda *_a: []
    task._click_reference_box = lambda box, **_k: pressed.append(box.name)
    task._confirm_dialog = lambda *_a: confirm
    task._settle = lambda *_a: None
    task._page_skip_why = ""
    return task


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerExchangePageTest(unittest.TestCase):
    """The player's own page (2560x1440 繁中, 210 coins)."""

    @classmethod
    def setUpClass(cls):
        cls.frame = cv2.imread(str(PAGE))
        cls.boxes = _panel_boxes(cls.frame)

    def test_both_exchange_buttons_are_known_and_lit(self):
        buttons = _task(self.frame, self.boxes, [])._page_buttons(self.frame, self.boxes, set())
        lit = {word: on for word, _box, on in buttons}
        self.assertTrue(lit.get("兑换100次"), buttons)
        self.assertTrue(lit.get("兑换1次"), buttons)

    def test_refresh_is_known_but_grey(self):
        # 「即時更新」 0/1 is grey on this page: known, never pressed.
        buttons = _task(self.frame, self.boxes, [])._page_buttons(self.frame, self.boxes, set())
        self.assertIn(("即时更新", False), [(word, on) for word, _box, on in buttons])

    def test_the_page_is_handled_and_100_is_pressed_first(self):
        pressed = []
        task = _task(self.frame, self.boxes, pressed, confirm=False)
        self.assertTrue(task._handle_page("活动交换所"))
        self.assertEqual("", task._page_skip_why)
        self.assertEqual("交换100次", pressed[0])


class BothClientsTest(unittest.TestCase):
    """Each exchange-page word on the 繁中 and 简中 client (Leo 11-19)."""

    @staticmethod
    def _box(text, traditional, x=1300, y=720):
        return SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=90, height=26)

    @staticmethod
    def _lit(*boxes):
        frame = np.full((1080, 1920, 3), 40, np.uint8)
        for box in boxes:
            frame[box.y : box.y + box.height, box.x : box.x + box.width] = 255
        return frame

    def _pressed(self, boxes):
        pressed = []
        _task(self._lit(*boxes), boxes, pressed, confirm=False)._press_what_is_lit("兑换所")
        return pressed

    def test_exchange_100_on_both_clients(self):
        for text, traditional in (("交換100次", True), ("兑换100次", False)):
            with self.subTest(text=text):
                box = self._box(text, traditional)
                self.assertEqual([box.name], self._pressed([box]))

    def test_the_bigger_exchange_goes_first_on_both_clients(self):
        for one, hundred, traditional in (("交換1次", "交換100次", True), ("兑换1次", "兑换100次", False)):
            with self.subTest(traditional=traditional):
                small = self._box(one, traditional, x=500)
                big = self._box(hundred, traditional, x=700)
                self.assertEqual(big.name, self._pressed([small, big])[0])

    def test_refresh_on_both_clients_comes_first_and_asks_confirm(self):
        for refresh_text, exchange_text, traditional in (
            ("即時更新", "交換100次", True),
            ("即刻刷新", "兑换100次", False),
        ):
            with self.subTest(traditional=traditional):
                refresh = self._box(refresh_text, traditional, x=1400, y=200)
                exchange = self._box(exchange_text, traditional)
                frames = [self._lit(refresh, exchange), self._lit(exchange), self._lit()]
                pressed, confirms = [], []
                task = _task(frames[0], [refresh, exchange], pressed)
                task.capture_frame = lambda: frames[0]

                def press(box, **_k):
                    pressed.append(box.name)
                    frames.pop(0)

                task._click_reference_box = press
                task._confirm_dialog = lambda label: confirms.append(pressed[-1]) or True
                task._press_what_is_lit("兑换所")
                self.assertEqual([refresh.name, exchange.name], pressed)
                self.assertEqual([refresh.name, exchange.name], confirms)

    def test_page_title_and_coin_line_are_not_buttons(self):
        rows = [self._box("交換所活動", True, x=400), self._box("獲得交換所硬幣", True, x=600)]
        self.assertEqual([], self._pressed(rows))


if __name__ == "__main__":
    unittest.main()
