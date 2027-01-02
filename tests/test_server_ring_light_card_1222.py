"""The server-wait ring over a light reward card (YES-BD2 #171).

Player v0.5.69 (桌面分身 1080p, 领取通行证, 2026-12-22 18:36): the game waited
for its server for about 40 s.  It ignored 全部获得 ×2, the back arrow, the
house and H, and went home on Esc.  All six pictures of the report show the
ring's arc at (960, 420), very faint over a white reward picture, so the tool
did not see it, pressed on, and the item failed: the one redo had already been
used by another pass with the same slow answer a minute earlier.
"""

import unittest
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import BaseBD2Task as base_module
from src.tasks import RewardClaimTasks, recovery
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade.models import ScreenState
from src.utils import mouse_guard, server_wait
from src.utils.press_confirm import SERVER_WAIT
from src.utils.press_confirm import press_and_confirm as plain_press

FIXTURES = Path(__file__).parent / "fixtures"
PAGE = "pass/character_pass_server_ring_player_1080_issue171.jpg"
CROPS = [f"server_wait/ring_light_card_issue171_b{index}_1080_crop100.png" for index in range(1, 6)]


def setUpModule():
    # The made-up waits here are taken out of the tool's clock.  Left there,
    # a PC on for less than that (a fresh build machine) has a clock below 0
    # in every later test file.
    unittest.addModuleCleanup(setattr, mouse_guard, "_waited_total", mouse_guard.waited_total())


def _read(name):
    frame = cv2.imread(str(FIXTURES / name))
    assert frame is not None, name
    return frame


def _player_frames():
    """The report's five pictures (2.2 s apart): the ring's place on the page."""
    page = _read(PAGE)
    frames = []
    for name in CROPS:
        frame = page.copy()
        frame[370:470, 910:1010] = _read(name)
        frames.append(frame)
    return frames


def _turning(frames):
    return server_wait.turning([server_wait.ring_patch(frame) for frame in frames])


class TurningTest(unittest.TestCase):
    def test_no_single_picture_tells_it(self):
        for frame in _player_frames():
            self.assertFalse(server_wait.ring_shown(frame))

    def test_players_pictures_turn(self):
        frames = _player_frames()
        self.assertTrue(_turning(frames[:4]))
        self.assertTrue(_turning(frames[1:]))

    def test_any_window_size(self):
        frames = _player_frames()[:4]
        for size in ((1280, 720), (1600, 900), (2560, 1440), (3840, 2160)):
            with self.subTest(size):
                self.assertTrue(_turning([cv2.resize(f, size, interpolation=cv2.INTER_AREA) for f in frames]))

    def test_a_still_page_does_not(self):
        self.assertFalse(_turning([_read(PAGE)] * 4))

    def test_a_moving_scene_does_not(self):
        page = _read(PAGE)
        self.assertFalse(_turning([np.roll(page, 9 * step, axis=1) for step in range(4)]))

    def test_one_spark_on_the_band_does_not(self):
        frames = []
        for step in range(4):
            frame = np.full((1080, 1920, 3), 90, np.uint8)
            cv2.circle(frame, (982, 420), 3 + 2 * (step % 2), (250, 250, 250), -1)
            frames.append(frame)
        self.assertFalse(_turning(frames))

    def test_a_popup_drawn_over_it_does_not(self):
        page = _read(PAGE)
        self.assertFalse(_turning([page, page, np.full_like(page, 30), np.full_like(page, 30)]))

    def test_no_frame(self):
        self.assertIsNone(server_wait.ring_patch(None))
        self.assertFalse(server_wait.turning([None, None]))


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _Task:
    """The base task's own press and ring code over the player's pictures."""

    press_and_confirm = BaseBD2Task.press_and_confirm
    _wait_ring_after_press = BaseBD2Task._wait_ring_after_press
    _server_ring_up = BaseBD2Task._server_ring_up
    _wait_server_ring = BaseBD2Task._wait_server_ring

    def __init__(self, clock, ring_until):
        self.clock, self.ring_until = clock, ring_until
        self.frames, self.look = _player_frames(), count()
        self.lines = []

    def _ring_frame(self):
        up = self.clock.now < self.ring_until
        return self.frames[next(self.look) % 5] if up else self.frames[0]

    def sleep(self, seconds):
        self.clock.sleep(seconds)

    def info_set(self, *_args):
        pass

    def log_info(self, text, **_kwargs):
        self.lines.append(text)

    log_warning = log_info

    def close_known_popup(self, *_args, **_kwargs):
        return False


class PressWhileTheServerIsSlowTest(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        patcher = mock.patch.object(base_module.time, "monotonic", self.clock.monotonic)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _press(self, ring_until, shown_at, **options):
        task, presses = _Task(self.clock, ring_until), []
        done = lambda: self.clock.now >= shown_at  # noqa: E731
        outcome = task.press_and_confirm(
            "通行证",
            lambda: presses.append(self.clock.now),
            done,
            still_before=lambda: not done(),
            clock=self.clock.monotonic,
            **options,
        )
        return task, outcome, presses

    def test_never_answers_one_press_and_it_says_why(self):
        task, outcome, presses = self._press(ring_until=1e9, shown_at=1e9)
        self.assertFalse(outcome)
        self.assertEqual(SERVER_WAIT, outcome.reason)
        self.assertEqual(1, len(presses))
        self.assertLess(self.clock.now - 1000.0, 3.0 + server_wait.WAIT_MAX_SECONDS + 3.0)
        self.assertTrue(any("可能网络卡" in line for line in task.lines))
        self.assertTrue(base_module._ring_stuck_lately(task))
        self.clock.sleep(server_wait.STUCK_RECENT_SECONDS + 1)
        self.assertFalse(base_module._ring_stuck_lately(task))

    def test_answers_late_and_is_not_pressed_again(self):
        _task, outcome, presses = self._press(ring_until=1007.0, shown_at=1007.5)
        self.assertTrue(outcome)
        self.assertEqual(1, len(presses))

    def test_a_press_that_may_spend_waits_too(self):
        _task, outcome, presses = self._press(ring_until=1007.0, shown_at=1007.5, retries=0)
        self.assertTrue(outcome)
        self.assertEqual(1, len(presses))

    def test_no_ring_presses_again_as_before(self):
        _task, outcome, presses = self._press(ring_until=0, shown_at=1e9)
        self.assertEqual("not-confirmed", outcome.reason)
        self.assertEqual(2, len(presses))

    def test_ring_gone_with_nothing_shown_presses_again(self):
        _task, outcome, presses = self._press(ring_until=1005.0, shown_at=1e9)
        self.assertFalse(outcome)
        self.assertEqual(2, len(presses))

    def test_the_next_click_waits_for_the_faint_ring(self):
        task = _Task(self.clock, ring_until=1006.0)
        self.assertFalse(task._wait_server_ring("返回"))
        self.assertEqual(1000.0, self.clock.now)  # nothing said it was slow: no look
        task._ring_stuck_at = 1000.0
        self.assertFalse(task._wait_server_ring("返回"))
        self.assertGreaterEqual(self.clock.now, 1006.0)

    def test_the_shared_helper_alone_is_unchanged(self):
        presses = []
        outcome = plain_press(
            "x", lambda: presses.append(1), lambda: False,
            sleep=self.clock.sleep, log=lambda *_a: None, still_before=lambda: True, clock=self.clock.monotonic,
        )
        self.assertEqual(("not-confirmed", 2), (outcome.reason, len(presses)))


class RedoTest(unittest.TestCase):
    def _run(self, results, stuck):
        task = type("Task", (), {"frozen_retry": True, "failure_retry": None})()
        task.name, task._why = "领取通行证", ""
        task.log_warning = task.log_info = mock.Mock()
        results, stuck, calls = iter(results), iter(stuck), []

        def run(t):
            calls.append(1)
            t._why = f"why{len(calls)}"
            if next(stuck):
                t._ring_stuck_at = base_module.monotonic()
            return next(results)

        with mock.patch("src.tasks.recovery.recover_to_home", return_value=True):
            return base_module._run_watched(task, run, (), {}, watched=True), len(calls), task

    def test_a_slow_server_does_not_use_up_the_redo(self):
        result, calls, _task = self._run([False, False, True], [True, True, False])
        self.assertTrue(result)
        self.assertEqual(3, calls)

    def test_never_more_than_three(self):
        result, calls, task = self._run([False] * 9, [True] * 9)
        self.assertFalse(result)
        self.assertEqual(3, calls)
        self.assertEqual("why3（第一次：why1）", task._why)

    def test_other_failures_still_get_one_redo(self):
        self.assertEqual(2, self._run([False] * 9, [False] * 9)[1])


class WayHomeTest(unittest.TestCase):
    def _recover(self, ring):
        page = np.full((1080, 1920, 3), 60, np.uint8)
        home = np.full((1080, 1920, 3), 200, np.uint8)
        state, pressed = {"frame": page}, []

        class FakeNavigator:
            def __init__(self, _task, _vision):
                self.vision = SimpleNamespace(capture=lambda: state["frame"])

            def _home_confirmation_signals(self, frame):
                return (frame is home, 0, 0.0, "")

            def classify(self, _frame=None):
                return ScreenState.HOME if state["frame"] is home else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def press(what):
            pressed.append(what)
            if what == "Esc" or not ring:
                state["frame"] = home
            return True

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=lambda *a, **k: press("返回"),
            tap_key=lambda key, after_sleep=0.0: press(key),
            tap_escape=lambda after_sleep=0.0: press("Esc"),
            _server_ring_up=lambda: ring,
            _ring_stuck_at=base_module.monotonic(),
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
            return recovery.recover_to_home(task), pressed

    def test_ring_still_up_leaves_by_esc(self):
        self.assertEqual((True, ["Esc"]), self._recover(True))

    def test_ring_gone_presses_back(self):
        self.assertEqual((True, ["返回"]), self._recover(False))


class FifthPassNameTest(unittest.TestCase):
    def test_the_fifth_caption_is_inside_the_list(self):
        # 草药猎人拉德尔角色通行证 at y 775 was cut off, so the player's log and
        # summary called the pass 「y712」.
        _x, y, _w, h = RewardClaimTasks.PASS_LIST_EXTENDED_ROI
        self.assertGreaterEqual(y + h, 795)
        caption = SimpleNamespace(name="草药猎人拉德尔角色通行证", x=327, y=766, width=190, height=20)
        near = RewardClaimTasks.PassRewardTask._pass_caption_near(_read(PAGE), [caption], 712)
        self.assertEqual("草药猎人拉德尔角色通行证", near)


if __name__ == "__main__":
    unittest.main()
