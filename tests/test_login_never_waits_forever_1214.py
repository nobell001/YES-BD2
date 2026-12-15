"""The login never waits forever (Leo's own 4K 桌面分身 logs, 2026-12-10/14).

1. 2026-12-10 18:18: the game showed 「与服务器断开连接。重新开始游戏(-6)」
   over its title.  The running item's way home saw the title behind it and
   handed over to the auto-login; the auto-login never pressed the notice's
   确认 either, so 一键日常 waited 36 minutes (until the tool was closed).
2. 2026-12-14 00:53: 一键日常 started on the fishing scene.  The auto-login
   found neither the login nor a known game page and warned every 3 minutes
   for 16 minutes (until the tool was closed).
"""

import unittest
from time import monotonic
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery, run_report
from src.tasks.DailyBatchTask import DailyBatchTask
from src.tasks.trigger import AutoLoginTask as login_module
from src.tasks.trigger.AutoLoginTask import (
    PRELOGIN_QUIET_RECOVERY_SECONDS,
    SERVER_NOTICE_PRESSES_MAX,
    AutoLoginTask,
)
from src.utils import game_text, known_popups

FRAME = np.zeros((1080, 1920, 3), dtype=np.uint8)


def _box(name, x=900, y=640):
    return SimpleNamespace(name=name, x=x, y=y, width=60, height=30)


# As OCR read them: 简中 live (4K 2026-12-10), 繁中 live (4K 2026-11-06).
NOTICE_CN = ["说明", "与服务器断开连接。重新开始游戏(-6)", "确认"]
NOTICE_TW = ["公告", "與伺服器連接中斷。重新開始遊戲（-6)", "確認"]
# The title behind it: the version and UID lines in the top-left corner.
TITLE_BEHIND = [("v2.38.11(FHD-902:727)", 275, 45), ("UID:20756418", 275, 90)]


def _notice(names, tw=False):
    return [_box(game_text.to_tool_text(name, True) if tw else name) for name in names]


class _Batch:
    def __init__(self):
        self._start_after_login = True
        self.calls = []

    def cancel_resume(self):
        self.calls.append("cancel_resume")
        self._start_after_login = False

    def disable(self):
        self.calls.append("disable")


def _task(batch=None, state="waiting"):
    task = object.__new__(AutoLoginTask)
    task.config = {}
    task._state = state
    task._ocr_box_center = lambda box: (box.x + box.width / 2, box.y + box.height / 2)
    task.clicks = []
    task.warnings = []
    task.operate_click = lambda x, y, after_sleep=0: task.clicks.append((x, y))
    task.info_set = lambda *_a, **_k: None
    task.log_info = lambda *_a, **_k: None
    task.log_warning = lambda message, notify=False: task.warnings.append((message, notify))
    task._title_held_for = lambda: SimpleNamespace(reset=lambda: None)
    task._executor = SimpleNamespace(
        get_task_by_class=lambda cls: batch if cls is DailyBatchTask else None
    )
    return task


class DisconnectNoticeReadTest(unittest.TestCase):
    def test_the_live_wordings_are_server_notices(self):
        for names, tw in ((NOTICE_CN, False), (NOTICE_TW, False), (NOTICE_TW, True)):
            with self.subTest(names=names, tw=tw):
                boxes = _notice(names, tw)
                error = known_popups.server_error(boxes)
                self.assertIsNotNone(error)
                self.assertEqual("-6", error.code)
                self.assertTrue(error.disconnected)
                self.assertIs(boxes[-1], error.confirm)


class RecoveryPressesTheNoticeOverTheTitleTest(unittest.TestCase):
    def _handle(self, names):
        boxes = [_box(name) for name in names] + [_box(t, x, y) for t, x, y in TITLE_BEHIND]
        clicks = []
        task = SimpleNamespace(
            capture_frame=lambda: FRAME,
            _ocr_box_center=lambda box: (box.x + box.width / 2, box.y + box.height / 2),
            operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
        )
        vision = SimpleNamespace(ocr_boxes=lambda *_a: boxes)
        return recovery._handle_dialog(task, vision), clicks

    def test_cn(self):
        outcome, clicks = self._handle(NOTICE_CN)
        self.assertEqual("dismissed", outcome)
        self.assertEqual(1, len(clicks))

    def test_tw(self):
        outcome, clicks = self._handle(NOTICE_TW)
        self.assertEqual("dismissed", outcome)
        self.assertEqual(1, len(clicks))

    def test_the_title_alone_still_goes_to_the_login(self):
        outcome, clicks = self._handle([])
        self.assertEqual("title", outcome)
        self.assertEqual([], clicks)


class AutoLoginPressesServerNoticeTest(unittest.TestCase):
    def _run(self, tw):
        batch = _Batch()
        task = _task(batch)
        boxes = _notice(NOTICE_TW if tw else NOTICE_CN, tw)
        clock = [1000.0]
        with mock.patch.object(login_module, "monotonic", lambda: clock[0]), mock.patch.object(
            run_report, "active", lambda: None
        ), mock.patch.object(run_report, "begin") as begin, mock.patch.object(
            run_report, "set_notice"
        ) as notice, mock.patch.object(run_report, "finish"), mock.patch.object(
            login_module.scheduled_start, "take_run_pending", lambda: False
        ):
            self.assertTrue(task._server_notice_blocks(boxes))
            self.assertEqual(1, len(task.clicks))
            # A look a moment later presses nothing more.
            clock[0] += 1.0
            self.assertTrue(task._server_notice_blocks(boxes))
            self.assertEqual(1, len(task.clicks))
            for _ in range(SERVER_NOTICE_PRESSES_MAX - 1):
                clock[0] += 30.0
                self.assertTrue(task._server_notice_blocks(boxes))
            self.assertEqual(SERVER_NOTICE_PRESSES_MAX, len(task.clicks))
            self.assertEqual([], batch.calls)
            # Still there after 3 presses: the run is cancelled with the reason.
            clock[0] += 30.0
            self.assertFalse(task._server_notice_blocks(boxes))
            self.assertEqual(["cancel_resume", "disable"], batch.calls)
            begin.assert_called_once()
            self.assertIn("别的电脑或手机", notice.call_args[0][0])
            self.assertEqual(SERVER_NOTICE_PRESSES_MAX, len(task.clicks))
            # Nothing more is pressed while it stays.
            clock[0] += 30.0
            self.assertFalse(task._server_notice_blocks(boxes))
            self.assertEqual(SERVER_NOTICE_PRESSES_MAX, len(task.clicks))
        self.assertTrue(task.warnings[0][1])  # the first press tells the player
        self.assertTrue(task.warnings[-1][1])  # and so does the cancel

    def test_cn(self):
        self._run(False)

    def test_tw(self):
        self._run(True)

    def test_after_the_login_press_the_login_starts_over(self):
        task = _task(_Batch(), state="waiting_home")
        task._login_clicked_at = 5.0
        self.assertTrue(task._server_notice_blocks(_notice(NOTICE_CN)))
        self.assertEqual(1, len(task.clicks))
        self.assertEqual("waiting", task._state)
        self.assertIsNone(task._login_clicked_at)

    def test_presses_long_ago_do_not_count(self):
        task = _task(_Batch())
        task._server_notice_presses = [0.0, 1.0, 2.0]
        with mock.patch.object(login_module, "monotonic", lambda: 2000.0):
            self.assertTrue(task._server_notice_blocks(_notice(NOTICE_CN)))
        self.assertEqual(1, len(task.clicks))

    def test_no_notice_no_press(self):
        task = _task(_Batch())
        self.assertFalse(task._server_notice_blocks([_box("TOUCH TO START")]))
        self.assertEqual([], task.clicks)


class QuietLoginWaitEndsTest(unittest.TestCase):
    def _quiet_round(self, task):
        task._no_login_signal_since = monotonic() - PRELOGIN_QUIET_RECOVERY_SECONDS - 1
        return task._quiet_prelogin_recovery()

    def test_unknown_screen_tries_home_then_gives_up(self):
        batch = _Batch()
        task = _task(batch)
        task._finish_by_recovery = lambda: False
        homes = []
        with mock.patch.object(
            recovery, "recover_to_home", lambda _task: homes.append(1) or False
        ), mock.patch.object(run_report, "active", lambda: None), mock.patch.object(
            run_report, "begin"
        ), mock.patch.object(run_report, "set_notice") as notice, mock.patch.object(
            run_report, "finish"
        ), mock.patch.object(
            login_module.scheduled_start, "take_run_pending", lambda: False
        ), mock.patch(
            "src.utils.run_notify.after_problem", lambda *_a: None
        ):
            self.assertFalse(self._quiet_round(task))  # 3 min: warn, as before
            self.assertEqual([], homes)
            self.assertFalse(self._quiet_round(task))  # 6 min: the way home is tried
            self.assertEqual([1], homes)
            self.assertEqual([], batch.calls)
            self.assertTrue(self._quiet_round(task))  # 9 min: given up with the reason
        self.assertEqual(["cancel_resume", "disable"], batch.calls)
        self.assertIn("认不出", notice.call_args[0][0])

    def test_the_way_home_that_works_ends_the_login(self):
        batch = _Batch()
        task = _task(batch)
        task._finish_by_recovery = lambda: False
        task.mark_logged_in = lambda: None
        task._set_stage = lambda *_a: None
        task._set_action = lambda *_a: None
        released = []
        task._release_login_gated_batch = lambda: released.append(1)
        with mock.patch.object(recovery, "recover_to_home", lambda _task: True), mock.patch(
            "src.utils.run_notify.after_problem", lambda *_a: None
        ):
            self.assertFalse(self._quiet_round(task))
            self.assertTrue(self._quiet_round(task))
        self.assertEqual([1], released)
        self.assertEqual("done", task._state)
        self.assertEqual([], batch.calls)

    def test_the_browndustx_panel_is_never_given_up_on(self):
        batch = _Batch()
        task = _task(batch, state="browndustx")
        task._finish_by_recovery = lambda: False
        with mock.patch.object(
            recovery, "recover_to_home", lambda _task: self.fail("no presses on the login")
        ), mock.patch("src.utils.run_notify.after_problem", lambda *_a: None):
            for _ in range(5):
                self.assertFalse(self._quiet_round(task))
        self.assertEqual([], batch.calls)


if __name__ == "__main__":
    unittest.main()
