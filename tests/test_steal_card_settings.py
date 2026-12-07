"""偷窃 as a small card right behind 每周跑图, with 和跑图一起偷 in its own
settings (Leo 2026-12-07 「偷竊應該也做成小卡片排在跑圖後面吧」「然後偷竊設定裡
選擇要不要和跑圖一起」)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from PySide6.QtWidgets import QApplication

from src.tasks.DailyBatchTask import MAP_CHILD_KEY
from src.tasks.steal import with_map_run
from src.ui.shell import data, task_page
from src.ui.shell.widgets import Toggle


class StealSettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_borrowed_key_is_the_map_runs_switch(self):
        owner, key, _label = task_page.BORROWED_KEYS["StealTask"]
        self.assertEqual(MAP_CHILD_KEY, owner)
        self.assertEqual(with_map_run.STEAL_IN_MAP_RUN_KEY, key)

    def test_steal_settings_switch_writes_the_map_run_setting(self):
        key = with_map_run.STEAL_IN_MAP_RUN_KEY
        map_task = SimpleNamespace(
            config={key: False},
            default_config={key: False},
            config_type={},
            config_description={key: with_map_run.STEAL_IN_MAP_RUN_DESCRIPTION},
        )

        class StealTask:
            config = {}

        with mock.patch.object(data, "task_by_name", lambda name: map_task if name == MAP_CHILD_KEY else None):
            form = task_page.TaskPage._borrowed_form(StealTask())
        self.assertIsNotNone(form)
        toggle = form.findChildren(Toggle)[0]
        toggle.toggle()
        self.assertTrue(map_task.config[key])

    def test_no_map_run_no_switch(self):
        class StealTask:
            config = {}

        with mock.patch.object(data, "task_by_name", lambda name: None):
            self.assertIsNone(task_page.TaskPage._borrowed_form(StealTask()))

        class OtherTask:
            config = {}

        self.assertIsNone(task_page.TaskPage._borrowed_form(OtherTask()))


if __name__ == "__main__":
    unittest.main()
