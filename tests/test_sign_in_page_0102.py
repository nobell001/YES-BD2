"""The game asks for its account (「Sign in with Google / Apple / E-mail」).

YES-BD2 PR #142 (954708775): the saved login runs out now and then.  The tool
said nothing about it for 3 minutes, tried back, H and Esc after 6 and called
the run off after 9.  Now: one reminder after 5 s, one on the phone after a
minute, the run goes on once the player signed in, called off after 10
minutes; nothing is ever pressed on the page.

No picture of the page is at hand: its words are the PR's and Leo's (「其實他
只有sign in with」, 2027-01-02).
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery
from src.tasks.trigger import AutoLoginTask as login_module
from src.tasks.trigger.AutoLoginTask import AutoLoginTask, MatchResult
from src.utils import run_notify, sign_in_page

PAGE = ["v2.42.10(FHD-ion:e)", "Sign in with Google", "Sign in with Apple", "Sign in with E-mail"]
TITLE = ["TOUCH TO START"]


def _box(name):
    return SimpleNamespace(name=name, x=900, y=700, width=200, height=40)


def _boxes(names):
    return [_box(name) for name in names]


class WordsTest(unittest.TestCase):
    def test_the_page(self):
        for names in (
            PAGE,
            ["SIGN IN WITH GOOGLE", "Sign in with E - mail"],
            ["Sign ln with Google", "S1gn in wlth Apple"],
            ["Sign in with", "Google", "Sign in with", "Apple"],
        ):
            with self.subTest(names=names):
                self.assertTrue(sign_in_page.shown(_boxes(names)))

    def test_not_the_page(self):
        for names in (
            [],
            None,
            ["Google", "Apple", "E-mail"],
            ["Sign in with Apple", "Sign in with Apple"],
            ["Sign in with Google"],
            TITLE + PAGE,  # signed in, the title waits for a tap
            ["BrownDustX", "CONFIRM"],
            ["设定", "账号", "Google", "Apple"],
            ["設定", "帳號", "Google", "Apple"],
        ):
            with self.subTest(names=names):
                self.assertFalse(sign_in_page.shown(_boxes(names or [])))


class _Login(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        for patch in (
            mock.patch.object(login_module, "monotonic", lambda: self.now),
            mock.patch.object(run_notify, "after_problem", self._phone),
            mock.patch.object(login_module.login_waiters, "waiting_task", lambda: self.clone_job),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.phone = []
        self.clone_job = ""

    def _phone(self, why, start=None):
        self.phone.append(why)
        return True

    def _task(self, texts=PAGE, state="waiting", waits=True):
        task = object.__new__(AutoLoginTask)
        task.config = {"BrownDustX OCR 阈值": 0.2, "登录后主页总等待秒数": 300.0}
        task.info, task.warnings, task.clicks = {}, [], []
        task.texts = list(texts)
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = lambda *_a, **_k: None
        task.log_warning = lambda message, **k: task.warnings.append((message, k.get("notify", False)))
        task.sleep = lambda *_a, **_k: None
        task.ocr = lambda *_a, **_k: _boxes(task.texts)
        task.operate_click = lambda *a, **_k: task.clicks.append(a)
        task.capture_frame = lambda: np.zeros((10, 10, 3), dtype=np.uint8)
        # Every template "hits": nothing may be pressed while the page is up.
        task._match = lambda _f, _s: MatchResult(0.99, (0, 0), (1, 1), pixel_score=0.99)
        task._home_confirmation_signals = lambda _f: (False, None, None, 0.0, "")
        task._game_draws_nothing = lambda _f: False
        task._clear_popups_until_home = lambda *_a, **_k: task.clicks.append("clear") or False
        task._click_login_after_touch = lambda *_a, **_k: task.clicks.append("login")
        task._state, task._finished = state, False
        task._login_clicked_at = None
        task._login_retry_not_before = 0.0
        task._no_login_signal_since = None
        task._last_confirm_click_at = task._last_download_click_at = 0.0
        task.batch = SimpleNamespace(_start_after_login=waits, info={}, name="一键完成日常")
        task.batch.info_set = lambda key, value: task.batch.info.__setitem__(key, value)
        task.cancelled = []

        def cancel(mode, note):
            task.cancelled.append((mode, note))
            task.batch._start_after_login = False

        task._cancel_with_report = cancel
        task._executor = SimpleNamespace(get_task_by_class=lambda _cls: task.batch, onetime_tasks=[])
        return task

    def _look(self, task, *seconds):
        for second in seconds:
            self.now = 1000.0 + second
            task.run()


class ReminderTest(_Login):
    def test_one_reminder_after_five_seconds_and_nothing_pressed(self):
        task = self._task()
        self._look(task, 0, 1, 4)
        self.assertEqual([], task.warnings)
        self.assertFalse(task.waiting_on_sign_in())
        self._look(task, 5, 6, 30)
        self.assertEqual([(f"自动登录：{sign_in_page.SIGN_IN_MESSAGE}", True)], task.warnings)
        self.assertTrue(task.waiting_on_sign_in())
        self.assertEqual("等你登录游戏账号", task.info["状态"])
        self.assertIn("登录账号", task.batch.info["状态"])
        self.assertEqual([], task.clicks)

    def test_the_phone_once_after_a_minute_only_for_a_waiting_run(self):
        task = self._task()
        self._look(task, 0, 5, 59)
        self.assertEqual([], self.phone)
        self._look(task, 60, 61, 300)
        self.assertEqual([run_notify.SIGN_IN_NEEDED], self.phone)
        self.phone.clear()
        self._look(self._task(waits=False), 1000, 1005, 1100)
        self.assertEqual([], self.phone)

    def test_goes_on_once_signed_in(self):
        task = self._task()
        self._look(task, 0, 5)
        task.texts = TITLE
        self._look(task, 90)
        self.assertEqual(["login"], task.clicks)
        self.assertFalse(task.waiting_on_sign_in())
        self.assertEqual("等待自动登录完成", task.batch.info["状态"])

    def test_a_page_passing_by_says_nothing(self):
        task = self._task()
        self._look(task, 0, 3)
        task.texts = TITLE
        self._look(task, 4)
        self.assertEqual([], task.warnings)
        self.assertEqual(["login"], task.clicks)

    def test_one_empty_look_changes_nothing(self):
        task = self._task()
        self._look(task, 0, 5)
        task.texts = []
        self._look(task, 6)
        task.texts = PAGE
        self._look(task, 7)
        self.assertEqual(1, len(task.warnings))
        self.assertEqual([], task.clicks)

    def test_called_off_after_ten_minutes(self):
        task = self._task()
        self._look(task, 0, 5, 599)
        self.assertEqual([], task.cancelled)
        self._look(task, 600, 601)
        self.assertEqual(1, len(task.cancelled))
        self.assertIn("10 分钟", task.cancelled[0][1])
        self.assertEqual([], task.clicks)

    def test_a_run_started_on_the_standing_page_gets_its_own_ten_minutes(self):
        task = self._task(waits=False)
        self._look(task, 0, 5, 3000)
        self.assertEqual([], task.cancelled)  # nobody waits: nothing to call off
        task.batch._start_after_login = True
        self._look(task, 3001, 3006, 3600)
        self.assertEqual([], task.cancelled)
        self.assertEqual(2, len(task.warnings))
        self._look(task, 3601)
        self.assertEqual(1, len(task.cancelled))

    def test_after_the_login_press_it_is_no_slow_loading(self):
        task = self._task(state="clearing")
        task._login_clicked_at = 1000.0
        self._look(task, 0, 5, 400)
        self.assertEqual([], task.clicks)
        self.assertEqual(1400.0, task._login_clicked_at)
        self.assertEqual("clearing", task._state)

    def test_a_clone_job_waiting_is_told_by_phone_too(self):
        task = self._task(waits=False)
        self.clone_job = "领取邮件"
        self._look(task, 0, 5, 60, 700)
        self.assertEqual([run_notify.SIGN_IN_NEEDED], self.phone)
        self.assertEqual([], task.cancelled)  # clone_flow ends its own wait


class WayHomeTest(unittest.TestCase):
    def _handle(self, names):
        clicks = []
        task = SimpleNamespace(
            capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
            log_info=lambda *a, **k: None,
            operate_click=lambda *a, **k: clicks.append(a),
            _ocr_box_center=lambda box: (box.x, box.y),
        )
        vision = SimpleNamespace(ocr_boxes=lambda _frame, _name: _boxes(names))
        return recovery._handle_dialog(task, vision), clicks

    def test_nothing_is_pressed_on_it(self):
        self.assertEqual(("sign_in", []), self._handle(PAGE))

    def test_the_way_home_stops_and_hands_over_to_the_login(self):
        from tests.test_terms_dialog_no_esc_1206 import RecoveryNeverPressesOnTermsTest

        reached, pressed, warnings, task, login = RecoveryNeverPressesOnTermsTest()._recover(PAGE)
        self.assertFalse(reached)
        self.assertEqual([], pressed)
        self.assertTrue(task._recovery_saw_title)
        login._reset_login_state.assert_called_once()
        self.assertIn("登录账号", task._recovery_why)
        self.assertEqual(1, len(warnings))


class CloneJobTest(unittest.TestCase):
    def test_not_started_on_the_page(self):
        from src.ui.shell import actions, clone_flow

        for asks, starts in ((True, 0), (False, 1)):
            with self.subTest(asks=asks):
                clone_flow._waiting_job.clear()
                clone_flow._waiting_job.update(
                    task=SimpleNamespace(name="领取邮件"), run_mode=None, by_player=True, until=0
                )
                self.addCleanup(clone_flow._waiting_job.clear)
                self.addCleanup(clone_flow._started_job.clear)
                login = SimpleNamespace(
                    waiting_on_terms=lambda: False, waiting_on_sign_in=lambda asks=asks: asks
                )
                notices = []
                communicate = SimpleNamespace(
                    notification=SimpleNamespace(emit=lambda *a: notices.append(a))
                )
                with (
                    mock.patch.object(clone_flow.data, "busy", return_value=False),
                    mock.patch.object(clone_flow, "_check_started_job", return_value=False),
                    mock.patch.object(clone_flow, "_login_pending", return_value=True),
                    mock.patch.object(clone_flow, "_login_task", return_value=login),
                    mock.patch.object(actions, "game_running", return_value=True),
                    mock.patch.object(clone_flow, "_get_out_of_the_way"),
                    mock.patch("ok.core.events.communicate", communicate),
                    mock.patch("src.utils.scheduled_start.mark_run_pending"),
                    mock.patch.object(actions, "start") as started,
                ):
                    clone_flow._run_pending_job()
                self.assertEqual(starts, started.call_count)
                self.assertEqual(1 - starts, len(notices))
                if asks:
                    self.assertIn("领取邮件", notices[0][0])
                    self.assertIn("登录账号", notices[0][0])


if __name__ == "__main__":
    unittest.main()
