"""跑图: 压制 first on a battle area, the four skills in any slot of one group.

Leo 2026-12-05:

    跑圖可以改成 先壓制 然後 探查 吸收 召集
    探查開著 就 壓制 吸收 召集
    總之 壓制要是最先的 可以減少遇到怪的機率
    然後只要技能欄這四個技能有在同一個tab裡面就好 不用照順序排

Before, a battle area went 探查 -> 吸收 -> 召集 -> 压制, and another skill
group was taken only when it held the four in slots 1-4 bottom to top.  Now
压制 is pressed on its own first, then 探查 (only when it is not counting
down already), then 吸收 and 召集; a skill is pressed in whichever slot of the
group it sits.  The skills are told apart by their icons; the toasts that
prove each press are checked in both the 简中 and the 繁中 client's words.
"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import (
    ABSORB_FULL_ACTIONS,
    AFTER_SUPPRESS_ACTIONS,
    BATTLE_ACTIONS,
    SearchCountdownSession,
    SkillExecutionResult,
)
from src.tasks.map_trade.collector_skills import SkillExecutionMixin
from src.tasks.map_trade.models import CollectionMapRole, NavigationResult, ScreenState
from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.utils.chinese import to_simplified
from tests.test_map_count_never_blocks import CARD
from tests.test_map_skill_in_other_group import (
    PLAYER_GROUP_ONE,
    STANDARD,
    _formal_run_collector,
    _GroupedBar,
    _patched,
)

BATTLE = CollectionMapRole.BATTLE_AREA_1
# Each skill's success toast in the two clients.  The 繁中 压制 line is the
# live 4K 2026-11-09 one (other words than 简中); the other 繁中 lines are the
# 简中 ones in traditional characters (no live 繁中 frame of them kept yet).
# OCR text is simplified before matching.  The order change reads no new text.
TOASTS = {
    "简中": {
        "探查": "在87秒内确认隐藏物品的位置。",
        "吸收": "吸收周围的拾取物。",
        "召集": "召集带奖励的战场怪物。",
        "压制": "已制伏地图内所有怪物。",
    },
    "繁中": {
        "探查": "在87秒內確認隱藏物品的位置。",
        "吸收": "吸收周圍的拾取物。",
        "召集": "召集帶獎勵的戰場怪物。",
        "压制": "已消滅地圖內所有怪獸。",
    },
}


class _Bar(_GroupedBar):
    """The skill bar; 探查 counts down only once pressed (or when told)."""

    def __init__(self, groups, *, searching=False, **kwargs):
        super().__init__(groups, **kwargs)
        self.search = searching
        if searching:
            self.used.add("探查")

    def press(self, action):
        feedback = super().press(action)
        if action.name == "探查" and feedback.text:
            self.search = True
        return feedback


class _Run(unittest.TestCase):
    def collector(self, bar):
        collector = _formal_run_collector(bar)
        patches = _patched(bar)
        for patch in patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in patches])
        return collector

    @staticmethod
    def battle_area(collector):
        """One battle area the way Collector._run_collection does it."""
        first = collector._suppress_first(CARD, BATTLE)
        searched = collector._ensure_search(map_role=BATTLE)
        rest = collector._use_actions(AFTER_SUPPRESS_ACTIONS, card_id=CARD, map_role=BATTLE)
        return first, searched, rest


class SuppressFirstTest(_Run):
    def test_suppress_then_search_then_absorb_and_summon(self):
        bar = _Bar({1: dict(STANDARD), 2: {}, 3: {}})
        first, searched, rest = self.battle_area(self.collector(bar))
        self.assertTrue(first.completed, first.message)
        self.assertIsInstance(searched, SearchCountdownSession)
        self.assertTrue(rest.completed, rest.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([], bar.group_clicks)

    def test_search_already_counting_down_is_not_pressed_again(self):
        # 「探查開著 就 壓制 吸收 召集」.
        bar = _Bar({1: dict(STANDARD), 2: {}, 3: {}}, searching=True)
        first, searched, rest = self.battle_area(self.collector(bar))
        self.assertTrue(first.completed and rest.completed, (first.message, rest.message))
        self.assertIsNone(searched)
        self.assertEqual(["压制", "吸收", "召集"], bar.presses)

    def test_the_order_constants(self):
        self.assertEqual(("压制", "吸收", "召集"), tuple(a.name for a in BATTLE_ACTIONS))
        self.assertEqual(("吸收", "召集"), tuple(a.name for a in AFTER_SUPPRESS_ACTIONS))
        self.assertEqual(("吸收", "召集", "压制"), tuple(a.name for a in ABSORB_FULL_ACTIONS))


class ToastsInBothClientsTest(_Run):
    """The presses are proven by the game's own toasts, 简中 and 繁中."""

    def _run(self, client):
        bar = _Bar({1: dict(STANDARD), 2: {}, 3: {}})
        collector = self.collector(bar)
        real = SkillExecutionMixin._read_action_feedback.__get__(collector)
        last = {"skill": None}
        seen = []

        def ocr_text(_frame, name, **_kwargs):
            if name == "探查倒计时":
                return "87" if bar.search else ""
            if name.endswith("执行反馈") and last["skill"] == name[: -len("执行反馈")]:
                return TOASTS[client][last["skill"]]
            return ""

        def feedback(action):
            bar.press(action)
            last["skill"] = action.name
            observation = real(action)
            seen.append((action.name, observation.outcome))
            return observation

        collector.vision.ocr_text = ocr_text
        collector.vision.simplify = to_simplified
        collector._read_action_feedback = feedback
        first, searched, rest = self.battle_area(collector)
        self.assertTrue(first.completed, first.message)
        self.assertIsInstance(searched, SearchCountdownSession)
        self.assertTrue(rest.completed, rest.message)
        return bar, seen

    def test_simplified_client(self):
        bar, seen = self._run("简中")
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual(
            [("压制", "success"), ("探查", "success"), ("吸收", "success"), ("召集", "success")],
            seen,
        )

    def test_traditional_client(self):
        bar, seen = self._run("繁中")
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual(
            [("压制", "success"), ("探查", "success"), ("吸收", "success"), ("召集", "success")],
            seen,
        )


class AnySlotOfOneGroupTest(_Run):
    """「只要技能欄這四個技能有在同一個tab裡面就好 不用照順序排」."""

    MIXED = {"search": "召集", "absorb": "压制", "summon": "探查", "subdue": "吸收"}

    def test_the_group_on_screen_in_another_order_is_used_as_it_is(self):
        bar = _Bar({1: dict(self.MIXED), 2: {}, 3: {}})
        collector = self.collector(bar)
        first, searched, rest = self.battle_area(collector)
        self.assertTrue(first.completed, first.message)
        self.assertIsInstance(searched, SearchCountdownSession)
        self.assertTrue(rest.completed, rest.message)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)
        self.assertEqual([], bar.group_clicks)  # no flipping through the groups
        self.assertEqual(
            {"召集": "search", "压制": "absorb", "探查": "summon", "吸收": "subdue"},
            collector._placement,
        )

    def test_four_in_another_order_in_group_two_are_found_there(self):
        bar = _Bar({1: dict(PLAYER_GROUP_ONE), 2: dict(self.MIXED), 3: {}})
        collector = self.collector(bar)
        first, _searched, rest = self.battle_area(collector)
        self.assertTrue(first.completed and rest.completed, (first.message, rest.message))
        self.assertEqual([2], bar.group_clicks)
        self.assertEqual(["压制", "探查", "吸收", "召集"], bar.presses)

    def test_a_skill_in_no_group_still_stops_and_says_one_group_any_slot(self):
        from src.tasks.map_trade.skill_layout import SkillLayoutWrong

        no_suppress = dict(self.MIXED, absorb="制作装备")
        bar = _Bar({1: dict(no_suppress), 2: {}, 3: {}})
        collector = self.collector(bar)
        with self.assertRaises(SkillLayoutWrong) as caught:
            collector._suppress_first(CARD, BATTLE)
        message = str(caught.exception)
        self.assertNotIn("压制", bar.presses)
        self.assertIn("压制", message)
        self.assertIn("同一组技能栏里（哪一格都可以）", message)
        self.assertNotIn("1→4", message)


class CollectorOrderTest(unittest.TestCase):
    """The collector's own calls on a card: 安全区 探查 -> 吸收; each battle area
    压制 -> 探查 -> 吸收/召集; with 吸收's count read full, 吸收 is judged
    first and 压制 goes last (no 压制 spent on a day already used up)."""

    def _run(self, *, full_on=()):
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 5, 12, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            events = []
            task = SimpleNamespace(
                config={"卡带单步重试次数": 1},
                log_warning=lambda *_a: None,
                info_set=lambda *_a: None,
            )
            where = {"key": None}

            def advance(card_id, current, target):
                where["key"] = target.key
                return NavigationResult(True, ScreenState.SANDBOX)

            navigator = SimpleNamespace(
                select_collection_card=lambda card_id, **_k: CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.ENTERED,
                    NavigationResult(True, ScreenState.SANDBOX),
                ),
                current_collection_target=lambda _card: where["key"],
                prepare_collection_main_area=lambda card_id, **_k: NavigationResult(
                    True, ScreenState.SANDBOX
                ),
                advance_collection_map=advance,
                open_story_quick_switcher_from_sandbox=lambda **_k: NavigationResult(
                    True, ScreenState.CARD_MENU
                ),
                inspect_collection_card_completion=lambda card_id: CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.VISUALLY_COMPLETE,
                    NavigationResult(True, ScreenState.CARD_MENU),
                ),
            )
            collector = Collector(task, object(), navigator, progress)

            def absorb_used_up(*, card_id, map_role):
                # What _absorb_used_up keeps: a steady 吸收 count before the map.
                collector._map_absorb_count = (21, 21) if map_role.value in full_on else (20, 21)
                return None

            collector._absorb_used_up = absorb_used_up
            collector._ensure_search = lambda map_role: (
                events.append((map_role.value, "探查"))
                or SearchCountdownSession((0.1, 0.2, 0.3, 0.4), 87)
            )
            collector._verify_search_countdown = lambda _value: True

            def use_actions(actions, *, card_id, map_role):
                events.append((map_role.value, *(action.name for action in actions)))
                for action in actions:
                    progress.arm_action(card_id, map_role, action.name, baseline=(1, 30))
                    progress.mark_action_local_done(card_id, map_role, action.name, pending=False)
                return SkillExecutionResult(True)

            collector._use_actions = use_actions
            from unittest import mock

            from tests.test_map_trade_collector import CARD_BY_ID

            with mock.patch(
                "src.tasks.map_trade.collector.COLLECTABLE_CARDS", (CARD_BY_ID["Q_sp1"],)
            ):
                result = collector.run()
        self.assertTrue(result.success, result.message)
        return events

    def test_battle_areas_press_suppress_first(self):
        self.assertEqual(
            [
                ("main_area", "探查"),
                ("main_area", "吸收"),
                ("battle_area_1", "压制"),
                ("battle_area_1", "探查"),
                ("battle_area_1", "吸收", "召集"),
                ("battle_area_2", "压制"),
                ("battle_area_2", "探查"),
                ("battle_area_2", "吸收", "召集"),
            ],
            self._run(),
        )

    def test_a_full_absorb_count_judges_absorb_before_suppress(self):
        self.assertEqual(
            [
                ("main_area", "探查"),
                ("main_area", "吸收"),
                ("battle_area_1", "压制"),
                ("battle_area_1", "探查"),
                ("battle_area_1", "吸收", "召集"),
                ("battle_area_2", "探查"),
                ("battle_area_2", "吸收", "召集", "压制"),
            ],
            self._run(full_on=("battle_area_2",)),
        )


if __name__ == "__main__":
    unittest.main()
