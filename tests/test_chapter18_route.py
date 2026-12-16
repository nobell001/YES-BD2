"""Chapter 18 route (Leo 2026-10-10): "艾琳到安全區 走到戰鬥一 傳送到戰鬥二",
"戰鬥二開始就 傳送到戰鬥一 然後 傳回艾琳", "在其他地方就 先傳回艾琳".

The safe area 科库托斯暗黑神殿 has no teleport circle; its 科库托斯圣域 exit
is walked.  The battle maps are the two that hold resources."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.tasks.map_trade.models import (
    CARD_BY_ID,
    RESTART_NAV_ENTRIES,
    TOWN_NAV_ENTRIES,
    WALK_LABEL_EDGES,
    CollectionMapRole,
    NavigationResult,
    ScreenState,
)
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_sandbox import (
    CIRCLES_NOT_OPEN,
    STORY_NOT_CLEARED,
    circles_not_open_message,
    story_not_cleared_failure,
)

# Modules, not classes: imported test classes would run twice.
from tests import test_map_trade_collector as collector_tests
from tests import test_map_trade_navigator as navigator_tests

CARD = CARD_BY_ID["Q_sp18"]


class Chapter18TargetsTest(unittest.TestCase):
    def test_safe_area_then_the_two_battle_maps_with_resources(self):
        self.assertEqual(
            [
                (CollectionMapRole.MAIN_AREA, "科库托斯暗黑神殿"),
                (CollectionMapRole.BATTLE_AREA_1, "科库托斯圣域"),
                (CollectionMapRole.BATTLE_AREA_2, "第一记忆空间"),
            ],
            [(target.role, target.title) for target in CARD.targets],
        )

    def test_airin_for_the_way_back_and_for_restarts(self):
        self.assertEqual("艾琳", TOWN_NAV_ENTRIES["Q_sp18"])
        self.assertEqual("艾琳", RESTART_NAV_ENTRIES["Q_sp18"])
        self.assertIn(("Q_sp18", "main_area", "battle_area_1"), WALK_LABEL_EDGES)
        # 圣域 -> 第一记忆空间 and back are teleports.
        self.assertNotIn(("Q_sp18", "battle_area_1", "battle_area_2"), WALK_LABEL_EDGES)
        self.assertNotIn(("Q_sp18", "battle_area_2", "battle_area_1"), WALK_LABEL_EDGES)


class Chapter18MovesTest(unittest.TestCase):
    def _navigator(self, calls):
        navigator = Navigator(SimpleNamespace(), SimpleNamespace())
        navigator._status = lambda *_args: None
        navigator._walk_to_collection_map = lambda card, here, there: (
            calls.append(("walk", here.key, there.key))
            or NavigationResult(True, ScreenState.SANDBOX, there.title)
        )
        navigator._travel_via_nav_menu = lambda *entries: (
            calls.append(("menu", *entries)) or entries[0]
        )
        navigator._open_teleport_map_anywhere = lambda *_args: (
            calls.append(("teleport-map",))
            or NavigationResult(False, ScreenState.SANDBOX, "停")
        )
        return navigator

    def test_safe_area_walks_into_the_sanctum(self):
        calls = []
        main, sanctum, _memory = CARD.targets

        result = self._navigator(calls).advance_collection_map(CARD.card_id, main, sanctum)

        self.assertTrue(result.success)
        self.assertEqual([("walk", "main_area", "battle_area_1")], calls)

    def test_battle_maps_teleport_both_ways(self):
        _main, sanctum, memory = CARD.targets
        for here, there in ((sanctum, memory), (memory, sanctum)):
            with self.subTest(here=here.title):
                calls = []
                self._navigator(calls).advance_collection_map(CARD.card_id, here, there)
                self.assertEqual([("teleport-map",)], calls)

    def test_sanctum_goes_back_by_airin(self):
        calls = []
        main, sanctum, _memory = CARD.targets
        navigator = self._navigator(calls)
        navigator.current_collection_target = lambda _card: main.key

        result = navigator.advance_collection_map(CARD.card_id, sanctum, main)

        self.assertTrue(result.success)
        self.assertEqual([("menu", "艾琳")], calls)

    def test_restart_goes_to_airin_first(self):
        calls = []
        navigator = self._navigator(calls)
        navigator.ensure_small_minimap = lambda: True
        navigator.current_collection_target = lambda _card: CARD.targets[0].key

        result = navigator.prepare_collection_main_area(CARD.card_id, via_hunting_ground=True)

        self.assertTrue(result.success)
        self.assertEqual([("menu", "艾琳")], calls)

    def test_airin_trip_is_the_town_without_reading_the_map(self):
        # Player v0.2.31 2026-11-05: 回主城失败 after the 艾琳 trip; Leo
        # 「你傳到艾琳就一定在神殿 然後就可以繼續跑圖了」.
        main, sanctum, _memory = CARD.targets
        for call in (
            lambda nav: nav.prepare_collection_main_area(CARD.card_id, via_hunting_ground=True),
            lambda nav: nav.advance_collection_map(CARD.card_id, sanctum, main),
        ):
            calls = []
            navigator = self._navigator(calls)
            navigator.ensure_small_minimap = lambda: True
            navigator.current_collection_target = lambda _card: (
                calls.append(("read-map",)) or None
            )
            result = call(navigator)
            self.assertTrue(result.success, result.message)
            self.assertEqual([("menu", "艾琳")], calls)

    def test_failed_airin_trip_is_named_in_the_failure(self):
        calls = []
        navigator = self._navigator(calls)
        navigator.ensure_small_minimap = lambda: True

        def no_menu(*entries):
            calls.append(("menu", *entries))
            navigator._nav_failure = "≡菜单里没读到艾琳，读到：旅馆"
            return None

        navigator._travel_via_nav_menu = no_menu
        navigator._click_sandbox_teleport_interaction = lambda: False

        result = navigator.prepare_collection_main_area(CARD.card_id, via_hunting_ground=True)

        self.assertFalse(result.success)
        self.assertIn("之前经≡选单的艾琳没传出去：≡菜单里没读到艾琳，读到：旅馆", result.message)

    def _no_erin(self, navigator, calls, why):
        def no_menu(*entries):
            calls.append(("menu", *entries))
            navigator._nav_failure = why
            return None

        navigator._travel_via_nav_menu = no_menu

    def test_no_erin_back_to_the_temple_says_story_not_cleared(self):
        # YES-BD2 #137 (v0.5.50 4K, 2026-12-16): the ≡ menu read 「旅馆酒馆
        # 招募 商店」, then the teleport page of 暗黑神殿 (never a circle) said
        # 「没有已激活的魔法阵」 and 「疑似未开齐地图传送阵」 was reported.
        # Leo 「這張是傳艾琳 那是不是要改描述」: the 艾琳 cause is the message,
        # and the teleport page is not opened at all.
        main, sanctum, _memory = CARD.targets
        calls = []
        navigator = self._navigator(calls)
        self._no_erin(navigator, calls, story_not_cleared_failure("00112 z 旅馆酒馆 招募 商店"))

        result = navigator.advance_collection_map(CARD.card_id, sanctum, main)

        self.assertFalse(result.success)
        self.assertEqual([("menu", "艾琳")], calls)
        self.assertIn(STORY_NOT_CLEARED, result.message)
        self.assertNotIn(CIRCLES_NOT_OPEN, result.message)
        self.assertIn("科库托斯暗黑神殿本来就没有传送阵", result.message)

    def test_other_erin_failure_back_to_the_temple_skips_the_teleport_page(self):
        main, sanctum, _memory = CARD.targets
        calls = []
        navigator = self._navigator(calls)
        self._no_erin(navigator, calls, "点了≡菜单的艾琳没有反应")

        result = navigator.advance_collection_map(CARD.card_id, sanctum, main)

        self.assertFalse(result.success)
        self.assertEqual([("menu", "艾琳")], calls)
        self.assertIn("经≡选单的艾琳没传出去：点了≡菜单的艾琳没有反应", result.message)

    def test_town_with_a_circle_still_tries_the_teleport_page_after_erin(self):
        # 第14章's town has a circle: the teleport page stays the fallback,
        # and a missing 艾琳 still leads its failure.
        card = CARD_BY_ID["Q_sp14"]
        town, left, _middle = card.targets
        calls = []
        navigator = self._navigator(calls)
        self._no_erin(navigator, calls, story_not_cleared_failure("旅馆 商店"))
        navigator._open_teleport_map_anywhere = lambda *_args: (
            calls.append(("teleport-map",))
            or NavigationResult(False, ScreenState.SANDBOX, circles_not_open_message(town.title))
        )

        result = navigator.advance_collection_map(card.card_id, left, town)

        self.assertFalse(result.success)
        self.assertEqual([("menu", "艾琳"), ("teleport-map",)], calls)
        self.assertTrue(result.message.startswith(STORY_NOT_CLEARED), result.message)
        self.assertIn(CIRCLES_NOT_OPEN, result.message)

    def test_covered_sanctum_label_uses_its_known_place(self):
        # The 4K clone clicked (525, 296) on the 1080p area map (10-10).
        main, sanctum, _memory = CARD.targets
        navigator, clicks = navigator_tests.WalkToCollectionMapTest._navigator(
            None, ["安全科库托斯暗黑神殿", "战斗Ⅰ科库托斯圣域"], [""]
        )
        navigator._exit_label_points = lambda _frame, _target: []

        with patch("src.tasks.map_trade.navigator_sandbox.WALK_LABEL_READ_TIMEOUT", 0.0):
            result = navigator._walk_to_collection_map(CARD, main, sanctum)

        self.assertTrue(result.success)
        self.assertEqual([(525, 296)], clicks)


class Chapter18RouteTest(unittest.TestCase):
    def _run(self, here):
        return collector_tests.CollectionRouteTest._run(None, here, card_id="Q_sp18")

    def test_from_the_safe_area_forward(self):
        self.assertEqual(
            [
                ("collect", "main_area"),
                ("go", "main_area", "battle_area_1"),
                ("collect", "battle_area_1"),
                ("go", "battle_area_1", "battle_area_2"),
                ("collect", "battle_area_2"),
            ],
            self._run("main_area"),
        )

    def test_from_the_second_battle_map_back_to_airin(self):
        self.assertEqual(
            [
                ("collect", "battle_area_2"),
                ("go", "battle_area_2", "battle_area_1"),
                ("collect", "battle_area_1"),
                ("go", "battle_area_1", "main_area"),
                ("collect", "main_area"),
            ],
            self._run("battle_area_2"),
        )

    def test_anywhere_else_airin_first(self):
        for here in ("battle_area_1", None):
            with self.subTest(here=here):
                events = self._run(here)
                self.assertEqual(("hunting",), events[0])
                self.assertEqual(
                    ["main_area", "battle_area_1", "battle_area_2"],
                    [event[1] for event in events if event[0] == "collect"],
                )


if __name__ == "__main__":
    unittest.main()
