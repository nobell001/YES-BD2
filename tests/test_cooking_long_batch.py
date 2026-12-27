"""Player v0.4.3, 1080p windowed, 2026-11-19 19:38 (problem summary).

巧克力面包 was cooked with MAX.  A big batch cooks longer than STUCK_SECONDS
and on the detail page only the small 「製作中.. N%」 and the ring change, so
the whole picture counts as still: the wait gave up after 10 s with
「未识别到含料理名和数量的结果条，OCR=-（画面 10 秒没动）」, 返回 was then
ignored (the game ignores 返回 while a batch cooks) and the bar showed later.
Every later dish was stopped.

A new percentage is the game working: keep waiting.

YES-BD2 #192 (v0.6.10, 简中 桌面分身, 2026-12-27): 水果冰沙 ×10000 cooked for
51 s (21% at 10 s, 41% at 21 s, 61% at 31 s, 96% at 47 s), the 40 s cap gave
it up while it cooked, four times in one run, and every later dish was
stopped.  Now only a percent that stands still for LOADING_MAX_SECONDS, or
COOKING_BATCH_MAX_SECONDS in all, ends the wait.  The summary's 「最后」 said
「当前未识别到食谱：火烤鱼板棒」, a dish that was only skipped.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_cooking import (
    COOKING_BATCH_MAX_SECONDS,
    COOKING_COMPLETION_TIMEOUT,
    CookingRecipeOutcome,
)
from src.tasks.map_trade.vision import Vision
from src.utils.wait_limits import LOADING_MAX_SECONDS, STUCK_SECONDS, StillTimer

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade"
COOKING = "cooking_second_batch_tw_in_progress_2k_clone_as_1080.jpg"
RECIPE = "巧克力面包"
STILL_FRAME = np.full((1080, 1920, 3), 20, dtype=np.uint8)


class _Task:
    def __init__(self):
        self.logs = []

    def log_info(self, message, **_kwargs):
        self.logs.append(("info", message))

    def log_warning(self, message, **_kwargs):
        self.logs.append(("warning", message))

    def info_set(self, *_args):
        pass


def _timed_trader(script):
    """``script(now) -> (bar text, centre text)``; the picture never moves."""
    clock = {"now": 0.0}
    task = _Task()
    task.sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
    trader = object.__new__(Trader)
    trader.task = task

    def ocr_text(_frame, name, **_kwargs):
        bar, centre = script(clock["now"])
        return centre if name.endswith("制作中") else bar

    trader.vision = SimpleNamespace(
        capture=lambda: STILL_FRAME, ocr_text=ocr_text, simplify=str
    )
    trader._cooking_detail_snapshot = lambda *_args: object()
    return trader, task, clock


def _cooking_for(seconds):
    """A batch at a steady pace that ends with its bar after ``seconds``."""

    def script(now):
        if now >= seconds:
            return "巧克力麵包×10000", ""
        return "", f"製作中..{int(now * 100 / seconds)}%"

    return script


class LongBatchTest(unittest.TestCase):
    def _wait(self, script, timeout=40.0, recipe=RECIPE):
        trader, task, clock = _timed_trader(script)
        with patch("src.tasks.map_trade.trader_cooking.monotonic", lambda: clock["now"]):
            frame = trader._wait_for_cooking_result(recipe, timeout)
        return frame, trader, task, clock

    def test_batch_longer_than_stuck_seconds_is_waited_for(self):
        frame, trader, task, clock = self._wait(_cooking_for(18.0))
        self.assertIsNotNone(frame, task.logs)
        self.assertGreaterEqual(clock["now"], 18.0)
        self.assertEqual("巧克力麵包×10000", trader._last_cooking_result_text)
        self.assertFalse([m for level, m in task.logs if level == "warning"])

    def test_player_batch_of_51_seconds_is_waited_for(self):
        # YES-BD2 #192, the percents as the player's log and frames have them.
        seen = ((0, 0), (10, 21), (21, 41), (31, 61), (47, 96), (49, 100))

        def script(now):
            if now >= 51.0:
                return "水果冰沙×10000", ""
            return "", f"制作中…{max(p for at, p in seen if at <= now)}%"

        frame, trader, task, clock = self._wait(script, COOKING_COMPLETION_TIMEOUT, "水果冰沙")
        self.assertIsNotNone(frame, task.logs)
        self.assertLess(clock["now"], 52.0)  # taken as soon as its bar shows
        self.assertEqual("水果冰沙×10000", trader._last_cooking_result_text)
        self.assertFalse([m for level, m in task.logs if level == "warning"])

    def test_one_server_request_that_hangs_is_waited_for(self):
        # The same log shows the game waiting 10 s for its server.
        def script(now):
            if now >= 60.0:
                return "巧克力麵包×10000", ""
            return "", f"製作中..{int(now) if now < 20 else max(20, int(now) - 25)}%"

        frame, _trader, task, _clock = self._wait(script)
        self.assertIsNotNone(frame, task.logs)

    def test_one_unread_percent_does_not_end_the_wait(self):
        cook = _cooking_for(100.0)

        def script(now):
            bar, centre = cook(now)
            return bar, "" if 44.0 <= now < 51.0 else centre

        frame, _trader, task, _clock = self._wait(script)
        self.assertIsNotNone(frame, task.logs)

    def test_bar_never_shown_after_cooking_ends_soon(self):
        cook = _cooking_for(50.0)
        frame, _trader, _task, clock = self._wait(lambda now: ("", cook(now)[1]))
        self.assertIsNone(frame)
        self.assertLess(clock["now"], 50.0 + 2 * STUCK_SECONDS)

    def test_progress_that_stops_moving_is_still_stuck(self):
        def frozen(now):
            return "", "製作中..40%" if now >= 5.0 else f"製作中..{int(now * 8)}%"

        frame, _trader, task, clock = self._wait(frozen)
        self.assertIsNone(frame)
        self.assertLess(clock["now"], LOADING_MAX_SECONDS + 3 * STUCK_SECONDS)
        warning = " ".join(m for level, m in task.logs if level == "warning")
        self.assertIn("40%", warning)
        self.assertIn("秒没动", warning)

    def test_still_cooking_at_the_cap_gives_up(self):
        frame, _trader, task, clock = self._wait(_cooking_for(2 * COOKING_BATCH_MAX_SECONDS))
        self.assertIsNone(frame)
        self.assertGreaterEqual(clock["now"], COOKING_BATCH_MAX_SECONDS)
        self.assertLess(clock["now"], COOKING_BATCH_MAX_SECONDS + 1.0)
        self.assertTrue(any(level == "warning" for level, _ in task.logs))

    def test_still_screen_without_cooking_text_stops_at_stuck_seconds(self):
        frame, _trader, _task, clock = self._wait(lambda _now: ("", ""))
        self.assertIsNone(frame)
        self.assertLess(clock["now"], STUCK_SECONDS + 1.0)

    def test_warning_names_what_ocr_read_when_nothing_matched(self):
        # Since #582 the warning said 「OCR=-」 for any unmatched read.
        _frame, _trader, task, _clock = self._wait(lambda _now: ("巧克力", ""))
        warning = " ".join(m for level, m in task.logs if level == "warning")
        self.assertIn("OCR=巧克力", warning)


class CookingPictureLooksStillTest(unittest.TestCase):
    def test_new_percentage_alone_is_not_a_moving_scene(self):
        # Real 繁中 frame 「製作中.. 76%」: erase the number (more change than
        # 76% → 77%) and the picture is still by the scene-move rule.
        frame = cv2.imread(str(FIXTURES / COOKING))
        self.assertIsNotNone(frame)
        changed = frame.copy()
        changed[580:620, 960:1035] = frame[640:680, 960:1035]
        timer = StillTimer()
        timer.still_for(frame, 0.0)
        self.assertGreaterEqual(timer.still_for(changed, STUCK_SECONDS), STUCK_SECONDS)


class StopReasonComesLastTest(unittest.TestCase):
    """The 问题摘要 shows the last warning: why it stopped, not a skipped dish."""

    def _run(self, outcomes, ended=""):
        task = _Task()
        task.config = {}
        trader = object.__new__(Trader)
        trader.task = task
        dishes = ("火烤鱼板棒", "水果冰沙", "巧克力面包")
        trader._selected_cooking_recipes = lambda: dishes
        trader._enter_cooking_list = lambda: setattr(trader, "_cooking_opened", True) or True
        trader._leave_cooking_to_q_sp6 = lambda: True
        trader._cook_remaining_batches = lambda _recipe: True
        script = iter(outcomes)

        def cook(_recipe):
            outcome = next(script)
            if outcome is CookingRecipeOutcome.FAILED:
                trader._cooking_wait_ended = ended
            return outcome

        trader._cook_one_recipe = cook
        done = trader.run_cooking()
        return done, [m for level, m in task.logs if level == "warning"]

    def test_the_stopped_dish_and_why_are_the_last_warning(self):
        done, warnings = self._run(
            (CookingRecipeOutcome.ABSENT, CookingRecipeOutcome.FAILED), "制作中61%停了 45 秒没动"
        )
        self.assertFalse(done)
        self.assertIn("停在 水果冰沙：制作中61%停了 45 秒没动", warnings[-1])
        self.assertTrue(any("火烤鱼板棒" in line for line in warnings[:-1]))

    def test_a_skipped_dish_alone_is_no_failure(self):
        done, warnings = self._run((CookingRecipeOutcome.ABSENT,) + (CookingRecipeOutcome.COOKED,) * 2)
        self.assertTrue(done)
        self.assertEqual(1, len(warnings))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerFramesTest(unittest.TestCase):
    """YES-BD2 #192: the player's own frames, read with the real OCR."""

    @classmethod
    def setUpClass(cls):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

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

        task = _Task()
        task.config = {}
        task.vision_threshold_key = "跑图跑商识图阈值"
        task.ocr = ocr
        cls.trader = object.__new__(Trader)
        cls.trader.task = task
        cls.trader.vision = Vision(task)

    def _frame(self, name):
        frame = cv2.imread(str(FIXTURES / name))
        self.assertIsNotNone(frame, name)
        return frame

    def test_still_cooking_at_96_percent(self):
        frame = self._frame("cooking_batch_96_cn_issue192_1080.jpg")
        self.assertIn("96%", self.trader._cooking_progress(frame, "水果冰沙"))
        self.assertEqual("", self.trader._cooking_result_bar(frame, "水果冰沙", "bar"))

    def test_the_finished_batch_is_taken(self):
        frame = self._frame("cooking_batch_done_cn_issue192_1080.jpg")
        self.trader.vision.capture = lambda: frame
        self.assertIs(frame, self.trader._wait_for_cooking_result("水果冰沙", 0.0))
        self.assertIn("10000", self.trader._last_cooking_result_text)


if __name__ == "__main__":
    unittest.main()
