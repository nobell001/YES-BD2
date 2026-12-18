"""Live 2K 桌面分身 2026-12-18 12:26-12:34 (Taipei): 回到主页 sat on
「等待自动登录完成」 for eight and a half minutes.

The game had logged in again (the clone was closed and opened by another
test) and 主页 was covered by the day's login reward popups (「成长支援30日」,
then 「3.5 Anniversary 登入活动2」).  The tool opened in the clone got the job
回到主页 from outside; clone_flow made the single task wait for the
auto-login.  The log (/mnt/project-files/login-reward-popup-1218/) shows on
every look: 小屋按钮 0.912, 主页抽抽乐 OCR 「抽抽乐」, 小屋亮度比例 0.413, state
waiting.  So:

1. Before its login the auto-login only waited for a login screen; a 主页
   dimmed under a popup was never cleared (after its own login it is).
2. It counted only a waiting 一键日常/周常 as 「有任务在等登录」: with the
   single 桌面分身 task waiting it stopped looking after 60 s (「暂停识别」,
   12:27:12) and its quiet check (go home the recovery way) never ran.

Both 简中 and 繁中 clients (the 繁中 OCR is turned into 简中 words first).
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.trigger import AutoLoginTask as module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult
from src.utils import game_language, game_text, login_waiters

FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)
MISS = MatchResult(-1.0, (0, 0), (0, 0), pixel_score=-1.0)
HOME_BUTTON = MatchResult(0.912, (40, 900), (80, 80), pixel_score=0.9)  # 12:26:09 log
COVERED_RATIO = 0.413  # 小屋亮度比例 under the 成长支援30日 popup
GAME = frozenset({4242})
OPENED_LONG_AGO = 1_000.0
WALL_NOW = 100_000.0


def gacha_text_from_ocr(raw: str, traditional: bool) -> str:
    """The home 抽抽乐 OCR as the task gets it (fix_boxes turns 繁中 into 简中)."""
    box = SimpleNamespace(name=raw)
    with mock.patch.object(game_language, "client_is_traditional", lambda: traditional):
        game_text.fix_boxes([box])
    return box.name


class WaitingJob:
    """clone_flow's waiting job, as the probe it registers reads it."""

    def __init__(self):
        self.name = ""
        patcher = mock.patch.object(login_waiters, "_probes", [lambda: self.name])
        patcher.start()
        self.stop = patcher.stop


class LoginTaskHarness(unittest.TestCase):
    def setUp(self):
        self.now = 5_000.0
        self.wall = WALL_NOW
        self.opened = (GAME, OPENED_LONG_AGO)
        self.batch_waiting = False
        self.job = WaitingJob()
        self.addCleanup(self.job.stop)
        for target, name, value in (
            (module, "monotonic", lambda: self.now),
            (module, "wall_time", lambda: self.wall),
            (module.game_process, "game_opened", lambda: self.opened),
            (module, "game_running", lambda: True),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        task = AutoLoginTask.__new__(AutoLoginTask)
        task.config = {}
        task._finished = False
        task._state = "waiting"
        task.trigger_interval = 0
        task.last_trigger_time = 0
        task._no_login_signal_since = None
        task._rest_pids = None
        task._quiet_spans = 0
        task._login_retry_not_before = 0.0
        task._login_clicked_at = None
        task._last_clear_click_at = 0.0
        task._clear_clicks = 0
        task._home_bright_since = None
        task.info = {}
        task.logs = []
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda message, **_k: task.logs.append(message)
        task.log_warning = lambda message, **_k: task.logs.append(message)
        task._gated_batch_waiting = lambda: self.batch_waiting
        task._gated_batch_label = lambda: "一键完成日常"
        task._game_gone_limit = lambda: 420.0
        task._login_page_ocr = lambda _frame: ([], "")
        task._maintenance_blocks = lambda *_a: False
        task._terms_dialog_blocks = lambda *_a: False
        task._server_notice_blocks = lambda *_a: False
        task._find_update_download_button = lambda *_a: None
        task._download_progress_text = lambda *_a: ""
        task._match = lambda _frame, _spec: MISS
        task._is_browndustx_confirm = lambda *_a: False
        task._find_browndustx_confirm_ocr_box = lambda *_a: None
        task._is_browndustx_present = lambda *_a: False
        task._title_without_touch = lambda *_a: False
        task._game_draws_nothing = lambda _frame: False
        task.capture_frame = lambda: FRAME
        task._passes = lambda match, _spec: match.score >= 0.8
        task._home_ratio_threshold = lambda: 0.85
        task._page_title_over_home = lambda: ""
        task._field_shown = lambda: False
        task._sleep_after_recognition = lambda: None
        task._percent_config = lambda _key: 0.088
        task.operate_click = lambda *_a, **_k: self.taps.append(self.now)
        task.close_popup_or_tap_blank = lambda _label, tap: (tap(), "blank")[1]
        self.recovered = []
        task._finish_by_recovery = lambda: self.recovered.append(self.now) or False
        self.taps = []
        self.gacha = "抽抽乐"
        task._home_confirmation_signals = lambda _frame: (
            False,
            HOME_BUTTON,
            module.HOME_BUTTON_TEMPLATE,
            COVERED_RATIO,
            self.gacha,
        )
        self.task = task

    def tick(self, seconds=1.0):
        self.now += seconds
        self.wall += seconds
        if AutoLoginTask.should_trigger(self.task):
            AutoLoginTask.run(self.task)
            return True
        return False

    def play(self, seconds):
        return sum(1 for _ in range(int(seconds)) if self.tick())


class CoveredHomeClearedTest(LoginTaskHarness):
    def test_clone_job_waiting_clears_the_reward_popup_at_once_cn(self):
        self.job.name = "回到主页"
        self.tick()
        self.assertEqual("clearing", self.task._state)
        self.assertEqual(1, len(self.taps))
        self.assertTrue(any("被弹窗盖住变暗" in line and "回到主页" in line for line in self.task.logs))

    def test_clone_job_waiting_clears_the_reward_popup_at_once_tw(self):
        self.gacha = gacha_text_from_ocr("抽抽樂", traditional=True)
        self.job.name = "回到主頁"
        self.tick()
        self.assertEqual("clearing", self.task._state)
        self.assertEqual(1, len(self.taps))

    def test_batch_waiting_clears_it_too(self):
        self.batch_waiting = True
        self.tick()
        self.assertEqual("clearing", self.task._state)
        self.assertEqual(1, len(self.taps))

    def test_nobody_waiting_leaves_the_players_popup_alone(self):
        self.play(30)
        self.assertEqual("waiting", self.task._state)
        self.assertEqual([], self.taps)

    def test_a_page_over_the_dimmed_home_is_not_tapped(self):
        self.job.name = "回到主页"
        self.task._page_title_over_home = lambda: "通行证"
        self.play(5)
        self.assertEqual("waiting", self.task._state)
        self.assertEqual([], self.taps)

    def test_dim_without_the_home_cues_is_not_a_covered_home(self):
        self.job.name = "回到主页"
        self.gacha = ""
        self.play(5)
        self.assertEqual("waiting", self.task._state)
        self.assertEqual([], self.taps)


class SingleCloneJobCountsAsWaitingTest(LoginTaskHarness):
    """Any screen the auto-login does not know (not only a covered 主页)."""

    def setUp(self):
        super().setUp()
        # Not 主页 at all (e.g. the fishing page): nothing to clear.
        self.task._home_confirmation_signals = lambda _frame: (
            False,
            MISS,
            module.HOME_BUTTON_TEMPLATE,
            0.0,
            "",
        )

    def test_the_rest_never_starts_while_the_job_waits(self):
        self.job.name = "回到主页"
        self.assertEqual(300, self.play(300))
        self.assertIsNone(self.task._rest_pids)

    def test_the_job_wakes_a_rest_that_had_started(self):
        self.play(module.IDLE_REST_QUIET_SECONDS + 2)
        self.assertIsNotNone(self.task._rest_pids)  # nobody waited: rest as before
        self.job.name = "回到主页"
        self.assertTrue(self.tick())
        self.assertIsNone(self.task._rest_pids)

    def test_the_quiet_check_goes_home_for_the_job(self):
        self.job.name = "自动钓鱼"
        self.play(module.PRELOGIN_QUIET_RECOVERY_SECONDS + 3)
        self.assertEqual(1, len(self.recovered))
        self.assertTrue(any("自动钓鱼仍在等待登录完成" in line for line in self.task.logs))


class CloneFlowProbeTest(unittest.TestCase):
    def test_clone_flow_reports_its_waiting_job(self):
        from src.ui.shell import clone_flow

        self.assertIn(clone_flow._waiting_job_name, login_waiters._probes)
        self.addCleanup(clone_flow._waiting_job.clear)
        clone_flow._waiting_job.clear()
        self.assertEqual("", login_waiters.waiting_task())
        clone_flow._waiting_job.update(task=SimpleNamespace(name="回到主页"), run_mode=None, until=9e12)
        self.assertEqual("回到主页", login_waiters.waiting_task())
        clone_flow.drop_waiting_job()
        self.assertEqual("", login_waiters.waiting_task())

    def test_a_broken_probe_counts_as_nobody(self):
        def broken():
            raise RuntimeError("boom")

        with mock.patch.object(login_waiters, "_probes", [broken]):
            self.assertEqual("", login_waiters.waiting_task())


if __name__ == "__main__":
    unittest.main()
