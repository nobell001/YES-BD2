"""The OCR gives its memory back when a run ends (src/compat/ocr_memory.py)."""

from __future__ import annotations

import gc
import threading
import unittest
import weakref
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.compat import ocr_memory
from src.tasks import problem_report


class DropTest(unittest.TestCase):
    def test_no_engine_loaded_is_fine(self):
        ocr_memory.drop_after_run(SimpleNamespace())
        ocr_memory.drop_after_run(SimpleNamespace(executor=SimpleNamespace(_ocr_lib={})))

    def test_only_the_outer_run_does_it(self):
        task = SimpleNamespace(name="一键完成日常", child_tasks=["领取邮件"])
        with (
            mock.patch.object(problem_report, "_ring", object()),
            mock.patch.object(problem_report, "_attach"),
            mock.patch.object(problem_report, "begin"),
            mock.patch.object(problem_report, "end"),
            mock.patch.object(ocr_memory, "drop_after_run") as drop,
        ):
            with problem_report.run_scope(task):
                with problem_report.run_scope(SimpleNamespace(name="领取邮件")):
                    pass
                drop.assert_not_called()
            drop.assert_called_once_with(task)

    def test_the_engine_goes_and_the_next_read_loads_one_that_reads_the_same(self):
        import cv2
        from ok.task.TaskExecutor import TaskExecutor
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        page = np.full((80, 360, 3), 255, np.uint8)
        cv2.putText(page, "HELLO 120", (8, 55), 0, 1.4, (0, 0, 0), 3)
        executor = SimpleNamespace(
            _ocr_lib={},
            _ocr_lib_lock=threading.Lock(),
            _create_ocr_lib=lambda _name: ONNXPaddleOcr(
                use_angle_cls=False, use_openvino=True, use_npu=False
            ),
        )

        def read():
            return [line[1] for line in TaskExecutor.ocr_lib(executor).ocr(page, cls=False)[0]]

        before = read()
        old = weakref.ref(executor._ocr_lib["default"].text_recognizer)
        ocr_memory.drop_after_run(SimpleNamespace(executor=executor))
        gc.collect()
        self.assertIsNone(old())
        self.assertTrue(before)
        self.assertEqual(before, read())


if __name__ == "__main__":
    unittest.main()
