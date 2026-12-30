"""快速狩猎 圣石洞穴: the ☰ cave list is searched up and down (YES-BD2 #109, #111).

Player 12-05 (v0.5.15, 1080p window, 简中; #111 the same at 150%): the tool
wanted the least held 火 (火=15217 水=15757 风=15362 光=15292 暗=15463), the
list showed 光明洞穴 / 黑暗洞穴 (黑暗 chosen), 火 never found, 取消, failed
「圣石洞穴没选上要打的洞穴」 four times.  All five caves are open every day
(Leo 12-05 「每天每種聖石都一定會開放」): the list was scrolled down to the
chosen 黑暗 (Leo 「拉去找暗聖石 沒找到火聖石」) and the tool only ever
scrolled down.

Frame: the player's 问题摘要 picture, cut to the game and kept at 1280x720
(settle_1205_cn_menu_crystal_scrolled_player).  OCR reads: the list words at
their places on that frame (reference 1920x1080), also as the 繁中 client
words them, through the word table.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks import settle_quick_hunt as sqh
from src.tasks.quick_hunt import QUICK_HUNT_STONE_KEY, QuickHuntFeatureMixin
from src.utils import game_text

FIXTURES = Path(__file__).parent / "fixtures" / "daily_settle"
PLAYER_COUNTS = {"火": 15217, "水": 15757, "风": 15362, "光": 15292, "暗": 15463}


def frame(name):
    image = cv2.imread(str(FIXTURES / f"{name}.png"))
    assert image is not None, name
    return image


def read(rows, traditional=False):
    return [
        SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=w, height=h)
        for text, x, y, w, h in rows
    ]


# Player 12-05: the list scrolled to its bottom, 黑暗 chosen (radio lit at y 516).
SCROLLED_CN = [("光明洞穴", 640, 403, 80, 26), ("黑暗洞穴", 640, 503, 80, 26)]
SCROLLED_TW = [("光明洞穴", 640, 403, 80, 26), ("黑暗洞穴", 640, 503, 80, 26)]
# Leo's 4K 12-03: five caves, the window shows four; one scroll down
# (settle_1203_cn_menu_crystal_end) shows 水 … 黑暗.
FIVE_TOP_CN = [
    ("火之洞穴", 640, 408, 80, 26),
    ("水之洞穴", 640, 508, 80, 26),
    ("风之洞穴", 640, 608, 80, 26),
    ("光明洞穴", 640, 708, 80, 26),
]
FIVE_END_CN = [
    ("水之洞穴", 640, 408, 80, 26),
    ("风之洞穴", 640, 508, 80, 26),
    ("光明洞穴", 640, 608, 80, 26),
    ("黑暗洞穴", 640, 708, 80, 26),
]
FIVE_TOP_TW = [
    ("火之洞穴", 640, 408, 80, 26),
    ("水之洞穴", 640, 508, 80, 26),
    ("風之洞穴", 640, 608, 80, 26),
    ("光明洞穴", 640, 708, 80, 26),
]


class CaveReadTest(unittest.TestCase):
    def test_caves_on_screen_cn_and_tw(self):
        for rows, traditional in ((SCROLLED_CN, False), (SCROLLED_TW, True)):
            self.assertEqual({"光": 416.0, "暗": 516.0}, sqh.cave_rows(read(rows, traditional)))
        self.assertEqual(["火", "水", "风", "光"], list(sqh.cave_rows(read(FIVE_TOP_TW, True))))
        self.assertEqual(["水", "风", "光", "暗"], list(sqh.cave_rows(read(FIVE_END_CN))))

    def test_window_title_and_row_subtitle_are_not_caves(self):
        rows = [("圣石洞穴 设置", 580, 250, 200, 30), ("圣石洞穴", 253, 476, 177, 35)]
        self.assertEqual({}, sqh.cave_rows(read(rows)))

    def test_player_frame_radio_shows_dark_chosen(self):
        image = frame("settle_1205_cn_menu_crystal_scrolled_player")
        caves = sqh.cave_rows(read(SCROLLED_CN))
        self.assertFalse(sqh.radio_chosen(image, caves["光"]))
        self.assertTrue(sqh.radio_chosen(image, caves["暗"]))
        self.assertEqual(2, sqh.lit_tab(image))  # 极难


class CaveFlow(sqh.SettleQuickHuntMixin):
    """_settle_pick_cave with the list pages scripted; a press lights the radio."""

    _quick_hunt_stone_element = QuickHuntFeatureMixin._quick_hunt_stone_element

    def __init__(self, pages, setting, chosen=None, counts=PLAYER_COUNTS, traditional=False):
        self.config = {QUICK_HUNT_STONE_KEY: setting}
        self.pages = [read(rows, traditional) for rows in pages]
        self.page = 0
        self.chosen = chosen  # element whose radio is lit
        self.counts = counts
        self.clicks = []
        self.scrolls = []
        self.logs = []
        self.status = {}

    def log_info(self, message, *_args, **_kwargs):
        self.logs.append(message)

    def _status_set(self, key, value):
        self.status[key] = value

    def capture_frame(self):
        return self.page

    def _quick_hunt_stone_counts(self):
        return dict(self.counts) if self.counts else None

    def _settle_list_boxes_now(self, name):
        return self.pages[self.page]

    drop_scrolls = 0  # wheel events the game drops, from the first

    def scroll_client(self, relative_point, scroll_amount, count=1, interval=0.1, after_sleep=0.0):
        self.scrolls.append(scroll_amount)
        if self.drop_scrolls:
            self.drop_scrolls -= 1
            return
        step = 1 if scroll_amount < 0 else -1
        self.page = max(0, min(len(self.pages) - 1, self.page + step))

    def _click_reference_box(self, box, after_sleep=0.0):
        y = round(float(box.y) + float(box.height) / 2)
        self.clicks.append((round(float(box.x) + float(box.width) / 2), y))
        caves = sqh.cave_rows(self.pages[self.page])
        self.chosen = next((e for e, cy in caves.items() if abs(cy - y) < 20), self.chosen)

    def press_and_confirm(self, label, press, confirmed, **options):
        press()
        return bool(confirmed())


def _lit(flow, y):
    caves = sqh.cave_rows(flow.pages[flow.page])
    return flow.chosen is not None and abs(caves.get(flow.chosen, -999) - y) < 20


class PickCaveTest(unittest.TestCase):
    def setUp(self):
        self._radio = sqh.radio_chosen
        self.flow = None
        sqh.radio_chosen = lambda _frame, y: _lit(self.flow, y)

    def tearDown(self):
        sqh.radio_chosen = self._radio

    def _pick(self, flow):
        self.flow = flow
        return flow._settle_pick_cave("快速狩猎·圣石洞穴")

    def test_issue_109_fire_above_the_scrolled_list(self):
        # Least held 火; the list opened at its bottom (光明 / 黑暗).
        for top, shown, traditional in (
            (FIVE_TOP_CN, SCROLLED_CN, False),
            (FIVE_TOP_TW, SCROLLED_TW, True),
        ):
            flow = CaveFlow([top, shown], "最少", "暗", traditional=traditional)
            flow.page = 1
            self.assertIsNone(self._pick(flow), flow.logs)
            self.assertEqual("火", flow.chosen)
            self.assertEqual(0, flow.page)
            self.assertEqual([sqh.LIST_SCROLL_NOTCHES], flow.scrolls)  # one scroll up
            self.assertEqual([(680, 421)], flow.clicks)

    def test_dropped_first_scroll_up_is_tried_again(self):
        # Codex on #722: the list at its bottom, the first wheel up dropped;
        # the unchanged text is not the end yet, one more scroll up finds 火.
        for top, shown, traditional in (
            (FIVE_TOP_CN, SCROLLED_CN, False),
            (FIVE_TOP_TW, SCROLLED_TW, True),
        ):
            flow = CaveFlow([top, shown], "火", "暗", traditional=traditional)
            flow.page = 1
            flow.drop_scrolls = 1
            self.assertIsNone(self._pick(flow), flow.logs)
            self.assertEqual("火", flow.chosen)
            up = sqh.LIST_SCROLL_NOTCHES
            self.assertEqual([up, up], flow.scrolls)
            self.assertEqual([(680, 421)], flow.clicks)

    def test_chosen_cave_on_screen_needs_no_scroll_or_press(self):
        flow = CaveFlow([SCROLLED_CN], "暗", "暗")
        self.assertIsNone(self._pick(flow))
        self.assertEqual(([], []), (flow.clicks, flow.scrolls))

    def test_cave_on_screen_pressed_by_its_radio(self):
        flow = CaveFlow([SCROLLED_CN], "光", "暗")
        self.assertIsNone(self._pick(flow))
        self.assertEqual("光", flow.chosen)
        self.assertEqual([(680, 416)], flow.clicks)
        self.assertEqual([], flow.scrolls)

    def test_list_at_top_dark_found_scrolling_down(self):
        counts = {"火": 50, "水": 40, "风": 30, "光": 20, "暗": 10}
        flow = CaveFlow([FIVE_TOP_CN, FIVE_END_CN], "最少", counts=counts)
        self.assertIsNone(self._pick(flow))
        self.assertEqual("暗", flow.chosen)
        # Up does not move the list (top; tried twice), then down once.
        up, down = sqh.LIST_SCROLL_NOTCHES, -sqh.LIST_SCROLL_NOTCHES
        self.assertEqual([up, up, down], flow.scrolls)
        self.assertEqual([(680, 721)], flow.clicks)

    def test_not_found_up_and_down_says_what_it_saw(self):
        flow = CaveFlow([SCROLLED_CN], "火", "暗")
        self.assertEqual("圣石洞穴列表里没找到火属性洞穴", self._pick(flow))
        self.assertEqual([], flow.clicks)
        self.assertLessEqual(len(flow.scrolls), 2 * sqh.LIST_MAX_SCROLLS)
        self.assertTrue(any("看到：光、暗" in line for line in flow.logs), flow.logs)

    def test_no_count_read_says_so(self):
        flow = CaveFlow([SCROLLED_CN], "最少", "暗", counts=None)
        self.assertEqual("圣石数量没读到，不知道打哪个洞穴", self._pick(flow))
        self.assertEqual([], flow.clicks)


class StageListDroppedScrollTest(unittest.TestCase):
    """狩猎场 stage list, the same end check: a dropped wheel is tried again."""

    PAGES = [
        [("6.封印指定室", 638, 411, 121, 21), ("7.蜥蜴人祭坛", 630, 508, 129, 24)],
        [("8.角斗士竞技场", 638, 511, 141, 21), ("9.守山人休息处", 633, 608, 146, 24)],
    ]

    def _flow(self, traditional):
        flow = CaveFlow(self.PAGES, "最少", traditional=traditional)
        flow.drop_scrolls = 1
        flow._reference_boxes = lambda frame, roi, name: flow.pages[flow.page]
        flow._boxes_text = lambda boxes: " ".join(b.name for b in boxes)
        flow._settle_confirm_grey = lambda _window: False  # its frames are page numbers
        flow.pressed = []
        flow._click_reference = lambda x, y, after_sleep=0.0: flow.pressed.append((x, y))
        return flow

    def test_last_open_stage_after_a_dropped_scroll(self):
        radio = sqh.radio_chosen
        try:
            for traditional in (False, True):
                flow = self._flow(traditional)
                sqh.radio_chosen = lambda _frame, y, flow=flow: (sqh.RADIO_X, round(y)) in flow.pressed
                self.assertTrue(flow._settle_keep_stage("快速狩猎·狩猎场"))
                # 9.守山人休息处 on the second page, not 7. on the first.
                self.assertEqual([(sqh.RADIO_X, 620)], flow.pressed)
        finally:
            sqh.radio_chosen = radio


class SetupGivesThePickReasonTest(unittest.TestCase):
    def test_reason_reaches_the_summary(self):
        notes = []

        class Flow(sqh.SettleQuickHuntMixin):
            config = {}

            def _settle_pick_cave(self, label):
                return "圣石洞穴列表里没找到火属性洞穴"

            def _settle_hunt_give_up(self, label, why):
                notes.append(why)
                return False

        flow = Flow()
        flow._status_set = lambda *_a: None
        flow.log_info = lambda *_a, **_k: None
        flow.press_and_confirm = lambda *_a, **_k: True
        flow._click_reference = lambda *_a, **_k: None
        flow._settle_any_window = lambda: False
        flow._settle_hunt_window = lambda _row: True
        flow._settle_open_window = None
        flow.capture_frame = lambda: None
        sqh_lit = sqh.lit_tab
        sqh.lit_tab = lambda _frame, _window=None: 2
        try:
            self.assertFalse(flow._settle_hunt_setup(sqh.CRYSTAL, 476))
        finally:
            sqh.lit_tab = sqh_lit
        self.assertEqual(["圣石洞穴列表里没找到火属性洞穴"], notes)


if __name__ == "__main__":
    unittest.main()
