"""A target whose teleport page shows no usable circle is not tried again by
艾琳 (player via Leo 2026-12-05, 简中: 「每张图进去吸完第一面就在传送阵卡半天，
一直艾琳→传送阵」).  The page was read; the trip back to town reads the same
page again, and so would the card's retry at the end of the run.  The card is
skipped at once with the 「疑似未开齐地图传送阵」 words, and the 问题摘要 keeps
the page as it was (the player's report had only a 285 px thumbnail of it).

Other failures still go back by 艾琳 once, as before (Leo 2026-11-11)."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SkillExecutionResult
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.navigator_sandbox import circles_not_open_message
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from tests.helpers.map_trade import _seed_action_records

ENTERED = CollectionCardSelectionResult(
    CollectionCardSelectionOutcome.ENTERED, NavigationResult(True, ScreenState.SANDBOX)
)
PAGE_FRAME = object()
FIELD_FRAME = object()


class NoCircleNoTownRetryTest(unittest.TestCase):
    def _run(self, failure_message, card_id="Q_cp2"):
        card = CARD_BY_ID[card_id]
        events = []
        noted = []
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 5, 21, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            task = SimpleNamespace(
                config={"卡带单步重试次数": 2},
                log_warning=lambda message, *_a, **_k: events.append(("warn", message)),
                info_set=lambda *_a: None,
                capture_frame=lambda: FIELD_FRAME,
            )
            navigator = SimpleNamespace(no_circle_frame=None)

            def advance(card_id, current, target):
                events.append(("go", target.key))
                if target.key == card.targets[1].key:
                    if CIRCLES_NOT_OPEN_WORDS in failure_message:
                        navigator.no_circle_frame = (card_id, PAGE_FRAME)
                    return NavigationResult(False, ScreenState.SANDBOX, failure_message)
                return NavigationResult(True, ScreenState.SANDBOX)

            def use_actions(actions, *, card_id, map_role):
                _seed_action_records(progress, card_id, map_role.value)
                return SkillExecutionResult(True)

            navigator.select_collection_card = lambda card_id, **_k: ENTERED
            navigator.current_collection_target = lambda _card: None
            navigator.prepare_collection_main_area = lambda card_id, **_k: (
                events.append(("town",)) or NavigationResult(True, ScreenState.SANDBOX)
            )
            navigator.advance_collection_map = advance
            navigator.open_story_quick_switcher_from_sandbox = lambda **_k: NavigationResult(
                True, ScreenState.CARD_MENU
            )
            navigator.inspect_collection_card_completion = lambda card_id: NavigationResult(
                False, ScreenState.CARD_MENU, "未同时确认吸取与压制完成"
            )
            navigator.return_home = lambda: NavigationResult(True, ScreenState.HOME)
            collector = Collector(task, object(), navigator, progress)
            collector._absorb_used_up = lambda **_k: None
            collector._ensure_search = lambda **_k: None
            collector._use_actions = use_actions
            collector._suppress_first = lambda *_a, **_k: SkillExecutionResult(True)
            with (
                patch("src.tasks.map_trade.collector.COLLECTABLE_CARDS", (card,)),
                patch(
                    "src.tasks.problem_report.note_skip",
                    lambda _task, frame, note="": noted.append(frame),
                ),
            ):
                result = collector.run()
        return collector, result, events, noted

    def test_no_usable_circle_skips_the_card_without_going_back_by_town(self):
        collector, result, events, noted = self._run(circles_not_open_message("废墟地道（前段）"))
        # Once to the circle-less map, no trip to town (艾琳) and no second try.
        self.assertEqual(1, events.count(("go", CARD_BY_ID["Q_cp2"].targets[1].key)), events)
        # The only town trip is the card's start (not on its first map yet).
        self.assertEqual(1, events.count(("town",)), events)
        self.assertIn("Q_cp2", collector._no_retry_cards)
        self.assertFalse(result.success)
        warns = [event[1] for event in events if event[0] == "warn"]
        self.assertTrue(any("疑似未开齐地图传送阵" in message for message in warns), warns)
        self.assertFalse(any("回艾琳重来后" in message for message in warns), warns)

    def test_the_problem_summary_keeps_the_page_not_the_field(self):
        _collector, _result, _events, noted = self._run(circles_not_open_message("废墟地道（前段）"))
        self.assertEqual([PAGE_FRAME], noted[:1])

    def test_other_failures_still_go_back_by_town_once(self):
        collector, _result, events, noted = self._run("箱庭大地图选择传送阵后未确认目的地按钮，已停止等待交互")
        self.assertEqual(2, events.count(("town",)), events)  # start + 艾琳 once
        self.assertEqual(2, events.count(("go", CARD_BY_ID["Q_cp2"].targets[1].key)), events)
        self.assertIn("Q_cp2", collector._no_retry_cards)  # same map failed after 艾琳
        self.assertEqual([FIELD_FRAME], noted[:1])

    def test_traditional_message_is_the_same_words(self):
        # The words are written by the tool (简体) and only shown translated in
        # the 繁中 UI; the check reads the tool's own words in both clients.
        from src.ui.traditional import to_traditional

        message = circles_not_open_message("廢墟地道（前段）")
        self.assertIn(CIRCLES_NOT_OPEN_WORDS, message)
        self.assertNotEqual(message, to_traditional(message))


CIRCLES_NOT_OPEN_WORDS = "疑似未开齐地图传送阵"


if __name__ == "__main__":
    unittest.main()
