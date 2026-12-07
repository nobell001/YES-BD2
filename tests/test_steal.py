"""每周偷窃: panel/popup reads on live 繁中 and 简中 OCR, and the steal loop
and walks against a scripted screen.

繁中 boxes are the raw OCR of live 2K 桌面分身 frames (diag/steal-1124,
2026-11-24) put through the same 繁→简 step the tool's OCR uses.  The 简中
panel words come from tests/fixtures/main_story/talent_menu_live.jpg (a live
简中 frame); the 简中 popup, toast, banner and time words were never seen
live and follow the 繁中 ones (named so in each test).  The live 简中 boxes
(ocr_cn_4k_20261205.json, 4K main desktop 2026-12-05, cartridges 2-8) are the
OCR of each area the tool reads, keyed 「<frame>@panel」 and so on.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.steal import panel as screen
from src.tasks.steal import runner as steal_runner
from src.tasks.steal.runner import NpcOutcome, StealRunner
from src.tasks.steal.targets import (
    DOOR_STEP,
    ROUTE_NAV,
    ROUTE_TOWN_CIRCLE,
    ROUTE_UNKNOWN,
    TARGETS,
    known_targets,
    targets_by_card,
)
from src.utils import game_text

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "steal" / "ocr_tw_2k_20261124.json"
FRAMES = json.loads(FIXTURE.read_text(encoding="utf-8"))["frames"]
CN_FIXTURE = FIXTURE.with_name("ocr_cn_4k_20261205.json")
CN_FRAMES = json.loads(CN_FIXTURE.read_text(encoding="utf-8"))["frames"]


def tw(name: str, rect=None) -> list[screen.Box]:
    """A live 繁中 frame's boxes as the tool reads them (简中), in ``rect``."""
    boxes = [
        screen.Box(game_text.to_tool_text(text, True), float(x), float(y))
        for x, y, text in FRAMES[name]
    ]
    return inside(boxes, rect) if rect else boxes


def inside(boxes, rect):
    x, y, w, h = rect
    return [box for box in boxes if x <= box.x <= x + w and y <= box.y <= y + h]


def cn_live(frame: str, area: str) -> list[screen.Box]:
    """A live 简中 frame's boxes in one area (panel/popup/banner/toast/prompt/header)."""
    return [screen.Box(text, float(x), float(y)) for x, y, text in CN_FRAMES.get(f"{frame}@{area}", [])]


# Live 简中 frames per NPC: F, popup, banner after the first steal, all used.
CN_NPC_FRAMES = (
    ("达雷普高利贷业主", "c2_003_F", "c2_004_popup", "c2_004_res0", "c2_005_all_used", 24720),
    ("从容自若的佣兵", "c3_012_merc_F", "c3_013_merc_popup", "c3_013_merc_res0", "c3_014_all_used", 12020),
    ("客栈客人", "c4_006_guest_F", "c4_007_guest_popup", None, "c4_008_all_used", 12020),
    ("吹风的青年", "c4_018_youth_F", "c4_019_youth_popup", None, "c4_020_all_used", 12020),
    ("坠入爱河的青年", "c5_012_love_F", "c5_013_love_popup", None, "c5_014_all_used", 12020),
    ("魔塔见习魔法师", "c6_008_mage_F", "c6_009_mage_popup", "c6_009_mage_res0", "c6_010_all_used", 12020),
    ("悠闲的渡船船夫", "c7_F", "c7_popup", "c7_res0", "c7_all_used", 12020),
    ("罗戴夫征税官", "c8_F", "c8_popup", "c8_res0", "c8_all_used", 24720),
)


def cn(*rows) -> list[screen.Box]:
    return [screen.Box(text, float(x), float(y)) for x, y, text in rows]


def target(name: str):
    return next(each for each in TARGETS if each.name == name)


# The 简中 frame talent_menu_live.jpg: 好奇青年's panel, three steal cards.
CN_PANEL = cn(
    (170, 700, "天赋技能"),
    (189, 929, "偷窃"), (313, 929, "偷窃"), (437, 929, "偷窃"),
    (189, 955, "选择"), (313, 955, "选择"), (437, 955, "选择"),
    (189, 989, "达人"), (313, 989, "达人"), (437, 998, "达人"),
)


class PanelTwTest(unittest.TestCase):
    def test_shop_npc_panel_has_bargain_then_three_steal_cards(self):
        panel = screen.read_panel(tw("13_card1_uncle_F", screen.PANEL_RECT))
        self.assertTrue(panel.shown)
        self.assertEqual(4, len(panel.cards))
        self.assertTrue(panel.cards[0].is_bargain)
        self.assertEqual([311, 436, 559], [round(card.x) for card in panel.usable])

    def test_used_card_shows_its_days_and_is_skipped(self):
        panel = screen.read_panel(tw("16_card1_uncle_steal_result", screen.PANEL_RECT))
        used = [card for card in panel.cards if card.used]
        self.assertEqual(1, len(used))
        self.assertEqual("5日", used[0].cooldown)
        self.assertEqual(2, len(panel.usable))
        self.assertNotIn(used[0], panel.usable)

    def test_all_used_npcs_are_done(self):
        for name in ("48_card1_youth_all_used", "129_card6_golem_all_used"):
            panel = screen.read_panel(tw(name, screen.PANEL_RECT))
            self.assertTrue(panel.has_steal, name)
            self.assertEqual((), panel.usable, name)
            self.assertEqual((), panel.unread, name)

    def test_star_up_button_under_a_used_card_changes_nothing(self):
        panel = screen.read_panel(tw("127_card6_golem_result1", screen.PANEL_RECT))
        self.assertEqual(2, len(panel.usable))
        for card in panel.cards:
            # Pressed on its word, never on the level row where 升星 sits.
            self.assertLess(card.press_point[1], 960)

    def test_a_lost_steal_word_still_gets_its_card_pressed(self):
        # 丝路商团商人: the fourth card's 偷竊 did not read.
        panel = screen.read_panel(tw("112_card5_shop_F", screen.PANEL_RECT))
        self.assertEqual(2, len(panel.usable))
        self.assertEqual([560], [round(card.x) for card in panel.unread])

    def test_npc_without_steal_card(self):
        panel = screen.read_panel(tw("59_card2_darep_grocer_F", screen.PANEL_RECT))
        self.assertTrue(panel.shown)
        self.assertFalse(panel.has_steal)
        self.assertEqual((), panel.unread)

    def test_field_is_no_panel(self):
        self.assertFalse(screen.read_panel(tw("07_card1_shop_arrived", screen.PANEL_RECT)).shown)


class PanelCnTest(unittest.TestCase):
    def test_simplified_panel(self):
        panel = screen.read_panel(CN_PANEL)
        self.assertTrue(panel.shown)
        self.assertEqual(3, len(panel.usable))

    def test_simplified_time_words_not_seen_live(self):
        for time in ("5日", "6天", "12小时", "30分"):
            boxes = [box for box in CN_PANEL if box.x != 189 or box.y != 929] + cn((189, 909, time))
            panel = screen.read_panel(boxes)
            self.assertEqual(2, len(panel.usable), time)


    def test_last_day_clock_time_is_a_used_card(self):
        """4K 桌面分身 2026-12-06: 「16:27」 over 偷窃, or one box 「16:34 偷窃」."""
        for top in (cn((189, 909, "16:27")), cn((189, 920, "16:34 偷窃")), cn((189, 909, "16：27"))):
            boxes = [box for box in CN_PANEL if box.x != 189 or box.y != 929] + top
            panel = screen.read_panel(boxes)
            self.assertEqual(2, len(panel.usable), top)
            self.assertEqual(3, len(panel.steal_cards), top)
            self.assertEqual((), panel.unread, top)

    def test_all_three_on_the_clock_is_done(self):
        boxes = [box for box in CN_PANEL if box.text != "偷窃"]
        for x, clock in ((189, "16:27"), (313, "16:27 偷窃"), (437, "16:34")):
            boxes += cn((x, 909 if " " not in clock else 920, clock))
        panel = screen.read_panel(boxes)
        self.assertTrue(panel.has_steal)
        self.assertEqual((), panel.usable)
        self.assertEqual((), panel.unread)


class PanelCnLiveTest(unittest.TestCase):
    def test_three_free_steal_cards_after_f(self):
        for name, f_frame, *_ in CN_NPC_FRAMES:
            panel = screen.read_panel(cn_live(f_frame, "panel"))
            self.assertTrue(panel.shown, name)
            self.assertEqual([4, 7, 10], [round(card.x / 45) for card in panel.usable], name)  # x 188/312/436

    def test_one_day_on_the_used_card(self):
        for frame in ("c2_004_res0", "c7_after", "c8_after", "c6_009_mage_res0"):
            panel = screen.read_panel(cn_live(frame, "panel"))
            self.assertEqual(["1天", "", ""], [card.cooldown for card in panel.cards], frame)
            self.assertEqual(2, len(panel.usable), frame)

    def test_all_used_is_done(self):
        for name, *_, all_used, _gold in CN_NPC_FRAMES:
            panel = screen.read_panel(cn_live(all_used, "panel"))
            self.assertTrue(panel.has_steal, name)
            self.assertEqual((), panel.usable, name)
            self.assertEqual((), panel.unread, name)


class PopupTest(unittest.TestCase):
    def test_cn_live_steal_popups(self):
        # 「<NPC>持有物列表 / 偷窃成功率100% / 偷窃成功后，可获得以下道具。 / 取消 偷窃 4」
        for name, _f, popup_frame, *_ in CN_NPC_FRAMES:
            popup = screen.read_popup(cn_live(popup_frame, "popup"))
            self.assertTrue(popup.shown, name)
            self.assertFalse(popup.paid, name)
            self.assertFalse(popup.other, name)
            self.assertEqual((1030, 678), popup.steal_button, name)
            self.assertEqual((820, 679), popup.cancel_button, name)

    def test_cn_live_title_alone_is_a_steal_popup(self):
        title = [box for box in cn_live("c7_popup", "popup") if "持有物列表" in box.text]
        self.assertEqual(1, len(title))
        self.assertTrue(screen.read_popup(title + cn((820, 679, "取消"))).shown)

    def test_cn_live_panel_is_no_popup(self):
        for frame in ("c7_F", "c8_all_used"):
            self.assertFalse(screen.read_popup(cn_live(frame, "popup")).shown, frame)

    def test_tw_steal_popups(self):
        for name, button in (
            ("14_card1_uncle_steal_click", None),
            ("42_card1_youth_steal_popup", (1052, 678)),
            ("126_card6_golem_popup", (1044, 678)),
        ):
            popup = screen.read_popup(tw(name, screen.POPUP_RECT))
            self.assertTrue(popup.shown, name)
            self.assertFalse(popup.paid, name)
            if button:
                self.assertEqual(button, popup.steal_button, name)
            self.assertIsNotNone(popup.cancel_button, name)

    def test_cn_steal_popup_not_seen_live(self):
        popup = screen.read_popup(
            cn(
                (960, 390, "好奇青年拥有物清单"),
                (960, 428, "偷窃成功率100%"),
                (720, 523, "金币"),
                (819, 679, "取消"),
                (1052, 679, "偷窃4"),
            )
        )
        self.assertTrue(popup.shown)
        self.assertEqual((1052, 679), popup.steal_button)

    def test_bargain_popup_is_never_taken_for_a_steal(self):
        for words in (("使用砍价技能后可享受商店折扣价", "砍价成功率"), ("讨价还价成功率",)):
            rows = [(960, 400 + 30 * index, word) for index, word in enumerate(words)]
            popup = screen.read_popup(cn(*rows, (819, 679, "取消"), (1052, 679, "砍价")))
            self.assertFalse(popup.shown, words)
            self.assertTrue(popup.other, words)

    def test_story_line_is_no_popup(self):
        popup = screen.read_popup(tw("113_card5_silk_steal_popup", screen.POPUP_RECT))
        self.assertFalse(popup.shown)
        self.assertFalse(popup.other)

    def test_paid_currency_is_refused(self):
        popup = screen.read_popup(
            cn((960, 390, "好奇青年拥有物清单"), (960, 600, "消耗钻石"), (819, 679, "取消"), (1052, 679, "偷窃"))
        )
        self.assertTrue(popup.paid)


class ToastBannerTest(unittest.TestCase):
    def test_used_card_toast(self):
        self.assertTrue(screen.unusable_toast(tw("18_card1_uncle_cooldown_card_click", screen.TOAST_RECT)))
        self.assertTrue(screen.unusable_toast(cn((952, 236, "目前无法使用的技能"))))
        self.assertFalse(screen.unusable_toast(tw("16_card1_uncle_steal_result", screen.TOAST_RECT)))

    def test_cn_live_toast_and_banner(self):
        self.assertTrue(screen.unusable_toast(cn_live("c2_006_toast", "toast")))  # 「该技能目前无法使用。」
        self.assertFalse(screen.unusable_toast(cn_live("c2_004_res0", "toast")))
        for name, f_frame, _popup, result, _all, gold in CN_NPC_FRAMES:
            if result:
                self.assertEqual(gold, screen.gold_gained(cn_live(result, "banner")), name)
            self.assertIsNone(screen.gold_gained(cn_live(f_frame, "banner")), name)

    def test_gold_banner(self):
        for name in ("20_card1_uncle_repeat_steal_result_0.8s", "43_card1_youth_steal_result", "127_card6_golem_result1"):
            self.assertEqual(12020, screen.gold_gained(tw(name, screen.BANNER_RECT)), name)
        self.assertEqual(24720, screen.gold_gained(cn((322, 497, "金币×24720"))))
        self.assertEqual(24720, screen.gold_gained(cn((322, 497, "金币x24,720"))))
        self.assertIsNone(screen.gold_gained(tw("13_card1_uncle_F", screen.BANNER_RECT)))


class PromptTest(unittest.TestCase):
    def test_tw_prompts_name_their_npc(self):
        for frame, name in (
            ("07_card1_shop_arrived", "无聊收集狂大叔"),
            ("40_card1_youth_approach", "好奇青年"),
            ("80_card3_shop_arrived", "布伦商店主人"),
            ("111_card5_shop_arrived", "丝路商团商人"),
            ("112_card5_shop_F", "丝路商团商人"),  # header read as 「路商團所屬商人」
            ("125_card6_shop_F", "仓库管理石怪"),
        ):
            found = screen.prompt_names(tw(frame, screen.PROMPT_RECT), target(name).regex)
            self.assertIsNotNone(found, (frame, name))

    def test_cn_live_prompts_where_each_walk_ends(self):
        for frame, name in (
            ("c3_r170_reached", "从容自若的佣兵"),
            ("c4_r130_reached", "客栈客人"),
            ("c4_y35_reached", "吹风的青年"),
            ("c5_e4_reached", "坠入爱河的青年"),
            ("c6_r451_reached", "魔塔见习魔法师"),
            ("c7r3_reached", "悠闲的渡船船夫"),
            ("c8r3_reached", "罗戴夫征税官"),
        ):
            found = [each.name for each in TARGETS if screen.prompt_names(cn_live(frame, "prompt"), each.regex)]
            self.assertEqual([name], found, frame)

    def test_cn_live_no_prompt_beside_the_moneylender(self):
        # Standing at his spot, not facing him: no 「F <name>」 (the walk then
        # presses F and reads the header, below).
        for frame in ("c2_002_walk", "c2_r317_reached"):
            for each in TARGETS:
                self.assertIsNone(screen.prompt_names(cn_live(frame, "prompt"), each.regex), (frame, each.name))
        # A misread 「达需普高利贷业主」 in the panel header still names him.
        self.assertIsNotNone(screen.prompt_names(cn_live("c2_006_toast", "header"), target("达雷普高利贷业主").regex))

    def test_cn_live_stolen_goods_dealer_is_not_the_tax_officer(self):
        # ≡商店 in 第8章 lands beside 「罗戴夫赃物商人」.
        for each in TARGETS:
            self.assertIsNone(screen.prompt_names(cn_live("c8_001", "prompt"), each.regex), each.name)

    def test_cn_names_from_the_table(self):
        for each in TARGETS:
            self.assertIsNotNone(screen.prompt_names(cn((1140, 330, each.name)), each.regex), each.name)

    def test_other_npcs_are_not_targets(self):
        for frame in ("59_card2_darep_grocer_F",):
            for each in TARGETS:
                self.assertIsNone(screen.prompt_names(tw(frame, screen.PROMPT_RECT), each.regex), each.name)
        # The quest line names the 布伦 tavern keeper, outside the prompt area.
        self.assertIsNone(
            screen.prompt_names(tw("80_card3_shop_arrived", screen.PROMPT_RECT), target("丝路商团商人").regex)
        )


class TargetsTest(unittest.TestCase):
    def test_grouped_by_cartridge_circle_spot_last(self):
        """Leo 12-06 「跑圖偷竊路線盡量順一點」: the NPC whose spot has the town
        circle in view (4K 12-06 frames) is stolen last in his card."""
        groups = dict(targets_by_card())
        self.assertEqual([f"Q_sp{n}" for n in range(1, 9)], list(groups))
        self.assertEqual(["无聊收集狂大叔", "好奇青年"], [each.name for each in groups["Q_sp1"]])
        self.assertEqual(["坠入爱河的青年", "丝路商团商人"], [each.name for each in groups["Q_sp5"]])

    def test_all_thirteen_npcs_of_the_table(self):
        self.assertEqual(13, len(TARGETS))
        self.assertEqual(13, len({each.name for each in TARGETS}))

    def test_every_known_route_can_be_walked(self):
        for each in TARGETS:
            for keys, seconds in each.walk:
                if keys == DOOR_STEP:
                    self.assertTrue(0 < seconds <= 30, each.name)
                    continue
                self.assertTrue(set(keys) <= set("wasd"), each.name)
                self.assertTrue(0 < seconds <= 10, each.name)
            self.assertNotEqual(DOOR_STEP, each.walk[-1][0] if each.walk else "", each.name)
            if each.route == ROUTE_NAV:
                self.assertTrue(each.nav_entries and each.walk, each.name)
            if each.route == ROUTE_TOWN_CIRCLE:
                self.assertTrue(each.walk, each.name)

    def test_tw_forum_names_find_their_npc(self):
        # Leo 2026-12-05 forum post 「1-8章可偷竊NPC位置圖」 (繁中 client names),
        # turned into 简中 as the OCR does; and the 简中 table names.
        for text, name in (
            ("達雷普高利貸業者", "达雷普高利贷业主"),
            ("超從容的傭兵", "从容自若的佣兵"),
            ("享受涼風的青年", "吹风的青年"),
            ("酒館客人", "客栈客人"),
            ("墜入愛河的青年", "坠入爱河的青年"),
            ("魔塔實習魔法師", "魔塔见习魔法师"),
            ("悠閒的渡船船夫", "悠闲的渡船船夫"),
            ("羅戴夫徵稅官", "罗戴夫征税官"),
        ):
            simplified = game_text.to_tool_text(text, True)
            found = [each.name for each in TARGETS if each.regex.search(simplified)]
            self.assertEqual([name], found, (text, simplified))

    def test_unknown_routes_are_left_out_of_the_trip(self):
        self.assertTrue(all(each.route != ROUTE_UNKNOWN for each in known_targets()))

    def test_every_npc_of_the_table_has_a_route(self):
        # Cartridges 2-8 walked live 2026-12-05 (4K 简中).
        self.assertEqual([], [each.name for each in TARGETS if each.route == ROUTE_UNKNOWN])

    def test_board_entry_in_both_clients(self):
        board = target("魔塔见习魔法师").nav_entries
        self.assertIn("探索告示板", board)  # 简中
        self.assertIn(game_text.to_tool_text("任務布告欄", True), board)  # 繁中


# ---------------------------------------------------------------- the loop


class Scripted:
    """A tiny NPC panel: cards (x, label, used), a popup, a banner."""

    def __init__(self, cards, *, story_lines=0, bargain_popup_for=None, gold=12020):
        self.cards = [dict(x=x, label=label, used=used) for x, label, used in cards]
        self.panel_open = False
        self.popup_for = None
        self.other_popup = False
        self.banner = 0
        self.story_lines = story_lines
        self.bargain_popup_for = bargain_popup_for
        self.gold = gold
        self.clicks = []
        self.keys = []
        self.steals = 0

    def boxes(self):
        rows = [(1140, 330, "好奇的青年")]
        if self.panel_open:
            rows.append((170, 700, "天赋技能"))
            for card in self.cards:
                if card["used"]:
                    rows.append((card["x"], 909, "5日"))
                elif card["label"]:
                    rows.append((card["x"], 929, card["label"]))
                rows.append((card["x"], 955, "选择"))
        if self.popup_for is not None:
            rows += [(960, 390, "好奇的青年拥有物清单"), (960, 428, "偷窃成功机率100%"), (819, 679, "取消"), (1052, 679, "偷窃4")]
        if self.other_popup:
            rows += [(960, 400, "砍价成功率"), (819, 679, "取消"), (1052, 679, "砍价")]
        if self.banner:
            rows.append((322, 497, f"金币×{self.banner}"))
            self.banner = 0  # one look shows it
        return [SimpleNamespace(name=text, x=x - 20, y=y - 10, width=40, height=20) for x, y, text in rows]

    def key(self, key):
        self.keys.append(key)
        if key == "F":
            self.panel_open = True
        if key == "esc":
            self.panel_open = False

    def click(self, x, y):
        self.clicks.append((round(x), round(y)))
        if self.popup_for is not None or self.other_popup:
            if abs(x - 819) < 60 and abs(y - 679) < 20:
                self.popup_for = None
                self.other_popup = False
            elif abs(x - 1052) < 80 and abs(y - 679) < 20:
                if self.other_popup:
                    raise AssertionError("pressed the confirm of a popup that was not a steal")
                card = self.popup_for
                card["used"] = True
                self.popup_for = None
                self.banner = self.gold
                self.steals += 1
            return
        for card in self.cards:
            if abs(x - card["x"]) < 40 and 900 <= y <= 960:
                self.assertNotLevel(y)
                if self.story_lines:
                    self.story_lines -= 1
                elif card["x"] == self.bargain_popup_for:
                    self.other_popup = True
                elif not card["used"]:
                    self.popup_for = card

    @staticmethod
    def assertNotLevel(y):
        if y > 975:
            raise AssertionError("pressed the level row (升星)")


def make_runner(scripted: Scripted) -> StealRunner:
    task = SimpleNamespace(
        info_set=lambda *a: None,
        log_info=lambda *a, **k: None,
        log_warning=lambda *a, **k: None,
        sleep=lambda seconds: None,
        operate_click=lambda xr, yr, after_sleep=0.0: scripted.click(xr * 1920, yr * 1080),
        tap_key=lambda key, after_sleep=0.0: scripted.key(key) or True,
        tap_escape=lambda after_sleep=0.0: scripted.key("esc") or True,
        hold_key=lambda key, seconds, after_sleep=0.0: True,
    )

    def ocr_boxes(frame, name, relative_roi=None, **kwargs):
        left, top, right, bottom = relative_roi
        return [
            box
            for box in scripted.boxes()
            if left * 1920 <= box.x + box.width / 2 <= right * 1920
            and top * 1080 <= box.y + box.height / 2 <= bottom * 1080
        ]

    vision = SimpleNamespace(capture=lambda: np.zeros((1080, 1920, 3), np.uint8), ocr_boxes=ocr_boxes)
    return StealRunner(task, vision, SimpleNamespace())


def fake_clock():
    counter = itertools.count()
    return lambda: next(counter) * 0.25


class LoopTest(unittest.TestCase):
    def run_npc(self, scripted):
        runner = make_runner(scripted)
        outcome = NpcOutcome(target("好奇青年"))
        with mock.patch.object(steal_runner, "monotonic", fake_clock()):
            self.assertTrue(runner.open_panel(target("好奇青年")))
            runner.steal_all(target("好奇青年"), outcome)
            self.assertTrue(runner.close_panel())
        return outcome

    def test_every_unused_steal_card_is_pressed_once(self):
        scripted = Scripted([(189, "砍价", False), (313, "偷窃", False), (437, "偷窃", True), (560, "偷窃", False)])
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(2, outcome.stolen)
        self.assertEqual(24040, outcome.gold)
        self.assertEqual(2, scripted.steals)
        self.assertFalse(any(abs(x - 189) < 40 for x, _ in scripted.clicks), "砍价 card pressed")

    def test_story_line_eats_presses(self):
        scripted = Scripted([(189, "偷窃", False), (313, "偷窃", False)], story_lines=2)
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(2, outcome.stolen)

    def test_unread_card_that_opens_bargain_is_cancelled(self):
        scripted = Scripted(
            [(189, "", False), (313, "偷窃", False)], bargain_popup_for=189
        )
        outcome = self.run_npc(scripted)
        self.assertEqual(1, outcome.stolen)
        self.assertTrue(outcome.done, outcome.why)
        self.assertIn((819, 679), scripted.clicks)

    def test_nothing_left_is_done_without_a_press(self):
        scripted = Scripted([(189, "偷窃", True), (313, "偷窃", True), (437, "偷窃", True)])
        outcome = self.run_npc(scripted)
        self.assertTrue(outcome.ok)
        self.assertEqual(0, outcome.stolen)
        self.assertEqual([], scripted.clicks)

    def test_no_steal_card(self):
        scripted = Scripted([(189, "砍价", False)])
        outcome = self.run_npc(scripted)
        self.assertFalse(outcome.ok)
        self.assertIn("没有偷窃卡", outcome.why)


class TownCircleTest(unittest.TestCase):
    """ROUTE_TOWN_CIRCLE (渡船船夫, 好奇青年), 4K 桌面分身 2026-12-06."""

    def make(self, *, first_walk_finds=True):
        scripted = Scripted([(189, "偷窃", False)])
        runner = make_runner(scripted)
        events = []
        state = {"page": False, "walks": 0}
        runner.task.sleep = lambda seconds: events.append(("sleep", seconds))

        def hold(key, seconds, after_sleep=0.0):
            events.append(("map key" if state["page"] else "walk", key))
            return True

        runner.task.hold_key = hold
        runner.task.hold_keys = lambda steps, after_sleep=0.0: all(hold(step.key, step.seconds) for step in steps)

        def walk_back():
            events.append("walk to circle")
            state["page"] = True  # the hand pressed: 移动魔法阵 open
            return SimpleNamespace(success=True)

        def close_page():
            if not state["page"]:
                return False
            events.append("close page")
            state["page"] = False
            return True

        runner.nav = SimpleNamespace(
            prepare_collection_main_area=lambda card_id, via_hunting_ground=False: (
                events.append("teleport") or SimpleNamespace(success=True, message="")
            ),
            _walk_to_sandbox_teleport_interaction=walk_back,
            _close_teleport_page_left_open=close_page,
            _field_keycaps_shown=lambda: not state["page"] and not scripted.panel_open,
        )
        # His name only after the second whole walk when the first misses.
        walks_needed = 1 if first_walk_finds else 2

        def prompt(target, frame=None):
            done = sum(1 for e in events if isinstance(e, tuple) and e[0] == "walk")
            return screen.Box("悠闲的渡船船夫", 900, 300) if done >= walks_needed * len(target.walk) else None

        runner.prompt = prompt
        runner._talk_confirms = lambda target: False
        return runner, events

    def reach(self, runner, who):
        # The timed walk (the minimap walk's fallback): no minimap legs.
        with mock.patch.object(steal_runner, "monotonic", fake_clock()), \
                mock.patch.dict(steal_runner.map_walk.LEGS, clear=True):
            return runner._reach_by_town_circle(who)

    def test_waits_after_the_teleport_before_the_first_key(self):
        runner, events = self.make()
        ferry = target("悠闲的渡船船夫")
        self.assertTrue(self.reach(runner, ferry))
        self.assertEqual("teleport", events[0])
        self.assertEqual(("sleep", steal_runner.CIRCLE_ARRIVAL_SETTLE), events[1])
        self.assertEqual("walk", events[2][0])
        self.assertGreaterEqual(steal_runner.CIRCLE_ARRIVAL_SETTLE, 3.0)

    def test_retry_closes_the_circle_page_before_walking(self):
        runner, events = self.make(first_walk_finds=False)
        ferry = target("悠闲的渡船船夫")
        self.assertTrue(self.reach(runner, ferry))
        after = events[events.index("walk to circle") + 1 :]
        self.assertEqual("close page", after[0])
        self.assertNotIn("map key", [e[0] for e in events if isinstance(e, tuple)])


class WalkTest(unittest.TestCase):
    """runner._walk_to: door steps and the F check at the end."""

    def make(self, scripted, *, door_ok=True, prompt_after=None):
        runner = make_runner(scripted)
        held = []
        runner.task.hold_key = lambda key, seconds, after_sleep=0.0: held.append((key, seconds)) or True
        hud = mock.Mock(return_value=SimpleNamespace(success=door_ok))
        runner.nav = SimpleNamespace(_wait_for_field_hud=lambda **kw: held.append(("door", kw["timeout"])) or hud(**kw),
                                     _field_keycaps_shown=lambda: not scripted.panel_open)
        # No 「F <name>」 until ``prompt_after`` keys were held.
        box = screen.Box("好奇的青年", 1140, 330)
        runner.prompt = lambda target, frame=None: box if prompt_after is not None and len(held) >= prompt_after else None
        return runner, held

    def walk(self, runner, who):
        with mock.patch.object(steal_runner, "monotonic", fake_clock()):
            return runner._walk_to(who)

    DOOR_WALK = (("a", 1.0), (DOOR_STEP, 15.0), ("s", 0.5))

    def test_door_step_waits_for_the_map_then_walks_on(self):
        scripted = Scripted([(189, "偷窃", False)])
        runner, held = self.make(scripted, prompt_after=3)
        self.assertTrue(self.walk(runner, dataclasses.replace(target("好奇青年"), walk=self.DOOR_WALK)))
        self.assertEqual([("a", 1.0), ("door", 15.0), ("s", 0.5)], held)
        self.assertEqual([], scripted.keys)

    def test_door_without_the_map_stops_the_walk(self):
        scripted = Scripted([(189, "偷窃", False)])
        runner, held = self.make(scripted, door_ok=False)
        self.assertFalse(self.walk(runner, dataclasses.replace(target("好奇青年"), walk=self.DOOR_WALK)))
        self.assertEqual([("a", 1.0), ("door", 15.0)], held)
        self.assertIn("进门", runner._reach_why)

    def test_no_name_shown_but_f_opens_his_panel(self):
        # Scripted's header says 好奇的青年: his panel, left open for the steals.
        scripted = Scripted([(189, "偷窃", False)])
        runner, held = self.make(scripted)
        self.assertTrue(self.walk(runner, target("好奇青年")))
        self.assertEqual(["F"], scripted.keys)
        self.assertTrue(scripted.panel_open)

    def test_f_on_someone_else_closes_his_panel(self):
        scripted = Scripted([(189, "偷窃", False)])
        runner, held = self.make(scripted)
        moneylender = target("达雷普高利贷业主")
        self.assertFalse(self.walk(runner, moneylender))
        self.assertEqual(["F", "esc", "F", "esc"], scripted.keys)
        self.assertFalse(scripted.panel_open)
        # One short step more the last way between the two F presses.
        self.assertEqual(list(moneylender.walk) + [(moneylender.walk[-1][0], steal_runner.WALK_MORE_SECONDS)],
                         [step for step in held])


if __name__ == "__main__":
    unittest.main()
