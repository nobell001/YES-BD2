import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.config import config
from src.tasks import run_report, scheduler, weekly_ticks
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.DailyBatchTask import (
    CLOSE_GAME_AFTER_FAIL_FAILED_NOTE,
    CLOSE_GAME_AFTER_FAIL_NOTE,
    CLOSE_GAME_FAILED_NOTE,
    CLOSE_GAME_KEY,
    CLOSE_GAME_NOTE,
    CLOSE_GAME_WHEN_KEY,
    CLOSE_WHEN_ALWAYS,
    CLOSE_WHEN_CLEAN,
    RUN_MODE_ALL,
    RUN_MODE_INCOMPLETE,
    SHUTDOWN_COUNTDOWN_SECONDS,
    DailyBatchChild,
    DailyBatchTask,
)
from src.tasks.MapCollectionTask import MapCollectionTask
from src.tasks.run_history import BEIJING_TZ, RunHistoryStore, set_default_store
from src.tasks.task_notifications import log_task_completion

_report_dir = None
_TICKS = mock.patch.object(
    weekly_ticks, "STATE_FILE", Path(tempfile.mkdtemp()) / "weekly_ticks.json"
)


# Nothing here may touch the real machine: a batch that ends with 「关闭游戏」
# (a scheduled slot's own settings say so) pressed Alt+F4 on the player's open
# game (live 2026-12-05: two scheduled-slot tests closed Leo's BD2).  A test
# that checks these calls patches them itself, over these.
from src.tasks.DailyBatchTask import _schedule_system_shutdown as _REAL_SCHEDULE_SHUTDOWN  # noqa: E402

_REAL_WORLD = (
    mock.patch("src.utils.game_process.close_game", return_value=True),
    mock.patch("src.utils.clone_desktop.end_from_inside", return_value=True),
    mock.patch("src.tasks.DailyBatchTask._schedule_system_shutdown", return_value=False),
)


def setUpModule():
    # Batches save a run report; keep it out of the real configs folder.
    global _report_dir
    _report_dir = tempfile.TemporaryDirectory()
    run_report.set_report_file(f"{_report_dir.name}/run_reports.json")
    # 周常 ticks too.
    _TICKS.start()
    for patch in _REAL_WORLD:
        patch.start()


def tearDownModule():
    for patch in reversed(_REAL_WORLD):
        patch.stop()
    run_report.set_report_file(None)
    _TICKS.stop()
    _report_dir.cleanup()


def _beijing_ts(year, month, day, hour, minute=0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=BEIJING_TZ).timestamp()


class _ChildTask:
    def __init__(self, name, calls, result=True):
        self.name = name
        self.calls = calls
        self.result = result
        self.config = {"保留配置": 1}

    def info_clear(self):
        pass

    def run(self):
        self.calls.append((self.name, True))  # ran
        return self.result


class RealWorldGuardTest(unittest.TestCase):
    def test_no_batch_here_can_close_the_real_game(self):
        from src.tasks import DailyBatchTask as batch_module
        from src.utils import clone_desktop, game_process

        self.assertIsInstance(game_process.close_game, mock.Mock)
        self.assertIsInstance(clone_desktop.end_from_inside, mock.Mock)
        self.assertIsInstance(batch_module._schedule_system_shutdown, mock.Mock)
        # DailyBatchTask calls them through the modules, so the guard holds.
        self.assertIs(batch_module.game_process, game_process)


class DailyBatchTaskTest(unittest.TestCase):
    def make_task(self, children, child_specs, task_config):
        task = object.__new__(DailyBatchTask)
        task.child_tasks = child_specs
        task.config = task_config
        task.info = {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda *_args, **_kwargs: None
        task.log_warning = lambda *_args, **_kwargs: None
        task.log_error = lambda *_args, **_kwargs: None
        resets = []
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: children.get(cls),
            reset_scene=lambda **kwargs: resets.append(kwargs),
        )
        return task, resets

    def test_registered_before_the_other_daily_tasks(self):
        self.assertEqual(
            ["src.tasks.DailyBatchTask", "DailyBatchTask"],
            config["onetime_tasks"][0],
        )

    def test_config_lists_every_child_including_weekly_map_collection(self):
        executor = SimpleNamespace(scene=None)
        task = DailyBatchTask(executor, SimpleNamespace())
        expected = [
            # Leo 2026-12-03 「每日結算先好了 而且你怎麼又把爛裝分解排在抽抽樂
            # 前面」: the 每日结算 card first, its gear there for 爛装 later;
            # its 任务奖励 waits for the end so every mission is claimed.
            # Leo 12-03 「點一鍵進行 也會抽抽樂 所以抽抽樂也可以移除了」: no
            # 免费抽抽乐 item, 快速狩猎's 一键进行 does it.
            "快速狩猎",
            # 2026-12-03 game update: 每日结算's 游戏内容奖励 gives the
            # 女神像 reward, so the square walk left the daily run; 一键进行
            # does 收菜/常客 too (Leo 「公會酒館 常客 已經可以都拿掉了」):
            # 公会签到 only, no 常客圣石 item.
            "公会、小屋、酒馆",
            "自动PVP",
            "活动每日战斗",
            # Leo 2026-10-21: 恶魔城 救赎之塔 快速战斗.
            "救赎之塔",
            # Leo 2026-10-09: the 周常 run in 一键日常, skipped once done this week.
            # 2026-12-03 game update: 浏览街机菜单 and 小屋增加人气 are no longer
            # weekly missions, so both are gone.
            "末日之书",
            "爛装强化分解",
            # Leo 2026-12-03 「現在不需要每日精煉了」 took it out; 12-04
            # 「然後把每日煉製加回來」: back after 爛装.
            "每日精炼一次",
            "制作装备",
            "亲密度谈心",
            # Leo 2026-12-22: 3 free 相遇 a day, all characters together.
            "格鲁Talk",
            "跑商",
            "领取任务奖励",
            "领取通行证",
            # Leo 2026-12-20: the daily free 钻石礼包 in 付费商店, before the
            # mail (a purchase lands in 商品邮箱).
            "领取免费钻石",
            "领取邮件",
            # Leo 2026-10-03: the red-badged 活动 pages, after the mail.
            "领取活动奖励",
            # User 2026-09-28: collection runs daily until the week is done;
            # 2026-10-03: as the very last item, after the mail.
            # Leo 2026-12-03: the 人气投票 tickets (about 28 days), after
            # the daily items, before the long map run.
            "领取人气投票",
            "每周跑图",
            # Leo 2026-12-07 「偷竊應該也做成小卡片排在跑圖後面」.
            "偷窃",
        ]
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN

        self.assertEqual(expected, [c.config_key for c in DAILY_BATCH_CHILDREN])
        self.assertTrue(all(task.default_config[key] for key in expected))

    def test_weekly_map_collection_card_is_shown_in_the_daily_group(self):
        executor = SimpleNamespace(scene=None)
        for debug in (False, True):
            with self.subTest(debug=debug):
                task = MapCollectionTask(executor, SimpleNamespace(debug=debug))
                self.assertTrue(task.visible)
                self.assertEqual("日常/周常", task.group_name)
        self.assertIn(
            ["src.tasks.MapCollectionTask", "MapCollectionTask"],
            config["onetime_tasks"],
        )

    def test_runs_enabled_children_in_order_and_restores_their_configs(self):
        class First:
            pass

        class Second:
            pass

        calls = []
        first = _ChildTask("first", calls)
        second = _ChildTask("second", calls)
        original_first_config = first.config
        original_second_config = second.config
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "第一项": True, "第二项": True},
        )

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([("first", True), ("second", True)], calls)
        self.assertIs(original_first_config, first.config)
        self.assertIs(original_second_config, second.config)
        self.assertEqual(2, len(resets))

    def test_the_old_allow_switch_off_never_ends_the_run_with_nothing_done(self):
        # Player 2026-11-05: 「点击一键完成日常后直接显示完毕」 across restarts,
        # the 桌面分身 and an older version; single tasks ran.  The saved
        # 「允许一键运行」 (启用) was off: run() returned at once.
        class First:
            pass

        calls = []
        task, _resets = self.make_task(
            {First: _ChildTask("first", calls)},
            (DailyBatchChild("第一项", First),),
            {"启用": False, "第一项": True},
        )

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([("first", True)], calls)

    def test_the_allow_switch_is_gone(self):
        # Leo 2026-11-05 「直接移除他」.
        task = DailyBatchTask(SimpleNamespace(scene=None), SimpleNamespace())
        self.assertNotIn("启用", task.default_config)
        self.assertNotIn("启用", task.config_type)

    def _scheduled_run_stays_off_the_pc(self):
        """A scheduled run reads 定时启动's own 做完关闭游戏 / 做完关机 (关闭游戏
        is on by default): never the saved file of the PC running the tests,
        never its real game (2026-12-05: this closed Leo's open game)."""
        from src.utils import scheduled_start

        for patch in (
            mock.patch.object(scheduled_start, "load", return_value=scheduled_start.Settings()),
            mock.patch("src.tasks.DailyBatchTask.game_process.close_game", return_value=True),
            mock.patch("src.tasks.DailyBatchTask._schedule_system_shutdown", return_value=False),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_scheduled_slots_own_items_run_and_the_ticks_stay(self):
        # Leo 2026-10-29 「也要選擇該時段進行的任務」.
        from src.utils import scheduled_start

        class First:
            pass

        class Second:
            pass

        calls = []
        specs = (DailyBatchChild("第一项", First), DailyBatchChild("第二项", Second))
        ticks = {"启用": True, "第一项": True, "第二项": False}
        task, _resets = self.make_task(
            {First: _ChildTask("first", calls), Second: _ChildTask("second", calls)},
            specs,
            dict(ticks),
        )
        self._scheduled_run_stays_off_the_pc()
        self.addCleanup(scheduled_start.mark_run_pending, False)
        scheduled_start.mark_run_pending(tasks=["第二项"])
        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([("second", True)], calls)
        self.assertEqual(ticks, task.config)
        # The next run (by the player) goes by the ticks again.
        calls.clear()
        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([("first", True)], calls)

    def test_a_scheduled_slots_own_settings_apply_to_that_run_only(self):
        # Leo 2026-10-29 「鏡中之戰也可以選倍數那些」.
        from src.utils import scheduled_start

        class First:
            pass

        seen = []
        child = _ChildTask("first", [])
        child.run = lambda: seen.append(child.config.get("保留配置")) or True
        task, _resets = self.make_task(
            {First: child}, (DailyBatchChild("第一项", First),), {"启用": True, "第一项": True}
        )
        self._scheduled_run_stays_off_the_pc()
        self.addCleanup(scheduled_start.mark_run_pending, False)
        scheduled_start.mark_run_pending(settings={"第一项": {"保留配置": 3}})
        self.assertTrue(DailyBatchTask.run(task))
        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([3, 1], seen)
        self.assertEqual(1, child.config["保留配置"])

    def test_progress_is_published_after_each_child(self):
        class First:
            pass

        class Second:
            pass

        first = _ChildTask("first", [])
        second = _ChildTask("second", [])
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "第一项": True, "第二项": True},
        )
        observed = []
        original_run = second.run

        def second_run():
            # By the time the second child runs, the first must already be
            # published so the run panel can paint its live segments.
            observed.append(task.info.get("完成"))
            return original_run()

        second.run = second_run

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual(["第一项"], observed)
        self.assertEqual("第一项、第二项", task.info.get("完成"))

    def test_failure_stops_later_children_and_disabled_switch_is_skipped(self):
        class Skipped:
            pass

        class Failed:
            pass

        class Later:
            pass

        calls = []
        skipped = _ChildTask("skipped", calls)
        failed = _ChildTask("failed", calls, result=False)
        later = _ChildTask("later", calls)
        specs = (
            DailyBatchChild("关闭项", Skipped),
            DailyBatchChild("失败项", Failed),
            DailyBatchChild("后续项", Later),
        )
        task, _resets = self.make_task(
            {Skipped: skipped, Failed: failed, Later: later},
            specs,
            {"启用": True, "关闭项": False, "失败项": True, "后续项": True},
        )

        self.assertFalse(DailyBatchTask.run(task))
        self.assertEqual([("failed", True)], calls)

    def test_children_cut_off_by_an_abort_wait_out_the_failure_backoff(self):
        # Without this the auto-scheduler relaunched the aborted batch 8 s
        # later onto the same stuck screen (review 2026-09-26).
        class Failed:
            pass

        class Later:
            pass

        calls = []
        task, _resets = self.make_task(
            {Failed: _ChildTask("failed", calls, result=False), Later: _ChildTask("later", calls)},
            (DailyBatchChild("失败项", Failed), DailyBatchChild("后续项", Later)),
            {"启用": True, "失败项": True, "后续项": True, "失败后继续": False},
        )
        schedule = mock.Mock()
        with mock.patch("src.tasks.scheduler.default_store", return_value=schedule):
            self.assertFalse(DailyBatchTask.run(task))
        self.assertEqual([("failed", True)], calls)
        schedule.delay_after_run.assert_any_call("later", ok=False)
        self.assertIn("失败项", task._child_finished)

    def test_release_after_login_keeps_the_remaining_only_mode(self):
        task = object.__new__(DailyBatchTask)
        task._start_after_login = True
        task.log_info = lambda *_a, **_k: None
        task.request_run_mode(RUN_MODE_INCOMPLETE)
        task._requested_run_mode_deadline = 0.0  # login took longer than the TTL
        executor = SimpleNamespace(
            get_task_by_class=lambda cls: task, enqueue_onetime_task=lambda t: True
        )
        self.assertTrue(DailyBatchTask.release_after_login(executor))
        self.assertEqual(RUN_MODE_INCOMPLETE, DailyBatchTask._take_run_mode(task, None))

    def _failing_middle_batch(self, batch_config):
        class Failed:
            pass

        class Later:
            pass

        calls = []
        specs = (DailyBatchChild("失败项", Failed), DailyBatchChild("后续项", Later))
        task, _resets = self.make_task(
            {Failed: _ChildTask("failed", calls, result=False), Later: _ChildTask("later", calls)},
            specs,
            {"启用": True, "失败项": True, "后续项": True, **batch_config},
        )
        return task, calls

    def test_failure_continues_after_recovering_home(self):
        task, calls = self._failing_middle_batch({})
        with mock.patch.object(DailyBatchTask, "_recover_home", return_value=True) as recover:
            self.assertFalse(DailyBatchTask.run(task))
        recover.assert_called_once()
        self.assertEqual([("failed", True), ("later", True)], calls)
        self.assertEqual("失败项", task.info.get("失败"))
        self.assertEqual("后续项", task.info.get("完成"))
        # It ran to the end: not "中止" (users read that as broken).
        self.assertIn("完成（1项失败）", task.info.get("状态"))

    def test_stop_keeps_children_done_before_it_so_continue_skips_them(self):
        from ok.task.exceptions import TaskDisabledException

        self._ended_halfway(TaskDisabledException)

    def test_closing_the_tool_halfway_is_the_same_as_stop(self):
        # YES-BD2 #209: ok-script leaves the run by sys.exit(0) then.
        self._ended_halfway(SystemExit)

    def _ended_halfway(self, ending):
        # Leo 2026-10-06: stopped during 抽抽乐, 继续 must not redo the
        # children already done.  ok-script sends no task_done on Stop, so
        # the batch records them itself.

        class First:
            pass

        class Gacha:
            pass

        class Later:
            pass

        class _StoppedChild(_ChildTask):
            def run(self):
                super().run()
                raise ending()

        calls = []
        stopped = _StoppedChild("gacha", calls)
        task, _resets = self.make_task(
            {First: _ChildTask("first", calls), Gacha: stopped, Later: _ChildTask("later", calls)},
            (
                DailyBatchChild("前面", First),
                DailyBatchChild("抽抽乐", Gacha),
                DailyBatchChild("后面", Later),
            ),
            {"启用": True, "前面": True, "抽抽乐": True, "后面": True},
        )
        schedule = mock.Mock()
        schedule.is_due.return_value = True
        with tempfile.TemporaryDirectory() as folder:
            store = RunHistoryStore(f"{folder}/history.json")
            set_default_store(store)
            try:
                with mock.patch("src.tasks.scheduler.default_store", return_value=schedule):
                    with self.assertRaises(ending):
                        DailyBatchTask.run(task, RUN_MODE_ALL)
                    reloaded = RunHistoryStore(store.path)
                    self.assertTrue(reloaded.is_completed_today("first"))
                    self.assertIsNone(reloaded.last_run("gacha"))
                    self.assertIsNone(reloaded.last_run("later"))
                    # The batch itself did not finish.
                    self.assertIsNone(reloaded.last_run("一键完成日常"))
                    saved = run_report.load("一键完成日常")
                    self.assertEqual(run_report.ENDED_STOPPED, saved["ended"])

                    calls.clear()
                    stopped.run = lambda: _ChildTask.run(stopped)
                    self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                set_default_store(None)
        self.assertEqual([("gacha", True), ("later", True)], calls)

    def test_weekly_batch_skips_children_done_this_week(self):
        from src.tasks.DailyBatchTask import WeeklyBatchTask

        class Done:
            pass

        class Pending:
            pass

        calls = []
        done = _ChildTask("done", calls)
        pending = _ChildTask("pending", calls)
        task, _resets = self.make_task(
            {Done: done, Pending: pending},
            (DailyBatchChild("已完成", Done), DailyBatchChild("未完成", Pending)),
            {"启用": True, "已完成": True, "未完成": True},
        )
        task.__class__ = WeeklyBatchTask
        history = mock.Mock()
        history.is_completed_this_week.side_effect = lambda name: name == "done"
        history.is_completed_today.return_value = False
        schedule = mock.Mock()
        schedule.is_due.return_value = True
        with (
            mock.patch("src.tasks.run_history.default_store", return_value=history),
            mock.patch("src.tasks.scheduler.default_store", return_value=schedule),
        ):
            self.assertTrue(WeeklyBatchTask.run(task, RUN_MODE_INCOMPLETE))
        self.assertEqual([("pending", True)], calls)
        history.is_completed_today.assert_not_called()
        self.assertEqual("一键完成周常", WeeklyBatchTask.batch_label)
        self.assertNotIsInstance(task, DailyBatchTask)

    def test_weekly_full_run_redoes_children_done_this_week(self):
        # User 2026-09-27: clicking again means doing it again.
        from src.tasks.DailyBatchTask import RUN_MODE_ALL, WeeklyBatchTask

        class Done:
            pass

        class Pending:
            pass

        calls = []
        task, _resets = self.make_task(
            {Done: _ChildTask("done", calls), Pending: _ChildTask("pending", calls)},
            (DailyBatchChild("已完成", Done), DailyBatchChild("未完成", Pending)),
            {"启用": True, "已完成": True, "未完成": True},
        )
        task.__class__ = WeeklyBatchTask
        history = mock.Mock()
        history.is_completed_this_week.side_effect = lambda name: name == "done"
        with (
            mock.patch("src.tasks.run_history.default_store", return_value=history),
            mock.patch("src.tasks.scheduler.default_store"),
        ):
            self.assertTrue(WeeklyBatchTask.run(task, RUN_MODE_ALL))
        self.assertEqual([("done", True), ("pending", True)], calls)

    def _weekly_batch(self, calls, ticks):
        class Daily:
            pass

        class WeekDone:
            pass

        class WeekPending:
            pass

        return self.make_task(
            {
                Daily: _ChildTask("daily", calls),
                WeekDone: _ChildTask("week-done", calls),
                WeekPending: _ChildTask("week-pending", calls),
            },
            (
                DailyBatchChild("日常", Daily),
                DailyBatchChild("做完的周常", WeekDone, weekly=True),
                DailyBatchChild("没做的周常", WeekPending, weekly=True),
            ),
            {"启用": True, "日常": True, **ticks},
        )[0]

    def _run_with_week_done(self, task, done_at=None):
        from src.tasks.run_history import week_start_ts

        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunHistoryStore(f"{temp_dir}/history.json")
            store.record_task_done(
                SimpleNamespace(name="week-done", start_time=0, info={"状态": "完成。"}),
                finished=done_at or week_start_ts() + 1,
            )
            set_default_store(store)
            try:
                with mock.patch("src.tasks.scheduler.default_store"):
                    self.assertTrue(DailyBatchTask.run(task, RUN_MODE_ALL))
            finally:
                set_default_store(None)

    def test_weekly_child_done_this_week_loses_its_tick(self):
        # Leo 2026-10-09: 一键日常 runs the ticked 周常; one done this week has
        # its tick taken away (so it is not run), and one that runs now too.
        weekly_ticks.STATE_FILE.unlink(missing_ok=True)
        calls = []
        task = self._weekly_batch(calls, {"做完的周常": True, "没做的周常": True})
        self._run_with_week_done(task)
        self.assertEqual([("daily", True), ("week-pending", True)], calls)
        self.assertIs(False, task.config["做完的周常"])
        self.assertIs(False, task.config["没做的周常"])
        self.assertIs(True, task.config["日常"])

    def test_weekly_child_ticked_again_by_the_player_runs_again(self):
        # Leo 2026-10-09: ticking it again (to test) runs it again this week.
        weekly_ticks.STATE_FILE.unlink(missing_ok=True)
        calls = []
        task = self._weekly_batch(calls, {"做完的周常": True, "没做的周常": False})
        self._run_with_week_done(task)
        self.assertIs(False, task.config["做完的周常"])
        weekly_ticks.ticked_by_player("做完的周常", True)  # as the list does
        task.config["做完的周常"] = True
        calls.clear()
        self._run_with_week_done(task)
        self.assertEqual([("daily", True), ("week-done", True)], calls)
        self.assertIs(False, task.config["做完的周常"])
        self.assertIs(False, task.config["没做的周常"])  # the player's own untick stays

    def test_shutdown_counts_weekly_child_done_earlier_this_week(self):
        from src.tasks.run_history import week_start_ts

        class Daily:
            pass

        class Week:
            pass

        task, _resets = self.make_task(
            {Daily: _ChildTask("daily", []), Week: _ChildTask("week", [])},
            (DailyBatchChild("日常", Daily), DailyBatchChild("周常", Week, weekly=True)),
            {"启用": True, "完成日常后自动关机": True, "日常": True, "周常": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunHistoryStore(f"{temp_dir}/history.json")
            store.record_task_done(
                SimpleNamespace(name="week", start_time=0, info={"状态": "完成。"}),
                finished=week_start_ts() + 1,
            )
            set_default_store(store)
            try:
                with mock.patch(
                    "src.tasks.DailyBatchTask._schedule_system_shutdown"
                ) as shutdown:
                    self.assertTrue(DailyBatchTask.run(task, RUN_MODE_ALL))
            finally:
                set_default_store(None)
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_weekly_switches_carry_over_from_the_old_weekly_batch(self):
        import json
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            (folder / "WeeklyBatchTask.json").write_text(
                json.dumps({"末日之书": False, "制作装备": True}), encoding="utf-8"
            )
            with (
                mock.patch(
                    "src.tasks.DailyBatchTask._config_file",
                    side_effect=lambda name: folder / f"{name}.json",
                ),
                mock.patch("ok.util.config.Config.config_folder", temp_dir),
            ):
                task = DailyBatchTask(SimpleNamespace(scene=None), SimpleNamespace())
                task.load_config()
            self.assertFalse(task.config["末日之书"])
            self.assertTrue(task.config["制作装备"])
            self.assertFalse(task.config["打开工具时自动开始"])

    def test_child_lookup_matches_the_exact_class_not_a_subclass(self):
        class Refine:
            pass

        class Junk(Refine):
            pass

        junk, refine = Junk(), Refine()
        task = object.__new__(DailyBatchTask)
        # The subclass is registered first: isinstance would return it.
        task._executor = SimpleNamespace(
            onetime_tasks=[junk, refine], trigger_tasks=[], get_task_by_class=None
        )
        self.assertIs(refine, DailyBatchTask._child_task(task, Refine))
        self.assertIs(junk, DailyBatchTask._child_task(task, Junk))

    def test_failure_stops_when_home_not_recovered_or_switch_off(self):
        task, calls = self._failing_middle_batch({})
        with mock.patch.object(DailyBatchTask, "_recover_home", return_value=False):
            self.assertFalse(DailyBatchTask.run(task))
        self.assertEqual([("failed", True)], calls)

        task, calls = self._failing_middle_batch({"失败后继续": False})
        with mock.patch.object(DailyBatchTask, "_recover_home", return_value=True) as recover:
            self.assertFalse(DailyBatchTask.run(task))
        recover.assert_not_called()
        self.assertEqual([("failed", True)], calls)
        self.assertIn("中止", task.info.get("状态"))

    def test_child_completion_is_silent_and_batch_emits_one_overview(self):
        class NotifyingChild:
            pass

        notifications = []
        child = _ChildTask("child", [])
        child.log_info = lambda message, notify=False: notifications.append(
            ("child", message, notify)
        )

        def run_child():
            log_task_completion(child, "子任务完成。")
            return True

        child.run = run_child
        specs = (DailyBatchChild("子任务", NotifyingChild),)
        task, _resets = self.make_task(
            {NotifyingChild: child},
            specs,
            {"启用": True, "子任务": True},
        )
        task.log_info = lambda message, notify=False: notifications.append(
            ("batch", message, notify)
        )

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual(
            [
                ("batch", "一键完成日常：开始 子任务。", False),
                ("child", "子任务完成。", False),
                ("batch", "一键完成日常：子任务 完成。", False),
                ("batch", "一键完成日常完成：已执行 1 项，跳过 0 项。", True),
            ],
            notifications,
        )
        self.assertFalse(
            hasattr(child, "_completion_notification_suppression_depth")
        )

    def test_child_that_found_its_chore_already_done_is_listed_as_skipped(self):
        # Leo 2026-10-28: the wish made by hand earlier → 「應該判定已跳過 已完成就好」.
        class Goddess:
            pass

        notifications = []
        child = _ChildTask("goddess", [])
        child.done_already_note = "上一次留下的"

        def run_child():
            self.assertEqual("", child.done_already_note)
            BaseBD2Task.done_already(child, "今天已经许愿过")
            return True

        child.run = run_child
        specs = (DailyBatchChild("广场女神像", Goddess),)
        task, _resets = self.make_task(
            {Goddess: child}, specs, {"启用": True, "广场女神像": True}
        )
        task.log_info = lambda message, notify=False: notifications.append(message)

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual("-", task.info.get("完成"))
        self.assertEqual("广场女神像", task.info.get("跳过"))
        self.assertEqual("-", task.info.get("失败"))
        self.assertIn("一键完成日常：广场女神像 今天已经许愿过，跳过。", notifications)
        self.assertIn("一键完成日常完成：已执行 0 项，跳过 1 项。", notifications)

    def test_weekly_child_seen_done_already_is_kept_for_its_run_record(self):
        # Leo 2026-12-07: 偷窃 「跑图时已经顺便偷完」 → its card 本周未完成.
        class Weekly:
            pass

        class Daily:
            pass

        weekly = _ChildTask("weekly", [])
        daily = _ChildTask("daily", [])

        def run_weekly():
            BaseBD2Task.done_already(weekly, "跑图时已经顺便偷完，这里不另外跑")
            return True

        def run_daily():
            BaseBD2Task.done_already(daily, "今天已经许愿过")
            return True

        weekly.run = run_weekly
        daily.run = run_daily
        specs = (
            DailyBatchChild("周常项", Weekly, weekly=True),
            DailyBatchChild("日常项", Daily),
        )
        task, _resets = self.make_task(
            {Weekly: weekly, Daily: daily}, specs, {"启用": True, "周常项": True, "日常项": True}
        )
        task.log_info = lambda message, notify=False: None

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual({"周常项": "跑图时已经顺便偷完，这里不另外跑"}, task._week_done_already)
        self.assertEqual("周常项、日常项", task.info.get("跳过"))

    def test_incomplete_mode_skips_children_completed_today_without_mutating_config(self):
        class First:
            pass

        class Second:
            pass

        calls = []
        first = _ChildTask("first", calls)
        second = _ChildTask("second", calls)
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "第一项": True, "第二项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunHistoryStore(f"{temp_dir}/history.json")
            set_default_store(store)
            store.record_task_done(
                SimpleNamespace(
                    name="first",
                    start_time=0,
                    info={"状态": "first 完成。"},
                )
            )
            original_config = task.config
            try:
                self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                set_default_store(None)

        self.assertEqual([("second", True)], calls)
        self.assertIs(original_config, task.config)
        self.assertEqual("第一项", task.info.get("跳过"))

    def test_requested_run_mode_is_transient_and_next_run_defaults_to_all(self):
        class First:
            pass

        class Second:
            pass

        calls = []
        first = _ChildTask("first", calls)
        second = _ChildTask("second", calls)
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "第一项": True, "第二项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunHistoryStore(f"{temp_dir}/history.json")
            set_default_store(store)
            store.record_task_done(
                SimpleNamespace(
                    name="first",
                    start_time=0,
                    info={"状态": "first 完成。"},
                )
            )
            try:
                task.request_run_mode(RUN_MODE_INCOMPLETE)
                self.assertTrue(DailyBatchTask.run(task))
                self.assertTrue(DailyBatchTask.run(task))
            finally:
                set_default_store(None)

        self.assertEqual(
            [("second", True), ("first", True), ("second", True)],
            calls,
        )

    def test_incomplete_mode_skips_child_in_failure_backoff(self):
        class First:
            pass

        calls = []
        first = _ChildTask("快速狩猎", calls)
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "第一项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_store = scheduler.TaskScheduleStore(f"{temp_dir}/schedule.json")
            scheduler.set_default_store(schedule_store)
            # INCOMPLETE 模式会读 run_history 判断“今日已完成”；必须钉住
            # 独立空账本，否则开发机上 configs/task_run_history.json 的真实
            # 记录会把用例变成空跑。
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                # 刚失败过：next_run 在未来，处于退避期。
                schedule_store.delay_after_run("快速狩猎", ok=False)
                self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                scheduler.set_default_store(None)
                set_default_store(None)

        self.assertEqual([], calls)
        self.assertEqual("第一项", task.info.get("跳过"))

    def test_incomplete_mode_runs_child_once_backoff_expired(self):
        class First:
            pass

        calls = []
        first = _ChildTask("快速狩猎", calls)
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "第一项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_store = scheduler.TaskScheduleStore(f"{temp_dir}/schedule.json")
            scheduler.set_default_store(schedule_store)
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                # 退避点已过期（next_run 在过去）→ 视为到期，应执行。
                schedule_store.mark_due_now("快速狩猎", now=time.time() - 3600)
                self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                scheduler.set_default_store(None)
                set_default_store(None)

        self.assertEqual([("快速狩猎", True)], calls)

    def _run_after_a_failure(self, by_player):
        class First:
            pass

        calls = []
        first = _ChildTask("快速狩猎", calls)
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "第一项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_store = scheduler.TaskScheduleStore(f"{temp_dir}/schedule.json")
            scheduler.set_default_store(schedule_store)
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                schedule_store.delay_after_run("快速狩猎", ok=False)
                task.request_run_mode(RUN_MODE_INCOMPLETE, by_player=by_player)
                self.assertTrue(DailyBatchTask.run(task))
            finally:
                scheduler.set_default_store(None)
                set_default_store(None)
        return calls

    def test_a_players_own_press_runs_a_just_failed_child(self):
        # Bilibili 雪见璃 2026-10-10: 「一键日常还设置了5分钟的cd」.
        self.assertEqual([("快速狩猎", True)], self._run_after_a_failure(by_player=True))

    def test_an_automatic_start_still_waits_out_the_failure(self):
        # 打开就自动跑 and the run after a 闪退 must not loop on a stuck screen.
        self.assertEqual([], self._run_after_a_failure(by_player=False))

    def test_requested_run_mode_expires_and_defaults_to_all(self):
        # MEDIUM 回归：「执行剩余」请求的 run_mode 带有效期。启动失败时
        # run() 不执行、请求无法消费，过期作废，避免残留的 INCOMPLETE 被
        # 之后的用户手动点击静默继承。
        class First:
            pass

        first = _ChildTask("快速狩猎", [])
        task, _resets = self.make_task(
            {First: first},
            (DailyBatchChild("第一项", First),),
            {"启用": True, "第一项": True},
        )
        task.request_run_mode(RUN_MODE_INCOMPLETE)
        self.assertEqual(RUN_MODE_INCOMPLETE, task._take_run_mode(None))

        task.request_run_mode(RUN_MODE_INCOMPLETE)
        task._requested_run_mode_deadline = time.monotonic() - 1.0
        self.assertEqual(RUN_MODE_ALL, task._take_run_mode(None))
        # 作废后不留残留。
        self.assertEqual(RUN_MODE_ALL, task._take_run_mode(None))

    def test_run_defers_while_auto_login_pending(self):
        # 回归：手动点开始且游戏冷启动时，onetime 出队优先于登录 trigger
        # 且运行期间 trigger 不执行；立即跑子任务只会在登录页把主页确认
        # 烧超时并中止整批，登录完成后也没有任何东西重新拉起批次。
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        class First:
            pass

        calls = []
        first = _ChildTask("first", calls)
        login = SimpleNamespace(_enabled=True, _finished=False)
        task, _resets = self.make_task(
            {First: first, AutoLoginTask: login},
            (DailyBatchChild("第一项", First),),
            {"启用": True, "第一项": True},
        )

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual([], calls)
        self.assertTrue(task._start_after_login)
        self.assertIn("等待自动登录", task.info.get("状态"))

    def test_run_proceeds_when_auto_login_settled(self):
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        class First:
            pass

        for login in (
            SimpleNamespace(_enabled=True, _finished=True),
            SimpleNamespace(_enabled=False, _finished=False),
            None,
        ):
            with self.subTest(login=login):
                calls = []
                first = _ChildTask("first", calls)
                children = {First: first}
                if login is not None:
                    children[AutoLoginTask] = login
                task, _resets = self.make_task(
                    children,
                    (DailyBatchChild("第一项", First),),
                    {"启用": True, "第一项": True},
                )

                self.assertTrue(DailyBatchTask.run(task))
                self.assertEqual([("first", True)], calls)
                self.assertFalse(getattr(task, "_start_after_login", False))

    def test_deferral_preserves_requested_run_mode(self):
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        login = SimpleNamespace(_enabled=True, _finished=False)
        task, _resets = self.make_task(
            {AutoLoginTask: login},
            (),
            {"启用": True},
        )
        task.request_run_mode(RUN_MODE_INCOMPLETE)

        self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual(RUN_MODE_INCOMPLETE, task._take_run_mode(None))

    def test_release_after_login_reenqueues_gated_batch_once(self):
        task, _resets = self.make_task({}, (), {"启用": True})
        task._start_after_login = True
        task._enabled = False
        enqueued = []
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: task if cls is DailyBatchTask else None,
            enqueue_onetime_task=lambda t: enqueued.append(t) or True,
        )

        self.assertTrue(DailyBatchTask.release_after_login(task._executor))
        self.assertEqual([task], enqueued)
        self.assertTrue(task._enabled)
        self.assertFalse(task._start_after_login)

        task._enabled = False
        self.assertFalse(DailyBatchTask.release_after_login(task._executor))
        self.assertEqual(1, len(enqueued))

    def test_all_mode_records_child_schedule_after_success_and_failure(self):
        class First:
            pass

        class Second:
            pass

        calls = []
        first = _ChildTask("快速狩猎", calls)
        second = _ChildTask("镜中之战", calls, result=False)
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "第一项": True, "第二项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_store = scheduler.TaskScheduleStore(f"{temp_dir}/schedule.json")
            scheduler.set_default_store(schedule_store)
            try:
                self.assertFalse(DailyBatchTask.run(task))
            finally:
                scheduler.set_default_store(None)

        # 成功子任务推迟到下一次日常锚点（北京 04:00）。
        first_next = schedule_store.next_run("快速狩猎")
        self.assertIsNotNone(first_next)
        self.assertGreaterEqual(first_next, scheduler.next_daily_anchor_ts() - 1)
        self.assertTrue(schedule_store.last_run_ok("快速狩猎"))
        # 失败子任务按失败间隔退避，不推进锚点。
        second_next = schedule_store.next_run("镜中之战")
        self.assertIsNotNone(second_next)
        # The first failures in a row retry after 5 minutes.
        self.assertGreater(second_next, time.time() + 4 * 60)
        self.assertFalse(schedule_store.last_run_ok("镜中之战"))

    def test_shutdown_scheduled_when_all_enabled_children_completed(self):
        class First:
            pass

        class Second:
            pass

        class Disabled:
            pass

        first = _ChildTask("first", [])
        second = _ChildTask("second", [])
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
            DailyBatchChild("关闭项", Disabled),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {
                "启用": True,
                "完成日常后自动关机": True,
                "第一项": True,
                "第二项": True,
                # 关闭的子任务不属于今日日常，不影响关机判定。
                "关闭项": False,
            },
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                with mock.patch(
                    "src.tasks.DailyBatchTask._schedule_system_shutdown"
                ) as shutdown:
                    self.assertTrue(DailyBatchTask.run(task))
            finally:
                set_default_store(None)

        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)
        self.assertIn("自动关机", task.info.get("状态"))

    def test_shutdown_counts_child_completed_before_the_run(self):
        class First:
            pass

        class Second:
            pass

        first = _ChildTask("first", [])
        second = _ChildTask("second", [])
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "完成日常后自动关机": True, "第一项": True, "第二项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunHistoryStore(f"{temp_dir}/history.json")
            set_default_store(store)
            store.record_task_done(
                SimpleNamespace(name="first", start_time=0, info={"状态": "first 完成。"})
            )
            try:
                with mock.patch(
                    "src.tasks.DailyBatchTask._schedule_system_shutdown"
                ) as shutdown:
                    self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                set_default_store(None)

        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_shutdown_not_scheduled_when_child_not_completed(self):
        class First:
            pass

        class Second:
            pass

        first = _ChildTask("快速狩猎", [])
        second = _ChildTask("镜中之战", [])
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("第二项", Second),
        )
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {"启用": True, "完成日常后自动关机": True, "第一项": True, "第二项": True},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_store = scheduler.TaskScheduleStore(f"{temp_dir}/schedule.json")
            scheduler.set_default_store(schedule_store)
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                # 退避中的子任务被跳过且今日未完成：批运行成功也不关机。
                schedule_store.delay_after_run("镜中之战", ok=False)
                with mock.patch(
                    "src.tasks.DailyBatchTask._schedule_system_shutdown"
                ) as shutdown:
                    self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
            finally:
                scheduler.set_default_store(None)
                set_default_store(None)

        shutdown.assert_not_called()

    def test_shutdown_not_scheduled_after_failure_or_when_switch_off(self):
        class First:
            pass

        class Second:
            pass

        for switch_on, second_result in ((False, True), (True, False)):
            with self.subTest(switch_on=switch_on, second_result=second_result):
                first = _ChildTask("first", [])
                second = _ChildTask("second", [], result=second_result)
                specs = (
                    DailyBatchChild("第一项", First),
                    DailyBatchChild("第二项", Second),
                )
                task, _resets = self.make_task(
                    {First: first, Second: second},
                    specs,
                    {
                        "启用": True,
                        "完成日常后自动关机": switch_on,
                        "第一项": True,
                        "第二项": True,
                    },
                )
                with mock.patch(
                    "src.tasks.DailyBatchTask._schedule_system_shutdown"
                ) as shutdown:
                    DailyBatchTask.run(task)
                shutdown.assert_not_called()

    def _close_game_run(
        self,
        switch_on: bool,
        second_result: bool = True,
        closed: bool = True,
        when: str | None = None,
        before_run=None,
    ):
        class First:
            pass

        class Second:
            pass

        first = _ChildTask("first", [])
        second = _ChildTask("second", [], result=second_result)
        specs = (DailyBatchChild("第一项", First), DailyBatchChild("第二项", Second))
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {
                "启用": True,
                CLOSE_GAME_KEY: switch_on,
                "第一项": True,
                "第二项": True,
                **({CLOSE_GAME_WHEN_KEY: when} if when else {}),
            },
        )
        if before_run is not None:
            before_run(task)
        with tempfile.TemporaryDirectory() as temp_dir:
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                with mock.patch(
                    "src.tasks.DailyBatchTask.game_process.close_game", return_value=closed
                ) as close, mock.patch.object(run_report, "set_notice") as notice:
                    DailyBatchTask.run(task)
            finally:
                set_default_store(None)
        return task, close, notice

    def test_close_game_off_by_default(self):
        batch = DailyBatchTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())
        self.assertIs(False, batch.default_config[CLOSE_GAME_KEY])
        _task, close, _notice = self._close_game_run(switch_on=False)
        close.assert_not_called()

    def test_close_game_when_all_done_with_no_failure(self):
        task, close, notice = self._close_game_run(switch_on=True)
        close.assert_called_once_with()
        notice.assert_called_once_with(CLOSE_GAME_NOTE)
        self.assertIn("已关闭游戏", task.info.get("状态"))

    def test_close_game_not_after_a_failure(self):
        _task, close, _notice = self._close_game_run(switch_on=True, second_result=False)
        close.assert_not_called()

    def test_close_game_default_is_only_with_no_failure(self):
        batch = DailyBatchTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())
        self.assertEqual(CLOSE_WHEN_CLEAN, batch.default_config[CLOSE_GAME_WHEN_KEY])
        _task, close, _notice = self._close_game_run(
            switch_on=True, second_result=False, when=CLOSE_WHEN_CLEAN
        )
        close.assert_not_called()

    def test_close_game_even_after_a_failure_when_chosen(self):
        """A player asked (2026-11-02): close however the run ended."""
        task, close, notice = self._close_game_run(
            switch_on=True, second_result=False, when=CLOSE_WHEN_ALWAYS
        )
        close.assert_called_once_with()
        notice.assert_called_once_with(CLOSE_GAME_AFTER_FAIL_NOTE)
        self.assertIn("已关闭游戏", task.info.get("状态"))

    def test_close_game_always_still_needs_the_switch(self):
        _task, close, _notice = self._close_game_run(
            switch_on=False, second_result=False, when=CLOSE_WHEN_ALWAYS
        )
        close.assert_not_called()

    def test_close_game_always_also_closes_a_clean_run(self):
        _task, close, notice = self._close_game_run(switch_on=True, when=CLOSE_WHEN_ALWAYS)
        close.assert_called_once_with()
        notice.assert_called_once_with(CLOSE_GAME_NOTE)

    def test_close_game_always_that_will_not_close_is_told(self):
        _task, close, notice = self._close_game_run(
            switch_on=True, second_result=False, closed=False, when=CLOSE_WHEN_ALWAYS
        )
        close.assert_called_once_with()
        notice.assert_called_once_with(CLOSE_GAME_AFTER_FAIL_FAILED_NOTE)

    def test_close_game_always_waits_for_a_run_that_resumes_after_login(self):
        def resumes(task):
            task._resume_after_login_set = lambda: True

        _task, close, _notice = self._close_game_run(
            switch_on=True, second_result=False, when=CLOSE_WHEN_ALWAYS, before_run=resumes
        )
        close.assert_not_called()

    def test_close_game_always_also_when_the_tool_hits_an_error(self):
        """Leo 2026-11-02 「跑程式失敗」: the run breaking off on an error."""

        def breaks(task):
            def fail(_mode):
                raise RuntimeError("boom")

            task._run_children = fail

        with (
            mock.patch.object(DailyBatchTask, "_close_game", return_value=True) as close,
            self.assertRaises(RuntimeError),
        ):
            self._close_game_run(switch_on=True, when=CLOSE_WHEN_ALWAYS, before_run=breaks)
        close.assert_called_once()

    def test_close_game_clean_only_not_when_the_tool_hits_an_error(self):
        def breaks(task):
            def fail(_mode):
                raise RuntimeError("boom")

            task._run_children = fail

        with (
            mock.patch.object(DailyBatchTask, "_close_game", return_value=True) as close,
            self.assertRaises(RuntimeError),
        ):
            self._close_game_run(switch_on=True, when=CLOSE_WHEN_CLEAN, before_run=breaks)
        close.assert_not_called()

    def test_close_game_that_will_not_close_is_told(self):
        _task, close, notice = self._close_game_run(switch_on=True, closed=False)
        close.assert_called_once_with()
        notice.assert_called_once_with(CLOSE_GAME_FAILED_NOTE)

    def test_shutdown_not_scheduled_when_no_enabled_children(self):
        class First:
            pass

        first = _ChildTask("first", [])
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            # 全部子开关关闭时一次成功运行没有执行任何日常；
            # 「全部已启用子任务已完成」对空集合为真，但不得触发关机。
            {"启用": True, "完成日常后自动关机": True, "第一项": False},
        )
        with mock.patch(
            "src.tasks.DailyBatchTask._schedule_system_shutdown"
        ) as shutdown:
            self.assertTrue(DailyBatchTask.run(task))
        shutdown.assert_not_called()
        self.assertNotIn("自动关机", task.info.get("状态", ""))

    def test_shutdown_survives_day_boundary_for_pre_completed_children(self):
        class First:
            pass

        first = _ChildTask("first", [])
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "完成日常后自动关机": True, "第一项": True},
        )

        class BoundaryStore:
            """运行循环内记「今日已完成」，之后重算视为已跨过 04:00 日界。"""

            def __init__(self):
                self.calls = 0

            def is_completed_today(self, _name, now=None):
                self.calls += 1
                return self.calls == 1

        set_default_store(BoundaryStore())
        try:
            with mock.patch(
                "src.tasks.DailyBatchTask._schedule_system_shutdown"
            ) as shutdown:
                self.assertTrue(DailyBatchTask.run(task, RUN_MODE_INCOMPLETE))
        finally:
            set_default_store(None)

        # 运行前已完成跳过的子任务不能因关机判定时刻重算翻转为「非今日」而漏关机。
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_shutdown_not_claimed_when_system_rejects_schedule(self):
        class First:
            pass

        first = _ChildTask("first", [])
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "完成日常后自动关机": True, "第一项": True},
        )
        errors = []
        task.log_error = lambda *args, **kwargs: errors.append(args)
        with mock.patch(
            "src.tasks.DailyBatchTask._schedule_system_shutdown",
            return_value=False,
        ) as shutdown:
            self.assertTrue(DailyBatchTask.run(task))
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)
        # shutdown.exe 非零退出（如权限拒绝）时不得虚假宣称已安排关机。
        self.assertNotIn("自动关机", task.info.get("状态", ""))
        self.assertTrue(errors)

    def test_no_shutdown_on_the_clone_desktop(self):
        # 桌面分身里关机关的是整台电脑，而玩家正在外面用电脑（2026-10-09 检查）。
        from src.tasks.DailyBatchTask import CLONE_NO_SHUTDOWN_NOTE
        from src.utils import clone_desktop

        class First:
            pass

        first = _ChildTask("first", [])
        specs = (DailyBatchChild("第一项", First),)
        task, _resets = self.make_task(
            {First: first},
            specs,
            {"启用": True, "完成日常后自动关机": True, "第一项": True},
        )
        logged = []
        task.log_info = lambda message, *_args, **_kwargs: logged.append(message)
        with tempfile.TemporaryDirectory() as temp_dir:
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                with (
                    mock.patch.object(clone_desktop, "in_clone", return_value=True),
                    mock.patch(
                        "src.tasks.DailyBatchTask._schedule_system_shutdown"
                    ) as shutdown,
                ):
                    self.assertTrue(DailyBatchTask.run(task))
            finally:
                set_default_store(None)

        shutdown.assert_not_called()
        self.assertTrue(any(CLONE_NO_SHUTDOWN_NOTE in message for message in logged))
        # The 结算 page (also the one outside the clone) shows why.
        self.assertEqual(CLONE_NO_SHUTDOWN_NOTE, run_report.load("一键完成日常")["notice"])

    def _shutdown_run(
        self,
        switch_on: bool = True,
        second_result: bool = False,
        when: str | None = CLOSE_WHEN_ALWAYS,
        before_run=None,
        in_clone: bool = False,
    ):
        """A player asked (2026-11-29): 定时任务 with one or two items failed
        closed the game, but the PC stayed on while they were away."""
        from src.utils import clone_desktop

        class First:
            pass

        class Second:
            pass

        first = _ChildTask("first", [])
        second = _ChildTask("second", [], result=second_result)
        specs = (DailyBatchChild("第一项", First), DailyBatchChild("第二项", Second))
        task, _resets = self.make_task(
            {First: first, Second: second},
            specs,
            {
                "启用": True,
                "完成日常后自动关机": switch_on,
                "第一项": True,
                "第二项": True,
                **({CLOSE_GAME_WHEN_KEY: when} if when else {}),
            },
        )
        if before_run is not None:
            before_run(task)
        with tempfile.TemporaryDirectory() as temp_dir:
            set_default_store(RunHistoryStore(f"{temp_dir}/history.json"))
            try:
                with (
                    mock.patch.object(clone_desktop, "in_clone", return_value=in_clone),
                    mock.patch(
                        "src.tasks.DailyBatchTask._schedule_system_shutdown",
                        return_value=True,
                    ) as shutdown,
                ):
                    DailyBatchTask.run(task)
            finally:
                set_default_store(None)
        return task, shutdown

    def test_shutdown_after_a_failure_when_close_even_after_failure(self):
        task, shutdown = self._shutdown_run()
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)
        self.assertIn("有几项失败", task.info.get("状态"))
        self.assertIn("自动关机", task.info.get("状态"))

    def test_shutdown_after_a_failure_follows_the_same_switch_as_close_game(self):
        for when in (None, CLOSE_WHEN_CLEAN):
            with self.subTest(when=when):
                _task, shutdown = self._shutdown_run(when=when)
                shutdown.assert_not_called()

    def test_shutdown_after_a_failure_still_needs_the_shutdown_box(self):
        _task, shutdown = self._shutdown_run(switch_on=False)
        shutdown.assert_not_called()

    def test_scheduled_shutdown_after_a_failure(self):
        """定时启动's own 做完关机, with 一键日常's 跑失败也关."""

        def scheduled(task):
            task._scheduled_option = lambda name: name == "shutdown"

        _task, shutdown = self._shutdown_run(switch_on=False, before_run=scheduled)
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_no_shutdown_after_a_failure_before_a_relogin_that_runs_on(self):
        def resumes(task):
            task._resume_after_login_set = lambda: True

        _task, shutdown = self._shutdown_run(before_run=resumes)
        shutdown.assert_not_called()

    def test_no_shutdown_after_a_failure_waits_for_the_next_account(self):
        def queued(task):
            task._others_in_line = lambda _action: True

        _task, shutdown = self._shutdown_run(before_run=queued)
        shutdown.assert_not_called()

    def test_no_shutdown_after_a_failure_on_the_clone_desktop(self):
        _task, shutdown = self._shutdown_run(in_clone=True)
        shutdown.assert_not_called()

    def test_shutdown_always_also_after_a_clean_run_not_all_done(self):
        """跑失败也关: the run ending is enough, as for 关闭游戏."""

        def not_done(task):
            task._all_done_today = lambda *_args: False

        task, shutdown = self._shutdown_run(second_result=True, before_run=not_done)
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)
        self.assertIn("自动关机", task.info.get("状态"))

    def test_shutdown_always_also_when_the_tool_hits_an_error(self):
        def breaks(task):
            def fail(_mode):
                raise RuntimeError("boom")

            task._run_children = fail

        with (
            mock.patch(
                "src.tasks.DailyBatchTask._schedule_system_shutdown", return_value=True
            ) as shutdown,
            self.assertRaises(RuntimeError),
        ):
            task, _resets = self.make_task(
                {},
                (),
                {"启用": True, "完成日常后自动关机": True, CLOSE_GAME_WHEN_KEY: CLOSE_WHEN_ALWAYS},
            )
            breaks(task)
            DailyBatchTask.run(task)
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_shutdown_after_the_game_keeps_crashing(self):
        """游戏一直闪退、不再重开：这次跑就结束了，跑失败也关照样关机。"""

        def crashes(task):
            def crashed(*_args):
                task._game_crashed = True
                return True

            task._game_closed = crashed
            task._may_resume = lambda: False

        _task, shutdown = self._shutdown_run(before_run=crashes)
        shutdown.assert_called_once_with(SHUTDOWN_COUNTDOWN_SECONDS)

    def test_schedule_system_shutdown_uses_system32_and_reports_exit_code(self):
        # The real one (the module guard above puts a mock in its place).
        _schedule_system_shutdown = _REAL_SCHEDULE_SHUTDOWN

        for returncode, expected in ((0, True), (5, False)):
            with self.subTest(returncode=returncode):
                completed = SimpleNamespace(returncode=returncode)
                with mock.patch(
                    "src.tasks.DailyBatchTask.subprocess.run",
                    return_value=completed,
                ) as run:
                    self.assertEqual(
                        expected,
                        _schedule_system_shutdown(SHUTDOWN_COUNTDOWN_SECONDS),
                    )
                command = run.call_args.args[0]
                # 绝对路径调用 System32 的 shutdown.exe，防止安装目录同名顶替。
                self.assertTrue(command[0].endswith("shutdown.exe"))
                self.assertEqual(["/s", "/t", "60"], command[1:])
                self.assertTrue(run.call_args.kwargs["capture_output"])


if __name__ == "__main__":
    unittest.main()


class DayBoundaryChildTest(unittest.TestCase):
    """A child that started before the 08:00 refresh and finished after it
    is the old day's (week's) work, not the new one's."""

    def _run_across(self, name, start, end, weekly=False):
        class Child:
            pass

        clock = [start]
        child = _ChildTask(name, [])
        child.run = lambda: clock.__setitem__(0, end) or True
        task, _resets = DailyBatchTaskTest.make_task(
            self,
            {Child: child},
            (DailyBatchChild("那一项", Child, weekly=weekly),),
            {"启用": True, "那一项": True},
        )
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        schedule = scheduler.TaskScheduleStore(f"{folder.name}/schedule.json")
        scheduler.set_default_store(schedule)
        set_default_store(RunHistoryStore(f"{folder.name}/history.json"))
        try:
            with mock.patch("time.time", side_effect=lambda: clock[0]):
                self.assertTrue(DailyBatchTask.run(task, RUN_MODE_ALL))
        finally:
            scheduler.set_default_store(None)
            set_default_store(None)
        return task, schedule

    def test_a_daily_child_done_across_08_00_stays_due_for_the_new_day(self):
        _task, schedule = self._run_across(
            "快速狩猎", _beijing_ts(2026, 10, 13, 7, 58), _beijing_ts(2026, 10, 13, 8, 1)
        )
        self.assertTrue(schedule.is_due("快速狩猎", now=_beijing_ts(2026, 10, 13, 8, 5)))

    def test_a_weekly_child_started_before_monday_08_00_keeps_its_tick(self):
        weekly_ticks.STATE_FILE.unlink(missing_ok=True)
        task, schedule = self._run_across(
            "末日之书",
            _beijing_ts(2026, 10, 12, 7, 59),
            _beijing_ts(2026, 10, 12, 8, 1),
            weekly=True,
        )
        self.assertIs(True, task.config["那一项"])
        self.assertTrue(schedule.is_due("末日之书", now=_beijing_ts(2026, 10, 12, 8, 5)))

    def test_a_weekly_child_done_within_the_week_loses_its_tick(self):
        weekly_ticks.STATE_FILE.unlink(missing_ok=True)
        task, schedule = self._run_across(
            "末日之书",
            _beijing_ts(2026, 10, 12, 8, 1),
            _beijing_ts(2026, 10, 12, 8, 3),
            weekly=True,
        )
        self.assertIs(False, task.config["那一项"])
        self.assertFalse(schedule.is_due("末日之书", now=_beijing_ts(2026, 10, 12, 8, 5)))


class OnlyIncompleteFlagTest(unittest.TestCase):
    def _run(self, mode):
        from src.tasks.map_trade.phase_ledger import ONLY_INCOMPLETE_KEY

        seen = []

        class Child:
            name = "每日跑商"
            config = {}

            def info_clear(self):
                pass

            def run(self):
                seen.append(self.config.get(ONLY_INCOMPLETE_KEY))
                return True

        class Trade:
            pass

        child = Child()
        task = object.__new__(DailyBatchTask)
        task.child_tasks = (DailyBatchChild("跑商", Trade),)
        task.config = {"启用": True, "跑商": True}
        task.info = {}
        task.info_set = lambda key, value: None
        task.log_info = task.log_warning = task.log_error = lambda *a, **k: None
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: child, reset_scene=lambda **k: None
        )
        task._auto_login_pending = lambda: False
        history = mock.Mock()
        history.is_completed_today.return_value = False
        schedule = mock.Mock()
        schedule.is_due.return_value = True
        with (
            mock.patch("src.tasks.run_history.default_store", return_value=history),
            mock.patch("src.tasks.scheduler.default_store", return_value=schedule),
        ):
            DailyBatchTask.run(task, mode)
        return seen

    def test_children_learn_whether_to_skip_their_finished_parts(self):
        self.assertEqual([True], self._run(RUN_MODE_INCOMPLETE))
        self.assertEqual([False], self._run(RUN_MODE_ALL))


class CrashRestartTest(unittest.TestCase):
    """The game closed by itself (闪退) in 一键日常: open it again, log in, run
    what is left (Leo 2026-10-09)."""

    def setUp(self):
        self.game = {"running": True}
        patcher = mock.patch(
            "src.utils.game_process.game_running", side_effect=lambda: self.game["running"]
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        opener = mock.patch.object(DailyBatchTask, "_open_game")
        self.open_game = opener.start()
        self.addCleanup(opener.stop)
        # The 10 s countdown before the game is opened again.
        sleeper = mock.patch.object(DailyBatchTask, "sleep")
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)
        self.schedule = mock.Mock()
        self.schedule.is_due.return_value = True
        store = mock.patch("src.tasks.scheduler.default_store", return_value=self.schedule)
        store.start()
        self.addCleanup(store.stop)

    def _batch(self, crash_in_run=True, crash_result=False):
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        class First:
            pass

        class Crash:
            pass

        class Later:
            pass

        calls = []
        game = self.game

        class Crashing(_ChildTask):
            def run(self):
                calls.append((self.name, True))  # ran
                if not game.get("crashed"):  # closes once
                    game["crashed"] = True
                    game["running"] = False
                    return crash_result
                return True

        login = SimpleNamespace(_enabled=False, _finished=True)
        login._reset_login_state = lambda _action: setattr(login, "_finished", False)
        children = {
            First: _ChildTask("first", calls),
            Crash: Crashing("crash", calls) if crash_in_run else _ChildTask("crash", calls),
            Later: _ChildTask("later", calls),
            AutoLoginTask: login,
        }
        specs = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("闪退项", Crash),
            DailyBatchChild("后续项", Later),
        )
        task, _resets = DailyBatchTaskTest.make_task(
            self,
            children,
            specs,
            {"启用": True, "第一项": True, "闪退项": True, "后续项": True, "失败后继续": True},
        )
        return task, calls, login

    def test_crash_reopens_the_game_and_runs_what_is_left_after_login(self):
        task, calls, login = self._batch()

        self.assertFalse(DailyBatchTask.run(task))

        self.assertEqual([("first", True), ("crash", True)], calls)
        self.open_game.assert_called_once()
        self.assertTrue(login._enabled)
        self.assertFalse(login._finished)
        self.assertTrue(task._start_after_login)
        self.assertEqual(1, task._crash_restarts)
        # The mode the player picked carries on (here 跑勾选的 / all).
        self.assertEqual(RUN_MODE_ALL, task._take_run_mode(None))
        self.assertIn("闪退", task.info["状态"])
        self.assertEqual(run_report.ENDED_ABORTED, task._report_ended)
        # Not the child's fault: no failure wait, so the run after the login
        # does it again; nor for the children cut off.
        failed_waits = [
            c for c in self.schedule.delay_after_run.call_args_list if c.kwargs.get("ok") is False
        ]
        self.assertEqual([], failed_waits)

    def test_the_run_after_the_restart_goes_on_from_where_it_was(self):
        # Live 2026-10-10: the run after the restart was 跑没跑完的 and skipped
        # every ticked item done earlier today ("已执行 0 项").
        task, calls, login = self._batch()
        DailyBatchTask.run(task, RUN_MODE_ALL)
        self.game["running"] = True
        login._finished = True  # logged in again
        calls.clear()

        DailyBatchTask.run(task)

        self.assertEqual([("crash", True), ("later", True)], calls)
        self.assertEqual(run_report.ENDED_DONE, task._report_ended)

    def test_a_left_items_run_stays_left_items_after_the_restart(self):
        task, _calls, _login = self._batch()

        DailyBatchTask.run(task, RUN_MODE_INCOMPLETE)

        self.assertEqual(RUN_MODE_INCOMPLETE, task._take_run_mode(None))

    def _player_start(self, task, run_mode):
        """What a start button does (actions.start), down to the run."""
        from src.ui.shell import actions, clone_flow, data

        def start(each):
            each._enabled = True  # ok-script enables the task it starts
            DailyBatchTask.run(each)

        app = SimpleNamespace(start_controller=SimpleNamespace(start=start))
        task.name = "一键完成日常"
        task._enabled = task._paused = False
        with (
            mock.patch.object(data, "busy", return_value=False),
            mock.patch.object(data, "og", return_value=SimpleNamespace(app=app)),
            mock.patch.object(clone_flow, "busy_in_clone", return_value=False),
            mock.patch.object(clone_flow, "restart_outdated_clone", return_value=False),
            mock.patch.object(clone_flow, "hand_to_clone", return_value=False),
            mock.patch.object(clone_flow, "end_idle_clone", return_value=True),
            mock.patch.object(actions, "bring_game_to_front"),
        ):
            self.assertTrue(actions.start(task, None, run_mode))

    def _stop_during_login_wait(self, task, login):
        from src.ui.shell import actions, data

        task.disable = mock.Mock()
        login.config = {"_enabled": False}
        with (
            mock.patch.object(data, "onetime_tasks", lambda: [task]),
            mock.patch.object(
                data, "executor", lambda: SimpleNamespace(get_task_by_class=lambda _cls: login)
            ),
        ):
            actions.stop(None)

    def test_a_new_start_by_the_player_runs_everything_again(self):
        task, calls, login = self._batch()
        DailyBatchTask.run(task, RUN_MODE_ALL)
        self.game["running"] = True
        login._finished = True  # logged in again
        calls.clear()

        self._player_start(task, RUN_MODE_ALL)

        self.assertEqual(("first", True), calls[0])

    def test_stop_during_the_login_wait_then_a_new_start_runs_everything(self):
        # Finding 75: it skipped 第一项 as done before the 闪退 and kept the
        # restart count.
        task, calls, login = self._batch()
        DailyBatchTask.run(task, RUN_MODE_ALL)
        self._stop_during_login_wait(task, login)
        self.assertFalse(task._start_after_login)
        self.game["running"] = True
        calls.clear()

        self.assertTrue(DailyBatchTask.run(task, RUN_MODE_ALL))

        self.assertEqual([("first", True), ("crash", True), ("later", True)], calls)
        self.assertEqual(0, task._crash_restarts)

    def test_a_login_past_08_00_redoes_what_was_done_before_the_crash(self):
        # 闪退 at 07:58, logged in again at 08:05: that was yesterday's work.
        clock = [_beijing_ts(2026, 10, 13, 7, 58)]
        with mock.patch("time.time", side_effect=lambda: clock[0]):
            task, calls, login = self._batch()
            DailyBatchTask.run(task, RUN_MODE_ALL)
            self.game["running"] = True
            login._finished = True
            calls.clear()
            clock[0] = _beijing_ts(2026, 10, 13, 8, 5)

            DailyBatchTask.run(task)

        self.assertEqual([("first", True), ("crash", True), ("later", True)], calls)

    def test_items_done_before_08_00_are_redone_after_a_crash_past_it(self):
        clock = [_beijing_ts(2026, 10, 13, 7, 58)]
        with mock.patch("time.time", side_effect=lambda: clock[0]):
            task, calls, login = self._batch()
            # 第一项 starts at 07:58 and ends at 08:01; then the game closes.
            first = task.executor.get_task_by_class(task.child_tasks[0].task_class)
            run_first = first.run
            first.run = lambda: clock.__setitem__(0, clock[0] + 180) or run_first()
            DailyBatchTask.run(task, RUN_MODE_ALL)
            self.game["running"] = True
            login._finished = True
            calls.clear()

            DailyBatchTask.run(task)

        self.assertEqual([("first", True), ("crash", True), ("later", True)], calls)

    def test_closed_between_children_is_a_crash_too(self):
        task, calls, _login = self._batch(crash_result=True)

        self.assertFalse(DailyBatchTask.run(task))

        self.assertEqual([("first", True), ("crash", True)], calls)
        self.open_game.assert_called_once()
        self.assertTrue(task._start_after_login)

    def test_stops_after_the_restarts_run_out(self):
        task, calls, login = self._batch()
        task._resuming_after_crash = True
        task._crash_restarts = 2  # CRASH_RESTARTS_MAX

        self.assertFalse(DailyBatchTask.run(task))

        self.open_game.assert_not_called()
        self.assertFalse(getattr(task, "_start_after_login", False))
        self.assertIn("一直闪退", task.info["状态"])

    def test_a_start_by_the_player_counts_again(self):
        task, _calls, _login = self._batch()
        task._crash_restarts = 2  # left from an earlier run

        DailyBatchTask.run(task)

        self.open_game.assert_called_once()
        self.assertEqual(1, task._crash_restarts)

    def test_the_game_is_opened_again_after_a_visible_countdown(self):
        # The plan's default for decision 9: the player may have closed it
        # (the taskbar, the X).
        task, _calls, _login = self._batch()
        task.log_warning = mock.Mock()
        shown = []
        self.sleep.side_effect = lambda seconds: shown.append((seconds, task.info["状态"]))
        self.open_game.side_effect = lambda: shown.append("open")

        DailyBatchTask.run(task)

        self.assertEqual("open", shown[-1])
        self.assertEqual([1] * 10, [seconds for seconds, _text in shown[:-1]])
        self.assertEqual("游戏关掉了，10 秒后重开，按停止取消。", shown[0][1])
        self.assertEqual("游戏关掉了，1 秒后重开，按停止取消。", shown[9][1])
        task.log_warning.assert_any_call("游戏关掉了，10 秒后重开，按停止取消。", notify=True)

    def test_stop_during_the_countdown_does_not_open_the_game(self):
        from ok.task.exceptions import TaskDisabledException

        task, _calls, login = self._batch()
        ticks = []

        def sleep(_seconds):
            ticks.append(1)
            if len(ticks) == 3:
                task._enabled = False  # 停止 pressed

        self.sleep.side_effect = sleep
        with tempfile.TemporaryDirectory() as folder:
            set_default_store(RunHistoryStore(f"{folder}/history.json"))
            try:
                with self.assertRaises(TaskDisabledException):
                    DailyBatchTask.run(task)
            finally:
                set_default_store(None)

        self.open_game.assert_not_called()
        self.assertFalse(login._enabled)  # not armed for the reopen
        self.assertFalse(getattr(task, "_start_after_login", False))
        self.assertEqual(run_report.ENDED_STOPPED, task._report_ended)

    def test_game_not_open_at_the_start_is_no_crash(self):
        for running in (False, None):  # closed, or cannot tell
            with self.subTest(running=running):
                self.game["running"] = running
                task, calls, _login = self._batch(crash_in_run=False)
                self.assertTrue(DailyBatchTask.run(task))
                self.open_game.assert_not_called()
                self.assertEqual(3, len(calls))


class GatherLeftTheDailyRunTest(unittest.TestCase):
    """Leo 2027-01-02, the card 领地采集 on 今天: 「領地採集不應該在這裏面吧」.
    v0.6.25 had it there; a tick or a 定时启动 slot saved then does nothing."""

    def test_a_tick_kept_from_before_runs_nothing_more(self):
        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN
        from src.tasks.GatherTask import GatherTask
        from src.tasks.RewardClaimTasks import MailRewardTask

        self.assertNotIn(GatherTask, [child.task_class for child in DAILY_BATCH_CHILDREN])
        for slot in (None, ["领取邮件", "自动采集"]):
            taken = mock.patch("src.utils.scheduled_start.take_run_tasks", lambda _slot=slot: _slot)
            with self.subTest(slot=slot), taken:
                ran = []
                task, _resets = DailyBatchTaskTest().make_task(
                    {MailRewardTask: _ChildTask("领取邮件", ran), GatherTask: _ChildTask("自动采集", ran)},
                    (DailyBatchChild("领取邮件", MailRewardTask),),
                    {"启用": True, "领取邮件": True, "自动采集": True},
                )
                self.assertTrue(DailyBatchTask.run(task))
                self.assertEqual([("领取邮件", True)], ran)

    def test_a_slot_saved_with_it_counts_only_what_it_runs(self):
        from src.ui.shell.schedule_week import _count_cards

        self.assertEqual(1, _count_cards({"领取邮件", "自动采集"}))


class JunkAfterGachaFlagTest(unittest.TestCase):
    """Leo 2026-10-11: 爛装强化分解 after a finished 免费抽抽乐 (earlier in the
    same run; since 12-03 快速狩猎's 一键进行 does it) looks at the yellow
    「!」 items first; otherwise it goes straight to the filter."""

    def _run(self, gacha_on=True, gacha_ok=True):
        from src.tasks.JunkGearTask import AFTER_GACHA_KEY, JunkGearTask
        from src.tasks.PVPTask import PVPTask
        from src.tasks.QuickHuntTask import QuickHuntTask

        seen = []

        class Child:
            config = {}

            def __init__(self, name, result):
                self.name = name
                self.result = result

            def info_clear(self):
                pass

            def run(self):
                seen.append((self.name, self.config.get(AFTER_GACHA_KEY)))
                return self.result

        tasks = {
            QuickHuntTask: Child("快速狩猎", gacha_ok),
            PVPTask: Child("镜中之战", True),
            JunkGearTask: Child("爛装", True),
        }
        task = object.__new__(DailyBatchTask)
        # 2026-12-03: the 每日结算 card (抽抽乐 in it) runs first and the
        # battles come before 爛装, so 抽抽乐 is no longer right before it.
        task.child_tasks = (
            DailyBatchChild("快速狩猎", QuickHuntTask),
            DailyBatchChild("自动PVP", PVPTask),
            DailyBatchChild("爛装强化分解", JunkGearTask),
        )
        task.config = {
            "启用": True, "快速狩猎": gacha_on, "自动PVP": True, "爛装强化分解": True,
            "失败后继续": True,
            # 每日结算 is one switch: the card off is every item off.
            "领取任务奖励": gacha_on,
        }
        task.info = {}
        task.info_set = lambda key, value: None
        task.log_info = task.log_warning = task.log_error = lambda *a, **k: None
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: tasks[cls], reset_scene=lambda **k: None
        )
        task._auto_login_pending = lambda: False
        task._continue_after_failure = lambda *_a: True
        task._game_closed = lambda: False
        history = mock.Mock()
        history.is_completed_today.return_value = False
        schedule = mock.Mock()
        schedule.is_due.return_value = True
        with (
            mock.patch("src.tasks.run_history.default_store", return_value=history),
            mock.patch("src.tasks.scheduler.default_store", return_value=schedule),
        ):
            DailyBatchTask.run(task, RUN_MODE_ALL)
        return dict(seen)

    def test_after_a_finished_gacha_earlier_in_the_run(self):
        self.assertIs(True, self._run()["爛装"])

    def test_gacha_not_ticked(self):
        self.assertIs(False, self._run(gacha_on=False)["爛装"])

    def test_gacha_failed(self):
        self.assertIs(False, self._run(gacha_ok=False)["爛装"])
