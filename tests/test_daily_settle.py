"""每日结算 page (game update 2026-12-03): rows found by their title, each
row's own button pressed (Leo 12-03 「以後很多操作都在每日結算這邊就可以做了」).

The OCR reads below are the live 4K 繁中 frames Leo sent on 12-03 (read at
1920x1080), passed through the 繁中 word table the way the tool reads them,
and the same rows as the 简中 client's words.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import daily_settle
from src.tasks.claim_page import claim_button_dimmed
from src.tasks.daily_settle import (
    CONTENT_REWARDS,
    FISH_TRAP,
    MISSION_REWARDS,
    REGULARS,
    RESTAURANT_SALES,
    ROW_CLAIMED,
    ROW_DONE,
    ROW_FAILED,
    ROW_MISSING,
    button_roi,
    row_title_y,
)
from src.tasks.RestaurantTask import RestaurantStoneTask
from src.tasks.RewardClaimTasks import SETTLE_AGAIN_ROWS
from src.utils import game_text
from src.utils.press_confirm import press_and_confirm


def read(rows, traditional=True):
    """(text, x, y, w, h) reads as the tool sees them on that client."""
    return [
        SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=w, height=h)
        for text, x, y, w, h in rows
    ]


# Leo's 4K 繁中 frame, page at the top (12-03 04:14 upload).
TOP_TW = [
    ("圓每日結算", 232, 22, 188, 55),
    ("狩獵場", 250, 109, 158, 44),
    ("0次", 1328, 115, 44, 30),
    ("哥布林遺跡", 290, 238, 160, 28),
    ("狩獵", 1742, 280, 42, 22),
    ("Lv.30 餐廳營業額現狀", 254, 596, 316, 33),
    ("●累計獎勵", 254, 639, 112, 28),
    ("結算", 1738, 635, 50, 30),
    ("格魯菲餐廳", 254, 713, 202, 39),
    ("熟客", 254, 760, 50, 30),
    ("結算", 1740, 754, 48, 30),
    ("Lv.3 魚籠捕獲現狀", 254, 834, 280, 40),
    ("35", 1658, 850, 32, 26),
    ("回收", 1742, 878, 44, 23),
    ("11.1cm", 842, 891, 54, 22),
    ("最高等級", 1634, 893, 76, 22),
    ("3.免費抽抽樂－服裝「Μ", 262, 953, 264, 32),
    ("一鍵進行", 1496, 1007, 88, 33),
]
# The same page scrolled down, under the REWARD overlay (12-03 04:18 upload).
SCROLLED_TW = [
    ("格魯菲餐廳", 254, 163, 202, 39),
    ("結算", 1738, 204, 50, 30),
    ("Lv.3 魚籠捕獲現狀", 254, 284, 280, 40),
    ("回收", 1740, 324, 48, 31),
    ("任務樊勵", 286, 651, 122, 26),
    ("每日仕務", 897, 645, 76, 26),
    ("3/3", 1650, 691, 50, 30),
    ("领取", 1740, 683, 50, 30),
    ("日任務·每週任務", 274, 693, 160, 26),
    ("益遊戲內容獎勵", 260, 764, 184, 36),
    ("完成", 1736, 802, 54, 39),
    ("助手工作現況", 256, 885, 194, 40),
]
# Live 4K 繁中 12-03 after 格魯菲餐廳 was settled: a done row turns grey,
# reads 「完成」 and moves to the bottom of the list (RC frame 06-after-grufi).
AFTER_REGULARS_TW = [
    ("Lv.3 魚籠捕獲現狀", 254, 161, 280, 45),
    ("回收", 1738, 202, 50, 32),
    ("免費抽抽樂-服装", 254, 284, 272, 40),
    ("抽抽樂", 1728, 326, 70, 29),
    ("免費抽抽樂-装備", 288, 407, 236, 32),
    ("抽抽樂", 1728, 445, 72, 29),
    ("UR", 1682, 455, 34, 23),
    ("圓任務獎勵", 254, 520, 180, 48),
    ("每日任務·每週任務", 256, 572, 180, 26),
    ("領取", 1740, 564, 48, 30),
    ("格魯菲餐廳", 252, 641, 180, 40),
    ("完成", 1738, 685, 50, 30),
    ("遊戲內容獎勵", 254, 766, 190, 34),
    ("完成", 1738, 806, 50, 30),
    ("助手工作現況", 256, 885, 194, 40),
]
# The 简中 client's words for the same rows (the old 经营管理 popup's lines).
TOP_CN = [
    ("Lv.30 餐馆营业额现状", 254, 596, 316, 33),
    ("结算", 1738, 635, 50, 30),
    ("格鲁菲餐厅", 254, 713, 202, 39),
    ("常客", 254, 760, 50, 30),
    ("结算", 1740, 754, 48, 30),
    ("LV.3 渔笼收获情况", 254, 834, 280, 40),
    ("回收", 1742, 878, 44, 23),
]
SCROLLED_CN = [
    ("任务奖励", 286, 651, 122, 26),
    ("领取", 1740, 683, 50, 30),
    ("游戏内容奖励", 260, 764, 184, 36),
    ("完成", 1736, 802, 54, 39),
]
# 简中 解放版 live 12-03: the row is called 玩法奖励.
SCROLLED_CN_LIVE = [
    ("任务奖励", 286, 287, 122, 26),
    ("每日任务·每周任务", 286, 327, 220, 26),
    ("领取", 1712, 307, 50, 30),
    ("格鲁菲餐厅", 254, 404, 202, 39),
    ("完成", 1712, 430, 54, 30),
    ("玩法奖励", 257, 767, 140, 32),
    ("天赋技能一派遣", 257, 810, 180, 26),
    ("完成", 1711, 791, 54, 30),
]


def in_roi(box, roi):
    x, y, w, h = roi
    return x <= box.x and box.x + box.width <= x + w and y <= box.y and box.y + box.height <= y + h


class RowsOnBothClientsTest(unittest.TestCase):
    def test_traditional_rows_are_found(self):
        top = read(TOP_TW)
        self.assertEqual(596, row_title_y(top, RESTAURANT_SALES))
        self.assertEqual(713, row_title_y(top, REGULARS))
        self.assertEqual(834, row_title_y(top, FISH_TRAP))
        self.assertIsNone(row_title_y(top, MISSION_REWARDS))
        scrolled = read(SCROLLED_TW)
        self.assertEqual(764, row_title_y(scrolled, CONTENT_REWARDS))

    def test_simplified_rows_are_found(self):
        for traditional in (False, True):  # 简中 text read while the 繁中 flag is on, too
            top = read(TOP_CN, traditional)
            self.assertEqual(596, row_title_y(top, RESTAURANT_SALES))
            self.assertEqual(713, row_title_y(top, REGULARS))
            self.assertEqual(834, row_title_y(top, FISH_TRAP))
            scrolled = read(SCROLLED_CN, traditional)
            self.assertEqual(651, row_title_y(scrolled, MISSION_REWARDS))
            self.assertEqual(764, row_title_y(scrolled, CONTENT_REWARDS))

    def test_simplified_content_row_called_play_rewards_is_found(self):
        for traditional in (False, True):
            rows = read(SCROLLED_CN_LIVE, traditional)
            self.assertEqual(767, row_title_y(rows, CONTENT_REWARDS))
            self.assertEqual(287, row_title_y(rows, MISSION_REWARDS))
            self.assertEqual(404, row_title_y(rows, REGULARS))
            done = [box for box in rows if in_roi(box, button_roi(767)) and box.name == "完成"]
            self.assertEqual(1, len(done))

    def test_a_done_row_moved_to_the_bottom_is_still_found(self):
        rows = read(AFTER_REGULARS_TW)
        self.assertEqual(641, row_title_y(rows, REGULARS))
        self.assertEqual(161, row_title_y(rows, FISH_TRAP))
        self.assertEqual(520, row_title_y(rows, MISSION_REWARDS))
        self.assertEqual(766, row_title_y(rows, CONTENT_REWARDS))
        self.assertIsNone(row_title_y(rows, RESTAURANT_SALES))  # scrolled out above

    def test_trap_title_read_with_a_dragon_is_found(self):
        """4K 繁中 12-19: 魚籠 read as 魚龍 in the whole-list read."""
        for text in ("Lv.3 魚龍捕獲現狀", "Lv.3 鱼龙捕获现状", "Lv.3 渔龙收获情况"):
            for traditional in (True, False):
                with self.subTest(text=text, traditional=traditional):
                    self.assertEqual(834, row_title_y(read([(text, 255, 834, 300, 33)], traditional), FISH_TRAP))

    def test_misread_mission_title_is_found_by_the_line_under_it(self):
        # 任務獎勵 read as 任務樊勵: the grey 每日任務·每週任務 line 40 px lower.
        self.assertEqual(653, row_title_y(read(SCROLLED_TW), MISSION_REWARDS))

    def test_the_right_half_is_never_a_title(self):
        # The mission row's 每日任務 counter sits at x≈900.
        boxes = read([("每日任務", 897, 645, 76, 26)])
        self.assertIsNone(row_title_y(boxes, MISSION_REWARDS))

    def test_each_band_holds_its_own_button_only(self):
        pages = (read(TOP_TW), read(SCROLLED_TW), read(AFTER_REGULARS_TW))
        for rows in pages + (read(TOP_CN), read(SCROLLED_CN, False)):
            for row in (RESTAURANT_SALES, REGULARS, FISH_TRAP, MISSION_REWARDS, CONTENT_REWARDS):
                title_y = row_title_y(rows, row)
                if title_y is None:
                    continue
                buttons = [
                    box
                    for box in rows
                    if in_roi(box, button_roi(title_y))
                    and any(word in box.name for word in daily_settle.BUTTON_WORDS)
                ]
                self.assertEqual(1, len(buttons), (row.label, [b.name for b in buttons]))

    def test_the_button_words_read_back_on_both_clients(self):
        for word in ("結算", "回收", "領取", "完成"):
            name = game_text.to_tool_text(word, True)
            self.assertTrue(any(w in name for w in daily_settle.BUTTON_WORDS), name)

    def test_lit_and_done_buttons(self):
        # Leo's frames: a lit button ~218 grey, a done 「完成」 one 51-52 (17 under
        # the overlay).
        box = SimpleNamespace(x=10, y=10, width=50, height=30)
        lit = np.full((60, 80, 3), 218, np.uint8)
        done = np.full((60, 80, 3), 50, np.uint8)
        self.assertFalse(claim_button_dimmed(lit, box))
        self.assertTrue(claim_button_dimmed(done, box))


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds, *_a, **_k):
        self.now += seconds


class FakePage:
    """A 每日结算 list: rows at page y, a window 880 px tall, wheel scrolls."""

    STEP = 240  # page px per 3-notch wheel turn

    def __init__(self, rows, lit=(), height=1500):
        self.rows = list(rows)  # (text, x, page_y, w, h)
        self.lit = set(lit)  # page y of lit buttons
        self.offset = 0
        self.max_offset = max(0, height - 880)
        self.scrolls = []
        self.presses = []

    def visible(self):
        boxes = []
        for text, x, y, w, h in self.rows:
            shown_y = y - self.offset
            if 95 <= shown_y and shown_y + h <= 975:
                boxes.append((text, x, shown_y, w, h))
        return read(boxes, traditional=False)

    def frame(self):
        image = np.zeros((1080, 1920, 3), np.uint8)
        for text, x, y, w, h in self.rows:
            if text in daily_settle.BUTTON_WORDS:
                shown_y = y - self.offset
                if 0 <= shown_y < 1080:
                    image[shown_y : shown_y + h, x : x + w] = 218 if y in self.lit else 50
        return image

    def scroll(self, _point, notches, **_k):
        self.scrolls.append(notches)
        turns = abs(notches) / 3 * (_k.get("count", 1))
        delta = round(self.STEP * turns) * (-1 if notches > 0 else 1)
        self.offset = max(0, min(self.max_offset, self.offset + delta))

    def press(self, box, **_k):
        page_y = round(box.y) + self.offset
        self.presses.append(page_y)
        self.lit.discard(page_y)


PAGE_ROWS = [
    ("狩猎场", 250, 109, 158, 44),
    ("Lv.30 餐馆营业额现状", 254, 596, 316, 33),
    ("结算", 1738, 635, 50, 30),
    ("格鲁菲餐厅", 254, 713, 202, 39),
    ("结算", 1740, 754, 48, 30),
    ("LV.3 渔笼收获情况", 254, 834, 280, 40),
    ("回收", 1742, 878, 44, 23),
    ("免费抽抽乐 - 服装", 262, 953, 264, 32),
    ("任务奖励", 286, 1201, 122, 26),
    ("领取", 1740, 1233, 50, 30),
    ("游戏内容奖励", 260, 1314, 184, 36),
    ("完成", 1736, 1352, 54, 39),
]


def settle_task(page):
    clock = Clock()
    task = object.__new__(RestaurantStoneTask)
    task.name = "领取常客圣石"
    task.config = {}
    task.claim_log_name = "test"
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda *_a, **_k: None
    task.log_warning = lambda *_a, **_k: None
    task.sleep = clock.sleep
    task.capture_frame = page.frame
    task._reference_boxes = lambda _frame, _roi, _name: page.visible()
    task._roi_boxes = lambda _frame, roi, _name, *a: [b for b in page.visible() if in_roi(b, roi)]
    task._click_box = page.press
    task.scroll_client = page.scroll
    task._sleep_after_recognition = lambda: None
    task._save_flow_diagnostic = lambda *_a: None
    task._settle_after_claim = lambda *_a: True
    task._leave_to_home = mock.Mock(return_value=True)
    task._open_page_from_home = mock.Mock(return_value=True)
    task._wait_for_home_confirmation = lambda *_a, **_k: True
    task.press_and_confirm = lambda label, do, confirmed, **options: press_and_confirm(
        label, do, confirmed, sleep=clock.sleep, log=task.log_info, clock=clock, **options
    )
    patcher = mock.patch("src.tasks.claim_page.monotonic", clock)
    patcher.start()
    return task, patcher


class SettleRowTest(unittest.TestCase):
    def run_rows(self, page, rows):
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        return task, task._settle_rows(rows)

    def test_lit_rows_are_pressed_once_each(self):
        page = FakePage(PAGE_ROWS, lit={635, 878})
        task, results = self.run_rows(page, (RESTAURANT_SALES, FISH_TRAP))
        self.assertEqual({"餐馆营业额": ROW_CLAIMED, "渔笼": ROW_CLAIMED}, results)
        self.assertEqual([635, 878], page.presses)
        task._leave_to_home.assert_called_once()

    def test_grey_button_is_not_pressed(self):
        page = FakePage(PAGE_ROWS, lit={878})
        _task, results = self.run_rows(page, (RESTAURANT_SALES, FISH_TRAP))
        self.assertEqual({"餐馆营业额": ROW_DONE, "渔笼": ROW_CLAIMED}, results)
        self.assertEqual([878], page.presses)

    def test_a_row_further_down_is_scrolled_to(self):
        page = FakePage(PAGE_ROWS, lit={1352})
        _task, results = self.run_rows(page, (CONTENT_REWARDS,))
        self.assertEqual({"游戏内容奖励": ROW_CLAIMED}, results)
        self.assertEqual([1352], page.presses)
        self.assertTrue(page.scrolls and page.scrolls[0] < 0)

    def test_a_dropped_wheel_still_reaches_the_row_further_down(self):
        # Codex on #722: one dropped wheel left the list text unchanged and
        # was taken for the end; the row was reported missing.
        page = FakePage(PAGE_ROWS, lit={1352})
        scroll = page.scroll
        dropped = []

        def drop_first(point, notches, **k):
            if not dropped:
                dropped.append(notches)
                page.scrolls.append(notches)
                return
            scroll(point, notches, **k)

        page.scroll = drop_first
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        results = task._settle_rows((CONTENT_REWARDS,))
        self.assertEqual({"游戏内容奖励": ROW_CLAIMED}, results)
        self.assertEqual([1352], page.presses)

    def test_a_row_the_page_does_not_have_is_missing_after_the_end(self):
        rows = [row for row in PAGE_ROWS if "游戏内容" not in row[0] and row[0] != "完成"]
        page = FakePage(rows, lit={635})
        _task, results = self.run_rows(page, (CONTENT_REWARDS,))
        self.assertEqual({"游戏内容奖励": ROW_MISSING}, results)
        self.assertEqual([], page.presses)
        # Stops once the list reads the same after two scrolls (its end; one
        # more scroll in case a wheel was dropped).
        self.assertLessEqual(len(page.scrolls), daily_settle.MAX_SCROLLS + 1)

    def test_a_press_that_changes_nothing_is_a_failure(self):
        page = FakePage(PAGE_ROWS, lit={635, 878})
        page.press = lambda box, **_k: page.presses.append(round(box.y) + page.offset)
        task, results = self.run_rows(page, (RESTAURANT_SALES, FISH_TRAP))
        self.assertEqual({"餐馆营业额": ROW_FAILED}, results)  # the rest is left alone
        self.assertEqual([635, 635], page.presses)  # pressed once more, then given up
        task._leave_to_home.assert_called_once()

    def test_one_click_first_then_rows_still_lit(self):
        # Leo 12-03 「任務獎勵也包含在每日結算的一鍵領取裡面」: the end-of-run
        # look presses 一键进行, then whatever row it left lit.
        page = FakePage(PAGE_ROWS, lit={878})
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task._settle_one_click = mock.Mock(return_value=True)
        results = task._settle_rows((RESTAURANT_SALES, FISH_TRAP), one_click_first="任务奖励")
        task._settle_one_click.assert_called_once_with([], who="任务奖励")
        self.assertEqual(daily_settle.ROW_CLAIMED, results[daily_settle.ONE_CLICK_KEY])
        self.assertEqual(ROW_DONE, results["餐馆营业额"])
        self.assertEqual(ROW_CLAIMED, results["渔笼"])
        # 一键进行 not confirmed: no row is pressed on a page in an unknown state.
        page = FakePage(PAGE_ROWS, lit={878})
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task._settle_one_click = mock.Mock(return_value=False)
        results = task._settle_rows((FISH_TRAP,), one_click_first="任务奖励")
        self.assertEqual({daily_settle.ONE_CLICK_KEY: ROW_FAILED}, results)
        self.assertEqual([], page.presses)
        task._leave_to_home.assert_called_once()

    def test_grey_one_click_is_not_reported_as_claimed(self):
        # Leo's 4K daily 2026-12-05 12:59:02: 「一键进行：按钮是灰的，没按」 yet
        # the summary read 「一键进行：已领取」.
        page = FakePage(PAGE_ROWS, lit=set())
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)

        def grey(rows, who=""):
            task._one_click_pressed = False
            return True

        task._settle_one_click = grey
        results = task._settle_rows((FISH_TRAP,), one_click_first="任务奖励")
        self.assertEqual(ROW_DONE, results[daily_settle.ONE_CLICK_KEY])

    def _after_one_click(self, page, rows):
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task._settle_one_click = mock.Mock(return_value=True)
        started = task.sleep.__self__.now
        results = task._settle_rows(rows, one_click_first="任务奖励")
        return task, results, task.sleep.__self__.now - started

    def test_after_one_click_grey_rows_are_judged_in_one_look_down_the_list(self):
        # Leo's 2K run 12-04: five rows all 「没有可领的」 took 42 s row by row
        # (a row with no button word waited, each row scrolled back up).
        rows = [row for row in PAGE_ROWS if not (row[0] == "领取" and row[2] == 1233)]
        page = FakePage(rows)
        task, results, waited = self._after_one_click(
            page, (MISSION_REWARDS,) + SETTLE_AGAIN_ROWS
        )
        self.assertEqual([], page.presses)
        self.assertEqual(ROW_DONE, results["任务奖励"])  # no button word under it
        for row in SETTLE_AGAIN_ROWS:
            self.assertEqual(ROW_DONE, results[row.label])
        # Two looks per screen and two scrolls, never a back-to-top scroll.
        self.assertTrue(all(notches < 0 for notches in page.scrolls))
        self.assertLess(waited, 6.0)
        self.assertEqual(
            [daily_settle.ONE_CLICK_KEY, "任务奖励"] + [row.label for row in SETTLE_AGAIN_ROWS],
            list(results)[:2 + len(SETTLE_AGAIN_ROWS)],
        )
        task._leave_to_home.assert_called_once()

    def test_after_one_click_a_lit_row_is_still_pressed(self):
        page = FakePage(PAGE_ROWS, lit={1233})
        _task, results, _waited = self._after_one_click(page, (MISSION_REWARDS, FISH_TRAP))
        self.assertEqual(ROW_CLAIMED, results["任务奖励"])
        self.assertEqual(ROW_DONE, results["渔笼"])
        self.assertEqual([1233], page.presses)

    def test_after_one_click_a_button_lit_on_the_second_look_counts_as_lit(self):
        # A button fading in reads grey first: lit on either look is pressed.
        page = FakePage(PAGE_ROWS)
        frames = {"n": 0}
        plain = page.frame

        def fading():
            frames["n"] += 1
            if frames["n"] == 2:
                page.lit.add(878)
            return plain()

        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task.capture_frame = fading
        task._settle_one_click = mock.Mock(return_value=True)
        results = task._settle_rows((FISH_TRAP,), one_click_first="任务奖励")
        self.assertEqual(ROW_CLAIMED, results["渔笼"])
        self.assertEqual([878], page.presses)

    def test_after_one_click_a_row_the_page_does_not_have_is_missing(self):
        rows = [row for row in PAGE_ROWS if "游戏内容" not in row[0] and row[0] != "完成"]
        page = FakePage(rows)
        _task, results, _waited = self._after_one_click(page, (FISH_TRAP, CONTENT_REWARDS))
        self.assertEqual(ROW_DONE, results["渔笼"])
        self.assertEqual(ROW_MISSING, results["游戏内容奖励"])
        self.assertLessEqual(len(page.scrolls), daily_settle.MAX_SCROLLS + 1)

    def test_grey_one_click_with_no_hunt_is_nothing_left(self):
        task = object.__new__(RestaurantStoneTask)
        task.info = {}
        task._status_set = lambda *_a: None
        task.log_info = lambda *_a, **_k: None
        task._note_why = mock.Mock()
        task._save_flow_diagnostic = mock.Mock()
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), np.uint8)
        task.press_and_confirm = mock.Mock()
        self.assertTrue(task._settle_one_click([], who="任务奖励"))
        task.press_and_confirm.assert_not_called()
        # With hunts set up, a grey button is a failure (nothing would run).
        self.assertFalse(task._settle_one_click(["圣石洞穴"]))
        task.press_and_confirm.assert_not_called()

    def _reward_task(self, frames, reward=lambda: (True, False, "REWARD 获得24种")):
        task = object.__new__(RestaurantStoneTask)
        task.info = {}
        task._status_set = lambda *_a: None
        task.log_info = mock.Mock()
        task._note_why = mock.Mock()
        task._sleep_after_recognition = lambda: None
        task.capture_frame = mock.Mock(side_effect=frames)
        task.sleep = mock.Mock()
        task._settle_reward_seen = reward
        order = []

        def press(label, *_a, **_k):
            order.append(label)
            return True

        def drag(start, end, **_k):
            order.append(("drag", start, end))
            return True

        task.press_and_confirm = press
        task.drag_client = drag
        return task, order

    def _run_reward(self, task, order):
        from src.tasks import run_report

        with (
            mock.patch.object(daily_settle, "one_click_lit", lambda _f: True),
            mock.patch.object(run_report, "save_picture", side_effect=lambda f, kind: order.append((kind, int(f[700, 5, 0])))),
        ):
            return task._settle_one_click([], who="任务奖励")

    @staticmethod
    def _row(shade):
        frame = np.zeros((1440, 2560, 3), np.uint8)
        frame[680:800, :] = shade  # the item row at 4K-2K scale (y 500-600 at 1080p)
        return frame

    def test_reward_progress_and_paid_words_on_both_clients(self):
        # Leo 12-03 4K 繁中 REWARD (獲得24種) and the 简中 解放版 words.
        task = object.__new__(RestaurantStoneTask)
        task.capture_frame = lambda: None
        cases = (
            ([("REWARD", 900, 320, 180, 60), ("獲得24種", 950, 380, 100, 30)], True, (True, False)),
            ([("點擊畫面將回到上一個畫面。", 860, 1010, 280, 30)], True, (True, False)),
            ([("REWARD", 900, 320, 180, 60), ("获得15种", 950, 380, 100, 30)], False, (True, False)),
            ([("点击画面即可返回。", 860, 1010, 280, 30)], False, (True, False)),
            ([("正在進行每日結算。進行中（2/5）", 760, 500, 400, 30)], True, (False, False)),
            ([("正在进行每日结算。进行中（2/5）", 760, 500, 400, 30)], False, (False, False)),
            ([("要使用鑽石購買嗎？", 760, 500, 400, 30)], True, (False, True)),
            ([("要使用钻石购买吗？", 760, 500, 400, 30)], False, (False, True)),
        )
        for rows, traditional, expected in cases:
            task._reference_boxes = lambda *_a, rows=rows, tw=traditional: read(rows, tw)
            reward, paid, _text = task._settle_reward_seen()
            self.assertEqual(expected, (reward, paid), rows)

    def test_paid_window_cancel_is_pressed_where_it_reads(self):
        # A window's buttons move with its height (the 快速狩猎 ☰ windows:
        # 取消 at y 821 or 616), so 取消 is pressed where it is read.
        task = object.__new__(RestaurantStoneTask)
        task.capture_frame = lambda: None
        clicks = []
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        for traditional in (False, True):
            clicks.clear()
            task._reference_boxes = lambda *_a, tw=traditional: read(
                [("要使用钻石购买吗？", 760, 500, 400, 30), ("取消", 818, 596, 58, 40)], tw
            )
            task._settle_press_cancel()
            self.assertEqual([(847, 616)], clicks)
        clicks.clear()
        task._reference_boxes = lambda *_a: read([("要使用钻石购买吗？", 760, 500, 400, 30)])
        task._settle_press_cancel()
        self.assertEqual([daily_settle.PAID_CANCEL_POINT], clicks)

    def test_reward_screen_is_saved_before_it_is_closed(self):
        # Leo 12-03 「一鍵運行獲得的物品也要截圖起來 和舊版抽抽樂同理」; a row
        # that fits one screen: one drag, nothing moved, one picture.
        first = self._row(40)
        task, order = self._reward_task([first] * 6)
        self.assertTrue(self._run_reward(task, order))
        drag = ("drag", (2267, 733), (347, 733))
        self.assertEqual(
            ["任务奖励·一键进行", ("settle", 40), drag, "任务奖励·一键进行：关掉奖励"], order
        )

    def test_a_long_reward_row_is_dragged_and_saved_page_by_page(self):
        # Leo 12-03 「要往右滑 才可以截圖到所有獲得的物品」 (3.5 周年: 24 kinds);
        # 40 kinds here so the row's own end (not the count) stops the drags.
        pages = [self._row(40), self._row(90), self._row(90)]
        task, order = self._reward_task(
            [pages[0], pages[0]] + pages + [pages[2]] * 3, reward=lambda: (True, False, "REWARD 获得40种")
        )
        self.assertTrue(self._run_reward(task, order))
        saved = [item for item in order if isinstance(item, tuple) and item[0] == "settle"]
        self.assertEqual([("settle", 40), ("settle", 90)], saved)
        self.assertEqual(2, sum(1 for item in order if item[0] == "drag"))
        self.assertEqual("任务奖励·一键进行：关掉奖励", order[-1])

    @staticmethod
    def _chevron_row(offset, items_x=(1180, 1260, 1340)):
        """Leo's 12-04 2K REWARD with 「获得3种」: three items in the middle of
        the blue strip, light-blue chevrons sliding behind them on their own."""
        frame = np.zeros((1440, 2560, 3), np.uint8)
        frame[640:840, :] = (110, 55, 20)  # navy strip (BGR)
        xs = np.arange(2560)
        frame[660:820, ((xs + offset) % 160) < 60] = (230, 170, 90)  # chevrons
        for x, colour in zip(items_x, ((40, 170, 220), (200, 70, 160), (200, 200, 205))):
            frame[690:790, x : x + 70] = (45, 45, 50)  # dark tile
            frame[705:775, x + 10 : x + 60] = colour  # gold / purple / silver icon
            frame[778:786, x + 40 : x + 66] = (250, 250, 250)  # count
        return frame

    def test_sliding_chevrons_behind_still_items_are_not_a_move(self):
        # Leo 12-04 2K: the last five 「一键进行领到的」 pictures were the same
        # 3 items; only the chevrons behind them had slid.
        still = [daily_settle.reward_row(self._chevron_row(offset)) for offset in (0, 37, 81, 120)]
        for a, b in zip(still, still[1:]):
            # The old test (mean grey change of the whole strip) called it a move.
            old = float(np.mean(np.abs(np.mean(a, axis=2) - np.mean(b, axis=2))))
            self.assertGreaterEqual(old, 4.0)
            self.assertFalse(daily_settle.reward_row_moved(a, b))
        moved = daily_settle.reward_row(self._chevron_row(37, items_x=(500, 580, 660)))
        self.assertTrue(daily_settle.reward_row_moved(still[0], moved))
        # A long row: items cover the strip, a drag swaps them.
        self.assertTrue(daily_settle.reward_row_moved(
            daily_settle.reward_row(self._row(40)), daily_settle.reward_row(self._row(90))
        ))
        self.assertFalse(daily_settle.reward_row_moved(
            daily_settle.reward_row(self._row(40)), daily_settle.reward_row(self._row(40))
        ))
        # Nothing but background: nothing to compare, no move.
        blank = daily_settle.reward_row(np.full((1440, 2560, 3), (110, 55, 20), np.uint8))
        self.assertFalse(daily_settle.reward_row_moved(blank, blank))

    def test_reward_kinds_cap_the_pictures_on_both_clients(self):
        for traditional in (True, False):
            for word, kinds in (("獲得3種", 3), ("獲得24種", 24), ("獲得 15 種", 15)):
                text = "".join(box.name for box in read([("REWARD", 900, 320, 180, 60), (word, 950, 380, 100, 30)], traditional))
                self.assertEqual(kinds, daily_settle.reward_kinds(text), (word, traditional))
        self.assertIsNone(daily_settle.reward_kinds("REWARD"))
        self.assertIsNone(daily_settle.reward_kinds(""))
        cases = {None: 5, 1: 1, 3: 1, 14: 1, 15: 2, 24: 2, 25: 3, 40: 4, 200: 5}
        for kinds, pages in cases.items():
            self.assertEqual(pages, daily_settle.reward_pages(kinds), kinds)

    def test_a_short_reward_is_saved_once_and_not_dragged(self):
        # 「获得3种」 fits one screen: one picture, no drag (it used to drag
        # 4 times and save the same screen 5 times).
        frames = [self._chevron_row(offset) for offset in (0, 0, 37, 81, 120, 3, 50, 90)]
        task, order = self._reward_task(frames, reward=lambda: (True, False, "REWARD 获得3种"))
        self.assertTrue(self._run_reward(task, order))
        self.assertEqual(1, sum(1 for item in order if isinstance(item, tuple) and item[0] == "settle"))
        self.assertEqual(0, sum(1 for item in order if item[0] == "drag"))
        self.assertEqual("任务奖励·一键进行：关掉奖励", order[-1])

    def test_unread_count_short_row_with_sliding_chevrons_is_saved_once(self):
        # 「获得N种」 not read: one drag shows the items did not move, stop.
        frames = [self._chevron_row(offset) for offset in (0, 0, 37, 81, 120, 3, 50, 90)]
        task, order = self._reward_task(frames, reward=lambda: (True, False, "REWARD"))
        self.assertTrue(self._run_reward(task, order))
        self.assertEqual(1, sum(1 for item in order if isinstance(item, tuple) and item[0] == "settle"))
        self.assertEqual(1, sum(1 for item in order if item[0] == "drag"))

    def test_a_drag_that_closed_the_reward_stops_and_presses_nothing_more(self):
        seen = iter([(True, False, "REWARD")] * 2 + [(False, False, "")] * 5)
        task, order = self._reward_task([self._row(40)] * 6, reward=lambda: next(seen))
        self.assertTrue(self._run_reward(task, order))
        self.assertEqual(["任务奖励·一键进行", ("settle", 40), ("drag", (2267, 733), (347, 733))], order)

    def test_a_failed_capture_still_closes_the_reward(self):
        frame = self._row(40)
        task, order = self._reward_task([frame, RuntimeError("no window")] + [frame] * 5)
        self.assertTrue(self._run_reward(task, order))
        self.assertEqual(["任务奖励·一键进行", "任务奖励·一键进行：关掉奖励"], order)

    @staticmethod
    def _fixture(name):
        import cv2

        frame = cv2.imread(f"tests/fixtures/daily_settle/{name}")
        assert frame is not None, name
        return frame

    def test_flashing_reveal_tiles_are_told_from_a_revealed_row(self):
        # Leo 12-10 简中 「获得33种」: tiles 11-14 still flashing white.
        flash = daily_settle.reward_row(self._fixture("reward_1210_cn_reveal_flash.jpg"))
        self.assertTrue(daily_settle.reward_flashing(flash))
        for name in ("reward_1210_cn_dragged.jpg", "reward_1210_cn_mail.jpg"):
            self.assertFalse(daily_settle.reward_flashing(daily_settle.reward_row(self._fixture(name))), name)
        for frame in (self._row(40), self._chevron_row(37), np.zeros((1080, 1920, 3), np.uint8)):
            self.assertFalse(daily_settle.reward_flashing(daily_settle.reward_row(frame)))

    def test_the_first_reward_picture_waits_for_the_reveal_effect(self):
        # Leo 12-10 「可能要等個一秒 在截圖 因為太快 他特效還沒跑完」: the old
        # code saved the first frame that showed REWARD (white tiles in it).
        flash = self._fixture("reward_1210_cn_reveal_flash.jpg")
        done = self._fixture("reward_1210_cn_dragged.jpg")
        for words in ("REWARD 获得3种", "REWARD 獲得3種"):  # 简中 / 繁中: the wait reads no words
            task, order = self._reward_task(
                [done, flash, flash, done, done, done], reward=lambda w=words: (True, False, w)
            )
            saved = []
            with mock.patch("src.tasks.run_report.save_picture", side_effect=lambda f, kind: saved.append(f)):
                with mock.patch.object(daily_settle, "one_click_lit", lambda _f: True):
                    self.assertTrue(task._settle_one_click([], who="任务奖励"))
            self.assertEqual(1, len(saved), words)
            self.assertFalse(daily_settle.reward_flashing(daily_settle.reward_row(saved[0])), words)
            self.assertEqual(daily_settle.REWARD_REVEAL_MIN_SECONDS, task.sleep.call_args_list[0].args[0])
            # lit check, 2 flashing, 2 still (+1 after a drag when 「獲得N種」 is not converted here)
            self.assertGreaterEqual(task.capture_frame.call_count, 5, words)

    def test_a_reveal_that_never_settles_is_saved_at_the_cap(self):
        flash = self._fixture("reward_1210_cn_reveal_flash.jpg")
        task = SimpleNamespace(capture_frame=mock.Mock(return_value=flash), log_info=mock.Mock())
        clock = Clock()
        task.sleep = clock.sleep
        with mock.patch.object(daily_settle, "monotonic", clock):
            frame = daily_settle.wait_reward_revealed(task, "任务奖励·一键进行")
        self.assertIs(flash, frame)
        self.assertLessEqual(clock.now, daily_settle.REWARD_REVEAL_MAX_SECONDS + daily_settle.REWARD_REVEAL_LOOK_SECONDS)
        self.assertIn("闪白光", task.log_info.call_args.args[0])

    def test_mail_reward_picture_waits_for_the_reveal_too(self):
        # The mail's REWARD is the same row (12-10 4K 简中 「获得11种」).
        from src.tasks import claim_page

        flash = self._fixture("reward_1210_cn_reveal_flash.jpg")
        done = self._fixture("reward_1210_cn_mail.jpg")
        task = object.__new__(claim_page.ClaimPageMixin)
        task.report_picture_kind = "mail"
        task.capture_frame = mock.Mock(side_effect=[flash, done, done])
        task.sleep = mock.Mock()
        task.log_info = mock.Mock()
        saved = []
        with mock.patch("src.tasks.run_report.save_picture", side_effect=lambda f, kind: saved.append((f, kind))):
            task._save_reward_picture(flash, reveal_label="领取邮件")
            self.assertIs(done, saved[-1][0])
            # Other reward pictures (no REWARD row) are saved as they are.
            task._save_reward_picture(flash)
            self.assertIs(flash, saved[-1][0])
            # Tasks that keep no picture do not wait at all.
            task.report_picture_kind = None
            task._save_reward_picture(flash, reveal_label="领取任务奖励")
        self.assertEqual(2, len(saved))
        self.assertEqual(3, task.capture_frame.call_count)

    def test_a_page_that_never_opens_presses_nothing(self):
        page = FakePage(PAGE_ROWS, lit={635})
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task._open_page_from_home = mock.Mock(return_value=False)
        self.assertEqual({}, task._settle_rows((RESTAURANT_SALES,)))
        self.assertEqual([], page.presses)
        task._leave_to_home.assert_not_called()

    def test_entry_is_the_icon_twice_then_the_word_under_it(self):
        task, patcher = settle_task(FakePage(PAGE_ROWS))
        self.addCleanup(patcher.stop)
        task._open_daily_settle()
        label, entry, titles = task._open_page_from_home.call_args.args
        self.assertEqual("每日结算", label)
        self.assertEqual(("每日结算",), titles)
        self.assertEqual(
            [daily_settle.ENTRY_POINT, daily_settle.ENTRY_POINT, daily_settle.LABEL_POINT],
            [entry(), entry(), entry()],
        )

    def test_one_key_run_all_is_never_pressed(self):
        # 一键进行 costs a paid currency: nothing here may press its spot.
        self.assertNotIn("进行", "".join(daily_settle.BUTTON_WORDS))


class TasksUseThePageTest(unittest.TestCase):
    def test_regulars_task_presses_the_restaurant_row(self):
        page = FakePage(PAGE_ROWS, lit={754})
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        self.assertTrue(task.run_claim())
        self.assertEqual([754], page.presses)
        self.assertEqual("已领取", task.info["常客圣石结果"])

    def test_regulars_task_with_nothing_to_collect_is_done(self):
        page = FakePage(PAGE_ROWS)
        task, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        self.assertTrue(task.run_claim())
        self.assertEqual([], page.presses)

    def test_regulars_row_missing_is_a_failure_with_its_reason(self):
        rows = [row for row in PAGE_ROWS if row[0] != "格鲁菲餐厅"]
        task, patcher = settle_task(FakePage(rows))
        self.addCleanup(patcher.stop)
        task.log_warning = lambda *_a, **_k: None
        self.assertFalse(task.run_claim())
        self.assertIn("格鲁菲餐厅", task.info["状态"])

    def _daily(self, page):
        from src.tasks.DailyTask import DailyTask

        source, patcher = settle_task(page)
        self.addCleanup(patcher.stop)
        task = object.__new__(DailyTask)
        for name in (
            "config", "info", "info_set", "log_info", "sleep", "capture_frame",
            "_reference_boxes", "_roi_boxes", "_click_box", "scroll_client",
            "_sleep_after_recognition", "_save_flow_diagnostic", "_settle_after_claim",
            "_leave_to_home", "_open_page_from_home", "_wait_for_home_confirmation",
            "press_and_confirm", "claim_log_name",
        ):
            setattr(task, name, getattr(source, name))
        task._status_set = task.info_set
        task._step_why = ""
        return task

    def test_collect_presses_restaurant_sales_and_fish_trap(self):
        from src.tasks.DailyTask import DailyTask

        page = FakePage(PAGE_ROWS, lit={635, 754, 878, 1352})
        task = self._daily(page)
        self.assertTrue(DailyTask.run_business_collect(task))
        self.assertEqual([635, 878], page.presses)  # not the 格鲁菲餐厅 row
        self.assertEqual("餐馆营业额：已领取，渔笼：已领取", task.info["一键收菜结果"])

    def test_content_rewards_presses_complete(self):
        from src.tasks.DailyTask import DailyTask

        page = FakePage(PAGE_ROWS, lit={635, 1352})
        task = self._daily(page)
        self.assertTrue(DailyTask.run_content_rewards(task))
        self.assertEqual([1352], page.presses)

    def test_failed_collect_notes_why_into_the_step(self):
        from src.tasks.DailyTask import DailyTask

        page = FakePage([])
        task = self._daily(page)
        self.assertFalse(DailyTask.run_business_collect(task))
        self.assertIn("餐馆营业额", task._step_why)


class MissionRewardOnSettlePageTest(unittest.TestCase):
    """领取任务奖励 presses 每日结算's 任务奖励 row (Leo 12-03 「任務獎勵也可以在
    每日結算裡面領吧」); the old 任务 page only when that row is not there."""

    def task(self, results):
        from src.tasks.RewardClaimTasks import MissionRewardTask

        task = object.__new__(MissionRewardTask)
        task.name = "领取任务奖励"
        task.config = {}
        task.info = {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda *_a, **_k: None
        task.log_warning = lambda *_a, **_k: None
        task._settle_rows = mock.Mock(return_value=results)
        task._claim_on_mission_page = mock.Mock(return_value=True)
        task._wait_for_home_confirmation = lambda *_a, **_k: True
        return task

    def test_claimed_or_nothing_left_on_the_settle_page(self):
        for result in (ROW_CLAIMED, ROW_DONE):
            task = self.task({MISSION_REWARDS.label: result})
            self.assertTrue(task.run_claim())
            task._settle_rows.assert_called_once_with(
                (MISSION_REWARDS,) + SETTLE_AGAIN_ROWS, one_click_first="任务奖励"
            )
            task._claim_on_mission_page.assert_not_called()

    def test_last_look_presses_what_lit_up_again(self):
        # Leo 12-03 「可以在結尾的時候 你再打開一次每日結算來確認」: 收菜, 常客,
        # 游戏内容奖励 too; never the 抽抽乐 or hunt rows.
        labels = [row.label for row in SETTLE_AGAIN_ROWS]
        self.assertEqual(["餐馆营业额", "渔笼", "格鲁菲餐厅常客", "游戏内容奖励"], labels)
        task = self.task({MISSION_REWARDS.label: ROW_CLAIMED, "游戏内容奖励": ROW_FAILED})
        with mock.patch("src.tasks.RewardClaimTasks.run_report.add_current_note") as note:
            self.assertTrue(task.run_claim())  # 任务奖励 is in
        note.assert_called_once()
        self.assertIn("游戏内容奖励", note.call_args[0][0])
        # Turned off: 任务奖励 only.
        task = self.task({MISSION_REWARDS.label: ROW_CLAIMED})
        task.config = {"最后再看一次每日结算": False}
        self.assertTrue(task.run_claim())
        task._settle_rows.assert_called_once_with((MISSION_REWARDS,), one_click_first="")

    def test_no_row_falls_back_to_the_mission_page(self):
        for results in ({MISSION_REWARDS.label: ROW_MISSING}, {}):
            task = self.task(results)
            self.assertTrue(task.run_claim())
            task._claim_on_mission_page.assert_called_once()

    def test_failed_press_does_not_try_the_old_page(self):
        task = self.task({MISSION_REWARDS.label: ROW_FAILED})
        self.assertFalse(task.run_claim())
        task._claim_on_mission_page.assert_not_called()


if __name__ == "__main__":
    unittest.main()
