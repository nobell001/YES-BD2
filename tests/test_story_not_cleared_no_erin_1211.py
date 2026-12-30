"""A ≡ menu that was read but lists no 艾琳 tells the player to clear the
chapter's story (Leo 2026-12-11: 「我覺得改成只要沒有讀到艾琳就提示用戶要通關」).

Player v0.5.39 (4K 200% fullscreen, no clone, 简中) 2026-12-11: 每周跑图 第12章
「回主城失败」 after the F hand, the area map's circle and the ≡ trip all
failed; the menu read 「7000 旅馆 到达 2 商店 酒馆 招募 探索告示板」.  Chapters
11-20 have no 狩猎场 at all (souseha pack data), so 艾琳 is the ≡ way back,
and she shows only once the chapter's story is cleared (Leo 2026-12-06, 第18章).

The words lead the failure message, the card's skip note and the 当前阶段
line, like 「疑似未开齐地图传送阵」, and the card is not retried at the end
of the run (the menu reads the same).  A menu that read nothing, or a trip
that never asked for 艾琳, keeps its old message.  Both clients: the tool's
OCR rewrites 繁中 rows (旅館/酒館) to the 简中 words before they are read.
"""

import tempfile
import unittest
from datetime import datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.utils import player_fix
from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import SkillExecutionResult
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_sandbox import (
    STORY_NOT_CLEARED,
    story_not_cleared_failure,
)
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.utils import game_text
from src.utils.press_confirm import press_and_confirm

# The player's ≡ read, box by box (简中 client).
PLAYER_MENU_CN = ("7000", "旅馆", "到达 2", "商店", "酒馆", "招募", "探索告示板")
# The same menu in the 繁中 client, as the OCR reads it before the rewrite.
PLAYER_MENU_TW = ("7000", "旅館", "到達 2", "商店", "酒館", "招募", "探索告示板")


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _navigator(menu, *, traditional=False):
    clock = FakeClock()
    presses = []

    def boxes(_frame, name, *_a, **_k):
        if name != "导航菜单" or "row" in presses:
            return []
        return [
            SimpleNamespace(
                name=game_text.to_tool_text(text, traditional),
                x=300,
                y=100 + 60 * row,
                width=80,
                height=30,
            )
            for row, text in enumerate(menu)
        ]

    vision = SimpleNamespace(
        capture=lambda: np.zeros((1080, 1920, 3), np.uint8),
        ocr_boxes=boxes,
        ocr_text=lambda *_a, **_k: "",
        simplify=lambda value: value,
        click_template=lambda *_a, **_k: presses.append("≡") or True,
        click_client=lambda *_a, **_k: presses.append("row"),
    )
    logs = []
    task = SimpleNamespace(
        sleep=clock.sleep,
        info_set=lambda *_a: None,
        log_info=logs.append,
        log_warning=logs.append,
    )
    navigator = Navigator(task, vision)
    navigator._confirm_travel = lambda: "moving"
    navigator._wait_for_field_hud = lambda **_k: SimpleNamespace(success=True)
    navigator._wait_auto_move_finished = lambda _timeout: "done"
    navigator._loading_timeout = lambda: 1.0
    return navigator, presses, clock


def _travel(navigator, clock, *entries):
    with patch("src.tasks.map_trade.navigator_sandbox.monotonic", clock), patch(
        "src.tasks.map_trade.navigator_sandbox.press_and_confirm",
        partial(press_and_confirm, clock=clock),
    ):
        return navigator._travel_via_nav_menu(*entries)


class NavMenuWithoutErinTest(unittest.TestCase):
    def test_player_menu_cn_says_story_not_cleared(self):
        # Before: 「≡菜单里没读到狩猎场、艾琳，读到：7000 旅馆 到达 2 …」 only.
        navigator, presses, clock = _navigator(PLAYER_MENU_CN)

        self.assertIsNone(_travel(navigator, clock, "狩猎场", "艾琳"))
        self.assertTrue(navigator._nav_failure.startswith(STORY_NOT_CLEARED), navigator._nav_failure)
        self.assertIn("没有艾琳", navigator._nav_failure)
        self.assertIn("读到：7000 旅馆", navigator._nav_failure)
        self.assertEqual(["≡"], presses)  # an open menu is not pressed again

    def test_player_menu_tw_says_story_not_cleared(self):
        navigator, _presses, clock = _navigator(PLAYER_MENU_TW, traditional=True)

        self.assertIsNone(_travel(navigator, clock, "狩猎场", "艾琳"))
        self.assertTrue(navigator._nav_failure.startswith(STORY_NOT_CLEARED), navigator._nav_failure)
        self.assertIn("旅馆", navigator._nav_failure)  # rows read in the tool's words

    def test_erin_alone_wanted_says_it_too(self):
        # 第14/15/18章 and the event cards ask the menu for 艾琳 only.
        navigator, _presses, clock = _navigator(("旅馆", "酒馆", "招募", "商店"))

        self.assertIsNone(_travel(navigator, clock, "艾琳"))
        self.assertTrue(navigator._nav_failure.startswith(STORY_NOT_CLEARED))

    def test_menu_with_erin_still_travels(self):
        navigator, presses, clock = _navigator(("旅馆", "商店", "艾琳", "探索告示板"))

        self.assertEqual("艾琳", _travel(navigator, clock, "狩猎场", "艾琳"))
        self.assertEqual(["≡", "row"], presses)

    def test_nothing_read_keeps_the_old_words(self):
        # No row read: maybe the menu never opened, not the player's story.
        navigator, _presses, clock = _navigator(())

        self.assertIsNone(_travel(navigator, clock, "狩猎场", "艾琳"))
        self.assertNotIn(STORY_NOT_CLEARED, navigator._nav_failure)
        self.assertIn("什么字都没读到", navigator._nav_failure)

    def test_trip_not_asking_for_erin_keeps_the_old_words(self):
        # 跑商 / 偷窃 trips to 商店 and the like are not about 艾琳.
        navigator, _presses, clock = _navigator(("旅馆", "酒馆", "招募"))

        self.assertIsNone(_travel(navigator, clock, "商店"))
        self.assertNotIn(STORY_NOT_CLEARED, navigator._nav_failure)
        self.assertIn("≡菜单里没读到商店", navigator._nav_failure)


class FailureMessageLeadsTest(unittest.TestCase):
    """The player's step comes first in what the 问题摘要 shows."""

    def test_open_teleport_map_anywhere_leads_with_the_hint(self):
        # Before: 「人不在可用的传送阵上…；走去地图传送门失败（…）；小地图导航也没能去
        # 狩猎场或艾琳（≡菜单里没读到狩猎场、艾琳，读到：…）」.
        navigator, _presses, _clock = _navigator(())
        navigator.open_teleport_map_from_sandbox = lambda: NavigationResult(
            False, ScreenState.SANDBOX, "人不在可用的传送阵上（右下 F 键的手势没变绿）"
        )
        navigator._walk_to_sandbox_teleport_interaction = lambda: NavigationResult(
            False, ScreenState.SANDBOX_MAP, "区域地图上找不到传送阵图标"
        )
        navigator._walk_to_circle_in_view = lambda: None
        navigator._walk_to_circle_neighbour = lambda _card: None

        def no_erin():
            navigator._nav_failure = story_not_cleared_failure("旅馆 商店 酒馆 招募 探索告示板")
            return None

        navigator._travel_to_hunting_ground = no_erin
        result = navigator._open_teleport_map_anywhere(CARD_BY_ID["Q_sp12"])

        self.assertFalse(result.success)
        self.assertTrue(result.message.startswith(STORY_NOT_CLEARED), result.message)
        self.assertIn("人不在可用的传送阵上", result.message)
        self.assertIn("区域地图上找不到传送阵图标", result.message)

    def test_other_nav_failures_keep_their_place(self):
        navigator, _presses, _clock = _navigator(())
        navigator.open_teleport_map_from_sandbox = lambda: NavigationResult(
            False, ScreenState.SANDBOX, "人不在可用的传送阵上"
        )
        navigator._walk_to_sandbox_teleport_interaction = lambda: NavigationResult(
            False, ScreenState.SANDBOX_MAP, "区域地图上找不到传送阵图标"
        )
        navigator._walk_to_circle_in_view = lambda: None
        navigator._walk_to_circle_neighbour = lambda _card: None

        def miss():
            navigator._nav_failure = "没按到小地图的≡按钮：≡按钮的样子和位置都没对上"
            return None

        navigator._travel_to_hunting_ground = miss
        result = navigator._open_teleport_map_anywhere(CARD_BY_ID["Q_sp12"])

        self.assertTrue(result.message.startswith("人不在可用的传送阵上"), result.message)
        self.assertIn("（没按到小地图的≡按钮", result.message)

    def test_npc_trip_failure_leads_when_erin_is_missing(self):
        # 第18章's restart takes 艾琳 first; her missing row now leads.
        navigator, _presses, _clock = _navigator(())
        later = NavigationResult(False, ScreenState.SANDBOX, "人不在可用的传送阵上")
        npc_why = "经≡选单的艾琳没传出去：" + story_not_cleared_failure("旅馆 酒馆 招募 商店")

        result = navigator._with_npc_trip_failure(later, npc_why)

        self.assertTrue(result.message.startswith(STORY_NOT_CLEARED), result.message)
        self.assertIn("人不在可用的传送阵上", result.message)
        # Other NPC failures stay in brackets after the later failure.
        other = navigator._with_npc_trip_failure(later, "经≡选单的艾琳没传出去：点了≡菜单的艾琳没有反应")
        self.assertTrue(other.message.startswith("人不在可用的传送阵上"), other.message)


ENTERED = CollectionCardSelectionResult(
    CollectionCardSelectionOutcome.ENTERED, NavigationResult(True, ScreenState.SANDBOX)
)


class CollectorNoteTest(unittest.TestCase):
    """The card is skipped once, not retried, and the hint leads the note."""

    def _run(self, reset_message):
        card = CARD_BY_ID["Q_sp12"]
        events = []
        stages = []
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 11, 9, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            task = SimpleNamespace(
                config={"卡带单步重试次数": 2},
                log_warning=lambda message, *_a, **_k: events.append(("warn", message)),
                info_set=lambda key, value: stages.append((key, value)),
                capture_frame=lambda: None,
            )
            navigator = SimpleNamespace(no_circle_frame=None)
            navigator.select_collection_card = lambda card_id, **_k: (
                events.append(("enter", card_id)) or ENTERED
            )
            # Standing somewhere that is none of the card's three maps.
            navigator.current_collection_target = lambda _card: None
            navigator.prepare_collection_main_area = lambda card_id, **_k: (
                events.append(("town",))
                or NavigationResult(False, ScreenState.SANDBOX, reset_message)
            )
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
            collector._use_actions = lambda *_a, **_k: SkillExecutionResult(True)
            collector._suppress_first = lambda *_a, **_k: SkillExecutionResult(True)
            with (
                patch("src.tasks.map_trade.collector.COLLECTABLE_CARDS", (card,)),
                patch("src.tasks.problem_report.note_skip", lambda *_a, **_k: None),
            ):
                result = collector.run()
        return result, events, stages

    def test_story_hint_leads_and_card_is_not_retried(self):
        reason = (
            story_not_cleared_failure("7000 旅馆 到达 2 商店 酒馆 招募 探索告示板")
            + "；人不在可用的传送阵上（右下 F 键的手势没变绿）"
        )
        result, events, stages = self._run(reason)

        self.assertFalse(result.success)
        self.assertEqual(1, events.count(("town",)), events)  # no retry at the end
        self.assertTrue(player_fix.strip(result.message).startswith(STORY_NOT_CLEARED), result.message)
        self.assertIn("第12章的≡菜单里没有艾琳", result.message)
        self.assertIn("请先在游戏里通关这章主线", result.message)
        stage = [value for key, value in stages if key == "当前阶段"][-1]
        self.assertTrue(stage.startswith(f"地图采集：{STORY_NOT_CLEARED}"), stage)
        # The lead names its own cards, not every skipped one (YES-BD2 #153).
        self.assertEqual(f"地图采集：{STORY_NOT_CLEARED}（第12章），第12章跳过，没有完成", stage)

    def test_other_town_failures_are_retried_as_before(self):
        result, events, _stages = self._run("人不在可用的传送阵上（右下 F 键的手势没变绿）")

        self.assertFalse(result.success)
        self.assertNotIn(STORY_NOT_CLEARED, result.message)
        self.assertGreaterEqual(events.count(("town",)), 2, events)  # the end-of-run retry


if __name__ == "__main__":
    unittest.main()
