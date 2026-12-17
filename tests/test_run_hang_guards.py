"""Leo 2026-12-12 「1234可以改」 (優化 3): a run that goes round in circles,
or sits inside one OCR call, is no longer silent for ever.

- An 一键日常 item past its time limit (running time only) ends as failed,
  is not run again, and the batch goes on.
- A run stuck inside the OCR for HANG_SECONDS is logged with where it stuck,
  kept in the 问题摘要, and the player is told once.
"""

import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base_module
from src.tasks import DailyBatchTask as batch_module
from src.tasks import hang_watch
from src.utils.frozen_screen import (
    ITEM_ACTIVE_GAP_SECONDS,
    ITEM_REFIRE_SECONDS,
    FrozenScreen,
    ItemClock,
    ItemTooLong,
)


class ItemClockTest(unittest.TestCase):
    def test_fires_once_the_running_time_passes_the_limit(self):
        clock = ItemClock(60.0)
        clock.look(now=0.0)
        for second in range(1, 60):
            clock.look(now=float(second))
        with self.assertRaises(ItemTooLong) as caught:
            clock.look(now=60.0)
        self.assertIsInstance(caught.exception, FrozenScreen)  # every stuck handler takes it
        self.assertIn("1 分钟", str(caught.exception))

    def test_a_pause_does_not_count(self):
        clock = ItemClock(60.0)
        clock.look(now=0.0)
        clock.look(now=10.0)
        clock.look(now=10.0 + ITEM_ACTIVE_GAP_SECONDS + 3600)  # paused an hour
        self.assertAlmostEqual(10.0, clock.active)
        self.assertFalse(clock.fired)

    def test_fires_again_for_a_task_that_caught_it_and_went_on(self):
        clock = ItemClock(10.0)
        now = 0.0
        clock.look(now=now)
        fired = 0
        while now < 10.0 + ITEM_REFIRE_SECONDS + 1:
            now += 1.0
            try:
                clock.look(now=now)
            except ItemTooLong:
                fired += 1
        self.assertEqual(2, fired)

    def test_off_never_fires(self):
        clock = ItemClock(1.0)
        clock.off = True
        clock.look(now=0.0)
        clock.look(now=5.0)
        self.assertFalse(clock.fired)


def _task(retry=True):
    task = type("Task", (), {"frozen_retry": retry, "failure_retry": None})()
    task.name = "测试"
    task._why = ""
    task.log_warning = mock.Mock()
    task.log_info = mock.Mock()
    return task


class ItemLimitInTheRunTest(unittest.TestCase):
    def test_a_run_past_its_limit_is_not_run_again(self):
        task = _task(retry=True)
        task._item_limit_seconds = 30.0
        calls = []

        def run(t):
            calls.append(1)
            t._item_clock.active = 31.0
            t._item_clock.seen = None
            t._item_clock.look(now=0.0)  # a capture past the limit
            return True

        with (
            mock.patch("src.tasks.recovery.recover_to_home", return_value=True) as home,
            mock.patch.object(base_module, "_escape_when_stuck", return_value=False),
            mock.patch.object(base_module, "stuck_reason", side_effect=lambda _t, exc: str(exc)),
        ):
            self.assertFalse(base_module._run_watched(task, run, (), {}, watched=True))
        self.assertEqual(1, len(calls))
        home.assert_not_called()
        self.assertIn("还没做完", task._why)
        self.assertIsNone(task._item_clock)  # going home afterwards is not cut short

    def test_a_task_that_caught_the_limit_and_failed_is_not_run_again(self):
        task = _task(retry=True)
        task._item_limit_seconds = 30.0
        calls = []

        def run(t):
            calls.append(1)
            t._item_clock.fired_at = 31.0  # fired inside, the task caught it
            return False

        with mock.patch("src.tasks.recovery.recover_to_home", return_value=True) as home:
            self.assertFalse(base_module._run_watched(task, run, (), {}, watched=True))
        self.assertEqual(1, len(calls))
        home.assert_not_called()
        self.assertIn("还没做完", task._why)

    def test_without_a_limit_there_is_no_clock(self):
        task = _task()
        seen = []
        base_module._run_watched(task, lambda t: seen.append(t._item_clock) or True, (), {}, watched=True)
        self.assertEqual([None], seen)

    def test_the_batch_gives_every_item_a_limit(self):
        self.assertEqual(45 * 60, batch_module.item_limit_seconds("活动每日战斗"))
        self.assertEqual(150 * 60, batch_module.item_limit_seconds("每周跑图"))
        self.assertEqual(90 * 60, batch_module.item_limit_seconds("跑商"))
        self.assertEqual(120 * 60, batch_module.item_limit_seconds(batch_module.STEAL_CHILD_KEY))
        keys = {child.config_key for child in batch_module.DAILY_BATCH_CHILDREN}
        for key in batch_module.ITEM_LIMIT_MINUTES_BY_KEY:
            self.assertIn(key, keys)

    def test_the_batch_sets_and_clears_the_limit(self):
        source = open(batch_module.__file__, encoding="utf-8").read()
        self.assertIn("task._item_limit_seconds = item_limit_seconds(child.config_key)", source)
        self.assertIn("task._item_limit_seconds = 0", source)


class HangWatchTest(unittest.TestCase):
    """Inside one OCR call (``hang_watch.ocr_call``) is what counts; the
    watcher never reads other threads' frames (YES-BD2 #131-#135)."""

    def setUp(self):
        hang_watch._entries.clear()
        hang_watch._open_reads.clear()
        self.addCleanup(hang_watch._entries.clear)
        self.addCleanup(hang_watch._open_reads.clear)
        self.task = SimpleNamespace(name="跑商", paused=False, executor=SimpleNamespace(paused=False))
        self.task.log_warning = mock.Mock()
        self.thread_id = threading.get_ident()
        hang_watch._entries[self.thread_id] = hang_watch._Entry(self.task, self.thread_id)

    def _look(self, now):
        with mock.patch("src.tasks.problem_report.note_problem") as note:
            reported = hang_watch.look(now=now)
        return reported, note

    def test_the_same_ocr_call_for_long_is_reported_once(self):
        with hang_watch.ocr_call():
            self._look(0.0)
            reported, _ = self._look(hang_watch.HANG_SECONDS - 1)
            self.assertEqual([], reported)
            reported, note = self._look(hang_watch.HANG_SECONDS + 1)
            self.assertEqual(1, len(reported))
            self.assertIn("读字（OCR）卡住", reported[0])
            self.assertIn("停止", reported[0])
            note.assert_called_once()
            self.assertTrue(self.task.log_warning.call_args.kwargs.get("notify"))
            reported, _ = self._look(hang_watch.HANG_SECONDS * 2)
            self.assertEqual([], reported)  # told once
        self.assertNotIn(self.thread_id, hang_watch._open_reads)

    def test_the_report_carries_the_stuck_threads_stack(self):
        with hang_watch.ocr_call(), mock.patch.object(hang_watch.logger, "warning") as warning:
            self._look(0.0)
            self._look(hang_watch.HANG_SECONDS + 1)
        logged = " ".join(str(call.args[0]) for call in warning.call_args_list)
        self.assertIn("test_the_report_carries_the_stuck_threads_stack", logged)

    def test_new_reads_are_no_hang(self):
        for step in range(30):
            with hang_watch.ocr_call():  # each look lands inside another read
                reported, _ = self._look(step * hang_watch.LOOK_SECONDS)
            self.assertEqual([], reported)

    def test_outside_the_ocr_is_never_reported(self):
        self._look(0.0)
        reported, _ = self._look(hang_watch.HANG_SECONDS * 3)
        self.assertEqual([], reported)

    def test_ocr_on_another_thread_is_not_this_runs(self):
        hang_watch._open_reads[self.thread_id + 1] = 7
        self._look(0.0)
        reported, _ = self._look(hang_watch.HANG_SECONDS * 3)
        self.assertEqual([], reported)

    def test_an_ocr_error_still_leaves_the_call(self):
        with self.assertRaises(RuntimeError), hang_watch.ocr_call():
            raise RuntimeError("ocr broke")
        self.assertNotIn(self.thread_id, hang_watch._open_reads)

    def test_a_paused_run_is_not_reported(self):
        self.task.executor.paused = True
        with hang_watch.ocr_call():
            self._look(0.0)
            reported, _ = self._look(hang_watch.HANG_SECONDS * 3)
        self.assertEqual([], reported)

    def test_the_watched_run_registers_and_leaves(self):
        task = _task()
        seen = []
        base_module._run_watched(
            task, lambda t: seen.append(threading.get_ident() in hang_watch._entries) or True, (), {}, watched=True
        )
        self.assertEqual([True], seen)
        self.assertNotIn(threading.get_ident(), hang_watch._entries)

    def test_every_ocr_read_is_counted(self):
        source = open(base_module.__file__, encoding="utf-8").read()
        self.assertEqual(2, source.count("with hang_watch.ocr_call():"))
        self.assertEqual(2, source.count("super().ocr("))


if __name__ == "__main__":
    unittest.main()
