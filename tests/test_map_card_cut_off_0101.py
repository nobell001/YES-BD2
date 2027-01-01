"""A card cut off at the bar's edge is wheeled in before it is judged.

2K clone 2027-01-01: Q_ep7, done this week but missing from the records, stood
half off the screen.  Its badges read 「卡带图标区域被客户区边缘截断」 = unknown,
so 每周跑图 was about to enter the finished card; only the check after a run
wheeled it in."""

import unittest
from types import SimpleNamespace

import numpy as np

from src.tasks.map_trade.card_status import (
    CardActionDetection,
    CardActionState,
    CollectionCardSelectionOutcome,
    StoryCardCompletion,
)
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator_story import StoryCardNavigationMixin

DONE = CardActionDetection(CardActionState.COMPLETED)
OPEN = CardActionDetection(CardActionState.PENDING)
CUT = CardActionDetection(CardActionState.UNKNOWN, reason="卡带图标区域被客户区边缘截断")


class CardCutOffTest(unittest.TestCase):
    def _nav(self, x, badge, moves=True):
        """The card's badge at ``x``; a wheel brings it to the middle."""
        nav = StoryCardNavigationMixin.__new__(StoryCardNavigationMixin)
        self.at, self.wheels, self.entered, self.warned = x, [], [], []

        def locate(_card_id):
            result = SimpleNamespace(center=(self.at, 1000))
            return SimpleNamespace(
                frame=np.zeros((1080, 1920, 3), np.uint8),
                badge=SimpleNamespace(best=SimpleNamespace(result=result)),
            )

        def detect(_frame, center):
            whole = 100 < center[0] < 1800
            return StoryCardCompletion(*((badge, badge) if whole else (CUT, CUT)), (0, 0, 1, 1), whole)

        def wheel(toward_larger, _notches):
            self.wheels.append(toward_larger)
            if moves:
                self.at = 900
            return moves

        def enter(located):
            self.entered.append(located.badge.best.result.center[0])
            return NavigationResult(True, ScreenState.SANDBOX, "entered")

        nav._locate_story_card, nav._wheel_story_bar, nav._enter_located_story_card = locate, wheel, enter
        nav.card_status = SimpleNamespace(detect=detect)
        nav._status = lambda *_a: None
        nav.task = SimpleNamespace(log_warning=self.warned.append)
        return nav

    def test_a_done_card_at_either_edge_is_not_entered(self):
        for x, toward_larger in ((1880, True), (30, False)):
            with self.subTest(x=x):
                result = self._nav(x, DONE).select_collection_card("Q_ep7")
                self.assertEqual(CollectionCardSelectionOutcome.VISUALLY_COMPLETE, result.outcome)
                self.assertEqual([toward_larger], self.wheels)
                self.assertEqual([], self.entered)

    def test_an_open_card_is_entered_where_it_stands_after_the_wheel(self):
        result = self._nav(1880, OPEN).select_collection_card("Q_ep7")
        self.assertEqual(CollectionCardSelectionOutcome.ENTERED, result.outcome)
        self.assertEqual([900], self.entered)

    def test_a_bar_that_does_not_move_is_wheeled_once_and_the_card_entered_as_before(self):
        result = self._nav(1880, DONE, moves=False).select_collection_card("Q_ep7")
        self.assertEqual(CollectionCardSelectionOutcome.ENTERED, result.outcome)
        self.assertEqual(([True], [1880]), (self.wheels, self.entered))

    def test_a_whole_card_is_not_wheeled(self):
        self._nav(900, OPEN).select_collection_card("Q_ep7")
        self.assertEqual([], self.wheels)

    def test_badges_that_cannot_be_read_do_not_stop_the_run(self):
        nav = self._nav(900, OPEN)
        nav.card_status.detect = lambda *_a: (_ for _ in ()).throw(ValueError("bad picture"))
        self.assertEqual(
            CollectionCardSelectionOutcome.ENTERED, nav.select_collection_card("Q_ep7").outcome
        )
        self.assertEqual(1, len(self.warned))

    def test_the_check_after_the_run_still_wheels_it_in(self):
        result = self._nav(1880, DONE).inspect_collection_card_completion("Q_ep7")
        self.assertEqual(CollectionCardSelectionOutcome.VISUALLY_COMPLETE, result.outcome)
        self.assertEqual([True], self.wheels)


if __name__ == "__main__":
    unittest.main()
