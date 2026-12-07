"""Player 2026-12-07 (简中, v0.5.29): 每日跑商 stayed on 「找商人洛兹」 after
「广场前往商店后读不到商人名字，改用 F 键和他说话」.  Another player stood on
洛兹 and the character stood a step off him in his shop area: 立即前往 got
「现在无法移动的区域。」 and F talked to nobody.  Same spot reproduced on the 4K
clone (diag/square-merchant-1207-results 909a5873, run G).

Real frames, real OCR: the refusal toast is read and 洛兹's prompt is not
(so the square path must check F), while beside him the prompt reads.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None

from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision

FIXTURES = Path(__file__).parent / "fixtures" / "square"
REFUSED = (
    # The player's own screen (tool window over the left edge, cut at the
    # right): another player on 洛兹 (names blurred), toast over the shop's lights.
    "square_roz_covered_refused_player_1080.jpg",
    # 4K clone, S 0.3 s off 洛兹, 1.4 s after 确认 (1280x720 → 1080).
    "square_roz_step_off_refused_cn_4k_clone_as_1080.jpg",
)
BESIDE = "square_roz_beside_cn_4k_clone_as_1080.jpg"


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class SquareRozCoveredTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def _navigator(self):
        engine = self.engine

        def ocr(*, frame, threshold=0.2, **_kwargs):
            boxes = []
            for points, (text, score) in engine.ocr(frame)[0] or []:
                if score < threshold:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    SimpleNamespace(
                        name=text, x=min(xs), y=min(ys),
                        width=max(xs) - min(xs), height=max(ys) - min(ys), confidence=score,
                    )
                )
            return boxes

        task = SimpleNamespace(
            config={},
            vision_threshold_key="跑图跑商识图阈值",
            info_set=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
            sleep=lambda *_a: None,
            ocr=ocr,
        )
        navigator = Navigator(task, Vision(task))
        navigator._status = lambda *_a: None
        return navigator

    def test_refusal_toast_read_and_no_roz_prompt(self):
        navigator = self._navigator()
        for name in REFUSED:
            with self.subTest(frame=name):
                frame = cv2.imread(str(FIXTURES / name))
                self.assertIsNotNone(frame)
                self.assertTrue(navigator._unreachable_toast(frame), name)
                self.assertIsNone(navigator._merchant_prompt_box(frame), name)

    def test_beside_roz_his_prompt_reads_and_no_refusal(self):
        navigator = self._navigator()
        frame = cv2.imread(str(FIXTURES / BESIDE))
        self.assertIsNotNone(frame)
        self.assertIsNotNone(navigator._merchant_prompt_box(frame))
        self.assertFalse(navigator._unreachable_toast(frame))


if __name__ == "__main__":
    unittest.main()
