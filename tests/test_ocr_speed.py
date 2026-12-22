"""The same picture is read once, and read as onnxocr read it."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

from src.compat import ocr_speed, ocr_telemetry
from src.compat.ocr_models import RECOGNIZER_MODEL

ROOT = Path(__file__).resolve().parents[1]


class KeptTest(unittest.TestCase):
    def test_the_oldest_used_goes_first(self):
        kept = ocr_speed.Kept(2)
        kept.put("a", 1)
        kept.put("b", 2)
        self.assertEqual(1, kept.get("a"))
        kept.put("c", 3)
        self.assertIsNone(kept.get("b"))
        self.assertEqual((1, 3), (kept.get("a"), kept.get("c")))

    def test_one_pixel_or_another_shape_is_another_picture(self):
        image = np.zeros((4, 6, 3), dtype=np.uint8)
        changed = image.copy()
        changed[3, 5, 2] = 1
        keys = {
            ocr_speed.picture_key(image),
            ocr_speed.picture_key(changed),
            ocr_speed.picture_key(image.reshape(6, 4, 3)),
            ocr_speed.picture_key(image, 320),
        }
        self.assertEqual(4, len(keys))
        # A cut out of a bigger frame is the same picture as its copy.
        frame = np.arange(300, dtype=np.uint8).reshape(10, 10, 3)
        cut = frame[2:6, 3:8]
        self.assertEqual(ocr_speed.picture_key(cut), ocr_speed.picture_key(cut.copy()))


class FakeSystem:
    def __init__(self):
        self.reads = 0

    def __call__(self, image, cls=True):
        self.reads += 1
        if not image.any():
            raise RuntimeError("stopped")
        return [np.zeros((4, 2))], [(f"第{self.reads}次", 0.9)]


class SameImageTest(unittest.TestCase):
    def setUp(self):
        system_class = type("System", (FakeSystem,), {"__call__": FakeSystem.__call__})
        ocr_speed.patch_system(system_class)
        self.system = system_class()

    def test_read_once_until_a_pixel_changes(self):
        image = np.full((20, 40, 3), 9, dtype=np.uint8)
        before = ocr_speed.known_reads()
        first = self.system(image)
        first[0][0][:] = 77  # a caller moving its box must not move the kept one
        again = self.system(image.copy())
        self.assertEqual(1, self.system.reads)
        self.assertEqual(1, ocr_speed.known_reads() - before)
        self.assertEqual([("第1次", 0.9)], again[1])
        self.assertEqual(0, again[0][0].max())
        image[0, 0, 0] = 10
        self.assertEqual([("第2次", 0.9)], self.system(image)[1])

    def test_a_failed_read_is_not_kept(self):
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                self.system(np.zeros((20, 40, 3), dtype=np.uint8))
        self.assertEqual(2, self.system.reads)


class RealRecognizerTest(unittest.TestCase):
    """The folded model and the kept crops against onnxocr's own code."""

    def test_same_text_and_score_as_the_whole_output(self):
        import openvino
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        reader = ONNXPaddleOcr(use_openvino=True, use_npu=False, use_angle_cls=False)
        recognizer = reader.text_recognizer
        self.assertEqual(2, len(recognizer.session.outputs), "the model is not folded")
        crops = []
        for text, width in (("120%", 90), ("608693", 150), ("BROWNDUST2 7/28", 340), ("", 60)):
            crop = np.full((36, width, 3), 30, dtype=np.uint8)
            cv2.putText(crop, text, (4, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (240, 240, 240), 2)
            crops.append(crop)
        read = recognizer(crops)
        self.assertEqual("608693", read[1][0])

        # Read from memory, not by its path: the file as it is, 18,710 scores.
        core = openvino.Core()
        whole = core.compile_model(core.read_model(RECOGNIZER_MODEL.read_bytes()), "CPU")
        self.assertEqual(1, len(whole.outputs))
        order = np.argsort([crop.shape[1] / crop.shape[0] for crop in crops])
        widest = max(320 / 48, max(crop.shape[1] / crop.shape[0] for crop in crops))
        batch = np.stack([recognizer.resize_norm_img(crops[i], widest) for i in order])
        expected = recognizer.postprocess_op(whole(batch)[0])
        for i, (text, score) in zip(order, expected):
            self.assertEqual(text, read[i][0])
            self.assertAlmostEqual(score, read[i][1], places=2)

        # Kept: nothing runs again.
        recognizer.run = lambda *_a, **_k: self.fail("read again")
        try:
            self.assertEqual(read, recognizer(crops))
            self.assertEqual([], recognizer([]))
        finally:
            del recognizer.run


class NoTelemetryTest(unittest.TestCase):
    def test_openvino_loads_without_its_reporter(self):
        code = (
            "import src, sys, openvino\n"
            "assert sys.modules['openvino_telemetry'] is None\n"
            "assert openvino.Core\n"
        )
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=120)

    def test_one_already_loaded_is_left(self):
        modules = {ocr_telemetry.PACKAGE: object()}
        self.assertFalse(ocr_telemetry.install_no_telemetry(modules))
        self.assertIsNotNone(modules[ocr_telemetry.PACKAGE])


if __name__ == "__main__":
    unittest.main()
