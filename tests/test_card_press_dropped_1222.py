"""YES-BD2 #169, 2026-12-21 23:38 (v0.5.66): 每周偷窃 pressed 剧情游戏卡1 once,
the card page stayed up for 46 s and the chapter was given up on with
「入场确认超时」.  A dropped press is made again, as 跑商's entry did already.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.map_trade import navigator_sandbox, navigator_story
from src.tasks.map_trade.models import CARD_BY_ID, MatchResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    LocatedStoryCard,
    StoryBadgeCandidate,
    StoryBadgeDetection,
)

FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)
CENTER = (93, 897)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 0.05
        return self.now

    def sleep(self, seconds=0.0, *_args):
        self.now += seconds


class DroppedCardPressTest(unittest.TestCase):
    def _enter(self, taken_press, *, loading=False, badge_there=True, page=ScreenState.CARD_MENU):
        """Enter 剧情游戏卡1; ``taken_press``: which press the game takes."""
        clock = Clock()
        presses, logs = [], []

        def click(point, _shape, after_sleep=0.0):
            presses.append((point, round(clock.now)))
            clock.sleep(after_sleep)

        vision = SimpleNamespace(
            capture=lambda: FRAME,
            click_client=click,
            ocr_text=lambda *_a, **_k: "",
            ocr_boxes=lambda *_a, **_k: [],
            simplify=lambda value: value,
            match=lambda *_a: MatchResult(-1.0, (0, 0), (0, 0)),
            passes=lambda *_a: False,
        )
        task = SimpleNamespace(
            config={},
            sleep=clock.sleep,
            info_set=lambda *_a: None,
            log_info=logs.append,
            log_warning=logs.append,
            _handle_recent_cartridge_special_pages=lambda **_k: None,
        )
        nav = Navigator(task, vision)
        badge = StoryBadgeDetection(
            StoryBadgeCandidate(1, MatchResult(0.8, (CENTER[0] - 14, CENTER[1] - 14), (29, 29))), None
        )
        looks = []

        def confirm(frame, detection):
            looks.append(clock.now)
            return (frame, detection) if badge_there or len(looks) == 1 else None

        def classify(_frame=None):
            clock.sleep(0.5)
            if taken_press and len(presses) >= taken_press:
                return ScreenState.SANDBOX
            # Exactly what the wait's own reading does: the card page is not
            # looked for (navigator.classify, _field_wait_only).
            return ScreenState.UNKNOWN if nav._field_wait_only else page

        nav._confirm_story_badge_before_click = confirm
        nav.classify = classify
        nav._loading_black = lambda _frame: loading and 1 < clock.now < 30
        nav._auto_moving = lambda _frame: False
        located = LocatedStoryCard(CARD_BY_ID["Q_sp1"], FRAME, badge)
        with (
            mock.patch.object(navigator_story, "monotonic", clock),
            mock.patch.object(navigator_sandbox, "monotonic", clock),
        ):
            result = nav._enter_located_story_card(located)
        self.assertIsNone(nav._card_press)
        return result, presses, logs

    def test_a_dropped_press_is_made_again(self):
        result, presses, logs = self._enter(taken_press=2)

        self.assertTrue(result.success)
        self.assertEqual([CENTER, CENTER], [point for point, _at in presses])
        self.assertLess(presses[1][1] - presses[0][1], 9)
        self.assertTrue(any("还在卡带页，补点一次" in line for line in logs))

    def test_a_taken_press_is_not_repeated(self):
        result, presses, _logs = self._enter(taken_press=1)

        self.assertTrue(result.success)
        self.assertEqual(1, len(presses))

    def test_a_slow_loading_screen_is_not_pressed(self):
        # 30 s of loading, then a page that is not the field: the press was
        # taken, a later card page is another story.
        result, presses, _logs = self._enter(taken_press=None, loading=True)

        self.assertFalse(result.success)
        self.assertEqual(1, len(presses))

    def test_another_page_or_a_lost_badge_is_never_pressed(self):
        for kwargs in ({"page": ScreenState.HOME}, {"badge_there": False}):
            with self.subTest(**kwargs):
                result, presses, _logs = self._enter(taken_press=None, **kwargs)
                self.assertFalse(result.success)
                self.assertEqual(1, len(presses))

    def test_pressed_three_times_at_most(self):
        result, presses, _logs = self._enter(taken_press=None)

        self.assertFalse(result.success)
        self.assertIn("入场确认超时", result.message)
        self.assertEqual(3, len(presses))


if __name__ == "__main__":
    unittest.main()
