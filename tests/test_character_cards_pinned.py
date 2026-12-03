"""Character cards (角色游戏卡) found wherever they sit on the row
(YES-BD2 #41, v0.2.19, 1920x1080 fullscreen, 桌面分身).

The player had pinned (置顶) character cards 2-5, so the row read
2(cut off), 3, 4, 5, 1, 6, 7 ... 11 and was slid left.  v0.2.19 looked for
card n only in its fixed slot (93 + 180 x (n - 1)), found no badge there and
skipped cards 1-5 with 「角标不够确定…领先0.000」.

The fixture is the last game frame of the player's 问题摘要 (1488x837, as the
summary carried it), its cards raised to where the 12-03 bar draws them.

12-03 the 活动游戏卡 tab went away and its five cards became character cards
13-17 (live 4K 繁中): they are found by their own pictures and badges too.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade import story_card_art
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision
from tests.helpers import quick_bar_1203

FRAME = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "quick_switch"
    / "character_tab_pinned_2to5_issue41_1488x837.png"
)
# Badge centre x of each character card on that frame (client pixels).
CARD_X = {3: 119, 4: 258, 5: 398, 1: 537, 6: 677, 7: 816}


def _navigator(frame):
    task = SimpleNamespace(config={}, info_set=lambda *_a: None, ocr=lambda **_k: [])
    navigator = Navigator(task, Vision(task))
    navigator.vision.capture = lambda: frame
    navigator._status = lambda *_a: None
    navigator._badge_category = "character"
    # The digit read only vetoes; keep the test off the OCR model.
    navigator._story_badge_ocr_number = lambda _frame, _result: (None, "")
    return navigator


class PinnedCharacterRowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = quick_bar_1203.raised(cv2.imread(str(FRAME), cv2.IMREAD_COLOR))

    def test_each_card_is_found_where_it_sits(self):
        navigator = _navigator(self.frame)
        for number, x in CARD_X.items():
            with self.subTest(card=number):
                detection, reason = navigator._find_story_card(self.frame, number)
                self.assertIsNotNone(detection, reason)
                self.assertEqual(number, detection.best.number)
                self.assertLess(abs(detection.best.result.center[0] - x), 8)

    def test_the_badge_alone_also_finds_them(self):
        # The fallback when the art cannot settle it (a card without a
        # picture yet, or the 游玩中 cover).
        navigator = _navigator(self.frame)
        for number, x in CARD_X.items():
            with self.subTest(card=number):
                detection, reason = navigator._find_character_badge(self.frame, number)
                self.assertIsNotNone(detection, reason)
                self.assertEqual(number, detection.best.number)
                self.assertLess(abs(detection.best.result.center[0] - x), 8)

    def test_a_card_cut_off_at_the_edge_is_left_to_the_bar_scroll(self):
        # Card 2 is the half card at the left edge: not clicked, the bar
        # scroll brings it in.
        navigator = _navigator(self.frame)

        detection, reason = navigator._find_story_card(self.frame, 2)

        self.assertIsNone(detection)
        self.assertIn("不在画面内", reason)

    def test_the_bar_search_takes_card_one_without_scrolling(self):
        # The whole lookup the run uses: card 1 is in view after the pinned
        # cards, so it is taken as it stands.
        navigator = _navigator(self.frame)
        navigator._visible_story_reads = lambda _frame: []
        navigator._wheel_story_bar = lambda *_a, **_k: self.fail("scrolled")

        found = navigator._wait_for_story_badge_with_scroll(1)

        self.assertIsNotNone(found)
        self.assertLess(abs(found[1].best.result.center[0] - CARD_X[1]), 8)

    def test_the_art_of_another_card_never_wins_a_spot(self):
        for number in CARD_X:
            with self.subTest(card=number):
                check = story_card_art.find_card(self.frame, number, "character")
                self.assertTrue(check.ok, check.reason)
                # 0.2+ against cards 1-7; the 13-17 pictures are cut from
                # the bar (its badge and pin with them) and reach 0.62.
                self.assertGreaterEqual(check.target.score - check.other.score, 0.15)

    def test_story_cards_keep_their_own_pictures(self):
        self.assertTrue(story_card_art.has_art(19))
        self.assertFalse(story_card_art.has_art(8, "character"))
        self.assertTrue(story_card_art.has_art(7, "character"))
        self.assertFalse(story_card_art.has_art(1, "event"))
        for number in (13, 14, 15, 16, 17):
            self.assertTrue(story_card_art.has_art(number, "character"))
        self.assertFalse(story_card_art.has_art(11, "character"))


# Art left (1080p) of cards 13-17 on the 12-03 character tab scrolled to its
# end, and of cards 1-7 on its start.
END_CARDS = {13: 809, 14: 989, 15: 1169, 16: 1349, 17: 1529}
START_CARDS = {1: 79, 3: 439, 4: 619, 5: 799, 6: 979, 7: 1159}


class OldEventCardsOnTheCharacterTabTest(unittest.TestCase):
    def test_each_old_event_card_is_found_by_its_art(self):
        for height in (1080, 1440, 2160):
            frame = quick_bar_1203.frame("character_end", height)
            for number, left in END_CARDS.items():
                with self.subTest(height=height, card=number):
                    check = story_card_art.find_card(frame, number, "character")
                    self.assertTrue(check.ok, check.reason)
                    self.assertLess(abs(check.target.left - left), 4)
                    self.assertGreaterEqual(check.target.score - check.other.score, 0.1)

    def test_and_by_its_badge(self):
        frame = quick_bar_1203.frame("character_end")
        navigator = _navigator(frame)
        for number, left in END_CARDS.items():
            with self.subTest(card=number):
                detection, reason = navigator._find_character_badge(frame, number)
                self.assertIsNotNone(detection, reason)
                self.assertLess(abs(detection.best.result.center[0] - (left + 14.5)), 4)

    def test_not_found_on_the_start_of_the_tab(self):
        # Cards 1-10 in view: 13-17 are off screen, not mistaken for another.
        frame = quick_bar_1203.frame("character")
        navigator = _navigator(frame)
        for number in END_CARDS:
            with self.subTest(card=number):
                self.assertFalse(story_card_art.find_card(frame, number, "character").ok)
                self.assertIsNone(navigator._find_character_badge(frame, number)[0])

    def test_the_first_cards_still_found_on_the_12_03_bar(self):
        frame = quick_bar_1203.frame("character")
        navigator = _navigator(frame)
        for number, left in START_CARDS.items():
            with self.subTest(card=number):
                detection, reason = navigator._find_story_card(frame, number)
                self.assertIsNotNone(detection, reason)
                self.assertLess(abs(detection.best.result.center[0] - (left + 14.5)), 6)


if __name__ == "__main__":
    unittest.main()


class CompletionIconsUnderTheRaisedCardsTest(unittest.TestCase):
    """The ✦ / 💀 icons are read relative to the badge, so they follow the
    12-03 bar up: card 1 done (grey), the others open, card 14 (Nightmare
    Winter) has no 压制 icon at all."""

    def test_icons_read_on_the_12_03_bar(self):
        from src.tasks.map_trade.card_status import CardStatusDetector

        task = SimpleNamespace(config={}, info_set=lambda *_a: None, ocr=lambda **_k: [])
        detector = CardStatusDetector(Vision(task))
        expected = {
            ("character", 1): ("completed", "completed"),
            ("character", 5): ("pending", "pending"),
            ("character_end", 13): ("pending", "pending"),
            ("character_end", 14): ("pending", "unknown"),
            ("character_end", 17): ("pending", "pending"),
        }
        lefts = {**START_CARDS, **END_CARDS}
        for (name, number), states in expected.items():
            for height in (1080, 2160):
                with self.subTest(card=number, height=height):
                    scale = height / 1080
                    frame = quick_bar_1203.frame(name, height)
                    centre = (round((lefts[number] + 14.5) * scale), round(896.5 * scale))
                    found = detector.detect(frame, centre)
                    self.assertEqual(states, (found.absorb.state.value, found.suppress.state.value))
