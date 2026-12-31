"""The English game client on its real screens (2K 2026-12-22, player names
blacked out): what differs from the 简中 client is where a label sits and how
long it is, so each case reads the picture with the app's own OCR."""

import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import CraftGearTask, DoomBookTask, EventBattleTask, EventRewardTask, FishingTask, FreeDiamondTask, FreeGachaTask, JunkGearTask, PVPTask, RedemptionTowerTask, TalosTask
from src.tasks import enhance_dialog
from src.tasks import PowderTask, infinite_gacha, powder_plan
from src.tasks.InfiniteGachaTask import InfiniteGachaTask
from src.tasks.GluTalkTask import GluTalkTask
from src.tasks.MainStoryTask import MainStoryTask
from src.tasks.claim_page import claim_button_dimmed
from src.tasks.fiend_hunt import vision as fight_vision
from src.tasks.fiend_hunt.screen import task_ocr
from src.tasks.fishing import rods, scene, species
from src.tasks.glu_talk import screen as glu_screen
from src.tasks.main_story import preset
from src.tasks.main_story import screen as story_screen
from src.tasks.map_trade import collector_constants, trader_buy, trader_constants, trader_sell
from src.tasks.map_trade.data import SHOP_PURCHASE_REFERENCES
from src.tasks.map_trade.navigator_constants import DISCOUNT_SHOP_CLOSE_KEYWORDS
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_cartridge import shop_cartridge_templates_for_client
from src.tasks.steal import panel
from src.tasks.steal.targets import TARGETS
from src.tasks.talos import stages
from src.utils import cartridge_quick_switch as tabs
from src.utils import card_insert, field_battle, game_language, game_text, game_text_en, home_confirmation, known_popups
from src.utils.cartridge_collection import COLLECTION_TITLE_PATTERNS, COLLECTION_TITLE_ROI
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.pvp_repeat import started_toast_read
from tests.test_page_lookalikes import navigator_with_real_ocr

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "tests" / "fixtures" / "english_client"
TEMPLATES = ROOT / "recognition-assets" / "template-assets"
ENGLISH_HOME = "My Room GluTalk Arcade"


def page(name):
    frame = cv2.imread(str(PAGES / f"{name}.jpg"))
    assert frame is not None, name
    return frame


class EnglishPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navigator = navigator_with_real_ocr()
        read = cls.navigator.task.ocr

        def ocr(**kwargs):
            boxes = [SimpleNamespace(**vars(box)) for box in read(**kwargs)]
            game_text.note_boxes(boxes)
            game_text.fix_boxes(boxes)
            return boxes

        cls.navigator.task.ocr = ocr
        cls.vision = cls.navigator.vision

    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)
        game_language.note_text(ENGLISH_HOME)
        self.assertTrue(game_language.client_is_english())

    def trader(self, frame):
        trader = object.__new__(Trader)
        trader.task, trader.vision = self.navigator.task, self.vision
        trader._status = lambda *_a: None
        patch = mock.patch.object(self.vision, "capture", lambda *_a, **_k: frame)
        patch.start()
        self.addCleanup(patch.stop)
        return trader


class ShopTest(EnglishPages):
    def test_every_shop_has_a_picture_without_words(self):
        for shop_id, reference in SHOP_PURCHASE_REFERENCES.items():
            with self.subTest(shop=shop_id):
                (name,) = shop_cartridge_templates_for_client(reference)
                self.assertTrue(name.endswith("_art.png"))
                art = cv2.imread(str(TEMPLATES / name))
                self.assertIsNotNone(art)
                self.assertLess(art.shape[1], 90)  # the cartridge alone, 81 px

    def test_the_rows_are_told_apart(self):
        wanted = {
            "shop_list_top": [f"S{n}" for n in range(1, 11)],
            "shop_list_end": ["R3", "R4", "R5", "R6", "R7", "E1", "E2", "E3", "E5", "E7"],
        }
        for name, shops in wanted.items():
            with self.subTest(page=name):
                frame = page(name)
                self.assertEqual(shops, list(self.trader(frame)._confirmed_shop_cartridge_detections(frame)))

    def test_sold_out_stamp(self):
        spec = trader_constants.sold_out_template()
        self.assertEqual("soled-out-en.png", spec.file_name)
        for size in ((1920, 1080), (1280, 720), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                bought = cv2.resize(page("shop_buy"), size, interpolation=cv2.INTER_AREA)
                self.assertTrue(self.vision.passes(self.vision.match(bought, spec), spec))
                other = cv2.resize(page("shop_list_top"), size, interpolation=cv2.INTER_AREA)
                self.assertFalse(self.vision.passes(self.vision.match(other, spec), spec))

    def test_buy_all_dialog(self):
        trader = self.trader(page("buy_all_confirm"))
        self.assertTrue(trader._wait_for_purchase_confirmation(0, log_timeout=False))
        self.assertIn("一键购买全部收藏", self.vision.ocr_text(page("shop_buy"), "x"))

    def test_buy_confirm_is_pressed_on_its_button(self):
        # The English question takes two lines: 确认 is 31 px lower.
        boxes = self.vision.ocr_boxes(page("buy_all_confirm"), "x")
        confirm = next(box for box in boxes if box.name == "确认")
        x, y = trader_buy.buy_confirm_point()
        self.assertLess(abs(confirm.x + confirm.width / 2 - x * 1920), 10)
        self.assertLess(abs(confirm.y + confirm.height / 2 - y * 1080), 10)

    def test_owned_count_read_in_two_boxes(self):
        # 「39,435 in」 「bag」 (2K 2026-12-24): not read, so nothing was sold.
        for boxes in ([("39,435 in", 520, 96), ("bag", 612, 36)], [("39,435 in bag", 520, 132)]):
            read = [SimpleNamespace(name=n, x=x, y=420, width=w, height=26, confidence=1.0) for n, x, w in boxes]
            game_text.fix_boxes(read)
            self.assertEqual(["拥有39,435个"], [box.name for box in read])
        trader = self.trader(page("sale_dialog_split_count"))
        self.assertEqual(39435, trader._wait_owned_quantity(5))
        self.assertEqual(39435, trader._wait_available_quantity(5))

    def test_sale_dialog(self):
        frame = page("sale_dialog")
        trader = self.trader(frame)
        self.assertTrue(trader._sale_dialog_shown())
        self.assertEqual(7869, trader._wait_owned_quantity(5))
        self.assertEqual(7869, trader._wait_available_quantity(5))
        self.assertIsNotNone(trader_sell.count_left_of_coin(frame))
        for size in ((1920, 1080), (1280, 720), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                scaled = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                self.assertEqual(1, trader._selected_quantity(scaled))

    def test_no_coin_no_count(self):
        self.assertIsNone(self.trader(page("shop_buy"))._selected_quantity(page("bag_sort_menu")))


class PvpTest(EnglishPages):
    def text(self, roi):
        x, y, w, h = roi
        return self.vision.ocr_text(page("pvp_repeat_dialog")[y : y + h, x : x + w], "x")

    def test_wider_english_labels(self):
        self.assertIn("自动战斗", self.text(PVPTask.PVPTask._auto_battle_label_roi()))
        self.assertIn("鲜血鸡尾酒", self.text(object.__new__(PVPTask.PVPTask)._auto_battle_menu_roi()))

    def test_chinese_clients_keep_their_regions(self):
        game_language.reset()
        self.assertEqual(PVPTask.PVP_AUTO_BATTLE_SCREEN_ROI, PVPTask.PVPTask._auto_battle_label_roi())
        self.assertEqual(
            PVPTask.PVPTask._mf_roi(*PVPTask.PVP_AUTO_BATTLE_MENU_OCR_REFERENCE_ROI),
            object.__new__(PVPTask.PVPTask)._auto_battle_menu_roi(),
        )
        self.assertEqual("soled-out.png", trader_constants.sold_out_template().file_name)
        self.assertEqual(
            collector_constants.ACTION_FEEDBACK_RELATIVE_ROI,
            collector_constants.action_feedback_relative_roi(),
        )

    def test_start_button_cost(self):
        text = self.text(PVPTask.PVP_START_BUTTON_ROI)
        self.assertEqual(40, PVPTask.parse_start_cost(text), text)


class OtherPagesTest(EnglishPages):
    def test_the_chinese_legal_line_is_no_chinese_client(self):
        """The English gacha page ends with 「本抽抽樂的…」: read as the 繁中
        client, every page after it stayed in English."""
        text = self.vision.ocr_text(page("gacha_page"), "x")
        self.assertTrue(game_language.client_is_english())
        for word in FreeGachaTask.FREE_GACHA_KEYWORDS + FreeGachaTask.CLOTHING_POOL_KEYWORDS:
            self.assertIn(word, text)

    def test_skill_toast(self):
        text = self.vision.ocr_text(
            page("skill_search_toast"), "x",
            relative_roi=collector_constants.action_feedback_relative_roi(),
        )
        self.assertIn("秒内确认隐藏物品的位置", text)

    def test_nothing_to_absorb_toast(self):
        # 2K 2026-12-31, 活动卡3 海岸椰林: unread, it was warned about as a
        # press that did nothing.
        text = self.vision.ocr_text(
            page("nothing_to_absorb_toast"), "x",
            relative_roi=collector_constants.action_feedback_relative_roi(),
        )
        self.assertIn(collector_constants.ACTION_FAILURE_FEEDBACK["吸收"][0], text)

    def test_target_level_under_a_two_line_label(self):
        """「Indiv. Target」 「Upgrade Level」 「5」: read 1 with the 简中 rows."""
        read = self.navigator.task.ocr

        class Task(JunkGearTask.JunkGearTask):
            config = {}
            info_set = sleep = log_info = log_warning = lambda *_a, **_k: None

            def ocr(self, *_a, frame=None, threshold=0.2, **_k):
                return read(frame=frame, threshold=threshold)

            def capture_frame(self, *_a, **_k):
                return page("enhance_settings")

        self.assertEqual(5, object.__new__(Task)._target_value())

    def test_powder_recipe_and_count(self):
        """自动搓粉 (2K 2026-12-22: the recipe page, and 最大 pressed)."""
        task = self.task(PowderTask.PowderTask, page("craft_item_n"))
        self.assertEqual((True, powder_plan.BY_ID["sword"]), task._recipe_shown())
        self.assertEqual(
            ((480485, 3), (335235, 3), (292067, 3)), task._stock(powder_plan.BY_ID["sword"])
        )
        dialog = self.task(PowderTask.PowderTask, page("craft_count_max"))
        boxes = dialog._reference_boxes(dialog.capture_frame(), PowderTask.COUNT_BUTTONS_ROI, "x")
        self.assertEqual(
            [("least", 1), ("by", -100), ("by", 100), ("most", 0)],
            [(kind, number) for kind, number, _box in PowderTask.count_buttons(boxes)],
        )
        self.assertEqual(2000, dialog._count_shown())

    def test_every_n_gear_is_told_apart(self):
        names = ("Sword", "Staff", "Armor", "Robe", "Helm", "Circlet", "Ring", "Necklace", "Gloves", "Bracelet")
        for gear, name in zip(powder_plan.GEARS, names):
            for text in (f"N Mercenary {name}", f"NMercenary {name} 0", f"Mercenary {name}"):
                with self.subTest(text):
                    self.assertIs(gear, powder_plan.gear_named(game_text_en.to_cn(text)))

    def test_bag_sort_menu(self):
        """The option in use is renamed (「By Grade」, 「By Highest Grade ↓」)."""
        for name, active in (
            ("bag_sort_menu", "按星级从高到低排序"),
            ("bag_sort_time_up", "按获得时间从早到晚排序"),
            ("bag_sort_level_1", "按强化阶段从高到低排序"),
        ):
            with self.subTest(name):
                task = self.task(JunkGearTask.JunkGearTask, page(name))
                boxes = task._sort_menu_boxes()
                self.assertEqual(active, JunkGearTask.active_sort_label(boxes))
                self.assertIsNotNone(task._box_with(boxes, (JunkGearTask.TIME_SORT_TEXT,)))
                self.assertIsNotNone(task._inactive_option(boxes, JunkGearTask.sort_category("按星级从高到低排序")))
        self.assertIn(JunkGearTask.NEWEST_FIRST_TEXT, game_text_en.to_cn("By Recently Acquired ↓"))

    def test_bag_sort_options_stay_apart(self):
        kinds = [
            JunkGearTask.sort_category(game_text_en.to_cn(f"By {name}"))
            for name in (
                "Grade", "Order of Acquisition", "Upgrade Level", "ATK", "ATK %", "Magic ATK", "Magic ATK %",
                "HP", "HP %", "DEF", "Magic Resist", "Crit Rate", "Crit DMG", "Custom Mark",
            )
        ]
        for index, kind in enumerate(kinds):
            self.assertTrue(kind)
            for other in kinds[index + 1 :]:
                self.assertFalse(JunkGearTask.similar_sort_text(kind, other), (kind, other))

    def test_bag_sort_by_a_stat_or_the_mark(self):
        for name, active in (
            ("sort_by_atk_pct", "按攻击力百分比从高到低排序"),
            ("sort_by_custom_mark_2", "无自定义标记优先"),  # its arrow is not read: seen in gold
        ):
            with self.subTest(name):
                frame = np.zeros((1080, 1920, 3), np.uint8)
                menu = cv2.imread(str(PAGES / f"{name}.png"))
                frame[300 : 300 + menu.shape[0], 700 : 700 + menu.shape[1]] = menu
                boxes = JunkGearTask.with_sort_direction(frame, self.read(frame))
                self.assertEqual(active, JunkGearTask.active_sort_label(boxes))

    def read(self, frame):
        return self.navigator.task.ocr(frame=frame, threshold=0.2)

    def test_field_battle_by_hand(self):
        boxes = self.read(page("battle_preset_button"))  # TURN 1, auto battle off
        self.assertTrue(field_battle.in_battle(boxes))
        self.assertFalse(field_battle.auto_on(boxes))
        self.assertTrue(field_battle.in_battle([SimpleNamespace(name=game_text_en.to_cn("Auto battle in progress"))]))

    def test_battle_pause_menu_and_run_away(self):
        menu = self.read(page("fieldbattle_menu"))
        self.assertTrue(field_battle.pause_menu(menu))
        press = known_popups.pick(menu)
        self.assertEqual((known_popups.BATTLE_MENU_CONTINUE[0], "Continue"), (press.label, press.box.game_raw))
        run = field_battle.flee_confirm_button(self.read(page("battle_leave")))
        self.assertGreater(run.x, 960)
        self.assertLess(run.y, 720)  # the dialog's, not the menu's under it

    def test_fiend_hunt_season_reward_over_the_square(self):
        # 2K 2026-12-31: it hid the wish row, and the day was called wished.
        boxes = self.navigator.task.ocr(frame=page("season_reward"))
        press = known_popups.pick(boxes)
        self.assertEqual("点击画面返回", press.label)
        self.assertGreater(press.box.y, 800)
        _text, action, target = PVPTask.PVPTask._pvp_special_page_action(boxes)
        self.assertEqual("魔兽追踪者赛季奖励", action)
        self.assertGreater(target.y, 800)

    def test_exit_game_and_stray_settings(self):
        boxes = self.read(page("exit_dialog"))
        self.assertTrue(known_popups.is_quit_dialog(boxes))
        self.assertEqual("Cancel", known_popups.pick(boxes).box.game_raw)
        press = known_popups.pick(self.read(page("battle_settings")))
        self.assertTrue(press.stray)
        self.assertEqual("Cancel", press.box.game_raw)

    def test_infinite_draw_result_never_offers_the_paying_confirm(self):
        frame = page("infinite_result")
        task = self.task(InfiniteGachaTask, frame)
        task.kept = {}
        seen = task._read_look(frame, infinite_gacha.read_page(frame))
        self.assertEqual("result", seen["kind"])
        self.assertLess(seen["reroll"].x, 1560)
        boxes = self.read(frame)
        self.assertEqual([], [box.x for box in boxes if box.name == "确认"])
        self.assertIsNone(known_popups.pick(boxes, allow_cancel=True))
        # Leaving it: the dialog's 确认, never the paying one behind it.
        press = known_popups.pick(self.read(page("infinite_leave")), allow_cancel=True)
        self.assertEqual(known_popups.LOBBY_LABEL, press.label)
        self.assertLess(press.box.y, 720)

    def test_lobby_confirm_is_the_one_beside_cancel(self):
        def box(name, y):
            return SimpleNamespace(name=name, x=0, y=y, width=90, height=28)

        pays, dialog = box("确认", 970), box("确认", 664)
        boxes = [pays, box("是否前往大厅", 560), box("取消", 662), dialog]
        self.assertIs(dialog, known_popups.lobby_confirm(boxes))

    def test_battle_preset(self):
        task = self.task(MainStoryTask, page("battle_preset_button"))

        def boxes(name, roi=None):
            return task._reference_boxes(page(name), roi, "x")

        self.assertTrue(preset._has(boxes("battle_preset_button", preset.PRESET_BUTTON_ROI), preset.PRESET_WORDS))
        self.assertTrue(preset.list_up(boxes("battle_preset_list", preset.LIST_TITLE_ROI)))
        listed = boxes("battle_preset_list", preset.LIST_ROWS_ROI)
        rows = preset.preset_rows(listed)
        self.assertEqual([("ap推图", "57877"), ("预设", "62519")], [row.key for row in rows])
        self.assertTrue(all(1300 < row.use_point[0] < 1410 for row in rows))
        self.assertFalse(preset._recent_tab(listed))
        recent = boxes("battle_preset_recent", preset.LIST_ROWS_ROI)
        self.assertTrue(preset._recent_tab(recent))
        self.assertEqual([], preset.preset_rows(recent))
        dialog = boxes("battle_preset_confirm")
        self.assertTrue(preset.dialog_up(dialog))
        self.assertTrue(preset.dialog_names(dialog, "預設"))
        self.assertFalse(preset.dialog_names(dialog, "ap推圖"))

    def test_a_preset_keeps_the_players_own_name(self):
        box = SimpleNamespace(name="Story", x=440, y=332, width=106, height=35, confidence=1.0)
        use = SimpleNamespace(name="Use", x=1326, y=457, width=60, height=35, confidence=1.0)
        game_text.fix_boxes([box, use])
        self.assertEqual("story", preset.preset_rows([box, use])[0].name)

    def test_every_tab_of_the_quick_switch_bar(self):
        """「Combat Content Pack」 is too small and dim for a whole-page read,
        and the life tab's own crop reads nothing."""
        frame = page("field_switch")
        shown, text = self.navigator._ocr_keywords_in_frame(
            frame, tabs.QUICK_SWITCH_PAGE_LABELS, "卡带选择页"
        )
        self.assertTrue(shown, text)
        life = tabs.LIFE_GAMEPLAY_CATEGORY_OCR_ROI

        def read(roi):
            x, y, w, h = roi
            return " ".join(b.name for b in self.navigator.task.ocr(frame=frame[y : y + h, x : x + w]))

        self.assertIn(tabs.LIFE_GAMEPLAY_CATEGORY_LABEL, tabs.complete_tab_names(read(life), life, read))

    def test_travel_dialog(self):
        self.assertTrue(self.navigator._travel_dialog_shown(page("travel_confirm")))

    def test_discount_shop_close_dialog(self):
        text = self.vision.ocr_text(page("discount_close"), "x")
        for word in DISCOUNT_SHOP_CLOSE_KEYWORDS:
            self.assertIn(word, text)

    def test_used_steal_cards(self):
        """「5 day(s)」 over a grey 「Stealing」: pressing one does nothing."""
        x, y, w, h = panel.PANEL_RECT
        boxes = self.vision.ocr_boxes(page("npc_talent")[y : y + h, x : x + w], "x")
        for box in boxes:
            box.x, box.y = box.x + x, box.y + y
        cards = panel.read_panel(panel.to_reference(boxes, (1080, 1920))).cards
        self.assertEqual(["", "5天", "5天", "5天"], [card.cooldown for card in cards])
        self.assertEqual(["偷窃"] * 3, [card.label for card in cards[1:]])

    def test_map_skill_toasts(self):
        # 2K 2026-12-28: read, but not known, so every press waited for its
        # count instead.
        for action, text in (
            ("吸收", "Absorb nearby items."),
            ("召集", "Assembles field fiends that give rewards."),
            ("召集", "Absorb nearbyitems. Assembles field fiends that give rewards"),
            ("压制", "All monsters on the map have been overpowered."),
        ):
            read = game_text_en.to_cn(text)
            self.assertTrue(
                any(phrase in read for phrase in collector_constants.ACTION_SUCCESS_FEEDBACK[action]), read
            )

    def _steal_boxes(self, name, roi):
        x, y, w, h = roi
        boxes = self.vision.ocr_boxes(page(name)[y : y + h, x : x + w], "x")
        for box in boxes:
            box.x, box.y = box.x + x, box.y + y
        return panel.to_reference(boxes, (1080, 1920))

    def test_steal_result_and_used_card(self):
        # 2K 2026-12-28: the gold banner, and a used card pressed by hand.
        self.assertEqual(15460, panel.gold_gained(self._steal_boxes("steal_banner", panel.BANNER_RECT)))
        self.assertIsNone(panel.gold_gained(self._steal_boxes("steal_window_shop", panel.BANNER_RECT)))
        self.assertTrue(panel.unusable_toast(self._steal_boxes("steal_unusable", panel.TOAST_RECT)))
        cards = panel.read_panel(self._steal_boxes("steal_unusable", panel.PANEL_RECT)).cards
        self.assertEqual([("偷窃", "6天")] * 3, [(card.label, card.cooldown) for card in cards])

    def test_steal_npc_names(self):
        # As their panels named them on the 2K, 2026-12-28.
        seen = (
            "Bored Hoarder", "Curious Young Man", "Daref Loan Shark", "Brwynn Shop Owner",
            "Carefree Mercenary", "Pub Customer", "Wind-Loving Young Man", "Young Man in Love",
            "Silk Road Merchant", "Magic Tower Apprentice Mage", "Warehouse Golem",
            "Leisurely Ferryman", "Rodev Tax Officer",
        )
        for name, target in zip(seen, TARGETS, strict=True):
            for text in (name, f"F {name}", name.replace(" ", "")):
                read = game_text_en.to_cn(text)
                self.assertEqual([target.name], [t.name for t in TARGETS if t.regex.search(read)], text)
        header = self._steal_boxes("steal_unusable", panel.HEADER_RECT)
        self.assertIsNotNone(panel.prompt_names(header, TARGETS[-1].regex))

    def test_steal_window(self):
        # 2K 2026-12-28: no 简中 word in it, so all 20 presses were cancelled as
        # 「这张卡打开的不是偷窃窗」 and nothing was stolen.
        for name in ("steal_window_shop", "steal_window_town"):
            popup = panel.read_popup(self._steal_boxes(name, panel.POPUP_RECT))
            self.assertTrue(popup.shown, popup.text)
            self.assertFalse(popup.paid)
            self.assertIn("持有物列表", popup.text)
            self.assertIn("偷窃成功率100%", popup.text)
            for button, (at_x, at_y) in ((popup.steal_button, (1051, 696)), (popup.cancel_button, (820, 696))):
                self.assertLess(abs(button[0] - at_x), 12)
                self.assertLess(abs(button[1] - at_y), 8)

    def task(self, cls, frame):
        """A bare task whose screen is ``frame``."""
        read = self.navigator.task.ocr

        class Task(cls):
            config = {}
            info_set = sleep = log_info = log_warning = lambda *_a, **_k: None

            def ocr(self, *_a, frame=None, threshold=0.2, **_k):
                return read(frame=frame, threshold=threshold)

            def capture_frame(self, *_a, **_k):
                return frame

            next_frame = capture_frame

            def _quick_vision(self):
                return pages.vision

        pages = self
        return object.__new__(Task)

    def test_tower_quick_battle_dialog(self):
        frame = page("tower_quick")
        task = self.task(RedemptionTowerTask.RedemptionTowerTask, frame)
        self.assertTrue(task._dialog_visible(frame))
        self.assertEqual(1, task._reward_count(frame))
        roi = RedemptionTowerTask._dialog_place("BATTLE_BUTTON_ROI")
        button = task._box_with(
            task._reference_boxes(frame, roi, "x"), RedemptionTowerTask.BATTLE_KEYWORDS
        )
        self.assertIsNotNone(button)  # 「Battle1」: the price is glued on

    def test_last_night(self):
        field = page("lastnight_field")
        task = self.task(DoomBookTask.DoomBookTask, field)
        self.assertTrue(task._field_visible(field))
        # 「Now Playing」 covers the logo of the cartridge in use.
        task = self.task(DoomBookTask.DoomBookTask, page("pack_nowplaying_lastnight"))
        x, y = task._find_card()
        self.assertTrue(abs(x - 1110) <= 6 and abs(y - 604) <= 6, (x, y))
        game_language.reset()
        self.assertIsNone(task._find_card())

    def test_last_night_battle(self):
        shown = page("lastnight")
        task = self.task(DoomBookTask.DoomBookTask, shown)
        self.assertTrue(task._doom_page_visible(shown))
        self.assertIsNotNone(task._go_battle_button(shown))
        battle = page("lastnight_battle")
        self.assertTrue(DoomBookTask.skip_ready(battle))
        text = task._text_in(battle, DoomBookTask.BATTLE_TEXT_ROI_EN, "x")
        for word in DoomBookTask.BATTLE_KEYWORDS:
            self.assertIn(word, text)
        buttons = task._reference_boxes(page("lastnight_result"), DoomBookTask.RESULT_BUTTONS_ROI, "x")
        leave = task._box_with(buttons, (DoomBookTask.LEAVE_TEXT,))
        self.assertGreater(leave.x, 1650)  # 「Exit」, not 「Retry」 left of it

    def fishing(self, name):
        return self.task(FishingTask.FishingTask, page(name))

    def test_fishing_way_in(self):
        dock = self.fishing("fish_dock")
        self.assertTrue(dock._has(dock._title(dock.next_frame()), scene.DOCK_TITLE))
        boxes = dock._boxes(dock.next_frame(), scene.START_FISHING_ROI, "x")
        self.assertIsNotNone(dock._find(boxes, scene.START_FISHING_WORDS))
        area = self.fishing("fish_area")
        self.assertTrue(area._has(area._title(area.next_frame()), scene.MAP_TITLE))
        self.assertEqual(0, area._panel_spot())
        self.assertIsNotNone(area._find(area._boxes(area.next_frame(), scene.SAIL_ROI, "x"), scene.SAIL_WORDS))

    def test_the_card_names_the_fish(self):
        for number, name in enumerate(species.NAMES_EN, 1):
            for line in (name, name + " x1", name + " xl"):
                self.assertEqual(number, species.by_name(["59.4cm", line]).number, line)
        self.assertEqual(34, species.by_name(["三文鱼 x1"]).number)  # what "Salmon" is rewritten to
        self.assertIsNone(species.by_name(["59.4cm", "NEW", ""]))

    def test_the_stage_page_has_the_team_button(self):
        for name in ("event_normal", "event_challenge"):
            task = self.task(EventBattleTask.EventBattleTask, page(name))
            self.assertIsNotNone(task._team_button(), name)
            self.assertFalse(task._on_team_page(), name)

    def test_the_challenge_title_in_two_reads(self):
        # 「Challenge E」 「Battle 15」: no stage number, so no 快速战斗.
        frame = page("event_challenge_split_title")
        task = self.task(EventBattleTask.EventBattleTask, frame)
        text = task._boxes_text(task._roi_boxes(frame, EventBattleTask.PANEL_TITLE_ROI, "x"))
        self.assertEqual(15, EventBattleTask.parse_stage_number(text, "挑战战斗"))

    def test_a_cast_away_from_the_edge(self):
        frame = page("cast_refused")
        task = self.fishing("cast_refused")
        self.assertEqual("off_edge", task.cast_refused(frame))
        self.assertFalse(task.cast_lit(frame))

    def test_glu_talk_window(self):
        for name, unread, ended in (("glutalk_ended_chat", 0, True), ("glutalk_contacts", None, False)):
            frame = page(name)
            task = self.task(GluTalkTask, frame)

            def read(roi):
                return task._reference_boxes(frame, roi, "x")

            self.assertTrue(glu_screen.window_lit(frame), name)
            digit, header = (glu_screen.joined(read(roi)) for roi in (glu_screen.COUNT_DIGIT_ROI, glu_screen.COUNT_ROI))
            self.assertEqual(0, glu_screen.meetings_left(digit, header), name)
            self.assertEqual(0, glu_screen.meetings_left("", header), name)
            self.assertEqual(unread, glu_screen.unread_count(glu_screen.joined(read(glu_screen.UNREAD_ROI))), name)
            self.assertEqual(ended, glu_screen.chat_ended(read(glu_screen.PANE_ROI)), name)
            self.assertIsNone(glu_screen.event_button(read(glu_screen.PANE_ROI)), name)
        self.assertEqual([], glu_screen.unmet_names(frame, read(glu_screen.CONTACTS_ROI)))

    def test_regular_note_with_three_full(self):
        frame = page("regular_note_three_full")
        task = self.task(GluTalkTask, frame)
        self.assertTrue(task._title_visible(frame, glu_screen.REGULARS_TITLE, "x"))
        cards = glu_screen.joined(task._reference_boxes(frame, glu_screen.REGULARS_CARDS_ROI, "x"))
        self.assertTrue(any(word in cards for word in glu_screen.REGULARS_WORDS), cards)
        boxes = task._roi_boxes(frame, glu_screen.REGULARS_CLAIM_ROI, "x")
        button = task._box_with(boxes, glu_screen.REGULARS_CLAIM_WORDS)
        self.assertIsNotNone(button)
        self.assertFalse(claim_button_dimmed(frame, button))

    def test_glu_talk_event_card(self):
        # 2K 2026-12-24: the button was not known, every talk stopped here.
        frame = page("glutalk_event_card")
        task = self.task(GluTalkTask, frame)
        boxes = task._reference_boxes(frame, glu_screen.PANE_ROI, "x")
        button = glu_screen.event_button(boxes)
        self.assertIsNotNone(button)
        x, y = glu_screen.centre(button)
        self.assertTrue(1130 <= x <= 1415 and 790 <= y <= 840, (x, y))
        self.assertIsNone(glu_screen.answer_point(frame, boxes))
        self.assertFalse(glu_screen.chat_ended(boxes))

    def test_glu_talk_event_dialogs(self):
        wanted = {
            "glutalk_event_confirm": (glu_screen.SCENE_EVENT, 3),
            "glutalk_skip": (glu_screen.SCENE_SKIP, None),
            "glutalk_reward": (glu_screen.SCENE_REWARD, None),
        }
        for name, (kind, times) in wanted.items():
            with self.subTest(name):
                frame = page(name)
                boxes = self.task(GluTalkTask, frame)._dialog_boxes(frame)
                self.assertEqual(kind, glu_screen.dialog_scene(boxes))
                self.assertEqual(times, glu_screen.event_times(boxes))
                self.assertFalse(glu_screen.costs_something(boxes))
        paid = SimpleNamespace(name="x", game_raw="Use 100 Dia to continue?")
        self.assertTrue(glu_screen.costs_something([paid]))

    def test_secret_event_page_after_the_last_level(self):
        frame = page("glutalk_secret_event")  # 2K 2026-12-24: pressed 跳过 for 60 s
        self.assertEqual(glu_screen.SCENE_CG, self.task(GluTalkTask, frame)._scene(frame))

    def test_rank_up_page(self):
        # 2K 2026-12-24: 镜中之战 and 偷窃 after it could not get home.
        frame = page("pvp_rank_up")
        boxes = self.vision.ocr_boxes(frame, "x")
        _text, title, button = PVPTask.PVPTask._pvp_special_page_action(boxes)
        self.assertEqual("恭喜晋级", title)
        self.assertLess(abs(button.y + button.height / 2 - 1004), 15)
        self.assertIn("确认", known_popups.pick(boxes).label)

    def test_rank_down_page(self):
        # 2K 2026-12-29: 一键日常 stood 5 minutes on it and stopped.
        frame = page("pvp_rank_fallen")
        boxes = self.vision.ocr_boxes(frame, "x")
        _text, title, button = PVPTask.PVPTask._pvp_special_page_action(boxes)
        self.assertEqual("段位下滑", title)
        self.assertLess(abs(button.y + button.height / 2 - 1004), 15)
        self.assertIn("确认", known_popups.pick(boxes).label)

    def test_a_page_with_only_a_confirm_is_closed_without_its_words(self):
        for name in ("pvp_rank_fallen", "pvp_rank_up"):
            boxes = self.vision.ocr_boxes(page(name), "x")
            unknown = [box for box in boxes if box.name[:2] not in ("段位", "恭喜")]
            self.assertLess(len(unknown), len(boxes))
            self.assertIsNone(known_popups.pick(unknown, allow_cancel=True))
            button = known_popups.info_page_confirm(unknown, 1920, 1080)
            self.assertLess(abs(button.y + button.height / 2 - 1004), 15)
        boxes = self.vision.ocr_boxes(page("craft_result"), "x")
        self.assertIsNone(known_popups.info_page_confirm(boxes, 1920, 1080))

    def test_result_screens_of_the_daily(self):
        # 2K 2026-12-24: all four were done in the game and not recognised.
        frame = page("event_quick_reward")
        self.assertTrue(self.task(EventBattleTask.EventBattleTask, frame)._quick_result_still_shown())
        frame = page("tower_quick_result")
        tower = self.task(RedemptionTowerTask.RedemptionTowerTask, frame)
        self.assertTrue(tower._result_visible(frame))
        self.assertFalse(tower._dialog_visible(frame))  # its 「Quick Battle(9)」
        frame = page("craft_result")
        craft = self.task(CraftGearTask.CraftGearTask, frame)
        text = craft._boxes_text(craft._roi_boxes(frame, CraftGearTask.RESULT_ROI, "x"))
        self.assertIn("强化结果", text)
        self.assertEqual((1, 1), CraftGearTask.parse_craft_result(text))
        frame = page("pvp_repeat_results")
        self.assertTrue(self.task(PVPTask.PVPTask, frame)._repeat_result_up())

    def test_multiplier_setting_dialog(self):
        # 4K 2026-12-26: the title was cut on both sides and every control sits
        # lower than on the Chinese clients, so 10 instead of 20 was refused.
        frame = page("pvp_multiplier_setting")
        task = self.task(PVPTask.PVPTask, frame)
        task.config = {}
        clicks = []
        task.operate_click = lambda x, y, **_k: clicks.append((x * 1920, y * 1080)) or True
        self.assertTrue(task._open_multiplier_setting())
        self.assertEqual(20, task._setting_multiplier_value())
        self.assertTrue(task._setting_multiplier_matches(20))
        self.assertFalse(task._setting_multiplier_matches(10))
        self.assertTrue(task._setting_dialog_open(20))
        clicks.clear()
        task._click_setting_point(PVPTask.PVP_MULTIPLIER_1_OPTION_SCREEN_POINT, 0)
        task._click_setting_point(PVPTask.PVP_MULTIPLIER_40_OPTION_SCREEN_POINT, 0)
        task._click_setting_step("big_minus")
        task._click_setting_step("big_plus")
        task._click_setting_point(PVPTask.PVP_MULTIPLIER_CONFIRM_SCREEN_POINT, 0)
        # MIN, MAX, -5, +5 and 确认 as read on the picture (「−」/「+」 are drawn at y 691).
        for (x, y), (at_x, at_y) in zip(clicks, ((735, 589), (1184, 588), (884, 588), (1034, 588), (1038, 807)), strict=True):
            self.assertLess(abs(x - at_x), 12)
            self.assertLess(abs(y - at_y), 8)
        clicks.clear()
        task._click_setting_step("minus")
        task._click_setting_step("plus")
        self.assertEqual([(677, 691), (1242, 691)], [(round(x), round(y)) for x, y in clicks])

    def test_multiplier_setting_is_not_seen_on_the_main_popup(self):
        task = self.task(PVPTask.PVPTask, page("pvp_repeat_dialog"))
        self.assertFalse(task._setting_dialog_open(40))

    def _confirm_clicks_with_confirm_unread(self, name):
        task = self.task(PVPTask.PVPTask, page(name))
        task.config = {}
        clicks = []
        task.operate_click = lambda x, y, **_k: clicks.append((round(x * 1920), round(y * 1080))) or True
        task._click_ocr_pattern_center = lambda *_a, **_k: False
        task._multiplier_matches = lambda *_a, **_k: bool(clicks)
        task._start_cost_is = lambda _n: False
        task._confirm_setting_multiplier(20, last_round=False)
        return clicks

    def test_unread_confirm_never_presses_battle_start(self):
        # The dialog's 确认 sits over the main popup's Battle Start: once the
        # dialog is closed, the fixed point would start the battle.
        self.assertEqual([], self._confirm_clicks_with_confirm_unread("pvp_repeat_dialog"))
        ((x, y),) = self._confirm_clicks_with_confirm_unread("pvp_multiplier_setting")
        self.assertLess(abs(x - 1038), 12)
        self.assertLess(abs(y - 807), 8)

    def test_chinese_multiplier_setting_stays_where_it_was(self):
        game_language.reset()
        task = object.__new__(PVPTask.PVPTask)
        self.assertEqual(0, task._setting_shift())
        self.assertTrue(task._setting_confirm_point_is_safe())
        self.assertEqual(PVPTask.PVP_SETTING_CONFIRM_REFERENCE_ROI, task._setting_confirm_roi())
        self.assertEqual(
            task._mf_roi(*PVPTask.PVP_MULTIPLIER_SETTING_OCR_REFERENCE_ROI), task._setting_title_roi()
        )

    def test_background_start_under_a_notice(self):
        # 2K 2026-12-25: the fight had started, the daily said it failed.
        frame = page("pvp_started_under_notice")
        self.assertTrue(started_toast_read(self.vision.ocr_text(frame, "x")))
        task = self.task(PVPTask.PVPTask, frame)
        self.assertIsNone(task._repeat_state_on(frame))
        confirmed, left_hits, brightness, gacha = task._home_confirmation_signals(frame)
        self.assertFalse(confirmed)
        self.assertTrue(
            home_confirmation.home_temporary_announcement_detected(
                left_hits=left_hits,
                required_left_hits=home_confirmation.HOME_LEFT_COLUMN_REQUIRED_HITS,
                brightness=brightness,
                brightness_threshold=task._home_p95_threshold(),
                gacha_ocr_text=gacha,
            )
        )

    def test_pack_shelf_title_under_the_mission_banner(self):
        # 2K 2026-12-25: 「Pack Collec|Event Mission … Completed!」 for 10 s.
        frame = page("collection_event_banner")
        task = self.task(PVPTask.PVPTask, frame)
        text = task._ocr_text(frame, name="x", roi=COLLECTION_TITLE_ROI)
        self.assertTrue(task._matches_any(text, list(COLLECTION_TITLE_PATTERNS)), text)

    def test_enhance_setting_of_under_ten_pieces(self):
        # 2K 2026-12-25: the yellow 「5」 is read alone, 「总计5件装备」 was not found
        # and the junk gear stayed.
        task = self.task(JunkGearTask.JunkGearTask, page("junk_setting_5"))
        text = normalize_ocr_text(task._dialog_text())
        self.assertIn("强化设置", text)
        self.assertIn("总计5件装备", text)

    def test_free_diamond_of_the_day(self):
        frame = page("free_diamond_day_card")
        task = self.task(FreeDiamondTask.FreeDiamondTask, frame)
        (card,) = FreeDiamondTask.free_cards(task._reference_boxes(frame, FreeDiamondTask.GRID_ROI, "x"))
        self.assertTrue(card.claimable)
        self.assertEqual(("每日", 0, 1), (card.period, card.bought, card.limit))

    def test_fishing_scene(self):
        task = self.fishing("fish_hud")
        frame = task.next_frame()
        self.assertTrue(task.in_fishing_scene(frame))
        self.assertTrue(task.idle(frame))
        self.assertEqual(0, task._scene_spot(frame))
        self.assertEqual(114, task.bait_count(frame))  # 「14」 in the Chinese clients' region
        self.assertEqual(5 * 60 + 59, scene.minutes_left(task._words(frame, scene.TIME_LEFT_ROI, "x")))
        change = task._find(task._boxes(frame, scene.SCENE_SPOT_ROI_EN, "x"), scene.CHANGE_SPOT_WORDS)
        self.assertGreater(change.x, 370)
        for name in ("fish_result", "fish_bagfull"):
            with self.subTest(name):
                self.assertEqual(name == "fish_result", task.result_card(page(name)))
                self.assertEqual("bag_full" if name == "fish_bagfull" else None, task.cast_refused(page(name)))

    def test_fishing_spot_names(self):
        for index, name in enumerate(
            ("Misty Lake", "Shallow Coastal Waters", "Frosty Strait", "AbyssalMaw", "Atlantis", "Sky Island")
        ):
            box = SimpleNamespace(name=name, x=0, y=0, width=200, height=30, confidence=1.0)
            game_text.fix_boxes([box])
            self.assertEqual(index, scene.spot_of(box.name))

    def test_fishing_shop(self):
        task = self.fishing("fish_shop_buy")
        frame = task.next_frame()
        self.assertTrue(task._shop_open())
        cells = task._shop_cells()  # every rod sold up to 50,000 was read
        self.assertEqual(14, len(cells))
        self.assertTrue(all(cell.owned for cell in cells))
        by_id = {cell.rod.id: cell for cell in cells}
        self.assertGreater(by_id["rod_awakening"].x, by_id["rod_breath_control"].x)
        self.assertIsNotNone(task._find(task._boxes(frame, scene.SHOP_LIST_ROI, "x"), scene.BAIT_NAME_WORDS))
        box = self.fishing("fish_shop_buybox")
        self.assertIsNotNone(box._buy_box())
        self.assertEqual((1, 300), box._buy_amount())
        self.assertIsNone(box._buy_amount(1000))

    def test_fishing_buy_line(self):
        for count in range(scene.BUY_MAX_ONCE + 1):
            total = count * scene.BAIT_PRICE
            for text in (f"{count} {total:,}", f"{count}{total}", f"{count} ① {total:,}", f"{count}0{total}"):
                with self.subTest(text):
                    self.assertEqual((count, total), scene.buy_line_en(text, scene.BAIT_PRICE))
        self.assertEqual((1, 50000), scene.buy_line_en("1 50,000", 50000))
        # The coin's reads at each amount, live 2K 2026-12-22.
        for text, count in (("20 600", 2), ("30 900", 3), ("1,200", 4), ("2 2,100", 7), ("100 3,000", 10), ("206,000", 20)):
            self.assertEqual((count, count * 300), scene.buy_line_en(text, scene.BAIT_PRICE), text)
        for text in ("", "300", "2 350", "10 3,100", "999,000"):
            self.assertIsNone(scene.buy_line_en(text, scene.BAIT_PRICE), text)

    def test_the_fading_buy_box_is_closed_once(self):
        # The second ✕ landed on the rod under it (live 2K 2026-12-22).
        task = self.fishing("fish_shop_buybox")
        clicks = []
        task._click_reference = lambda *point: clicks.append(point)
        shown = iter([object(), object(), None])  # two more frames of the fade
        task._close_buy_box(lambda: next(shown))
        self.assertEqual([scene.BUY_CLOSE_POINT], clicks)
        self.assertIsNone(next(shown, None))

    def test_fishing_gear_page(self):
        task = self.fishing("fish_gear")
        boxes = task._boxes(task.next_frame(), rods.GEAR_ROI, "x")
        self.assertEqual(10, len(rods.gear_cards(boxes)))  # names on two lines too
        self.assertEqual("rod_thread_of_fate", rods.worn_rod(boxes))

    def test_fishing_bait_and_game_auto(self):
        task = self.fishing("fish_bait_dialog")
        boxes = task._boxes(task.next_frame(), scene.BAIT_DIALOG_ROI, "x")
        self.assertIsNotNone(task._find(boxes, scene.BAIT_USE_WORDS))
        self.assertGreater(task._find_button(boxes, scene.CONFIRM_WORDS).x, 960)
        self.assertTrue(task.game_auto_on(page("fish_auto")))
        text = task._words(page("fish_auto_result"), scene.GAME_AUTO_RESULT_ROI, "x")
        self.assertTrue(task._has(text, scene.GAME_AUTO_RESULT_WORDS))

    def test_fishing_back_to_the_dock(self):
        task = self.fishing("fish_return_dock")
        boxes = task._boxes(task.next_frame(), scene.DIALOG_ROI, "x")
        self.assertIsNotNone(task._find(boxes, scene.RETURN_DOCK_WORDS))
        self.assertGreater(task._find_button(boxes, scene.CONFIRM_WORDS).x, 960)

    def test_fishing_sell_button_read_in_two(self):
        """The lossless picture (JPEG reads right): 「Select I」 「Item」."""
        frame = np.full((1080, 1920, 3), 255, np.uint8)
        part = cv2.imread(str(PAGES / "fish_sell_button.png"))
        frame[930:1080, 1280:1920] = part
        task = self.task(FishingTask.FishingTask, frame)
        self.assertGreater(task._sell_button().x, 1560)
        boxes = task._boxes(frame, scene.SELL_ROW_ROI, "x")  # the lower region, joined again
        self.assertIsNotNone(task._find(boxes, scene.SELL_ALL_WORDS), [box.name for box in boxes])

    def test_fishing_other_spot_from_the_boat(self):
        shallow = self.fishing("fish_result_shallow")
        self.assertEqual(1, shallow._scene_spot(shallow.next_frame()))
        boxes = shallow._boxes(shallow.next_frame(), scene.SCENE_SPOT_ROI_EN, "x")
        self.assertGreater(shallow._find(boxes, scene.CHANGE_SPOT_WORDS).x, 500)
        task = self.fishing("fish_move_dialog")
        boxes = task._boxes(task.next_frame(), scene.DIALOG_ROI, "x")
        self.assertIsNotNone(task._find(boxes, scene.MOVE_SPOT_WORDS))
        self.assertIsNotNone(task._find_button(boxes, scene.CONFIRM_WORDS))

    def test_fishing_sale(self):
        bag = self.fishing("fish_filter")
        self.assertTrue(bag._has(bag._title(bag.next_frame()), scene.BAG_TITLE_WORDS))
        rows = [bag._filter_row(bag._filter_list(), kind) for kind in ("all", "normal", "rare")]
        self.assertEqual(sorted(rows), rows)
        self.assertGreater(bag._sell_button().x, 1560)  # not 「Bulk Lock」
        self.assertFalse(bag._selecting())
        self.assertTrue(self.fishing("fish_select_one")._selecting())
        dialog = self.fishing("fish_sell_dialog")
        boxes = dialog._boxes(dialog.next_frame(), scene.DIALOG_ROI, "x")
        self.assertIsNotNone(dialog._find(boxes, scene.SELL_DIALOG_WORDS))
        self.assertGreater(dialog._find_button(boxes, scene.CONFIRM_WORDS).x, 960)

    def test_craft_pages(self):
        listed = page("craft_list_n")
        task = self.task(CraftGearTask.CraftGearTask, listed)
        x, y = CraftGearTask.n_first_cell(task._n_header_boxes(listed))
        self.assertTrue(x == 780 and 855 <= y <= 875, (x, y))  # the first N sword
        dialog = page("craft_auto_dismantle")
        task = self.task(CraftGearTask.CraftGearTask, dialog)
        self.assertTrue(CraftGearTask.is_n_recipe(task._reference_boxes(dialog, CraftGearTask.RECIPE_TITLE_ROI, "x")))
        self.assertTrue(task._auto_dismantle_on())
        text = task._dialog_text()
        self.assertIn(enhance_dialog.AUTO_LAYOUT_TEXT, text)
        self.assertIn(CraftGearTask.CRAFT_COUNT_ROW, text)
        self.assertEqual(5, task._target_value())
        count = task._row_value(
            enhance_dialog.COUNT_ROW_ROI, CraftGearTask.CRAFT_COUNT_ROW, "x", enhance_dialog.COUNT_DIGIT_ROI
        )
        self.assertEqual(1, count)

    def test_puzzle_event_buttons(self):
        names = [box.name for box in self.vision.ocr_boxes(page("event_reward_puzzle"), "x")]
        self.assertIn("全部解锁", names)
        self.assertIn("即刻刷新", names)  # 「Renew」 over 「Now」

    def test_event_exchange_buttons(self):
        # 2K 2026-12-29: 「Exchange x 100」 was no known button, 210 tokens stayed.
        frame = page("event_exchange_210")
        task = self.task(EventRewardTask.EventRewardTask, frame)
        panel = task._reference_boxes(frame, EventRewardTask.PANEL_ROI, "x")
        self.assertFalse(task._page_is_paid(frame, panel, "", "x"))
        buttons = [(word, lit) for word, _box, lit in task._page_buttons(frame, panel, set())]
        self.assertIn(("兑换100次", True), buttons)
        self.assertIn(("兑换1次", True), buttons)
        self.assertEqual("兑换10次", game_text_en.to_cn("Exchange x 10"))
        self.assertEqual("兑换10次", game_text_en.to_cn("Exchangex10"))
        paid = [*panel, SimpleNamespace(name="Full Moon Paid Dia Exchange", x=600, y=600, width=300, height=30)]
        self.assertTrue(task._page_is_paid(frame, paid, "", "x"))

    def test_cook_title_under_the_mission_banner(self):
        # 2K 2026-12-29: 「Cook Leger」; the dishes were made, the step failed.
        # (The banner of the same run laid over the page's real picture.)
        for name in ("cook_title", "cook_title_under_banner"):
            trader = self.trader(page(name))
            with self.subTest(page=name):
                self.assertIsNotNone(trader._generic_cooking_detail_snapshot(page(name)))
        trader = self.trader(page("craft_result"))
        self.assertIsNone(trader._generic_cooking_detail_snapshot(page("craft_result")))

    def test_story_battle_tip_is_no_defeat(self):
        """2K 2026-12-24: the tip 「Use your Characters' skills to defeat your
        enemies!」 stopped 推剧情 as a lost battle on its first turn."""

        def kind(name):
            frame = page(name)
            return story_screen.read(frame, self.vision.ocr_boxes(frame, "x")).kind

        self.assertEqual(story_screen.Kind.BATTLE, kind("story_battle_tip"))
        self.assertEqual(story_screen.Kind.BATTLE, kind("story_battle_turn1"))
        self.assertEqual(story_screen.Kind.DEFEAT, kind("story_battle_defeat"))
        # Won, and its mission line says 「Defeat Ran」: taken for a lost one.
        self.assertEqual(story_screen.Kind.RESULT, kind("story_battle_victory"))
        turn1 = page("story_battle_turn1")
        self.assertTrue(story_screen.turn_one(turn1, self.vision.ocr_boxes(turn1, "x")))

    def test_pack_not_inserted_page(self):
        frame = page("pack_not_inserted")
        boxes = self.vision.ocr_boxes(frame, "x")
        self.assertIn("未插好游戏卡", " ".join(box.name for box in boxes))
        reading = story_screen.read(frame, boxes)
        self.assertEqual((story_screen.Kind.INSERT, (960, 655)), (reading.kind, reading.point))
        self.assertIsNone(story_screen.read_pictures(frame))
        # Its line in words nobody has seen yet: the key cap on black tells it.
        cap = [box for box in boxes if "SPACE" in box.name.upper()]
        self.assertTrue(card_insert.shown(frame, cap))
        self.assertFalse(card_insert.shown(page("travel_confirm"), cap))
        for size in ((1280, 720), (1920, 1080), (2560, 1440)):
            taps = []
            navigator = self.navigator
            with mock.patch.object(self.vision, "click_client", lambda point, *_a, **_k: taps.append(point)):
                sized = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                with mock.patch.object(navigator, "_status", lambda *_a: None):
                    self.assertIs(True, navigator._handle_story_card_intermediate(sized))
            self.assertEqual([(size[0] // 2, round(655 * size[1] / 1080))] * card_insert.TAPS, taps)

    def test_story_quick_quest_pages(self):
        """2K 2026-12-24: 「Carry Out Quick Quest」 was not known, 推剧情 pressed E
        on the same step over and over."""

        def read(name):
            frame = page(name)
            boxes = self.vision.ocr_boxes(frame, "x")
            return story_screen.read(frame, boxes), boxes

        reading, boxes = read("story_quick_quest")
        self.assertEqual(story_screen.Kind.QUICK, reading.kind)
        self.assertLess(abs(reading.point[0] - 1717) + abs(reading.point[1] - 208), 12)
        self.assertRegex(story_screen.quest_text(boxes), r"^cookwithfresh")
        reading, _boxes = read("story_step_list")
        self.assertEqual(story_screen.Kind.LIST_AUTO, reading.kind)
        self.assertLess(abs(reading.point[0] - 1660) + abs(reading.point[1] - 1006), 12)
        reading, _boxes = read("story_step_list_battle")
        self.assertEqual(story_screen.Kind.LIST_BATTLE, reading.kind)
        # E on a step the game does not walk to: the quick pill is pressed
        # first, and without it the banner says the step is the player's.
        reading, boxes = read("story_no_auto")
        self.assertEqual(story_screen.Kind.QUICK, reading.kind)
        self.assertTrue(any("无法自动进行" in box.name for box in boxes))
        # Playing a done story again is the player's choice.
        self.assertEqual(story_screen.Kind.CHAPTER_DONE, read("story_replay_box")[0].kind)

    def test_talos_stage_window(self):
        frame = page("talos_stage_window")
        task = self.task(TalosTask.TalosTask, frame)
        self.assertTrue(task._popup_visible(frame, stage=1))
        self.assertFalse(task._popup_visible(frame, stage=2))
        self.assertIsNotNone(
            task._box_with(task._reference_boxes(frame, TalosTask.POPUP_BATTLE_ROI, "x"), TalosTask.BATTLE_KEYWORDS)
        )
        today = date(2026, 12, 24)
        for line in ("0 Event 20天. left", "Event 20 day(s) left", "0 活动还剩20天"):
            self.assertEqual(date(2027, 1, 13), stages.period_end(line, today), line)

    def test_talos_fight_pages(self):
        frame = page("talos_leave_dialog")
        task = self.task(TalosTask.TalosTask, frame)
        self.assertTrue(task._leave_dialog_visible(frame))
        buttons = task._reference_boxes(frame, TalosTask.LEAVE_DIALOG_ROI, "x")
        self.assertIsNotNone(task._box_with(buttons, TalosTask.CONFIRM_WORDS))
        fight = page("talos_turn1")
        self.assertTrue(fight_vision.single_team(fight, task_ocr(self.task(TalosTask.TalosTask, fight))))
        won = page("talos_victory")
        self.assertTrue(fight_vision.victory_visible(won) or fight_vision.battle_end_visible(won))
        # The same pill leaves 活动每日战斗's result page.
        event = self.task(EventBattleTask.EventBattleTask, won)
        buttons = event._roi_boxes(won, EventBattleTask.RESULT_BUTTONS_ROI, "x")
        self.assertIsNotNone(event._box_with(buttons, (EventBattleTask.RESULT_BACK_TEXT,)))


class OtherClientsTest(unittest.TestCase):
    def test_tab_row_is_not_read_again(self):
        game_language.reset()
        self.addCleanup(game_language.reset)
        read = mock.Mock()
        text = "最近 店长游戏卡 剧情游戏卡 角色游戏卡"
        self.assertEqual(text, tabs.complete_tab_names(text, None, read))
        read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
