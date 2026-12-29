"""跑图: the collection skills on the bar are known on bright ground, all four,
wherever the player put them, and not making one out never ends the run.

Leo 2026-12-29 「不是 這雪地問題不是修很多次了嗎」.  Each earlier fix (#213, #285,
#329, #432, #826, #957) was for one skill at one step.  What they share: a
used or unusable icon is see-through, so on snow, sand, pale stone or under
lamps it looks like the ground, and "icon not seen" was taken for "not on the
bar", which ends the whole run (YES-BD2 #201).  The pictures here are every
one we have (Leo's accounts, players' reports) where at least one of the icons
is not taken.  The number under it is, on all of them.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.map_trade import collector_skills, skill_layout
from src.tasks.map_trade.action_icons import (
    ACTION_SLOT_CENTERS_REFERENCE,
    ActionIconDetection,
    ActionIconState,
)
from src.tasks.map_trade.collector_constants import (
    ABSORB_ACTION,
    BATTLE_ACTIONS,
    SUMMON_ACTION,
    SUPPRESS_ACTION,
)
from src.tasks.map_trade.models import MatchResult
from src.tasks.map_trade.vision import Vision
from src.utils import ocr_count
from tests import test_map_skill_in_other_group as groups
from tests import test_map_skills_moved_1226 as moved
from tests.test_map_suppress_grey_1229 import PLAYER, numbers

FIXTURES = Path(__file__).parent / "fixtures"
SLOTS = {number: slot for number, slot in skill_layout.ALL_SLOTS}
USUAL = {1: "探查", 2: "吸收", 3: "召集", 4: "压制", 5: None}
# Picture, the numbers under slots 2, 3 and 4, the skills whose icon is not
# taken on it.
PICTURES = (
    ("map_trade/field_circle_snow_leo_tw.jpg", ("0/21", "0/21", "0/80"), {"压制"}),
    ("main_story/prompt_live.jpg", ("3/21", "0/21", "3/80"), {"吸收", "压制"}),
    ("main_story/replay_ask_cn_live.jpg", ("3/21", "0/21", "3/80"), {"吸收", "压制"}),
    ("main_story/npc_prompt_cn_live.jpg", ("3/21", "0/21", "3/80"), {"吸收", "压制"}),
    ("map_trade/ch14_town_field_leo_tw.jpg", ("0/21", "0/21", "0/80"), {"召集"}),
    ("field/bright_4k/beach_safe_glare_full.jpg", ("0/21", "0/21", "0/75"), {"召集", "压制"}),
    ("field/bright_4k/beach_battle1_glare_full.jpg", ("0/21", "0/21", "0/75"), {"吸收", "召集"}),
    ("square/square_field_nav_menu_2k.jpg", ("0/21", "0/21", "0/75"), {"吸收", "压制"}),
    ("pvp/hub_dispatch_crowd_leo_1080.jpg", ("0/21", "0/21", "0/80"), {"压制"}),
)


def picture(name):
    frame = cv2.imread(str(FIXTURES / name))
    assert frame is not None, name
    return frame


def swapped(frame, one, other):
    """``frame`` with the discs of two slots (icon and number) exchanged, as
    if the player had put the skills the other way round."""
    height, width = frame.shape[:2]
    scale = width / 1920
    offset = (height - 1080 * scale) / 2
    half = round(52 * scale)
    boxes = []
    for number in (one, other):
        x, y = ACTION_SLOT_CENTERS_REFERENCE[SLOTS[number]]
        x, y = round(x * scale), round(y * scale + offset)
        boxes.append((slice(y - half, y + half), slice(x - half, x + half)))
    result = frame.copy()
    result[boxes[0]], result[boxes[1]] = frame[boxes[1]], frame[boxes[0]]
    return result


class BrightGroundTest(unittest.TestCase):
    def setUp(self):
        self.collector, self.clicks = moved.LiveFindingsTest().collector("sand_group_1")

    def show(self, frame, texts=None):
        self.collector.vision.capture = lambda: frame
        if texts is not None:
            absorb, summon, subdue = texts
            self.collector.vision.ocr_text = numbers(absorb=absorb, summon=summon, subdue=subdue)

    def test_every_picture_gives_all_four(self):
        for name, texts, unseen in PICTURES:
            with self.subTest(name):
                frame = picture(name)
                self.show(frame, texts)
                icons = skill_layout.read_layout(self.collector.action_icons, frame)
                self.assertEqual(unseen, {s for s in USUAL.values() if s} - set(icons.values()))
                self.assertEqual(USUAL, self.collector._read_layout(frame))

    def test_the_other_way_round_too(self):
        # 压制 in slot 2, 吸收 in slot 4, neither icon taken: no order helps.
        for name, texts, unseen in PICTURES:
            if unseen != {"吸收", "压制"}:
                continue
            with self.subTest(name):
                frame = swapped(picture(name), 2, 4)
                self.show(frame, tuple(reversed(texts)))
                self.assertEqual(
                    {**USUAL, 2: "压制", 4: "吸收"}, self.collector._read_layout(frame)
                )

    def test_the_menu_opens_and_no_group_is_turned(self):
        icons = tuple(action.icon for action in BATTLE_ACTIONS)
        for name, texts, _unseen in PICTURES:
            with self.subTest(name):
                self.setUp()
                self.show(picture(name), texts)
                self.assertTrue(
                    self.collector._open_skill_menu(icons, allow_group_one_recovery=True)
                )
                self.assertEqual({}, getattr(self.collector, "_placement", {}))
                self.assertEqual([], self.clicks)

    def test_no_number_read_is_no_proof_that_it_is_missing(self):
        # Icon not taken and the number not read either.
        for name, texts, unseen in PICTURES:
            for number, skill in ((2, "吸收"), (3, "召集"), (4, "压制")):
                if skill not in unseen:
                    continue
                with self.subTest(name, skill=skill):
                    left = list(texts)
                    left[number - 2] = ""
                    self.show(picture(name), left)
                    self.assertFalse(self.collector._sure_not_on_bar(skill))

    def test_forbidden_in_a_town_is_no_proof_either(self):
        # 🚫 over 压制, 「14/80」 dark on dark reads nothing.
        name = "square/square_roz_beside_cn_4k_clone_as_1080.jpg"
        self.show(picture(name), ("21/21", "13/21", ""))
        self.assertFalse(self.collector._sure_not_on_bar("压制"))

    def test_other_skills_in_every_slot_are_proof(self):
        # YES-BD2 #165: 召集 吸收 制作装备 创建魔法阵 藏身, no 压制.
        frame = picture("map_trade/skill_bar/summon_in_search_slot_issue165_1080.jpg")
        self.collector.vision.capture = lambda: frame
        self.collector.vision.ocr_text = numbers(search="0/21", absorb="0/21")
        self.assertTrue(self.collector._sure_not_on_bar("压制"))
        self.assertFalse(self.collector._sure_not_on_bar("召集"))

    @unittest.skipIf(moved.ONNXPaddleOcr is None, "onnxocr not installed")
    def test_the_real_reader_reads_the_numbers(self):
        engine = moved.ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)


        class Reader(moved._Task):
            config = {}

            def ocr(self, frame=None, threshold=0.2, **_kwargs):
                return [
                    SimpleNamespace(
                        name=words, confidence=sure, x=int(box[0][0]), y=0, width=1, height=1
                    )
                    for box, (words, sure) in engine.ocr(frame)[0] or []
                    if sure >= threshold
                ]

        self.collector.vision.ocr_text = Vision(Reader()).ocr_text
        counts = 0
        for name, texts, _unseen in PICTURES:
            with self.subTest(name):
                frame = picture(name)
                self.assertEqual(USUAL, self.collector._read_layout(frame))
                for number, text in zip((2, 3, 4), texts, strict=True):
                    read = self.collector._text_under(frame, SLOTS[number])
                    count = ocr_count.parse_count(read)
                    # The same model reads a little differently from CPU to
                    # CPU: Leo's 2K PC and the Windows Build read 「1:10」 for
                    # the 0/80 of the chapter 14 town (12-29).  Here only
                    # 「a number is there」 is used, never its value, so a
                    # digit must be seen; nearly all must read right.
                    self.assertRegex(read or "", r"\d")
                    counts += count == ocr_count.parse_count(text)
        self.assertGreaterEqual(counts, len(PICTURES) * 3 - 2)

    def test_a_misread_number_is_no_proof_that_it_is_missing(self):
        # 「1:10」 as on Leo's 2K PC, in every slot whose icon can be missed.
        for name, texts, unseen in PICTURES:
            for number, skill in ((2, "吸收"), (3, "召集"), (4, "压制")):
                if skill not in unseen:
                    continue
                with self.subTest(name, skill=skill):
                    left = list(texts)
                    left[number - 2] = "1:10 2"
                    self.show(picture(name), left)
                    self.assertFalse(self.collector._sure_not_on_bar(skill))


class NotSeenDoesNotEndTheRunTest(unittest.TestCase):
    """The player of #201's order, any of the skills never seen by icon."""

    def collector(self, bar, hidden, *, digits):
        for patch in groups._patched(bar):
            patch.start()
            self.addCleanup(patch.stop)
        collector = groups._formal_run_collector(bar)
        self.lines = []
        collector.task.log_info = lambda text, *_a, **_k: self.lines.append(str(text))
        real = bar.detect

        def detect(frame, icon):
            if collector_skills.ICON_SKILL.get(icon.name) in hidden:
                # Evidence too close to tell the skills apart.
                match = MatchResult(0.5, (100, 100), (40, 40), pixel_score=0.5, zncc_score=0.5)
                return ActionIconDetection(ActionIconState.ABSENT, match, 0.0)
            return real(frame, icon)

        def ocr_text(_frame, _name, relative_roi=None, **_kwargs):
            for slot, held in bar.groups.get(bar.group, {}).items():
                if held not in groups.LIMITS:
                    continue
                for action in (ABSORB_ACTION, SUMMON_ACTION, SUPPRESS_ACTION):
                    box = skill_layout.count_roi_at(
                        action.fixed_count_relative_roi, action.name, slot
                    )
                    if relative_roi is not None and np.allclose(relative_roi, box):
                        return digits
            return ""

        collector.action_icons.detect = detect
        collector.vision.ocr_text = ocr_text
        collector._read_count = lambda action, *_a, **_k: (
            None if action.name in hidden else bar.read(action.name)
        )
        return collector

    def use(self, hidden, digits):
        bar = groups._GroupedBar({1: dict(PLAYER), 2: {}, 3: {}})
        collector = self.collector(bar, hidden, digits=digits)
        for action in (SUPPRESS_ACTION, ABSORB_ACTION, SUMMON_ACTION):
            collector._use_actions((action,), card_id=groups.CARD, map_role=groups.BATTLE)
        return bar

    def test_whichever_is_not_seen_and_no_number_is_whole(self):
        # Something reads under the slot, not a used/limit: 「9170」.
        for hidden in ({"压制"}, {"召集"}, {"压制", "召集"}, {"吸收", "压制"}):
            with self.subTest(sorted(hidden)):
                bar = self.use(hidden, "9170")
                # Nothing pressed that is not what it should be.
                self.assertEqual([], [name for name in bar.presses if "@" in name])
                self.assertEqual(set(), hidden & set(bar.presses))
                self.assertEqual(1, bar.group)

    def test_the_line_says_it_goes_on(self):
        self.use({"压制", "召集"}, "9170")
        self.assertTrue(any("继续跑" in line for line in self.lines), self.lines)

    def test_a_skill_proven_missing_still_ends_it(self):
        bar = groups._GroupedBar({1: dict(PLAYER, summon="料理"), 2: {}, 3: {}})
        collector = self.collector(bar, set(), digits="9/70")
        with self.assertRaises(skill_layout.SkillLayoutWrong):
            collector._use_actions((SUPPRESS_ACTION,), card_id=groups.CARD, map_role=groups.BATTLE)


if __name__ == "__main__":
    unittest.main()
