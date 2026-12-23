"""自动钓鱼 page (Leo 2026-12-22 design): when to stop, where, rods, what to sell."""

import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import FishingTask as keys
from src.ui.shell import fishing_page


class FishingPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.config = {keys.SELL_KEY: True, keys.HOME_KEY: True, keys.NOTIFY_KEY: True}
        self.task = SimpleNamespace(name="自动钓鱼", enabled=False, config=self.config, info={})
        for target, name, value in (
            (fishing_page.data, "task_by_class_name", lambda _name: self.task),
            (fishing_page.data, "current_task", lambda: None),
            (fishing_page.data, "busy", lambda: False),
            (fishing_page.actions, "can_start", lambda: True),
            (fishing_page.clone_flow, "remote_task", lambda: None),
            (fishing_page.clone_flow, "busy_in_clone", lambda: False),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.page = fishing_page.FishingPage()

    def test_three_ways_to_stop_and_no_count(self):
        # Leo 2026-12-22 「釣魚釣幾次不需要 我上次就說了」.
        self.assertEqual(keys.STOP_NEVER, self.page.stop_at.value())
        self.assertTrue(self.page.hour_steps.isHidden())
        self.page.stop_at.button(keys.STOP_HOURS).click()
        self.assertEqual(keys.STOP_HOURS, self.config[keys.STOP_KEY])
        self.assertEqual("3", self.page.banner.number.text())
        self.page.hour_steps.more.click()
        self.assertEqual((4, "4"), (self.config[keys.HOURS_KEY], self.page.banner.number.text()))
        self.page.stop_at.button(keys.STOP_FULL).click()
        self.assertTrue(self.page.hour_steps.isHidden())
        # No sale when it is full: the switch says so and is kept as it was.
        self.assertFalse(self.page.rows[keys.SELL_KEY].isEnabled())
        self.assertTrue(self.config[keys.SELL_KEY])
        self.assertNotIn("钓鱼次数", keys.FishingTask.__init__.__code__.co_consts)

    def test_every_switch_is_kept(self):
        for key, row in self.page.rows.items():
            with self.subTest(key=key):
                before = bool(self.config.get(key, False))
                row.toggle.click()
                self.assertEqual(not before, self.config[key])

    def test_the_spot_is_kept_and_shown(self):
        self.page.spot.button("天空岛").click()
        self.assertEqual("天空岛", self.config[keys.SPOT_KEY])
        self.assertEqual(6, self.page.banner.spot)
        for index in range(1, len(keys.SPOT_CHOICES)):
            self.assertTrue((fishing_page.ART_DIR / f"lake-{index}.jpg").exists())

    def test_rods_by_price(self):
        rods = self.page.rods
        self.assertFalse(rods.block.isEnabled())  # off: faded (Leo 12-19)
        rods.toggle.click()
        self.assertTrue(self.config[keys.BUY_ROD_KEY])
        self.assertTrue(rods.block.isEnabled())
        self.assertFalse(rods.ticks[50000].isChecked())  # 不买 unless asked
        rods.bars[12500].click()
        rods.picks[12500].button("黑曜之楔").click()
        self.assertEqual("黑曜之楔", self.config[keys.ROD_TIER_KEYS[12500]])
        rods.ticks[12500].click()
        self.assertEqual(keys.NO_ROD, self.config[keys.ROD_TIER_KEYS[12500]])
        self.assertFalse(rods.picks[12500].isEnabled())
        rods.ticks[12500].click()  # back to the one picked before
        self.assertEqual("黑曜之楔", self.config[keys.ROD_TIER_KEYS[12500]])

    def test_bait_between_two_knobs(self):
        self.assertTrue(self.page.bait.isHidden())
        self.page.rows[keys.BUY_BAIT_KEY].toggle.click()
        self.assertFalse(self.page.bait.isHidden())
        self.page.bait.move("high", 200)
        self.page.bait.move("low", 250)  # pushes the other along
        self.assertEqual((250, 251), (self.config[keys.BAIT_MIN_KEY], self.config[keys.BAIT_MAX_KEY]))
        self.page.bait.resize(300, 50)
        self.assertEqual(0, self.page.bait.value_at(0))
        self.assertEqual(keys.BAIT_LIMIT, self.page.bait.value_at(300))

    def test_one_press_starts_and_the_same_button_stops(self):
        with mock.patch.object(fishing_page.actions, "start") as start:
            self.page.start_button.click()
        start.assert_called_once_with(self.task, self.page.window(), here=True)
        self.task.enabled = True
        self.task.info = {"钓鱼": 12, "钓到": "10（跑掉 2）", "收竿": "21:40"}
        with (
            mock.patch.object(fishing_page.data, "current_task", lambda: self.task),
            mock.patch.object(fishing_page.data, "busy", lambda: True),
            mock.patch.object(fishing_page.actions, "stop") as stop,
        ):
            self.page.refresh()
            self.assertEqual("12", self.page.banner.number.text())
            self.assertIn("21:40", self.page.until.text())
            # Leo 2026-12-23 「能不能直接生效」: everything can be set on the way.
            self.assertFalse(self.page.stop_at.isHidden())
            self.page.stop_at.button(keys.STOP_HOURS).click()
            self.page.hour_steps.more.click()
            self.assertEqual((keys.STOP_HOURS, 4), (self.config[keys.STOP_KEY], self.config[keys.HOURS_KEY]))
            self.assertEqual("4 小时", self.page.hour_steps.hours.text())
            self.assertEqual("12", self.page.banner.number.text())
            self.page.start_button.click()
        stop.assert_called_once_with(self.task)

    def test_starts_in_the_clone_when_chosen(self):
        place = fishing_page.start_place
        with (
            mock.patch.object(place, "place", return_value=place.CLONE),
            mock.patch.object(place, "start_in_clone") as start,
        ):
            self.page.toggle()
        start.assert_called_once_with(self.page.window(), self.task)

    def test_words_never_lie_on_the_picture(self):
        # Leo 2026-12-22 「你的字把人蓋住了」.
        page = self.page
        page.stop_at.button(keys.STOP_HOURS).click()
        for width in (860, 1100, 1300):
            page.resize(width, 700)
            page.show()
            self.app.processEvents()
            banner = page.banner
            reach = banner._reach()
            if reach:
                edge = banner.width() - 6 - reach
                for part in (banner.title, *banner.chips.parts()):
                    if part.isVisible():
                        right = part.mapTo(banner, part.rect().topRight()).x()
                        if part is not banner.title:
                            self.assertLessEqual(right, edge, width)
        page.close()


if __name__ == "__main__":
    unittest.main()
