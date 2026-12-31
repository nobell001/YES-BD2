"""自动采集 page (Leo 2026-12-30 「介面可以」): when to stop, what to gather, what came of it."""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import GatherTask as keys
from src.tasks.DailyBatchTask import GATHER_CHILD_KEY
from src.tasks.gather import scene
from src.ui.shell import gather_page


class GatherPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.config = {keys.MINE_KEY: True, keys.CHOP_KEY: True, keys.GROW_KEY: True, keys.HOME_KEY: True}
        self.daily = SimpleNamespace(config={GATHER_CHILD_KEY: False})
        self.task = SimpleNamespace(name="自动采集", enabled=False, config=self.config, info={})
        self.current = None
        self.remote = None
        for target, name, value in (
            (gather_page.data, "task_by_class_name", lambda _name: self.task),
            (gather_page.data, "task_by_name", lambda _name: self.daily),
            (gather_page.data, "current_task", lambda: self.current),
            (gather_page.data, "busy", lambda: self.current is not None),
            (gather_page.actions, "can_start", lambda: True),
            (gather_page.clone_flow, "remote_task", lambda: self.remote),
            (gather_page.clone_flow, "busy_in_clone", lambda: False),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.page = gather_page.GatherPage()

    def test_two_ways_to_stop(self):
        self.assertEqual(keys.STOP_NEVER, self.page.stop_at.value())
        self.assertTrue(self.page.hour_steps.isHidden())
        self.page.stop_at.button(keys.STOP_HOURS).click()
        self.assertEqual(keys.STOP_HOURS, self.config[keys.STOP_KEY])
        self.assertEqual("2", self.page.banner.number.text())
        self.page.hour_steps.more.click()
        self.assertEqual((3, "3"), (self.config[keys.HOURS_KEY], self.page.banner.number.text()))
        self.page.stop_at.button(keys.STOP_NEVER).click()
        self.assertTrue(self.page.hour_steps.isHidden())

    def test_places_are_ticked_and_one_is_needed(self):
        self.page.sites[keys.MINE_KEY].click()
        self.assertFalse(self.config[keys.MINE_KEY])
        self.assertTrue(self.page.start_button.isEnabled())
        self.page.sites[keys.CHOP_KEY].click()
        self.assertFalse(self.page.start_button.isEnabled())

    def test_every_switch_is_kept(self):
        for key, row in self.page.rows.items():
            with self.subTest(key=key):
                before = bool(self.config.get(key, False))
                row.toggle.click()
                self.assertEqual(not before, self.config[key])

    def test_the_daily_switch_is_the_tick_of_the_daily_run(self):
        self.assertFalse(self.page.daily.toggle.isChecked())
        self.page.daily.toggle.click()
        self.assertTrue(self.daily.config[GATHER_CHILD_KEY])
        self.daily.config[GATHER_CHILD_KEY] = False  # unticked on 今天
        self.page.refresh()
        self.assertFalse(self.page.daily.toggle.isChecked())

    def test_every_item_has_its_tile_and_picture(self):
        self.assertEqual(set(scene.ITEMS), set(self.page.items))
        for tile in self.page.items.values():
            self.assertFalse(tile._picture.isNull(), tile.name)
        for tile in self.page.sites.values():
            self.assertFalse(tile._tool.isNull(), tile.name)
        self.assertFalse(self.page.banner.picture().isNull())

    def test_a_run_shows_what_it_gathered_and_the_button_stops_it(self):
        with mock.patch.object(gather_page.actions, "start") as start:
            self.page.start_button.click()
        start.assert_called_once_with(self.task, self.page.window(), here=True)
        self.task.enabled, self.current = True, self.task
        self.task.info = {
            "采到": 61, "这次采到": "铁矿石 42、树枝 68", "第几轮": 4, "到几点": "19:40", "下一轮": "18:52",
        }
        with mock.patch.object(gather_page.actions, "stop") as stop:
            self.page.refresh()
            self.assertEqual("61", self.page.banner.number.text())
            self.assertEqual((42, 68, 0), tuple(self.page.items[n].count for n in ("铁矿石", "树枝", "金矿石")))
            for chip, words in ((self.page.until, "19:40"), (self.page.round, "4"), (self.page.next, "18:52")):
                self.assertFalse(chip.isHidden())
                self.assertIn(words, chip.text())
            self.page.start_button.click()
        stop.assert_called_once_with(self.task)

    def test_a_run_in_the_clone_shows_here(self):
        self.remote = SimpleNamespace(name="自动采集", info={"采到": 7, "这次采到": "石头 12"})
        self.page.refresh()
        self.assertFalse(self.page.where.isHidden())
        self.assertEqual("7", self.page.banner.number.text())
        self.assertEqual(12, self.page.items["石头"].count)
        with mock.patch.object(gather_page.clone_flow, "remote_control") as control:
            self.page.toggle()
        control.assert_called_once_with("stop")


if __name__ == "__main__":
    unittest.main()
