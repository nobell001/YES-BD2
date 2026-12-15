"""Shared way-home lines carry the task that runs them, not 「跑商：」.

Leo's 4K log 2026-12-14 01:15-01:34: 领取人气投票 looped for 20 minutes and
every line of its way home read 「跑商：第N次返回主页未完成…」, so the
problem report looked like a 跑商 problem.  The Navigator's ways home and
screen checks run inside every task's recovery, so they now name the task.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks.map_trade.navigator import Navigator


class _Task:
    def __init__(self, name=None):
        if name is not None:
            self.name = name
        self.warnings = []
        self.infos = []

    def log_warning(self, text, *args, **kwargs):
        self.warnings.append(text)

    def log_info(self, text, *args, **kwargs):
        self.infos.append(text)

    def sleep(self, seconds):
        pass


def _navigator(task):
    navigator = Navigator.__new__(Navigator)
    navigator.task = task
    navigator.vision = SimpleNamespace(capture=lambda: None)
    return navigator


class WhoTest(unittest.TestCase):
    def test_other_tasks_use_their_own_name(self):
        for name in ("领取人气投票", "快速狩猎", "每周跑图", "回到主页", "每周偷窃"):
            self.assertEqual(name, _navigator(_Task(name))._who())

    def test_trade_tasks_stay_trade(self):
        for name in ("每日跑商", "循环砍价"):
            self.assertEqual("跑商", _navigator(_Task(name))._who())

    def test_no_usable_name_stays_trade(self):
        self.assertEqual("跑商", _navigator(_Task())._who())
        self.assertEqual("跑商", _navigator(_Task(""))._who())
        self.assertEqual("跑商", _navigator(_Task(mock.Mock()))._who())


class LinesTest(unittest.TestCase):
    def test_ocr_timeout_line_names_the_vote_task(self):
        task = _Task("领取人气投票")
        navigator = _navigator(task)
        navigator._ocr_keywords_in_frame = lambda *a, **k: (False, "BROWNDUST2")
        self.assertFalse(navigator._wait_for_ocr_keywords(("主页",), 0.0, "主页"))
        self.assertEqual(1, len(task.warnings))
        self.assertTrue(task.warnings[0].startswith("领取人气投票：主页 OCR确认超时"), task.warnings)
        self.assertNotIn("跑商", task.warnings[0])

    def test_ocr_timeout_line_in_trade_is_unchanged(self):
        task = _Task("每日跑商")
        navigator = _navigator(task)
        navigator._ocr_keywords_in_frame = lambda *a, **k: (False, "")
        navigator._wait_for_ocr_keywords(("主页",), 0.0, "主页")
        self.assertEqual(["跑商：主页 OCR确认超时，OCR=-。"], task.warnings)

    def test_no_bare_trade_label_left_on_shared_lines(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / "src" / "tasks" / "map_trade"
        shared = {
            "navigator.py": ("还没认出主页", "返回主页时确认更新公告遮挡", "OCR确认超时"),
            "navigator_story.py": ("卡带选择页 OCR确认超时",),
            "navigator_trade.py": ("次返回主页未完成",),
        }
        for file, phrases in shared.items():
            text = (root / file).read_text(encoding="utf-8")
            for phrase in phrases:
                for line in text.splitlines():
                    if phrase in line:
                        self.assertNotIn("跑商：", line, f"{file}: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
