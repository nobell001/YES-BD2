"""YES-BD2 #144 (v0.5.55, 1080p 简中): 无限抽抽乐 stopped with 「按了确认框的确认
没有反应」; the player: 「确认键一直点不到 … 点击位置上调一点就行」.

The 确认 press was a fixed point measured on one 繁中 dialog (2K clone).  The
dialog is as tall as its text, so its buttons move.  The press now goes to the
middle of the 确认 word the look found.  Real OCR on the 繁中 fixtures; the
shorter dialog is that fixture with the yellow 「先前的10次…將消失」 line cut out
(made here, not a player frame)."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import InfiniteGachaTask as task_file
from src.utils.chinese import to_simplified

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "infinite_gacha"
BUTTON_ROWS_TW_1080 = (656, 699)  # 確認 button, measured on redraw_dialog_tw_1080.jpg
CUT = (570, 636)  # the yellow line's rows


def _shorter_dialog():
    frame = cv2.imread(str(FIXTURES / "redraw_dialog_tw_1080.jpg"))
    lifted = frame.copy()
    gap = CUT[1] - CUT[0]
    lifted[CUT[0] : 760 - gap] = frame[CUT[1] : 760]
    lifted[760 - gap : 760, 600:1320] = frame[740:741, 600:1320]
    return lifted, (BUTTON_ROWS_TW_1080[0] - gap, BUTTON_ROWS_TW_1080[1] - gap)


class OkWordTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        try:
            cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)
        except ImportError:
            cls.engine = ONNXPaddleOcr(use_angle_cls=False)

    def _ok_box(self, frame):
        """The 确认 box the task's look finds, in 1920x1080 reference."""
        scale = frame.shape[1] / 1920
        x, y, w, h = task_file.DIALOG_ROI
        part = frame[int(y * scale) : int((y + h) * scale), int(x * scale) : int((x + w) * scale)]
        boxes = []
        for box, (text, _score) in self.engine.ocr(part)[0] or []:
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            boxes.append(
                SimpleNamespace(
                    name=to_simplified(text),  # as BaseBD2Task hands it on
                    x=x + min(xs), y=y + min(ys), width=max(xs) - min(xs), height=max(ys) - min(ys)
                )
            )
        ok = task_file.InfiniteGachaTask._box_with(boxes, task_file.DIALOG_OK_WORDS)
        self.assertIsNotNone(ok, [b.name for b in boxes])
        return ok

    def test_word_middle_is_the_measured_centre(self):
        for name in ("redraw_dialog_tw_1080.jpg", "redraw_dialog_tw_1440.jpg"):
            frame = cv2.imread(str(FIXTURES / name))
            x, y = task_file.ok_point(self._ok_box(frame))
            self.assertLess(abs(x - 1044), 8, name)
            self.assertTrue(BUTTON_ROWS_TW_1080[0] + 6 <= y <= BUTTON_ROWS_TW_1080[1] - 6, (name, y))

    def test_shorter_dialog_is_pressed_on_its_button(self):
        frame, (top, bottom) = _shorter_dialog()
        _x, y = task_file.ok_point(self._ok_box(frame))
        self.assertTrue(top + 6 <= y <= bottom - 6, y)
        # The old fixed point is below that button: the press did nothing.
        self.assertGreater(task_file.DIALOG_OK_POINT[1], bottom)

    def test_no_word_box_keeps_the_fixed_point(self):
        self.assertEqual(task_file.DIALOG_OK_POINT, task_file.ok_point(None))
        far = SimpleNamespace(x=1700, y=1000, width=40, height=20)  # never the buy corner
        self.assertEqual(task_file.DIALOG_OK_POINT, task_file.ok_point(far))


if __name__ == "__main__":
    unittest.main()
