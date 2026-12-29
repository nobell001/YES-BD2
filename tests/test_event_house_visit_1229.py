"""YES-BD2 #203: an event task asks for one visit to 我的小屋 a day.

Player ruliang212, v0.6.17 简中 1080, 12-27 to 12-29: the Pickup活动任务 page kept
「前往「我的小屋」 0/1」 every day, so the two 拼图用触控笔 it gives were missed.
The words and counts below are the ones in that player's log.  The pictures are
from the 2K clone (繁中, 12-29): the row before and after one visit, which the
game counted at once (「移動至我的小屋 1／1 完成！」), and 我的小屋 itself.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.claim_page import PAGE_TITLE_ROI
from src.tasks.EventRewardTask import (
    EVENT_ENTRY_POINT,
    PANEL_ROI,
    EventRewardTask,
    house_visit_open,
)
from src.tasks.my_house import HOUSE_ENTRY_POINT, HOUSE_TITLE_KEYWORDS
from src.utils import game_language, game_text, game_text_en
from src.utils.frozen_screen import FrozenScreen, ItemTooLong
from tests.test_page_lookalikes import navigator_with_real_ocr

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "event_reward"


def _box(name, x, y, w=200, h=30):
    return SimpleNamespace(name=name, x=x, y=y, width=w, height=h)


def _page(count, name="前往「我的小屋」"):
    boxes = [
        _box(name, 1000, 300),
        _box(name, 1000, 335, 160, 22),
        _box("2", 1560, 336, 14, 22),
        _box("每日登录11", 1000, 400),
        _box("请每天登录游戏。", 1000, 435, 160, 22),
        _box("试玩抽抽乐11", 1000, 500),
        _box("全部领取", 1450, 790, 120),
    ]
    if count:
        boxes.insert(1, _box(count, 1210, 302, 40, 26))
    return boxes


class HouseTaskReadTest(unittest.TestCase):
    def test_not_done_is_open(self):
        for count in ("0/1", "0 /1", "01", "O/1"):
            with self.subTest(count=count):
                self.assertTrue(house_visit_open(_page(count)))

    def test_count_in_the_same_box(self):
        self.assertTrue(house_visit_open([_box("前往「我的小屋」 0/1", 1000, 300)]))
        self.assertFalse(house_visit_open([_box("前往「我的小屋」1/1", 1000, 300)]))

    def test_done_is_not(self):
        for count in ("1/1", "11", "1 /1"):
            with self.subTest(count=count):
                self.assertFalse(house_visit_open(_page(count)))

    def test_split_count(self):
        boxes = _page("0") + [_box("/1", 1255, 302, 20, 26)]
        self.assertTrue(house_visit_open(boxes))

    def test_unread_count_is_open(self):
        self.assertTrue(house_visit_open(_page("")))

    def test_the_rewards_number_is_not_the_count(self):
        boxes = [_box("前往「我的小屋」", 1000, 300), _box("11", 1560, 302, 20, 26)]
        self.assertTrue(house_visit_open(boxes))

    def test_any_words_before_the_room(self):
        for name in ("移動至我的小屋", "移动至我的小屋", "前往『我的小屋』", "參觀我的小屋"):
            with self.subTest(name=name):
                self.assertTrue(house_visit_open(_page("0/1", name)))

    def test_english(self):
        for name in ("Visit My Room", "Go to 'My Room'", "Visit [My Room]", "Move to My Room"):
            with self.subTest(name=name):
                boxes = _page("0/1", name)
                self.assertTrue(house_visit_open(boxes))
                game_text_en.fix_boxes(boxes)
                self.assertTrue(house_visit_open(boxes))

    def test_other_pages_do_not_ask(self):
        self.assertFalse(house_visit_open([]))
        login = _box("每日登录 0/1", 1000, 300)
        self.assertFalse(house_visit_open([login, _box("我的小屋", 100, 100)]))
        self.assertFalse(house_visit_open([_box("获得「我的小屋」家具 0/1", 1000, 300)]))


class RealPagesTest(unittest.TestCase):
    """The task's own reading path on the 2K pictures, with the real OCR."""

    @classmethod
    def setUpClass(cls):
        cls.read = staticmethod(navigator_with_real_ocr().task.ocr)

    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)

    def _task(self):
        task = object.__new__(EventRewardTask)
        task.info_set = lambda *a, **k: None
        return task

    def _boxes(self, name, roi, size):
        frame = cv2.imread(str(FIXTURES / name))
        self.assertIsNotNone(frame, name)
        frame = cv2.resize(frame, size, interpolation=cv2.INTER_CUBIC)
        height, width = frame.shape[:2]
        sx, sy = width / 1920, height / 1080
        x, y, w, h = roi
        x0, y0 = int(x * sx), int(y * sy)
        crop = frame[y0 : int((y + h) * sy), x0 : int((x + w) * sx)].copy()
        boxes = [SimpleNamespace(**vars(box)) for box in self.read(frame=crop)]
        game_text.note_boxes(boxes)
        game_text.fix_boxes(boxes)
        for box in boxes:
            box.x, box.y = (box.x + x0) / sx, (box.y + y0) / sy
            box.width, box.height = box.width / sx, box.height / sy
        return boxes

    def test_the_row_before_and_after_the_visit(self):
        for size in ((1280, 720), (1920, 1080), (2560, 1440)):
            with self.subTest(size=size):
                before = self._boxes("house_task_open_tw_2k_1229.jpg", PANEL_ROI, size)
                after = self._boxes("house_task_done_tw_2k_1229.jpg", PANEL_ROI, size)
                self.assertTrue(house_visit_open(before), [box.name for box in before])
                self.assertFalse(house_visit_open(after), [box.name for box in after])

    def test_other_event_pages_do_not_ask(self):
        for name in ("exchange_page_tw_2k_as_1080.jpg", "puzzle_page_tw_clone_1080.jpg"):
            with self.subTest(page=name):
                self.assertFalse(house_visit_open(self._boxes(name, PANEL_ROI, (1920, 1080))))

    def test_the_house_is_known_by_its_title(self):
        task = self._task()
        for name, wanted in (
            ("house_page_tw_2k_1229.jpg", True),
            ("house_task_open_tw_2k_1229.jpg", False),
        ):
            with self.subTest(page=name):
                boxes = self._boxes(name, PAGE_TITLE_ROI, (1920, 1080))
                text = task._boxes_text(boxes)
                self.assertEqual(wanted, task._title_matches(text, HOUSE_TITLE_KEYWORDS), text)


class HouseVisitRunTest(unittest.TestCase):
    """The run with the page's own words; opening and leaving are faked."""

    def _run(self, counts, house="ok", badged=(1, 1, 1)):
        steps, warnings = [], []
        task = object.__new__(EventRewardTask)
        task.info_set = lambda *a, **k: None
        task.log_info = lambda *a, **k: None
        task.log_warning = lambda text, *a, **k: warnings.append(text)
        task.sleep = lambda *_a: None
        task._sleep_after_recognition = lambda *a: None
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), dtype=np.uint8)
        task._paid_now = lambda *_a: False
        task._hand_points = lambda *_a: []
        task._claim_fail = lambda stage: steps.append(f"fail {stage}") or False
        state = {"sweep": 0}
        task._reference_boxes = lambda *_a: _page(counts[state["sweep"]])

        def open_page(label, point, _title):
            steps.append(f"open {label}")
            self.assertEqual(
                {"活动": EVENT_ENTRY_POINT, "我的小屋": HOUSE_ENTRY_POINT}[label], point
            )
            if label == "我的小屋":
                task._why = "小屋的原因"
                if isinstance(house, Exception):
                    raise house
                return house != "closed"
            return True

        def sweep(_skipped):
            steps.append("sweep")
            if badged[state["sweep"]]:
                task._press_what_is_lit("mypick!")
            state["sweep"] += 1
            return badged[state["sweep"] - 1]

        task._open_page_from_home = open_page
        task._leave_to_home = lambda label, _t: steps.append(f"home {label}") or (
            label == "活动" or house != "no way back"
        )
        task._sweep_list = sweep
        self.task = task
        return task.run_claim(), steps, warnings

    BEFORE = ["open 活动", "sweep", "home 活动"]

    def test_asked_goes_once_then_claims_and_looks_again(self):
        ok, steps, warnings = self._run(["0/1", "1/1", "1/1"])
        self.assertTrue(ok)
        self.assertEqual(
            self.BEFORE
            + ["open 我的小屋", "home 我的小屋"]
            + ["open 活动", "sweep", "home 活动", "open 活动", "sweep", "home 活动"],
            steps,
        )
        self.assertEqual([], warnings)

    def test_done_or_not_asked_stays_as_before(self):
        ok, steps, _warnings = self._run(["1/1", "1/1"])
        self.assertTrue(ok)
        self.assertEqual(self.BEFORE + ["open 活动", "sweep", "home 活动"], steps)

    def test_nothing_new_after_the_visit_ends_there(self):
        _ok, steps, _warnings = self._run(["0/1", "1/1"], badged=(1, 0))
        self.assertEqual(2, steps.count("sweep"))

    def test_a_house_that_does_not_open_never_fails_the_run(self):
        for house in ("closed", "no way back", FrozenScreen("卡住")):
            with self.subTest(house=house):
                ok, steps, warnings = self._run(["0/1", "0/1", "0/1"], house=house)
                self.assertTrue(ok)
                self.assertEqual(1, steps.count("open 我的小屋"))
                self.assertGreaterEqual(steps.count("sweep"), 2)
                self.assertIn("还没算完成", warnings[-1])
                self.assertEqual("", self.task._why)

    def test_the_items_time_limit_still_ends_it(self):
        with self.assertRaises(ItemTooLong):
            self._run(["0/1", "0/1"], house=ItemTooLong("太久"))


class DailyHouseVisitTest(unittest.TestCase):
    """Leo 2026-12-29 「那就把進小屋加進日常裡面」: every day, asked or not."""

    def _visit(self, opened=True, home=True, error=None):
        from src.tasks.DailyTask import DailyTask

        task = object.__new__(DailyTask)
        self.warnings, self.steps = [], []
        task.log_info = lambda *a, **k: None
        task.log_warning = lambda text, *a, **k: self.warnings.append(text)
        task._sleep_after_recognition = lambda *a: None

        def open_page(_label, point, _title):
            self.assertEqual(HOUSE_ENTRY_POINT, point)
            if error is not None:
                raise error
            return opened

        task._open_page_from_home = open_page
        task._leave_to_home = lambda *_a: home
        task.home_after_done = lambda name: self.steps.append(f"home after {name}") or True
        with mock.patch(
            "src.tasks.DailyTask.recover_to_home",
            lambda _task: self.steps.append("recover") or True,
        ):
            return task.run_house_visit()

    def test_in_and_out(self):
        self.assertIs(True, self._visit())
        self.assertEqual([], self.steps + self.warnings)

    def test_back_not_seen_goes_home_and_still_counts(self):
        self.assertIs(True, self._visit(home=False))
        self.assertEqual(["home after 我的小屋"], self.steps)

    def test_not_opened_is_skipped_never_failed(self):
        from src.tasks.DailyTask import STEP_SKIPPED

        for case in ({"opened": False}, {"error": FrozenScreen("卡住")}):
            with self.subTest(case=case):
                self.assertEqual(STEP_SKIPPED, self._visit(**case))
                self.assertEqual(["recover"], self.steps)
                self.assertIn("没打开", self.warnings[0])

    def test_runs_before_the_event_rewards(self):
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN

        keys = [child.config_key for child in DAILY_BATCH_CHILDREN]
        self.assertLess(keys.index("公会、小屋、酒馆"), keys.index("领取活动奖励"))


class CardWordsTest(unittest.TestCase):
    def test_the_guild_card_says_what_it_does(self):
        from src.ui.shell.task_pane import IN_SHORT

        self.assertIn("我的小屋", IN_SHORT["公会、小屋、酒馆"])
        self.assertNotIn("酒馆", IN_SHORT["公会、小屋、酒馆"])


if __name__ == "__main__":
    unittest.main()
