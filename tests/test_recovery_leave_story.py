"""恢复主页 on a story that is playing (2K clone 繁中 2026-12-09).

亲密度 failed while its new story played: the way home pressed back, the
house, H and Esc for two minutes and the screen never changed (a story only
takes F2 or its skip button, then 确认; Esc on the 「跳过对话」 box cancels).
Frames: the 2K clone's story and skip box (tests/fixtures/affinity, 繁中) and
the 4K main story (tests/fixtures/main_story, 简中).
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.map_trade.models import ScreenState

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def image(path: str) -> np.ndarray:
    return cv2.imread(str(FIXTURES / path))


def pasted(path: str, at: tuple[int, int]) -> np.ndarray:
    frame = np.zeros((1080, 1920, 3), np.uint8)
    part = image(path)
    x, y = at
    frame[y : y + part.shape[0], x : x + part.shape[1]] = part
    return frame


CLIENTS = {
    "繁中": {
        "story": lambda: image("affinity/story_playing_tw_1080p.jpg"),
        "box": lambda: image("affinity/story_skip_dialog_tw_1080p.jpg"),
        "after": lambda: image("affinity/story_popup_badge_tw_1080p.jpg"),
    },
    "简中": {
        "story": lambda: image("main_story/full/story_bright_pale_cn.jpg"),
        "box": lambda: pasted("main_story/skip_dialog_tall_046.jpg", (700, 560)),
        "after": lambda: np.full((1080, 1920, 3), 90, np.uint8),
    },
}


class RecoveryLeavesTheStoryTest(unittest.TestCase):
    def recover(self, client="繁中", f2_works=True, enter_works=True, start="story"):
        frames = {name: make() for name, make in CLIENTS[client].items()}
        home = np.full((1080, 1920, 3), 200, np.uint8)
        state = {"frame": frames[start]}
        pressed = []

        class FakeNavigator:
            def __init__(self, task, _vision):
                self.vision = SimpleNamespace(capture=lambda: state["frame"], ocr_boxes=lambda *_a, **_k: [])

            def _home_confirmation_signals(self, frame):
                return (frame is home, 0, 0.0, "")

            def classify(self, _frame=None):
                return ScreenState.HOME if state["frame"] is home else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, clicks_so_far=0):
                return False

        def now():
            return next(name for name, frame in list(frames.items()) + [("home", home)] if frame is state["frame"])

        def operate_click(x, y, **_k):
            point = (round(x * 1920), round(y * 1080))
            pressed.append(("click", point))
            if now() == "story" and abs(point[0] - 1640) < 20 and point[1] < 120:
                state["frame"] = frames["box"]
            elif now() == "box" and abs(point[0] - 1045) < 20:
                state["frame"] = frames["after"]
            elif now() == "after" and point == (150, 50):
                state["frame"] = home  # the back arrow, once the story is gone

        def tap_key(key, after_sleep=0.0):
            pressed.append(("key", key))
            if key == "F2" and f2_works and now() == "story":
                state["frame"] = frames["box"]
            return True

        def send_key(code, _seconds):
            pressed.append(("key", "Enter" if code == 0x0D else code))
            if code == 0x0D and enter_works and now() == "box":
                state["frame"] = frames["after"]
            return True

        def escape(after_sleep=0.0):
            pressed.append("esc")
            if now() == "box":
                state["frame"] = frames["story"]  # Esc on the box only cancels it
            return True

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=operate_click,
            tap_key=tap_key,
            _send_game_key=send_key,
            tap_escape=escape,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=lambda *a, **k: [])),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "_press_top_right_home", lambda *a, **k: None),
            mock.patch.object(recovery, "channel_button_at_back", lambda *_a: False),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
        ):
            reached = recovery.recover_to_home(task)
        return reached, pressed

    def test_f2_then_enter_both_clients(self):
        for client in CLIENTS:
            with self.subTest(client):
                reached, pressed = self.recover(client)
                self.assertTrue(reached)
                self.assertEqual(pressed[:2], [("key", "F2"), ("key", "Enter")])
                self.assertNotIn("esc", pressed)

    def test_skip_button_and_confirm_when_keys_do_nothing(self):
        for client in CLIENTS:
            with self.subTest(client):
                reached, pressed = self.recover(client, f2_works=False, enter_works=False)
                self.assertTrue(reached)
                clicks = [p[1] for p in pressed if p[0] == "click"]
                self.assertLess(abs(clicks[0][0] - 1640), 20)  # the skip button
                self.assertLess(abs(clicks[1][0] - 1045), 20)  # the box's 确认
                self.assertNotIn("esc", pressed)

    def test_box_already_open_gets_enter_not_esc(self):
        reached, pressed = self.recover(start="box")
        self.assertTrue(reached)
        self.assertEqual(pressed[0], ("key", "Enter"))
        self.assertNotIn("esc", pressed)

    def test_story_never_leaves_falls_back_to_the_old_ways(self):
        with mock.patch.object(recovery.story_skip.story_screen, "read_pictures") as read:
            read.return_value = recovery.story_skip.story_screen.Reading(recovery.story_skip.story_screen.Kind.SKIP, None, "test")
            reached, pressed = self.recover()
        self.assertFalse(reached)
        self.assertEqual(sum(1 for p in pressed if p == ("key", "F2")), recovery.STORY_SKIP_ROUNDS)
        self.assertIn("esc", pressed)  # back, H and Esc still get their turn after

    def test_no_story_no_f2(self):
        reached, pressed = self.recover(start="after")
        self.assertTrue(reached)
        self.assertNotIn(("key", "F2"), pressed)
        self.assertNotIn(("key", "Enter"), pressed)


if __name__ == "__main__":
    unittest.main()
