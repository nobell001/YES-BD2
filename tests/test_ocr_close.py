"""An OCR engine dropped right after a read does not hang (src/compat/ocr_close.py)."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from src.compat import ocr_close

ROOT = Path(__file__).resolve().parents[1]
ROUNDS = 6  # without the wait it hung within 3
READ_AND_DROP = f"""
import cv2, numpy as np
import src
from onnxocr.onnx_paddleocr import ONNXPaddleOcr
page = np.full((60, 300, 3), 255, np.uint8)
cv2.putText(page, "HELLO", (5, 40), 0, 1.2, (0, 0, 0), 2)
for _ in range({ROUNDS}):
    ONNXPaddleOcr(use_angle_cls=False, use_openvino=True).ocr(page)
print("dropped them all", flush=True)
"""


class Queue:
    def __init__(self, error=None):
        self.waits = 0
        self._error = error

    def wait_all(self):
        self.waits += 1
        if self._error:
            raise self._error


class OcrCloseTest(unittest.TestCase):
    def engine_class(self):
        class Engine:
            pass

        ocr_close.patch_engine(Engine)
        return Engine

    def test_the_last_read_is_waited_for(self):
        for queue in (Queue(), Queue(RuntimeError("the read failed"))):
            engine = self.engine_class()()
            engine._async_queue = queue
            del engine
            self.assertEqual(1, queue.waits)

    def test_an_engine_without_a_queue_just_goes(self):
        engine = self.engine_class()()  # its model never loaded, or onnxruntime
        del engine

    def test_engines_dropped_after_a_read_do_not_hang(self):
        done = subprocess.run(
            [sys.executable, "-c", READ_AND_DROP],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertIn("dropped them all", done.stdout, done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
