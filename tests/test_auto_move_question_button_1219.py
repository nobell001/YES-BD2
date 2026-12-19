"""YES-BD2 #153 (player v0.5.59, 繁中 1920x1080 clone, 2026-12-19; same
lines in the player's v0.5.55 logs of 12-17 and 12-18, ~90 a day).

Every map walk of 每周跑图 failed: after an area-map exit or circle the game
asks 「自動移動／確定要自動移動到選定的目的地嗎？／不再觀看／取消／確認」.  The
tool took the first OCR box starting with 确认/确定/生成 for the button, which
was the question (「确定要…」 once simplified), pressed its centre (957, 503)
twice, saw the dialog stay and gave up: 「按了2次都没看到结果」, then
「箱庭大地图选择传送阵后未确认目的地按钮」 for 第6章-第19章 and the cards.
The 确认 button sits at (1081, 654)."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from src.tasks.map_trade.navigator import Navigator
from src.utils import game_text

FIXTURE = (
    Path(__file__).parent
    / "fixtures/map_trade/map_pages/auto_move_dialog_tw_player_fhd_1219.jpg"
)

# The player's dialog as the tool reads it (繁→简 already done by fix_boxes).
PLAYER_BOXES = (
    ("自动移动", 896, 413, 128, 40),
    ("确定要自动移动到选定的目的地吗？", 782, 490, 350, 26),
    ("不再观看", 894, 550, 92, 28),
    ("取消", 812, 639, 50, 30),
    ("确认", 1056, 639, 50, 30),
)


def _navigator(boxes):
    vision = SimpleNamespace(
        ocr_boxes=lambda *_a, **_k: [
            SimpleNamespace(name=name, x=x, y=y, width=w, height=h)
            for name, x, y, w, h in boxes
        ],
        simplify=lambda text: text,
    )
    return Navigator(SimpleNamespace(), vision)


class QuestionIsNoButtonTest(unittest.TestCase):
    def test_the_player_dialog_presses_confirm_not_the_question(self):
        label, centre = _navigator(PLAYER_BOXES)._sandbox_navigation_destination_button("frame")

        self.assertEqual("确认", label)
        self.assertEqual((1081, 654), centre)

    def test_a_question_alone_is_no_button(self):
        for question in (
            "确定要自动移动到选定的目的地吗？",
            "确定要自动移动到选定的目的地吗",  # its ？ not read
            "确定要自动移动",  # cut short
            "确认要前往吗",
        ):
            with self.subTest(question=question):
                self.assertIsNone(
                    _navigator([(question, 782, 490, 350, 26)])._sandbox_navigation_destination_button(
                        "frame"
                    )
                )

    def test_button_words_still_press(self):
        for word in ("确认", "确定", "生成"):
            with self.subTest(word=word):
                found = _navigator(
                    [("确定要自动移动到选定的目的地吗？", 782, 490, 350, 26), (word, 1056, 639, 50, 30)]
                )._sandbox_navigation_destination_button("frame")
                self.assertEqual(word, found[0])

    def test_the_simplified_dialog_is_unchanged(self):
        found = _navigator(
            [
                ("自动移动", 896, 413, 128, 40),
                ("是否自动移动前往所选目的地？", 782, 490, 350, 26),
                ("不再显示", 894, 550, 92, 28),
                ("取消", 812, 639, 50, 30),
                ("确认", 1056, 639, 50, 30),
            ]
        )._sandbox_navigation_destination_button("frame")
        self.assertEqual(("确认", (1081, 654)), found)


try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr  # noqa: F401
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerFrameTest(unittest.TestCase):
    """The player's own frame, read by the real OCR as the 繁中 client is.

    Not in pages.json: test_page_lookalikes reads pictures without the
    app's 繁→简 step, so a 繁中 dialog there is not the dialog the app sees."""

    def test_the_real_frame_presses_confirm(self):
        import cv2

        from tests.test_page_lookalikes import navigator_with_real_ocr

        navigator = navigator_with_real_ocr()
        read = navigator.task.ocr

        def ocr(**kwargs):
            boxes = read(**kwargs)
            for box in boxes:
                box.name = game_text.to_tool_text(box.name, True)
            return boxes

        navigator.task.ocr = ocr
        frame = cv2.imread(str(FIXTURE))
        self.assertTrue(navigator._auto_move_question_shown(navigator._walk_text(frame)))
        label, (x, y) = navigator._sandbox_navigation_destination_button(frame)
        self.assertEqual("确认", label)
        # The 确认 button, not the question line at y ~503.
        self.assertTrue(1040 <= x <= 1120 and 630 <= y <= 680, (x, y))


if __name__ == "__main__":
    unittest.main()
