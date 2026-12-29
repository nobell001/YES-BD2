"""跑图: 压制 used a moment ago, grey on snow, is still on the skill bar.

YES-BD2 #201 (v0.6.17 繁中 1920x1080 window, no clone, 2026-12-28).  第13章
记忆裂缝: 压制 (slot 3) went through, 8/70 -> 9/70.  探查 was pressed 1.5 s
later, the words read were still 压制's, so the tool took 探查's slot for
压制's and forgot every place.  Reading the bar again, the grey 压制 icon was
not taken on the snow (0.749 against 0.760) and 召集 sat in slot 4: 「技能栏
三组里都没有压制」, and the whole run ended.  The next run, ten minutes later
on the same map, ended the same way.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade import collector_skills, skill_layout
from src.tasks.map_trade.action_icons import ActionIconDetection, ActionIconState
from src.tasks.map_trade.collector_constants import (
    ABSORB_ACTION,
    BATTLE_ACTIONS,
    SUMMON_ACTION,
    SUPPRESS_ACTION,
    SkillFeedbackObservation,
)
from tests import test_map_skill_in_other_group as groups
from tests import test_map_skills_moved_1226 as moved

FIXTURE = Path(__file__).parent / "fixtures" / "skill_bar_1229" / "suppress_used_on_snow.jpg"
ICONS = tuple(action.icon for action in BATTLE_ACTIONS)
SEEN = {1: None, 2: "吸收", 3: None, 4: "召集", 5: None}
KNOWN = {**SEEN, 3: "压制"}
# The player's order: 压制 in slot 3, 召集 in slot 4.
PLAYER = {
    "search": "探查",
    "absorb": "吸收",
    "summon": "压制",
    "subdue": "召集",
    "teleport": "飞奔",
}
SUPPRESS_WORDS = "已消灭地图内所有怪兽 已达可获得的最高经验值，请升级天赋技能。"


def player_frame():
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[660:1080, 1340:1900] = cv2.imread(str(FIXTURE))
    return frame


def numbers(**by_slot):
    """vision.ocr_text that reads these numbers under these slots."""

    def ocr_text(_frame, _name, relative_roi=None, **_kwargs):
        for slot, text in by_slot.items():
            for action in (ABSORB_ACTION, SUMMON_ACTION, SUPPRESS_ACTION):
                box = skill_layout.count_roi_at(action.fixed_count_relative_roi, action.name, slot)
                if np.allclose(relative_roi, box):
                    return text
        return ""

    return ocr_text


class PlayerPictureTest(unittest.TestCase):
    def setUp(self):
        self.collector, self.clicks = moved.LiveFindingsTest().collector("sand_group_1")
        frame = player_frame()
        self.collector.vision.capture = lambda: frame
        self.collector.vision.ocr_text = numbers(absorb="12/21", summon="9/70", subdue="8/21")

    def layout(self):
        return self.collector._read_layout(self.collector.vision.capture())

    def test_the_icon_alone_is_not_taken_the_number_tells(self):
        frame = self.collector.vision.capture()
        self.assertEqual(SEEN, skill_layout.read_layout(self.collector.action_icons, frame))
        self.assertEqual(KNOWN, self.layout())

    def test_no_number_or_two_say_nothing(self):
        self.collector.vision.ocr_text = numbers(absorb="12/21", subdue="8/21")
        self.assertEqual(SEEN, self.layout())
        self.collector.vision.ocr_text = numbers(search="1/21", summon="9/70")
        self.assertEqual(SEEN, self.layout())

    def test_a_known_other_skill_with_a_number_is_not_taken_for_it(self):
        # Slot 5 is 飞奔 on this picture.
        self.collector.vision.ocr_text = numbers(teleport="3/5")
        self.assertEqual(SEEN, self.layout())

    def test_the_menu_places_it_and_leaves_the_groups_alone(self):
        self.assertTrue(self.collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        self.assertEqual({"压制": "summon", "召集": "subdue"}, self.collector._placement)
        self.assertEqual([], self.clicks)

    @unittest.skipIf(moved.ONNXPaddleOcr is None, "onnxocr not installed")
    def test_the_real_reader_reads_the_number(self):
        engine = moved.ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

        def ocr_text(frame, _name, relative_roi=None, ocr_scale=1.0, **_kwargs):
            height, width = frame.shape[:2]
            left, top, right, bottom = relative_roi
            crop = frame[
                round(top * height) : round(bottom * height),
                round(left * width) : round(right * width),
            ]
            crop = cv2.resize(crop, None, fx=ocr_scale, fy=ocr_scale, interpolation=cv2.INTER_CUBIC)
            return " ".join(str(item[1][0]) for item in engine.ocr(crop)[0] or [])

        self.collector.vision.ocr_text = ocr_text
        self.assertEqual(KNOWN, self.layout())


class NothingLeftToPressTest(unittest.TestCase):
    """Neither 压制's grey icon nor its number is read."""

    def collector(self, bar):
        for patch in groups._patched(bar):
            patch.start()
            self.addCleanup(patch.stop)
        collector = groups._formal_run_collector(bar)
        real = bar.detect

        def detect(frame, icon):
            found = real(frame, icon)
            if "压制" in bar.used and collector_skills.ICON_SKILL.get(icon.name) == "压制":
                return ActionIconDetection(ActionIconState.ABSENT, found.match, 0.0)
            return found

        collector.action_icons.detect = detect
        collector._read_count = lambda action, *_a, **_k: (
            None if action.name == "压制" and "压制" in bar.used else bar.read(action.name)
        )
        return collector

    def test_the_maps_other_skills_go_on_after_it_was_pressed(self):
        bar = groups._GroupedBar({1: dict(PLAYER), 2: {}, 3: {}})
        collector = self.collector(bar)
        kwargs = {"card_id": groups.CARD, "map_role": groups.BATTLE}
        self.assertTrue(collector._use_actions((SUPPRESS_ACTION,), **kwargs).completed)
        collector._forget_places()
        result = collector._use_actions((ABSORB_ACTION, SUMMON_ACTION), **kwargs)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([], bar.group_clicks)

    def test_the_next_run_on_that_map_does_not_stop(self):
        # The second run at 19:33: 压制 is recorded as done here, nothing known
        # about the places yet.
        bar = groups._GroupedBar({1: dict(PLAYER), 2: {}, 3: {}})
        collector = self.collector(bar)
        kwargs = {"card_id": groups.CARD, "map_role": groups.BATTLE}
        self.assertTrue(collector._use_actions((SUPPRESS_ACTION,), **kwargs).completed)
        again = self.collector(bar)
        again.progress = collector.progress
        result = again._use_actions((SUPPRESS_ACTION,), **kwargs)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制"], bar.presses)
        self.assertEqual([], bar.group_clicks)

    def test_a_map_that_still_needs_it_looks_in_the_groups_and_stops(self):
        bar = groups._GroupedBar({1: dict(PLAYER, summon="料理"), 2: {}, 3: {}})
        collector = self.collector(bar)
        with self.assertRaises(skill_layout.SkillLayoutWrong):
            collector._use_actions((SUPPRESS_ACTION,), card_id=groups.CARD, map_role=groups.BATTLE)
        self.assertEqual([2, 3, 1], bar.group_clicks)


class WordsLeftOnScreenTest(unittest.TestCase):
    def search_after_suppress(self, seconds):
        """探查 pressed ``seconds`` after 压制, its first press answered by
        压制's words; the places known when it is pressed again."""
        bar = groups._GroupedBar({1: dict(PLAYER), 2: {}, 3: {}})
        for patch in groups._patched(bar):
            patch.start()
            self.addCleanup(patch.stop)
        collector = groups._formal_run_collector(bar)
        collector._placement = {"压制": "summon", "召集": "subdue"}
        collector._pressed_times = {"压制": collector_skills.monotonic() - seconds}
        real, places, messages = collector._read_action_feedback, [], []

        def feedback(action):
            places.append(dict(collector._placement))
            if len(places) == 1:
                return SkillFeedbackObservation(SUPPRESS_WORDS, None, 0.167)
            return real(action)

        collector._read_action_feedback = feedback
        collector._search_running = lambda: False
        collector._search_started_without_feedback = lambda: False
        told = collector._not_started_message
        collector._not_started_message = lambda *a: messages.append(told(*a)) or messages[-1]
        with (
            mock.patch.object(collector_skills, "SEARCH_COUNTDOWN_TIMEOUT", 0.05),
            mock.patch.object(
                collector, "_forget_places", wraps=collector._forget_places
            ) as forgot,
        ):
            collector._ensure_search(map_role=groups.SAFE)
        self.assertEqual(2, len(places))
        return forgot.called, messages[0]

    def test_the_last_skills_words_do_not_move_the_places(self):
        forgot, message = self.search_after_suppress(1.5)
        self.assertFalse(forgot)
        self.assertNotIn("放错位置", message)

    def test_words_of_a_skill_not_pressed_lately_still_do(self):
        forgot, message = self.search_after_suppress(60)
        self.assertTrue(forgot)
        self.assertIn("放错位置", message)


if __name__ == "__main__":
    unittest.main()
