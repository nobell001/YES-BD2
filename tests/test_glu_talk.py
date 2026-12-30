"""格鲁Talk (Leo 2026-12-22): 3 free 相遇 a day for all characters together,
chats answered, stories skipped, someone new met in 格鲁菲餐厅.

The flow runs against a small stand-in for the game made of the real 繁中
frames (tests/fixtures/glu_talk), read by the real OCR.  The 简中 client's
pages were never seen: its words are only tested as text."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2

import src.tasks.claim_page as claim_page
import src.tasks.GluTalkTask as module
from src.tasks.glu_talk import screen
from src.tasks.GluTalkTask import DINER, HOME, GluTalkTask
from src.utils import game_text
from src.utils.press_confirm import press_and_confirm, wait_for

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except Exception:  # pragma: no cover - the real OCR is optional here
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "glu_talk"
GIFT = "chat_gift_free0_bought3_cn"
_frames, _reads, _engine = {}, {}, []


def frame(name):
    if name not in _frames:
        _frames[name] = cv2.imread(str(FIXTURES / f"{name}.jpg"))
        assert _frames[name] is not None, name
    return _frames[name]


def read(picture, roi):
    """The real OCR on ``roi``, in the tool's words as on a 繁中 client."""
    x, y, w, h = roi
    crop = picture[y : y + h, x : x + w]
    key = (roi, hash(crop.tobytes()))
    if key not in _reads:
        if not _engine:
            _engine.append(ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False))
        found = []
        for points, (text, score) in _engine[0].ocr(crop)[0] or []:
            if score < 0.2:
                continue
            xs, ys = [p[0] + x for p in points], [p[1] + y for p in points]
            found.append(
                SimpleNamespace(
                    name=game_text.to_tool_text(text, True),
                    x=min(xs), y=min(ys), width=max(xs) - min(xs), height=max(ys) - min(ys),
                )
            )
        _reads[key] = found
    return _reads[key]


def regulars_page(full):
    """熟客錄 of the 繁中 client; ``full``: three regulars at 3/3 visits."""
    return frame("regulars_three_full_tw" if full else "regulars_none_full_tw")


def words(*rows, traditional=False):
    """Boxes from (text, centre x, centre y)."""
    return [
        SimpleNamespace(
            name=game_text.to_tool_text(text, True) if traditional else text,
            x=x - 10 * len(text), y=y - 12, width=20 * len(text), height=24,
        )
        for text, x, y in rows
    ]


class ColourTest(unittest.TestCase):
    def test_window_is_open_only_when_its_bar_is_lit(self):
        for name in ("contacts_unmet_tw", "chats_unread_left3_tw", "chat_ended_left3_tw", "chats_none_left0_tw"):
            self.assertTrue(screen.window_lit(frame(name)), name)
        for name in ("event_dialog_tw", "skip_dialog_tw", "reward_tw", "cg_page_tw", "diner_guest_in_tw", "home_entry_tw"):
            self.assertFalse(screen.window_lit(frame(name)), name)
        self.assertFalse(screen.window_lit(None))

    def test_answer_bar_is_found_by_colour(self):
        # The answer is 「……」: no word to read.
        ((x, y),) = screen.answer_bars(frame("chat_answer_dots_left1_tw"))
        self.assertTrue(1240 <= x <= 1300 and 806 <= y <= 824, (x, y))
        for name in ("chat_event_card_left3_tw", "chat_after_event_left2_tw", "chat_ended_left3_tw", "contacts_unmet_tw"):
            self.assertEqual([], screen.answer_bars(frame(name)), name)

    def test_blue_number_marks_the_row(self):
        self.assertEqual([425], screen.unread_rows(frame("chats_unread_left3_tw")))
        for name in ("chats_none_left0_tw", "chat_ended_left3_tw", "contacts_met_left0_tw"):
            self.assertEqual([], screen.unread_rows(frame(name)), name)

    def test_tabs(self):
        self.assertTrue(screen.chats_tab_lit(frame("chats_unread_left3_tw")))
        self.assertTrue(screen.chats_tab_lit(frame("chats_none_left0_tw")))
        self.assertFalse(screen.chats_tab_lit(frame("contacts_unmet_tw")))
        self.assertTrue(screen.contacts_tab_lit(frame("contacts_met_left0_tw")))

    def test_pink_bubble_says_someone_new_is_in(self):
        self.assertTrue(screen.guest_bubble(frame("diner_guest_in_tw")))
        self.assertFalse(screen.guest_bubble(frame("diner_nobody_new_tw")))
        self.assertFalse(screen.guest_bubble(frame("diner_camera_locked_tw")))

    def test_other_window_sizes_read_the_same(self):
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                self.assertTrue(screen.window_lit(cv2.resize(frame("chats_unread_left3_tw"), size)))
                self.assertFalse(screen.window_lit(cv2.resize(frame("event_dialog_tw"), size)))
                (row,) = screen.unread_rows(cv2.resize(frame("chats_unread_left3_tw"), size))
                self.assertAlmostEqual(425, row, delta=3)
                self.assertEqual(1, len(screen.answer_bars(cv2.resize(frame("chat_answer_dots_left1_tw"), size))))
                self.assertTrue(screen.guest_bubble(cv2.resize(frame("diner_guest_in_tw"), size)))

    def test_a_darker_or_brighter_screen_reads_the_same(self):
        for gain, lift in ((0.75, 0), (1.15, 0), (0.85, 25)):
            with self.subTest(gain=gain, lift=lift):
                def shown(name, gain=gain, lift=lift):
                    return cv2.convertScaleAbs(frame(name), alpha=gain, beta=lift)

                self.assertTrue(screen.window_lit(shown("chats_unread_left3_tw")))
                self.assertFalse(screen.window_lit(shown("event_dialog_tw")))
                self.assertEqual([425], screen.unread_rows(shown("chats_unread_left3_tw")))
                self.assertEqual(1, len(screen.answer_bars(shown("chat_answer_dots_left1_tw"))))


class WordTest(unittest.TestCase):
    def test_meetings_left(self):
        for digit, header, left in (
            ("3", "今日剩余相遇|3", 3),
            ("", "今日剩余相遇1", 1),  # the lone 1 is missed by the small look
            ("", "今日剩余相遇11", 1),  # 「| 1」 with the bar read as a 1
            ("0", "今日剩余相遇|0", 0),
            ("", "今日剩余相遇", None),
            ("", "", None),
        ):
            with self.subTest(digit=digit, header=header):
                self.assertEqual(left, screen.meetings_left(digit, header))

    def test_free_and_bought_ones(self):
        for free, bought, header, counts in (
            ("0", "3", "日的剩余相遇|0+3", (0, 3)),
            ("2", "+1", "今日剩余相遇2+1", (2, 1)),
            ("", "3", "今日剩余相遇|1+3", (1, 3)),
            ("0", "", "今日剩余相遇0+2", (0, 2)),
            ("", "3", "今日剩余相遇+3", None),
            ("", "", "", None),
        ):
            with self.subTest(free=free, bought=bought, header=header):
                self.assertEqual(counts, screen.free_and_bought(free, bought, header))

    def test_gift_button(self):
        for traditional, label, taken in ((True, "領取禮物", "已領取禮物"), (False, "领取礼物", "已领取礼物")):
            title = ("禮物" if traditional else "礼物", 1178, 513)
            self.assertIsNone(screen.gift_button(words(title, (taken, 1273, 778), traditional=traditional)))
            rows = words(title, (label, 1273, 778), traditional=traditional)
            self.assertEqual((1273, 778), screen.centre(screen.gift_button(rows)))
        self.assertIsNone(screen.gift_button(words(("你领取礼物了吗？", 1273, 778))))

    def test_same_name_one_character_misread(self):
        self.assertTrue(screen.name_in("名人兔女郎罗安", ["名人兔女郞罗安"]))
        self.assertFalse(screen.name_in("名人兔女郎罗安", ["代号o爱丽洁", "白日梦兔女郎墨菲亚"]))
        self.assertFalse(screen.name_in("y425", ["y518"]))

    def test_unread_count(self):
        for text, traditional, count in (("未讀訊息 1", True, 1), ("未读讯息0", False, 0), ("未读消息2", False, 2), ("嚴某", True, None)):
            self.assertEqual(count, screen.unread_count(game_text.to_tool_text(text, traditional)), text)

    def test_event_button_is_not_the_done_or_replay_one(self):
        for traditional, button, done, replay in (
            (True, "2 進行相遇事件", "2 已完成相遇事件", "重播相遇事件"),
            (False, "2进行相遇事件", "2已完成相遇事件", "重播相遇事件"),
        ):
            rows = words((done, 1290, 486), (replay, 1330, 709), traditional=traditional)
            self.assertIsNone(screen.event_button(rows))
            rows += words((button, 1289, 813), traditional=traditional)
            self.assertEqual((1289, 813), screen.centre(screen.event_button(rows)))

    def test_only_an_end_line_at_the_bottom_ends_the_chat(self):
        for traditional, line in (
            (True, "EP1. 對話結束"), (True, "EXTRA03. 對話結束"), (True, "EP10.對話結束"),
            (False, "EP2.对话结束"), (False, "EXTRA01. 对话结束"),
        ):
            with self.subTest(line=line):
                rows = words(("嗯！", 1150, 761), (line, 1273, 830), traditional=traditional)
                self.assertTrue(screen.chat_ended(rows))
                self.assertFalse(screen.chat_ended(rows + words(("新訊息", 1150, 860))))
        self.assertFalse(screen.chat_ended([]))
        self.assertFalse(screen.chat_ended(words(("對話結束了嗎？", 1150, 830), traditional=True)))

    def test_event_dialog_and_its_times(self):
        for traditional, rows, times in (
            (True, (("是否進行相遇事件？", 958, 516), ("可進行次數：3次", 960, 555), ("取消", 857, 682), ("確認", 1062, 682)), 3),
            (False, (("是否进行相遇事件？", 958, 516), ("可进行次数：0次", 960, 555), ("取消", 857, 682), ("确认", 1062, 682)), 0),
        ):
            boxes = words(*rows, traditional=traditional)
            self.assertEqual(screen.SCENE_EVENT, screen.dialog_scene(boxes))
            self.assertEqual(times, screen.event_times(boxes))
            self.assertFalse(screen.costs_something(boxes))
        self.assertEqual(3, screen.event_times(words(("可進行次數：0+3次", 960, 555), traditional=True) + boxes[:1]))
        self.assertTrue(screen.costs_something(words(("使用鑽石 30 補充次數", 960, 555), traditional=True)))
        self.assertTrue(screen.costs_something(words(("是否购买相遇次数？", 960, 555))))

    def test_overlays_by_their_words(self):
        skip = (("跳過對話", 958, 309), ("取消", 874, 780), ("確認", 1045, 779))
        self.assertEqual(screen.SCENE_SKIP, screen.dialog_scene(words(*skip, traditional=True)))
        skip = (("跳过对话", 958, 309), ("取消", 874, 780), ("确认", 1045, 779))
        self.assertEqual(screen.SCENE_SKIP, screen.dialog_scene(words(*skip)))
        self.assertEqual(screen.SCENE_REWARD, screen.dialog_scene(words(("獲得好感度獎勵", 959, 390), traditional=True)))
        self.assertEqual(screen.SCENE_REWARD, screen.dialog_scene(words(("获得好感度奖励", 959, 390))))
        self.assertEqual(screen.SCENE_CG, screen.dialog_scene([], game_text.to_tool_text("獲得好感度動畫！", True)))
        self.assertEqual("", screen.dialog_scene(words(("嗯！", 959, 390)), ""))

    def test_answer_by_its_label_when_the_bar_is_not_seen(self):
        for traditional, label in ((True, "傳送訊息"), (False, "传送讯息"), (False, "发送消息")):
            self.assertEqual((1268, 814), screen.answer_point(None, words((label, 1090, 767), traditional=traditional)))

    def test_entry_point_is_above_its_label(self):
        for traditional, label in ((True, "格魯Talk"), (False, "格鲁Talk")):
            self.assertEqual((264, 262), screen.entry_point(words((label, 264, 299), traditional=traditional)))
        self.assertIsNone(screen.entry_point(words(("亲密度", 362, 299))))

    def test_entry_point_when_the_three_labels_come_as_one_line(self):
        # English client, 2K 2026-12-22: 「GluTalk Rapport Arcade」 in one box,
        # its middle is 亲密度.
        for raw, name in (
            ("GluTalk Rapport Arcade", "格鲁TALK 亲密度街机游戏"),
            ("", "格鲁Talk 亲密度 街机游戏"),
        ):
            box = SimpleNamespace(name=name, game_raw=raw, x=220, y=286, width=280, height=26)
            x, y = screen.entry_point([box])
            self.assertTrue(abs(x - 264) <= 12 and abs(y - 262) <= 4, (x, y, name))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealFrameTest(unittest.TestCase):
    def test_someone_not_met_yet_has_no_heart(self):
        for name, count in (("contacts_unmet_tw", 1), ("contacts_met_left0_tw", 0)):
            picture = frame(name)
            self.assertEqual(count, len(screen.unmet_names(picture, read(picture, screen.CONTACTS_ROI))), name)

    def test_every_frame_shows_its_own_scene(self):
        expected = {"event_dialog_tw": "event", "skip_dialog_tw": "skip", "reward_tw": "reward", "cg_page_tw": "cg"}
        for path in sorted(FIXTURES.glob("*.jpg")):
            picture = frame(path.stem)
            banner = screen.joined(read(picture, screen.CG_BANNER_ROI))
            self.assertEqual(
                expected.get(path.stem, ""), screen.dialog_scene(read(picture, screen.DIALOG_ROI), banner), path.stem
            )

    def test_regulars_page_with_and_without_a_full_one(self):
        picture = frame("regulars_none_full_tw")
        self.assertIn("熟客录", screen.joined(read(picture, claim_page.PAGE_TITLE_ROI)))
        self.assertIn("来访次数", screen.joined(read(picture, screen.REGULARS_CARDS_ROI)))
        for full in (False, True):
            page = regulars_page(full)
            (box,) = read(page, screen.REGULARS_CLAIM_ROI)
            self.assertIn(screen.text_of(box), screen.REGULARS_CLAIM_WORDS)
            self.assertEqual(not full, claim_page.claim_button_dimmed(page, box))

    def test_gift_card_with_bought_ones_beside_the_count(self):
        # A player's 简中 client, 2026-12-25.
        for size in ((1920, 1080), (2560, 1440)):
            picture = cv2.resize(frame(GIFT), size)
            self.assertTrue(screen.bought_shown(picture), size)
        picture = frame(GIFT)
        self.assertEqual([425, 518, 706], screen.unread_rows(picture))
        self.assertEqual("0", screen.joined(read(picture, screen.FREE_DIGIT_ROI)))
        self.assertIn("+3", screen.joined(read(picture, screen.COUNT_ROI)))
        boxes = read(picture, screen.PANE_ROI)
        x, y = screen.centre(screen.gift_button(boxes))
        self.assertTrue(abs(x - 1274) <= 10 and abs(y - 778) <= 10, (x, y))
        self.assertFalse(screen.chat_ended(boxes))
        names = [screen.joined(read(picture, screen.row_name_roi(row))) for row in (425, 518, 706)]
        self.assertIn("罗安", names[0])
        self.assertIn("内布利斯", names[1])
        for path in sorted(FIXTURES.glob("*_tw.jpg")):
            self.assertFalse(screen.bought_shown(frame(path.stem)), path.stem)

    def test_event_dialog_says_three_free_times(self):
        boxes = read(frame("event_dialog_tw"), screen.DIALOG_ROI)
        self.assertEqual(3, screen.event_times(boxes))
        self.assertFalse(screen.costs_something(boxes))


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Game:
    """The game as the recording showed it: what is on screen, and what each
    press does.  ``episodes``: how many episodes wait to be talked."""

    COUNT_FRAMES = {3: "chats_unread_left3_tw", 2: "chat_after_event_left2_tw", 1: "chat_answer_dots_left1_tw", 0: "chats_none_left0_tw"}

    def __init__(self, clock, left=3, episodes=5, unmet=False, guest_in=True, cg_at=2):
        self.clock, self.left, self.episodes = clock, left, episodes
        self.unmet, self.guest_in, self.cg_at = unmet, guest_in, cg_at
        self.place, self.over, self.tab = "home", "", "contacts"
        self.window = False
        self.unread = False
        self.step = None  # position in the open chat
        self.steps = []
        self.after = []  # overlays still to come
        self.events = 0
        self.clicks = []
        self.keys = []
        self.dialog_times = None
        self.first_chat = False  # the chat after a first meeting has no event
        self.silent = False
        self.full = False  # a regular is at 3/3 visits
        self.claimed = 0
        self.book_opens = True
        self.chat = ["answer", "event", "answer", "end"]
        self.lost = 0  # answer presses the game still ignores

    def open_window(self):
        self.window, self.step = True, None
        self.unread = self.episodes > 0 and (self.left > 0 or self.first_chat)

    def picture(self):
        if self.over == "regulars_reward":
            return frame("regulars_reward_tw")
        if self.place == "book" and not self.over and not self.window:
            return regulars_page(self.full)
        if self.over:
            return frame({"dialog": "event_dialog_tw", "skip": "skip_dialog_tw", "reward": "reward_tw", "cg": "cg_page_tw", "story": "home_entry_tw"}[self.over])
        if not self.window:
            if self.place == "diner":
                return frame("diner_guest_in_tw" if self.unmet and self.guest_in else "diner_nobody_new_tw")
            return frame("collection_life_row_tw" if self.place == "shelf" else "home_entry_tw")
        if self.tab == "contacts":
            name = "contacts_unmet_tw" if self.unmet else "contacts_met_left0_tw"
        elif self.step is None or self.silent:
            name = "chats_unread_left3_tw" if self.unread else "chats_none_left0_tw"
        else:
            name = {"answer": "chat_answer_dots_left1_tw", "answer2": "chat_answer_next_left3_tw", "event": "chat_event_card_left3_tw", "end": "chat_ended_left3_tw"}[self.steps[self.step]]
        picture = frame(name).copy()
        x, y, w, h = screen.COUNT_ROI
        picture[y : y + h, x : x + w] = frame(self.COUNT_FRAMES[self.left])[y : y + h, x : x + w]
        return picture

    def advance(self):
        self.step += 1
        if self.steps[self.step] == "end":
            self.unread = False
            self.episodes -= 1
            self.first_chat = False

    def close_overlay(self):
        self.over = self.after.pop(0) if self.after else ""

    def click(self, x, y):
        self.clicks.append((x, y))
        near = lambda px, py, d=14: abs(x - px) <= d and abs(y - py) <= d  # noqa: E731
        if self.over == "regulars_reward":
            self.over = ""
            return
        if self.over:
            if self.over == "dialog":
                if near(1060, 683):
                    self.left -= 1
                    self.events += 1
                    self.after = ["skip", "reward"] + (["cg"] if self.events == self.cg_at else [])
                    self.over = "story"
                    self.advance()
                elif near(858, 683):
                    self.over = ""
            elif self.over == "skip" and near(1044, 779) or self.over == "reward" or self.over == "cg" and near(173, 49):
                self.close_overlay()
            return
        if self.window:
            if near(1497, 274):
                self.window = False
            elif near(440, 354):
                self.tab = "contacts"
            elif near(440, 455):
                self.tab = "chats"
            elif self.tab == "chats" and near(740, 425) and self.unread and self.step is None:
                self.step = 0
                self.steps = ["answer", "end"] if self.first_chat else list(self.chat)
            elif self.step is not None and not self.silent:
                kind = self.steps[self.step]
                if kind.startswith("answer") and near(1270, 816, 20):
                    self.lost -= 1
                    if self.lost < 0:
                        self.advance()
                elif kind == "event" and near(1289, 812, 20):
                    self.over = "dialog"
            return
        if self.place == "home" and near(264, 262):
            self.open_window()
        elif self.place == "home" and near(1691, 980):
            self.place = "shelf"
        elif self.place == "shelf" and 200 <= x <= 330 and 800 <= y <= 920:
            self.place = "diner"
        elif self.place == "diner" and near(273, 160):
            self.open_window()
        elif self.place == "diner" and near(168, 152) and self.book_opens:
            self.place = "book"
        elif self.place == "book" and near(172, 50):
            self.place = "diner"
        elif self.place == "book" and near(1685, 1004, 30) and self.full:
            self.full, self.over = False, "regulars_reward"
            self.claimed += 1
        elif self.place == "diner" and near(168, 283) and self.unmet and self.guest_in:
            self.unmet, self.first_chat = False, True
            self.episodes = max(self.episodes, 4)
            self.over, self.after = "story", ["skip", "reward"]

    def key(self, code):
        self.keys.append(code)
        if code == module.KEY_F2 and self.over == "story":
            self.close_overlay()
        elif code == module.KEY_ENTER and self.over == "skip":
            self.close_overlay()
        elif code == 0x1B:
            if self.over:
                self.over = ""
            elif self.window:
                self.window = False
        return True


class GiftGame(Game):
    """The player's list: a gift at 425 and two chats that only end."""

    def __init__(self, clock, popup):
        super().__init__(clock, left=0, episodes=0)
        self.tab, self.rows, self.popup = "chats", [425, 518, 706], popup
        self.opened, self.taken, self.dead, self.event_row = None, 0, False, None
        self.refuses = False

    def open_window(self):
        self.window, self.opened = True, None

    def picture(self):
        if self.over == "gift":
            # The reward page of an event, or a dimmed window with no known word.
            return frame("reward_tw") if self.popup == "reward" else cv2.convertScaleAbs(frame(GIFT), alpha=0.25)
        if self.over:
            return super().picture()
        if not self.window:
            return super().picture()
        picture = frame(GIFT).copy()
        for row in (425, 518, 706):
            if row not in self.rows:
                picture[row - 18 : row + 18, 955:999] = picture[600:636, 955:999]
        if self.opened != 425 or 425 not in self.rows:
            x, y, w, h = screen.PANE_ROI
            card = self.opened is not None and self.opened == self.event_row
            other = frame("chat_event_card_left3_tw" if card else "chat_ended_left3_tw")
            picture[y : y + h, x : x + w] = other[y : y + h, x : x + w]
        return picture

    def click(self, x, y):
        if self.over == "gift":
            self.clicks.append((x, y))
            self.over = ""
            return
        if self.over:
            before = self.events
            super().click(x, y)
            if self.events > before:
                self.rows.remove(self.event_row)
                self.event_row = None
            return
        if not self.window:
            super().click(x, y)
            return
        self.clicks.append((x, y))
        if abs(x - 1497) <= 14 and abs(y - 274) <= 14:
            self.window = False
        elif x == screen.ROW_X:
            self.opened = y
            if y != 425 and y != self.event_row and y in self.rows:
                self.rows.remove(y)
        elif self.opened == 425 and abs(x - 1274) <= 14 and abs(y - 778) <= 14 and not self.dead:
            self.taken += 1
            self.rows.remove(425)
            self.over = "gift" if self.popup else ""
        elif self.opened == self.event_row and abs(y - 812) <= 20 and not self.refuses:
            self.over, self.after, self.steps, self.step = "dialog", [], ["event", "end"], 0


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class FlowTest(unittest.TestCase):
    # 「＋」 buys 相遇, 「主画面设定」 changes 主页's picture, 「重播相遇事件」.
    FORBIDDEN = ((1449, 274), (1660, 1002), (1330, 709))

    def setUp(self):
        self.clock = Clock()
        self.notes = []

        def wait(check, timeout, **options):
            return wait_for(check, timeout, **{**options, "clock": self.clock})

        for target, name, value in (
            (module, "monotonic", self.clock),
            (claim_page, "monotonic", self.clock),
            (module, "wait_for", wait),
            (module.run_report, "add_current_note", self.notes.append),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def task(self, game):
        task = object.__new__(GluTalkTask)
        task.name, task._why, task.config = "格鲁Talk", "", {}
        task.info, task.logs, task.saved = {}, [], []
        task.info_set = task.info.__setitem__
        task.log_info = task.log_warning = task.logs.append

        def sleep(seconds=0.0):
            self.clock.now += max(0.05, float(seconds or 0.0))

        task.sleep = sleep
        task.capture_frame = game.picture
        task._reference_boxes = lambda picture, roi, _name: read(picture, roi)
        task._roi_boxes = lambda picture, roi, _name: read(picture, roi or (0, 0, 1920, 1080))
        task._sleep_after_recognition = lambda: None
        task._save_flow_diagnostic = task.saved.append
        task._wait_for_home_confirmation = lambda *_a, **_k: game.place == "home" and not game.window and not game.over
        task._clear_home_popup = lambda _label: None

        def click(x, y, after_sleep=0.0):
            for px, py in self.FORBIDDEN:
                self.assertFalse(abs(x - px) <= 20 and abs(y - py) <= 20, (x, y))
            game.click(x, y)
            sleep(after_sleep)

        task._click_reference = click
        task._click_box = lambda box, after_sleep=0.0: click(*screen.centre(box), after_sleep=after_sleep)
        task.scroll_client = lambda *_a, **_k: sleep(0.5)
        task._send_game_key = lambda code, _seconds: game.key(code)
        task.tap_escape = lambda after_sleep=0.0: game.key(0x1B)
        titles = {"diner": "格鲁菲餐厅", "shelf": "游戏卡珍藏集", "book": "熟客录"}
        task._page_title_text = lambda _frame, _name: "" if game.window or game.over else titles.get(game.place, "")
        task._wait_for_title = lambda _label, keywords, **_k: any(word in task._page_title_text(None, "") for word in keywords)

        def open_page(label, point, keywords):
            click(*point)
            return task._wait_for_title(label, keywords)

        task._open_page_from_home = open_page
        task.press_and_confirm = lambda label, press, confirmed, patient=True, **options: press_and_confirm(
            label, press, confirmed, sleep=sleep, log=task.logs.append, clock=self.clock, **options
        )
        return task

    def run_task(self, game):
        task = self.task(game)

        def home(_task):
            game.window, game.over, game.place = False, "", "home"
            return True

        with patch("src.tasks.recovery.recover_to_home", home):
            result = task.run_claim()
        self.assertEqual("home", game.place)
        self.assertFalse(game.window)
        return task, result

    def test_uses_the_three_and_stops(self):
        game = Game(self.clock, left=3, episodes=9)
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual((3, 0), (game.events, game.left))
        self.assertIn("完成 3 次相遇事件", task.info["格鲁Talk结果"])
        self.assertEqual([], self.notes)

    def test_nothing_left_today_opens_no_chat(self):
        game = Game(self.clock, left=0, episodes=9)
        task, result = self.run_task(game)
        self.assertTrue(result)
        self.assertEqual(0, game.events)
        self.assertEqual(["今天的免费相遇已经用完"], self.notes)
        self.assertNotIn((740, 425), game.clicks)

    def test_everyone_talked_out_is_a_normal_end(self):
        game = Game(self.clock, left=3, episodes=0)
        _task, result = self.run_task(game)
        self.assertTrue(result)
        self.assertIn("也没有还没认识的角色", self.notes[0])
        self.assertNotIn((168, 283), game.clicks)

    def test_someone_new_is_met_in_the_diner_then_talked_to(self):
        game = Game(self.clock, left=3, episodes=0, unmet=True)
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertFalse(game.unmet)
        self.assertEqual((3, 0), (game.events, game.left))
        self.assertIn("新认识 1 个角色", task.info["格鲁Talk结果"])
        self.assertIn((168, 283), game.clicks)

    def test_one_half_way_through_goes_before_someone_new(self):
        game = Game(self.clock, left=3, episodes=9, unmet=True)
        _task, result = self.run_task(game)
        self.assertTrue(result)
        self.assertEqual(0, game.left)
        self.assertTrue(game.unmet)

    def test_someone_new_not_in_today(self):
        game = Game(self.clock, left=3, episodes=0, unmet=True, guest_in=False)
        _task, result = self.run_task(game)
        self.assertTrue(result)
        self.assertIn("不在格鲁菲餐厅", self.notes[0])
        self.assertNotIn((168, 283), game.clicks)

    def test_a_full_regular_is_claimed_after_the_talks(self):
        # Leo 2026-12-24 「格魯talk 的時候剛好常客滿就領鑽石」.
        for left, unmet in ((1, False), (0, False), (3, True)):  # talked on 主页, nothing left, already in 餐厅
            with self.subTest(left=left, unmet=unmet):
                self.notes.clear()
                game = Game(self.clock, left=left, episodes=0 if unmet else 1, unmet=unmet)
                game.full = True
                task, result = self.run_task(game)
                self.assertTrue(result, task.logs)
                self.assertEqual((1, 0), (game.claimed, game.left), task.logs)
                self.assertIn("有常客来访满 3 次，钻石已领取（每位 100）", self.notes)
                self.assertEqual([], task.saved)

    def test_no_full_regular_presses_nothing_there(self):
        game = Game(self.clock, left=1, episodes=1)
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertIn((168, 152), game.clicks)
        self.assertFalse([p for p in game.clicks if abs(p[0] - 1685) < 110 and abs(p[1] - 1004) < 15])
        self.assertEqual(("没有来访满 3 次的常客", []), (task.info["常客笔记奖励"], self.notes))

    def test_a_book_that_does_not_open_leaves_the_talks_done(self):
        game = Game(self.clock, left=1, episodes=1)
        game.book_opens = False
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual(1, game.events)
        self.assertIn("没看到它的页面", self.notes[0])
        self.assertEqual("", task._why)

    def test_a_stuck_chat_keeps_its_own_reason(self):
        game = Game(self.clock, left=3, episodes=9)
        game.silent, game.book_opens = True, False
        task, result = self.run_task(game)
        self.assertFalse(result)
        self.assertIn("对话停住了", task.info["状态"])

    def test_a_gift_is_taken_and_the_next_unread_ones_are_opened(self):
        # A player 2026-12-25: 「领取礼物」 of a MAX character, 「0 +3」, two more
        # unread under her.  v0.6.5 stood there 70 s and failed.
        for popup in ("reward", "unknown", ""):
            with self.subTest(popup=popup):
                game = GiftGame(self.clock, popup)
                task, result = self.run_task(game)
                self.assertTrue(result, task.logs)
                self.assertEqual((1, []), (game.taken, game.rows))
                self.assertEqual(0, game.events)
                self.assertIn("领了 1 份礼物", task.info["格鲁Talk结果"])
                self.assertEqual("0+3", task.info["今日剩余相遇"])

    def test_a_gift_that_does_not_answer_leaves_the_others_their_turn(self):
        game = GiftGame(self.clock, "")
        game.dead = True
        task, result = self.run_task(game)
        self.assertFalse(result)
        self.assertEqual([425], game.rows)
        self.assertIn("领取礼物", task.info["状态"])

    def test_bought_ones_are_used_too(self):
        # Leo 2026-12-25 「0+3也要去消耗」.
        game = GiftGame(self.clock, "")
        game.rows, game.event_row = [518], 518
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual((1, []), (game.events, game.rows))
        self.assertIn("完成 1 次相遇事件", task.info["格鲁Talk结果"])

    def test_someone_who_takes_no_bought_ones_is_left_out(self):
        # The game's help: 「全新缘分」 takes only the free ones.
        game = GiftGame(self.clock, "")
        game.rows, game.event_row, game.refuses = [518, 706], 518, True
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual((0, [518]), (game.events, game.rows))
        self.assertNotIn((168, 283), game.clicks)

    def test_two_answers_in_a_row_are_each_pressed_once(self):
        # 2K live 2026-12-23: the next answer stood in the same place at once
        # and was taken for a lost press, 9 times in one run.
        game = Game(self.clock, left=1, episodes=1)
        game.chat = ["answer", "answer2", "answer", "answer2", "event", "answer", "end"]
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual(5, sum(abs(x - 1270) <= 20 and abs(y - 816) <= 20 for x, y in game.clicks) - game.events)
        self.assertFalse([line for line in task.logs if "补按" in line or "未确认" in line])

    def test_an_answer_the_game_missed_is_pressed_again(self):
        game = Game(self.clock, left=1, episodes=1)
        game.lost = 1
        task, result = self.run_task(game)
        self.assertTrue(result, task.logs)
        self.assertEqual(1, len([line for line in task.logs if "补按" in line]))
        self.assertEqual(0, game.left)

    def test_a_chat_that_never_moves_fails_with_its_reason(self):
        game = Game(self.clock, left=3, episodes=9)
        game.silent = True
        task, result = self.run_task(game)
        self.assertFalse(result)
        self.assertIn("对话停住了", task.info["状态"])
        self.assertIn("glu_talk_chat_failed", task.saved)

    def event_task(self, dialog):
        """「進行相遇事件」 pressed and ``dialog`` came up."""
        game = Game(self.clock)
        game.window, game.tab, game.unread, game.steps, game.step = True, "chats", True, ["event", "end"], 0
        task = self.task(game)
        task._where, task._events, task._met, task._free = HOME, 0, 0, 3
        plain = task._reference_boxes
        task._reference_boxes = lambda picture, roi, name: (
            dialog if roi == screen.DIALOG_ROI and game.over == "dialog" else plain(picture, roi, name)
        )
        return game, task

    def test_a_dialog_with_a_price_is_never_confirmed(self):
        for rows in (
            (("相遇事件次數不足", 960, 456), ("使用鑽石 30 購買次數：1次", 960, 555), ("取消", 857, 682), ("確認", 1062, 682)),
            (("購買相遇", 960, 456), ("確認", 1062, 682)),
        ):
            with self.subTest(rows=rows):
                game, task = self.event_task(words(*rows, traditional=True))
                self.assertEqual(module.STUCK, task._do_event(words(("2 進行相遇事件", 1289, 812), traditional=True)[0]))
                self.assertEqual(3, game.left)
                self.assertFalse([p for p in game.clicks if abs(p[0] - 1060) < 60 and abs(p[1] - 683) < 40])

    def test_a_dialog_with_no_times_left_is_cancelled(self):
        rows = (("是否進行相遇事件？", 958, 516), ("可進行次數：0次", 960, 555), ("取消", 857, 682), ("確認", 1062, 682))
        game, task = self.event_task(words(*rows, traditional=True))
        self.assertEqual(module.NO_TIMES, task._do_event(words(("2 進行相遇事件", 1289, 812), traditional=True)[0]))
        self.assertEqual((3, ""), (game.left, game.over))
        self.assertEqual((858, 683), game.clicks[-1])

    def test_window_that_never_opens_says_so(self):
        game = Game(self.clock)
        game.open_window = lambda: None
        task, result = self.run_task(game)
        self.assertFalse(result)
        self.assertIn("没看到它的窗口", task.info["状态"])

    def test_diner_card_is_on_the_life_row(self):
        game = Game(self.clock)
        game.place = "shelf"
        x, y = self.task(game)._diner_card()
        self.assertTrue(200 <= x <= 330 and 800 <= y <= 920, (x, y))

    def test_places(self):
        game = Game(self.clock)
        task = self.task(game)
        task._where = DINER
        self.assertEqual(screen.DINER_TALK_POINT, task._entry_point())
        task._where = HOME
        x, y = task._entry_point()
        self.assertTrue(abs(x - 264) <= 4 and abs(y - 262) <= 4, (x, y))


if __name__ == "__main__":
    unittest.main()
