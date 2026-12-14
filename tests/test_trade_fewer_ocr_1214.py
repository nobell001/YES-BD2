"""跑商 reads the screen less often (Leo 2026-12-14 「那跑商能不能優化 讀字不要
那麼頻繁」).

Since #807 (12-12) the waits after a press looked every 0.15 s and read the
screen (OCR) on every look.  Now the cheap picture compare goes first: a
still picture is not read twice in a row, a moving one only every other look,
and the waits still end on the same look as before.  Both clients: the
words reach the tool as 简中 (game_text.to_tool_text).
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.map_trade import navigator_trade
from src.tasks.map_trade.navigator_constants import Q_SP6_BARGAIN_CLICK_DELAY
from src.tasks.map_trade.navigator_trade import SQUARE_CARD_REPRESS_SECONDS
from src.utils import settle
from src.utils.settle import ReadWhenMoved, Settled, wait_settled
from tests.test_trade_wait_next_screen_1212 import (
    TAB_ROW_CN,
    TAB_ROW_TW,
    TALENTS_CN,
    TALENTS_TW,
    Clock,
    _navigator,
)

MENU = 120  # picture values far apart, as real screens are
LOADING = 10
FIELD = 200


def picture(value: int) -> np.ndarray:
    return np.full((216, 384, 3), value, dtype=np.uint8)


def counting_vision(frames, texts):
    """Pictures by value; ``texts[value]`` is what OCR reads; counts reads."""
    frames = iter(frames)
    state = {"reads": 0}

    def capture():
        state["n"] = next(frames, state.get("n"))
        return picture(state["n"])

    def ocr_text(frame, _name, **_kwargs):
        state["reads"] += 1
        return texts.get(int(frame[0, 0, 0]), "")

    return SimpleNamespace(capture=capture, ocr_text=ocr_text, simplify=str), state


class SettledReadsLessTest(unittest.TestCase):
    def _wait(self, frames, check, timeout=2.0):
        clock = Clock()
        frames = iter(frames)
        last = {}
        reads = []

        def capture():
            last["frame"] = next(frames, last.get("frame"))
            return last["frame"]

        def counted(frame):
            reads.append(int(frame[0, 0, 0]))
            return check(frame)

        result = wait_settled(
            capture, counted, timeout, sleep=clock.sleep, clock=clock, rand=lambda a, b: 0.2
        )
        return result, clock, reads

    def test_a_still_screen_without_it_is_read_every_other_look(self):
        result, clock, reads = self._wait([picture(MENU)], lambda _f: False, timeout=1.5)
        self.assertIsNone(result)
        looks = round(clock.now / settle.SETTLE_POLL_SECONDS) + 1
        self.assertGreaterEqual(clock.now, 1.5)  # still the whole time
        # Was one read per look (11); now about half, the last look included.
        self.assertLessEqual(len(reads), looks // 2 + 1)
        self.assertGreaterEqual(len(reads), 2)

    def test_the_last_look_is_always_read(self):
        # The target turns up on the very last look with no visible move.
        clock = Clock()
        seen = {"n": 0}
        timeout = 1.0

        def capture():
            seen["n"] += 1
            return picture(MENU)

        def check(_frame):
            return clock.now >= timeout

        result = wait_settled(
            capture, check, timeout, sleep=clock.sleep, clock=clock, rand=lambda a, b: 0.2
        )
        self.assertTrue(result)

    def test_a_small_change_on_a_still_screen_is_seen_as_soon_as_before(self):
        # Still menu, then the word appears with no visible move (look 5).
        for appear in (3, 4, 5, 6):
            with self.subTest(appear=appear):
                looks = {"n": 0}

                def capture():
                    looks["n"] += 1
                    return picture(MENU)

                look = Settled(capture, lambda _f: looks["n"] >= appear)
                for _ in range(20):
                    if look():
                        break
                # The old rule needed two reads in a row: appear + 1 looks.
                self.assertLessEqual(looks["n"], appear + 1)

    def test_moving_then_still_reads_once_it_stopped(self):
        frames = [picture(v) for v in (0, 60, 0, 60, MENU, MENU)]
        result, _clock, reads = self._wait(frames, lambda f: f[0, 0, 0] == MENU)
        self.assertTrue(result)
        self.assertLessEqual(len(reads), 3)  # was 6


class ReadWhenMovedTest(unittest.TestCase):
    def test_only_a_wanted_result_is_reused(self):
        reads = []
        read = ReadWhenMoved(lambda f: reads.append(1) or False, reuse_if=bool)
        for _ in range(4):
            self.assertFalse(read(picture(MENU)))
        self.assertEqual(4, len(reads))  # a 「no」 is read again every look

    def test_reads_again_after_one_reuse_or_a_move(self):
        reads = []
        read = ReadWhenMoved(lambda f: reads.append(int(f[0, 0, 0])) or int(f[0, 0, 0]))
        for value in (MENU, MENU, MENU, LOADING, LOADING, LOADING, MENU):
            self.assertEqual(value, read(picture(value)))
        self.assertEqual([MENU, MENU, LOADING, LOADING, MENU], reads)


class TradeWaitsReadLessTest(unittest.TestCase):
    def test_bargain_card_on_a_still_menu_is_read_once_both_clients(self):
        for talents in (TALENTS_CN, TALENTS_TW):
            with self.subTest(talents=talents):
                clock = Clock()
                navigator = _navigator(clock)
                navigator.vision, state = counting_vision([MENU], {MENU: talents})
                with mock.patch.object(navigator_trade, "monotonic", clock):
                    self.assertTrue(navigator._bargain_card_settled())
                self.assertEqual(1, state["reads"])  # was 2
                self.assertLess(clock.now, 0.6)

    def test_bargain_card_never_read_waits_the_old_time_with_half_the_reads(self):
        clock = Clock()
        navigator = _navigator(clock)
        navigator.vision, state = counting_vision([MENU], {})
        with mock.patch.object(navigator_trade, "monotonic", clock):
            self.assertFalse(navigator._bargain_card_settled())
        self.assertGreaterEqual(clock.now, Q_SP6_BARGAIN_CLICK_DELAY)
        looks = round(clock.now / settle.SETTLE_POLL_SECONDS) + 1
        self.assertLessEqual(state["reads"], looks // 2 + 1)

    def test_card_page_still_there_reads_half_as_often_both_clients(self):
        for row in (TAB_ROW_CN, TAB_ROW_TW):
            with self.subTest(row=row):
                clock = Clock()
                navigator = _navigator(clock)
                navigator.vision, state = counting_vision([MENU], {MENU: row})
                with mock.patch.object(navigator_trade, "monotonic", clock):
                    self.assertFalse(navigator._card_page_left(SQUARE_CARD_REPRESS_SECONDS))
                self.assertGreaterEqual(clock.now, SQUARE_CARD_REPRESS_SECONDS)
                looks = round(clock.now / settle.SETTLE_POLL_SECONDS) + 1
                self.assertLessEqual(state["reads"], looks // 2 + 1)

    def test_card_page_gone_still_goes_on_at_once(self):
        clock = Clock()
        navigator = _navigator(clock)
        navigator.vision, state = counting_vision([MENU, LOADING, LOADING], {MENU: TAB_ROW_TW})
        with mock.patch.object(navigator_trade, "monotonic", clock):
            self.assertTrue(navigator._card_page_left(SQUARE_CARD_REPRESS_SECONDS))
        self.assertLess(clock.now, 0.5)
        # Once read as gone, every look reads, as before (no slower to leave).
        self.assertEqual(3, state["reads"])

    def test_shop_page_on_a_still_screen_is_confirmed_on_one_read(self):
        clock = Clock()
        navigator = _navigator(clock)
        reads = []

        def ocr_keywords(frame, keywords, name, **_k):
            reads.append(clock.now)
            return True, "一键购买全部收藏"

        navigator._ocr_keywords_in_frame = ocr_keywords
        miss = SimpleNamespace(score=0.0, pixel_score=0.0, zncc_score=0.0)
        navigator.vision = SimpleNamespace(
            capture=lambda: picture(FIELD),
            simplify=str,
            match=lambda *_a, **_k: miss,
            passes=lambda *_a, **_k: False,
        )
        with mock.patch.object(navigator_trade, "monotonic", clock):
            self.assertTrue(navigator._wait_for_bargain_shop_confirmation(timeout=5.0))
        self.assertEqual(1, len(reads))  # was 2: the stable second hit is the same picture
        # Confirmed after the same single interval as before.
        self.assertEqual(1, sum(1 for s in clock.sleeps if s >= 0.25))


if __name__ == "__main__":
    unittest.main()
