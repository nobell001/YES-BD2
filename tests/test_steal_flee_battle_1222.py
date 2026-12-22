"""每周偷窃 runs away from a field battle met on its walks.

YES-BD2 #169 (v0.5.66 简中 1920x1080 桌面分身, 2026-12-21): the recent card
put the player in 第2章's 狩猎场 (废弃矿山); 偷窃 walked to the circle and
met a monster (「« TURN.1 » BATT LEREABY」 read where 「自动移动中」 shows;
the 问题摘要 frame is the battle at TURN.1).  StealTask could not run away
(FIELD_BATTLE_ESCAPE was 每周跑图's only), waited 45 s, pressed F into the
battle, and 第3章-第8章 then failed 「当前页面没有已确认的安全返回路径」.
Leo 2026-12-22 picked 「偷竊也自己逃跑」.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.StealTask import StealTask
from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from tests.test_field_battle import FIELD, IN_BATTLE_MANUAL, MENU, _boxes, _Clock, _Task


class StealRunsAwayTest(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        self.patch = mock.patch("src.tasks.BaseBD2Task.monotonic", self.clock)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_steal_is_a_task_that_runs_away(self):
        self.assertTrue(StealTask.FIELD_BATTLE_ESCAPE)

    def test_the_issue_169_battle_at_turn_1_is_left(self):
        task = _Task([MENU, FIELD], self.clock)
        task.FIELD_BATTLE_ESCAPE = StealTask.FIELD_BATTLE_ESCAPE
        self.assertEqual("left", task.leave_field_battle("偷窃路上", _boxes(*IN_BATTLE_MANUAL)))
        self.assertEqual(1, len(task.escapes))  # Esc opens the menu, then 逃跑
        self.assertEqual(1, len(task.clicks))

    def test_the_walk_to_the_circle_runs_away_and_names_the_steal(self):
        reads = iter(["自动移动中：狩猎场", "« TURN.1 » BATT LEREABY"])
        fled = []
        vision = SimpleNamespace(
            capture=lambda: np.zeros((1080, 1920, 3), np.uint8),
            ocr_text=lambda _frame, _name, relative_roi=None: next(reads, ""),
            ocr_boxes=lambda *_a, **_k: [],
            simplify=lambda text: text,
        )
        task = SimpleNamespace(
            sleep=lambda *_a: None,
            config={"加载页面等待秒数": 15.0},
            task_log_name=StealTask.task_log_name,
            FIELD_BATTLE_ESCAPE=StealTask.FIELD_BATTLE_ESCAPE,
            leave_field_battle=lambda label: fled.append(label) or "left",
        )
        navigator = Navigator(task, vision)
        navigator._status = lambda *_a: None
        navigator.classify = lambda _frame: ScreenState.UNKNOWN
        self.assertEqual("battle", navigator._wait_auto_move_finished(45.0))
        self.assertEqual(["偷窃路上"], fled)


if __name__ == "__main__":
    unittest.main()
