"""Live 4K clone 2026-12-06 09:05: the auto-login met a card's loading screen,
then the field (箱庭).  It pressed the notice clear spot and only every fifth
round looked whether the game was already in, so the field was up from the
seventh press and the spot was pressed three more times there before the
tenth round went home.  Now the field showing goes home on any round.
"""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.trigger.AutoLoginTask import AutoLoginTask

FIXTURES = Path(__file__).parent / "fixtures"
# Pages where the field cues may show: the field itself, and a menu opened
# over it (still in the game: in_game_page says so too).
# 魂之盘's lobby has the field's P and H keys, and H goes home from it too.
FIELD_PAGES = {"field", "field_nav_menu", "soul_wager_lobby", "arena_lobby"}
NEVER = {"title", "title_starting", "loading", "home", "home_notice", "home_notice_dimmed", "no_picture"}


def _task(frame):
    return SimpleNamespace(
        config={},
        vision_threshold_key="跑图跑商识图阈值",
        info_set=lambda *_a, **_k: None,
        log_info=lambda *_a, **_k: None,
        log_warning=lambda *_a, **_k: None,
        sleep=lambda *_a: None,
        ocr=lambda **_k: [],
        capture_frame=lambda: frame,
    )


class FieldShownTest(unittest.TestCase):
    def test_field_pictures_and_only_them(self):
        pages = json.loads((FIXTURES / "pages.json").read_text(encoding="utf-8"))["pages"]
        seen = set()
        for path, page in sorted(pages.items()):
            frame = cv2.imread(str(FIXTURES / path))
            if frame is None:
                continue
            height, width = frame.shape[:2]
            if abs(width / height - 16 / 9) > 0.02:
                continue
            seen.add(page)
            shown = recovery.field_shown(_task(frame))
            with self.subTest(picture=path, page=page):
                # merchant_field: standing by 洛兹 in 梦幻广场, a field like any other.
                if page in ("field", "merchant_field"):
                    self.assertTrue(shown)
                elif page not in FIELD_PAGES:
                    self.assertFalse(shown)
        self.assertIn("field", seen)
        self.assertTrue(NEVER <= seen, NEVER - seen)

    def test_no_picture_or_a_dark_one_is_not_the_field(self):
        self.assertFalse(recovery.field_shown(_task(None)))
        self.assertFalse(recovery.field_shown(_task(np.zeros((1080, 1920, 3), np.uint8))))


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class LoginGoesHomeFromTheFieldTest(unittest.TestCase):
    def _task(self, field_from_round):
        task = object.__new__(AutoLoginTask)
        task.config = {"公告清理点击 X 百分比": 8.8, "公告清理点击 Y 百分比": 56.9}
        task.info_set = lambda *_a, **_k: None
        task.log_info = lambda *_a, **_k: None
        task.sleep = lambda *_a, **_k: None
        task._sleep_after_recognition = lambda: None
        task._last_clear_click_at = 0.0
        task._login_clicked_at = 1.0
        task._home_bright_since = None
        task.capture_frame = lambda: np.zeros((720, 1280, 3), np.uint8)
        task.ocr = lambda *_a, **_k: []
        task.events = []
        task.rounds = 0
        task.operate_click = lambda x, y, **_k: task.events.append("clear spot")
        task.tap_escape = lambda **_k: task.events.append("esc") or True
        task._field_shown = lambda: task.rounds >= field_from_round
        # Like in_game_page: in the game only once the field is up (the
        # loading screen before it is not).
        task._finish_by_recovery = lambda: task._field_shown() and (
            task.events.append("home") or True
        )
        return task

    def _rounds(self, task, count):
        clock = _Clock()
        with mock.patch("src.tasks.trigger.AutoLoginTask.monotonic", clock), mock.patch(
            "src.tasks.BaseBD2Task.time.monotonic", clock
        ):
            for _ in range(count):
                clock.now += 1.5
                task.rounds += 1
                task._clear_home_popup(1.0)
                if "home" in task.events:
                    break
        return task.events

    def test_field_on_the_seventh_round_goes_home_there(self):
        # The live run: loading screen for six presses, the field from the 7th.
        events = self._rounds(self._task(field_from_round=7), 10)
        self.assertEqual(["clear spot"] * 6 + ["home"], events)

    def test_field_on_the_second_round_goes_home_there(self):
        events = self._rounds(self._task(field_from_round=2), 10)
        self.assertEqual(["clear spot", "home"], events)

    def test_without_the_field_the_fifth_round_still_tries_home(self):
        task = self._task(field_from_round=99)
        task._finish_by_recovery = lambda: task.events.append("tried") or False
        events = self._rounds(task, 5)
        self.assertEqual(["clear spot"] * 4 + ["tried", "clear spot"], events)


if __name__ == "__main__":
    unittest.main()
