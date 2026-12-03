"""Which quick-switch tab is lit (player 2026-11-30, v0.4.21).

每周跑图 took all 30 cards as done in 139 s without entering one.  The
story tab check was 「剧情游戏卡」 anywhere on screen (always true: every tab
name shows) and one 200 px box over 0.05; that box reached 40 px into the
character tab and down onto the cards' hotkey labels, so the character tab's
bracket counted for 剧情 (live 2K 2026-09-30: 剧情 0.079 beside 角色 0.084; the
player's log: 剧情 0.085 while 角色游戏卡 was lit).  Badges read on a tab
that was never confirmed were then trusted.

Now only the middle of each tab is measured, the tab must be clearly
brighter than every other tab, and the picture the badges are read from must
show the card's own tab lit, or nothing is written or entered.

12-03 game update: the tab row moved up and changed (每周奖励 new, 活动游戏卡
gone); the pictures are the 12-03 ones (tests/helpers/quick_bar_1203.py).
"""

import unittest
from types import SimpleNamespace
from time import monotonic

import numpy as np

from src.tasks.map_trade.card_status import CollectionCardSelectionOutcome
from src.tasks.map_trade.models import MatchResult, NavigationResult
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    CHARACTER_CATEGORY_HIGHLIGHT_REGION,
    STORY_CATEGORY_HIGHLIGHT_MIN_RATIO,
    STORY_CATEGORY_HIGHLIGHT_REGION,
    StoryBadgeCandidate,
    StoryBadgeDetection,
)
from src.tasks.map_trade.vision import Vision
from src.utils.cartridge_quick_switch import (
    BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
    GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO,
    LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
    RECENT_CATEGORY_HIGHLIGHT_REGION,
    SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION,
    WEEKLY_REWARD_HIGHLIGHT_REGION,
    category_highlight_ratio,
    lit_tab_ratio,
    quick_switch_tab_regions,
)
from tests.helpers import quick_bar_1203

STORY = STORY_CATEGORY_HIGHLIGHT_REGION
CHARACTER = CHARACTER_CATEGORY_HIGHLIGHT_REGION
BATTLE = BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION
LIFE = LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION
REGION_OF_TAB = {
    "recent": RECENT_CATEGORY_HIGHLIGHT_REGION,
    "weekly": WEEKLY_REWARD_HIGHLIGHT_REGION,
    "shopkeeper": SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION,
    "story": STORY,
    "character": CHARACTER,
    "battle": BATTLE,
    "life": LIFE,
}


def _bar(name: str, height: int = 1080) -> np.ndarray:
    return quick_bar_1203.frame(name, height)


class RealBarTabsTest(unittest.TestCase):
    def test_only_the_lit_tab_counts_on_every_real_bar(self):
        for name, tab in quick_bar_1203.LIT_TAB.items():
            lit = REGION_OF_TAB[tab]
            for height in (720, 1080, 1440, 2160):
                frame = _bar(name, height)
                for region in quick_switch_tab_regions():
                    with self.subTest(picture=name, height=height, region=region):
                        ratio = lit_tab_ratio(frame, region)
                        if region == lit:
                            self.assertGreaterEqual(ratio, STORY_CATEGORY_HIGHLIGHT_MIN_RATIO)
                            self.assertGreaterEqual(ratio, GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO)
                        else:
                            self.assertEqual(0.0, ratio)

    def test_tab_regions_do_not_overlap(self):
        regions = sorted(quick_switch_tab_regions())
        for left, right in zip(regions, regions[1:]):
            self.assertLessEqual(left[2], right[0])

    def test_tab_regions_stay_above_the_cards_hotkey_labels(self):
        # The 1..0 labels over the cards start at y 862 since 12-03 (1080p).
        for region in quick_switch_tab_regions():
            self.assertLessEqual(region[3] * 1080, 860)

    def test_every_tab_has_a_region(self):
        self.assertEqual(set(REGION_OF_TAB.values()), set(quick_switch_tab_regions()))


class TwoBrightTabsTest(unittest.TestCase):
    @staticmethod
    def _ratios(values):
        return lambda _frame, region: values.get(region, 0.0)

    def test_story_is_not_lit_while_the_character_tab_is_brighter(self):
        # The player's read: 剧情 0.085 while 角色游戏卡 was lit.  Before: lit.
        ratio = self._ratios({STORY: 0.085, CHARACTER: 0.2})
        self.assertEqual(0.0, lit_tab_ratio(None, STORY, ratio=ratio))
        self.assertEqual(0.2, lit_tab_ratio(None, CHARACTER, ratio=ratio))

    def test_two_tabs_alike_is_no_tab(self):
        # Live 2K 2026-09-30 old boxes: 剧情 0.079 beside 角色 0.084.
        ratio = self._ratios({STORY: 0.079, CHARACTER: 0.084})
        self.assertEqual(0.0, lit_tab_ratio(None, STORY, ratio=ratio))
        self.assertEqual(0.0, lit_tab_ratio(None, CHARACTER, ratio=ratio))


class _Task:
    config = {"跑图跑商识图阈值": 0.2}

    def __init__(self):
        self.warnings = []

    def info_set(self, *_args):
        pass

    def log_warning(self, message, *_args, **_kwargs):
        self.warnings.append(message)

    def log_info(self, *_args, **_kwargs):
        pass

    def ocr(self, **_kwargs):
        return []


class BadgesOnAnotherTabTest(unittest.TestCase):
    """The badge picture must show the card's own tab lit."""

    def _navigator(self, frame, number):
        task = _Task()
        navigator = Navigator(task, Vision(task))
        badge = StoryBadgeDetection(
            best=StoryBadgeCandidate(number, MatchResult(0.99, (873, 935), (30, 28))),
            runner_up=None,
        )
        navigator._menu_still_confirmed = lambda _category: True
        navigator._ensure_battle_rewards_shown = lambda: None
        navigator._wait_for_story_badge_with_scroll = lambda _number: (frame, badge)
        read = []
        navigator.card_status = SimpleNamespace(
            detect=lambda *args: read.append(args)
        )
        entered = []
        navigator._enter_located_story_card = lambda located: entered.append(located) or (
            NavigationResult(True, None, "entered")
        )
        return navigator, task, read, entered

    def test_story_card_found_on_the_character_tab_is_not_read_or_entered(self):
        # Real character-tab picture; story templates find a 「6」 there.
        frame = _bar("character")
        navigator, task, read, entered = self._navigator(frame, 6)

        located = navigator._locate_story_card("Q_sp6")
        self.assertIsInstance(located, NavigationResult)  # Before: the card, read as 剧情6.
        self.assertFalse(located.success)
        self.assertIsNone(navigator._menu_confirmed)

        selected = navigator.select_collection_card("Q_sp6")
        self.assertEqual(CollectionCardSelectionOutcome.FAILED, selected.outcome)
        self.assertFalse(navigator.select_card("Q_sp6").success)
        self.assertEqual([], read)
        self.assertEqual([], entered)
        self.assertTrue(any("亮着的不是剧情游戏卡分页" in line for line in task.warnings))

    def test_story_card_on_the_story_tab_is_used(self):
        frame = _bar("story")
        navigator, _task, _read, _entered = self._navigator(frame, 12)

        located = navigator._locate_story_card("Q_sp12")
        self.assertNotIsInstance(located, NavigationResult)
        self.assertEqual("story", navigator._menu_confirmed[1])
        self.assertLessEqual(navigator._menu_confirmed[0], monotonic())

    def test_the_same_check_on_the_tab_wait(self):
        # _wait_for_story_category reads the same way: the character tab
        # lit never confirms 剧情.
        frame = _bar("character")
        navigator, _task, _read, _entered = self._navigator(frame, 6)
        navigator.vision.capture = lambda: frame
        navigator.vision.ocr_text = lambda *_args, **_kwargs: quick_bar_1203.TAB_ROW_TEXT
        navigator.task.sleep = lambda *_args: None
        self.assertFalse(navigator._wait_for_story_category(timeout=0.0, warn=False))
        self.assertTrue(
            navigator._wait_for_story_category(timeout=0.0, category="character", warn=False)
        )


class OldRatioStillMeasuresOneRegionTest(unittest.TestCase):
    def test_category_highlight_ratio_is_the_raw_reading(self):
        frame = _bar("story")
        self.assertGreater(category_highlight_ratio(frame, STORY), 0.05)
        self.assertEqual(
            category_highlight_ratio(frame, STORY), Vision.bright_neutral_ratio(frame, STORY)
        )


if __name__ == "__main__":
    unittest.main()
