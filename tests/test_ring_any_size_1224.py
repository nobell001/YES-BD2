"""The server-wait ring on a 2K / 4K full screen (YES-BD2 #182).

Player v0.6.5 (2560x1440 full screen, 无限抽抽乐, 2026-12-24 23:11): after 260
redraws the game waited for its server under the 「特别无限抽抽乐」 dialog, its
ring turning in all three pictures.  The tool did not see it, pressed 确认
three times in 5 s and ended the run.  The game draws the ring in fixed
pixels: 120 px above the middle on 1080p, 2K and 4K alike.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import InfiniteGachaTask as task_file
from src.utils import server_wait
from tests.test_infinite_gacha import FakeGame, fake_task

FIXTURES = Path(__file__).parent / "fixtures"
# The report keeps its 2560x1440 pictures 1920 wide.
DIALOGS = [f"server_wait/ring_redraw_dialog_issue182_b{index}_2k_as_1080.jpg" for index in (2, 4, 5)]
FIELD_CROP = "server_wait/ring_field_issue152_2k_as_1080_crop100.png"  # around (960, 450)
FROM_4K = "home_recent/other_territory_cn_1920.jpg"


def _read(name, size=None):
    frame = cv2.imread(str(FIXTURES / name))
    assert frame is not None, name
    return frame if size is None else cv2.resize(frame, size, interpolation=cv2.INTER_CUBIC)


class RingOnBigScreensTest(unittest.TestCase):
    def test_2k_pictures_of_two_players(self):
        for name in DIALOGS:
            with self.subTest(name):
                self.assertTrue(server_wait.ring_shown(_read(name, (2560, 1440))))
        field = np.zeros((1080, 1920, 3), np.uint8)
        field[400:500, 910:1010] = _read(FIELD_CROP)
        self.assertTrue(server_wait.ring_shown(cv2.resize(field, (2560, 1440), interpolation=cv2.INTER_CUBIC)))

    def test_4k_picture(self):
        self.assertTrue(server_wait.ring_shown(_read(FROM_4K, (3840, 2160))))

    def test_2k_ring_turns(self):
        patches = [server_wait.ring_patch(_read(name, (2560, 1440))) for name in DIALOGS]
        self.assertTrue(server_wait.turning(patches))
        self.assertFalse(server_wait.nothing_turned(patches))
        self.assertFalse(server_wait.turning([patches[0]] * 3))

    def test_the_dialog_without_the_ring_is_not_it(self):
        for name in ("infinite_gacha/redraw_dialog_tw_1080.jpg", "infinite_gacha/redraw_dialog_tw_1440.jpg"):
            for size in ((1920, 1080), (2560, 1440), (3840, 2160)):
                with self.subTest(name=name, size=size):
                    self.assertFalse(server_wait.ring_shown(_read(name, size)))


class _Clock:
    now = 1000.0

    def monotonic(self):
        self.now += 0.01
        return self.now

    def sleep(self, seconds=0.0):
        self.now += seconds


class _WaitingGame(FakeGame):
    """确认 is taken at once, but the server answers ``wait`` s later: until
    then the dialog stays, under the ring, and takes no press."""

    def __init__(self, clock, wait, ring=True):
        super().__init__()
        self.clock, self.wait, self.ring = clock, wait, ring
        self.sent = None

    def capture(self):
        if self.sent is not None and self.now == "dialog" and self.clock.now - self.sent >= self.wait:
            self.now = "anim"
        return super().capture()

    def click(self, x, y, after_sleep=0.0):
        if self.now == "dialog" and 1000 <= x <= 1090:
            self.clicks.append((x, y))
            if self.sent is None:
                self.sent = self.clock.now
            return
        super().click(x, y, after_sleep)

    def ring_up(self, quick=False):
        self.clock.sleep(0.5)
        return self.ring and self.sent is not None and self.now == "dialog"


class RedrawWaitsForTheServerTest(unittest.TestCase):
    def run_game(self, wait, ring=True):
        clock = _Clock()
        game = _WaitingGame(clock, wait, ring)
        task = fake_task(game, ("Maria_1",))
        task.sleep = clock.sleep
        task._server_ring_up = game.ring_up
        with mock.patch.object(task_file, "monotonic", clock.monotonic), mock.patch.object(
            task_file.player_call, "call", lambda *_a, **_k: None
        ):
            done = task.run()
        confirms = sum(1000 <= x <= 1090 and 600 < y < 720 for x, y in game.clicks)
        return done, confirms, task.info["状态"], clock.now - 1000.0

    def test_a_slow_answer_is_waited_for_with_one_press(self):
        for wait in (3.0, 12.0, 30.0):
            with self.subTest(wait):
                done, confirms, status, _spent = self.run_game(wait)
                self.assertTrue(done, status)
                self.assertEqual(1, confirms)

    def test_a_ring_that_never_ends_stops_and_says_so(self):
        done, confirms, status, spent = self.run_game(9999.0)
        self.assertFalse(done)
        self.assertEqual(1, confirms)
        self.assertIn(server_wait.GIVE_UP_WORDS, status)
        self.assertLess(spent, 110)

    def test_without_the_ring_it_is_pressed_again_as_before(self):
        done, confirms, status, _spent = self.run_game(9999.0, ring=False)
        self.assertFalse(done)
        self.assertEqual(task_file.PRESSES_MAX, confirms)
        self.assertIn("没有反应", status)


if __name__ == "__main__":
    unittest.main()
