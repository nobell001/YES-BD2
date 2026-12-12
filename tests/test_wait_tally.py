"""Leo 2026-12-12 「1234可以改」 (優化 4): before any fixed wait changes,
measure them.  Every task sleep is counted for the place in the tool's code
that asked for it; each daily task's run logs one line; nothing else about
the run changes."""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base_module
from src.tasks import failure_reason
from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils import wait_tally


def _frame(path, line, name="f", back=None):
    return SimpleNamespace(f_code=SimpleNamespace(co_filename=path, co_name=name), f_lineno=line, f_back=back)


class PlaceTest(unittest.TestCase):
    def test_a_press_helper_names_who_called_it(self):
        caller = _frame("C:/yes-bd2/src/tasks/map_trade/navigator.py", 2210, "go")
        helper = _frame("C:/yes-bd2/src/tasks/BaseBD2Task.py", 1300, "operate_click", caller)
        ok_click = _frame("C:/py/site-packages/ok/task/task.py", 173, "click", helper)
        self.assertEqual("navigator.py:2210", wait_tally.place(ok_click))

    def test_a_shared_helper_and_its_caller(self):
        caller = _frame("C:/yes-bd2/src/tasks/MapTradeTask.py", 90, "run")
        vision = _frame("C:/yes-bd2/src/tasks/map_trade/vision.py", 1360, "click_ocr", caller)
        self.assertEqual("vision.py:1360 ← MapTradeTask.py:90", wait_tally.place(vision))

    def test_the_players_mouse_wait_is_not_counted(self):
        caller = _frame("C:/yes-bd2/src/tasks/MapTradeTask.py", 90, "run")
        wait = _frame("C:/yes-bd2/src/tasks/BaseBD2Task.py", 1360, "_wait_player_mouse", caller)
        self.assertIsNone(wait_tally.place(wait))


class TallyTest(unittest.TestCase):
    def setUp(self):
        wait_tally.end()
        self.addCleanup(wait_tally.end)

    def test_nothing_is_counted_outside_a_run(self):
        wait_tally.note(1.0, _frame("C:/x/src/tasks/a.py", 1))
        self.assertIsNone(wait_tally.end())

    def test_counts_and_sums_by_place(self):
        wait_tally.begin()
        here = _frame("C:/x/src/tasks/a.py", 1)
        there = _frame("C:/x/src/tasks/b.py", 2)
        for _ in range(3):
            wait_tally.note(1.0, here)
        wait_tally.note(0.5, there)
        wait_tally.note(0, there)  # a zero sleep is no wait
        tally = wait_tally.end()
        self.assertEqual([3, 3.0], tally["a.py:1"])
        self.assertEqual([1, 0.5], tally["b.py:2"])
        line = wait_tally.summary(tally)
        self.assertIn("固定等待共 3.5 秒（4 次）", line)
        self.assertLess(line.index("a.py:1"), line.index("b.py:2"))  # the most first

    def test_an_empty_run_says_zero(self):
        self.assertEqual("固定等待共 0 秒。", wait_tally.summary({}))


class _Task(BaseBD2Task):
    @property
    def executor(self):
        return None


class SleepIsCountedTest(unittest.TestCase):
    def setUp(self):
        wait_tally.end()
        self.addCleanup(wait_tally.end)

    def test_a_task_sleep_is_counted_and_still_sleeps(self):
        task = object.__new__(_Task)
        with (
            mock.patch.object(base_module.BaseTask, "sleep") as ok_sleep,
            mock.patch.object(wait_tally, "note") as note,
        ):
            task.sleep(0.8)
        ok_sleep.assert_called_once_with(0.8)
        seconds, frame = note.call_args.args
        self.assertEqual(0.8, seconds)
        self.assertEqual("test_a_task_sleep_is_counted_and_still_sleeps", frame.f_code.co_name)  # who asked

    def test_a_watched_run_logs_one_line_and_returns_as_before(self):
        task = SimpleNamespace(name="测试")
        with (
            mock.patch.object(base_module, "_run_watched", return_value=False) as watched,
            mock.patch.object(base_module.logger, "info") as info,
        ):
            self.assertFalse(base_module._run_tallied(task, None, (), {}, False, True))
        watched.assert_called_once()
        self.assertIn("测试：固定等待共", info.call_args.args[0])

    def test_an_unwatched_run_logs_nothing(self):
        with (
            mock.patch.object(base_module, "_run_watched", return_value=True),
            mock.patch.object(base_module.logger, "info") as info,
        ):
            base_module._run_tallied(SimpleNamespace(name="x"), None, (), {}, False, False)
        info.assert_not_called()

    def test_the_tally_line_is_never_a_failure_reason(self):
        self.assertTrue(failure_reason._HOUSEKEEPING.match("固定等待共 3.5 秒（4 次）；最多：a.py:1"))


if __name__ == "__main__":
    unittest.main()
