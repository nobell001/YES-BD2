"""活动游戏卡 in 每周跑图 (Leo 2026-10-09): cards, maps, routes; since 12-03\nthey sit in the character tab."""

import unittest
from types import SimpleNamespace

import numpy as np

from src.tasks.map_trade.collector import chapter_filter
from src.tasks.map_trade.models import (
    CARD_BY_ID,
    COLLECTABLE_CARDS,
    EVENT_CARDS,
    EVENT_WALK_EDGES,
    NavigationResult,
    ScreenState,
)
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision
from src.ui.shell.map_page import range_text
from tests.helpers import quick_bar_1203


class EventCardModelTest(unittest.TestCase):
    def test_the_five_permanent_cards_run_after_the_others(self):
        ids = [card.card_id for card in EVENT_CARDS]
        self.assertEqual(["Q_ep1", "Q_ep2", "Q_ep3", "Q_ep5", "Q_ep7"], ids)
        self.assertEqual(ids, [card.card_id for card in COLLECTABLE_CARDS[-5:]])
        for card in EVENT_CARDS:
            self.assertEqual("event", card.category)
            self.assertIs(CARD_BY_ID[card.card_id], card)

    def test_labels_and_range_tokens(self):
        card = CARD_BY_ID["Q_ep2"]
        self.assertEqual("活动卡2", card.label)
        self.assertEqual("E2", card.filter_key)
        self.assertEqual({"E1", "E2", "E3"}, chapter_filter("E1-E3"))
        self.assertEqual({5, "R2", "E7"}, chapter_filter("5,R2,E7"))

    def test_range_text_names_event_cards(self):
        story, character, event = [1, 2], [1], [1, 2, 3, 5, 7]
        self.assertEqual(
            "全部", range_text(story, character, story, character, event, event)
        )
        text = range_text(story, character, story, character, [2, 3, 7], event)
        self.assertEqual("1-2,R1,E2-E3,E7", text)
        self.assertEqual({1, 2, "R1", "E2", "E3", "E7"}, chapter_filter(text))

    def test_area_map_headers_name_one_map(self):
        # Headers as OCR read them on the live frames.
        cases = {
            "Q_ep1": {"安全泳池派对场普通": "main_area", "战斗Ⅰ派对会场角落出现水属性怪物": "battle_area_1"},
            "Q_ep2": {
                "安全雷瓦汀据点普通": "main_area",
                "战斗Ⅰ恶梦之城1出现暗属性怪物": "battle_area_1",
                "战斗Ⅱ恶梦之城2出现暗属性怪物": "battle_area_2",
            },
            "Q_ep3": {"安全海岸沙滩普通": "main_area", "战斗Ⅰ海岸椰林出现暗属性怪物": "battle_area_1"},
            "Q_ep5": {"安全底层居住区普通": "main_area", "战斗Ⅰ第4区出现暗属性怪物": "battle_area_1"},
            "Q_ep7": {
                "安全水上乐园室内泳池普通": "main_area",
                "战斗｜泼水音乐节活动现场出现水属性怪物": "battle_area_1",
            },
        }
        for card_id, headers in cases.items():
            card = CARD_BY_ID[card_id]
            for header, key in headers.items():
                with self.subTest(card=card_id, header=header):
                    self.assertEqual((key,), Navigator._target_keys_in_text(card, header))
        # Splash Queen's other safe page is not its town.
        self.assertEqual(
            (), Navigator._target_keys_in_text(CARD_BY_ID["Q_ep7"], "安全水上乐园物资仓库普通")
        )

    def test_walked_cards_have_both_directions(self):
        for card_id in ("Q_ep1", "Q_ep3", "Q_ep5", "Q_ep7"):
            self.assertIn((card_id, "main_area", "battle_area_1"), EVENT_WALK_EDGES)
            self.assertIn((card_id, "battle_area_1", "main_area"), EVENT_WALK_EDGES)
        self.assertFalse(any(edge[0] == "Q_ep2" for edge in EVENT_WALK_EDGES))


class EventCardsOnTheCharacterTabTest(unittest.TestCase):
    """12-03 game update: the 活动游戏卡 tab is gone and the five event cards
    are character cards 13-17 (live 4K 繁中, the character tab scrolled to
    its end).  Their names, routes and range tokens (E1...) stay."""

    def test_each_event_card_has_its_character_number(self):
        places = {card.card_id: Navigator._bar_place(card) for card in EVENT_CARDS}
        self.assertEqual(
            {
                "Q_ep1": ("character", 13),
                "Q_ep2": ("character", 14),
                "Q_ep3": ("character", 15),
                "Q_ep5": ("character", 16),
                "Q_ep7": ("character", 17),
            },
            places,
        )
        self.assertEqual(("story", 14), Navigator._bar_place(CARD_BY_ID["Q_sp14"]))
        self.assertEqual("角色游戏卡", Navigator._card_category("event")[0])

    def test_an_event_card_is_looked_for_as_its_character_card(self):
        frame = quick_bar_1203.frame("character_end")
        task = SimpleNamespace(
            config={},
            info_set=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
            ocr=lambda **_k: [],
        )
        navigator = Navigator(task, Vision(task))
        navigator.vision.capture = lambda: frame
        navigator._menu_still_confirmed = lambda _category: True
        navigator._ensure_battle_rewards_shown = lambda: None
        asked = []
        badge = SimpleNamespace(
            best=SimpleNamespace(
                number=13,
                result=SimpleNamespace(score=0.99, pixel_score=0.99, zncc_score=0.99),
            ),
            margin=0.2,
            ocr_number=None,
        )

        def badge_search(number):
            asked.append((number, navigator._badge_category))
            return frame, badge

        navigator._wait_for_story_badge_with_scroll = badge_search

        located = navigator._locate_story_card("Q_ep1")

        self.assertNotIsInstance(located, NavigationResult)
        self.assertEqual([(13, "character")], asked)
        self.assertEqual("Q_ep1", located.card.card_id)
        self.assertEqual("character", navigator._menu_confirmed[1])


class EventWalkTest(unittest.TestCase):
    def _navigator(self, open_headers, headers_after_clicks, picker_rows=()):
        clicks = []
        open_headers = iter(open_headers)
        after = iter(headers_after_clicks)
        rows = [
            SimpleNamespace(name=text, x=x - 40, y=y - 15, width=80, height=30)
            for text, (x, y) in picker_rows
        ]
        vision = SimpleNamespace(
            capture=lambda: np.zeros((1080, 1920, 3), np.uint8),
            click_client=lambda point, shape, after_sleep=0: clicks.append(point),
            ocr_boxes=lambda *a, **k: rows,
            simplify=lambda text: text,
        )
        task = SimpleNamespace(operate_click=lambda *a, **k: None, sleep=lambda *a: None)
        navigator = Navigator(task, vision)
        navigator.ensure_small_minimap = lambda: True
        navigator._open_field_map = lambda: next(open_headers)
        navigator._field_map_header = lambda: next(after)
        navigator._close_field_map = lambda: None
        navigator._wait_for_field_hud = lambda **k: NavigationResult(True, ScreenState.SANDBOX)
        navigator._wait_resuming_walk = lambda timeout: None
        navigator._loading_timeout = lambda: 1.0
        return navigator, clicks

    def test_the_picker_row_starts_the_walk(self):
        # Beachside Angels from 艾琳: the battle ring opens 战斗区 / 战斗区.
        card = CARD_BY_ID["Q_ep3"]
        navigator, clicks = self._navigator(
            ["安全海岸沙滩普通", "战斗Ⅰ海岸椰林"],
            ["安全海岸沙滩普通", ""],
            picker_rows=(("战斗区", (584, 608)), ("战斗区", (584, 670))),
        )
        result = navigator._walk_to_collection_map(card, card.targets[0], card.targets[1])
        self.assertTrue(result.success, result.message)
        self.assertEqual([(733, 689), (584, 608)], clicks)

    def test_an_exit_that_does_not_react_retries_from_erin(self):
        card = CARD_BY_ID["Q_ep1"]
        travelled = []
        navigator, clicks = self._navigator(
            ["安全泳池派对场", "安全泳池派对场", "战斗Ⅰ派对会场角落"],
            ["安全泳池派对场", ""],
        )
        navigator._travel_via_nav_menu = lambda *entries: travelled.append(entries) or entries[0]
        result = navigator._walk_to_collection_map(card, card.targets[0], card.targets[1])
        self.assertTrue(result.success, result.message)
        self.assertEqual([("艾琳",)], travelled)
        self.assertEqual([(682, 392), (682, 392)], clicks)

    def _ep7_with_question(self, confirmed):
        # Player 2026-10-17 (v0.1.44): the exit click opens the 自动移动
        # question; the header stays readable above it.
        card = CARD_BY_ID["Q_ep7"]
        here = card.targets[0].title
        navigator, clicks = self._navigator([here, "战斗Ⅰ" + card.targets[1].title], [here, here, ""])
        asked = iter([True, False])
        navigator._walk_text = lambda frame: "是否自动移动前往所选目的地" if next(asked, False) else ""
        pressed, cancelled = [], []
        navigator._click_sandbox_navigation_destination_confirmation = (
            lambda frame: pressed.append(1) or confirmed
        )
        navigator._cancel_auto_move_dialog = lambda frame=None: cancelled.append(1) or True
        navigator._travel_via_nav_menu = lambda *entries: None
        return navigator, card, clicks, pressed, cancelled

    def test_the_auto_move_question_after_an_exit_click_is_confirmed(self):
        navigator, card, clicks, pressed, cancelled = self._ep7_with_question(True)
        result = navigator._walk_to_collection_map(card, card.targets[0], card.targets[1])
        self.assertTrue(result.success, result.message)
        self.assertEqual([(748, 585)], clicks)
        self.assertEqual([1], pressed)
        self.assertEqual([], cancelled)

    def test_an_unconfirmed_question_is_cancelled_before_the_next_spot(self):
        navigator, card, clicks, pressed, cancelled = self._ep7_with_question(False)
        navigator._walk_to_collection_map(card, card.targets[0], card.targets[1])
        self.assertEqual([1], cancelled)
        self.assertEqual([(748, 585), (748, 565)], clicks)

    def test_back_to_the_town_goes_to_erin_first(self):
        card = CARD_BY_ID["Q_ep5"]
        navigator, clicks = self._navigator([], [])
        navigator._travel_via_nav_menu = lambda *entries: entries[0]
        navigator.current_collection_target = lambda _card: "main_area"
        result = navigator.advance_collection_map("Q_ep5", card.targets[1], card.targets[0])
        self.assertTrue(result.success, result.message)
        self.assertEqual([], clicks)


class BattleResultLeaveTest(unittest.TestCase):
    def test_leave_is_pressed_on_a_result_screen(self):
        clicks = []
        vision = SimpleNamespace(
            ocr_boxes=lambda *a, **k: [
                SimpleNamespace(name="离开", x=1690, y=995, width=60, height=30)
            ],
            simplify=lambda text: text,
            click_client=lambda point, shape, after_sleep=0: clicks.append(point),
        )
        navigator = Navigator(SimpleNamespace(sleep=lambda *a: None), vision)
        self.assertTrue(navigator._leave_battle_result(np.zeros((1080, 1920, 3), np.uint8)))
        self.assertEqual([(1720, 1010)], clicks)


if __name__ == "__main__":
    unittest.main()
