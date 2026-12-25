"""跑图: the collection skills in other slots of another group, and moved while
the run goes on.

YES-BD2 #186 (v0.6.7 简中 1920x1080, 桌面分身, 2026-12-26).  Group 1 (on
screen): 飞奔 and 料理.  Group 2: 飞奔, 探查, 吸收, 召集, 压制 in slots 1-5.
Every card failed with 「技能栏三组里都没找到「吸收」」: the groups switched to
were looked at in the usual slots only.  Then the player put the four in slots
1-4 as the guide says while the run went on: the old places stayed, 探查 was
pressed in slot 2, the game answered 「吸收周围的拾取物」 on every card."""

import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade import collector_skills, skill_layout
from src.tasks.map_trade.action_icons import ActionIconDetector, ActionIconState
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import (
    ABSORB_ACTION,
    BATTLE_ACTIONS,
    SEARCH_ACTION,
    SearchCountdownSession,
    SkillFeedbackObservation,
)
from src.tasks.map_trade.vision import Vision
from tests import test_map_skill_in_other_group as groups

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "skill_bar_1226"
ICONS = tuple(action.icon for action in BATTLE_ACTIONS)
TOWN = (ABSORB_ACTION.icon,)
PLAYER_ONE = {"search": "飞奔", "teleport": "料理"}
SHIFTED = {"search": "飞奔", "absorb": "探查", "summon": "吸收", "subdue": "召集", "teleport": "压制"}
SHIFTED_PLACES = {"探查": "absorb", "吸收": "summon", "召集": "subdue", "压制": "teleport"}


class _Task:
    config = {}

    def info_set(self, *_a):
        pass

    log_info = log_warning = info_set


class PlayerPictureTest(unittest.TestCase):
    def test_the_players_three_groups(self):
        vision = Vision(_Task())
        expected = {1: {}, 2: {2: "探查", 3: "吸收", 4: "召集", 5: "压制"}, 3: {}}
        for group, skills in expected.items():
            frame = np.zeros((1080, 1920, 3), np.uint8)
            frame[660:1080, 1340:1900] = cv2.imread(str(FIXTURES / f"group_{group}.jpg"))
            self.assertEqual(group, collector_skills.selected_skill_group(frame))
            seen = skill_layout.read_layout(ActionIconDetector(vision), frame)
            self.assertEqual(skills, {slot: name for slot, name in seen.items() if name})


class MovedSkillsTest(unittest.TestCase):
    def collector(self, bar):
        for patch in groups._patched(bar):
            patch.start()
            self.addCleanup(patch.stop)
        collector = groups._formal_run_collector(bar)

        def read_count(action, *_a, **_k):
            # The number under the slot looked at, whichever skill's it is.
            slot = collector._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
            held = bar.groups.get(bar.group, {}).get(slot)
            return bar.read(held) if held in groups.LIMITS else None

        collector._read_count = read_count
        return collector

    def test_another_group_with_shifted_skills_is_taken(self):
        bar = groups._GroupedBar({1: PLAYER_ONE, 2: dict(SHIFTED), 3: {}})
        collector = self.collector(bar)
        result = collector._use_actions(BATTLE_ACTIONS, card_id=groups.CARD, map_role=groups.BATTLE)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([2], bar.group_clicks)
        self.assertEqual(SHIFTED_PLACES, collector._placement)

    def test_the_town_menu_that_failed_on_every_card(self):
        # In a town only 吸收 is asked for.
        bar = groups._GroupedBar({1: PLAYER_ONE, 2: dict(SHIFTED), 3: {}})
        collector = self.collector(bar)
        self.assertTrue(collector._open_skill_menu(TOWN, allow_group_one_recovery=True))
        self.assertEqual((2, "summon"), (bar.group, collector._placement["吸收"]))

    def test_skills_put_back_in_their_usual_slots_are_pressed_there(self):
        bar = groups._GroupedBar({1: PLAYER_ONE, 2: dict(SHIFTED), 3: {}}, group=2)
        collector = self.collector(bar)
        self.assertTrue(collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        self.assertEqual(SHIFTED_PLACES, collector._placement)
        bar.groups[2] = dict(groups.STANDARD, teleport="飞奔")
        # In a town only 吸收 is asked for: 召集's number stands where it was.
        self.assertTrue(collector._open_skill_menu(TOWN, allow_group_one_recovery=True))
        self.assertEqual({}, collector._placement)
        self.assertTrue(collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        self.assertEqual({}, collector._placement)
        self.assertEqual([], bar.group_clicks)

    def test_moved_to_another_group_meanwhile(self):
        bar = groups._GroupedBar({1: PLAYER_ONE, 2: dict(SHIFTED), 3: {}}, group=2)
        collector = self.collector(bar)
        self.assertTrue(collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        bar.groups = {1: PLAYER_ONE, 2: {}, 3: dict(groups.STANDARD)}
        self.assertTrue(collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        self.assertEqual((3, {}), (bar.group, collector._placement))

    def test_another_skills_words_make_the_second_press_look_again(self):
        # The icon of 探查 is not read, its old place holds 吸收 now.
        bar = groups._GroupedBar({1: dict(groups.STANDARD), 2: {}, 3: {}})
        bar.search = False
        collector = self.collector(bar)
        collector._skill_layout_checked = True
        collector._skill_layout_judged = {"探查", "吸收", "召集", "压制"}
        collector._placement = {"探查": "absorb"}
        collector._proven_points = {"吸收": (0.8, 0.8)}
        real = collector._read_action_feedback
        presses = []

        def feedback(action):
            slot = collector._slot_of(action.name) or skill_layout.HOME_SLOT[action.name]
            presses.append(slot)
            if slot == "absorb":
                return SkillFeedbackObservation("吸收周围的拾取物。", None, 0.1)
            bar.search = True
            return real(action)

        collector._read_action_feedback = feedback
        collector._other_skill_in = lambda _action: None
        collector._slot_taken_by = lambda _action: None
        collector._slot_shows_another = lambda _action: False  # covered by an effect
        with mock.patch.object(collector_skills, "SEARCH_COUNTDOWN_TIMEOUT", 0.05), mock.patch.object(
            collector, "_search_started_without_feedback", lambda: False
        ):
            collector._ensure_search(map_role=groups.SAFE)
        self.assertEqual(["absorb", "search"], presses)
        self.assertNotIn(SEARCH_ACTION.name, collector._placement)

    def test_skills_in_no_group_still_say_so(self):
        bar = groups._GroupedBar({1: PLAYER_ONE, 2: {}, 3: {}})
        collector = self.collector(bar)
        self.assertFalse(collector._open_skill_menu(ICONS, allow_group_one_recovery=True))
        self.assertEqual([2, 3, 1], bar.group_clicks)


class LiveFindingsTest(unittest.TestCase):
    """4K clone, 2026-12-26 (Leo's account, 简中 1920x1080), the player's
    layout: two cases the first version of this fix still got wrong."""

    def collector(self, *names):
        """A formal run on the real pictures; the last one stays."""
        frames = []
        for name in names:
            frame = np.zeros((1080, 1920, 3), np.uint8)
            frame[660:1080, 1340:1900] = cv2.imread(str(FIXTURES / f"live_{name}.png"))
            frames.append(frame)
        clicks = []
        task = SimpleNamespace(
            config={},
            sleep=lambda *_a: None,
            info_set=lambda *_a: None,
            log_info=lambda *_a: None,
            log_warning=lambda *_a: None,
            operate_click=lambda *a, **_k: clicks.append(a),
        )
        vision = Vision(_Task())
        vision.capture = lambda: frames.pop(0) if len(frames) > 1 else frames[0]
        vision.click_client = lambda center, *_a, **_k: clicks.append(center)
        collector = Collector(task, vision, SimpleNamespace(), SimpleNamespace())
        collector._skill_layout_checked = False
        collector._skills_sought_in_groups = set()
        collector._skills_in_no_group = set()
        return collector, clicks

    def test_a_grey_absorb_on_bright_sand_is_found(self):
        # 第5章: 吸收 (0/21, used up) in slot 3 at brightness 0.80, between
        # grey and lit.  Its count is not read here: the icon is enough.
        collector, clicks = self.collector("sand_group_2")
        collector.vision.ocr_text = lambda *_a, **_k: ""
        collector._read_count = lambda *_a, **_k: None
        layout = skill_layout.read_layout(collector.action_icons, collector.vision.capture())
        self.assertEqual({1: None, 2: "探查", 3: "吸收", 4: "召集", 5: "压制"}, layout)
        self.assertTrue(collector._open_skill_menu(TOWN, allow_group_one_recovery=True))
        self.assertEqual(SHIFTED_PLACES, collector._placement)
        self.assertEqual([], clicks)

    def test_the_bare_sand_shows_no_skill(self):
        collector, _clicks = self.collector("sand_group_1")
        layout = skill_layout.read_layout(collector.action_icons, collector.vision.capture())
        self.assertEqual([], [name for name in layout.values() if name])

    def countdown(self, collector, slot):
        """Digits only in the box over ``slot``, one second less each look."""
        home = collector_skills.SEARCH_COUNTDOWN_RELATIVE_ROI
        box = skill_layout.count_roi_at(home, "探查", slot)
        left = [214]

        numbers = [
            skill_layout.count_roi_at(action.fixed_count_relative_roi, action.name, place)
            for action in BATTLE_ACTIONS
            if action.name != "探查"
            for place in {"absorb": ("summon", "subdue", "teleport")}.get(
                slot, ("absorb", "summon", "subdue")
            )
        ]

        def ocr_text(_frame, name, relative_roi=None, **_k):
            if name == "栏位次数":
                return "0/21" if any(np.allclose(relative_roi, box) for box in numbers) else ""
            if name != "探查倒计时" or not np.allclose(relative_roi, box):
                return ""
            left[0] -= 1
            return str(left[0])

        collector.vision.ocr_text = ocr_text
        collector._read_count = lambda *_a, **_k: None

    def test_faint_icons_on_bright_sand_are_known(self):
        # Second live test: 吸收 (slot 2) went to ZNCC 0.627, 探查 (slot 2 of
        # the other picture) to a template score of 0.940.
        for name, expected in (
            ("sand_faint_absorb", {1: None, 2: "吸收", 3: "召集", 4: "压制", 5: None}),
            ("sand_idle_search", {1: None, 2: "探查", 3: "吸收", 4: "召集", 5: "压制"}),
        ):
            with self.subTest(name):
                collector, _clicks = self.collector(name)
                frame = collector.vision.capture()
                self.assertEqual(expected, skill_layout.read_layout(collector.action_icons, frame))

    def test_an_idle_search_read_as_ten_is_not_running(self):
        # 「10」 was read over the idle glyph and 探查 was never pressed.
        collector, _clicks = self.collector("sand_idle_search")
        collector._placement = dict(SHIFTED_PLACES)
        collector.vision.ocr_text = lambda *_a, **_k: "10"
        real = collector._detect

        def just_under(frame, icon):
            found = real(frame, icon)
            return replace(found, state=ActionIconState.ABSENT)

        collector._detect = just_under
        self.assertFalse(collector._search_running())

    def hide(self, collector, *skills):
        """These icons are not known on any look."""
        real = collector.action_icons.detect

        def detect(frame, icon, **kwargs):
            found = real(frame, icon, **kwargs)
            if collector_skills.ICON_SKILL.get(icon.name) in skills:
                return replace(found, state=ActionIconState.ABSENT)
            return found

        collector.action_icons = SimpleNamespace(detect=detect)

    def test_moved_while_counting_down_with_icons_not_seen(self):
        # 6 of 10 tries on the sand wanted to press a slot: 吸收 was not known,
        # so nothing was read again.  The other icons, then the 「0/21」, say so.
        for hidden in (("吸收",), ("吸收", "召集"), ("吸收", "召集", "压制")):
            with self.subTest(hidden=hidden):
                collector, clicks = self.collector("sand_faint_absorb")
                collector._placement = dict(SHIFTED_PLACES)
                self.hide(collector, *hidden)
                self.countdown(collector, "search")
                # The menu is proven by the 「0/21」 under slots 2-4.
                collector._read_count = lambda action, *_a, c=collector, **_k: (
                    (0, 21)
                    if (c._slot_of(action.name) or skill_layout.HOME_SLOT[action.name])
                    in ("absorb", "summon", "subdue")
                    else None
                )
                self.assertNotIsInstance(
                    collector._ensure_search(map_role=groups.SAFE),
                    collector_skills.SkillExecutionResult,
                )
                self.assertEqual([], clicks)
                self.assertNotIn("探查", collector._placement)

    def test_one_second_that_cannot_be_read(self):
        # Third live test: 78, then 「77」 read as nothing, and the run was
        # stopped with 「第1格是炼金术，不是探查」.
        collector, clicks = self.collector("sand_countdown_77")
        self.countdown(collector, "subdue")
        real, looks = collector.vision.ocr_text, []

        def ocr_text(frame, name, **kwargs):
            text = real(frame, name, **kwargs)
            if name == "探查倒计时" and text:
                looks.append(text)
                return "" if len(looks) == 2 else text
            return text

        collector.vision.ocr_text = ocr_text
        reads = [skill_layout.read_layout(collector.action_icons, collector.vision.capture())] * 2
        self.assertEqual({1: None, 2: "召集", 3: "吸收", 4: None, 5: "压制"}, reads[0])
        self.assertEqual("subdue", collector._countdown_slot(reads))

    @unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
    def test_seventy_seven_is_read(self):
        collector, _clicks = self.collector("sand_countdown_77")
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

        def ocr_text(frame, _name, relative_roi=None, ocr_scale=1.0, **_k):
            height, width = frame.shape[:2]
            left, top, right, bottom = relative_roi
            crop = frame[
                round(top * height) : round(bottom * height),
                round(left * width) : round(right * width),
            ]
            crop = cv2.resize(
                crop, None, fx=ocr_scale, fy=ocr_scale, interpolation=cv2.INTER_CUBIC
            )
            return " ".join(str(item[1][0]) for item in engine.ocr(crop)[0] or [])

        collector.vision.ocr_text = ocr_text
        self.assertEqual(77, collector._countdown_at(collector.vision.capture(), "subdue"))

    def test_a_search_pressed_lately_and_not_found_does_not_end_the_run(self):
        collector, clicks = self.collector("sand_countdown_77")
        collector._search_pressed_at = collector_skills.monotonic()
        collector._open_skill_menu = lambda *_a, **_k: True
        collector._seek_in_other_groups = mock.Mock(return_value=False)
        collector.vision.ocr_text = lambda *_a, **_k: ""
        collector._placement = {"吸收": "summon", "召集": "absorb", "压制": "teleport"}
        result = collector._start_search(map_role=groups.SAFE, slot_fallback=True)
        self.assertIn("刚才按过的探查换了位置", result.message)
        self.assertEqual([], clicks)
        collector._seek_in_other_groups.assert_not_called()

    def test_the_menu_look_inside_the_start_finds_the_new_places(self):
        # The one try that wanted to press 探查 itself with 53 s left.
        collector, clicks = self.collector("sand_faint_absorb")
        collector._placement = dict(SHIFTED_PLACES)
        self.countdown(collector, "search")
        started = collector._start_search(map_role=groups.SAFE, slot_fallback=True)
        self.assertIsInstance(started, SearchCountdownSession)
        self.assertEqual(({}, []), (collector._placement, clicks))

    def test_a_slot_with_a_count_is_never_pressed_as_search(self):
        # 探查 is not running and seen nowhere, its slot shows 「0/21」.
        collector, clicks = self.collector("sand_faint_absorb")
        collector._placement = {"召集": "teleport"}
        self.hide(collector, "探查", "吸收", "召集", "压制")
        collector._open_skill_menu = lambda *_a, **_k: True
        collector._seek_in_other_groups = lambda *_a, **_k: False
        collector.vision.ocr_text = lambda _f, name, **_k: "0/21" if name == "栏位次数" else ""
        result = collector._start_search(map_role=groups.SAFE, slot_fallback=True)
        self.assertIn("下面有次数，不是探查", result.message)
        self.assertEqual([], clicks)

    def test_skills_moved_while_search_counts_down(self):
        # 第18章: 探查 (its digits cover its icon) was in slot 2 at 239 s; the
        # four went back to slots 1-4 at 213 s.  Slot 2 holds 吸收 now.
        collector, clicks = self.collector("countdown_moved_home")
        collector._placement = dict(SHIFTED_PLACES)
        self.countdown(collector, "search")
        self.assertIsNone(collector._ensure_search(map_role=groups.SAFE))
        self.assertEqual(({}, []), (collector._placement, clicks))
        self.assertTrue(collector._search_running())

    def test_skills_moved_away_from_home_while_search_counts_down(self):
        collector, clicks = self.collector("countdown_shifted")
        self.countdown(collector, "absorb")
        self.assertIsNone(collector._ensure_search(map_role=groups.SAFE))
        self.assertEqual((SHIFTED_PLACES, []), (collector._placement, clicks))

    def test_only_search_changed_places_while_it_counts_down(self):
        # 吸收 is still where it was, so nothing else asks for a new look.
        collector, clicks = self.collector("countdown_moved_home")
        collector._placement = {"探查": "summon", "召集": "search"}
        self.countdown(collector, "search")
        self.assertNotIsInstance(
            collector._ensure_search(map_role=groups.SAFE), collector_skills.SkillExecutionResult
        )
        self.assertEqual(({}, []), (collector._placement, clicks))


if __name__ == "__main__":
    unittest.main()
