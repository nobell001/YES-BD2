"""跑图 with no collection skill on the bar, and a lost field battle.

YES-BD2 #200 (v0.6.11, 简中 1920x1080 window, no clone, 2026-12-28): the
player's skill bar held 制作装备, 派遣, 派遣, 炼金术, 料理 in group 1 and
nothing in groups 2 and 3.  The tool entered chapters 1-11 one by one for 20
minutes, each ending with 「技能栏三组里都没找到「吸收」」.  In 第11章 a field
battle was lost: its DEFEAT screen has 「返回」 and 「重新挑战」, no 「离开」,
so back, H and Esc were pressed for six minutes and the whole daily stopped.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade import collector_skills, other_skills, skill_layout
from src.tasks.map_trade.action_icons import (
    ABSORB_ICON,
    ActionIconDetection,
    ActionIconState,
    selected_skill_group,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SKILL_GROUP_RELATIVE_POINTS
from src.tasks.map_trade.models import MatchResult
from src.utils import field_battle, known_popups, player_fix

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures"
POINT_GROUP = {point: group for group, point in SKILL_GROUP_RELATIVE_POINTS.items()}
HELD = {1: ("制作装备", "派遣", "派遣", "炼金术", "料理"), 2: (), 3: ()}


def bar(folder, group):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[660:1080, 1340:1900] = cv2.imread(str(FIXTURES / folder / f"group_{group}.jpg"))
    return frame


class NothingToCollectWithTest(unittest.TestCase):
    def test_the_players_three_groups(self):
        for group, names in HELD.items():
            frame = bar("skill_bar_1228", group)
            self.assertEqual(group, selected_skill_group(frame))
            self.assertEqual(names, other_skills.none_for_collecting(frame))

    def test_a_group_with_a_collection_skill_is_never_proven_without(self):
        # #186's player: group 2 holds 飞奔, 探查, 吸收, 召集, 压制.
        self.assertIsNone(other_skills.none_for_collecting(bar("skill_bar_1226", 2)))
        shown = 0
        for path in sorted((FIXTURES / "map_trade" / "skill_bar").glob("*")):
            frame = cv2.imread(str(path))
            if frame is None or frame.shape[:2] != (1080, 1920):
                continue
            shown += 1
            held = other_skills.none_for_collecting(frame)
            if held:
                self.fail((path.name, held))
        self.assertGreater(shown, 0)

    def test_one_slot_not_told_for_sure_is_no_proof(self):
        frame = bar("skill_bar_1228", 1)
        frame[840:930, 1485:1575] = 90  # slot 2 covered
        self.assertIsNone(other_skills.none_for_collecting(frame))


class _Bar:
    """The three groups on screen; group buttons switch them."""

    def __init__(self, folder="skill_bar_1228"):
        self.frames = {group: bar(folder, group) for group in (1, 2, 3)}
        self.group = 3
        self.logs, self.info, self.redo = [], {}, []

    def capture(self):
        return self.frames[self.group]

    def operate_click(self, x, y, **_kwargs):
        self.group = POINT_GROUP[(x, y)]

    def log_info(self, line, *_a, **_k):
        self.logs.append(line)

    log_warning = log_error = log_info

    def info_set(self, key, value):
        self.info[key] = value

    def sleep(self, *_a):
        pass

    def no_redo(self, why):
        self.redo.append(why)


def collector_on(game):
    collector = object.__new__(Collector)
    collector.task = game
    collector.vision = SimpleNamespace(capture=game.capture)
    collector._status = lambda *_a: None
    collector._counts_prove_menu = lambda _icons: False
    absent = ActionIconDetection(ActionIconState.ABSENT, MatchResult(-1.0, (0, 0), (0, 0)))
    collector.action_icons = SimpleNamespace(detect=lambda _frame, _icon: absent)
    collector.skill_group_keeper = None
    return collector


class RunStopsTest(unittest.TestCase):
    def look(self, collector, card_id):
        collector._card_now = SimpleNamespace(card_id=card_id)
        return collector._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True)

    def test_stops_on_the_second_card_and_names_what_is_there(self):
        game = _Bar()
        collector = collector_on(game)
        collector._cards_without_skills = set()
        self.assertFalse(self.look(collector, "Q_sp1"))
        self.assertFalse(self.look(collector, "Q_sp1"))  # the same card once more
        fix = game.info[player_fix.INFO_KEY]
        self.assertIn("第1组是制作装备、派遣、派遣、炼金术、料理，第2、3组是空的", fix)
        self.assertIn("探查、吸收、召集、压制", fix)
        with self.assertRaises(skill_layout.NoCollectionSkills) as caught:
            self.look(collector, "Q_sp2")
        self.assertTrue(player_fix.is_fix(str(caught.exception)))
        self.assertIn("第2、3组是空的", str(caught.exception))

    def test_a_menu_that_opened_in_between_starts_over(self):
        collector = collector_on(_Bar())
        collector._cards_without_skills = {"Q_sp1"}
        collector._seek_skills_in_other_groups = collector._check_skill_layout = lambda _icons: None
        collector._menu_confirmed((ABSORB_ICON,))
        self.assertFalse(self.look(collector, "Q_sp2"))

    def test_a_bar_that_may_be_misread_goes_on(self):
        collector = collector_on(_Bar("skill_bar_1226"))  # group 2 holds them
        collector._skills_found_elsewhere = lambda *_a, **_k: False
        collector._cards_without_skills = set()
        for card_id in ("Q_sp1", "Q_sp2", "Q_sp3"):
            self.assertFalse(self.look(collector, card_id))
        self.assertIn("都没找到「吸收」", collector.task.info[player_fix.INFO_KEY])

    def test_the_run_ends_with_the_reason_and_no_redo(self):
        game = _Bar()
        why = skill_layout.no_skills_message(HELD)
        for error, redone in (
            (skill_layout.NoCollectionSkills(why), [player_fix.strip(why)]),
            (skill_layout.SkillLayoutWrong(why), []),  # may be a covered icon: the redo stays
        ):
            game.redo.clear()
            collector = collector_on(game)
            collector._run_collection = mock.Mock(side_effect=error)
            collector._restore_on_last_field = lambda: None
            collector._restore_skill_group = lambda **_k: None
            result = collector.run()
            self.assertFalse(result.success)
            self.assertEqual(why, result.message)
            self.assertEqual(redone, game.redo)

    def test_group_texts(self):
        self.assertEqual("第1、2、3组是空的", skill_layout.groups_text({1: (), 2: (), 3: ()}))
        self.assertEqual(2, collector_skills.CARDS_WITHOUT_SKILLS_STOP)


def boxes(*names):
    return [
        SimpleNamespace(name=name, x=400 + 200 * i, y=980, width=90, height=28)
        for i, name in enumerate(names)
    ]


class LostFieldBattleTest(unittest.TestCase):
    def test_back_leaves_it_and_retry_is_never_pressed(self):
        lost = boxes("DEFEAT", "返回", "重新挑战")
        self.assertIs(lost[1], field_battle.end_button(lost))
        self.assertTrue(field_battle.battle_shown(lost))
        self.assertTrue(field_battle.bottom_strip_cue(lost[1:]))
        self.assertFalse(field_battle.in_battle(lost))
        tw = boxes("DEFEAT", "O返回", "重新挑戰")
        self.assertIs(tw[1], field_battle.end_button(tw))
        english = boxes("DEFEAT", "离开", "重新挑战")  # Exit / Retry as read
        self.assertIs(english[1], field_battle.end_button(english))

    @unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
    def test_as_read_on_real_defeat_screens(self):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
        for name in (
            "event_battle/defeat_screen_leo_1440_as_1080.jpg",
            "fiend_hunt/talos_defeat_2k.png",
        ):
            found = []
            for points, (text, _score) in engine.ocr(cv2.imread(str(FIXTURES / name)))[0] or []:
                found.append(SimpleNamespace(name=text, x=points[0][0], y=points[0][1]))
            button = field_battle.end_button(found)
            self.assertIsNotNone(button, (name, [box.name for box in found]))
            self.assertIn("返回", button.name)

    def test_not_a_lost_battle(self):
        self.assertIsNone(field_battle.end_button(boxes("返回", "重新挑战")))
        self.assertIsNone(field_battle.end_button(boxes("DEFEAT", "返回")))
        self.assertIsNone(field_battle.end_button(boxes("Defeat Ran", "返回", "重新挑战")))
        self.assertFalse(field_battle.bottom_strip_cue(boxes("返回")))

    def test_only_the_way_home_presses_it_elsewhere(self):
        """推主线 waits for the player on this screen."""
        lost = boxes("DEFEAT", "返回", "重新挑战")
        self.assertIsNone(known_popups.pick(lost))
        press = known_popups.pick(lost, allow_cancel=True)
        self.assertIs(lost[1], press.box)
        self.assertEqual("返回", press.label)

    def test_the_run_leaves_it(self):
        class Task:
            FIELD_BATTLE_ESCAPE = True
            leave_field_battle = BaseBD2Task.leave_field_battle
            _press_battle_leave = BaseBD2Task._press_battle_leave

            def __init__(self):
                self.screen = boxes("DEFEAT", "返回", "重新挑战")
                self.pressed, self.logs = [], []

            def _battle_boxes(self):
                return self.screen

            def _click_battle_box(self, box, after_sleep=0.0):
                self.pressed.append(box.name)
                self.screen = boxes("吸收")
                return True

            def log_info(self, line, *_a):
                self.logs.append(line)

            def sleep(self, *_a):
                pass

        task = Task()
        self.assertEqual("left", task.leave_field_battle("跑图路上"))
        self.assertEqual(["返回"], task.pressed)
        self.assertIn("点击「返回」", task.logs[0])


if __name__ == "__main__":
    unittest.main()
