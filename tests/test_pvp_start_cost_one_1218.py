"""YES-BD2 #148 (v0.5.55, 1080p, 1倍): 镜中之战 cancelled with 「「战斗开始」按钮上
没认出每场花几杯（读到：战斗开始 | 战斗开始）」.  The button showed 「战斗开始 🍹 1」;
the lone thin 1 is lost at 1x and 2x and read at 3x (real OCR, player's frame)."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import PVPTask as pvp_module
from src.tasks.PVPTask import PVPTask

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "pvp" / "auto_battle_dialog_cost_one_issue148_1080.png"


def _player_frame():
    frame = np.zeros((1080, 1920, 3), np.uint8)
    dialog = cv2.imread(str(FIXTURE))
    frame[215 : 215 + dialog.shape[0], 555 : 555 + dialog.shape[1]] = dialog
    return frame


class StartCostOneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        try:
            cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)
        except ImportError:
            cls.engine = ONNXPaddleOcr(use_angle_cls=False)

    def _task(self):
        task = object.__new__(PVPTask)
        task.info_set = lambda *a, **k: None
        scales = []

        def ocr_boxes(frame, name, roi=None, ocr_scale=1.0):
            x, y, w, h = roi
            crop = frame[y : y + h, x : x + w]
            if ocr_scale != 1.0:
                crop = cv2.resize(crop, None, fx=ocr_scale, fy=ocr_scale, interpolation=cv2.INTER_CUBIC)
            scales.append(ocr_scale)
            found = self.engine.ocr(crop)[0] or []
            return [SimpleNamespace(name=text, confidence=score) for _box, (text, score) in found]

        task._ocr_boxes = ocr_boxes
        return task, scales

    def test_lone_one_on_the_start_button_is_read(self):
        task, scales = self._task()
        self.assertEqual(1, task._start_cost_on(_player_frame()))
        self.assertIn(3.0, scales)

    def test_the_button_is_read_enlarged_up_to_three_times(self):
        self.assertEqual((1.0, 2.0, 3.0), pvp_module.START_COST_SCALES)


if __name__ == "__main__":
    unittest.main()
