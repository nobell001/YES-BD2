"""活动每日战斗 on the 繁中 client: the chain's VICTORY (player summary v0.5.7,
2026-12-05, 繁中 tool and game, 1920x1080 fullscreen, 125%, no clone).

普通战斗15 auto battle ×5 stopped with 「打完后停在认不出的画面，等了 8 秒、点空白
处也没离开」; the way home then pressed the top-left back, H and Esc for two
minutes on the same VICTORY screen (返回 / 重新挑戰 bottom right) and the run
stopped.

Two gaps, both in shared code:
- The chain's line on the 繁中 client counts 「目前於5次之中進行3次」 (total
  first, as 镜中之战's 「目前於1次之中進行1次」); PROGRESS_PATTERN only knew
  「第3次／共5次」, so no battle counted as seen and the pan / MVP / VICTORY
  after a battle fell back to 8 s + one tap + 8 s (the 2026-11-05 chain gap,
  fixed then for 简中 only).  Now a battle counts as seen by its line in
  either wording, its stop button or the game's auto line.
- No shared check knew a won stage battle's result: 「返回」 beside 「重新挑战」
  with VICTORY / MISSION COMPLETE / REWARD.  known_popups.pick (recovery and
  every popup look) now presses that 「返回」, never 「重新挑战」, never on DEFEAT.

The player's frame is cut from the summary picture (1488x838, scaled to
1920x1080) and read with the real OCR.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import EventBattleTask as event_module
from src.tasks import recovery
from src.tasks.EventBattleTask import (
    CHALLENGE_MODE,
    DEFEAT_ROI,
    RESULT_BUTTONS_ROI,
    NORMAL_MODE,
    parse_progress,
)
from src.utils import field_battle, game_text, known_popups
from tests.test_event_battle_chain_gap import GAP, RESULT, _Moving
from tests.test_event_battle_defeat import ScreenTask, box

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).resolve().parent / "fixtures"
VICTORY_TW = FIXTURES / "event_battle" / "victory_tw_player_summary_as_1080.jpg"
DEFEAT_CN = FIXTURES / "event_battle" / "defeat_screen_leo_1440_as_1080.jpg"
SHIPPED_TABLE = Path(game_text.__file__).resolve().parents[2] / "assets" / "game_text" / "zh_tw.json"


def _tw(text: str) -> str:
    """繁中 game text the way the live tool hands it to a task."""
    with mock.patch.object(game_text, "TABLE_PATH", SHIPPED_TABLE):
        game_text._table.cache_clear()
        try:
            return game_text.to_tool_text(text, True)
        finally:
            game_text._table.cache_clear()


class ProgressLineTest(unittest.TestCase):
    def test_simplified_line(self):
        self.assertEqual((3, 5), parse_progress("自动战斗进行中：第3次／共5次"))
        self.assertEqual((1, 3), parse_progress("自动战斗进行中：第 1 次 / 共 3 次"))

    def test_traditional_line_through_the_word_table(self):
        line = _tw("自動戰鬥進行中：目前於5次之中進行3次")
        self.assertEqual((3, 5), parse_progress(line), line)

    def test_traditional_line_without_the_table(self):
        # OpenCC alone (no 正在 added).
        self.assertEqual((4, 5), parse_progress("目前于5次之中进行4次"))

    def test_no_line(self):
        self.assertIsNone(parse_progress("VICTORY 返回 重新挑战"))


def _watch(frames, mode=NORMAL_MODE):
    now = [0.0]

    def clock():
        now[0] += 1.0
        return now[0]

    task = ScreenTask([frames[0]]).task
    frames = iter(frames)
    task.capture_frame = lambda: next(frames)
    inner = task._roi_boxes
    task._roi_boxes = lambda frame, roi, name: (
        [box(t) for t in frame.get("full", [])] if roi is None else inner(frame, roi, name)
    )
    task._wait_for_stage_page = lambda mode, timeout=0, quiet=False: False
    task._click_box = lambda target, after_sleep=0: task.clicks.append(target.name)
    task.tap_escape = lambda after_sleep=0: (_ for _ in ()).throw(AssertionError("pressed Esc"))
    task._leave_result_screen = lambda: True
    with mock.patch.object(event_module, "monotonic", side_effect=clock), mock.patch.object(
        event_module, "StillTimer", lambda: _Moving(True), create=True
    ):
        result = task._watch_auto_battle(5, mode)
    task.elapsed = now[0]
    return task, result


class TraditionalChainTest(unittest.TestCase):
    def test_pan_and_mvp_after_the_last_battle_on_the_traditional_client(self):
        # Before the fix: 8 s, one blank tap, 8 s, 「认不出的画面」.
        last = {"progress": [_tw("自動戰鬥進行中：目前於5次之中進行5次")]}
        task, result = _watch([last] + [GAP] * 8 + [RESULT] * 2)
        self.assertGreater(task.elapsed, 16.0)
        self.assertEqual(5, result)
        self.assertEqual("", task._why)
        self.assertEqual([], task.clicks)

    def test_a_battle_seen_only_by_its_stop_button_still_counts(self):
        stop = {"buttons": [_tw("結束自動戰鬥")]}
        task, result = _watch([stop] + [GAP] * 8 + [RESULT] * 2, CHALLENGE_MODE)
        self.assertEqual(5, result)
        self.assertEqual([], task.clicks)

    def test_a_battle_seen_only_by_the_games_auto_line_still_counts(self):
        auto = {"full": [_tw("自動戰鬥中")]}
        task, result = _watch([auto] + [GAP] * 8 + [RESULT] * 2)
        self.assertEqual(5, result)
        self.assertEqual([], task.clicks)


def _boxes(engine, frame, roi=None, traditional=True):
    x0, y0 = (0, 0) if roi is None else roi[:2]
    crop = frame if roi is None else frame[y0 : y0 + roi[3], x0 : x0 + roi[2]]
    out = []
    for points, (text, _score) in engine.ocr(crop)[0] or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        out.append(
            SimpleNamespace(
                name=_tw(text) if traditional else text,
                x=x0 + min(xs),
                y=y0 + min(ys),
                width=max(xs) - min(xs),
                height=max(ys) - min(ys),
            )
        )
    return out


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerVictoryFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
        cls.frame = cv2.imread(str(VICTORY_TW))
        cls.full = _boxes(cls.engine, cls.frame)

    def test_the_result_buttons_read_back_and_retry(self):
        names = [b.name for b in _boxes(self.engine, self.frame, RESULT_BUTTONS_ROI)]
        self.assertIn("返回", names)

    def test_the_way_home_presses_back_never_retry(self):
        press = known_popups.pick(self.full, allow_cancel=True)
        self.assertIsNotNone(press)
        self.assertEqual("返回", press.label)
        self.assertEqual("返回", press.box.name)
        self.assertGreater(press.box.x, 1300)  # bottom right, left of 重新挑战

    def test_recovery_closes_it(self):
        clicks = []
        task = SimpleNamespace(
            capture_frame=lambda: self.frame,
            log_info=lambda *a, **k: None,
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            _ocr_box_center=lambda b: (b.x + b.width / 2, b.y + b.height / 2),
        )
        vision = SimpleNamespace(ocr_boxes=lambda frame, name: self.full)
        self.assertEqual("dismissed", recovery._handle_dialog(task, vision))
        self.assertEqual(1, len(clicks))
        x, y = clicks[0]
        self.assertAlmostEqual(1585 / 1920, x, delta=0.03)
        self.assertGreater(y, 0.88)

    def test_the_raw_traditional_read_works_too(self):
        raw = _boxes(self.engine, self.frame, traditional=False)
        self.assertEqual("返回", field_battle.leave_button(raw).name)

    def test_the_win_screen_is_no_defeat(self):
        task = ScreenTask([{}]).task
        boxes = _boxes(self.engine, self.frame, DEFEAT_ROI)
        task._defeat_boxes = lambda frame=None: boxes
        self.assertFalse(task._defeat_shown(self.frame))
        # Even when OCR reads the whole 重新挑战 at the bottom right.
        whole = boxes + [SimpleNamespace(name="重新挑战", x=1712, y=990, width=90, height=24)]
        task._defeat_boxes = lambda frame=None: whole
        self.assertFalse(task._defeat_shown(self.frame))

    def test_it_is_no_battle_being_fought(self):
        self.assertFalse(field_battle.in_battle(self.full))
        self.assertFalse(field_battle.auto_on(self.full))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class DefeatFrameTest(unittest.TestCase):
    def test_the_defeat_screen_back_is_not_pressed_by_the_shared_check(self):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)
        frame = cv2.imread(str(DEFEAT_CN))
        if frame.shape[1] != 1920:
            frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA)
        boxes = _boxes(engine, frame, traditional=False)
        button = field_battle.leave_button(boxes)
        self.assertTrue(button is None or "返回" not in button.name)
        # The task's own defeat check still sees it.
        task = ScreenTask([{}]).task
        task._defeat_boxes = lambda f=None: _boxes(engine, frame, DEFEAT_ROI, traditional=False)
        self.assertTrue(task._defeat_shown(frame))


class SyntheticWinTest(unittest.TestCase):
    def test_simplified_win_screen(self):
        boxes = [box("VICTORY"), box("MISSION COMPLETE"), box("返回", 1550, 990), box("重新挑战", 1712, 990)]
        self.assertEqual("返回", field_battle.leave_button(boxes).name)

    def test_back_without_retry_is_not_a_win_screen(self):
        self.assertIsNone(field_battle.leave_button([box("REWARD"), box("返回")]))

    def test_back_on_defeat_is_not_pressed(self):
        boxes = [box("DEFEAT"), box("返回"), box("重新挑战")]
        self.assertIsNone(field_battle.leave_button(boxes))

    def test_retry_is_never_the_button(self):
        boxes = [box("VICTORY"), box("重新挑战返回")]
        self.assertIsNone(field_battle.leave_button(boxes))

    def test_field_battle_leave_still_wins(self):
        boxes = [box("VICTORY"), box("REWARD"), box("离开")]
        self.assertEqual("离开", field_battle.leave_button(boxes).name)


if __name__ == "__main__":
    unittest.main()
