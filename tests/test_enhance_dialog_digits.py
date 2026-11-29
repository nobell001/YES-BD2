"""强化设置 numbers read twice: the row with its label, and the digit alone.

Player 2026-11-29 (v0.4.21, 一键日常 强化分解烂装): the bag's dialog showed
+7 and 强化后分解 on, then the tool pressed 取消 with 「读不到目标强化等级」
and crafted an N item instead.  The row read at 1080p misses the thin "7"
(live 2026-09-26, and in the 2026-11-29 offline check it came back empty,
"1" or "人" in three fonts while every other digit read); the N item's +5
never reads a 7, which is why it went through.
"""

import unittest
from types import SimpleNamespace

import numpy as np

from src.tasks.enhance_dialog import (
    COUNT_DIGIT_ROI,
    TARGET_DIGIT_ROI,
    TARGET_ROW_LABEL,
    EnhanceDialogMixin,
    dialog_row_value,
    lone_number,
)
from src.utils.pvp_dialog import adjust_step


def ocr(text, cx, cy, width=30, height=30):
    return SimpleNamespace(
        name=text, x=cx - width / 2, y=cy - height / 2, width=width, height=height
    )


class RowValueTest(unittest.TestCase):
    def test_a_seven_the_row_read_missed_is_read_from_the_digit(self):
        self.assertEqual(7, dialog_row_value(True, None, 7))

    def test_the_digit_read_wins_over_a_row_misread(self):
        # "7" read as "1" together with the label.
        self.assertEqual(7, dialog_row_value(True, 1, 7))

    def test_no_label_no_value(self):
        self.assertIsNone(dialog_row_value(False, None, 7))

    def test_the_row_number_when_the_digit_read_finds_nothing(self):
        self.assertEqual(5, dialog_row_value(True, 5, None))
        self.assertIsNone(dialog_row_value(True, None, None))

    def test_the_traditional_label_proves_the_row_too(self):
        # 繁中 client: 各目標強化值, read through the word table.
        from src.tasks.enhance_dialog import row_label_seen
        from src.utils import game_text

        label = game_text.to_tool_text("各目標強化值", True)
        self.assertTrue(row_label_seen([ocr(label, 669, 338)], TARGET_ROW_LABEL))
        self.assertFalse(row_label_seen([ocr("各目標強化值", 669, 338)][:0], TARGET_ROW_LABEL))

    def test_lone_number_maps_letters_and_refuses_words(self):
        self.assertEqual(4, lone_number("A"))
        self.assertEqual(7, lone_number("7"))
        self.assertEqual(10, lone_number("1O"))
        self.assertIsNone(lone_number("人"))
        self.assertIsNone(lone_number("强化"))
        self.assertIsNone(lone_number(""))


class FakeDialog(EnhanceDialogMixin):
    """The bag's 强化设置 dialog: the row read never sees a 7 (as live), the
    digit read alone does.  − / + and the presets move the shown level."""

    def __init__(self, level=1, digit_reads=True, label_reads=True):
        self.level = level
        self.digit_reads = digit_reads
        self.label_reads = label_reads
        self.config = {}
        self.logs = []
        self.lone_rois = []

    def capture_frame(self):
        return np.zeros((1080, 1920, 3), np.uint8)

    def _roi_boxes(self, frame, roi, name):
        boxes = [ocr(TARGET_ROW_LABEL, 669, 338)] if self.label_reads else []
        if self.level != 7:
            boxes.append(ocr(str(self.level), 607, 369))
        return boxes

    @staticmethod
    def _boxes_text(boxes):
        return " ".join(box.name for box in boxes)

    def _lone_read(self, frame, roi, name):
        self.lone_rois.append(roi)
        return str(self.level) if self.digit_reads else ""

    def _click_reference(self, x, y, after_sleep=0.0):
        presets = {(993, 390): 3, (1124, 390): 6, (864, 390): 1}
        if (x, y) in presets:
            self.level = presets[(x, y)]
        elif (x, y) == (1301, 344):
            self.level += 1
        elif (x, y) == (817, 344):
            self.level -= 1

    def info_set(self, *args):
        pass

    def sleep(self, *args):
        pass

    def log_info(self, message, **kwargs):
        self.logs.append(message)


class TargetLevelTest(unittest.TestCase):
    def test_plus_seven_is_set_and_confirmed(self):
        dialog = FakeDialog()
        self.assertTrue(dialog._set_target_level(7, "烂装"))
        self.assertEqual(7, dialog.level)
        self.assertIn(TARGET_DIGIT_ROI, dialog.lone_rois)

    def test_every_level_one_to_nine(self):
        for target in range(1, 10):
            with self.subTest(target=target):
                dialog = FakeDialog()
                self.assertTrue(dialog._set_target_level(target, "烂装"))
                self.assertEqual(target, dialog.level)

    def test_without_the_digit_read_seven_is_still_refused_and_logged(self):
        # The old reader: nothing to read → cancel, and the log says what
        # each read saw.
        dialog = FakeDialog(digit_reads=False)
        self.assertFalse(dialog._set_target_level(7, "烂装"))
        self.assertEqual("读不到目标强化等级", dialog._dialog_cancel_reason)
        self.assertIn("单个目标强化值", dialog.logs[-1])
        self.assertIn("数字读到「无」", dialog.logs[-1])

    def test_no_label_is_refused_even_with_a_digit(self):
        dialog = FakeDialog(label_reads=False)
        self.assertFalse(dialog._set_target_level(7, "烂装"))

    def test_steps_from_a_read_seven(self):
        self.assertIsNone(adjust_step(7, 7, 99))


class CountRowTest(unittest.TestCase):
    def test_the_craft_count_row_also_reads_its_digit_alone(self):
        dialog = FakeDialog(level=7)
        dialog._roi_boxes = lambda frame, roi, name: [ocr("装备制作数量", 664, 575)]
        self.assertEqual(7, dialog._row_value((590, 560, 230, 75), "装备制作数量", "装备制作数量", COUNT_DIGIT_ROI))
        self.assertEqual([COUNT_DIGIT_ROI], dialog.lone_rois)


class JunkCancelReasonTest(unittest.TestCase):
    """A batch cancelled in 强化设置 says why, not 「一键强化没选成」."""

    def test_the_dialog_reason_reaches_the_note(self):
        from unittest import mock

        from src.tasks.JunkGearTask import JunkGearTask

        task = object.__new__(JunkGearTask)
        task._junk_left = ""
        task._classify_cells = lambda *a, **k: [(0, 0), (0, 1)]

        def cancelled(cells, frame):
            task._dialog_cancel_reason = "读不到目标强化等级"
            return None

        task._enhance_and_dismantle = cancelled
        self.assertEqual((True, "", False), task._dismantle_judged([(0, 0), (0, 1)], {}, None, "R", False))
        self.assertEqual("认出 2 件烂装，读不到目标强化等级，没拆", task._junk_left)

        logs = []
        task.info_set = lambda *a: None
        task.log_info = lambda message, **k: logs.append(message)
        task._open_craft_page = mock.Mock(return_value=False)
        task._craft_back_to_bag = lambda: True
        task._dismantle_crafted_n()
        self.assertIn("读不到目标强化等级", logs[0])


if __name__ == "__main__":
    unittest.main()
