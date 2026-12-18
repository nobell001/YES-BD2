"""「是否前往大厅？」 on the way home: its 确认 leaves the page.

Live 4K 桌面分身 2026-12-19 (简中): back or Esc on the 特别无限抽抽乐 result
page asks 「是否前往大厅？」 (the 抽抽乐 大厅, not 主页).  The way home pressed
取消, which stays on the result page, then back again: four rounds, failed
after 38 s.  With 确认: back → 确认 → back → 主页 in 9.2 s.  The 繁中
client's dialog reads the same after the tool's 繁→简 step (not seen yet).
"""

import unittest
from types import SimpleNamespace

import numpy as np

from src.tasks import recovery
from src.utils import known_popups
from src.utils.game_text import to_tool_text


def _box(name, x=100, y=100):
    return SimpleNamespace(name=name, x=x, y=y, width=40, height=20)


def _dialog(question="是否前往大厅?", line="即使离开本界面，也可以购买当前的抽抽乐结果。"):
    # The live dialog's words (4K 桌面分身 2026-12-19).
    return [
        _box("前往大厅", x=880, y=360),
        _box(question, x=820, y=420),
        _box(line, x=760, y=500),
        _box("取消", x=860, y=664),
        _box("确认", x=1030, y=664),
    ]


class LobbyDialogTest(unittest.TestCase):
    def test_way_home_confirms_instead_of_cancelling(self):
        boxes = _dialog()
        press = known_popups.pick(boxes, allow_cancel=True)
        self.assertEqual(press.label, known_popups.LOBBY_LABEL)
        self.assertIs(press.box, boxes[4])

    def test_traditional_client_reads_the_same(self):
        boxes = _dialog("是否前往大廳?", "即使離開本介面，也可以購買當前的抽抽樂結果。")
        for box in boxes:
            box.name = to_tool_text(box.name, True)
        press = known_popups.pick(boxes, allow_cancel=True)
        self.assertEqual(press.label, known_popups.LOBBY_LABEL)
        self.assertEqual(press.box.name, "确认")

    def test_mid_task_never_confirms(self):
        # Only the way home may leave the page; a task's own popup closer
        # (no 取消 allowed) leaves the dialog alone.
        self.assertIsNone(known_popups.pick(_dialog()))

    def test_a_spend_word_blocks_it(self):
        boxes = _dialog(line="消耗 300 钻石")
        self.assertIsNone(known_popups.lobby_confirm(boxes))
        press = known_popups.pick(boxes, allow_cancel=True)
        self.assertEqual(press.label, "取消")

    def test_needs_both_buttons(self):
        self.assertIsNone(known_popups.lobby_confirm(_dialog()[:3] + [_box("确认")]))
        self.assertIsNone(known_popups.lobby_confirm(_dialog()[:4]))

    def test_other_dialogs_unchanged(self):
        press = known_popups.pick(
            [_box("是否使用"), _box("取消"), _box("确认")], allow_cancel=True
        )
        self.assertEqual(press.label, "取消")
        quit_boxes = [_box("是否退出游戏？"), _box("取消"), _box("确认")]
        self.assertEqual(known_popups.pick(quit_boxes, allow_cancel=True).label, "取消")

    def test_recovery_presses_confirm_and_goes_on(self):
        clicks, lines = [], []
        task = SimpleNamespace(
            capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
            log_info=lambda text, *a, **k: lines.append(text),
            log_warning=lambda text, *a, **k: lines.append(text),
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            _ocr_box_center=lambda box: (box.x + 20, box.y + 10),
        )
        vision = SimpleNamespace(ocr_boxes=lambda frame, name: _dialog())
        self.assertEqual("dismissed", recovery._handle_dialog(task, vision))
        self.assertEqual(clicks, [((1030 + 20) / 1920, (664 + 10) / 1080)])
        self.assertTrue(any("前往大厅" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
