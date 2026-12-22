import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import run_log
from src.ui.shell import run_panes
from src.ui.shell.report_page import RunCells
from src.ui.shell.widgets import IconLabel, Text


class RunPaneTest(unittest.TestCase):
    """Leo 2026-12-22 「正在跑 結果設定頁還開著 很奇怪吧」: the run's progress has
    the card to itself; settings only for an item the player pressed."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def pane(self):
        self.backs = []
        pane = run_panes.RunPane(lambda: self.backs.append(1))
        pane.resize(500, 500)
        pane.show()
        self.addCleanup(pane.close)
        return pane

    def refresh(self, pane, *logs):
        for log in logs:
            info = {"当前阶段": "快速战斗 3/5", "Log": log}
            with mock.patch.object(run_panes, "task_info_snapshot", return_value=info):
                pane.refresh(SimpleNamespace(info=info))

    def shown(self, pane):
        return [line.full_text() for line in pane.lines if line.isVisible()]

    def test_the_newest_line_is_on_top(self):
        pane = self.pane()
        self.refresh(pane, "走到祭坛了", "走到祭坛了", "按了快速战斗")
        self.assertEqual(2, len(self.shown(pane)))
        self.assertIn("按了快速战斗", self.shown(pane)[0])
        self.assertTrue(pane.head.isVisible())
        self.assertFalse(pane.back.isVisible())

    def test_a_picked_item_leaves_one_line_and_the_way_back(self):
        pane = self.pane()
        pane.set_brief(True)
        self.refresh(pane, "走到祭坛了")
        self.assertEqual([], self.shown(pane))
        self.assertFalse(pane.head.isVisible())
        self.assertIn("走到祭坛了", pane.latest.full_text())
        pane.back.click()
        self.assertEqual([1], self.backs)


class ReportMarkTest(unittest.TestCase):
    """Leo 2026-12-22 「報表的完成改成綠勾勾」."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def cell(self, **run):
        return RunCells._result(run, run["state"])

    def test_done_is_a_green_tick_without_words(self):
        cell = self.cell(state=run_log.DONE)
        self.assertEqual([], cell.findChildren(Text))
        mark = cell.findChild(IconLabel)
        self.assertEqual(("check", "ok"), (mark._icon, mark._colour))
        self.assertTrue(mark.accessibleName())

    def test_a_failure_keeps_its_reason(self):
        cell = self.cell(state=run_log.FAIL, note="右下角第 4 格没有技能")
        self.assertEqual("右下角第 4 格没有技能", cell.findChild(Text).full_text())
        self.assertEqual("x", cell.findChild(IconLabel)._icon)


if __name__ == "__main__":
    unittest.main()
