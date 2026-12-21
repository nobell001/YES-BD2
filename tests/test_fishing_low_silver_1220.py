"""自动钓鱼 with under 1,000 silver (player 12-20, 桌面分身).

The run sat on an idle boat: 「画面不是待机、结果卡也没在蓄力，当成线已经抛出去，
等鱼上钩」, 40 s with no bite, then home.  Idle was the coin pill's number read
as a coin-style 「2,701,657」; with 「0」 or 「850」 silver that never matched,
and real OCR finds no lone 「0」 in the pill at all.  Now the pill's coin icon
says idle first.

Fixtures (tests/fixtures/fishing/coin_pill): the IDLE_COINS_ROI strip of real
frames (2K 繁中/简中 2026-12-09, diag/fishing-1209 shots and the
s1_cast_space sequence).  small_silver_*: the same real frame with the pill
rebuilt from its own glyphs to read 「0」/「657」 (the player's picture shows
two pills each as narrow as one digit).
"""

from __future__ import annotations

import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import FishingTask as task_file
from src.tasks.fishing import scene

PILLS = Path(__file__).resolve().parent / "fixtures" / "fishing" / "coin_pill"

IDLE = (
    "idle_tw_day",
    "idle_tw_night_after_card",
    "idle_cn_after_anchor",
    "hud_in_top_right_tw",  # right after 出航 the pill waits top right
    "hud_in_top_right_cn",
    "small_silver_0_bait_0",
    "small_silver_657_bait_0",
)
NOT_IDLE = (
    "line_out_cast_effect",
    "line_out_clouds",
    "line_out_waiting",
    "line_out_waiting2",
    "result_card_night",
    "result_card_night2",
)


def _frame(name, size=None):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[:] = (90, 60, 20)
    x, y, w, h = scene.IDLE_COINS_ROI
    strip = cv2.imdecode(np.fromfile(str(PILLS / f"{name}.jpg"), np.uint8), cv2.IMREAD_COLOR)
    assert strip is not None and strip.shape[:2] == (h, w), name
    frame[y : y + h, x : x + w] = strip
    if size:
        frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA if size[0] < 1920 else cv2.INTER_LINEAR)
    return frame


class CoinIconTest(unittest.TestCase):
    def test_icon_file_ships(self):
        # assets/ is in deploy.txt; a missing file would quietly fall back to OCR.
        self.assertIsNotNone(scene._coin_icon())

    def test_pill_seen_at_any_number_and_place(self):
        for size in (None, (1280, 720), (2560, 1440), (3840, 2160)):
            for name in IDLE:
                with self.subTest(name=name, size=size):
                    self.assertTrue(scene.coin_icon_shown(_frame(name, size)))

    def test_no_pill_with_the_line_out_or_a_card(self):
        for size in (None, (1280, 720), (3840, 2160)):
            for name in NOT_IDLE:
                with self.subTest(name=name, size=size):
                    self.assertFalse(scene.coin_icon_shown(_frame(name, size)))

    def test_small_numbers_are_no_coin_style_number(self):
        # Why the icon is needed: the old read alone said "not idle".
        self.assertFalse(scene.coins_shown("850"))
        self.assertFalse(scene.coins_shown(""))
        self.assertTrue(scene.coins_shown("● 2,701,657"))

    def test_nothing_to_look_at(self):
        self.assertFalse(scene.coin_icon_shown(None))
        self.assertFalse(scene.coin_icon_shown(np.zeros((0, 0, 3), np.uint8)))
        self.assertFalse(scene.coin_icon_shown(np.zeros((1080, 1920), np.uint8)))


class IdleTest(unittest.TestCase):
    def _task(self, words):
        task = task_file.FishingTask.__new__(task_file.FishingTask)
        reads = []

        def read(_self, _frame, roi, name):
            reads.append(name)
            return words

        task._words = read.__get__(task)
        return task, reads

    def test_icon_says_idle_without_ocr(self):
        task, reads = self._task("")
        self.assertTrue(task.idle(_frame("small_silver_0_bait_0")))
        self.assertEqual(reads, [])

    def test_ocr_still_counts_when_the_icon_is_not_seen(self):
        task, reads = self._task("2,701,657 匯109")
        self.assertTrue(task.idle(_frame("line_out_waiting")))
        self.assertEqual(reads, ["钓鱼待机"])

    def test_line_out_is_not_idle(self):
        task, _reads = self._task("")
        self.assertFalse(task.idle(_frame("line_out_waiting")))

    def test_settle_idle_on_a_low_silver_boat_is_idle_not_line_out(self):
        # The player's run: nothing else on screen, only the idle boat.
        task, _reads = self._task("")
        frame = _frame("small_silver_0_bait_0")
        task.next_frame = lambda: frame
        task.sleep = lambda _s: None
        task.info_set = lambda *_a: None
        task.log_info = lambda *_a, **_k: None
        task._hud_gone = True
        task.result_card = lambda _f: False
        task.game_auto_on = lambda _f: False
        task.close_server_notice = lambda _f=None: None
        task.play_minigame = lambda: self.fail("no minigame")
        with mock.patch.object(task_file.scene, "charge_ring", return_value=False), \
                mock.patch.object(task_file.fish_bar, "read_bar", return_value=SimpleNamespace(valid=False)), \
                mock.patch.object(task_file.scene, "timer_shown", return_value=False):
            self.assertEqual(task.settle_idle(), "idle")


if __name__ == "__main__":
    unittest.main()
