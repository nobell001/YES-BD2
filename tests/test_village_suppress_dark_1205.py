"""跑图: 压制 is not judged in a village, where it is dark.

Player v0.5.15 (1920x1080 全屏, 简中, no clone), 2026-12-05 19:11, 每周跑图:

    地图采集：这组技能栏没找到压制（第4格是召集，其他格也没认出压制；被角色或
    特效挡住也会认不出）。跑图要把探查、吸收、召集、压制四个技能放在右下角同一组
    技能栏里（哪一格都可以）。请在游戏里放好技能再开始，这次先不跑。

The player's group 2: slot 1 压制 (1/30, dark: it cannot be used in a
village), slot 2 吸收, slot 4 召集, slot 5 探查 -- any slot is fine since
#708 (v0.5.10).  The 探查/吸收 menu in the village read the whole bar once a
run (_check_skill_layout): 压制 read in no slot (dark icon -> "unknown")
while its usual slot 4 held 召集, so the run stopped, after flipping groups
1-3 for 压制.  Before #708 the four skills had to sit in slots 1-4, so a dark
压制 in its own slot 4 never counted as wrong.

Leo 2026-12-05 「村莊不應該要認壓制」: a menu judges only the skills it asks
for; 压制 is judged on a battle area.  The bar is told apart by icons only
(no game text is read here), so 繁中 and 简中 clients take the same path.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade import skill_layout
from src.tasks.map_trade.action_icons import (
    ABSORB_ICON,
    SEARCH_ICON,
    ActionIconDetection,
    ActionIconDetector,
    ActionIconState,
)
from src.tasks.map_trade.collector_constants import BATTLE_ACTIONS
from src.tasks.map_trade.collector_skills import ICON_SKILL, SkillExecutionMixin
from src.tasks.map_trade.vision import Vision
from tests.test_map_count_never_blocks import CARD
from tests.test_map_skill_in_other_group import (
    BATTLE,
    SAFE,
    _formal_run_collector,
    _GroupedBar,
    _patched,
)
from tests.test_map_trade_video_regression import _VideoFixtureTask

# The game picture from the player's 问题摘要 (scaled back to 1920x1080).
VILLAGE = (
    Path(__file__).parent
    / "fixtures"
    / "map_trade"
    / "skill_bar"
    / "village_suppress_dark_player_as_1080.jpg"
)
PLAYER_GROUP = {
    "search": "压制",
    "absorb": "吸收",
    "summon": "疾风",  # the player's own skill
    "subdue": "召集",
    "teleport": "探查",
}


class _Host(SkillExecutionMixin):
    def __init__(self, image):
        self.action_icons = ActionIconDetector(Vision(_VideoFixtureTask()))
        self.vision = SimpleNamespace(capture=lambda: image)
        self.task = SimpleNamespace(sleep=lambda *_args: None, log_info=lambda *_args: None)
        self._skill_layout_checked = False  # as Collector.run() sets it
        self._skills_sought_in_groups = None  # no group search in this test

    def _status(self, *_args):
        pass


class PlayersVillageFrameTest(unittest.TestCase):
    def setUp(self):
        self.image = cv2.imread(str(VILLAGE))
        self.assertEqual((1080, 1920), self.image.shape[:2])

    def test_the_frame_reads_as_the_report_said(self):
        layout = skill_layout.read_layout(_Host(self.image).action_icons, self.image)
        # The dark 压制 is told from its shape since #186 (2026-12-26); the
        # player's version read slot 1 as nothing.
        self.assertEqual({1: "压制", 2: "吸收", 3: None, 4: "召集", 5: "探查"}, layout)

    def without_suppress(self):
        self.image[930:1060, 1505:1645] = 0  # slot 1
        return skill_layout.read_layout(_Host(self.image).action_icons, self.image)

    def test_the_village_menu_does_not_stop_on_the_dark_suppress(self):
        self.assertEqual([(4, "召集", "压制")], skill_layout.wrong_slots(self.without_suppress()))
        for expected in ((SEARCH_ICON, ABSORB_ICON), (ABSORB_ICON,)):
            with self.subTest([icon.name for icon in expected]):
                host = _Host(self.image)
                host._check_skill_layout(expected)  # raised SkillLayoutWrong before
                # The skills seen are pressed where they are.
                self.assertEqual({"召集": "subdue", "探查": "teleport"}, host._placement)
                # 压制 is still to be judged (on a battle area).
                self.assertFalse(host._skill_layout_checked)
                self.assertNotIn("压制", host._skill_layout_judged)

    def test_a_battle_menu_still_stops_when_suppress_is_nowhere(self):
        # The same bar on a battle area (压制 should be bright there): a
        # 压制 seen in no slot still stops the run, as before.
        self.without_suppress()
        host = _Host(self.image)
        icons = tuple(action.icon for action in BATTLE_ACTIONS)
        with self.assertRaises(skill_layout.SkillLayoutWrong) as caught:
            host._check_skill_layout(icons)
        self.assertIn("这组技能栏没找到压制", str(caught.exception))


class _VillageBar(_GroupedBar):
    """The player's bar: 压制 dark while ``village`` is set."""

    village = True

    def detect(self, frame, icon):
        found = super().detect(frame, icon)
        if (
            self.village
            and ICON_SKILL.get(icon.name) == "压制"
            and found.state is not ActionIconState.ABSENT
        ):
            return ActionIconDetection(ActionIconState.UNKNOWN, found.match, 0.3)
        return found


class VillageThenBattleAreaTest(unittest.TestCase):
    """The run on the player's bar: village menus, then a battle area."""

    def _run(self, bar, steps):
        collector = _formal_run_collector(bar)
        patches = _patched(bar)
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])
        return collector, steps(collector)

    def test_the_players_run_goes_on_and_presses_suppress_on_the_battle_area(self):
        bar = _VillageBar({1: {}, 2: dict(PLAYER_GROUP), 3: {}}, group=2)

        def steps(collector):
            icons = (SEARCH_ICON, ABSORB_ICON)
            self.assertTrue(collector._open_skill_menu(icons, allow_group_one_recovery=True))
            self.assertTrue(
                collector._open_skill_menu((ABSORB_ICON,), allow_group_one_recovery=True)
            )
            bar.village = False  # on the battle area 压制 is bright
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        collector, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertEqual([], bar.group_clicks)  # no flip through groups 1-3
        self.assertEqual("压制", bar.presses[0])
        self.assertIn("召集", bar.presses)
        self.assertEqual("search", collector._placement.get("压制"))
        self.assertTrue(collector._skill_layout_checked)

    def test_the_village_search_menu_does_not_look_for_suppress(self):
        bar = _VillageBar({1: {}, 2: dict(PLAYER_GROUP), 3: {}}, group=2)

        def steps(collector):
            return collector._start_search(map_role=SAFE)

        _collector_, _session = self._run(bar, steps)
        self.assertEqual(["探查"], bar.presses)
        self.assertEqual([], bar.group_clicks)

if __name__ == "__main__":
    unittest.main()
