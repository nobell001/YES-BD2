"""YES-BD2 #111 (player v0.5.7 2026-12-04, 1920x1080 window, 简中): the 3.5周年
「成长支援30日」 notice dimmed 主页, and the player's name 「生活老师」 read in
the top-left title box.  It was taken for a page title (like 通行证 over the
dimmed 主页), so the notice's blank spot was never tapped and the way home
stopped until the player pressed stop.

主页's nameplate is dimmed with 主页 under a notice; a page title drawn over
the dimmed 主页 stays white.  The name can be in either client's script.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils.home_confirmation import (
    PAGE_TITLE_BRIGHT_MIN,
    page_title_bright,
    page_title_brightness,
    page_title_over_home,
)

FIXTURES = Path(__file__).parent / "fixtures"
NOTICE = FIXTURES / "map_trade/home_return/notice_nameplate_player_report_as_1080.jpg"
PASS = FIXTURES / "pass/character_pass_over_home_player_4k_report_as_1080.jpg"


def _frame(path):
    image = cv2.imread(str(path))
    assert image is not None, path
    return cv2.resize(image, (1920, 1080), interpolation=cv2.INTER_AREA)


def _grey(frame, gain=0.65):
    """The same picture as HDR / a dim filter gives it: no white anywhere."""
    return np.clip(frame.astype(np.float32) * gain, 0, 255).astype(np.uint8)


class NameplateIsNoTitleTest(unittest.TestCase):
    def test_player_frame_name_is_dimmed(self):
        frame = _frame(NOTICE)
        self.assertLess(page_title_brightness(frame), PAGE_TITLE_BRIGHT_MIN)
        self.assertFalse(page_title_bright(frame))

    def test_pass_title_over_home_is_lit(self):
        self.assertTrue(page_title_bright(_frame(PASS)))

    def test_both_scripts_name_is_no_title(self):
        frame = _frame(NOTICE)
        for name in ("生活老师 586K", "生活老師 586K"):
            with self.subTest(name=name):
                self.assertFalse(page_title_over_home(frame, name))

    def test_both_scripts_page_title_is_a_title(self):
        frame = _frame(PASS)
        for title in ("通行证", "通行證"):
            with self.subTest(title=title):
                self.assertTrue(page_title_over_home(frame, title))

    def test_grey_pictures_keep_the_answer(self):
        self.assertFalse(page_title_bright(_grey(_frame(NOTICE))))
        self.assertTrue(page_title_bright(_grey(_frame(PASS))))

    def test_no_text_is_no_title(self):
        self.assertFalse(page_title_over_home(_frame(PASS), ""))


class NoticeIsTappedTest(unittest.TestCase):
    """The shared way home (every task): the dimmed name no longer stops
    the notice's blank spot from being tapped."""

    def _task(self, frame, read):
        clicks, logs = [], []
        task = SimpleNamespace(
            config={},
            capture_frame=lambda: frame,
            info_set=lambda *a, **k: None,
            log_info=lambda text, **k: logs.append(text),
            sleep=lambda *_a: None,
            operate_click=lambda *a, **k: clicks.append(a),
            _sleep_after_recognition=lambda: None,
            _page_title_vision=SimpleNamespace(ocr_text=lambda *a, **k: read),
        )
        task._page_title_over_home = lambda: BaseBD2Task._page_title_over_home(task)
        return task, clicks, logs

    def _call(self, task):
        return BaseBD2Task.clear_temporary_home_announcement_if_needed(
            task,
            # The player's frame: 2 of 2 left labels, p95 56, 抽抽乐 read.
            left_hits=2,
            required_left_hits=2,
            brightness=56.0,
            brightness_threshold=185.0,
            gacha_ocr_text="抽抽乐",
            context="箱庭返回主页",
        )

    def test_notice_with_a_chinese_name_is_tapped(self):
        for name in ("生活老师 586K", "生活老師 586K"):
            with self.subTest(name=name):
                task, clicks, logs = self._task(_frame(NOTICE), name)
                self.assertTrue(self._call(task))
                self.assertEqual(1, len(clicks))
                self.assertTrue(any("玩家名字" in line for line in logs), logs)

    def test_pass_page_is_still_not_tapped(self):
        task, clicks, logs = self._task(_frame(PASS), "通行证")
        self.assertFalse(self._call(task))
        self.assertEqual([], clicks)
        self.assertTrue(any("通行证" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
