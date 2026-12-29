"""死魂之盘 on the English client: pictures of the 2K clone, 2026-12-29 (Leo
「其他的看看英文能不能順利跑」「釣魚 塔洛斯 魂之盤那些」).  Before this the lobby was
not known at all.  Not seen: a locked board."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import SoulWagerTask as module
from src.tasks import story_skip
from src.tasks.soul_wager import missions, screen, token_shop
from src.tasks.SoulWagerTask import SoulWagerTask
from src.utils import game_text_en

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except Exception:  # pragma: no cover - the real OCR is optional here
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "soul_wager"
CARD_AT = (40, 200)  # where card_offer_crop_en.png was cut from


def picture(name):
    found = cv2.imread(str(FIXTURES / f"{name}_en.jpg"))
    assert found is not None, name
    return found


def card_picture():
    crop = cv2.imread(str(FIXTURES / "card_offer_crop_en.png"))
    whole = np.zeros((1080, 1920, 3), np.uint8)
    x, y = CARD_AT
    whole[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return whole


def read_as(*lines):
    """(text, x, y[, width]) as OCR gave them, through the English table."""
    boxes = [
        SimpleNamespace(name=line[0], x=line[1], y=line[2], width=(*line, 120)[3], height=26)
        for line in lines
    ]
    game_text_en.fix_boxes(boxes)
    return boxes


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def boxes(self, frame, roi):
        x, y, w, h = roi
        found = []
        for points, (text, _score) in self.engine.ocr(frame[y : y + h, x : x + w])[0] or []:
            xs, ys = [p[0] + x for p in points], [p[1] + y for p in points]
            found.append(
                SimpleNamespace(
                    name=text,
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                )
            )
        game_text_en.fix_boxes(found)
        return found

    def lobby(self, name):
        frame = picture(name)
        rois = (screen.LIST_ROI, screen.PANE_ROI, screen.BUTTON_ROI)
        return screen.read_lobby(*(self.boxes(frame, roi) for roi in rois))

    def test_the_lobby(self):
        boards = ("癫狂神殿", "癫狂神殿2", "蜥蜴人巢穴", "废弃据点", "废弃据点2")
        cleared, going_on = self.lobby("lobby_cleared_selected"), self.lobby("lobby_run_under_way")
        self.assertEqual((cleared.names, going_on.names), (boards, boards))
        self.assertEqual((cleared.board, cleared.stage, cleared.stages), (1, 5, 5))
        self.assertTrue(cleared.cleared and cleared.can_start)
        self.assertEqual((going_on.board, going_on.stage, going_on.stages), (1, 1, 5))
        self.assertTrue(going_on.under_way and going_on.can_start)
        self.assertGreater(going_on.start[0], 1690)  # 「Forfeit」 is left of it

    def test_the_reset_window(self):
        x, y = screen.reset_confirm(self.boxes(picture("lobby_reset_dialog"), screen.RESET_ROI))
        self.assertLess(abs(x - 1045) + abs(y - 645), 15)

    def test_a_won_fight(self):
        frame = picture("result_won")
        won = screen.read_result(
            self.boxes(frame, screen.RESULT_ROI), self.boxes(frame, screen.RESULT_BUTTONS_ROI)
        )
        self.assertEqual((won.won, won.stage, won.stages, won.tries), (True, 1, 5, 5))
        self.assertGreater(won.on[0], won.leave[0])

    def test_a_lost_fight(self):
        frame = picture("result_lost")
        lost = screen.read_result(
            self.boxes(frame, screen.RESULT_ROI), self.boxes(frame, screen.RESULT_BUTTONS_ROI)
        )
        self.assertEqual((lost.won, lost.stage, lost.stages, lost.tries), (False, 4, 10, 4))

    def test_a_reserved_offer(self):
        """Pressed again on the next look, 预约 was taken back (board 3, stage 6)."""
        frame = picture("shop_reserved")
        tags = screen.read_tags(*(self.boxes(frame, roi) for roi in screen.PRICE_ROIS))
        self.assertEqual([tag.reserved for tag in tags], [False, True, False, False])
        self.assertFalse(any(tag.sold for tag in tags))
        self.assertFalse(screen.talks(self.boxes(frame, (0, 0, 1920, 1080))))  # its notice

    def test_a_card_whose_name_the_common_table_knows_in_part(self):
        frame = card_picture()
        card = screen.read_card(self.boxes(frame, screen.CARD_ROIS[0]))
        self.assertEqual(card.item_id, screen.item_named("Lathel - Herb Tracker"))
        self.assertFalse(screen.talks(self.boxes(frame, (0, 0, 1920, 1080))))

    def test_the_missions(self):
        self.assertTrue(
            missions.on_page(self.boxes(picture("missions_taken"), missions.TITLE_ROI))
        )

    def test_the_token_shop(self):
        frame = picture("token_shop_sold")
        self.assertTrue(token_shop.on_shop(self.boxes(frame, token_shop.TITLE_ROI)))
        self.assertIsNotNone(token_shop.tab_point(self.boxes(frame, token_shop.TAB_ROI)))
        wares = token_shop.read_wares(self.boxes(frame, token_shop.GRID_ROI))
        self.assertEqual({ware.name for ware in wares}, set(token_shop.names()))
        self.assertTrue(all(ware.bought == ware.limit and not ware.left for ware in wares))


    def test_the_amount_window(self):
        """公会商店's, the same window: there the powder costs 2, and OCR finds no
        number that short.  In 魂之盘's shop every price has three digits."""
        boxes = self.boxes(picture("token_box_guild"), token_shop.BOX_ROI)
        self.assertTrue(token_shop.box_up(boxes))
        self.assertIsNone(token_shop.read_box(boxes))
        read = token_shop.read_box(boxes + read_as(("1", 696, 604, 16), ("100", 754, 604, 45)))
        self.assertEqual((read.name, read.amount, read.total), ("精炼粉末", 1, 100))
        self.assertEqual(read.most, 99999)

    def test_the_pages_of_the_other_boards(self):
        frame = picture("lobby_board5")
        rois = (screen.LIST_ROI, screen.PANE_ROI, screen.BUTTON_ROI)
        lobby = screen.read_lobby(*(self.boxes(frame, roi) for roi in rois))
        self.assertEqual((lobby.board, lobby.stages, lobby.cleared), (5, 15, True))


class WordsTest(unittest.TestCase):
    def test_the_amount_line_however_it_is_read(self):
        def window(*numbers):
            line = [(text, 700 + 60 * index, 604, 40) for index, text in enumerate(numbers)]
            return token_shop.read_box(
                read_as(("Refining Powder", 496, 338, 215), *line, ("Buy", 1289, 712, 40))
            )

        for numbers, wanted in (
            (("1", "100"), (1, 100)),
            (("100",), (1, 100)),
            (("1 100",), (1, 100)),
            (("1", "8", "100"), (1, 100)),
            (("10", "1,000"), (10, 1000)),
            (("1,000",), (10, 1000)),
            (("3", "500"), None),
            (("1",), None),
            ((), None),
        ):
            with self.subTest(numbers):
                read = window(*numbers)
                self.assertEqual(read and (read.amount, read.total), wanted)

    BUTTONS = (("Exit", 840, 980), ("Next Stage", 1024, 976))

    def test_the_stage_line_however_it_is_split(self):
        for line in (
            [("Stage Phase 3/5", 864, 494, 175)],
            [("Stage", 864, 494, 65), ("Phase", 928, 494, 66), ("3/5", 993, 495, 43)],
            [("Stage", 864, 494, 65), ("Phase 3/5", 928, 494, 110)],
            [("Stage Phase", 864, 494, 130), ("3/5", 993, 495, 43)],
        ):
            with self.subTest(line):
                boxes = read_as(("VICTORY", 847, 365, 226), *line, ("Attempts 4/5", 881, 605, 141))
                won = screen.read_result(boxes, read_as(*self.BUTTONS))
                self.assertEqual((won.won, won.stage, won.stages, won.tries), (True, 3, 5, 4))

    def pane(self, title, stage):
        listed = read_as(
            ("Board List", 129, 112),
            ("5", 132, 168, 24),
            ("Shrine of Madness", 151, 163, 199),
            ("10Shrine of Madness 2", 129, 235, 240),
            ("10Lizard Lair", 125, 304, 141),
        )
        tries = ("Attempts 5/5", 1457, 327)
        pane = read_as((title, 1461, 119, 225), (stage, 1456, 170, 175), tries)
        return screen.read_lobby(listed, pane, read_as(("Challenge", 1626, 1000)))

    def test_the_icon_and_the_question_mark_glued_to_the_words(self):
        lobby = self.pane("BLizard Lair", "Stage Phase 1/100")
        self.assertEqual((lobby.board, lobby.selected, lobby.stages), (3, "蜥蜴人巢穴", 10))
        lobby = self.pane("Shrine of Madness 2", "Stage Phase 1/10")
        self.assertEqual((lobby.board, lobby.stages), (2, 10))
        lobby = self.pane("Shrine of Madness", "Stage Phase 5/50")
        self.assertEqual((lobby.board, lobby.stage, lobby.stages), (1, 5, 5))

    def test_a_sold_offer(self):
        tags = screen.read_tags(read_as(("SOLD OUT", 1450, 470)), read_as(("7", 1700, 780, 20)))
        self.assertEqual([tag.sold for tag in tags], [True, False, False, False])

    def test_the_upgrade_button_of_a_card(self):
        card = [("Lathel - Herb", 104, 310, 155), ("Tracker +2", 256, 310, 110)]
        for words, level, button in (
            ("Upgrade", 2, True),
            ("Upgrade 3", 2, True),
            ("Upgrade Complete", screen.MAX_LEVEL, False),
        ):
            with self.subTest(words):
                read = screen.read_card(read_as(*card, (words, 200, 760)))
                self.assertEqual((read.level, read.upgrade is not None), (level, button))
        # 强化 stays the word on every other page.
        self.assertEqual(game_text_en.to_cn("Upgrade"), "强化")

    def test_a_whole_line_on_a_card_is_nobody_speaking(self):
        line = "At the start of a fight gain 3 Strength"
        card = [("Lathel - Herb Tracker", 104, 310, 260), (line, 70, 480, 380)]
        self.assertFalse(screen.talks(read_as(*card)))
        self.assertTrue(screen.talks(read_as(*card, (line, 760, 860, 500))))
        self.assertTrue(screen.talks(read_as(card[1])))  # no card there


class OpeningStoryTest(unittest.TestCase):
    """2K clone 2026-12-29: entering played the season's opening story."""

    def test_it_is_known_by_its_pictures(self):
        for name, kind in (
            ("opening_story", story_skip.SKIP),
            ("opening_story_skip", story_skip.SKIP_DIALOG),
        ):
            self.assertEqual(story_skip.reading_of(picture(name)).kind, kind)
        for name in ("lobby_cleared_selected", "token_shop_sold", "result_won"):
            self.assertIsNone(story_skip.reading_of(picture(name)))

    def test_it_is_skipped_on_the_way_to_the_lobby(self):
        task = object.__new__(SoulWagerTask)
        shown = ["story"]
        task.capture_frame = lambda: shown[0]
        task._lobby = lambda: "lobby" if shown[0] == "lobby" else None

        def leave(_task, vision, _where):
            self.assertEqual(vision.capture(), "story")
            shown[0] = "lobby"
            return "left"

        with mock.patch.multiple(
            module.story_skip,
            reading_of=lambda frame: frame == "story" or None,
            leave_story=mock.Mock(side_effect=leave),
        ):
            left = module.story_skip.leave_story
            self.assertEqual(task._lobby_past_story(), "lobby")
            self.assertEqual(task._lobby_past_story(), "lobby")
        self.assertEqual(left.call_count, 1)


if __name__ == "__main__":
    unittest.main()
