"""YES-BD2 #143 (v0.5.55, 2026-12-17): 推剧情 stood on 「主线引导」 62 s and
never pressed E.  On the player's PC each look took 5-6 s (whole-screen OCR),
and every two looks that far apart were told 「the party walks」, so E waited
for a walk that was not there.  Now 「still walking?」 is asked of a second
picture taken right after the look, and a hold that lasts too long gives way.
"""

import unittest
from unittest import mock

import numpy as np

from src.tasks import MainStoryTask as story
from src.tasks.main_story import screen
from src.tasks.main_story.screen import Kind


class Stop(Exception):
    pass


class Picture:
    """A frame that only knows when it was taken."""

    def __init__(self, at):
        self.at = at
        self.shape = (1080, 1920, 3)


def far_apart_walks(before, after):
    """Ambient motion: two pictures far apart differ like a walk, two close ones do not."""
    if before is None:
        return True
    return abs(after.at - before.at) > 1.0


class GuideWalkRecheckTest(unittest.TestCase):
    def run_guide(self, look_seconds, walking=far_apart_walks, looks=40):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        seen = {"n": 0}
        pressed = []
        logged = []

        def sleep(seconds):
            clock["t"] += seconds

        def frame():
            seen["n"] += 1
            if seen["n"] > looks:
                raise Stop
            return Picture(clock["t"])

        def read(_small, _boxes):
            clock["t"] += look_seconds  # the whole-screen OCR of this look
            return screen.Reading(Kind.GUIDE, (1640, 165), "主线/E")

        for name, value in {
            "capture_frame": frame, "sleep": sleep, "_reference_boxes": lambda *a: [], "info_set": lambda *a: None,
            "log_info": lambda text, *a, **k: logged.append(text), "log_warning": lambda *a, **k: None,
            "_test_shot": lambda *a: None, "_home_confirmation_ok": lambda *a: False,
            "pause": lambda: pressed.append("pause"), "_game_part": lambda f: f,
            "tap_key": lambda key, *a: pressed.append(key) or True,
            "_key": lambda code, label: pressed.append(label) or True,
            "_click_reference": lambda *a, **k: pressed.append("click"),
            "_call_player": lambda *a, **k: pressed.append("call"),
            "_call_stalled": lambda *a, **k: None,
        }.items():
            setattr(task, name, value)
        with mock.patch.object(screen, "read_pictures", return_value=None), mock.patch.object(screen, "read", read), \
                mock.patch.object(screen, "to_1080", lambda f: f), \
                mock.patch.object(screen, "moved", return_value=True), \
                mock.patch.object(screen, "party_walking", walking), \
                mock.patch.object(screen, "walk_cues", lambda *a: "cues", create=True), \
                mock.patch.object(screen, "quest_text", lambda *a: "去找阿奇博尔特"), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]):
            with self.assertRaises(Stop):
                task.run_state()
        return pressed, logged, clock["t"]

    def test_a_slow_pc_standing_party_gets_its_e(self):
        pressed, _logged, _seconds = self.run_guide(look_seconds=5.0, looks=12)
        self.assertIn("E", pressed)

    def test_a_fast_pc_standing_party_gets_its_e(self):
        pressed, _logged, _seconds = self.run_guide(look_seconds=0.1, looks=12)
        self.assertIn("E", pressed)

    def test_a_party_that_really_walks_gets_no_e_for_a_while(self):
        pressed, _logged, seconds = self.run_guide(look_seconds=0.5, walking=lambda b, a: True, looks=30)
        self.assertLess(seconds, story.GUIDE_HOLD_CAP)
        self.assertEqual([], pressed)

    def test_a_walk_that_never_ends_gives_way_after_the_cap(self):
        pressed, logged, seconds = self.run_guide(look_seconds=0.5, walking=lambda b, a: True, looks=200)
        self.assertGreater(seconds, story.GUIDE_HOLD_CAP)
        self.assertIn("E", pressed)
        self.assertTrue(any("照样按" in line and "cues" in line for line in logged), logged)


class WalkCuesTest(unittest.TestCase):
    def test_both_numbers_are_written(self):
        before = np.zeros((1080, 1920, 3), np.uint8)
        after = before.copy()
        after[200:900, 400:1500] = 120
        words = screen.walk_cues(before, after)
        self.assertIn("小地图变化", words)
        self.assertIn("画面格子", words)
        self.assertEqual("没有上一张", screen.walk_cues(None, after))


if __name__ == "__main__":
    unittest.main()
