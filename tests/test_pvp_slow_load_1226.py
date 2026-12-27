"""YES-BD2 #189 (v0.6.7 and v0.6.9 简中, 桌面分身, a slow PC): 镜中之战 「未能开始战斗」.

The character stood on the stage and the game was loading the pre-battle page:
a black 「BROWN DUST II」 screen for 24-70 s.  The keyboard walk took it for
"the stage is out of the picture", stepped back twice and gave up after 6 s
(5 of 6 walks in two days).  Another try gave up on the way in: the ring
「MIRROR WARS 镜中之战」 was at 50% and climbing when the 45 s ended.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import PVPTask as pvp_module
from src.tasks.PVPTask import PVPTask
from src.utils import wait_limits
from src.utils.frozen_screen import FrozenScreen, FrozenWatch
from src.utils.wait_limits import LOADING_MAX_SECONDS, STUCK_SECONDS, is_loading_dark, load_wait

FIXTURES = Path(__file__).parent / "fixtures" / "pvp"
STILL = np.full((108, 192, 3), 120, np.uint8)


def picture(name):
    image = cv2.imread(str(FIXTURES / name))
    assert image is not None, name
    return image


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class WalkOntoStageWhileLoadingTest(unittest.TestCase):
    """The real walk and page wait; only the picture, the OCR, the keys and
    the clock are made up."""

    def setUp(self):
        self.hub = picture("hub_dispatch_crowd_leo_1080.jpg")
        self.loading = picture("stage_loading_issue189_1080.jpg")
        self.battle = np.full_like(self.hub, 180)

    def task(self, load_seconds, *, after=None, watched=True):
        clock = Clock()
        task = object.__new__(PVPTask)
        task.config, task.info = {}, {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.logs, task.moves = [], []
        task.log_info = lambda message, *_a, **_k: task.logs.append(message)
        task.sleep = clock.sleep
        task._frozen_watch = FrozenWatch()
        task.stepped_at = None
        after = self.battle if after is None else after

        def capture_frame(*_a):
            clock.now += 0.05
            if task.stepped_at is None:
                frame = self.hub
            elif clock.now - task.stepped_at < load_seconds:
                frame = self.loading
            else:
                frame = after
            if watched:
                task._frozen_watch.look(frame, clock.now)
            return frame

        def hold_keys(steps, after_sleep=0.0):
            task.moves.append("".join(step.key for step in steps))
            task.stepped_at = task.stepped_at or clock.now
            task._frozen_watch.pressed()
            clock.now += after_sleep
            return True

        task.capture_frame = capture_frame
        task.hold_keys = hold_keys
        task.hold_key = lambda key, _seconds, after_sleep=0.0: hold_keys(
            [mock.Mock(key=key)], after_sleep
        )
        task._ocr_text = lambda frame, **_k: "自动战斗" if frame is self.battle else ""
        task._recover_stage_position = lambda: False
        task.clock = clock
        patcher = mock.patch.object(pvp_module, "monotonic", clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        return task

    def test_the_players_loading_screen_is_known(self):
        self.assertTrue(is_loading_dark(self.loading))
        self.assertFalse(is_loading_dark(self.hub))

    def test_a_slow_load_is_waited_for_and_not_walked_away_from(self):
        for seconds in (5, 27, 40, 70, 85):  # 5-70 s measured on the player's PC
            with self.subTest(seconds=seconds):
                task = self.task(seconds)
                self.assertTrue(task._walk_onto_stage())
                self.assertEqual(1, len(task.moves), task.moves)
                self.assertFalse(any("往回走" in line for line in task.logs), task.logs)

    def test_a_load_that_never_ends_stops_and_says_so(self):
        task = self.task(10_000)
        with self.assertRaisesRegex(FrozenScreen, "黑色加载画面 90 秒"):
            task._walk_onto_stage()
        self.assertEqual(1, len(task.moves))
        self.assertLess(task.clock.now - task.stepped_at, 2 * LOADING_MAX_SECONDS + 5)

    def test_back_in_the_hall_after_a_load_the_walk_goes_on(self):
        # The same still picture of the hall is shown for ever here.
        task = self.task(20, after=self.hub, watched=False)
        task._walk_onto_stage()
        self.assertGreater(len(task.moves), 1)

    def test_click_to_move_waits_for_the_load_too(self):
        task = self.task(70)
        task.stepped_at = task.clock.now  # the click brought the character on
        found, _text = task._wait_for_ocr_patterns([r"自动战斗"], timeout=STUCK_SECONDS, name="PVP 自动战斗")
        self.assertTrue(found)

    def test_without_a_loading_screen_a_wait_is_as_long_as_before(self):
        task = self.task(0, after=self.hub)
        start = task.clock.now
        found, _text = task._wait_for_ocr_patterns([r"自动战斗"], timeout=0.6, name="PVP 战前画面")
        self.assertFalse(found)
        self.assertLess(task.clock.now - start, 1.5)


class PercentStillMovingTest(unittest.TestCase):
    """The ring's percent decides whether the 45 s get another round."""

    def setUp(self):
        wait_limits.set_popup_closer(None)
        self.addCleanup(wait_limits.set_loading_reader, None)

    def ends_at(self, percent_at, *, dark=lambda _t: False):
        """When the wait gives up, ``percent_at(t)`` being what the ring shows."""
        shown = {}
        wait_limits.set_loading_reader(lambda _frame: shown["sign"])
        wait = load_wait(0.0, STUCK_SECONDS)
        for t in range(1000):
            shown["sign"] = percent_at(t)
            if wait.over(STILL, float(t), loading=dark(t)):
                return t
        self.fail("never ends")

    def test_the_players_hall_that_came_after_96_s(self):
        # 0% for 26 s, then 42 .. 50% at 45 s; the hall came at 96 s.
        self.assertGreater(self.ends_at(lambda t: "0%" if t < 26 else "50%" if t < 80 else "94%"), 96)

    def test_a_percent_that_stands_still_ends_after_45_s(self):
        for sign in ("0%", "94%", "加载"):
            with self.subTest(sign=sign):
                self.assertEqual(LOADING_MAX_SECONDS, self.ends_at(lambda _t: sign))

    def test_the_black_screen_after_the_ring_gets_its_round(self):
        end = self.ends_at(lambda t: "50%" if t < 40 else "", dark=lambda t: t >= 40)
        self.assertEqual(2 * LOADING_MAX_SECONDS, end)

    def test_a_black_screen_alone_still_ends_after_45_s(self):
        self.assertEqual(LOADING_MAX_SECONDS, self.ends_at(lambda _t: "", dark=lambda _t: True))

    def test_it_ends_even_when_the_percent_never_stops_moving(self):
        self.assertEqual(3 * LOADING_MAX_SECONDS, self.ends_at(lambda t: f"{t % 100}%"))


if __name__ == "__main__":
    unittest.main()
