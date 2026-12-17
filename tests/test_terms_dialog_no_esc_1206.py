"""The game's 使用条款 dialog: nothing runs on it and nothing presses Esc.

Live 4K 桌面分身 2026-12-06 (A1 of the #739 test): the clone game stood on
「同意《棕色尘埃2》使用条款」; the auto-login waited for the player (right), but
the single clone job 领取邮件 started anyway once LOGIN_WAIT_SECONDS (600 s)
ran out.  Its way home found no known page, pressed back, the house spot, H,
then Esc (19:19:15.681), and the game window was gone at 19:19:16.596: Esc on
this dialog closes the game.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery
from src.tasks.map_trade.models import ScreenState
from src.tasks.trigger.AutoLoginTask import AutoLoginTask
from src.utils import terms_dialog

# The OCR of the live frame (tests/fixtures/title/terms_dialog_cn_4k_clone_1206.jpg,
# AutoLoginTask's 登录页 OCR at 19:18:41).
CN_LIVE = [
    "v2.40.16(FHD-ion:e)",
    "O",
    "同意《棕色尘埃2》使用条款",
    "ROWNDUSTII",
    "V",
    "全部同意",
    "尘埃2",
    "移动设备综合服务使用条款(必须)",
    "个人信息处理政策(必须)",
]
# The 繁中 client's same dialog (no live picture yet: its words).
TW = [
    "v2.40.16(FHD-ion:e)",
    "同意《棕色塵埃2》使用條款",
    "全部同意",
    "行動裝置綜合服務使用條款(必須)",
    "個人資訊處理政策(必須)",
    "開始遊戲",
]
# 全部同意 cut by OCR: the title and its 同意 still tell it.
CN_TITLE_ONLY = ["同意《棕色尘埃2》使用条款", "移动设备综合服务使用条款(必须)"]
TW_TITLE_ONLY = ["同意《棕色塵埃2》使用條款", "個人資訊處理政策(必須)"]
FIXTURE = Path(__file__).parent / "fixtures" / "title" / "terms_dialog_cn_4k_clone_1206.jpg"


def _box(name, x=100, y=100):
    return SimpleNamespace(name=name, x=x, y=y, width=40, height=20)


def _boxes(names):
    return [_box(name) for name in names]


class TermsDialogWordsTest(unittest.TestCase):
    def test_both_chinese_clients(self):
        for names in (CN_LIVE, TW, CN_TITLE_ONLY, TW_TITLE_ONLY):
            with self.subTest(names=names):
                self.assertTrue(terms_dialog.shown(_boxes(names)))

    def test_not_the_title_home_or_settings(self):
        for names in (
            ["TOUCH TO START", "v2.40.16(FHD-ion:e)", "UID:20756418"],
            ["使用条款", "隐私政策"],  # the title's own links
            ["使用條款", "隱私權政策"],
            ["设定", "账号", "使用条款", "客服中心"],
            ["设定", "帳號", "使用條款", "客服中心"],
            ["公告", "确认"],
            [],
        ):
            with self.subTest(names=names):
                self.assertFalse(terms_dialog.shown(_boxes(names)))

    def test_the_live_picture_is_kept_for_the_lookalike_test(self):
        # tests/test_page_lookalikes.py runs every page check on it.
        self.assertTrue(FIXTURE.exists())


class RecoveryNeverPressesOnTermsTest(unittest.TestCase):
    def test_handle_dialog_reports_it_without_a_click(self):
        for names in (CN_LIVE, TW):
            with self.subTest(names=names):
                clicks = []
                task = SimpleNamespace(
                    capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
                    log_info=lambda *a, **k: None,
                    operate_click=lambda *a, **k: clicks.append(a),
                    _ocr_box_center=lambda box: (box.x, box.y),
                )
                vision = SimpleNamespace(ocr_boxes=lambda frame, name: _boxes(names))
                self.assertEqual("terms", recovery._handle_dialog(task, vision))
                self.assertEqual([], clicks)

    def _recover(self, names):
        """The whole way home on the dialog, as 领取邮件 ran it live."""
        frame = np.full((1080, 1920, 3), 120, np.uint8)
        pressed, warnings = [], []
        login = mock.Mock(_enabled=True, _finished=True)

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: frame)

            def _home_confirmation_signals(self, _frame):
                return (False, 0, 0.0, "")

            def classify(self):
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                pressed.append("notice")
                return False

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda message, **k: warnings.append((message, k.get("notify"))),
            sleep=lambda *_a: None,
            capture_frame=lambda: frame,
            operate_click=lambda *a, **k: pressed.append(("click", a)),
            tap_key=lambda key, **k: pressed.append(key) or True,
            tap_escape=lambda **k: pressed.append("Esc") or True,
            _ocr_box_center=lambda box: (box.x, box.y),
            executor=SimpleNamespace(get_task_by_class=lambda _cls: login),
        )
        vision = SimpleNamespace(ocr_boxes=lambda _frame, _name: _boxes(names))
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda _task: vision),
            mock.patch.object(recovery, "_wait_home_briefly", lambda *a: False),
            mock.patch.object(recovery, "_note_leaving_step", lambda *a: None),
            mock.patch.object(recovery, "_wait_after_back", lambda *a: False),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
            mock.patch("src.tasks.run_report.save_picture", return_value=None),
        ):
            reached = recovery.recover_to_home(task)
        return reached, pressed, warnings, task, login

    def test_no_back_house_h_or_esc_on_it(self):
        for names in (CN_LIVE, TW):
            with self.subTest(names=names):
                reached, pressed, warnings, task, login = self._recover(names)
                self.assertFalse(reached)
                self.assertEqual([], pressed)
                # Handed to the auto-login like the title screen: a waiting
                # 一键日常 goes on once the player has agreed and it logged in.
                self.assertTrue(task._recovery_saw_title)
                login._reset_login_state.assert_called_once()
                self.assertIn("使用条款", task._recovery_why)
                self.assertEqual(1, len(warnings))
                self.assertIn("Esc", warnings[0][0])
                self.assertTrue(warnings[0][1])  # a notice the player sees

    def test_before_the_fix_the_same_screen_got_esc(self):
        # The way home as it was (the dialog not known): Esc came after back,
        # the house spot and H, as in the live log.
        with mock.patch.object(recovery.terms_dialog, "shown", return_value=False):
            reached, pressed, _warnings, _task, _login = self._recover(CN_LIVE)
        self.assertFalse(reached)
        self.assertIn("Esc", pressed)


class AutoLoginWaitsOnTermsTest(unittest.TestCase):
    def _login(self):
        login = object.__new__(AutoLoginTask)
        login._finished = False
        login._state = "browndustx"
        login._terms_hits = 0
        login._terms_warned = False
        login.info_set = lambda *a: None
        login.log_info = lambda *a, **k: None
        login.log_warning = lambda *a, **k: None
        login._set_stage = lambda *a: None
        login._set_action = lambda *a: None
        login._tell_waiting_batches = lambda *a: None
        return login

    def test_true_from_the_second_look_until_it_closes(self):
        for names in (CN_LIVE, TW):
            with self.subTest(names=names):
                login = self._login()
                self.assertTrue(login._terms_dialog_blocks(_boxes(names)))
                self.assertFalse(login.waiting_on_terms())  # one frame only
                login._terms_dialog_blocks(_boxes(names))
                self.assertTrue(login.waiting_on_terms())
                login._terms_dialog_blocks(_boxes(["TOUCH TO START"]))
                self.assertFalse(login.waiting_on_terms())

    def test_after_touch_to_start_too(self):
        # The dialog after the tap leaves _state at clearing; still waiting.
        login = self._login()
        login._state = "clearing"
        login._terms_dialog_blocks(_boxes(TW))
        login._terms_dialog_blocks(_boxes(TW))
        self.assertEqual("clearing", login._state)
        self.assertTrue(login.waiting_on_terms())

    def test_a_finished_login_is_not_waiting(self):
        login = self._login()
        login._terms_hits = 5
        login._finished = True
        self.assertFalse(login.waiting_on_terms())


class CloneJobOnTermsTest(unittest.TestCase):
    """The clone job that waited LOGIN_WAIT_SECONDS for the login."""

    def _expire(self, on_terms: bool, login_pending: bool = True, account=False):
        from src.ui.shell import actions, clone_flow

        task = SimpleNamespace(name="领取邮件")
        clone_flow._waiting_job.clear()
        clone_flow._waiting_job.update(task=task, run_mode=None, by_player=True, until=0)
        self.addCleanup(clone_flow._waiting_job.clear)
        self.addCleanup(clone_flow._started_job.clear)
        login = SimpleNamespace(
            waiting_on_terms=lambda: on_terms, waiting_on_account=lambda: account
        )
        notices = []
        communicate = SimpleNamespace(
            notification=SimpleNamespace(emit=lambda *a: notices.append(a))
        )
        with (
            mock.patch.object(clone_flow.data, "busy", return_value=False),
            mock.patch.object(clone_flow, "_check_started_job", return_value=False),
            mock.patch.object(clone_flow, "_login_pending", return_value=login_pending),
            mock.patch.object(clone_flow, "_login_task", return_value=login),
            mock.patch.object(actions, "game_running", return_value=True),
            mock.patch.object(clone_flow, "_get_out_of_the_way"),
            mock.patch("ok.core.events.communicate", communicate),
            mock.patch("src.utils.scheduled_start.mark_run_pending") as pending,
            mock.patch.object(actions, "start") as started,
        ):
            clone_flow._run_pending_job()
        return started.call_count, notices, pending, dict(clone_flow._waiting_job)

    def test_not_started_on_the_terms_dialog(self):
        started, notices, pending, waiting = self._expire(on_terms=True)
        self.assertEqual(0, started)
        self.assertEqual({}, waiting)  # given up, not waiting again
        self.assertEqual(1, len(notices))
        message, _title, error, tray = notices[0][:4]
        self.assertIn("使用条款", message)
        self.assertIn("Esc", message)
        self.assertIn("全部同意", message)
        self.assertTrue(error and tray)  # tray: shown outside the clone too
        pending.assert_called_once_with(False)

    def test_account_prompt_stops_expired_clone_job(self):
        started, notices, pending, waiting = self._expire(on_terms=False, account=True)
        self.assertEqual((0, {}), (started, waiting))
        self.assertIn("手动登录", notices[0][0])
        self.assertTrue(notices[0][3])
        pending.assert_called_once_with(False)

    def test_other_login_waits_still_start_after_the_ten_minutes(self):
        # Unchanged: a login that never confirmed home for another reason
        # lets the task try its own way (its way home now stops on the
        # dialog anyway, RecoveryNeverPressesOnTermsTest).
        started, notices, _pending, _waiting = self._expire(on_terms=False)
        self.assertEqual(1, started)
        self.assertEqual([], notices)

    def test_a_login_done_in_time_starts_as_before(self):
        started, notices, _pending, _waiting = self._expire(on_terms=False, login_pending=False)
        self.assertEqual(1, started)
        self.assertEqual([], notices)

    def test_the_message_names_the_task_and_the_wait(self):
        from src.ui.shell import clone_flow

        text = clone_flow.terms_job_text("领取邮件")
        self.assertIn("领取邮件", text)
        self.assertIn(str(clone_flow.LOGIN_WAIT_SECONDS // 60), text)


if __name__ == "__main__":
    unittest.main()
