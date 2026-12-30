"""自动钓鱼 「时间到就关机」 (Leo 2026-12-30 「時間到可以加」「背包滿沒意義吧」): the PC
shuts down only when the set hours are up, after 60 s that can be cancelled."""

import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import FishingTask as task_file
from src.ui.shell import autorun, fishing_page, shutdown_card
from src.utils import clone_desktop, scheduled_start, system_shutdown
from tests.test_fishing_task import Clock, FakeGame, fake_task

HOURS = {task_file.STOP_KEY: task_file.STOP_HOURS, task_file.HOURS_KEY: 1}


class Stopped(Exception):
    """What a sleep raises after 停止."""


class ShutdownRunTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        for target, name, value in (
            (system_shutdown, "schedule", lambda seconds: self.asked.append(seconds) or True),
            (scheduled_start, "waiting", False),
            (task_file, "fish_hours", lambda _value: 1 / 3600),  # up at once: these are about what comes after
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_task(self, on=True, during=None, count=None, options=HOURS, **game):
        """``during(task, left)``: called every second of the count down."""
        clock = Clock()
        lake = FakeGame(clock, **game)
        task = fake_task(lake, clock, count=count, **options, **{task_file.SHUTDOWN_KEY: on})
        task.log_error = lambda *_a, **_k: None
        self.lefts = []
        tick = task.sleep

        def sleep(seconds):
            tick(seconds)
            if task.shutdown_left is not None:
                self.lefts.append(task.shutdown_left)
                if during:
                    during(task, task.shutdown_left)

        task.sleep = sleep
        self.task, self.lake = task, lake
        with mock.patch.object(task_file, "monotonic", clock):
            return task.run()

    def test_hours_up_goes_home_counts_down_and_shuts_down(self):
        with mock.patch.object(task_file, "fish_hours", return_value=0.3 / 60):
            self.assertTrue(self.run_task())
        self.assertGreater(self.task.caught, 0)
        self.assertEqual("home", self.lake.state)
        self.assertEqual(list(range(60, 0, -1)), self.lefts)
        self.assertEqual([task_file.SHUTDOWN_GRACE_SECONDS], self.asked)
        self.assertEqual(1, len(self.task.notes))  # one notice, with the catch in it
        self.assertIn("60 秒后自动关机", self.task.notes[0])
        self.assertIn("钓到", self.task.notes[0])
        self.assertIsNone(self.task.shutdown_left)

    def test_told_even_with_the_notice_switch_off(self):
        self.run_task(options={**HOURS, task_file.NOTIFY_KEY: False})
        self.assertEqual(1, len(self.task.notes))

    def test_off_unless_asked_for(self):
        self.run_task(on=False)
        self.assertEqual(([], []), (self.asked, self.lefts))

    def test_a_full_bag_never_shuts_down(self):
        self.run_task(options={task_file.STOP_KEY: task_file.STOP_FULL}, bag_full_after=2)
        self.assertIn("背包满了", self.task.info["状态"])
        self.assertEqual([], self.asked)

    def test_a_full_bag_before_the_hours_are_up_never_shuts_down(self):
        with mock.patch.object(task_file, "fish_hours", return_value=5):
            clock = Clock()
            task = fake_task(FakeGame(clock, bag_full_after=2), clock, count=None, sell=False, **HOURS, **{task_file.SHUTDOWN_KEY: True})
            with mock.patch.object(task_file, "monotonic", clock):
                ok = task.run()
        self.assertFalse(ok)
        self.assertEqual([], self.asked)

    def test_a_test_runs_number_of_fish_never_shuts_down(self):
        with mock.patch.object(task_file, "fish_hours", return_value=5):
            self.run_task(count=2)
        self.assertEqual(2, self.task.rounds)
        self.assertEqual([], self.asked)

    def test_a_stuck_run_never_shuts_down(self):
        task = fake_task(FakeGame(Clock()), Clock(), count=None, **HOURS, **{task_file.SHUTDOWN_KEY: True})
        task._enter_with_retry = lambda: True
        task._time_is_up = lambda: False
        task._go_to_picked_place = lambda: True
        task._renew_sail_if_ending = lambda: True
        task.fish_once = lambda: "off_edge"
        self.assertFalse(task.run())
        self.assertEqual([], self.asked)

    def test_cancel_keeps_the_pc_on(self):
        self.assertTrue(self.run_task(during=lambda task, left: left == 40 and task.cancel_shutdown()))
        self.assertEqual(40, self.lefts[-1])
        self.assertEqual([], self.asked)
        self.assertIn("已取消关机", self.task.info["状态"])

    def test_cancel_in_the_last_second_still_counts(self):
        self.run_task(during=lambda task, left: left == 1 and task.cancel_shutdown())
        self.assertEqual([], self.asked)

    def test_switching_it_off_while_it_counts_cancels(self):
        self.run_task(during=lambda task, left: left == 30 and task.config.update({task_file.SHUTDOWN_KEY: False}))
        self.assertEqual([], self.asked)

    def test_stop_while_it_counts_cancels(self):
        def stop(_task, left):
            if left == 50:
                raise Stopped

        with self.assertRaises(Stopped):
            self.run_task(during=stop)
        self.assertEqual([], self.asked)
        self.assertIsNone(self.task.shutdown_left)

    def test_an_old_cancel_does_not_count_for_the_next_run(self):
        self.run_task(during=lambda task, left: left == 60 and task.cancel_shutdown())
        self.assertEqual([], self.asked)
        self.task.sleep = lambda _seconds: None
        self.task._shut_down()
        self.assertEqual(1, len(self.asked))

    def test_never_from_the_clone_and_says_so(self):
        with (
            mock.patch.object(clone_desktop, "in_clone", return_value=True),
            mock.patch.object(clone_desktop, "reload_config"),
        ):
            self.run_task()
        self.assertEqual(([], []), (self.asked, self.lefts))
        self.assertIn("没有关机", self.task.notes[0])

    def test_not_while_a_scheduled_run_waits(self):
        with mock.patch.object(scheduled_start, "waiting", True):
            self.run_task()
        self.assertEqual([], self.asked)
        self.assertIn("定时启动", self.task.notes[0])

    def test_windows_says_no(self):
        for answer in (mock.Mock(return_value=False), mock.Mock(side_effect=subprocess.TimeoutExpired("x", 10))):
            with self.subTest(answer=answer), mock.patch.object(system_shutdown, "schedule", answer):
                self.assertTrue(self.run_task())
                self.assertIn("电脑还开着", self.task.info["状态"])


class ScheduledWaitTest(unittest.TestCase):
    def test_the_wait_is_known_to_the_run(self):
        self.addCleanup(autorun._set_waiting, None)
        autorun._set_waiting(5.0)
        self.assertTrue(scheduled_start.waiting)
        autorun.cancel()
        self.assertFalse(scheduled_start.waiting)


class ShutdownUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.config = {task_file.STOP_KEY: task_file.STOP_HOURS}
        self.cancels = []
        self.task = SimpleNamespace(
            name="自动钓鱼", enabled=False, config=self.config, info={}, shutdown_left=None,
            cancel_shutdown=lambda: self.cancels.append(1),
        )
        self.current = None
        for target, name, value in (
            (fishing_page.data, "task_by_class_name", lambda _name: self.task),
            (fishing_page.data, "current_task", lambda: self.current),
            (fishing_page.data, "busy", lambda: False),
            (fishing_page.actions, "can_start", lambda: True),
            (fishing_page.clone_flow, "remote_task", lambda: None),
            (fishing_page.clone_flow, "busy_in_clone", lambda: False),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def counting(self, left=42):
        self.task.enabled, self.task.shutdown_left, self.current = True, left, self.task

    def saved(self):
        return self.config.get(task_file.STOP_KEY), bool(self.config.get(task_file.SHUTDOWN_KEY))

    def test_a_switch_that_says_what_will_happen(self):
        page = fishing_page.FishingPage()
        self.assertFalse(page.power.toggle.isChecked())
        self.assertEqual("小时后收竿", page.banner.title.text())
        page.power.toggle.click()
        self.assertEqual((task_file.STOP_HOURS, True), self.saved())
        self.assertEqual("小时后收竿并关机", page.banner.title.text())
        self.task.enabled, self.current = True, self.task
        self.task.info["收竿"] = "17:30"
        page.refresh()
        self.assertEqual("17:30 收竿并关机", page.until.text())

    def test_switching_it_on_picks_the_hours(self):
        # Leo 2026-12-30 「感覺不是很直覺」「關機的部分」: no switch that does nothing.
        self.config[task_file.STOP_KEY] = task_file.STOP_NEVER
        page = fishing_page.FishingPage()
        page.power.toggle.click()
        self.assertEqual((task_file.STOP_HOURS, True), self.saved())
        self.assertEqual(task_file.STOP_HOURS, page.stop_at.value())

    def test_another_way_to_stop_switches_it_off_for_good(self):
        page = fishing_page.FishingPage()
        for mode in (task_file.STOP_NEVER, task_file.STOP_FULL):
            page.power.toggle.click()
            page.stop_at.button(mode).click()
            self.assertEqual((mode, False), self.saved())
            self.assertFalse(page.power.toggle.isChecked())
            page.stop_at.button(task_file.STOP_HOURS).click()
            self.assertFalse(page.power.toggle.isChecked())

    def test_off_and_pale_in_the_clone(self):
        self.config[task_file.SHUTDOWN_KEY] = True
        page = fishing_page.FishingPage()
        for clone in (True, False):
            with mock.patch.object(page.start_box, "in_clone", return_value=clone):
                page.refresh()
            self.assertEqual((not clone, not clone), (page.power.toggle.isEnabled(), page.power.toggle.isChecked()))
            self.assertEqual(clone, "分身" in page.power.note.text())
        self.assertTrue(self.config[task_file.SHUTDOWN_KEY])  # kept for this desktop

    def test_the_page_counts_down_and_cancels(self):
        page = fishing_page.FishingPage()
        self.counting()
        with mock.patch.object(fishing_page.actions, "stop") as stop:
            page.refresh()
            self.assertEqual(("42", "取消关机"), (page.banner.number.text(), page.start_button.text()))
            page.start_button.click()
        self.assertEqual([1], self.cancels)
        stop.assert_not_called()

    def test_the_card_counts_down_and_cancels(self):
        watch = shutdown_card.Watch()
        watch.tick()
        self.assertIsNone(watch.card)
        self.counting()
        watch.tick()
        card = watch.card
        self.assertTrue(card.isVisible())
        self.assertIn("42", card.title.text())
        self.task.shutdown_left = 41
        watch.tick()
        self.assertIs(card, watch.card)
        self.assertIn("41", card.title.text())
        card.ok_button.click()
        self.assertEqual([1], self.cancels)
        self.assertFalse(card.isVisible())
        self.task.shutdown_left = None
        watch.tick()
        self.assertIsNone(watch.card)


if __name__ == "__main__":
    unittest.main()
