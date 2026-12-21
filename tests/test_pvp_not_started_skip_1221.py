"""镜中之战 战斗开始 that starts nothing and spends nothing: skip, not fail.

YES-BD2 #164 (v0.5.63 4K 简中, Monday 02:18 UTC+8, season settlement): two
presses of 战斗开始, two tries from home, no toast in any frame, and 镜中之战
was reported failed.  Leo 2026-12-21: 「無法進行的時候跳過就好 不要算失敗」,
「畫面會寫結算中」 / the 「剩下X日」 place: on the player's frame the season
line reads 「第168赛季 ›」 with its time gone.  No clock rule.
"""

import unittest
from pathlib import Path

import numpy as np

from src.tasks import PVPTask as pvp_module
from src.tasks.PVPTask import PVPTask, season_time_gone
from tests.test_pvp_season_settling import _task

FIXTURE = Path(__file__).parent / "fixtures" / "pvp" / "auto_battle_dialog_season_settling_issue164_1080.jpg"


class SeasonLineTest(unittest.TestCase):
    def test_time_gone(self):
        self.assertTrue(season_time_gone("第168赛季"))
        self.assertTrue(season_time_gone("第168赛季 ›"))

    def test_time_shown(self):
        # Read by the tool on players' screens (#156/#159/#162 logs) and Leo's 繁中.
        for text in ("第168赛季 还剩1天", "第168赛季 还剩10小时19分", "赛季169 剩下6日", "第168", ""):
            with self.subTest(text=text):
                self.assertFalse(season_time_gone(text))

    def test_season_ended_shown_reads_the_line(self):
        task, infos, _logs = _task({"PVP 赛季状态": "第168赛季"})
        self.assertTrue(task._season_ended_shown())
        self.assertEqual("第168赛季", infos["PVP 赛季状态 OCR"])
        task, _infos, _logs = _task({"PVP 赛季状态": "第168赛季 还剩1天"})
        self.assertFalse(task._season_ended_shown())


def _press_task(reads, unchanged):
    task, infos, logs = _task(reads)
    task._click_screen_reference = lambda *a, **k: None
    task.press_and_confirm = lambda label, press, *a, **k: press() or False
    task._start_dialog_gone = lambda: False
    task._start_dialog_unchanged = lambda multiplier: unchanged
    task._save_flow_diagnostic = lambda *a: None
    task._close_auto_battle_dialogs = lambda: None
    return task, infos, logs


class PressStartedNothingTest(unittest.TestCase):
    def test_nothing_spent_is_not_started(self):
        task, _infos, logs = _press_task({"PVP 赛季状态": "第168赛季 还剩1天"}, unchanged=True)
        self.assertEqual("not_started", task._press_battle_start(40))
        self.assertFalse(any("停止" in line for line in logs))

    def test_season_line_without_time_is_settling(self):
        task, _infos, _logs = _press_task({"PVP 赛季状态": "第168赛季"}, unchanged=True)
        self.assertEqual("season_settling", task._press_battle_start(40))

    def test_something_changed_still_fails(self):
        # Free count or dialog moved: something may have been spent.
        task, _infos, logs = _press_task({"PVP 赛季状态": "第168赛季 还剩1天"}, unchanged=False)
        self.assertEqual("failed", task._press_battle_start(40))
        self.assertTrue(any("停止" in line for line in logs))

    def test_no_clock_rule_left(self):
        self.assertFalse(hasattr(pvp_module, "in_season_settle_window"))


class RunSkipsTest(unittest.TestCase):
    def test_not_started_skips_with_its_note(self):
        task, infos, logs = _task({})
        events, notes = [], []
        task._target_multiplier = lambda: 40
        task._repeat_before_start = lambda: False
        task._ensure_pvp_hub = lambda: True
        task._start_auto_battle = lambda multiplier: "not_started"
        task._close_auto_battle_dialogs = lambda: events.append("close")
        task._click_reference = lambda *a, **k: events.append("back")
        task._ensure_pvp_hub_after_leave = lambda: events.append("hub")
        task._return_home_from_pvp_hub = lambda: events.append("home") or True
        task.done_already = lambda note: setattr(task, "done_already_note", note)
        original = pvp_module.run_report.add_current_note
        pvp_module.run_report.add_current_note = notes.append
        try:
            self.assertTrue(PVPTask.run(task))
        finally:
            pvp_module.run_report.add_current_note = original
        self.assertEqual(["close", "back", "hub", "home"], events)
        self.assertEqual(pvp_module.PVP_NOT_STARTED_NOTE, task.done_already_note)
        self.assertEqual([pvp_module.PVP_NOT_STARTED_NOTE], notes)
        self.assertNotIn("失败", infos["状态"])


try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except Exception:  # pragma: no cover
    ONNXPaddleOcr = None


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerFrameTest(unittest.TestCase):
    def test_player_frame_season_line_has_no_time(self):
        import cv2

        from tests.test_page_lookalikes import navigator_with_real_ocr

        read = navigator_with_real_ocr().task.ocr
        frame = cv2.imread(str(FIXTURE))
        x, y, w, h = pvp_module.PVP_SEASON_ENDED_ROI
        text = " ".join(box.name for box in read(frame=frame[y:y + h, x:x + w]) or [])
        self.assertIn("赛季", text)
        self.assertTrue(season_time_gone(text), text)


if __name__ == "__main__":
    unittest.main()
