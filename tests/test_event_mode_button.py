"""活动每日战斗: the hub's mode button is found when OCR cuts it in two.

A player's 2560x1440 fullscreen run (v0.1.21, 2026-10-11) stopped with
「挑战战斗失败：活动页里没找到「挑战战斗」」 right after the hub check, which reads
the row's boxes as one text, had seen both modes.  The button lookup wanted the
whole word in one box and looked at one frame only.
"""

import unittest
from unittest import mock
from types import SimpleNamespace

from src.tasks import EventBattleTask as event_module
from src.tasks.EventBattleTask import HUB_KEYWORDS, EventBattleTask
from src.utils.game_text import to_tool_text
from src.utils.ocr_utils import keyword_match_count


def box(name, x, y=950, width=None, height=30):
    return SimpleNamespace(name=name, x=x, y=y, width=width or 30 * len(name), height=height)


# The hub row with 挑战战斗 cut in two by OCR; 普通战斗 read whole.
CUT_ROW = [box("普通战斗", 500), box("挑战", 1100), box("战斗", 1164)]


def make_task(frames):
    task = object.__new__(EventBattleTask)
    task.config = {}
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda *args, **kwargs: None
    task.sleep = lambda *_args: None
    task._sleep_after_recognition = lambda: None
    task._enter_hub = lambda: "ok"
    frames = list(frames)
    task.reads = 0

    def capture():
        task.reads += 1
        return frames.pop(0) if len(frames) > 1 else frames[0]

    task.capture_frame = capture
    task._roi_boxes = lambda frame, roi, name: frame
    task.clicks = []
    task._click_box = lambda button, after_sleep=0: task.clicks.append(button)
    task._wait_for_stage_page = lambda mode, timeout=0, quiet=False: bool(task.clicks)
    task._wait_for_hub = lambda timeout=0: True
    # The swords and the usual spot have their own tests (test_event_hub_swords).
    task._usual_mode_button = lambda frame, mode: None
    return task


class ModeButtonTest(unittest.TestCase):
    def test_a_button_cut_in_two_is_still_pressed_in_its_middle(self):
        # The player's case as far as the code shows it: the hub passed, the
        # one-box lookup failed.
        self.assertEqual(
            2, keyword_match_count(EventBattleTask._boxes_text(CUT_ROW), HUB_KEYWORDS)
        )
        task = make_task([CUT_ROW])
        self.assertEqual("ok", task._open_mode("挑战战斗"))
        (pressed,) = task.clicks
        self.assertEqual("挑战战斗", pressed.name)
        self.assertEqual((1100, 1224), (pressed.x, pressed.x + pressed.width))

    def test_a_whole_button_is_pressed_as_before(self):
        task = make_task([CUT_ROW])
        self.assertEqual("ok", task._open_mode("普通战斗"))
        self.assertEqual("普通战斗", task.clicks[0].name)

    def test_a_frame_without_the_button_is_looked_at_again(self):
        task = make_task([[box("普通战斗", 500)], [box("普通战斗", 500), box("挑战战斗", 1100)]])
        self.assertEqual("ok", task._open_mode("挑战战斗"))
        self.assertEqual(2, task.reads)

    def test_still_missing_says_what_was_read(self):
        task = make_task([[box("普通战斗", 500)]])
        self.assertEqual("failed", task._open_mode("挑战战斗"))
        self.assertEqual([], task.clicks)
        self.assertIn("活动页里没找到「挑战战斗」", task._why)
        self.assertIn("普通战斗", task._why)

    def test_pieces_far_apart_or_on_other_lines_are_not_joined(self):
        far = [box("挑战", 600), box("战斗", 1100)]
        self.assertIsNone(EventBattleTask._joined_box(far, "挑战战斗"))
        other_line = [box("挑战", 1100, y=920), box("战斗", 1164, y=990)]
        self.assertIsNone(EventBattleTask._joined_box(other_line, "挑战战斗"))

    def test_the_word_must_run_across_the_pieces(self):
        # A box that already reads the word whole is not joined to its neighbour.
        row = [box("挑战战斗", 1100), box("解锁", 1224)]
        self.assertIsNone(EventBattleTask._joined_box(row, "挑战战斗"))
        three = [box("挑", 1100), box("战战", 1134), box("斗", 1198)]
        self.assertEqual("挑战战斗", EventBattleTask._joined_box(three, "挑战战斗").name)


if __name__ == "__main__":
    unittest.main()


class DroppedPressTest(unittest.TestCase):
    """Leo's 2K clone run 2026-12-04 11:48:55: the first 「普通战斗」 press was
    not taken, the hub stayed, and the run waited ~9 s (6 s for the stage
    page + 2 s hub check) before pressing again.  The hub still there on a
    few looks right after the press now means: press again at once."""

    def _task(self, row, opens_on_click):
        task = make_task([row])
        task.long_waits = []
        task.hub_looks = 0

        def stage(mode, timeout=0, quiet=False):
            if timeout > 0:
                task.long_waits.append((len(task.clicks), timeout))
            return len(task.clicks) >= opens_on_click

        def hub(timeout=0):
            task.hub_looks += 1
            return len(task.clicks) < opens_on_click

        task._wait_for_stage_page = stage
        task._wait_for_hub = hub
        return task

    def test_an_untouched_hub_is_pressed_again_without_the_long_wait(self):
        # 繁中 OCR text reaches the task through to_tool_text (claim_page._roi_boxes).
        tw_row = [box(to_tool_text("一般戰鬥", True), 500), box(to_tool_text("挑戰戰鬥", True), 1100)]
        for row in (CUT_ROW, tw_row):  # 简中, 繁中
            with self.subTest(row=row[0].name):
                task = self._task(row, opens_on_click=2)
                self.assertEqual("ok", task._open_mode("普通战斗"))
                self.assertEqual(2, len(task.clicks))
                self.assertEqual([], task.long_waits)
                self.assertEqual(event_module.DROPPED_PRESS_HUB_LOOKS, task.hub_looks)

    def test_a_taken_press_waits_through_the_loading_screen_as_before(self):
        task = make_task([CUT_ROW])
        task.long_waits = []
        task._wait_for_hub = lambda timeout=0: False  # dark loading screen

        def stage(mode, timeout=0, quiet=False):
            if timeout > 0:
                task.long_waits.append(timeout)
                return True
            return False

        task._wait_for_stage_page = stage
        self.assertEqual("ok", task._open_mode("普通战斗"))
        self.assertEqual(1, len(task.clicks))
        self.assertEqual([event_module.HUB_RETRY_SECONDS], task.long_waits)

    def test_a_press_that_never_opens_still_stops_after_the_tries(self):
        task = self._task(CUT_ROW, opens_on_click=99)
        self.assertEqual("failed", task._open_mode("普通战斗"))
        self.assertEqual(event_module.MODE_CLICK_ATTEMPTS, len(task.clicks))
        self.assertIn("都没进关卡页", task._why)


class NewHubSettleTest(unittest.TestCase):
    """2K clone 2026-12-04: every first press ~0.6 s after the hub showed was
    not taken.  The first press now waits until HUB_FIRST_PRESS_SETTLE_SECONDS
    after the hub was seen from the banner; later presses do not wait."""

    def _task(self, since_ago):
        task = make_task([CUT_ROW])
        task.slept = []
        task.sleep = lambda seconds=0, *_a: task.slept.append(seconds)
        task.now = 100.0
        task._enter_hub = lambda: setattr(task, "_hub_since", task.now - since_ago) or "ok"
        return task

    def test_the_first_press_waits_out_the_rest_of_the_settle_time(self):
        task = self._task(since_ago=0.5)
        with mock.patch.object(event_module, "monotonic", lambda: task.now):
            self.assertEqual("ok", task._open_mode("普通战斗"))
        self.assertIn(event_module.HUB_FIRST_PRESS_SETTLE_SECONDS - 0.5, task.slept)

    def test_a_hub_seen_long_ago_is_pressed_at_once(self):
        task = self._task(since_ago=10.0)
        with mock.patch.object(event_module, "monotonic", lambda: task.now):
            self.assertEqual("ok", task._open_mode("普通战斗"))
        self.assertEqual([], [s for s in task.slept if s > 1.0])

    def test_a_hub_reached_by_backing_out_does_not_wait(self):
        task = make_task([CUT_ROW])
        task.slept = []
        task.sleep = lambda seconds=0, *_a: task.slept.append(seconds)
        self.assertEqual("ok", task._open_mode("挑战战斗"))
        self.assertEqual([], [s for s in task.slept if s > 1.0])
