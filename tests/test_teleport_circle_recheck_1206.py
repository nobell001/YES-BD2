"""Review of PR #726 (2026-12-06): when the teleport page shows no usable
circle the card is now skipped for the week (CIRCLES_NOT_OPEN: no 艾琳 retry,
no make-up pass).  That was decided from ONE frame: a frame caught while the
page is still fading in would cost the card its week.

Now the page is looked at again, TELEPORT_CIRCLE_RECHECK_FRAMES more frames a
short gap apart, before 「没有可用的传送阵」 is said.  Pages by image only, so a
繁中 page (Leo's ch8) and 简中 pages (the reported 废墟地道（前段）, a dark ch19)
are both used.
"""

import unittest

import numpy as np

from src.tasks.map_trade.models import CARD_BY_ID, MapPageMode, NavigationResult, ScreenState
from src.tasks.map_trade.navigator_constants import (
    TELEPORT_CIRCLE_RECHECK_FRAMES,
    AreaMapContext,
)
from src.tasks.map_trade.navigator_sandbox import CIRCLES_NOT_OPEN
from tests.test_teleport_circle_dim_1205 import CN_PAGE, RUINS_PAGE, TW_PAGE, _page, _scaled
from tests.test_teleport_page_circles_not_open import PLAYER_PAGE as GREY_PAGE
from tests.test_teleport_page_circles_not_open import _navigator, _read


def _context(target, mode, frame):
    return AreaMapContext(
        frame_shape=frame.shape,
        raw_text=target.title,
        normalized_text=target.title,
        map_page_mode=mode,
        candidate_target_keys=(target.key,),
        resolved_target_key=target.key,
        left_arrow=None,
        right_arrow=None,
        teleports=(),
        overlap_arrow=None,
        back_button=None,
    )


def _run(frames, mode=MapPageMode.DIRECT_TELEPORT):
    """Click the destination with the first look having found no circle and
    the later captures returning ``frames`` in turn (last one repeats)."""
    card = CARD_BY_ID["Q_sp1"]
    target = card.targets[2]
    navigator = _navigator(frames[0])
    captured = []

    def capture():
        frame = frames[min(len(captured), len(frames) - 1)]
        captured.append(frame)
        return frame

    sleeps = []
    navigator.task.sleep = lambda seconds, *_a: sleeps.append(seconds)
    navigator.vision.capture = capture
    clicks = []
    navigator._click_teleport_map_destination = lambda teleport, shape, **_k: (
        clicks.append(teleport) or True
    )
    navigator._wait_for_story_sandbox = lambda _n: NavigationResult(True, ScreenState.SANDBOX, "到了")
    navigator._teleport_loading_seen = True
    navigator._close_confirmed_map_page = lambda modes, **_k: NavigationResult(
        True, ScreenState.SANDBOX, "关了"
    )
    navigator.current_collection_target = lambda _card: card.targets[1].key
    result = navigator._click_collection_destination(
        card, target, _context(target, mode, frames[0])
    )
    return result, clicks, captured, sleeps, navigator


class TeleportCircleRecheckTest(unittest.TestCase):
    def _fade_then(self, path, mode=MapPageMode.DIRECT_TELEPORT):
        page = _page(path)
        fading = _scaled(page, 0.25)  # mid fade-in: the circle is not there yet
        return _run([fading, page], mode)

    def test_circle_seen_on_a_later_frame_is_used_tw(self):
        result, clicks, captured, sleeps, _nav = self._fade_then(TW_PAGE)
        self.assertTrue(result.success, result.message)
        self.assertEqual(1, len(clicks))
        self.assertEqual(2, len(captured))  # the fade frame, then the page
        self.assertTrue(all(0 < s <= 0.5 for s in sleeps), sleeps)

    def test_circle_seen_on_a_later_frame_is_used_cn_ruins(self):
        result, clicks, _c, _s, _nav = self._fade_then(RUINS_PAGE)
        self.assertTrue(result.success, result.message)
        self.assertEqual(1, len(clicks))

    def test_circle_seen_on_a_later_frame_is_used_cn_generate_page(self):
        result, clicks, _c, _s, _nav = self._fade_then(CN_PAGE, MapPageMode.GENERATE_TELEPORT)
        self.assertTrue(result.success, result.message)
        self.assertEqual(1, len(clicks))

    def test_unopened_circles_still_skip_after_the_recheck(self):
        grey = _read(GREY_PAGE)
        result, clicks, captured, sleeps, nav = _run([grey], MapPageMode.GENERATE_TELEPORT)
        self.assertFalse(result.success)
        self.assertTrue(result.message.startswith(CIRCLES_NOT_OPEN), result.message)
        self.assertEqual([], clicks)
        # The rechecks, then the frame kept for the 问题摘要.
        self.assertEqual(TELEPORT_CIRCLE_RECHECK_FRAMES + 1, len(captured))
        self.assertEqual(TELEPORT_CIRCLE_RECHECK_FRAMES, len(sleeps))
        self.assertIsNotNone(nav.no_circle_frame)

    def test_a_black_page_is_not_given_a_circle(self):
        black = np.zeros((1080, 1920, 3), np.uint8)
        result, clicks, _c, _s, _nav = _run([black], MapPageMode.GENERATE_TELEPORT)
        self.assertFalse(result.success)
        self.assertEqual([], clicks)

    def test_a_circle_found_at_once_is_not_rechecked(self):
        page = _page(TW_PAGE)
        card = CARD_BY_ID["Q_sp1"]
        target = card.targets[2]
        navigator = _navigator(page)
        captured = []
        navigator.vision.capture = lambda: captured.append(1) or page
        navigator._click_teleport_map_destination = lambda *_a, **_k: True
        navigator._wait_for_story_sandbox = lambda _n: NavigationResult(True, ScreenState.SANDBOX, "到了")
        navigator._teleport_loading_seen = True
        context = _context(target, MapPageMode.DIRECT_TELEPORT, page)
        from dataclasses import replace

        context = replace(context, teleports=navigator._teleport_map_teleports(page))
        self.assertTrue(context.teleports)
        result = navigator._click_collection_destination(card, target, context)
        self.assertTrue(result.success, result.message)
        self.assertEqual([], captured)


if __name__ == "__main__":
    unittest.main()
