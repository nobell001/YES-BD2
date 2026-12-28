"""自动搓粉 (YES-BD2 #166): the plan, the record, and a whole run on a fake game."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

from src.tasks import PowderTask as task_file
from src.tasks import powder_plan as plan
from src.tasks.CraftGearTask import (
    BACK_BUTTON_POINT,
    RECIPE_BUTTONS_ROI,
    RECIPE_TITLE_ROI,
    RESULT_CONFIRM_ROI,
    SECTION_HEADER_ROI,
)
from src.tasks import powder_screen as screen
from src.tasks.enhance_dialog import (
    AUTO_DISMANTLE_SWITCH_POINT,
    COUNT_ROW_ROI,
    COUNT_STEP_POINTS,
    ENHANCE_CANCEL_POINT,
    ENHANCE_DIALOG_ROI,
    ENHANCE_START_ROI,
    RESULT_ROI,
)
from src.utils import click_jitter, player_fix
from src.utils.game_text import to_tool_text


def box(text, cx, cy, width=60, height=30):
    return SimpleNamespace(name=text, x=cx - width / 2, y=cy - height / 2, width=width, height=height)


class PlanTest(unittest.TestCase):
    def test_only_ticked_rows_with_their_own_level_and_count(self):
        rows = plan.orders(
            {
                "ring": {"on": True, "level": 9, "count": 3},
                "sword": {"on": True, "level": 5, "count": 20},
                "hat": {"on": False, "level": 5, "count": 20},
                "unknown": {"on": True},
            }
        )
        self.assertEqual([("sword", 5, 20), ("ring", 9, 3)], [(r.gear.id, r.level, r.count) for r in rows])

    def test_broken_settings_fall_back_into_range(self):
        (row,) = plan.orders({"sword": {"on": True, "level": 40, "count": "x"}})
        self.assertEqual((plan.MAX_LEVEL, plan.DEFAULT_COUNT), (row.level, row.count))
        self.assertEqual([], plan.orders(None))
        self.assertEqual([], plan.orders({"sword": 3}))

    def test_cost_matches_the_live_craft(self):
        # Live 2026-09-26: one +5 佣兵剑 = 135 gold, 精炼粉末×8.
        rows = plan.orders({"sword": {"on": True, "level": 5, "count": 1}})
        self.assertEqual({"gold": 135, "medicine": 3, "powder": 8}, plan.cost(rows))

    def test_every_recipe_has_its_picture(self):
        self.assertEqual(10, len(plan.GEARS))
        for gear in plan.GEARS:
            self.assertTrue(gear.icon.is_file(), gear.icon)


class ReadTest(unittest.TestCase):
    def test_every_name_on_the_simplified_client(self):
        for gear in plan.GEARS:
            self.assertIs(gear, plan.gear_named(gear.name))

    def test_every_name_on_the_traditional_client(self):
        names = {
            "傭兵劍": "sword", "傭兵杖": "staff", "傭兵盔甲": "armor", "傭兵長袍": "robe", "傭兵帽子": "hat", "傭兵頭盔": "hat",
            "傭兵頭環": "circlet", "傭兵戒指": "ring", "傭兵項鍊": "necklace", "傭兵手套": "gloves", "傭兵手鐲": "bracelet",
        }
        for name, gear_id in names.items():
            self.assertEqual(gear_id, plan.gear_named(to_tool_text(name, True)).id, name)

    def test_one_misread_character_only_when_one_name_is_that_close(self):
        self.assertEqual("necklace", plan.gear_named("佣兵项琏").id)
        self.assertEqual("armor", plan.gear_named("佣兵盔申").id)
        self.assertEqual("hat", plan.gear_named("佣兵头盗").id)
        self.assertIsNone(plan.gear_named("佣兵手"))  # 手杖 / 手套 / 手环
        self.assertIsNone(plan.gear_named("佣兵盔"))  # 剑 / 帽 / 盔甲
        self.assertIsNone(plan.gear_named("骑士剑"))
        self.assertIsNone(plan.gear_named(""))

    def test_title_needs_the_n_letter(self):
        self.assertEqual("sword", task_file.recipe_gear([box("佣兵剑", 306, 104), box("N", 246, 103)]).id)
        self.assertEqual("sword", task_file.recipe_gear([box("N 佣兵剑", 300, 104), box("武器", 272, 140)]).id)
        self.assertIsNone(task_file.recipe_gear([box("R", 246, 103), box("佣兵剑", 306, 104)]))

    def test_powder_in_both_clients(self):
        self.assertEqual(80, plan.powder_read("分解结果 精炼粉末 ×80"))
        self.assertEqual(1280, plan.powder_read(to_tool_text("分解結果 精煉粉末×1,280", True)))
        self.assertEqual(80, plan.powder_read(to_tool_text("強化粉末×80", True)))
        self.assertIsNone(plan.powder_read("分解结果"))

    def test_the_medicine_total(self):
        for text, amount in (("292,067", 292067), ("292.067", 292067), ("85", 85), ("◆1,024", 1024)):
            self.assertEqual(amount, plan.amount_read(text), text)
        for text in ("", "306,291,429 292,067", "29,2067", "N"):
            self.assertIsNone(plan.amount_read(text), text)

    def test_stock(self):
        self.assertEqual(((1234, 3), (56, 3)), plan.stock_read("1,234/3 56/3"))
        self.assertEqual(18, plan.craftable(((1234, 3), (56, 3))))
        self.assertIsNone(plan.craftable(()))


class CountRowTest(unittest.TestCase):
    def test_small_numbers_go_by_the_close_read(self):
        # The thin "7" is unseen or "1" in the row read (live 2026-09-26).
        for row, alone, count in ((None, "7", 7), (1, "7", 7), (20, "", 20), (20, "20", 20), (None, "", None)):
            self.assertEqual(count, task_file.count_shown(row, alone), (row, alone))

    def test_big_numbers_need_both_reads(self):
        self.assertEqual(1000, task_file.count_shown(1000, "1,000"))
        for row, alone in ((1000, "100"), (100, "10"), (None, "100"), (1000, "")):
            self.assertIsNone(task_file.count_shown(row, alone), (row, alone))

    def test_buttons(self):
        texts = ["MIN", "最小", "－10", "+10", "＋100", "1,000", "MAX", "最大", "装备"]
        found = [(kind, number) for kind, number, _box in task_file.count_buttons([box(x, 0, 0) for x in texts])]
        self.assertEqual(
            [("least", 1), ("least", 1), ("by", -10), ("by", 10), ("by", 100), ("to", 1000), ("most", 0), ("most", 0)],
            found,
        )


class CutOffBatchTest(unittest.TestCase):
    BEFORE = ((100, 3), (50, 3), (900, 3))

    def test_materials_tell_whether_it_was_made(self):
        self.assertEqual(plan.NOT_MADE, plan.was_made(self.BEFORE, self.BEFORE, 10))
        self.assertEqual(plan.MADE, plan.was_made(self.BEFORE, ((70, 3), (20, 3), (870, 3)), 10))

    def test_anything_else_is_not_certain(self):
        for after in ((), ((70, 3), (20, 3)), ((70, 3), (50, 3), (900, 3)), ((160, 3), (50, 3), (900, 3)), ((100, 4), (50, 4), (900, 5))):
            self.assertEqual(plan.UNSURE, plan.was_made(self.BEFORE, after, 10), after)
        self.assertEqual(plan.UNSURE, plan.was_made([], self.BEFORE, 10))


class ProgressFileTest(unittest.TestCase):
    def test_saved_and_read_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "configs" / "powder_progress.json"
            progress = plan.Progress(cells={"sword": 0})
            progress.add("sword", 10, 9, 72)
            progress.pending = {"id": "sword", "level": 5, "count": 10, "stock": []}
            plan.save_progress(progress, path)
            again = plan.load_progress(path)
            self.assertEqual({"made": 10, "dismantled": 9, "powder": 72}, again.row("sword"))
            self.assertEqual(progress.pending, again.pending)
            self.assertEqual({"sword": 0}, again.cells)

    def test_missing_or_broken_file_is_an_empty_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "p.json"
            self.assertEqual({}, plan.load_progress(path).done)
            for text in ("{", "[]", '{"done": 3, "pending": {"id": "x"}, "cells": []}'):
                path.write_text(text, encoding="utf-8")
                progress = plan.load_progress(path)
                self.assertEqual(({}, None, {}), (progress.done, progress.pending, progress.cells))


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "craft_gear"


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealPictureTest(unittest.TestCase):
    """2K clone, 2026-12-22, game in English (the row's label is put into the
    language the tool reads; numbers and buttons are the picture's own)."""

    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def game(self, picture):
        frame = cv2.imread(str(FIXTURES / picture))

        def read(crop, x=0, y=0):
            found = []
            for points, (text, _score) in self.engine.ocr(crop)[0] or []:
                (left, top), (right, bottom) = points[0], points[2]
                text = text.replace("Items to Craft", "装备制作数量")
                found.append(box(text, x + (left + right) / 2, y + (top + bottom) / 2, right - left, bottom - top))
            return found

        def boxes(frame, roi, name):
            x, y, w, h = roi
            return read(frame[y : y + h, x : x + w], x, y)

        game = FakeGame({})
        game.capture_frame = lambda: frame
        game._reference_boxes = game._roi_boxes = boxes
        game.ocr = lambda frame, **_: read(frame)
        game._lone_read = lambda *a: task_file.PowderTask._lone_read(game, *a)
        return game

    def test_materials_and_medicine(self):
        game = self.game("recipe_sword_en_1080.jpg")
        stock = game._stock(plan.BY_ID["sword"])
        self.assertEqual(((480485, 3), (335235, 3), (292067, 3)), stock)
        self.assertEqual(97355, plan.craftable(stock))
        self.assertEqual((), game._stock(plan.BY_ID["hat"]))  # needs 4 and 4

    def test_count_row(self):
        for picture, count in (("settings_one_en_1080.jpg", 1), ("settings_most_en_1080.jpg", 2000)):
            game = self.game(picture)
            self.assertEqual(count, game._count_shown(), picture)
            found = task_file.count_buttons(
                game._reference_boxes(game.capture_frame(), task_file.COUNT_BUTTONS_ROI, "")
            )
            self.assertEqual([("least", 1), ("by", -100), ("by", 100), ("most", 0)], [row[:2] for row in found])

    def test_pages_are_told_by_their_buttons(self):
        for picture, page in (
            ("list_n_en_1080.jpg", ""),
            ("recipe_sword_en_1080.jpg", "recipe"),
            ("settings_one_en_1080.jpg", "settings"),
            ("settings_most_en_1080.jpg", "settings"),
        ):
            frame = cv2.imread(str(FIXTURES / picture))
            for size in ((1920, 1080), (2560, 1440), (1280, 720)):
                self.assertEqual(page, screen.page_of(cv2.resize(frame, size)), (picture, size))
            self.assertEqual("", screen.page_of((frame * 0.6).astype(np.uint8)), picture)  # fading
        one, most = (cv2.imread(str(FIXTURES / f"settings_{name}_en_1080.jpg")) for name in ("one", "most"))
        rows = [[screen.picture(frame, row) for frame in (one, most)] for row in (screen.LEVEL_ROW, screen.COUNT_ROW)]
        self.assertEqual([True, False], [screen.same_text(*row) for row in rows])

    def test_the_same_number_drawn_anew_is_the_same(self):
        # 2K clone, 12-22 and 12-28: +5 and 2,000 each time, the letters' edges
        # differ (41 and 101 pixels); then +9 and 2,000 at its price.
        drawn = cv2.imread(str(FIXTURES / "rows_drawn_anew_tw_1080.png"))
        rows = [np.hsplit(half, 3) for half in np.vsplit(drawn, 2)]
        for first, again, other in rows:
            self.assertFalse(np.array_equal(first, again))
            self.assertTrue(screen.same_text(first, again))
            self.assertFalse(screen.same_text(first, other))
            self.assertFalse(screen.same_text(first, np.zeros_like(first)))

    def test_the_cells_are_where_the_list_has_them(self):
        frame = cv2.imread(str(FIXTURES / "list_n_en_1080.jpg"))
        first = self.game("list_n_en_1080.jpg")._n_section()
        self.assertIsNotNone(first)
        for place in range(len(plan.GEARS)):
            x, y = task_file.cell_point(first, place)
            # Every cell's own green frame lies under the point; the next place has none.
            self.assertGreater(int(frame[y - 50 : y + 50, x - 50 : x + 50].max()), 150, place)
        x, y = task_file.cell_point(first, len(plan.GEARS))
        self.assertLess(int(frame[y - 50 : y + 50, x - 50 : x + 50].max()), 60)


class ToolGone(Exception):
    """The tool, the game or the PC stopped at this moment."""


class FakeGame(task_file.PowderTask):
    """The craft list, recipe page and 强化设置 of a game that counts."""

    ORDER = [gear.id for gear in plan.GEARS]

    def __init__(self, choice):  # no BaseBD2Task set-up
        self.config = {task_file.PLAN_KEY: choice}
        self.name = "自动搓粉"
        self.screen, self.recipe, self.result = "home", None, ""
        self.bag_opened = 0
        self.stock = {gear.id: [10**6] * 3 for gear in plan.GEARS}
        self.game_count, self.game_level = 1, 0
        # One press and the row's buttons as on the 2K clone, 2026-12-22.
        self.game_most = 2000
        self.buttons = ["MIN", "-100", "+100", "MAX"]
        self.presses = 0  # on the count row
        self.switch = False
        self.slider = True
        self.crafted = []  # (id, level, count) per 强化 press
        self.miss = 0  # pieces that do not reach the target, per press
        self.die = ""  # "before" / "after" the game took the press
        self.drop_press = False
        self.stock_text = True
        self.powder_text = True
        self.info, self.logs, self.redo, self.opened = {}, [], [], []
        self.progress = plan.Progress()
        self.ticks = 0

    # the tool's side
    def info_set(self, key, value):
        self.info[key] = value

    def log_info(self, message, *a, **k):
        self.logs.append(("info", message))

    def log_warning(self, message, *a, **k):
        self.logs.append(("warning", message))

    def no_redo(self, why):
        self.redo.append(why)

    def sleep(self, seconds):
        self.ticks += 1

    def look_again(self, look, *a, **k):
        return look()

    # the game's side
    def _open_equipment_bag(self, *, grid_view=True):
        self.screen = "bag"
        self.bag_opened += 1
        return True

    def _open_craft_page(self):
        self.screen = "list"
        return True

    def _craft_back_to_bag(self):
        self.screen = "bag"
        return True

    def _leave_to_home(self, label, title_keywords):
        self.screen = "home"
        return True

    def scroll_client(self, *a, **k):
        pass

    def capture_frame(self):
        frame = np.zeros((27, 48, 3), np.uint8)
        if self.screen != "dialog":  # the dialog stands still
            self.ticks += 1
            frame[:] = self.ticks % 250
        return frame

    def _title_text(self):
        return "装备制作" if self.screen in ("list", "recipe") else "装备"

    def _wait_dialog(self):
        return self.screen == "dialog"

    def _auto_dismantle_on(self):
        return self.switch

    def _enable_auto_dismantle(self, *a):
        self.switch = True
        return True

    def _target_value(self):
        return self.game_level

    def _set_target_level(self, target, label):
        self.game_level = target
        return True

    def _lone_read(self, frame, roi, name):
        assert roi == task_file.COUNT_DIGIT_ROI
        return f"{self.game_count:,}"

    def _roi_boxes(self, frame, roi, name, enlarge=1.0):
        if roi == COUNT_ROW_ROI:
            return [box("装备制作数量", 664, 575), box(f"{self.game_count:,}", 607, 610)]
        assert roi in (RESULT_ROI, task_file.RESULT_TEXT_ROI, ENHANCE_DIALOG_ROI)
        if self.screen == "dialog":
            return [box("强化设置 单个目标强化值", 960, 300)]
        return [box(self.result, 960, 400)] if self.screen == "result" else []

    def _reference_boxes(self, frame, roi, name):
        if roi == SECTION_HEADER_ROI:
            return [box("N", 736, 778)] if self.screen == "list" else []
        if roi == RECIPE_BUTTONS_ROI:
            return [box("强化设置", 1500, 1000)] if self.screen == "recipe" else []
        if roi == RECIPE_TITLE_ROI:
            return [box("N", 246, 103), box(plan.BY_ID[self.recipe].name, 306, 104)]
        if roi == task_file.STOCK_ROI:
            if not self.stock_text:
                return []
            pairs = zip(self.stock[self.recipe][:2], plan.BY_ID[self.recipe].needs)
            return [box(f"{have}/{need}", 300 + 100 * i, 700) for i, (have, need) in enumerate(pairs)]
        if roi == task_file.MEDICINE_ROI:
            return [box(f"{self.stock[self.recipe][2]:,}", 1740, 58)]
        if roi == task_file.COUNT_BUTTONS_ROI:
            return [box(text, 864 + 130 * i, 632) for i, text in enumerate(self.buttons)]
        if roi == ENHANCE_START_ROI:
            return [box("强化", 1045, 828)]
        if roi == RESULT_CONFIRM_ROI:
            return [box("确认", 958, 799)]
        raise AssertionError(roi)

    def _click_reference(self, x, y, after_sleep=0):
        if self.screen == "list":
            place = round((x - 780) / 126) + 8 * round((y - 863) / 126)
            self.recipe, self.screen = self.ORDER[place], "recipe"
            self.opened.append(self.recipe)
        elif self.screen == "recipe":
            if (x, y) == BACK_BUTTON_POINT:
                self.screen = "list"
            else:
                self.screen, self.game_count, self.switch = "dialog", 1, False
        elif self.screen == "dialog" and (x, y) == AUTO_DISMANTLE_SWITCH_POINT:
            self.switch = not self.switch
        elif self.screen == "dialog" and y < 400:
            self.assert_on_track(x, y)
            self.game_level = 1 + round((x - 860) / 50)
        elif self.screen == "dialog":
            most = min(have // need for have, need in zip(self.stock[self.recipe], plan.BY_ID[self.recipe].needs))
            self.presses += y < 700
            if y == 632:
                text, now = self.buttons[round((x - 864) / 130)], self.game_count
                wish = {"MIN": 1, "MAX": self.game_most}.get(text) or (now + int(text) if text[0] in "+-" else int(text))
                self.game_count = max(1, min(wish, self.game_most, most))
            elif y == 587:  # the slider jumps there
                if self.slider:
                    self.game_count = max(1, min(5 * (x - 860) + 1, self.game_most, most))
            elif (x, y) == COUNT_STEP_POINTS["plus"]:
                self.game_count = min(max(1, most), self.game_most, self.game_count + 1)
            elif (x, y) == COUNT_STEP_POINTS["minus"]:
                self.game_count = max(1, self.game_count - 1)
            elif (x, y) == ENHANCE_CANCEL_POINT:
                self.screen = "recipe"
            else:
                self._enhance_pressed(most)
        elif self.screen == "result":
            self.screen = "recipe"

    @staticmethod
    def assert_on_track(x, y):
        assert y == 345 and 845 <= x <= 1275, (x, y)

    def _enhance_pressed(self, most):
        if self.die == "before":
            raise ToolGone
        if self.drop_press or most < 1:
            return
        count, gear = self.game_count, plan.BY_ID[self.recipe]
        self.crafted.append((gear.id, self.game_level, count))
        self.stock[gear.id] = [have - need * count for have, need in zip(self.stock[gear.id], gear.needs)]
        if self.die == "after":
            raise ToolGone
        good = count - self.miss
        powder = f"精炼粉末×{plan.POWDER[self.game_level] * good}" if self.powder_text else ""
        self.result = (
            f"强化结果 尝试强化制作的{count}个装备中的{count}个 已分解在制作的{count}个装备中，"
            f"已达到目标强化值的{good}个装备。 {powder} 分解结果"
        )
        self.screen = "result"

    def warnings(self):
        return [text for level, text in self.logs if level == "warning"]


class PixelGame(FakeGame):
    """The same game with its pictures: pills, rows and titles are drawn, a
    page takes a few frames to fade in, and every read is counted."""

    FADE = 3

    def __init__(self, choice):
        super().__init__(choice)
        self.drawn, self.fade = self.screen, 0
        self.reads = []  # what was read since the last 强化
        self.reads_by_round = []
        self.early = []  # presses made while a page faded

    def capture_frame(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[:] = (20, 11, 1)
        if self.drawn != self.screen:
            self.drawn, self.fade = self.screen, self.FADE
        if self.fade:
            self.fade -= 1
            self.ticks += 1
            frame[:40, :40] = self.ticks % 250
            return frame

        def pill(x, y, w, h):
            frame[y : y + h, x : x + w] = screen.CREAM_BGR

        def text(words, x, y):
            cv2.putText(frame, words, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (230, 230, 230), 2)

        if self.screen == "recipe":
            pill(1010, 983, 240, 56)
            pill(1267, 983, 362, 56)
            text(self.recipe, 240, 115)
        elif self.screen == "dialog":
            pill(790, 806, 160, 46)
            pill(960, 806, 170, 46)
            text(str(self.game_level), 595, 370)
            text(f"{self.game_count:,}", 595, 612)
            text(f"{135 * self.game_count:,}", 620, 645)
        elif self.screen == "result":
            pill(820, 778, 280, 46)
            text("RESULT", 890, 300)
            frame[-1, -1] = 255
        return frame

    def _click_reference(self, x, y, after_sleep=0):
        if self.fade or self.drawn != self.screen:
            self.early.append((self.screen, x, y))
        super()._click_reference(x, y, after_sleep)

    def _enhance_pressed(self, most):
        self.reads_by_round.append(self.reads)
        self.reads = []
        super()._enhance_pressed(most)

    def _roi_boxes(self, frame, roi, name, enlarge=1.0):
        self.reads.append(name)
        if (frame[-1, -1] == 255).all():  # read off the picture, also after its window closed
            return [box(self.result, 960, 400)]
        return super()._roi_boxes(frame, roi, name, enlarge)

    def _reference_boxes(self, frame, roi, name):
        self.reads.append(name)
        return super()._reference_boxes(frame, roi, name)

    def _lone_read(self, frame, roi, name):
        self.reads.append(name)
        return super()._lone_read(frame, roi, name)

    def _wait_dialog(self):
        self.reads.append("强化设置")
        return super()._wait_dialog()


def on(level, count):
    return {"on": True, "level": level, "count": count}


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "powder_progress.json"
        patch = mock.patch.object(plan, "progress_path", lambda: path)
        patch.start()
        self.addCleanup(patch.stop)
        # The waits run on the fake game's looks, not on the wall clock.
        self.now, self.step = 0.0, 0.5

        def clock():
            self.now += self.step
            return self.now

        for name in ("src.tasks.PowderTask.monotonic", "src.tasks.enhance_dialog.monotonic"):
            patch = mock.patch(name, clock)
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_recipe_already_open_is_begun_right_there(self):
        # Leo 2026-12-28 「假設我已經進這個頁面了」
        self.step = 0.03
        for page, shown, opened, homes in (
            ("recipe", "sword", [], 0),
            ("recipe", "staff", ["sword"], 0),
            ("dialog", "sword", ["sword"], 1),  # a window over it: from home
            ("home", None, ["sword"], 1),
        ):
            with self.subTest(page=page, shown=shown):
                plan.save_progress(plan.Progress())
                game = PixelGame({"sword": on(5, 2000)})
                game.screen = game.drawn = page
                game.recipe, went = shown, []

                def go_home(task):
                    went.append(1)
                    task.screen = "home"

                with mock.patch.object(task_file.DailyRefineTask, "_go_home_before_run", go_home):
                    game._go_home_before_run()
                self.assertTrue(game.run_claim())
                self.assertEqual([("sword", 5, 2000)], game.crafted)
                self.assertEqual((opened, homes, homes), (game.opened, game.bag_opened, len(went)))

    def test_sliders_are_pressed_where_the_number_is(self):
        # 2K 2026-12-28: 点击随机偏移 put 150 at 171, 21 times − took 11 s.
        game = PixelGame({"sword": on(7, 150)})
        self.step = 0.03
        press, exact = game._click_reference, {}

        def click(x, y, after_sleep=0):
            exact.setdefault(y, set()).add(bool(getattr(game, click_jitter.EXACT_ATTR, False)))
            press(x, y, after_sleep)

        game._click_reference = click
        self.assertTrue(game.run_claim())
        self.assertEqual({True}, exact.pop(345) | exact.pop(587))
        self.assertEqual({False}, set.union(*exact.values()))

    def test_several_recipes_each_with_its_level_and_count(self):
        game = FakeGame({"sword": on(5, 4025), "ring": on(9, 3)})
        self.assertTrue(game.run_claim())
        self.assertEqual([("sword", 5, 2000), ("sword", 5, 2000), ("sword", 5, 25), ("ring", 9, 3)], game.crafted)
        saved = plan.load_progress()
        self.assertEqual({"made": 4025, "dismantled": 4025, "powder": 32200}, saved.row("sword"))
        self.assertEqual({"made": 3, "dismantled": 3, "powder": 36}, saved.row("ring"))
        self.assertIsNone(saved.pending)
        self.assertEqual("home", game.screen)

    def test_tens_of_thousands_take_the_games_most_each_time(self):
        # Leo 2026-12-22 「真的要搓粉都是用個幾萬件的」
        game = FakeGame({"sword": on(5, 30050)})
        self.assertTrue(game.run_claim())
        self.assertEqual([("sword", 5, 2000)] * 15 + [("sword", 5, 50)], game.crafted)
        self.assertLess(game.presses, 70)
        self.assertEqual(30050, plan.load_progress().made("sword"))

    def test_the_same_round_again_reads_only_what_came_out(self):
        # Leo 2026-12-28: 2,000 pieces within 5 s; reading took a third of a round.
        self.step = 0.03
        game = PixelGame({"sword": on(7, 12000)})
        self.assertTrue(game.run_claim())
        self.assertEqual([("sword", 7, 2000)] * 6, game.crafted)
        self.assertEqual({"made": 12000, "dismantled": 12000, "powder": 120000}, plan.load_progress().row("sword"))
        for reads in game.reads_by_round[2:]:
            self.assertEqual(["强化结果"], reads)
        self.assertEqual([], game.early)

    def test_the_last_smaller_round_and_the_next_recipe_are_set_anew(self):
        self.step = 0.03
        game = PixelGame({"sword": on(5, 6150), "ring": on(9, 4000)})
        self.assertTrue(game.run_claim())
        self.assertEqual(
            [("sword", 5, 2000)] * 3 + [("sword", 5, 150)] + [("ring", 9, 2000)] * 2, game.crafted
        )

    def test_a_dropped_press_on_most_is_never_taken_for_the_same_settings(self):
        self.step = 0.03
        game = PixelGame({"sword": on(5, 8000)})
        press, dropped = game._click_reference, []

        def flaky(x, y, after_sleep=0):
            if len(game.crafted) == 2 and y == 632 and not dropped:
                dropped.append((x, y))
                return
            press(x, y, after_sleep)

        game._click_reference = flaky
        self.assertTrue(game.run_claim())
        self.assertEqual(1, len(dropped))
        self.assertEqual([("sword", 5, 2000)] * 4, game.crafted)

    def test_materials_that_end_in_the_middle_are_seen_in_time(self):
        self.step = 0.03
        game = PixelGame({"sword": on(5, 20000)})
        game.stock["sword"] = [3 * 9100, 10**6, 10**6]
        self.assertFalse(game.run_claim())
        self.assertEqual(9100, plan.load_progress().made("sword"))
        self.assertIn("还差 10900 件", game.info[player_fix.INFO_KEY])

    def test_a_hundred_is_one_step_past_and_back(self):
        # 2K 2026-12-22: 99 presses on + took 87 s.
        game = FakeGame({"sword": on(5, 100)})
        self.assertTrue(game.run_claim())
        self.assertEqual([("sword", 5, 100)], game.crafted)
        self.assertLess(game.presses, 8)

    def test_any_count_takes_a_few_presses(self):
        # 2K 2026-12-28: 237 took 18 s with + 36 times.
        for count in (2, 50, 150, 237, 1003, 1999):
            with self.subTest(count=count):
                plan.save_progress(plan.Progress())
                game = FakeGame({"sword": on(5, count)})
                self.assertTrue(game.run_claim())
                self.assertEqual([("sword", 5, count)], game.crafted)
                self.assertLess(game.presses, 7)

    def test_without_a_most_button_the_limit_is_looked_for_once(self):
        game = FakeGame({"sword": on(5, 3000)})
        game.game_most, game.buttons = 100, ["-10", "+10"]
        self.assertTrue(game.run_claim())
        self.assertEqual([100] * 30, [count for _id, _level, count in game.crafted])
        self.assertLess(game.presses, 30 * 20 + 200)

    def test_the_count_is_reached_whatever_buttons_the_row_has(self):
        for buttons in ([], ["+10", "+100"], ["1", "10", "50", "100"], ["MIN", "MAX"], ["MIN", "-100", "+100", "MAX"]):
            for most, slider in ((10, True), (100, False), (2000, False), (2000, True)):
                with self.subTest(buttons=buttons, most=most, slider=slider):
                    plan.save_progress(plan.Progress())
                    game = FakeGame({"sword": on(5, 237)})
                    game.buttons, game.game_most, game.slider = buttons, most, slider
                    self.assertTrue(game.run_claim())
                    self.assertEqual(237, sum(count for _id, _level, count in game.crafted))
                    self.assertEqual(min(most, 237), game.crafted[0][2])

    def test_a_number_that_reads_two_ways_crafts_nothing(self):
        game = FakeGame({"sword": on(5, 500)})
        game._lone_read = lambda *a: str(game.game_count)[:2]
        self.assertFalse(game.run_claim())
        self.assertEqual([], game.crafted)

    def test_other_cell_order_is_found_by_name_and_remembered(self):
        game = FakeGame({"ring": on(5, 1)})
        game.ORDER = list(reversed(FakeGame.ORDER))
        self.assertTrue(game.run_claim())
        self.assertEqual([("ring", 5, 1)], game.crafted)
        again = FakeGame({"ring": on(5, 2)})
        again.ORDER = game.ORDER
        self.assertTrue(again.run_claim())
        self.assertEqual(["ring"], again.opened)

    def test_recipe_not_in_the_list_crafts_nothing(self):
        game = FakeGame({"ring": on(5, 1)})
        game.ORDER = ["sword"] * 10
        self.assertFalse(game.run_claim())
        self.assertEqual([], game.crafted)
        self.assertIn("佣兵戒指：在制作列表里没找到", game.info["状态"])

    def test_stopped_before_the_game_took_it_goes_on_and_makes_all(self):
        choice = {"sword": on(5, 20)}
        first = FakeGame(choice)
        first.game_most = 10
        first.die = "before"
        with self.assertRaises(ToolGone):
            first.run_claim()
        self.assertEqual(10, plan.load_progress().pending["count"])
        second = FakeGame(choice)
        self.assertTrue(second.run_claim())
        self.assertEqual(20, sum(count for _id, _level, count in second.crafted))

    def test_stopped_after_the_game_took_it_never_makes_it_twice(self):
        for stock_text in (True, False):  # materials read, or not readable
            with self.subTest(stock_text=stock_text):
                plan.save_progress(plan.Progress())
                choice = {"sword": on(5, 20)}
                first = FakeGame(choice)
                first.game_most = 10
                first.die, first.stock_text = "after", stock_text
                with self.assertRaises(ToolGone):
                    first.run_claim()
                second = FakeGame(choice)
                second.stock, second.stock_text = first.stock, stock_text
                self.assertTrue(second.run_claim())
                self.assertEqual([("sword", 5, 10)], second.crafted)
                self.assertEqual(20, plan.load_progress().made("sword"))

    def test_cut_off_batch_of_a_recipe_no_longer_chosen(self):
        first = FakeGame({"sword": on(5, 10)})
        first.die = "after"
        with self.assertRaises(ToolGone):
            first.run_claim()
        self.assertTrue(FakeGame({"ring": on(5, 1)}).run_claim())
        saved = plan.load_progress()
        self.assertEqual((10, 1, None), (saved.made("sword"), saved.made("ring"), saved.pending))

    def test_a_finished_round_makes_nothing_and_a_raised_count_only_adds(self):
        self.assertTrue(FakeGame({"sword": on(5, 5)}).run_claim())
        more = FakeGame({"sword": on(5, 8)})
        self.assertTrue(more.run_claim())
        self.assertEqual([("sword", 5, 3)], more.crafted)
        again = FakeGame({"sword": on(5, 8)})
        self.assertTrue(again.run_claim())
        self.assertEqual([], again.crafted)

    def test_short_of_materials_makes_what_it_can_and_says_so(self):
        for stock_text in (True, False):
            with self.subTest(stock_text=stock_text):
                plan.save_progress(plan.Progress())
                game = FakeGame({"sword": on(5, 20), "ring": on(5, 2)})
                game.stock["sword"], game.stock_text = [40, 900, 900], stock_text  # enough for 13
                self.assertFalse(game.run_claim())
                self.assertEqual(13, plan.load_progress().made("sword"))
                self.assertEqual(2, plan.load_progress().made("ring"))  # the others are still made
                if stock_text:
                    self.assertIn("还差 7 件", game.info[player_fix.INFO_KEY])
                    self.assertTrue(game.redo)

    def test_pieces_below_the_target_are_counted_as_staying_in_the_bag(self):
        game = FakeGame({"sword": on(9, 10)})
        game.miss = 2
        self.assertTrue(game.run_claim())
        self.assertEqual({"made": 10, "dismantled": 8, "powder": 96}, plan.load_progress().row("sword"))
        self.assertTrue(any("2 件没强化到 +9" in text for text in game.warnings()))

    def test_the_result_of_the_real_run_is_read(self):
        # 2K clone 2026-12-22, 繁中 client: 1,900 swords in one press.
        text = (
            "强化结果制作的1900个装备中，尝试强化1900个。制作的1900个装备中，"
            "已分解达到目标强化值的1900件装备。分解结果15,200总消耗费用256.5K"
        )
        self.assertEqual((1900, 1900), task_file.parse_craft_result(text))
        self.assertEqual(15200, plan.powder_read(text))
        missed = text.replace("强化值的1900件", "强化值的1897件")
        self.assertEqual((1900, 1897), task_file.parse_craft_result(missed))
        self.assertIsNone(plan.powder_read("分解结果总消耗费用256.5K"))

    def test_a_powder_number_that_cannot_be_is_worked_out(self):
        game = FakeGame({"sword": on(5, 10)})
        for shown, taken in (("80", 80), ("8", 80), ("8000", 80), ("120", 120)):
            game.progress = plan.Progress()
            text = f"制作的10个装备中，尝试强化10个。制作的10个装备中，已分解达到目标强化值的10件装备。分解结果{shown}"
            game._count_result(plan.orders({"sword": on(5, 10)})[0], 10, text)
            self.assertEqual(taken, game.progress.row("sword")["powder"], shown)

    def test_unread_powder_is_worked_out_from_the_level(self):
        game = FakeGame({"sword": on(5, 10)})
        game.powder_text = False
        self.assertTrue(game.run_claim())
        self.assertEqual(80, plan.load_progress().row("sword")["powder"])

    def test_a_dropped_press_is_not_made_again_and_not_counted(self):
        game = FakeGame({"sword": on(5, 10)})
        game.drop_press = True
        self.assertFalse(game.run_claim())
        self.assertEqual([], game.crafted)
        saved = plan.load_progress()
        self.assertEqual((0, None), (saved.made("sword"), saved.pending))

    def test_nothing_chosen_says_what_to_do(self):
        game = FakeGame({})
        self.assertFalse(game.run_claim())
        self.assertIn("还没选要做的装备", game.info["状态"])


if __name__ == "__main__":
    unittest.main()
