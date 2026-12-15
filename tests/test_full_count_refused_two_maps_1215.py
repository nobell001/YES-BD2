"""Player 2026-12-15 (v0.5.47, 2560x1600 150%, 1920x1080 window, 简中):
「我次数用完了他还在跑」, 首页 showed 「吸收 24/20」「召集 15/14」.

The 问题摘要 shows 吸收 read 20/20 on every map of 第12、13章 (第13章 run
twice) and 第14章: each press got 「次数没变（还是 20/20），游戏也没有显示提示，
不能确定有没有按到；次数读到满也不算今天用完」.  第13章 is the snow card
(SNOW_CARD_IDS): its grey icon reads bright now and then, so neither
per-map proof could hold (E1 needs a steady grey 吸收, E2 a steady bright
one), and nothing carried what one map showed to the next.  Only 第14章's
steady grey icon ended the day.  Each unproven press also stayed a
reservation on top of the full count, hence 24/20.

Now the same refusal (steady full count before and after, no +1, no success
toast) on two map visits is the day used up, and the refused press no longer
counts.  A press the game takes in between clears it (Leo 2026-10-28
「除非你確定跑圖次數已經確實滿了」: a misread full count still never stops the
run).
"""

import unittest

from src.tasks.map_trade.action_icons import ActionIconDetection, ActionIconState
from src.tasks.map_trade.collector_constants import ABSORB_ACTION, SkillFeedbackObservation
from src.tasks.map_trade.models import CollectionMapRole, MatchResult

from tests.test_map_count_never_blocks import AVAILABLE, CARD, _collector, _Game

SNOW_CARD = "Q_sp13"
SEARCH_TOAST_CN = "在240秒内确认隐藏物品的位置"
SEARCH_TOAST_TW = "在240秒內確認隱藏物品的位置"


class _SnowGame(_Game):
    """吸收 on snow: before the press it reads bright; once the game has
    refused it, the bar flickers between bright and grey (never two looks in
    a row the same), as on the player's 第13章 maps."""

    def __init__(self, reads, takes=None, *, toast=None):
        super().__init__({"吸收": AVAILABLE}, {"吸收": list(reads)}, dict(takes or {}))
        self.toast = toast
        self.pressed = False

    def detect(self, frame, icon):
        if icon.name == "吸收" and self.pressed and not self.takes.get("吸收"):
            self.flicker = not getattr(self, "flicker", False)
            state = AVAILABLE if self.flicker else ActionIconState.USED
            return ActionIconDetection(
                state,
                MatchResult(0.98, (100, 100), (40, 40), pixel_score=0.95, zncc_score=0.90),
                1.0 if state is AVAILABLE else 0.65,
                stable=True,
                sample_count=1,
            )
        return super().detect(frame, icon)

    def press(self, action):
        self.pressed = True
        observed = super().press(action)
        if self.toast and observed.outcome is None:
            # Another skill's toast still showing: no word on this press.
            return SkillFeedbackObservation(self.toast, None, 0.0)
        return observed


def _visit(collector, game, card_id=SNOW_CARD, role=CollectionMapRole.MAIN_AREA):
    """One map visit with ``game`` as the screen."""
    collector.action_icons.detect = game.detect
    collector._read_action_feedback = game.press

    def read_count(action, *_a, **_k):
        value = game.read(action.name)
        collector._last_count_window_stable = value is not None
        return value

    collector._read_count_window = read_count
    collector._read_count_again = lambda action: game.read_again(action.name)
    return collector._use_actions((ABSORB_ACTION,), card_id=card_id, map_role=role)


class FullCountRefusedOnTwoMapsTest(unittest.TestCase):
    def _two_visits(self, toast=None):
        first = _SnowGame([(20, 20)], toast=toast)
        collector = _collector(first)
        one = _visit(collector, first, role=CollectionMapRole.BATTLE_AREA_2)
        second = _SnowGame([(20, 20)], toast=toast)
        two = _visit(collector, second, role=CollectionMapRole.BATTLE_AREA_1)
        return collector, first, one, second, two

    def test_the_second_map_refusing_a_full_count_ends_the_day(self):
        collector, first, one, second, two = self._two_visits()
        self.assertEqual(["吸收"], first.presses)
        self.assertFalse(one.depleted)  # one map alone proves nothing
        self.assertEqual(["吸收"], second.presses)
        self.assertTrue(two.depleted)
        self.assertIn("吸收今日已用完", two.message)
        self.assertIn("20/20", two.message)

    def test_the_refused_presses_do_not_count_past_the_limit(self):
        collector, *_ = self._two_visits()
        self.assertEqual(20, collector.progress.effective_daily_counts()["吸收"])
        for role in (CollectionMapRole.BATTLE_AREA_2, CollectionMapRole.BATTLE_AREA_1):
            record = collector.progress.get_action_record(SNOW_CARD, role, "吸收")
            self.assertEqual("void", record["state"])

    def test_another_skills_toast_simplified_chinese_client(self):
        *_, two = self._two_visits(toast=SEARCH_TOAST_CN)
        self.assertTrue(two.depleted)

    def test_another_skills_toast_traditional_chinese_client(self):
        *_, two = self._two_visits(toast=SEARCH_TOAST_TW)
        self.assertTrue(two.depleted)

    def test_the_same_map_visited_again_counts_as_a_second_visit(self):
        # The player's 第13章 战斗区域2 twice (the card's retry).
        first = _SnowGame([(20, 20)])
        collector = _collector(first)
        _visit(collector, first, role=CollectionMapRole.BATTLE_AREA_2)
        again = _SnowGame([(20, 20)])
        result = _visit(collector, again, role=CollectionMapRole.BATTLE_AREA_2)
        self.assertTrue(result.depleted)


class MisreadFullCountStillRunsTest(unittest.TestCase):
    """Leo 2026-10-28: a count read full while uses are left never stops 跑图."""

    def test_a_press_the_game_takes_in_between_starts_again(self):
        first = _SnowGame([(20, 20)])
        collector = _collector(first)
        _visit(collector, first, role=CollectionMapRole.BATTLE_AREA_2)
        # Misread 20/20 (really 19/20): the game takes this press.
        taken = _Game({"吸收": AVAILABLE}, {"吸收": [(20, 20)]}, {"吸收": True})
        result = _visit(collector, taken, card_id=CARD, role=CollectionMapRole.MAIN_AREA)
        self.assertFalse(result.depleted)
        third = _SnowGame([(20, 20)])
        result = _visit(collector, third, role=CollectionMapRole.BATTLE_AREA_1)
        self.assertFalse(result.depleted)

    def test_a_count_not_read_steadily_is_not_counted(self):
        first = _SnowGame([(20, 20)])
        collector = _collector(first)
        _visit(collector, first, role=CollectionMapRole.BATTLE_AREA_2)
        second = _SnowGame([(20, 20)])
        collector.action_icons.detect = second.detect
        collector._read_action_feedback = second.press

        def unsteady(action, *_a, **_k):
            collector._last_count_window_stable = False
            return second.read(action.name)

        collector._read_count_window = unsteady
        collector._read_count_again = lambda action: second.read_again(action.name)
        result = collector._use_actions(
            (ABSORB_ACTION,), card_id=SNOW_CARD, map_role=CollectionMapRole.BATTLE_AREA_1
        )
        self.assertFalse(result.depleted)

    def test_a_different_full_count_on_the_second_map_starts_again(self):
        # 20/20 then 21/21: one of the two reads is wrong.
        first = _SnowGame([(20, 20)])
        collector = _collector(first)
        _visit(collector, first, role=CollectionMapRole.BATTLE_AREA_2)
        second = _SnowGame([(21, 21)])
        result = _visit(collector, second, role=CollectionMapRole.BATTLE_AREA_1)
        self.assertFalse(result.depleted)


class TallyNeverPassesTheLimitTest(unittest.TestCase):
    def test_unsettled_presses_on_a_full_count_are_not_shown_past_it(self):
        collector = _collector(_Game({}, {}, {}))
        progress = collector.progress
        progress.state.observed_limits["吸收"] = 20
        progress.state.observed_counts["吸收"] = (20, 20)
        for role in (CollectionMapRole.MAIN_AREA, CollectionMapRole.BATTLE_AREA_1):
            progress.arm_action(SNOW_CARD, role, "吸收", baseline=(20, 20))
        self.assertEqual(20, progress.effective_daily_counts()["吸收"])


if __name__ == "__main__":
    unittest.main()
