"""跑图: 探查's slot already holds another collection skill (YES-BD2 #165).

Player v0.5.64 (1920x1080 borderless, 简中, no clone), 2026-12-21, 每周跑图:
group 1 held 召集 in slot 1 and 吸收 in slot 2, no 探查.  The tool placed
召集 in slot 1 (「召集放在技能栏第1格，不是第3格」), saw no 探查 icon and
still pressed 探查's home slot 1 blind; the game answered 「无可召集的战场怪
物」 on chapters 1-9 and the other groups were never looked at, because only
a blacklisted (non-collection) skill counted as "this slot is taken".

Now a collection skill placed in the slot takes it as well: 探查 is looked
for in the other slots and the other groups, and the run stops naming the
slot's skill when no group has it.  No game text is read: 繁中 and 简中 alike.
"""

import unittest

from src.tasks.map_trade.collector_constants import BATTLE_ACTIONS
from src.tasks.map_trade.skill_layout import SkillLayoutWrong
from tests.test_map_count_never_blocks import CARD
from tests.test_map_skill_in_other_group import (
    BATTLE,
    SAFE,
    STANDARD,
    _formal_run_collector,
    _GroupedBar,
    _patched,
)

# The player's group 1 (frame.jpg): 召集 in slot 1, 吸收 in slot 2, no 探查;
# slots 3-5 hold skills that are not collection skills.
PLAYER_GROUP_ONE = {"search": "召集", "absorb": "吸收", "summon": "制作装备", "subdue": "料理"}


class SearchSlotTakenTest(unittest.TestCase):
    def _run(self, bar, steps):
        collector = _formal_run_collector(bar)
        patches = _patched(bar)
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])
        return collector, steps(collector)

    def test_search_in_group_two_is_pressed_there_not_summon(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: dict(STANDARD), 3: {}})

        def steps(collector):
            return collector._start_search(map_role=SAFE, slot_fallback=True)

        self._run(bar, steps)
        self.assertNotIn("探查@空", bar.presses)
        self.assertEqual(["探查"], bar.presses)
        self.assertEqual(2, bar.group)

    def test_search_in_no_group_stops_without_a_blind_press(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: {}, 3: {}})

        def steps(collector):
            with self.assertRaises(SkillLayoutWrong) as caught:
                collector._start_search(map_role=SAFE, slot_fallback=True)
            return str(caught.exception)

        _collector, message = self._run(bar, steps)
        self.assertEqual([], bar.presses)
        self.assertEqual(1, bar.group)  # back on the player's group
        self.assertIn("第1格是召集", message)
        self.assertIn("探查", message)

    def test_battle_map_run_with_the_players_bar_finds_group_two(self):
        bar = _GroupedBar({1: dict(PLAYER_GROUP_ONE), 2: dict(STANDARD), 3: {}})

        def steps(collector):
            return collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)

        _collector, result = self._run(bar, steps)
        self.assertTrue(result.completed, result.message)
        self.assertNotIn("探查@空", bar.presses)
        self.assertEqual(2, bar.group)


if __name__ == "__main__":
    unittest.main()


class CountIsNoCountdownTest(unittest.TestCase):
    """2K live test of this fix (2026-12-21): with 召集 in 探查's slot the
    countdown box read 召集's 「13/21」.  「5/21」 or 「0/21」 would have passed
    as a 3-digit countdown and 探查 would never have been pressed."""

    def _collector(self, text, placement=None):
        bar = _GroupedBar({1: dict(STANDARD), 2: {}, 3: {}})
        collector = _formal_run_collector(bar)
        collector.vision.ocr_text = lambda *_a, **_k: text
        collector._placement = dict(placement or {})
        return collector

    def test_a_count_is_not_a_countdown(self):
        for text in ("5/21", "0/21", "13/21", "5／21"):
            with self.subTest(text=text):
                self.assertIsNone(self._collector(text)._read_search_countdown(None))

    def test_a_real_countdown_still_reads(self):
        self.assertEqual(238, self._collector("238")._read_search_countdown(None))

    def test_another_skill_in_the_slot_is_not_read(self):
        collector = self._collector("238", placement={"召集": "search"})
        self.assertIsNone(collector._read_search_countdown(None))
        # 探查 placed elsewhere: its own slot's countdown is read.
        collector = self._collector("238", placement={"召集": "search", "探查": "summon"})
        self.assertEqual(238, collector._read_search_countdown(None))


class PlayerFrameTest(unittest.TestCase):
    """The player's own frame, read by the real icon detector."""

    def test_summon_sits_in_search_slot_and_takes_it(self):
        from pathlib import Path

        from src.tasks.map_trade import skill_layout
        from src.tasks.map_trade.collector_constants import SEARCH_ACTION
        from tests.test_skill_layout import _Host, frame

        image = frame(
            Path(__file__).parent
            / "fixtures"
            / "map_trade"
            / "skill_bar"
            / "summon_in_search_slot_issue165_1080.jpg"
        )
        host = _Host(image)
        layout = skill_layout.read_layout(host.action_icons, image)
        self.assertEqual("召集", layout[1])
        self.assertEqual("吸收", layout[2])
        self.assertNotIn("探查", layout.values())
        moved, _wrong = skill_layout.placement([layout, layout])
        host._placement = dict(moved)
        self.assertEqual("召集", host._slot_taken_by(SEARCH_ACTION))
