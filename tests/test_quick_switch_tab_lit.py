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
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from time import monotonic

import cv2
import numpy as np

from src.tasks.map_trade.card_status import CollectionCardSelectionOutcome
from src.tasks.map_trade.models import MatchResult, NavigationResult
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    CHARACTER_CATEGORY_HIGHLIGHT_REGION,
    EVENT_CATEGORY_HIGHLIGHT_REGION,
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
    category_highlight_ratio,
    lit_tab_ratio,
    quick_switch_tab_regions,
)

FIXTURES = Path(__file__).parent / "fixtures"
STORY = STORY_CATEGORY_HIGHLIGHT_REGION
CHARACTER = CHARACTER_CATEGORY_HIGHLIGHT_REGION
EVENT = EVENT_CATEGORY_HIGHLIGHT_REGION
BATTLE = BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION
LIFE = LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION

# Real quick bars (720p..4K sources) and the tab lit on each.
REAL_BARS = {
    "map_trade/story_badge_grid/native_1080_clone_q8_q17_bar.png": STORY,
    "map_trade/story_badge_grid/native_720_q6_absent.png": STORY,
    "map_trade/story_badge_grid/native_720_q6_visible.png": STORY,
    "map_trade/story_badge_grid/native_864_q6_visible.png": STORY,
    "quick_switch/character_tab_pinned_2to5_issue41_1488x837.png": CHARACTER,
    "quick_switch/event_bar_card1_playing_fhd.png": EVENT,
    "quick_switch/event_bar_card2_playing_fhd.png": EVENT,
    "quick_switch/battle_rewards_off_player_summary_472x266.png": EVENT,
    "quick_switch/battle_gameplay_selected_fhd.png": BATTLE,
    "quick_switch/life_gameplay_selected_fhd.png": LIFE,
}
CHARACTER_BAR = "quick_switch/character_tab_pinned_2to5_issue41_1488x837.png"
STORY_BAR = "map_trade/story_badge_grid/native_1080_clone_q8_q17_bar.png"


def _bar(name: str) -> np.ndarray:
    frame = cv2.imdecode(np.fromfile(str(FIXTURES / name), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None, name
    return frame


class RealBarTabsTest(unittest.TestCase):
    def test_only_the_lit_tab_counts_on_every_real_bar(self):
        for name, lit in REAL_BARS.items():
            frame = _bar(name)
            for region in quick_switch_tab_regions():
                with self.subTest(picture=name, region=region):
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
        # The 1..0 labels over the cards start at y 905 (1080p).
        for region in quick_switch_tab_regions():
            self.assertLessEqual(region[3] * 1080, 900)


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
        frame = cv2.resize(_bar(CHARACTER_BAR), (1920, 1080), interpolation=cv2.INTER_AREA)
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
        frame = _bar(STORY_BAR)
        navigator, _task, _read, _entered = self._navigator(frame, 12)

        located = navigator._locate_story_card("Q_sp12")
        self.assertNotIsInstance(located, NavigationResult)
        self.assertEqual("story", navigator._menu_confirmed[1])
        self.assertLessEqual(navigator._menu_confirmed[0], monotonic())

    def test_the_same_check_on_the_tab_wait(self):
        # _wait_for_story_category reads the same way: the character tab
        # lit never confirms 剧情.
        frame = cv2.resize(_bar(CHARACTER_BAR), (1920, 1080), interpolation=cv2.INTER_AREA)
        navigator, _task, _read, _entered = self._navigator(frame, 6)
        navigator.vision.capture = lambda: frame
        navigator.vision.ocr_text = lambda *_args, **_kwargs: "最近 店长游戏卡 剧情游戏卡 角色游戏卡"
        navigator.task.sleep = lambda *_args: None
        self.assertFalse(navigator._wait_for_story_category(timeout=0.0, warn=False))
        self.assertTrue(
            navigator._wait_for_story_category(timeout=0.0, category="character", warn=False)
        )


class OldRatioStillMeasuresOneRegionTest(unittest.TestCase):
    def test_category_highlight_ratio_is_the_raw_reading(self):
        frame = _bar(STORY_BAR)
        self.assertGreater(category_highlight_ratio(frame, STORY), 0.05)
        self.assertEqual(
            category_highlight_ratio(frame, STORY), Vision.bright_neutral_ratio(frame, STORY)
        )


if __name__ == "__main__":
    unittest.main()
