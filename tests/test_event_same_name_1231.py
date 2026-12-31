"""领取活动奖励: several events with the same name (YES-BD2 #202, #212).

A player's log 2026-12-29: three 「Pickup活动任务」 cards were badged.  Two were
claimed, and the third, never opened, was logged as 「处理两次后红点仍在，跳过」
because the tool counted by the caption.  A second round claimed it, but after
the 2026-12-31 update more than four can be badged at once, and a 付费 page
skipped every event with its name for the whole run.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import EventRewardTask as module
from src.tasks.EventRewardTask import EventRewardTask, art_likeness, card_art

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "event_reward"
PICKUP = "pickup活动任务"

# The badge height of each card on the real pages (its top edge + 12).
PUZZLE = {"dark": 290, "silver": 396, "orange": 502, "login": 608, "puzzle": 714}
PAGES = {
    "puzzle_page_no_pens_tw_clone_1080.jpg": PUZZLE,
    "puzzle_page_tw_clone_1080.jpg": PUZZLE,
    "exchange_page_tw_2k_as_1080.jpg": {"login": 308, "honest": 414, "exchange": 520, "jaw": 626},
    "house_task_open_tw_2k_1229.jpg": {"mypick": 325, "mansion": 431, "exchange": 537, "jaw": 643},
    "house_task_done_tw_2k_1229.jpg": {"orange": 308, "login": 414, "puzzle": 520, "mypick": 625, "mansion": 731},
    "collab_card_badge_cn_4k_as_1080.png": {"collab": 346, "moon": 452, "wheel": 558, "dice": 664},
}


def page(name):
    frame = cv2.imread(str(FIXTURES / name))
    assert frame is not None, name
    return cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA)


class CardPictureTest(unittest.TestCase):
    def test_the_same_card_and_only_it_looks_the_same(self):
        arts = []
        for name, cards in PAGES.items():
            frame = page(name)
            for card, badge_y in cards.items():
                # The badge is read a few pixels off now and then.
                arts += [(card, card_art(frame, badge_y + off)) for off in (-3, 0, 3)]
        for index, (first, first_art) in enumerate(arts):
            for second, second_art in arts[:index]:
                likeness = art_likeness(first_art, second_art)
                if first == second:
                    self.assertGreater(likeness, module.CARD_ART_SAME, (first, second))
                else:
                    self.assertLess(likeness, module.CARD_ART_SAME - 0.2, (first, second))

    def test_other_sizes_a_filter_and_the_lists_lower_edge(self):
        frame = page("puzzle_page_tw_clone_1080.jpg")
        silver, orange = card_art(frame, 396), card_art(frame, 502)
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                other = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                self.assertGreater(art_likeness(silver, card_art(other, 396)), 0.9)
        dim = (frame * 0.5 + 20).astype(np.uint8)
        self.assertGreater(art_likeness(silver, card_art(dim, 396)), 0.9)
        cut = np.roll(frame, 790 - 396, axis=0)  # the silver card at the very bottom
        self.assertGreater(art_likeness(silver, card_art(cut, 790)), 0.9)
        self.assertLess(art_likeness(orange, card_art(cut, 790)), 0.6)

    def test_nothing_to_tell_by(self):
        self.assertIsNone(card_art(None, 400))
        self.assertIsNone(card_art(np.zeros((1080, 1920, 3), np.uint8), 400))


class ManyPickupsTest(unittest.TestCase):
    def task(self, captions, stuck=(), paid=()):
        """The real page with its first cards badged; one opened loses its badge."""
        task = object.__new__(EventRewardTask)
        frame = page("puzzle_page_tw_clone_1080.jpg")
        left = dict(captions)
        state = SimpleNamespace(opened=[], logs=[], left=left)
        task.info_set = lambda *_a, **_k: None
        task.log_info = lambda text, *_a, **_k: state.logs.append(text)
        task.sleep = lambda *_a: None
        task.capture_frame = lambda: frame
        task._list_to_top = lambda: None
        task._list_text = lambda _frame: "活动列表"
        task.scroll_client = lambda *_a, **_k: None
        task.save_frame = lambda *_a: None
        task._reference_boxes = lambda *_a: [
            SimpleNamespace(name=text, x=330, y=badge_y + 48, width=150, height=24)
            for badge_y, text in captions.items()
        ]
        spot = {}
        task._click_reference = lambda _x, y, **_k: spot.update(y=y - module.BADGE_TO_CARD_CENTER)

        def handle(_caption):
            state.opened.append(spot["y"])
            if spot["y"] in paid:
                task._page_skip_why = "付费页面，不碰"
                return False
            if spot["y"] not in stuck:
                left.pop(spot["y"], None)
            return True

        task._handle_page = handle
        original = module.find_badges
        module.find_badges = lambda _frame: sorted(left)
        self.addCleanup(setattr, module, "find_badges", original)
        return task, state

    PICKUPS = {290: PICKUP, 396: PICKUP, 502: PICKUP, 608: PICKUP, 714: PICKUP}

    def test_every_event_of_one_name_is_opened_in_one_round(self):
        task, state = self.task(self.PICKUPS)
        skipped = {}
        self.assertEqual(5, task._sweep_list(skipped))
        self.assertEqual(sorted(self.PICKUPS), state.opened)
        self.assertEqual({}, skipped)

    def test_one_that_keeps_its_badge_is_named_and_stops_no_other(self):
        task, state = self.task(self.PICKUPS, stuck=(396,))
        skipped = {}
        task._sweep_list(skipped)
        self.assertEqual([290, 396, 396, 502, 608, 714], state.opened)
        self.assertEqual({f"{PICKUP}（第2张）": module.STILL_BADGED}, skipped)

    def test_a_paid_page_is_not_opened_again_and_stops_no_namesake(self):
        task, state = self.task(self.PICKUPS, paid=(290,))
        skipped = {}
        task._sweep_list(skipped)
        self.assertEqual({PICKUP: "付费页面，不碰"}, skipped)
        self.assertEqual(sorted(self.PICKUPS), state.opened)
        task._sweep_list(skipped)  # the second round
        self.assertEqual(sorted(self.PICKUPS), state.opened)

    def test_a_caption_read_differently_is_still_the_same_card(self):
        task, _state = self.task(self.PICKUPS)
        art = card_art(page("puzzle_page_tw_clone_1080.jpg"), 396)
        self.assertEqual(PICKUP, task._card_key(PICKUP, art, 396))
        for text in ("pickup活动任努", "活动任务", ""):
            with self.subTest(text=text):
                self.assertEqual(PICKUP, task._card_key(text, art, 402))
        # One picture under two quite different names: two events.
        self.assertEqual("骰子游戏", task._card_key("骰子游戏", art, 396))


if __name__ == "__main__":
    unittest.main()
