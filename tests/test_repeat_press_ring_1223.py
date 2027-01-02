"""Pressing the same spot again while the game waits for its server (YES-BD2 #175).

Player v0.5.66 (简中 1920x1080, 领取免费钻石, 2026-12-23 12:51): 付费商店 opened on
a light banner and the game waited for its server for about 17 s, twice.  The
ring was there on all four pictures, too faint to be seen in one; 「礼包」 was
pressed three times and the back arrow once into it, and the item failed with
「切不到「礼包」分区」.
"""

import unittest
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import BaseBD2Task as base_module
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.claim_page import ClaimPageMixin
from src.tasks.FishingTask import FishingTask
from src.tasks.FreeDiamondTask import SECTION_CLICK_ATTEMPTS, FreeDiamondTask
from src.utils import mouse_guard, server_wait

FIXTURES = Path(__file__).parent / "fixtures" / "server_wait"


def setUpModule():
    # The made-up waits here are taken out of the tool's clock.  Left there,
    # a PC on for less than that (a fresh build machine) has a clock below 0
    # in every later test file.
    unittest.addModuleCleanup(setattr, mouse_guard, "_waited_total", mouse_guard.waited_total())


def _player_frames():
    frames = []
    for index in range(1, 5):
        crop = cv2.imread(str(FIXTURES / f"ring_light_banner_issue175_b{index}_1080_crop100.png"))
        assert crop is not None, index
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[370:470, 910:1010] = crop
        frames.append(frame)
    return frames


class PlayerPicturesTest(unittest.TestCase):
    def test_not_seen_in_one_but_seen_turning(self):
        frames = _player_frames()
        self.assertFalse(any(server_wait.ring_shown(frame) for frame in frames))
        self.assertTrue(server_wait.turning([server_wait.ring_patch(frame) for frame in frames]))


class SameSpotTest(unittest.TestCase):
    def test_shares_and_pixels(self):
        self.assertTrue(server_wait.same_spot((0.0911, 0.2287), (0.0915, 0.2290)))
        self.assertFalse(server_wait.same_spot((0.0911, 0.2287), (0.0911, 0.3200)))
        self.assertTrue(server_wait.same_spot((175.0, 247.0), (180.0, 243.0)))
        self.assertFalse(server_wait.same_spot((175.0, 247.0), (175.0, 347.0)))


class _Shop:
    """付费商店: takes no press before ``ring_until``."""

    operate_click = BaseBD2Task.operate_click
    _pressed_here_before = BaseBD2Task._pressed_here_before
    _wait_server_ring = BaseBD2Task._wait_server_ring
    _server_ring_up = BaseBD2Task._server_ring_up
    _open_pack_section = FreeDiamondTask._open_pack_section
    _claim_fail = ClaimPageMixin._claim_fail
    _note_why = ClaimPageMixin._note_why
    _leave_to_home = ClaimPageMixin._leave_to_home
    _escape_while_ring_stuck = ClaimPageMixin._escape_while_ring_stuck
    name = "领取免费钻石"
    width, height = 1920, 1080
    executor = SimpleNamespace(interaction=None)

    def __init__(self, ring_until):
        self.now, self.ring_until = 1000.0, ring_until
        self.frames, self.look = _player_frames(), count()
        self.section, self.presses, self.lines, self.looks = "特别礼包", [], [], 0
        self.home, self.escapes = False, 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def _ring_frame(self):
        self.looks += 1
        return self.frames[next(self.look) % 4] if self.now < self.ring_until else self.frames[0]

    def _click_reference(self, x, y, after_sleep=0):
        self.operate_click(x / 1920, y / 1080, after_sleep=after_sleep)

    def click(self, x, y, **_options):
        self.presses.append(self.now)
        if self.now >= self.ring_until:
            self.section = "礼包"

    def operate(self, press, **_options):
        return press()

    def _check_action_interval(self, *_args):
        return True

    def _click_log_message(self, *_args):
        return ""

    def tap_escape(self, after_sleep=0):
        self.escapes += 1
        self.home = True
        self.sleep(after_sleep)
        return True

    def _wait_for_home_confirmation(self, _label, timeout):
        if self.home or (self.presses and self.presses[-1] >= self.ring_until):
            return True
        self.sleep(timeout)
        return False

    def capture_frame(self):
        return None

    def _title_visible(self, *_args):
        return True

    def _page_title_text(self, *_args):
        return self.section

    def _in_pack_section(self):
        return self.section == "礼包"

    def info_set(self, *_args):
        pass

    def log_info(self, text, **_options):
        self.lines.append(text)

    log_warning = log_info


class RepeatPressTest(unittest.TestCase):
    def _shop(self, ring_until):
        shop = _Shop(ring_until)
        patcher = mock.patch.object(base_module.time, "monotonic", shop.monotonic)
        patcher.start()
        self.addCleanup(patcher.stop)
        return shop

    def test_the_players_shop_opens_the_section(self):
        for seconds in (3, 8, 14, 17, 20):
            with self.subTest(seconds):
                shop = self._shop(1000.0 + seconds)
                self.assertTrue(shop._open_pack_section())
                self.assertLessEqual(len(shop.presses), SECTION_CLICK_ATTEMPTS)

    def test_a_server_that_never_answers_is_what_the_player_reads(self):
        shop = self._shop(1e9)
        self.assertFalse(shop._open_pack_section())
        self.assertLess(shop.now - 1000.0, server_wait.WAIT_MAX_SECONDS + 25.0)
        shop._note_why("付费商店里切不到「礼包」分区")
        shop._claim_fail("领取免费钻石")
        self.assertIn("失败：游戏一直在转圈等服务器（可能网络卡）", shop.lines[-1])
        self.assertIn("切不到「礼包」分区", shop.lines[-1])

    def test_a_ring_that_never_ends_is_left_by_esc(self):
        shop = self._shop(1e9)
        shop._open_pack_section()
        presses, before = len(shop.presses), shop.now
        self.assertTrue(shop._leave_to_home("付费商店", ("礼包",)))
        self.assertEqual((1, presses), (shop.escapes, len(shop.presses)))
        self.assertLess(shop.now - before, 3.0)

    def test_a_ring_that_went_is_left_by_the_back_arrow(self):
        shop = self._shop(1035.0)
        shop._ring_stuck_at = 1030.0
        shop.now = 1036.0
        self.assertTrue(shop._leave_to_home("付费商店", ("礼包",)))
        self.assertEqual((0, 1), (shop.escapes, len(shop.presses)))

    def test_the_redo_line_says_it_too(self):
        shop = self._shop(1e9)
        shop._open_pack_section()
        shop._note_why("付费商店里切不到「礼包」分区")
        shop._claim_fail("领取免费钻石")
        self.assertIn("转圈等服务器", shop._why)

    def test_a_timed_fishing_hit_is_never_held_up(self):
        shop = self._shop(1e9)
        shop._send_game_key = lambda *_args, **_options: False  # Space refused: the click fallback
        for _ in range(3):
            FishingTask._press_button(shop)
            shop.sleep(2)
        self.assertEqual([1000.0, 1002.0, 1004.0], shop.presses)

    def test_a_first_press_and_quick_presses_are_not_held_up(self):
        shop = self._shop(1e9)
        shop.operate_click(0.5, 0.5)
        for _ in range(5):
            shop.operate_click(0.5, 0.5, after_sleep=0.3)
        self.assertEqual(6, shop.looks)  # the one look every press takes
        shop.sleep(5)
        shop.operate_click(0.2, 0.2)
        self.assertEqual(7, shop.looks)
        shop.sleep(server_wait.REPEAT_PRESS_SECONDS[1] + 1)
        shop.operate_click(0.2, 0.2)
        self.assertEqual(8, shop.looks)

    def test_no_ring_costs_half_a_second(self):
        shop = self._shop(0)
        shop.operate_click(0.5, 0.5, after_sleep=2)
        before = shop.now
        shop.operate_click(0.5, 0.5)
        self.assertAlmostEqual(0.5, shop.now - before)

    def test_other_failures_keep_their_own_words(self):
        shop = self._shop(0)
        shop._note_why("付费商店里切不到「礼包」分区")
        shop._claim_fail("领取免费钻石")
        self.assertNotIn("转圈", shop.lines[-1])


if __name__ == "__main__":
    unittest.main()
