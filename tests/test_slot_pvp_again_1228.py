"""Every 定时启动 slot with 镜中之战 fights it, also when it was done today.

YES-BD2 #195: one battle in the morning, the rest of the day's cocktails on
Sunday evening.  The evening slots were skipped as done today, without a word.
"""

import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import InfoBar

from src.tasks import run_report, scheduler
from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE, DailyBatchChild, DailyBatchTask
from src.tasks.run_history import RunHistoryStore, set_default_store
from src.ui.shell import autorun, data, schedule_ui
from src.utils import scheduled_start as ss
from tests.qt_alive import close_if_alive
from tests.test_scheduled_open import _Harness

PVP = ss.AGAIN_ITEMS[0]


class SlotTest(unittest.TestCase):
    def test_the_key_is_an_item_of_the_daily_run(self):
        from src.tasks import DailyBatchTask as module

        self.assertIn(PVP, [child.config_key for child in module.DAILY_BATCH_CHILDREN])


class BatchTest(unittest.TestCase):
    """The run itself: done and due tomorrow, yet done again by a slot."""

    def ran(self, slot, last_ok=True):
        class Fight:
            pass

        class Mail:
            pass

        calls = []

        def child(name):
            return SimpleNamespace(
                name=name,
                config={},
                info_clear=lambda: None,
                run=lambda: calls.append(name) or True,
            )

        children = {Fight: child("镜中之战"), Mail: child("领取邮件")}
        task = object.__new__(DailyBatchTask)
        task.child_tasks = (DailyBatchChild(PVP, Fight), DailyBatchChild("领取邮件", Mail))
        task.config = {PVP: True, "领取邮件": True}
        task.info = {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = task.log_warning = task.log_error = lambda *_a, **_k: None
        task._executor = SimpleNamespace(
            get_task_by_class=children.get, reset_scene=lambda **_kwargs: None
        )
        task._maybe_close_game_after_daily = lambda *_: None  # never the real game
        task._maybe_shutdown_after_daily = lambda *_: None
        task._plan_close_clone = lambda *_, **__: None
        ss.mark_run_pending(slot, tasks=[PVP, "领取邮件"])
        self.addCleanup(ss.mark_run_pending, False)
        with tempfile.TemporaryDirectory() as folder:
            history = RunHistoryStore(f"{folder}/history.json")
            due = scheduler.TaskScheduleStore(f"{folder}/schedule.json")
            set_default_store(history)
            scheduler.set_default_store(due)
            run_report.set_report_file(f"{folder}/reports.json")
            try:
                for name in ("镜中之战", "领取邮件"):
                    if last_ok:
                        history.record_task_done(
                            SimpleNamespace(name=name, start_time=0, info={"状态": "完成。"})
                        )
                    due._records[name] = {
                        "next_run": time.time() + 9999,
                        "ok": last_ok,
                        "failures": 0 if last_ok else 1,
                    }
                self.assertTrue(task.run(RUN_MODE_INCOMPLETE))
            finally:
                set_default_store(None)
                scheduler.set_default_store(None)
                run_report.set_report_file(None)
        return calls

    def test_a_run_the_player_starts_skips_it_as_before(self):
        self.assertEqual([], self.ran(False))

    def test_a_slot_fights_again_and_repeats_nothing_else(self):
        self.assertEqual(["镜中之战"], self.ran(True))

    def test_the_wait_after_a_failure_stays(self):
        self.assertEqual([], self.ran(True, last_ok=False))


class StartTest(_Harness, unittest.TestCase):
    def setUp(self):
        real = autorun.remaining
        super().setUp()
        self.busy, self.told = False, []
        items = [SimpleNamespace(key=key, included=True) for key in (PVP, "领取邮件")]
        for patch in (
            mock.patch.object(autorun, "remaining", real),
            mock.patch.object(data, "batch_children", lambda _batch: items),
            mock.patch.object(data, "child_done", lambda _child: True),
            mock.patch.object(schedule_ui, "nothing_left", lambda *_: self.told.append(_)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_slot_with_all_done_says_so(self):
        self.assertFalse(autorun.schedule(scheduled=True, tasks=["领取邮件"]))
        self.assertEqual(1, len(self.told))
        self.assertEqual([], self.clock.later)

    def test_after_waiting_too(self):
        self.busy = True
        autorun.schedule(scheduled=True, tasks=["领取邮件"])
        self.busy = False
        self.clock.run_next()
        self.assertEqual((1, []), (len(self.told), self.started))

    def test_a_slot_that_fights_again_starts(self):
        self.assertTrue(autorun.schedule(scheduled=True, tasks=[PVP]))
        self.clock.run_next()
        self.assertEqual(([True], []), (self.started, self.told))

    def test_a_slot_on_the_accounts_ticks_does_too(self):
        self.assertTrue(autorun.schedule(scheduled=True))

    def test_opening_the_tool_says_nothing(self):
        with mock.patch.object(autorun, "enabled", return_value=True):
            self.assertFalse(autorun.schedule())
        self.assertEqual([], self.told)


class NoteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ok import og

        app = SimpleNamespace(tr=lambda text: text)
        patch = mock.patch.object(og, "app", app, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.window = QWidget()
        self.window.resize(900, 600)
        self.window.show()
        self.addCleanup(close_if_alive, self.window)

    def bars(self):
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        return [bar for bar in self.window.findChildren(InfoBar) if bar.isVisible()]

    def test_without_a_window_only_the_log_has_it(self):
        schedule_ui.nothing_left(None)
        self.assertEqual([], self.bars())

    def test_one_at_most_and_it_stays_until_closed(self):
        other = InfoBar.info("别的", "提示", parent=self.window, duration=-1)
        for _ in range(3):
            schedule_ui.nothing_left(self.window)
        bars = self.bars()
        self.assertEqual(2, len(bars))  # the other one is left alone
        self.assertIn(other, bars)
        bars.remove(other)
        self.assertEqual(-1, bars[0].duration)

    def test_closed_by_the_player_it_shows_again_the_next_time(self):
        schedule_ui.nothing_left(self.window)
        self.bars()[0].close()
        self.assertEqual([], self.bars())
        schedule_ui.nothing_left(self.window)
        self.assertEqual(1, len(self.bars()))


class BeginTest(unittest.TestCase):
    """The run knows it is a slot's from the start, and keeps it over a 闪退."""

    def test_only_a_scheduled_run(self):
        self.addCleanup(ss.mark_run_pending, False)
        for scheduled in (True, False):
            ss.mark_run_pending(scheduled, tasks=[PVP])
            self.assertEqual(scheduled, ss.run_pending())
            self.assertEqual(scheduled, ss.take_run_pending())
            self.assertFalse(ss.run_pending())


if __name__ == "__main__":
    unittest.main()
