"""Daily and weekly runs fix a game size the tool was not tested on.

A player on 2026-10-09 ran the game in a 1467x824 window: 跑图 slid the
cartridge bar and clicked the map's back button for minutes on end.  Leo
first chose 「提醒但照跑」, then asked for it to be solved: a run sets the
game to 1920x1080 first and warns only when that cannot be done.
"""

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import problem_report
from src.tasks.BaseBD2Task import BaseBD2Task
from src.ui.shell import problem_image
from src.utils import game_size, player_fix

_real_fix_or_warn = game_size.fix_or_warn


def executor(width, height, connected=True):
    method = SimpleNamespace(width=width, height=height, connected=lambda: connected)
    window = SimpleNamespace(exists=True, width=width, height=height)
    manager = SimpleNamespace(capture_method=method, hwnd_window=window)
    return SimpleNamespace(device_manager=manager)


def resizes_to(found, size=(1920, 1080), reason=""):
    """A resize that changes ``found``'s picture to ``size`` and reports ``reason``."""
    calls = []

    def resize(target_executor):
        calls.append(target_executor)
        found.device_manager.capture_method.width = size[0]
        found.device_manager.capture_method.height = size[1]
        return reason

    resize.calls = calls
    return resize


def remembering(found, size=(1920, 1080), borderless=True):
    """A resize that also remembers the window, as ``resize_to_fix`` does."""
    inner = resizes_to(found, size=size)

    def resize(target_executor):
        reason = inner(target_executor)
        game_size._to_restore.clear()
        game_size._to_restore.update(
            id=next(game_size._restore_ids),
            manager=target_executor.device_manager,
            result="the window before",
            borderless=borderless,
        )
        return reason

    resize.calls = inner.calls
    return resize


class PutBack:
    """Stands in for ``put_back``: records when the window is given back."""

    def __init__(self, why=""):
        self.why = why
        self.entries = []

    def __call__(self, entry):
        self.entries.append(entry)
        return self.why


def reset():
    game_size._last_notified["at"] = 0.0
    game_size._last_failed_fix.clear()
    game_size._last_failed_fix["at"] = 0.0
    game_size._to_restore.clear()
    game_size._in_run["told"] = None
    game_size._full_screen.update(tried=None, back=None)


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Recorder:
    def __init__(self, found):
        self.executor = found
        self.info = {}
        self.infos = []
        self.warnings = []

    def info_set(self, key, value):
        self.info[key] = value

    def log_info(self, message, notify=False):
        self.infos.append((message, notify))

    def log_warning(self, message, notify=False):
        self.warnings.append((message, notify))


class GameSizeTest(unittest.TestCase):
    def setUp(self):
        reset()

    def test_supported_sizes(self):
        for size in ((1920, 1080), (2560, 1440), (3840, 2160), (1919, 1080), (3840, 2158)):
            with self.subTest(size=size):
                self.assertTrue(game_size.supported(*size))

    def test_other_16_9_sizes_are_not(self):
        for size in ((1280, 720), (1467, 824), (1600, 900), (1366, 768), (1920, 1050)):
            with self.subTest(size=size):
                self.assertFalse(game_size.supported(*size))

    def test_no_game_window_is_left_alone(self):
        self.assertIsNone(game_size.unsupported_size(None))
        manager = SimpleNamespace(
            capture_method=None, hwnd_window=SimpleNamespace(exists=False, width=0, height=0)
        )
        self.assertIsNone(game_size.unsupported_size(SimpleNamespace(device_manager=manager)))

    def test_capture_size_wins_over_window(self):
        found = executor(1920, 1080)
        found.device_manager.hwnd_window.width = 1464
        self.assertEqual((1920, 1080), game_size.current_size(found))
        found.device_manager.capture_method.connected = lambda: False
        self.assertEqual((1464, 1080), game_size.current_size(found))

    def test_notice_once_per_gap(self):
        self.assertTrue(game_size.should_notify(1000.0))
        self.assertFalse(game_size.should_notify(1100.0))
        self.assertTrue(game_size.should_notify(1000.0 + game_size.NOTIFY_GAP_SECONDS + 1))

    def test_supported_size_is_not_touched(self):
        found = executor(2560, 1440)
        resize = resizes_to(found)
        task = Recorder(found)
        self.assertFalse(game_size.fix_or_warn(task, resize=resize))
        self.assertEqual([], resize.calls)
        self.assertEqual({}, task.info)

    def test_untested_size_is_set_to_1920x1080(self):
        found = executor(1467, 824)
        resize = resizes_to(found)
        task = Recorder(found)
        clock = Clock()
        self.assertFalse(
            game_size.fix_or_warn(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertEqual([found], resize.calls)
        self.assertIn("1467×824", task.info[game_size.NOTICE_KEY])
        self.assertIn("已自动调成 1920×1080", task.info[game_size.NOTICE_KEY])
        self.assertEqual([True], [notify for _text, notify in task.infos])
        self.assertEqual([], task.warnings)

    def test_resize_refused_warns_with_the_reason(self):
        found = executor(1600, 900)
        reason = "当前显示器无法容纳 1920 × 1080 游戏客户区。"
        resize = resizes_to(found, size=(1600, 900), reason=reason)
        task = Recorder(found)
        clock = Clock()
        self.assertTrue(
            game_size.fix_or_warn(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        text = task.info[game_size.NOTICE_KEY]
        self.assertIn("1600×900", text)
        # Leo 2026-11-05: players do not know what 「工具测过」 means.
        self.assertIn("很可能失败", text)
        self.assertNotIn("测过", text)
        self.assertIn("无法容纳", text)
        self.assertIn("全屏", text)
        self.assertEqual([True], [notify for _text, notify in task.warnings])

    def test_game_fullscreen_reason_does_not_advise_fullscreen(self):
        # A 16:10 screen: the game's own 全屏 is the cause, so 「改成全屏」
        # would be wrong; the reason says to switch the game to 窗口模式.
        found = executor(2560, 1600)
        reason = (
            "游戏现在是全屏，会自己撑满整个屏幕（2560 × 1600），工具改不了它的大小。"
            "请在游戏里打开 设置 → 图像 → 画面模式，改成「窗口模式」，再按「调整」。"
        )
        resize = resizes_to(found, size=(2560, 1600), reason=reason)
        task = Recorder(found)
        clock = Clock()
        self.assertTrue(
            game_size.fix_or_warn(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        text = task.info[game_size.NOTICE_KEY]
        self.assertIn(reason, text)
        self.assertNotIn("建议把游戏改成全屏", text)

    def test_the_games_own_ratio_is_named_not_the_button_that_fails_too(self):
        # 2K live 2026-12-31, 4 : 3 chosen in the game: 「按「调整」」 failed the
        # same way, and the text spoke of iPad streams (YES-BD2 #214).
        from src.ui.manual_resolution import GAME_ASPECT_MESSAGE

        reason = GAME_ASPECT_MESSAGE.format(size="1445 × 885")
        text = game_size.message((1445, 885), reason)
        self.assertIn("「16 : 9」", text)
        self.assertNotIn("调整」", text)
        self.assertNotIn("串流", text)
        self.assertNotIn("建议把游戏改成全屏", text)

    def test_another_window_size_is_tried_again_at_once(self):
        # The player chose 16 : 9 in the game as told and started again.
        found = executor(1445, 885)
        clock = Clock()
        task = Recorder(found)
        no = resizes_to(found, size=(1445, 885), reason="游戏守住了")
        for _ in range(2):  # the batch's next child: not tried again
            self.assertTrue(game_size.fix_or_warn(task, resize=no, sleep=clock.sleep, monotonic=clock))
        self.assertEqual(1, len(no.calls))
        found = executor(1550, 871)
        task = Recorder(found)
        yes = resizes_to(found)
        self.assertFalse(game_size.fix_or_warn(task, resize=yes, sleep=clock.sleep, monotonic=clock))
        self.assertEqual(1, len(yes.calls))

    def test_resize_that_does_not_take_warns(self):
        found = executor(1467, 824)
        resize = resizes_to(found, size=(1467, 824))
        task = Recorder(found)
        clock = Clock()
        self.assertTrue(
            game_size.fix_or_warn(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertIn("调整后画面是 1467×824", task.info[game_size.NOTICE_KEY])
        # It waited for the picture to follow before giving up.
        self.assertGreaterEqual(clock.now, 1000.0 + game_size.FIX_SETTLE_SECONDS)

    def test_the_new_size_is_read_from_a_new_frame(self):
        # Audit #65: the capture kept the old size until a frame was taken.
        found = executor(1467, 824)
        method = found.device_manager.capture_method
        frames = []

        def get_frame():
            frames.append(1)
            method.width, method.height = window_now

        method.get_frame = get_frame
        window_now = (1467, 824)

        def resize(_executor):
            nonlocal window_now
            window_now = (1920, 1080)  # the window took it; the capture lags
            return ""

        task = Recorder(found)
        clock = Clock()
        self.assertFalse(
            game_size.fix_or_warn(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertTrue(frames)
        self.assertEqual([], task.warnings)
        self.assertLess(clock.now, 1000.0 + game_size.FIX_SETTLE_SECONDS)

    def test_failed_resize_is_not_retried_for_each_child(self):
        found = executor(1600, 900)
        resize = resizes_to(found, size=(1600, 900), reason="窗口无法容纳")
        clock = Clock()
        game_size.fix_or_warn(Recorder(found), resize=resize, sleep=clock.sleep, monotonic=clock)
        second = Recorder(found)
        clock.now += 60
        game_size.fix_or_warn(second, resize=resize, sleep=clock.sleep, monotonic=clock)
        self.assertEqual(1, len(resize.calls))
        self.assertEqual([False], [notify for _text, notify in second.warnings])
        clock.now += game_size.NOTIFY_GAP_SECONDS
        game_size.fix_or_warn(Recorder(found), resize=resize, sleep=clock.sleep, monotonic=clock)
        self.assertEqual(2, len(resize.calls))

    def test_resize_uses_the_home_page_resizer_without_the_running_check(self):
        resizer = mock.Mock()
        fake = SimpleNamespace(resize_game_window=resizer)
        found = executor(1467, 824)
        with mock.patch.dict(sys.modules, {"src.ui.manual_resolution": fake}):
            self.assertEqual("", game_size.resize_to_fix(found))
            resizer.side_effect = RuntimeError("游戏窗口已最小化，请先恢复窗口。")
            self.assertEqual("游戏窗口已最小化，请先恢复窗口。", game_size.resize_to_fix(found))
        resizer.assert_called_with(found.device_manager, (1920, 1080), executor=None)


class PutBackAfterRunTest(unittest.TestCase):
    """Player 2026-11-27: 「开自动会自己把窗口变成全屏，能不能窗口」."""

    def setUp(self):
        reset()

    def _run(self, found, resize, put_back, body=lambda: None):
        task = Recorder(found)
        clock = Clock()
        with game_size.fixed_for_run(
            task, restore=put_back, resize=resize, sleep=clock.sleep, monotonic=clock
        ):
            body()
        return task

    def test_window_is_put_back_when_the_run_ends(self):
        found = executor(1904, 1001)  # a maximised window on a 1080p screen
        resize = remembering(found)
        put_back = PutBack()
        seen = []
        task = self._run(found, resize, put_back, body=lambda: seen.append(len(put_back.entries)))
        self.assertEqual([0], seen)  # not during the run
        self.assertEqual(1, len(put_back.entries))
        self.assertEqual("the window before", put_back.entries[0]["result"])
        self.assertEqual({}, game_size._to_restore)
        self.assertIn("改回原来的大小", task.info[game_size.NOTICE_KEY])

    def test_notice_says_it_covers_the_screen_for_now_and_is_put_back(self):
        found = executor(1600, 900)
        put_back = PutBack()
        task = Recorder(found)
        clock = Clock()
        with game_size.fixed_for_run(
            task, restore=put_back, resize=remembering(found, borderless=True),
            sleep=clock.sleep, monotonic=clock,
        ):
            text = task.info[game_size.NOTICE_KEY]
        self.assertIn("铺满屏幕", text)
        self.assertIn("跑完会改回原来的窗口", text)

    def test_a_framed_resize_does_not_mention_covering_the_screen(self):
        found = executor(1600, 900)
        task = Recorder(found)
        clock = Clock()
        with game_size.fixed_for_run(
            task, restore=PutBack(), resize=remembering(found, borderless=False),
            sleep=clock.sleep, monotonic=clock,
        ):
            text = task.info[game_size.NOTICE_KEY]
        self.assertNotIn("铺满屏幕", text)
        self.assertIn("跑完会改回原来的窗口", text)

    def test_put_back_after_a_stop_or_error_too(self):
        found = executor(1600, 900)
        put_back = PutBack()

        def stopped():
            raise RuntimeError("stopped")

        with self.assertRaises(RuntimeError):
            self._run(found, remembering(found), put_back, body=stopped)
        self.assertEqual(1, len(put_back.entries))

    def test_supported_size_has_nothing_to_put_back(self):
        found = executor(2560, 1440)
        put_back = PutBack()
        self._run(found, remembering(found), put_back)
        self.assertEqual([], put_back.entries)

    def test_only_the_run_that_resized_puts_it_back(self):
        # 一键日常's children find the size fixed and leave the window alone.
        found = executor(1600, 900)
        put_back = PutBack()
        resize = remembering(found)
        child_put_back = PutBack()

        def children():
            for _ in range(3):
                self._run(found, resize, child_put_back)
            self.assertEqual([], put_back.entries)

        self._run(found, resize, put_back, body=children)
        self.assertEqual(1, len(resize.calls))
        self.assertEqual([], child_put_back.entries)
        self.assertEqual(1, len(put_back.entries))

    def test_window_that_could_not_be_put_back_is_logged_not_raised(self):
        found = executor(1600, 900)
        task = self._run(found, remembering(found), PutBack(why="游戏窗口已经关了"))
        self.assertIn("没有改回原来的大小", task.infos[-1][0])
        self.assertIn("游戏窗口已经关了", task.infos[-1][0])

    def test_failed_resize_has_nothing_to_put_back(self):
        found = executor(1600, 900)
        put_back = PutBack()
        self._run(found, resizes_to(found, size=(1600, 900), reason="无法容纳"), put_back)
        self.assertEqual([], put_back.entries)

    def test_put_back_before_the_game_is_closed_happens_once(self):
        # 做完关闭游戏: the window goes back before the game closes, while it
        # still exists; the end of the run then has nothing left to do.
        found = executor(1600, 900)
        put_back = PutBack()
        self._run(
            found, remembering(found), put_back,
            body=lambda: game_size.give_back_now(Recorder(found), restore=put_back),
        )
        self.assertEqual(1, len(put_back.entries))

    def test_batch_close_game_gives_the_window_back_first(self):
        try:
            from src.tasks.DailyBatchTask import DailyBatchTask
        except ImportError as exc:  # pragma: no cover - Windows-only imports
            self.skipTest(str(exc))
        order = []
        batch = object.__new__(DailyBatchTask)
        batch.batch_label = "一键完成日常"
        with (
            mock.patch.object(game_size, "give_back_now", lambda _t: order.append("give back")),
            mock.patch(
                "src.tasks.DailyBatchTask.game_process.close_game",
                lambda: order.append("close") or True,
            ),
        ):
            self.assertTrue(batch._close_game("note"))
        self.assertEqual(["give back", "close"], order)

    def test_put_back_uses_the_home_page_restorer(self):
        restorer = mock.Mock(return_value="")
        fake = SimpleNamespace(restore_game_window=restorer)
        entry = {"manager": "manager", "result": "result"}
        with mock.patch.dict(sys.modules, {"src.ui.manual_resolution": fake}):
            self.assertEqual("", game_size.put_back(entry))
            restorer.side_effect = OSError("SetWindowPos failed")
            self.assertEqual("SetWindowPos failed", game_size.put_back(entry))
        restorer.assert_called_with("manager", "result")

    def test_resize_to_fix_remembers_a_changed_window_only(self):
        found = executor(1600, 900)
        changed = SimpleNamespace(changed=True, borderless=True)
        fake = SimpleNamespace(resize_game_window=mock.Mock(return_value=changed))
        with mock.patch.dict(sys.modules, {"src.ui.manual_resolution": fake}):
            self.assertEqual("", game_size.resize_to_fix(found))
            self.assertIs(changed, game_size._to_restore["result"])
            self.assertTrue(game_size._to_restore["borderless"])
            game_size._to_restore.clear()
            fake.resize_game_window.return_value = SimpleNamespace(changed=False)
            self.assertEqual("", game_size.resize_to_fix(found))
            self.assertEqual({}, game_size._to_restore)


class GuardedRunTest(unittest.TestCase):
    def setUp(self):
        reset()

    def _task(self, size, opt_in=True):
        class Task(BaseBD2Task):
            recover_home_on_failure = opt_in
            start_from_home = opt_in

            @property
            def executor(self):
                return self._executor

            def __init__(self):
                self._action_interval_lock = None
                self._executor = executor(*size)
                self.ran = 0
                self.home_calls = 0
                self.before_calls = 0
                self.info = {}
                self.warnings = []
                self.infos = []

            def run(self):
                self.ran += 1
                return True

            def info_set(self, key, value):
                self.info[key] = value

            def log_info(self, message, notify=False):
                self.infos.append((message, notify))

            def log_warning(self, message, notify=False):
                self.warnings.append((message, notify))

            def _leave_home_after_failed_run(self):
                self.home_calls += 1

            def _go_home_before_run(self):
                self.before_calls += 1

        return Task()

    def test_untested_size_is_fixed_before_the_run(self):
        task = self._task((1467, 824))
        resize = resizes_to(task.executor)
        with mock.patch.object(game_size, "resize_to_fix", resize):
            self.assertTrue(task.run())
        self.assertEqual(1, len(resize.calls))
        self.assertEqual(1, task.ran)
        self.assertEqual(1, task.before_calls)
        self.assertEqual(0, task.home_calls)
        self.assertEqual([], task.warnings)
        self.assertNotIn("状态", task.info)

    def test_window_is_put_back_after_the_run(self):
        task = self._task((1904, 1001))
        put_back = PutBack()
        put_back_during_run = []

        with (
            mock.patch.object(game_size, "resize_to_fix", remembering(task.executor)),
            mock.patch.object(game_size, "put_back", put_back),
            mock.patch.object(
                game_size, "fix_or_warn",
                side_effect=lambda t, **kw: (
                    put_back_during_run.append(len(put_back.entries)),
                    _real_fix_or_warn(t, **kw),
                )[1],
            ),
        ):
            self.assertTrue(task.run())
        self.assertEqual(1, task.ran)
        self.assertEqual([0], put_back_during_run)
        self.assertEqual(1, len(put_back.entries))

    def test_unfixable_size_warns_and_still_runs(self):
        task = self._task((1366, 768))
        resize = resizes_to(task.executor, size=(1366, 768), reason="当前显示器无法容纳")
        with mock.patch.object(game_size, "resize_to_fix", resize):
            self.assertTrue(task.run())
        self.assertEqual(1, task.ran)
        self.assertEqual([True], [notify for _text, notify in task.warnings])

    def test_supported_size_runs_untouched(self):
        task = self._task((2560, 1440))
        resize = resizes_to(task.executor)
        with mock.patch.object(game_size, "resize_to_fix", resize):
            self.assertTrue(task.run())
        self.assertEqual([], resize.calls)
        self.assertEqual([], task.warnings)

    def test_trigger_tasks_are_untouched(self):
        # Auto-login and other trigger tasks must still run on any size.
        task = self._task((1280, 720), opt_in=False)
        resize = resizes_to(task.executor)
        with mock.patch.object(game_size, "resize_to_fix", resize):
            self.assertTrue(task.run())
        self.assertEqual([], resize.calls)
        self.assertEqual(1, task.ran)


class KeepFixedTest(unittest.TestCase):
    """Player 2026-12-07 (v0.5.20, 塔洛斯, 150%): every capture of the run was
    1980x1113 though runs start by setting 1920x1080; on Leo's 4K PC the game
    set its window back to the size in its own settings by itself.  During a
    run a drifted size is set back (Leo 「用戶沒有1920 1080就把它調好」)."""

    def setUp(self):
        reset()
        game_size._in_run["depth"] = 0
        game_size._last_refix["at"] = float("-inf")
        self.addCleanup(game_size._in_run.update, depth=0)

    def in_run(self):
        game_size._in_run["depth"] = 1

    def test_outside_a_run_nothing_is_resized(self):
        found = executor(1980, 1113)
        resize = resizes_to(found)
        self.assertFalse(game_size.keep_fixed(Recorder(found), resize=resize))
        self.assertEqual([], resize.calls)

    def test_a_good_size_is_left_alone(self):
        self.in_run()
        found = executor(1920, 1080)
        resize = resizes_to(found)
        self.assertFalse(game_size.keep_fixed(Recorder(found), resize=resize))
        self.assertEqual([], resize.calls)

    def test_a_drifted_size_is_set_back_and_said(self):
        self.in_run()
        found = executor(1980, 1113)
        resize = resizes_to(found)
        task = Recorder(found)
        clock = Clock()
        self.assertTrue(
            game_size.keep_fixed(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertEqual([found], resize.calls)
        self.assertEqual((1920, 1080), game_size.current_size(found))
        self.assertIn("1980×1113", task.info[game_size.NOTICE_KEY])
        self.assertIn("已重新调成 1920×1080", task.infos[0][0])
        self.assertEqual([], task.warnings)

    def test_the_window_from_before_the_run_is_what_goes_back(self):
        self.in_run()
        found = executor(1980, 1113)
        game_size._to_restore.update(id=7, manager="m", result="before the run", borderless=False)
        clock = Clock()
        game_size.keep_fixed(
            Recorder(found), resize=remembering(found), sleep=clock.sleep, monotonic=clock
        )
        self.assertEqual("before the run", game_size._to_restore["result"])
        self.assertEqual(7, game_size._to_restore["id"])

    def test_a_run_that_started_at_a_good_size_keeps_it(self):
        # Nothing to give back: the window stays 1920x1080 after the run.
        self.in_run()
        found = executor(1980, 1113)
        clock = Clock()
        game_size.keep_fixed(
            Recorder(found), resize=remembering(found), sleep=clock.sleep, monotonic=clock
        )
        self.assertEqual({}, game_size._to_restore)

    def test_not_resized_on_every_frame(self):
        self.in_run()
        found = executor(1980, 1113)
        resize = resizes_to(found, size=(1980, 1113))
        clock = Clock()
        task = Recorder(found)
        game_size.keep_fixed(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        game_size._last_failed_fix["at"] = 0.0  # only the gap is checked here
        clock.now += 5
        self.assertFalse(
            game_size.keep_fixed(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertEqual(1, len(resize.calls))

    def test_a_drift_that_cannot_be_set_back_warns_and_the_run_goes_on(self):
        self.in_run()
        found = executor(1980, 1113)
        resize = resizes_to(found, size=(1980, 1113), reason="窗口没有稳定到目标分辨率")
        task = Recorder(found)
        clock = Clock()
        self.assertFalse(
            game_size.keep_fixed(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertEqual(1, len(task.warnings))
        self.assertIn("没能调回 1920×1080（窗口没有稳定到目标分辨率）", task.warnings[0][0])
        # and is not tried again on the next frames
        clock.now += game_size.REFIX_GAP_SECONDS + 1
        self.assertFalse(
            game_size.keep_fixed(task, resize=resize, sleep=clock.sleep, monotonic=clock)
        )
        self.assertEqual(1, len(resize.calls))

    def test_fixed_for_run_marks_the_run(self):
        found = executor(1920, 1080)
        task = Recorder(found)
        with game_size.fixed_for_run(task, resize=resizes_to(found)):
            self.assertEqual(1, game_size._in_run["depth"])
        self.assertEqual(0, game_size._in_run["depth"])
        with self.assertRaises(RuntimeError):
            with game_size.fixed_for_run(task, resize=resizes_to(found)):
                raise RuntimeError("stopped")
        self.assertEqual(0, game_size._in_run["depth"])

    def test_capture_frame_looks_again_after_setting_it_back(self):
        import numpy as np

        drifted = np.zeros((1113, 1980, 3), np.uint8)
        fixed = np.zeros((1080, 1920, 3), np.uint8)
        frames = iter([drifted, fixed])
        task = object.__new__(BaseBD2Task)
        task.next_frame = lambda: next(frames)
        info = {}
        task.info_set = info.__setitem__
        with (
            mock.patch.object(game_size, "keep_fixed", return_value=True) as keep,
            mock.patch.object(
                BaseBD2Task, "capture_method_name", new_callable=mock.PropertyMock,
                return_value="WGC",
            ),
        ):
            frame = BaseBD2Task.capture_frame(task)
        keep.assert_called_once_with(task)
        self.assertIs(fixed, frame)
        self.assertEqual("1920x1080", info["游戏分辨率"])


class FullScreenTest(unittest.TestCase):
    """Players 2026-12-24 on 16:10 screens: 「画面会缩小，然后点半天点不到返回主页」,
    and Leo: 「工具不會提示嗎」.  On a screen the tool cannot use the player is
    told what is wrong and what to change, and the game is not shrunk again
    and again."""

    def setUp(self):
        reset()
        game_size._in_run["depth"] = 0
        game_size._last_refix["at"] = float("-inf")
        self.addCleanup(game_size._in_run.update, depth=0, told=None)
        self.full = True
        patcher = mock.patch.object(game_size, "fills_screen", lambda _executor: self.full)
        patcher.start()
        self.addCleanup(patcher.stop)
        # 2880x1800 with the bars cut: the picture is 2880x1620.
        self.found = executor(2880, 1620)
        self.show(2880, 1620, window=(2880, 1800))
        self.clock = Clock()
        self.task = Recorder(self.found)

    def show(self, width, height, window=None):
        method = self.found.device_manager.capture_method
        method.width, method.height = width, height
        method.__dict__["_ok_bd2_window_size"] = window or (width, height)

    def resize(self, reason=""):
        calls = []

        def run(_executor):
            calls.append(1)
            if not reason:
                self.show(1920, 1080)
                self.full = False
            return reason

        run.calls = calls
        return run

    def start(self, resize):
        return game_size.fix_or_warn(
            self.task, resize=resize, sleep=self.clock.sleep, monotonic=self.clock
        )

    def look(self, resize):
        return game_size.keep_fixed(
            self.task, resize=resize, sleep=self.clock.sleep, monotonic=self.clock
        )

    def check_told(self, text):
        self.assertTrue(player_fix.is_fix(text))
        size = "2560×1440 或 1920×1080"
        for words in ("2880×1800", "不是 16:9", "黑边", "显示设置", size, "窗口模式"):
            self.assertIn(words, text)
        self.assertNotIn("3840×2160；", text)  # larger than the screen
        self.assertNotIn("串流", text)  # a laptop's own screen
        self.assertLessEqual(len(text), problem_report.NOTE_CHARS)

    def test_a_refused_resize_says_what_to_change(self):
        self.assertTrue(self.start(self.resize("游戏现在是全屏")))
        (text, notify), = self.task.warnings
        self.assertTrue(notify)
        self.check_told(text)
        self.assertNotIn(player_fix.PREFIX, self.task.info[game_size.NOTICE_KEY])

    def test_the_game_back_at_full_screen_is_told_not_shrunk_again(self):
        self.assertFalse(self.start(self.resize()))
        self.assertEqual([], self.task.warnings)
        self.assertIn("2880×1800", self.task.infos[0][0])
        game_size._in_run["depth"] = 1
        self.show(2880, 1620, window=(2880, 1800))  # the game's own 全屏 again
        self.full = True
        resize = self.resize()
        for _ in range(4):
            self.assertFalse(self.look(resize))
            self.clock.now += game_size.REFIX_GAP_SECONDS + 1
        self.assertEqual([], resize.calls)
        (text, notify), = self.task.warnings  # once, not every 20 s
        self.assertTrue(notify)
        self.check_told(text)
        self.assertIn("又自己变回全屏", text)
        # The next task leaves the window alone too, and says so again.
        self.assertTrue(self.start(resize))
        self.assertEqual([], resize.calls)

    def test_put_back_by_the_run_is_not_the_game_jumping_back(self):
        game_size._to_restore.update(id=1, manager="m", result="r", borderless=True)
        game_size._full_screen["tried"] = (2880, 1800)
        game_size.give_back_now(self.task, restore=lambda _entry: "")
        resize = self.resize()
        self.assertFalse(self.start(resize))
        self.assertEqual([1], resize.calls)

    def test_a_window_is_set_back_as_before(self):
        self.start(self.resize())
        game_size._in_run["depth"] = 1
        self.show(1980, 1113)  # a window, not the whole screen
        resize = self.resize()
        self.assertTrue(self.look(resize))
        self.assertEqual([1], resize.calls)

    def test_a_16_9_screen_of_another_size_is_not_called_non_16_9(self):
        text = game_size.screen_message((3200, 1800))
        self.assertNotIn("16:9", text)
        self.assertIn("2560×1440 或 1920×1080", text)

    def test_a_tablet_stream_is_still_named(self):
        self.assertIn("串流", game_size.screen_message((2732, 2048)))

    def test_a_screen_too_small_is_told_so(self):
        text = game_size.screen_message((1680, 1050))
        self.assertIn("放不下 1920×1080", text)
        self.assertNotIn("显示设置", text)

    def test_a_2560x1600_screen_is_told_nothing(self):
        self.show(2560, 1440, window=(2560, 1600))
        resize = self.resize()
        self.assertFalse(self.start(resize))
        self.assertEqual(([], [], []), (resize.calls, self.task.warnings, self.task.infos))

    def test_every_problem_of_the_run_leads_with_it(self):
        problem_report.install_log_ring()
        problem_report.begin(SimpleNamespace(name="每日跑商"))
        self.addCleanup(problem_report._drop)
        self.start(self.resize("游戏现在是全屏"))
        # Hundreds of lines later the summary still starts with the cause.
        current = problem_report._current
        logs = problem_report._logs(current, current["started"] + 9999)
        record = {"label": "每日跑商", "problem": {"stage": "回主页", "logs": logs}}
        self.check_told(player_fix.PREFIX + problem_image.fix_text(record))
        self.show(1920, 1080)
        self.start(self.resize())  # a fine size now: no longer said
        self.assertEqual("", current["standing_fix"])


class BatchTest(unittest.TestCase):
    def test_batch_fixes_the_size_once_then_runs_its_children(self):
        try:
            from src.tasks.DailyBatchTask import DailyBatchTask
        except ImportError as exc:  # pragma: no cover - Windows-only imports
            self.skipTest(str(exc))

        found = executor(1600, 900)

        class Batch(DailyBatchTask):
            executor = found

        batch = object.__new__(Batch)
        batch.config = {"启用": True}
        batch.info = {}
        batch.log_info = mock.Mock()
        batch.log_warning = mock.Mock()
        batch.info_set = lambda key, value: batch.info.__setitem__(key, value)
        batch._auto_login_pending = lambda: False
        batch._take_run_mode = lambda mode: mode
        batch._run_children = mock.Mock(return_value=True)
        batch._begin_report = mock.Mock()
        reset()
        resize = resizes_to(found)
        with (
            mock.patch.object(game_size, "resize_to_fix", resize),
            mock.patch("src.tasks.DailyBatchTask.run_report.finish"),
        ):
            self.assertTrue(batch.run())
        self.assertEqual(1, len(resize.calls))
        batch._run_children.assert_called_once()
        self.assertIn("已自动调成 1920×1080", batch.info[game_size.NOTICE_KEY])
        batch.log_warning.assert_not_called()

    def test_batch_puts_the_window_back_after_its_children(self):
        try:
            from src.tasks.DailyBatchTask import DailyBatchTask
        except ImportError as exc:  # pragma: no cover - Windows-only imports
            self.skipTest(str(exc))

        found = executor(1904, 1001)
        put_back = PutBack()

        class Batch(DailyBatchTask):
            executor = found

        batch = object.__new__(Batch)
        batch.config = {"启用": True}
        batch.info = {}
        batch.log_info = mock.Mock()
        batch.log_warning = mock.Mock()
        batch.info_set = lambda key, value: batch.info.__setitem__(key, value)
        batch._auto_login_pending = lambda: False
        batch._take_run_mode = lambda mode: mode
        batch._run_children = mock.Mock(
            side_effect=lambda _mode: not put_back.entries  # still resized meanwhile
        )
        batch._begin_report = mock.Mock()
        reset()
        with (
            mock.patch.object(game_size, "resize_to_fix", remembering(found)),
            mock.patch.object(game_size, "put_back", put_back),
            mock.patch("src.tasks.DailyBatchTask.run_report.finish"),
        ):
            self.assertTrue(batch.run())
        self.assertEqual(1, len(put_back.entries))


if __name__ == "__main__":
    unittest.main()
