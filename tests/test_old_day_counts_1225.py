"""The game left open over 08:00 shows yesterday's counts (2K 桌面分身 2026-12-25).

Open since 02:08, at 08:08 it still said 今日剩余相遇 0 and 免费米饭 0/90; after
a new login 3 and 90/90.  一键日常 opens the game again first; an item run on
its own says so instead of being done.
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ok.task.exceptions import TaskDisabledException

from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE, DailyBatchTask
from src.tasks import setup_check
from src.tasks.settle_quick_hunt import CRYSTAL, SLIME, SettleQuickHuntMixin
from src.tasks.trigger import AutoLoginTask as login_module
from src.utils import game_day_login
from src.utils.game_day import GAME_TZ
from tests import test_daily_batch_task as batch_tests
from tests import test_glu_talk as glu_tests
from tests import test_setup_check as setup_tests


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=GAME_TZ).timestamp()


class OldDayCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.logins = Path(folder.name) / "configs" / "game_logins.json"
        patcher = mock.patch.object(game_day_login, "LOGIN_FILE", self.logins)
        patcher.start()
        self.addCleanup(patcher.stop)
        game_day_login.reset()
        self.addCleanup(game_day_login.reset)
        self.opened = (frozenset({7}), at(25, 2, 8))
        self.now = at(25, 8, 8)
        for target, name, value in (
            ("src.utils.game_process", "game_opened", lambda: self.opened),
            ("src.tasks.run_history.time", "time", lambda: self.now),
        ):
            patcher = mock.patch(f"{target}.{name}", side_effect=value)
            patcher.start()
            self.addCleanup(patcher.stop)


class OnOldDayTest(OldDayCase):
    def test_open_since_before_08_00(self):
        self.assertTrue(game_day_login.on_old_day())

    def test_not_before_the_reset_nor_when_opened_after_it(self):
        self.now = at(25, 7, 59)
        self.assertFalse(game_day_login.on_old_day())
        self.now = at(25, 9)
        self.opened = (frozenset({7}), at(25, 8, 1))
        self.assertFalse(game_day_login.on_old_day())

    def test_unknown_or_closed_is_never_old(self):
        for opened in (None, (frozenset(), None), (frozenset({7}), None)):
            with self.subTest(opened=opened):
                self.opened = opened
                self.assertFalse(game_day_login.on_old_day())

    def test_a_login_after_08_00_in_the_same_opening_counts(self):
        game_day_login.note_login(at(25, 7, 59))
        self.assertTrue(game_day_login.on_old_day())
        game_day_login.note_login(at(25, 8, 1))
        self.assertFalse(game_day_login.on_old_day())
        self.now = at(26, 8, 5)  # and open over the next 08:00 again
        self.assertTrue(game_day_login.on_old_day())

    def test_a_login_of_another_opening_does_not_count(self):
        game_day_login.note_login(at(25, 8, 1))
        self.opened = (frozenset({8}), at(25, 3))
        self.assertTrue(game_day_login.on_old_day())


class ToolOpenedAgainTest(OldDayCase):
    """4K 桌面分身 2026-12-26: the game logged in again after 08:00, then the
    tool was closed and opened: it said the game was from before 08:00."""

    def open_the_tool_again(self):
        game_day_login.reset()

    def test_the_login_is_still_known(self):
        game_day_login.note_login(at(25, 8, 1))
        self.open_the_tool_again()
        self.assertFalse(game_day_login.on_old_day())
        self.now = at(26, 8, 5)  # open over the next 08:00
        self.assertTrue(game_day_login.on_old_day())

    def test_a_login_before_08_00_stays_yesterdays(self):
        game_day_login.note_login(at(25, 7, 59))
        self.open_the_tool_again()
        self.assertTrue(game_day_login.on_old_day())

    def test_another_game_with_the_same_pid_is_not_it(self):
        game_day_login.note_login(at(25, 8, 1))
        self.open_the_tool_again()
        self.opened = (frozenset({7}), at(25, 2, 9))
        self.assertTrue(game_day_login.on_old_day())

    def test_the_game_on_the_other_desktop_keeps_its_own(self):
        here, there = self.opened, (frozenset({9}), at(25, 3))
        game_day_login.note_login(at(25, 8, 1))
        self.opened = there
        game_day_login.note_login(at(25, 8, 2))
        self.open_the_tool_again()
        for self.opened in (here, there):
            self.assertFalse(game_day_login.on_old_day())
        for pid in range(20, 30):  # and the file stays small
            self.opened = (frozenset({pid}), at(25, 4))
            game_day_login.note_login(at(25, 8, 3))
        self.assertEqual(game_day_login.LOGINS_KEPT, len(json.loads(self.logins.read_text())))

    def test_a_broken_file_or_no_start_time_changes_nothing(self):
        self.logins.parent.mkdir()
        for text in ("", "{}", "[1, {}]", '[{"pids": [7], "started": "x"}]', "\u0000"):
            self.logins.write_text(text, encoding="utf-8")
            self.assertTrue(game_day_login.on_old_day(), text)
        game_day_login.note_login(at(25, 8, 1))
        self.assertFalse(game_day_login.on_old_day())
        self.opened = (frozenset({7}), None)
        game_day_login.note_login(at(25, 8, 2))
        self.assertFalse(game_day_login.on_old_day())


class AutoLoginNotesTest(OldDayCase):
    def login(self, clicked):
        task = object.__new__(login_module.AutoLoginTask)
        task._title_pressed_at = clicked
        task.scene = None
        with (
            mock.patch.object(login_module, "monotonic", return_value=130.0),
            mock.patch.object(login_module, "wall_time", return_value=at(25, 8, 1)),
        ):
            task.mark_logged_in()

    def test_only_a_login_from_the_title_screen_counts(self):
        self.login(None)  # found already on 主页
        self.assertTrue(game_day_login.on_old_day())
        self.login(100.0)  # pressed 30 s ago, 08:00:30
        self.assertFalse(game_day_login.on_old_day())

    def test_a_popup_cleared_on_an_open_game_is_no_login(self):
        # Codex on #944, 2026-12-25: the game left open over 08:00 with a
        # popup over 主页.  Clearing it starts the wait budget, not a login.
        task = object.__new__(login_module.AutoLoginTask)
        task._login_clicked_at = task._title_pressed_at = None
        task._last_clear_click_at, task._state, task.scene = 0.0, "waiting", None
        task._field_shown = lambda: False
        task._set_stage = task._set_action = lambda *_a: None
        task.close_popup_or_tap_blank = lambda *_a: "popup"
        with (
            mock.patch.object(login_module, "monotonic", return_value=130.0),
            mock.patch.object(login_module, "wall_time", return_value=at(25, 8, 8)),
        ):
            task._clear_home_popup(0.3)
            self.assertEqual(130.0, task._login_clicked_at)  # the budget still ends the clearing
            task.mark_logged_in()
        self.assertTrue(game_day_login.on_old_day())

    def test_a_login_press_on_the_title_is_one(self):
        task = object.__new__(login_module.AutoLoginTask)
        task.scene = None
        with (
            mock.patch.object(login_module, "monotonic", return_value=130.0),
            mock.patch.object(login_module, "wall_time", return_value=at(25, 8, 8)),
        ):
            task._enter_login_wait()
            task.mark_logged_in()
        self.assertFalse(game_day_login.on_old_day())

    def test_a_login_pressed_before_08_00_is_yesterdays(self):
        self.login(10.0)  # pressed 2 minutes ago, 07:59
        self.assertTrue(game_day_login.on_old_day())


class BatchReopensTest(OldDayCase):
    def setUp(self):
        super().setUp()
        self.game = {"running": True}
        self.order = []
        for target, name, value in (
            ("src.utils.game_process", "game_running", lambda: self.game["running"]),
            ("src.utils.game_process", "close_game", self.close),
        ):
            patcher = mock.patch(f"{target}.{name}", side_effect=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.closes = True
        self.sleep = self.replace("sleep", lambda *_a, **_k: self.order.append("wait"))
        self.replace("_open_game", lambda: self.order.append("open"))
        schedule = mock.Mock()
        schedule.is_due.return_value = True
        store = mock.patch("src.tasks.scheduler.default_store", return_value=schedule)
        store.start()
        self.addCleanup(store.stop)

    def replace(self, name, value):
        patcher = mock.patch.object(DailyBatchTask, name, side_effect=value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def close(self, *_args):
        self.order.append("close")
        return self.closes

    def batch(self):
        return batch_tests.CrashRestartTest._batch(self, crash_in_run=False)

    ALL = [("first", True), ("crash", True), ("later", True)]

    def test_reopens_first_and_runs_after_the_login(self):
        task, calls, login = self.batch()
        task.request_run_mode(RUN_MODE_INCOMPLETE)

        self.assertTrue(DailyBatchTask.run(task))

        self.assertEqual(["wait"] * 10 + ["close", "open"], self.order)
        self.assertEqual([], calls)
        self.assertTrue(task._start_after_login)
        self.assertTrue(login._enabled)
        self.assertFalse(login._finished)
        # Not a run yet: nothing says 失败, and the mode picked is kept.
        self.assertNotIn("失败", task.info["状态"])
        self.assertEqual(RUN_MODE_INCOMPLETE, task._requested_run_mode)

        login._finished = True
        task._start_after_login = False
        self.opened = (frozenset({9}), at(25, 8, 9))
        self.now = at(25, 8, 11)
        self.order.clear()
        DailyBatchTask.run(task)
        self.assertEqual(self.ALL, calls)
        self.assertNotIn("close", self.order)

    def test_a_game_opened_today_is_left_alone(self):
        self.opened = (frozenset({7}), at(25, 8, 1))
        task, calls, _login = self.batch()
        DailyBatchTask.run(task)
        self.assertEqual(self.ALL, calls)
        self.assertEqual([], self.order)

    def test_stop_in_the_countdown_closes_nothing_and_is_not_asked_again(self):
        task, calls, _login = self.batch()
        task._start_after_login = False
        self.sleep.side_effect = TaskDisabledException()
        with self.assertRaises(TaskDisabledException):
            DailyBatchTask.run(task)
        self.assertEqual(([], []), (self.order, calls))
        self.assertFalse(task._start_after_login)

        self.sleep.side_effect = None
        DailyBatchTask.run(task)
        self.assertEqual(self.ALL, calls)
        self.assertNotIn("close", self.order)

    def test_a_game_that_will_not_close_runs_as_it_is(self):
        self.closes = False
        task, calls, login = self.batch()
        DailyBatchTask.run(task)
        self.assertEqual(self.ALL, calls)
        self.assertNotIn("open", self.order)
        self.assertTrue(login._finished)

    def test_the_run_after_a_crash_is_not_held_again(self):
        task, calls, _login = self.batch()
        task._resuming_after_crash = True
        DailyBatchTask.run(task)
        self.assertEqual(self.ALL, calls)


class SingleItemsTest(OldDayCase):
    def test_quick_hunt_zero_is_not_a_result(self):
        for old, wanted in ((True, None), (False, 0)):
            for row, resource in ((SLIME, "米饭"), (CRYSTAL, "火把")):
                with self.subTest(old=old, row=row.label):
                    self.now = at(25, 8, 8) if old else at(25, 7)
                    whys = []
                    task = SimpleNamespace(
                        _settle_row_count=lambda _y: 0,
                        press_and_confirm=lambda *_a, **_k: False,
                        _status_set=lambda *_a: None,
                        log_info=lambda *_a: None,
                        _note_why=whys.append,
                    )
                    self.assertEqual(wanted, SettleQuickHuntMixin._settle_hunt_max(task, row, 300))
                    self.assertEqual(old, bool(whys))
                    if old:
                        self.assertIn(resource, whys[0])
                        self.assertIn("8 点前", whys[0])


class RunOnItsOwnTest(OldDayCase):
    def warnings(self, alone=True):
        task = setup_tests.SingleTaskTest._task(None, alone)
        task.name = "跑商"
        said = []
        task.log_warning = lambda message, notify=False: said.append((message, notify))
        with mock.patch.object(setup_check, "look", lambda _task: ""):
            self.assertTrue(task.run())
        self.assertEqual(1, task.ran)
        return said

    def test_says_to_open_the_game_again_and_still_runs(self):
        ((message, notify),) = self.warnings()
        self.assertIn("关掉游戏重开", message)
        self.assertTrue(notify)

    def test_quiet_as_a_child_of_the_daily_or_on_a_new_day(self):
        self.assertEqual([], self.warnings(alone=False))
        self.opened = (frozenset({7}), at(25, 8, 1))
        self.assertEqual([], self.warnings())


class GluTalkZeroTest(OldDayCase):
    def run_glu(self, left):
        case = glu_tests.FlowTest("run_task")
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case.run_task(glu_tests.Game(case.clock, left=left, episodes=9))

    def test_zero_left_on_an_old_day_is_not_done(self):
        task, result = self.run_glu(0)
        self.assertFalse(result)
        self.assertIn("8 点前", task._why)

    def test_zero_left_today_is_done(self):
        self.opened = (frozenset({7}), at(25, 8, 1))
        self.assertTrue(self.run_glu(0)[1])

    def test_meetings_done_in_this_run_are_done(self):
        self.assertTrue(self.run_glu(1)[1])


if __name__ == "__main__":
    unittest.main()
