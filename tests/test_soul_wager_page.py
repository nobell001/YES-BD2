"""魂之盘's page: what to play, one start button, and the last fights."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import SoulWagerTask as task_file
from src.tasks.soul_wager import run_state
from src.ui.shell import soul_wager_page


class SoulWagerPageTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fights = Path(folder.name) / "fights.json"
        self.config = {}
        self.task = SimpleNamespace(config=self.config, info={}, enabled=False, name="魂之盘")
        self.current = None
        self.remote = None
        for patch in (
            mock.patch.object(run_state, "FIGHTS_FILE", self.fights),
            mock.patch.object(soul_wager_page.data, "task_by_class_name", lambda name: self.task),
            mock.patch.object(soul_wager_page.data, "current_task", lambda: self.current),
            mock.patch.object(soul_wager_page.data, "busy", lambda: self.current is not None),
            mock.patch.object(soul_wager_page.actions, "can_start", lambda: True),
            mock.patch.object(soul_wager_page.clone_flow, "remote_task", lambda: self.remote),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.page = soul_wager_page.SoulWagerPage()
        self.addCleanup(self.page.deleteLater)

    def test_the_settings_are_the_task_s(self):
        self.page.board.setCurrentIndex(3)
        self.page.runs.setValue(9)
        self.assertEqual(
            {task_file.BOARD_KEY: "第 3 盘", task_file.RUNS_KEY: 9},
            {key: self.config[key] for key in (task_file.BOARD_KEY, task_file.RUNS_KEY)},
        )
        self.assertFalse(self.page.again.toggle.isChecked())
        self.page.again.toggle.click()
        self.assertIs(self.config[task_file.AGAIN_KEY], True)

    def test_one_press_starts_it_and_the_next_stops_it(self):
        with (
            mock.patch.object(soul_wager_page.start_place, "in_clone", lambda: False),
            mock.patch.object(soul_wager_page.start_place, "start") as start,
        ):
            self.page.start_box.press()
        self.assertIs(self.task, start.call_args.args[1])
        self.current = self.task
        with mock.patch.object(soul_wager_page.actions, "stop") as stop:
            self.page.start_box.press()
        stop.assert_called_once_with(self.task)
        self.assertFalse(self.page.board.isEnabled())

    def test_while_it_waits_for_the_login_it_can_be_stopped(self):
        self.task._start_after_login = True
        self.task.info["当前阶段"] = "等自动登录进到主页，然后自动开始打"
        self.page.refresh()
        self.assertFalse(self.page.now.isHidden())
        with mock.patch.object(soul_wager_page.actions, "stop") as stop:
            self.page.start_box.press()
        stop.assert_called_once_with(self.task)

    def test_a_run_in_the_clone_shows_where_it_is(self):
        self.remote = SimpleNamespace(
            name="魂之盘", info={"当前阶段": "第 2 盘 第 4/10 关：战斗中"}
        )
        self.page.refresh()
        self.assertFalse(self.page.now.isHidden())
        self.assertFalse(self.page.runs.isEnabled())

    def test_the_last_fights_by_board(self):
        self.assertTrue(self.page.record.isHidden())
        rows = [(2, 1, True), (2, 2, True), (2, 3, False), (3, 1, False)]
        self.fights.write_text(
            json.dumps([{"board": b, "stage": s, "won": w} for b, s, w in rows] + ["broken"]),
            encoding="utf-8",
        )
        self.page.refresh()
        self.assertFalse(self.page.record.isHidden())
        self.assertEqual({2: (2, 2, 1), 3: (0, 0, 1)}, self.page._tally)
        self.assertTrue(self.page.rows[1][0].isHidden())
        self.assertFalse(self.page.rows[2][0].isHidden())


if __name__ == "__main__":
    unittest.main()
