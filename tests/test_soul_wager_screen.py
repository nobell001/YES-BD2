"""死魂之盘's pages, read by the real OCR from 简中 pictures (4K clone
2026-12-25).  The 繁中 client's pages were not seen yet."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.soul_wager import screen
from src.tasks.soul_wager.items import all_items, item
from src.tasks.soul_wager.teams import closest_board, known_board, season
from src.utils import game_text

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except Exception:  # pragma: no cover - the real OCR is optional here
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "soul_wager"
OTHER_PAGES = sorted(
    path.name
    for path in FIXTURES.glob("*.jpg")
    if path.name.startswith(("lobby", "shop", "result", "token", "missions", "opening"))
)


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    @staticmethod
    def picture(name):
        name = name if name.endswith("_tw") else f"{name}_cn"
        return cv2.imread(str(FIXTURES / f"{name}.jpg"))

    def boxes(self, picture, roi):
        x, y, w, h = roi
        found = []
        for points, (text, _score) in self.engine.ocr(picture[y : y + h, x : x + w])[0] or []:
            xs, ys = [p[0] + x for p in points], [p[1] + y for p in points]
            found.append(
                SimpleNamespace(
                    name=game_text.to_tool_text(text, False),
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                )
            )
        return found

    def read(self, name):
        picture = self.picture(name)
        rois = (screen.LIST_ROI, screen.PANE_ROI, screen.BUTTON_ROI)
        return screen.read_lobby(*(self.boxes(picture, roi) for roi in rois))

    def test_the_page_that_asks_pve_or_pvp_is_known(self):
        """Game v2.42.10, 2K clone 2027-01-01 (繁中; 「PVE模式」 is written the
        same in 简中): the tool waited on it for the lobby, four entries."""
        picture = self.picture("mode_page_tw")
        x, y = screen.pve_point(self.boxes(picture, screen.MODE_ROI))
        self.assertLess(abs(x - 777) + abs(y - 571), 30)
        # Its 「棋盤列表」 is not the lobby's.
        self.assertIsNone(self.read("mode_page_tw"))

    def test_no_other_page_asks_pve_or_pvp(self):
        for name in OTHER_PAGES:
            with self.subTest(name=name):
                picture = cv2.imread(str(FIXTURES / name))
                self.assertIsNone(screen.pve_point(self.boxes(picture, screen.MODE_ROI)))

    def test_an_open_board_can_be_started(self):
        lobby = self.read("lobby_board1_open")
        self.assertEqual((len(lobby.names), lobby.selected, lobby.board), (5, "癫狂神殿", 1))
        self.assertEqual((lobby.stage, lobby.stages, lobby.tries), (1, 5, 5))
        self.assertTrue(lobby.can_start)
        self.assertFalse(lobby.locked)

    def test_a_locked_board_cannot(self):
        lobby = self.read("lobby_board2_locked")
        self.assertEqual((lobby.selected, lobby.stage, lobby.stages), ("癫狂神殿2", 1, 10))
        self.assertTrue(lobby.locked)
        self.assertFalse(lobby.can_start)

    def test_a_run_under_way_is_gone_on_with_the_right_button(self):
        lobby = self.read("lobby_run_under_way")
        self.assertEqual((lobby.stage, lobby.stages, lobby.under_way), (4, 5, True))
        self.assertGreater(lobby.start[0], 1690)  # 「放弃」 ends at about 1640

    def test_the_next_board_is_selected_after_a_clear(self):
        lobby = self.read("lobby_board1_cleared")
        self.assertEqual((lobby.board, lobby.stage, lobby.stages), (2, 1, 10))
        self.assertTrue(lobby.can_start)
        self.assertFalse(lobby.under_way)

    def test_the_board_s_picture_read_as_a_word_is_no_name(self):
        lobby = self.read("lobby_board5_locked")  # 「国」 stood left of it, live 2026-12-25
        self.assertEqual((lobby.board, lobby.locked, lobby.to_play), (5, True, False))

    def test_a_cleared_board_says_so(self):
        lobby = self.read("lobby_cleared_selected")
        self.assertEqual((lobby.board, lobby.stage, lobby.tries), (1, 5, 5))
        self.assertTrue(lobby.cleared and lobby.can_start)
        self.assertFalse(lobby.to_play or lobby.under_way)

    # -- shop --

    def shop(self, name):
        picture = self.picture(name)
        stage = screen.shop_stage(
            self.boxes(picture, screen.SHOP_TITLE_ROI), self.boxes(picture, screen.SHOP_BUTTONS_ROI)
        )
        coins = screen.read_coins(self.boxes(picture, screen.COINS_ROI))
        return stage, coins, screen.read_tags(*(self.boxes(picture, r) for r in screen.PRICE_ROIS))

    def test_a_fresh_shop(self):
        self.assertEqual(self.shop("shop_stage1"), (1, 25, (screen.Tag(),) * 4))

    def test_a_lowered_price(self):
        stage, coins, tags = self.shop("shop_stage4")
        self.assertEqual((stage, coins), (4, 16))
        self.assertEqual([tag.sale for tag in tags], [None, 3, None, None])

    def test_a_reserved_offer(self):
        _stage, coins, tags = self.shop("shop_sale_reserved")
        self.assertEqual(coins, 19)
        self.assertEqual([tag.sale for tag in tags], [2, None, None, None])
        self.assertEqual([tag.reserved for tag in tags], [False, True, False, False])

    def test_sold_offers(self):
        _stage, _coins, tags = self.shop("shop_sold_out")
        self.assertEqual([tag.sold for tag in tags], [False, False, True, True])

    def test_a_held_piece_shows_the_sell_place(self):
        words = {
            name: "".join(box.name for box in self.boxes(self.picture(name), screen.SELL_ROI))
            for name in ("shop_piece_held", "shop_stage4")
        }
        self.assertIn(screen.SELL_WORD, words["shop_piece_held"])
        self.assertNotIn(screen.SELL_WORD, words["shop_stage4"])

    # -- cards --

    def card(self, name):
        picture = self.picture(name)
        cards = [screen.read_card(self.boxes(picture, roi)) for roi in screen.CARD_ROIS]
        return picture, next((card for card in cards if card is not None), None)

    def test_an_offers_card(self):
        _picture, card = self.card("card_offer")
        self.assertEqual((item(card.item_id).name, card.level), ("杰尼斯－水上守护者", 0))
        self.assertIsNone(card.upgrade)
        self.assertEqual(item(self.card("card_gear")[1].item_id).kind, "equipment")

    def test_our_units_card_has_its_level_and_button(self):
        picture, card = self.card("card_level1")
        self.assertEqual((item(card.item_id).name, card.level), ("艾玛－麻烦问题儿童", 1))
        self.assertTrue(screen.upgrade_lit(picture, card.upgrade))

    def test_the_costumes_cap_is_a_grey_button(self):
        picture, card = self.card("card_capped")
        self.assertEqual((card.item_id, card.level), (10036, 2))
        self.assertFalse(screen.upgrade_lit(picture, card.upgrade))

    def test_a_piece_on_the_left_opens_its_card_on_the_right(self):
        # Live 2026-12-25, board 2 stage 8: read as 「没点到」 six times, then the run stopped.
        picture, card = self.card("card_right")
        self.assertEqual((item(card.item_id).name, card.level), ("阿里内斯－活力祭司", 0))
        self.assertGreater(card.upgrade[0], screen.CARD_SHIFT)
        self.assertTrue(screen.upgrade_lit(picture, card.upgrade))

    def test_the_last_level(self):
        # Its rainbow 「+5」 is not read; 「升级完成」 stands where the button was.
        card = self.card("card_level5")[1]
        self.assertEqual((card.item_id, card.level, card.upgrade), (10005, 5, None))

    def test_no_card_open(self):
        self.assertIsNone(self.card("shop_stage4")[1])

    # -- result --

    def result(self, name):
        picture = self.picture(name)
        rois = (screen.RESULT_ROI, screen.RESULT_BUTTONS_ROI)
        return screen.read_result(*(self.boxes(picture, roi) for roi in rois))

    def test_results(self):
        won, lost, cleared = (self.result(f"result_{one}") for one in ("won", "lost", "cleared"))
        self.assertEqual((won.won, won.stage, won.tries), (True, 1, 4))
        self.assertEqual((lost.won, lost.stage, lost.tries), (False, 0, 4))
        self.assertEqual((cleared.won, cleared.stage, cleared.stages), (True, 5, 5))
        self.assertIsNone(cleared.on)
        self.assertGreater(won.on[0], won.leave[0])
        self.assertIsNone(self.result("shop_stage4"))

    def test_a_result_with_its_question_marks_read_beside_the_counts(self):
        # 「3/10」 + 「2」, 「4/5」 + 「?」: the run waited 300 s on this page, live 2026-12-25.
        lost = self.result("result_lost_stage4")
        self.assertEqual((lost.won, lost.stage, lost.stages, lost.tries), (False, 3, 10, 4))

    def test_the_window_before_a_cleared_board_is_played_again(self):
        window = self.boxes(self.picture("lobby_reset_dialog"), screen.RESET_ROI)
        x, y = screen.reset_confirm(window)
        self.assertLess(abs(x - 1044) + abs(y - 629), 15)
        lobby = self.boxes(self.picture("lobby_cleared_selected"), screen.RESET_ROI)
        self.assertIsNone(screen.reset_confirm(lobby))

    # -- the 繁中 game, 4K clone 2026-12-26 --

    def test_the_lobby_in_traditional_chinese(self):
        lobby = self.read("lobby_board4_cleared_tw")
        self.assertEqual((lobby.board, lobby.stage, lobby.stages, lobby.tries), (4, 15, 15, 5))
        self.assertTrue(lobby.cleared and lobby.can_start)
        self.assertTrue(known_board(lobby.selected, lobby.stages))
        self.assertEqual(
            [closest_board(name, stages) for name, stages in zip(lobby.names, (5, 10, 10, 15, 15))],
            list(season()["boards"]),
        )

    def test_the_window_before_a_board_is_played_again_in_traditional_chinese(self):
        # 「通關紀錄重置」: the words stand the other way round.
        window = self.boxes(self.picture("lobby_reset_dialog_tw"), screen.RESET_ROI)
        x, y = screen.reset_confirm(window)
        self.assertLess(abs(x - 1044) + abs(y - 629), 15)
        lobby = self.boxes(self.picture("lobby_board4_cleared_tw"), screen.RESET_ROI)
        self.assertIsNone(screen.reset_confirm(lobby))

    def test_the_shop_and_cards_in_traditional_chinese(self):
        stage, coins, tags = self.shop("shop_sold_out_tw")
        self.assertEqual((stage, coins), (1, 18))
        self.assertEqual([tag.sold for tag in tags], [False, False, True, False])
        self.assertEqual([tag.sale for tag in tags], [None, 2, None, None])
        picture, card = self.card("card_level0_tw")
        self.assertEqual((card.item_id, card.level), (10036, 0))
        self.assertTrue(screen.upgrade_lit(picture, card.upgrade))
        self.assertTrue(item(self.card("card_tile_tw")[1].item_id).is_tile)

    def test_nobody_speaks_in_a_shop_or_a_result(self):
        """Then nothing is pressed away, YES-BD2 #193."""
        for name in (
            "shop_stage1",
            "shop_stage4",
            "shop_sale_reserved",
            "shop_sold_out",
            "shop_sold_out_tw",
            "lobby_run_under_way",
            "result_won",
            "result_won_tw",
            "result_lost",
        ):
            with self.subTest(name):
                boxes = self.boxes(self.picture(name), (0, 0, 1920, 1080))
                self.assertGreater(len(boxes), 3)
                self.assertFalse(screen.talks(boxes), [box.name for box in boxes])

    def test_a_result_in_traditional_chinese(self):
        won = self.result("result_won_tw")
        self.assertEqual((won.won, won.stage, won.stages, won.tries), (True, 1, 15, 5))
        self.assertGreater(won.on[0], won.leave[0])


class RowsTest(unittest.TestCase):
    def test_the_tutorial_s_lines_are_somebody_speaking(self):
        def said(text):
            return SimpleNamespace(name=text, x=700, y=600, width=400, height=28)

        for line in (
            "芦笛娜",
            "蘆笛娜",
            "点击商店道具下方的价签，即",
            "再次點擊已預約道具的價格標籤，",
            "Click the price tag under a shop item",
        ):
            self.assertTrue(screen.talks([said(line)]), line)
        for word in (
            "确认阵形",
            "STAGE.1 BATTLE",
            "Confirm Formation",
            "Refresh List 1",
            "50/50",
            "Out of StaminaOut of Stamina",
            "OUT OF STANOUT OF STAMINA",
        ):
            self.assertFalse(screen.talks([said(word)]), word)

    def test_another_page_is_not_the_lobby(self):
        other = [SimpleNamespace(name="游戏卡珍藏集", x=239, y=30, width=200, height=30)]
        self.assertIsNone(screen.read_lobby(other, other, other))
        self.assertIsNone(screen.shop_stage(other, other))
        self.assertIsNone(screen.read_card(other))
        self.assertIsNone(screen.read_result(other, other))

    def test_a_plus_read_as_the_character_for_ten_is_still_the_level(self):
        for name in ("鲁一小紅帽十2", "鲁－小红帽+2", "鲁－小紅帽＋2"):
            with self.subTest(name):
                line = [SimpleNamespace(name=name, x=120, y=310, width=200, height=28)]
                card = screen.read_card(line)
                self.assertEqual((card.item_id, card.level), (screen.item_named("鲁－小红帽"), 2))
        for one in screen.all_items().values():
            self.assertNotIn("十", one.name + one.name_tw, one.name)

    def test_rows_are_pressed_on_their_names(self):
        self.assertEqual(screen.row_point(1), (270, 179))
        self.assertEqual(screen.row_point(5), (270, 459))

    def test_cells_are_where_they_are_drawn(self):
        # Drops that landed there, 4K clone 2026-12-25.
        for cell, spot in {(3, 5): (960, 753), (4, 3): (1061, 592), (4, 2): (1060, 514)}.items():
            x, y = screen.cell_point(cell)
            self.assertLess(abs(x - spot[0]) + abs(y - spot[1]), 6, cell)


class HeldPieceTest(unittest.TestCase):
    def test_the_cells_under_a_held_piece_are_seen_by_their_light(self):
        """4K clone 2026-12-25: a unit off the tiles, a tile half over another,
        a unit after one turn; and nothing held."""
        for name, green, red in (
            ("held_red", set(), {(1, 2), (2, 2)}),
            ("held_mixed", {(4, 5), (5, 5)}, {(4, 4), (5, 4)}),
            ("held_turned", {(3, 4), (3, 5)}, set()),
            ("shop_stage4", set(), set()),
        ):
            picture = cv2.imread(str(FIXTURES / f"{name}_cn.jpg"))
            for size in ((1920, 1080), (1280, 720), (2560, 1440)):
                with self.subTest(name=name, size=size):
                    seen = screen.lit_cells(cv2.resize(picture, size, interpolation=cv2.INTER_AREA))
                    self.assertEqual(seen, (green, red))


class NamesTest(unittest.TestCase):
    def test_every_name_is_its_own_in_both_scripts(self):
        for one in all_items().values():
            with self.subTest(one.name):
                self.assertEqual(screen.item_named(one.name), one.id)
                self.assertEqual(screen.item_named(one.name.replace("－", "一")), one.id)
                self.assertEqual(
                    screen.item_named(game_text.to_tool_text(one.name_tw, True)), one.id
                )

    def test_a_misread_character_is_forgiven_but_a_guess_is_not(self):
        self.assertEqual(screen.item_named("悠丝缇业一皎洁死神"), 10036)
        self.assertIsNone(screen.item_named("悠丝缇亚"))
        self.assertIsNone(screen.item_named("战斗开始"))


if __name__ == "__main__":
    unittest.main()


class ModePageTest(unittest.TestCase):
    """Which of the two cards is pressed, from the words alone."""

    @staticmethod
    def box(name, x, y, raw=""):
        return SimpleNamespace(name=name, x=x - 60, y=y - 15, width=120, height=30, game_raw=raw)

    def test_pve_is_pressed_in_every_language(self):
        for pve, pvp, raw in (
            ("PVE模式", "PVP模式", False),
            ("PvE模式", "PvP模式", False),
            ("PVE Mode", "PVP Mode", True),
        ):
            with self.subTest(pve=pve):
                boxes = [
                    self.box(pve, 777, 571, pve if raw else ""),
                    self.box(pvp, 1140, 569, pvp if raw else ""),
                ]
                self.assertEqual(screen.pve_point(boxes), (777, 571))

    def test_nothing_is_pressed_on_a_guess(self):
        pve, pvp = self.box("PVE模式", 777, 571), self.box("PVP模式", 1140, 569)
        self.assertIsNone(screen.pve_point([pvp]))
        self.assertIsNone(screen.pve_point([pve]))
        self.assertIsNone(screen.pve_point([self.box("PVP模式", 777, 571), pvp]))
        # Not side by side, PVE on the left.
        self.assertIsNone(screen.pve_point([self.box("PVE模式", 1140, 700), pvp]))
        self.assertIsNone(screen.pve_point([self.box("PVE模式", 1400, 569), pvp]))
