"""自动搓粉's page: tick gear, set each, and see what came of it."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodQueryEvent
from PySide6.QtWidgets import QApplication

from src.tasks import PowderTask as task_file
from src.tasks import powder_plan as plan
from src.ui.shell import powder_page


class PowderPageTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "powder_progress.json"
        self.config = {}
        self.task = SimpleNamespace(config=self.config, info={}, enabled=False, name="自动搓粉")
        self.current = None
        for patch in (
            mock.patch.object(plan, "progress_path", lambda: self.path),
            mock.patch.object(powder_page.data, "task_by_class_name", lambda name: self.task),
            mock.patch.object(powder_page.data, "current_task", lambda: self.current),
            mock.patch.object(powder_page.actions, "can_start", lambda: True),
            mock.patch.object(powder_page.clone_flow, "remote_task", lambda: None),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.page = powder_page.PowderPage()
        self.addCleanup(self.page.deleteLater)

    def saved(self):
        return self.config.get(powder_page.PLAN_KEY, {})

    def test_same_setting_as_the_task(self):
        self.assertEqual(task_file.PLAN_KEY, powder_page.PLAN_KEY)

    def test_nothing_ticked_cannot_start(self):
        self.assertFalse(self.page.start_button.isEnabled())
        self.assertTrue(self.page.rows_card.isHidden())  # only what is ticked shows below
        with mock.patch.object(powder_page.start_place, "start") as start:
            self.page.start()
        start.assert_not_called()

    def test_one_press_starts_it(self):
        self.page.tiles["sword"].setChecked(True)
        with mock.patch.object(powder_page.start_place, "in_clone", lambda: False), mock.patch.object(
            powder_page.actions, "start"
        ) as start:
            self.page.start_box.press()
        self.assertIs(self.task, start.call_args.args[0])

    def test_several_ticked_each_with_its_own_level_and_count(self):
        self.page.tiles["sword"].setChecked(True)
        self.page.rows["sword"].level.setCurrentIndex(6)
        self.page.rows["sword"].count.setValue(40)
        self.page.tiles["ring"].setChecked(True)  # starts like the one set last
        self.assertEqual({"on": True, "level": 7, "count": 40}, self.saved()["ring"])
        self.page.rows["ring"].level.setCurrentIndex(8)
        self.assertEqual(
            [("sword", 7, 40), ("ring", 9, 40)],
            [(o.gear.id, o.level, o.count) for o in plan.orders(self.saved())],
        )
        self.assertFalse(self.page.rows_card.isHidden())
        self.assertFalse(self.page.rows["ring"].name.isHidden())
        self.assertTrue(self.page.rows["hat"].name.isHidden())
        self.assertTrue(self.page.start_button.isEnabled())

    def test_tens_of_thousands_can_be_typed_or_stepped(self):
        # Leo 2026-12-22 「真的要搓粉都是用個幾萬件的」
        self.page.tiles["sword"].setChecked(True)
        box = self.page.rows["sword"].count
        for typed, value in (("30000", 30000), ("45,000", 45000), ("999999", plan.MAX_COUNT), ("abc", plan.MAX_COUNT)):
            box._edit.setText(typed)
            box._typed()
            self.assertEqual(value, box.value())
        self.assertEqual("99,999", box._edit.text())
        box.setValue(10)
        steps = []
        for direction in (1, 1, -1, -1, -1):
            box._nudge(direction)
            steps.append(box.value())
        self.assertEqual([1000, 2000, 1000, 900, 800], steps)
        self.assertEqual(800, self.saved()["sword"]["count"])

    def test_unticked_keeps_its_numbers(self):
        self.page.tiles["sword"].setChecked(True)
        self.page.rows["sword"].count.setValue(33)
        self.page.tiles["sword"].setChecked(False)
        self.assertEqual([], plan.orders(self.saved()))
        self.page.tiles["sword"].setChecked(True)
        self.assertEqual(33, self.page.rows["sword"].count.value())

    def outcome(self):
        shown = self.page.outcome
        return [shown.title.text()] + [amount.text() for amount in shown.amounts.values()]

    def made_so_far(self, gear_id, pieces, powder):
        progress = plan.load_progress()
        progress.add(gear_id, pieces, pieces, powder)
        plan.save_progress(progress)
        self.page.refresh()

    def test_the_outcome_line(self):
        # Leo 2026-12-27 「寫 結果:+多少 -多少」「不要放最上面」「那邊是標題耶」
        self.page.tiles["sword"].setChecked(True)
        self.page.rows["sword"].count.setValue(30)
        self.assertTrue(self.page.hero.number.isHidden())
        self.assertEqual(["预计：", "+240", "-4,050", "-90"], self.outcome())
        with mock.patch.object(powder_page.start_place, "start"):
            self.page.start()
        self.made_so_far("sword", 12, 95)
        self.assertEqual(["结果：", "+95", "-1,620", "-36"], self.outcome())
        self.assertEqual("已做 12", self.page.rows["sword"].made.text())
        self.page.rows["sword"].count.setValue(40)  # another list: not its result
        self.assertEqual("预计：", self.outcome()[0])
        self.assertEqual("已做 0", self.page.rows["sword"].made.text())
        self.page.rows["sword"].count.setValue(30)
        self.assertEqual("结果：", self.outcome()[0])

    def test_every_start_counts_from_nothing(self):
        # Leo 2026-12-27 「就每次搓粉 數據重製就好了」
        self.page.tiles["sword"].setChecked(True)
        self.page.rows["sword"].count.setValue(30)
        for start in ("start", "start_in_clone"):
            for pieces in (12, 30):  # stopped halfway, or all made
                self.made_so_far("sword", pieces, 96)
                progress = plan.load_progress()
                progress.pending = {"id": "sword", "level": 5, "count": 3, "stock": []}
                progress.cells = {"sword": 2}
                plan.save_progress(progress)
                with mock.patch.object(powder_page.start_place, start) as pressed, mock.patch.object(
                    powder_page.clone_flow, "busy_in_clone", lambda: False
                ):
                    getattr(self.page, start)()
                pressed.assert_called_once()
                progress = plan.load_progress()
                self.assertEqual((0, None), (progress.made("sword"), progress.pending))
                self.assertEqual({"sword": 2}, progress.cells)  # where it is in the list stays known
                self.assertEqual("开始搓粉", self.page.start_button.text())

    def test_the_input_method_stays_off_in_the_count(self):
        query = QInputMethodQueryEvent(Qt.ImEnabled)
        QApplication.sendEvent(self.page.rows["sword"].count._edit, query)
        self.assertFalse(query.value(Qt.ImEnabled))

    def test_nothing_can_be_changed_while_it_runs(self):
        self.page.tiles["sword"].setChecked(True)
        self.task.enabled, self.current = True, self.task
        self.page.refresh()
        self.assertFalse(self.page.tiles["ring"].isEnabled())
        self.assertFalse(self.page.rows["sword"].count.isEnabled())
        self.assertTrue(self.page.keep_page_on_start())
        with mock.patch.object(powder_page.actions, "stop") as stop:
            self.page.start_button.click()
        stop.assert_called_once_with(self.task)

    def test_ten_ticked_fit_leos_window(self):
        for tile in self.page.tiles.values():
            tile.setChecked(True)
        self.page.resize(1134, 876)
        self.page.show()
        self.app.processEvents()
        self.assertLessEqual(self.page.view.minimumSizeHint().width(), 1134)
        self.assertEqual(0, self.page.verticalScrollBar().maximum())
        self.assertTrue(self.page.hero.figure.has_picture())
        self.assertTrue(self.page.hero.figure.isVisible())  # Leo 2026-12-27 「搓粉上面用這張」


if __name__ == "__main__":
    unittest.main()
