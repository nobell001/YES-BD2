"""跑商「点到亲密度界面两次，等很久才去跑商」 (player via Leo 2026-12-18).

Proven from the 2K 桌面分身 daily log of 2026-12-18 (繁中, dev 5b3a672):
公会联合战 was on, so the 公会 icon's label read 「公會聯合戰」 and OCR joined it
with the next icon's label into one box, 「公会联合战重复战斗」.  Both presses
of the finished 重复战斗 icon (home_cartridge_guard for 跑商/跑图, PVPTask at
the end of 一键日常) went to that box's centre, client (405,196) at 1920×1080:
the gap between the two icons.  All 7 presses that night were followed by the
亲密度 page (its title and its character list read), never the result; 跑商
then took ~40 s back to 主页 (its own return refuses unknown pages) and pressed
again: 「两次」.

The fix presses the word's own place in the box and goes back to 主页 at once
when a press shows no result and 主页 is gone.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import home_cartridge_guard as guard
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.PVPTask import PVPTask
from src.utils import pvp_repeat
from src.utils.chinese import to_simplified
from src.utils.image_utils import reference_roi_frame
from src.utils.ocr_utils import word_centre_x

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

# Leo's 2K 桌面分身 主页 live 2026-12-18 (繁中, 1920x1080, name blurred):
# 公会联合战 D-5 and 「完成 重複戰鬥」.
GUILD_WAR_HOME = Path(__file__).resolve().parent / "fixtures" / "home_repeat" / "home_done_guildwar_tw_2k.jpg"

# The 2K frame: labels at ~17.5 px a character, 「公會聯合戰」 316-404 and
# 「重複戰鬥」 425-495 (icons at x 360 and 460, row 1, labels at y ≈ 196).
ICON_ROI_LEFT, ICON_ROI_TOP = pvp_repeat.HOME_REPEAT_ICON_ROI[:2]
MERGED_LEFT, MERGED_RIGHT = 316, 495
REPEAT_ICON_X = 460
OLD_PRESS_X = 405  # the centre of the joined box, as logged


def _box(name, x, y, width, height=24):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height, confidence=0.9)


def _merged_box(name="公會聯合戰重複戰鬥"):
    """The joined box as OCR gives it on the icon crop (crop coordinates)."""
    return _box(name, MERGED_LEFT - ICON_ROI_LEFT, 184 - ICON_ROI_TOP, MERGED_RIGHT - MERGED_LEFT)


class WordCentreTest(unittest.TestCase):
    def test_word_alone_is_the_box_centre(self):
        box = _box("重复战斗", 100, 0, 80)
        self.assertAlmostEqual(140, word_centre_x(box, ("重复战斗",)))

    def test_word_after_a_neighbour_label(self):
        box = _merged_box("公会联合战重复战斗")
        x = ICON_ROI_LEFT + word_centre_x(box, pvp_repeat.REPEAT_WORDS)
        self.assertAlmostEqual(REPEAT_ICON_X, x, delta=15)
        # The box centre is the gap between the icons (the 12-18 press).
        centre = ICON_ROI_LEFT + box.x + box.width / 2
        self.assertAlmostEqual(OLD_PRESS_X, centre, delta=2)

    def test_missing_word_or_geometry(self):
        self.assertIsNone(word_centre_x(_box("公会联合战", 0, 0, 80), pvp_repeat.REPEAT_WORDS))
        self.assertIsNone(word_centre_x(SimpleNamespace(name="重复战斗"), pvp_repeat.REPEAT_WORDS))

    def test_press_point_reads_the_simplified_text(self):
        box = _merged_box()  # 繁中 as OCR read it on the 2K client
        point = pvp_repeat.icon_press_point(box, "公会联合战重复战斗")
        self.assertIsNotNone(point)
        self.assertAlmostEqual(REPEAT_ICON_X, ICON_ROI_LEFT + point[0], delta=15)
        self.assertAlmostEqual(196, ICON_ROI_TOP + point[1], delta=2)

    def test_simplified_client_word(self):
        # 简中 client: 「完成 自动战斗」 next to 「公会联合战」.
        box = _merged_box("公会联合战自动战斗")
        point = pvp_repeat.icon_press_point(box, box.name)
        self.assertAlmostEqual(REPEAT_ICON_X, ICON_ROI_LEFT + point[0], delta=15)


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class GuildWarFrameTest(unittest.TestCase):
    def test_live_frame_press_point_is_the_repeat_icon(self):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
        frame = cv2.imread(str(GUILD_WAR_HOME))
        self.assertIsNotNone(frame)
        left, top, crop = reference_roi_frame(frame, pvp_repeat.HOME_REPEAT_ICON_ROI, (1920, 1080))
        points = []
        for quad, (text, _score) in engine.ocr(crop)[0] or []:
            xs, ys = [p[0] for p in quad], [p[1] for p in quad]
            box = _box(text, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
            simple = to_simplified(text)
            if pvp_repeat.has_repeat_word(simple):
                points.append(pvp_repeat.icon_press_point(box, simple))
        self.assertTrue(points, "重复战斗 not read")
        x, y = left + points[0][0], top + points[0][1]
        # Live 2026-12-18: (459,196) opened the result; (405,196) the 亲密度 page.
        self.assertAlmostEqual(REPEAT_ICON_X, x, delta=20)
        self.assertGreater(abs(x - OLD_PRESS_X), 30)
        self.assertAlmostEqual(196, y, delta=6)


class _GuardTask:
    """主页 with the finished icon; the press never shows the result."""

    def __init__(self, icon_after_press=False):
        self.clicks = []
        self.logs = []
        self.icon_after_press = icon_after_press

    def capture_frame(self):
        return np.zeros((1080, 1920, 3), dtype=np.uint8)

    def ocr(self, frame=None, name="", log=False, **_kwargs):
        if name == "主页重复战斗图标":
            if self.clicks and not self.icon_after_press:
                return []  # another page now (the 12-18 亲密度 page)
            return [_box("我的小屋", 25, 49, 70), _merged_box(), _box("完成", 330, 25, 40)]
        return []

    def operate_click(self, x, y, after_sleep=0.0):
        self.clicks.append((x * 1920, y * 1080))

    def info_set(self, *_args):
        pass

    def log_info(self, text):
        self.logs.append(text)

    log_warning = log_info
    _ocr_box_center = staticmethod(BaseBD2Task._ocr_box_center)

    def sleep(self, _seconds):
        pass


class GuardPressTest(unittest.TestCase):
    def _run(self, task):
        recovered = []
        with mock.patch.object(guard, "RESULT_SECONDS", 0), mock.patch(
            "src.tasks.recovery.recover_to_home", lambda t, *a, **k: recovered.append(t) or True
        ):
            shown = guard.close_repeat_result(task, "跑商")
        return shown, recovered

    def test_press_lands_on_the_repeat_icon_not_the_gap(self):
        task = _GuardTask()
        self._run(task)
        x, y = task.clicks[0]
        self.assertAlmostEqual(REPEAT_ICON_X, x, delta=15)
        self.assertGreater(abs(x - OLD_PRESS_X), 30)
        self.assertAlmostEqual(196, y, delta=3)

    def test_other_page_after_the_press_goes_home_at_once(self):
        task = _GuardTask(icon_after_press=False)
        shown, recovered = self._run(task)
        self.assertFalse(shown)
        self.assertEqual([task], recovered)
        self.assertTrue(any("先回主页" in line for line in task.logs))

    def test_still_home_after_the_press_presses_nothing_more(self):
        task = _GuardTask(icon_after_press=True)
        shown, recovered = self._run(task)
        self.assertFalse(shown)
        self.assertEqual([], recovered)
        self.assertEqual(1, len(task.clicks))


class PvpPressTest(unittest.TestCase):
    def _task(self):
        task = object.__new__(PVPTask)
        clicks = []
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._ocr_boxes = lambda _frame, name, roi=None, **_k: [
            _box("好友", 125, 49, 35),
            _merged_box(),
        ]
        task.info_set = lambda *_a: None
        task._click_client = lambda x, y, w, h, after_sleep=0.0: clicks.append((x, y))
        return task, clicks

    def test_pvp_press_lands_on_the_repeat_icon(self):
        task, clicks = self._task()
        self.assertTrue(PVPTask._click_repeat_icon(task))
        x, y = clicks[0]
        self.assertAlmostEqual(REPEAT_ICON_X, x, delta=15)
        self.assertGreater(abs(x - OLD_PRESS_X), 30)

    def test_pvp_no_word_no_press(self):
        task, clicks = self._task()
        task._ocr_boxes = lambda *_a, **_k: [_box("公会联合战", 206, 49, 88)]
        self.assertFalse(PVPTask._click_repeat_icon(task))
        self.assertEqual([], clicks)

    def test_pvp_other_page_after_the_press_goes_home(self):
        task = object.__new__(PVPTask)
        task._repeat_now = lambda: None
        task.log_info = lambda *_a: None
        recovered = []
        with mock.patch(
            "src.tasks.recovery.recover_to_home", lambda t, *a, **k: recovered.append(t) or True
        ):
            PVPTask._back_home_after_repeat_press(task)
        self.assertEqual([task], recovered)

    def test_pvp_still_home_stays(self):
        task = object.__new__(PVPTask)
        task._repeat_now = lambda: pvp_repeat.RepeatState(pvp_repeat.DONE)
        with mock.patch(
            "src.tasks.recovery.recover_to_home", lambda *_a, **_k: self.fail("still 主页")
        ):
            PVPTask._back_home_after_repeat_press(task)


if __name__ == "__main__":
    unittest.main()
