"""跑图: a collection skill kept in another skill group (tab) is found there.

Player v0.5.5 (1920x1080 windowed, 简中, no clone), 2026-12-04, 每周跑图:

    地图采集：技能栏第4格是制作装备，不是压制，其他格也没找到压制。跑图要把右下角
    技能按第 1→4 格放成：探查、吸收、召集、压制（第5格随你放）。

The player had put the skills in skill group 2 (「已经放在tab2了」).  Group 1
was on screen and also held 吸收/召集, so it passed as the collection group
(two icons seen, _siblings_prove_menu); the group buttons were pressed only
when the bar showed none of the four, so group 2 was never looked at and
the run stopped.  Now a skill proven absent from the group on screen sends
the tool to the other groups (once a run); a group showing the skill among
the collection skills, in any slot (Leo 2026-12-05 「只要技能欄這四個技能有在同
一個tab裡面就好 不用照順序排」; 12-04 asked for 由下往上 探查 吸收 召集 壓制), is
kept, and the player's group is put back at the end.  These tests fail on bd2-auto-dev a2bc8a7 (the guards still pass).

The groups are told apart by icons and the yellow group button only: no
game text is read, so 繁中 and 简中 clients take the same path.
"""

import unittest
from unittest import mock

from src.tasks.map_trade.action_icons import ActionIconDetection, ActionIconState
from src.tasks.map_trade.collector_constants import (
    BATTLE_ACTIONS,
    SKILL_GROUP_RELATIVE_POINTS,
    SkillFeedbackObservation,
)
from src.tasks.map_trade.collector_skills import ICON_SKILL
from src.tasks.map_trade.models import CollectionMapRole, MatchResult
from src.tasks.map_trade.skill_layout import SkillLayoutWrong
from tests.test_map_count_never_blocks import CARD, _collector

BATTLE = CollectionMapRole.BATTLE_AREA_1
SAFE = CollectionMapRole.MAIN_AREA
STANDARD = {"search": "探查", "absorb": "吸收", "summon": "召集", "subdue": "压制"}
# The player's group 1: 吸收/召集 where they belong, 制作装备 in slot 4.
PLAYER_GROUP_ONE = {
    "search": "探查",
    "absorb": "吸收",
    "summon": "召集",
    "subdue": "制作装备",
    "teleport": "飞奔",
}
OTHER_SKILLS = {"制作装备", "飞奔", "料理"}
POINT_GROUP = {point: group for group, point in SKILL_GROUP_RELATIVE_POINTS.items()}
LIMITS = {"吸收": 21, "召集": 21, "压制": 30}


class _GroupedBar:
    """The field skill bar with three groups; ``group`` is on screen."""

    def __init__(self, groups, *, group=1):
        self.groups = groups
        self.group = group
        self.used: set[str] = set()
        self.counts = {name: 0 for name in LIMITS}
        self.presses: list[str] = []
        self.group_clicks: list[int] = []
        self.search = True

    def _slots(self):
        return self.groups.get(self.group, {})

    def slot_of(self, skill):
        return next((slot for slot, name in self._slots().items() if name == skill), None)

    def detect(self, _frame, icon):
        skill = ICON_SKILL.get(icon.name)
        here = self._slots().get(icon.slot_name) == skill
        if not here:
            state = ActionIconState.ABSENT
        elif skill in self.used:
            state = ActionIconState.USED
        else:
            state = ActionIconState.AVAILABLE
        return ActionIconDetection(
            state,
            MatchResult(0.98, (100, 100), (40, 40), pixel_score=0.95, zncc_score=0.90),
            0.65 if state is ActionIconState.USED else 1.0,
            stable=True,
            sample_count=2,
        )

    def read(self, name):
        if self.slot_of(name) is None:
            return None
        return (self.counts[name], LIMITS[name])

    def press(self, action):
        if self.slot_of(action.name) is None:
            self.presses.append(f"{action.name}@空")
            return SkillFeedbackObservation("", None, 0.0)
        self.presses.append(action.name)
        self.used.add(action.name)
        if action.name in self.counts:
            self.counts[action.name] += 1
        return SkillFeedbackObservation("成功", "success", 1.0)

    def click_group(self, x, y, **_kwargs):
        group = POINT_GROUP[(x, y)]
        self.group_clicks.append(group)
        self.group = group

    def other_skill_at(self, _frame, slot):
        name = self._slots().get(slot)
        return name if name in OTHER_SKILLS else None

    def selected(self, *_args, **_kwargs):
        return self.group


def _formal_run_collector(bar):
    collector = _collector(bar)
    collector.task.operate_click = bar.click_group
    collector._read_count = lambda action, *_a, **_k: bar.read(action.name)
    # As Collector.run() sets them.
    collector._skill_layout_checked = False
    collector._skills_sought_in_groups = set()
    collector._skills_in_no_group = set()
    return collector


def _patched(bar):
    return [
        mock.patch(
            "src.tasks.map_trade.collector_skills.selected_skill_group", new=bar.selected
        ),
        mock.patch(
            "src.tasks.map_trade.skill_group_keeper.selected_skill_group", new=bar.selected
        ),
        mock.patch(
            "src.tasks.map_trade.skill_group_keeper.read_skill_group_waiting",
            new=lambda *_a, **_k: bar.group,
        ),
        mock.patch(
            "src.tasks.map_trade.other_skills.other_skill_at", new=bar.other_skill_at
        ),
    ]


class SkillInAnotherGroupTest(unittest.TestCase):
    def _run(self, bar, steps):
        collector = _formal_run_collector(bar)
        patches = _patched(bar)
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])
        return collector, steps(collector)

    def test_the_players_bar_switches_to_group_two_and_presses_there(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: dict(STANDARD), 3: {}})

        def steps(collector):
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        collector, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([2], bar.group_clicks)
        self.assertEqual(2, bar.group)
        # The player's group is put back at the end of the run.
        self.assertTrue(collector.skill_group_keeper.switched)
        self.assertEqual(1, collector.skill_group_keeper.before)

    def test_later_maps_stay_on_group_two_without_flipping_again(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: dict(STANDARD), 3: {}})

        def steps(collector):
            collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
            bar.used.clear()
            bar.presses.clear()
            return collector._use_actions(
                BATTLE_ACTIONS, card_id=CARD, map_role=CollectionMapRole.BATTLE_AREA_2
            )

        _collector_, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([2], bar.group_clicks)

    def test_suppress_in_group_three_is_found_there(self):
        bar = _GroupedBar(
            {1: dict(PLAYER_GROUP_ONE), 2: {"subdue": "料理"}, 3: dict(STANDARD)}
        )

        def steps(collector):
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        _collector_, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([2, 3], bar.group_clicks)

    def test_suppress_in_no_group_stops_on_the_players_group_and_says_so(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: {"subdue": "料理"}, 3: {}})

        def steps(collector):
            with self.assertRaises(SkillLayoutWrong) as caught:
                collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
            return str(caught.exception)

        _collector_, message = self._run(bar, steps)
        self.assertNotIn("压制", bar.presses)
        self.assertNotIn("压制@空", bar.presses)
        self.assertEqual([2, 3, 1], bar.group_clicks)  # back on the player's group
        self.assertEqual(1, bar.group)
        self.assertIn("第4格是制作装备，不是压制", message)
        self.assertIn("其他技能组", message)
        self.assertIn("四个技能放在右下角同一组技能栏里（哪一格都可以）", message)

    def test_a_group_with_only_suppress_is_not_taken(self):
        # Group 2 shows 压制 alone (not the collection group): the run would
        # lose 吸收/召集 there, so it stays on group 1 and stops as before.
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: {"subdue": "压制"}, 3: {}})

        def steps(collector):
            with self.assertRaises(SkillLayoutWrong):
                collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        self._run(bar, steps)
        self.assertEqual(1, bar.group)
        self.assertNotIn("压制", bar.presses)

    def test_search_kept_in_group_two_is_pressed_there(self):
        group_one = dict(PLAYER_GROUP_ONE, search="制作装备", subdue="压制")
        bar = _GroupedBar({1: group_one, 2: dict(STANDARD), 3: {}})

        def steps(collector):
            return collector._start_search(map_role=SAFE)

        _collector_, _session = self._run(bar, steps)
        self.assertEqual(["探查"], bar.presses)
        self.assertEqual([2], bar.group_clicks)

    def test_a_group_in_another_order_is_taken(self):
        # Leo 2026-12-05 「只要技能欄這四個技能有在同一個tab裡面就好 不用照順序排」
        # (12-04 wanted 由下往上 探查 吸收 召集 壓制): group 2 holds all four in
        # another order, so the run goes there and presses each where it is.
        mixed = {"search": "压制", "absorb": "吸收", "summon": "召集", "subdue": "探查"}
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: mixed, 3: {}})

        def steps(collector):
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        collector, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual([2], bar.group_clicks)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual({"压制": "search", "探查": "subdue"}, collector._placement)

    def test_a_full_group_on_screen_never_flips_the_groups(self):
        bar = _GroupedBar({1: dict(STANDARD), 2: {}, 3: {}})

        def steps(collector):
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        _collector_, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([], bar.group_clicks)

    def test_a_skill_seen_by_its_number_is_checked_once_a_run(self):
        # Bright ground: 压制's icon is not taken on any map, its count is.
        # Leo 2026-12-04 「這樣效率很差吧」: the group check runs once, not on
        # every menu of every map.
        bar = _GroupedBar({1: dict(STANDARD), 2: {}, 3: {}})
        real_detect = bar.detect

        def detect(frame, icon):
            found = real_detect(frame, icon)
            if ICON_SKILL.get(icon.name) == "压制":
                return ActionIconDetection(ActionIconState.ABSENT, found.match, 0.0)
            return found

        bar.detect = detect
        real_read = bar.read
        # Only 压制's count reads (the others' icons prove the bar).
        bar.read = lambda name: real_read(name) if name == "压制" else None

        def steps(collector):
            collector.action_icons.detect = detect
            collector._read_count = lambda action, *_a, **_k: bar.read(action.name)
            checks = []
            real = collector._not_in_this_group

            def counted(action):
                checks.append(action.name)
                return real(action)

            collector._not_in_this_group = counted
            icons = tuple(action.icon for action in BATTLE_ACTIONS)
            for _menu in range(3):  # menus before any press is proven
                self.assertTrue(
                    collector._open_skill_menu(icons, allow_group_one_recovery=True)
                )
            return checks

        _collector_, checks = self._run(bar, steps)
        self.assertEqual(["压制"], checks)
        self.assertEqual([], bar.group_clicks)

    def test_an_unreadable_group_button_presses_no_group(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: dict(STANDARD), 3: {}})
        bar.selected = lambda *_a, **_k: None

        def steps(collector):
            with self.assertRaises(SkillLayoutWrong) as caught:
                collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
            return str(caught.exception)

        _collector_, message = self._run(bar, steps)
        self.assertEqual([], bar.group_clicks)
        self.assertNotIn("其他技能组", message)


if __name__ == "__main__":
    unittest.main()
