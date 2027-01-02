"""The notice that the connection is gone, in the middle of any task.

Leo's 4K 2027-01-02 17:40 (v0.6.31): 「与服务器断开连接。重新开始游戏 (-6)」 came
up on a loading screen.  The ring in the corner still said 「0%」, so the way
home waited for the loading and never pressed 确认; he took the mouse after 95
seconds.  The same account had just logged in on his 2K, and both tools logged
in again at once, four times in seven minutes.
"""

import ast
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.BargainLoopTask import BargainLoopTask
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.FishingTask import FishingTask
from src.tasks.InfiniteGachaTask import InfiniteGachaTask
from src.tasks.MainStoryTask import MainStoryTask
from src.tasks.map_trade.models import ScreenState
from src.tasks.MapTradeTask import MapTradeTask
from src.tasks.TalosTask import TalosTask
from src.tasks.trigger import AutoLoginTask as login_module
from src.utils import known_popups, relogin_guard, server_notice
from src.utils.frozen_screen import ConnectionLost, FrozenScreen, ItemTooLong, loading_words
from src.utils.wait_limits import is_loading_dark
from tests import test_single_task_waits_login_1227 as waits
from tests.test_login_never_waits_forever_1214 import NOTICE_CN, NOTICE_TW, _Batch, _notice, _task

try:
    from tests.test_page_lookalikes import FIXTURES, ONNXPaddleOcr, navigator_with_real_ocr
except ImportError:  # pragma: no cover
    ONNXPaddleOcr = None
    FIXTURES = Path(__file__).parent / "fixtures"

LEO = "server_wait/disconnect_6_over_loading_0_percent_leo_720.png"  # 简中
PICTURES = (
    LEO,
    "pvp/server_disconnect_6_over_home_1440.jpg",  # 繁中
    "field/server_disconnect_6_over_town_issue219_1080.jpg",
)
# 2K 桌面分身 2027-01-02, the network gone for ~40 s (繁中).
TIMEOUTS = (
    "server_wait/network_timeout_over_shop_tw_1080.jpg",
    "server_wait/network_timeout_over_fishing_tw_720.jpg",
)
TIMEOUT_TW = ["公告", "網路請求超時請檢查網路連接狀態。", "確認"]
TIMEOUT_TW_READ = ["公告", "网路请求超时请检查网路连接状态。", "确认"]  # after 繁→简
TIMEOUT_CN = ["公告", "网络请求超时，请检查网络连接状态。", "确认"]  # not seen yet
SRC = Path(__file__).resolve().parents[1] / "src"


def picture(name, size=None):
    frame = cv2.imread(str(Path(FIXTURES) / name))
    return frame if size is None else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


class BoxPictureTest(unittest.TestCase):
    def test_the_box_is_seen_at_every_size_and_brightness(self):
        for name in PICTURES + TIMEOUTS:
            for size in ((1280, 720), (1920, 1080), (3840, 2160)):
                frame = picture(name, size)
                for gain in (0.6, 1.0, 1.3):
                    with self.subTest(name=name, size=size, gain=gain):
                        lit = np.clip(frame.astype(np.float32) * gain, 0, 255).astype(np.uint8)
                        self.assertTrue(server_notice.box_shown(lit))

    def test_other_pictures_are_not_read_again_and_again(self):
        for name in (
            "title/loading_logo_2k_clone.jpg",
            "title/title_touch_2k_clone.jpg",
            "title/terms_dialog_cn_4k_clone_1206.jpg",
            "map_trade/home_return/update_notice.png",
        ):
            with self.subTest(name=name):
                self.assertFalse(server_notice.box_shown(picture(name)))
        for frame in (None, np.zeros((1080, 1920, 3), np.uint8), np.full((1080, 1920, 3), 255, np.uint8)):
            self.assertFalse(server_notice.box_shown(frame))

    def test_black_behind_the_box_is_no_loading(self):
        dim = (picture(LEO) * 0.7).astype(np.uint8)
        self.assertFalse(is_loading_dark(dim))
        self.assertFalse(recovery._transition_frame(dim))
        dim[250:450, 470:810] = 5  # the same black without the box
        self.assertTrue(is_loading_dark(dim))
        self.assertTrue(recovery._transition_frame(dim))


class NoLoadingWordTest(unittest.TestCase):
    def test_connection_gone_is_not_connecting(self):
        # 繁中 「與伺服器連接中斷」 holds 「连接中」 once it is read as 简中.
        for text in ("与伺服器连接中断。重新开始游戏(-6)", "與伺服器連接中斷", "与服务器断开连接"):
            self.assertEqual("", loading_words(text), text)
        self.assertEqual("连接中", loading_words("连接中..."))


def looking(names, frame=None):
    """A running task whose screen shows the notice's words."""
    task = object.__new__(BaseBD2Task)
    task._notice_look = server_notice.NoticeLook()
    task.reads = []
    task.log_info = lambda *_a, **_k: None
    task.ocr = lambda **kw: task.reads.append(kw["name"]) or _notice(names)
    return task


class MidTaskTest(unittest.TestCase):
    def setUp(self):
        relogin_guard.guard.start_over()
        self.addCleanup(relogin_guard.guard.start_over)

    def test_both_scripts_end_the_step_at_once(self):
        frame = picture(LEO)
        for names in (NOTICE_CN, NOTICE_TW):
            with self.subTest(names=names):
                task = looking(names)
                for _ in range(3):  # a step that swallows it meets it again
                    with self.assertRaises(ConnectionLost) as lost:
                        task._raise_if_connection_lost(frame)
                self.assertIn("连接断了（-6）", str(lost.exception))
                self.assertEqual(1, len(task.reads))
        self.assertIsNotNone(relogin_guard.guard.lost_at)

    def test_another_box_or_none_goes_on(self):
        task = looking(["说明", "领取完成", "确认"])
        task._raise_if_connection_lost(picture(LEO))
        task._raise_if_connection_lost(picture(LEO))
        self.assertEqual(1, len(task.reads))  # read once a second at most
        task._raise_if_connection_lost(np.zeros((1080, 1920, 3), np.uint8))
        self.assertEqual(1, len(task.reads))

    def test_the_way_home_and_the_failure_picture_are_left_alone(self):
        task = looking(NOTICE_CN)
        task.capture_frame = lambda: task._raise_if_connection_lost(picture(LEO))
        task.diagnostic_frame()
        with mock.patch.object(recovery, "_recover_to_home", lambda one, _n: one.capture_frame()):
            recovery.recover_to_home(task)
        with self.assertRaises(ConnectionLost):
            task.capture_frame()

    def test_zero_percent_beside_the_notice_is_no_loading(self):
        """The second way to tell it: the words alone, where the box's picture
        is not known (a still screen asked for a loading sign)."""
        for names in (NOTICE_CN, NOTICE_TW):
            task = looking(names)
            with self.assertRaises(ConnectionLost):
                task._loading_words_on(np.zeros((1080, 1920, 3), np.uint8))
            task._notice_look = None  # nobody to raise to: still no loading
            self.assertEqual("", task._loading_words_on(np.zeros((1080, 1920, 3), np.uint8)))


class NetworkTimeoutTest(unittest.TestCase):
    """「網路請求超時」: the same way out, but nobody else has the account."""

    def setUp(self):
        relogin_guard.guard.start_over()
        self.addCleanup(relogin_guard.guard.start_over)

    def test_the_step_ends_and_no_login_is_held_back(self):
        for names in (TIMEOUT_TW, TIMEOUT_TW_READ, TIMEOUT_CN):
            with self.subTest(names=names):
                with self.assertRaises(ConnectionLost) as lost:
                    looking(names)._raise_if_connection_lost(picture(TIMEOUTS[0]))
                self.assertIn("网络断了一阵子", str(lost.exception))
                self.assertNotIn("同一个账号", str(lost.exception))
                self.assertIsNone(relogin_guard.guard.lost_at)
                self.assertEqual("", loading_words(names[1]))
                press = known_popups.pick(_notice(names))
                self.assertIn(press.box.name, ("确认", "確認"))

    def test_the_login_closes_it_too(self):
        task = _task(_Batch())
        self.assertTrue(task._server_notice_blocks(_notice(TIMEOUT_TW_READ)))
        self.assertIsNone(relogin_guard.guard.lost_at)

    def test_never_with_cancel_a_spend_or_no_button(self):
        line = TIMEOUT_TW_READ[1]
        for names in ([line, "取消", "确认"], [line, "消耗", "确认"], [line], ["领取完成", "确认"]):
            self.assertIsNone(known_popups.server_error(_notice(names)), names)


class StepsLetItThroughTest(unittest.TestCase):
    def test_a_trade_phase_is_not_done_again(self):
        task = object.__new__(MapTradeTask)
        runs = []

        def run():
            runs.append(1)
            raise ConnectionLost("断了")

        with self.assertRaises(ConnectionLost):
            task._once_more_from_home(None, None, "买", run, "再来一次")
        self.assertEqual([1], runs)

    def test_every_catch_of_a_stuck_screen_lets_it_through(self):
        """A new ``except FrozenScreen`` must name what it does with a dropped
        connection first, or the step presses on under the notice."""
        through = {"RunOver", "ConnectionLost"}
        missing = []
        for path in SRC.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "FrozenScreen" not in text:
                continue
            for node in ast.walk(ast.parse(text)):
                if not isinstance(node, ast.Try):
                    continue
                before = set()
                for handler in node.handlers:
                    names = {n.id for n in ast.walk(handler.type) if isinstance(n, ast.Name)} if handler.type else set()
                    only_raises = len(handler.body) == 1 and isinstance(handler.body[0], ast.Raise)
                    if "FrozenScreen" in names and not only_raises and not before & through:
                        missing.append(f"{path.relative_to(SRC)}:{handler.lineno}")
                    before |= names
        # capture_frame raises it before its own watch is asked.
        missing = [each for each in missing if "BaseBD2Task.py" not in each]
        self.assertEqual([], missing)

    def test_the_time_limit_is_still_a_run_over(self):
        self.assertTrue(issubclass(ItemTooLong, FrozenScreen))
        self.assertFalse(issubclass(ConnectionLost, ItemTooLong))


class GoesOnAfterLoginTest(unittest.TestCase):
    """A run the player started: the notice, 确认, the login, and on."""

    make = waits.SingleTaskTest.make

    def setUp(self):
        relogin_guard.guard.start_over()
        self.addCleanup(relogin_guard.guard.start_over)

    def lose(self, task):
        def recover(one, *_a, **_k):
            one._recovery_saw_title = bool(self.ran)
            return not self.ran  # 主页 at the start, the title after the notice

        patch = mock.patch.object(recovery, "recover_to_home", recover)
        patch.start()
        self.addCleanup(patch.stop)

        def claim():
            self.ran.append(1)
            if len(self.ran) == 1:
                raise ConnectionLost("和游戏服务器的连接断了（-6）")
            return True

        task.run_claim = task.run_state = claim

    def test_a_dropped_run_waits_for_the_login_and_starts_again(self):
        task, login = self.make(TalosTask)
        self.lose(task)
        self.assertTrue(task.run())  # not a failure
        self.assertEqual([1], self.ran)
        self.assertTrue(task._start_after_login)
        self.assertIn("连接断了", task._why)
        login._release_login_gated_batch()
        self.assertEqual([task], self.started)

    def test_a_run_without_the_stuck_watch_too(self):
        task, login = self.make(MainStoryTask)
        self.lose(task)
        self.assertTrue(task.run())
        self.assertTrue(task._start_after_login)
        login._release_login_gated_batch()
        self.assertEqual([task], self.started)

    def test_login_off_it_ends_with_the_reason(self):
        task, _login = self.make(TalosTask, enabled=False)
        self.lose(task)
        self.assertFalse(task.run())
        self.assertIn("连接断了", task._why)
        self.assertEqual([1], self.ran)

    def test_who_goes_on(self):
        for cls in (TalosTask, FishingTask, MainStoryTask, BargainLoopTask):
            goes_on = cls.frozen_retry if cls.goes_on_after_login is None else cls.goes_on_after_login
            self.assertTrue(goes_on, cls.__name__)
        # It starts on a result page that only the player can open again.
        self.assertFalse(InfiniteGachaTask.goes_on_after_login or InfiniteGachaTask.frozen_retry)


class BargainCountTest(unittest.TestCase):
    def test_rounds_before_the_login_count(self):
        from tests.test_bargain_loop import _task as bargain_task

        task = bargain_task()
        task.config, task.log_completion = {}, lambda *_a, **_k: None
        seen = []
        task._loop = lambda _nav, _total: seen.append(task._done) or (True, "")
        task._return_home_after_phases = lambda _nav: True
        task._done = 7
        task.run()
        task._done, task._going_on = 7, True
        task.run()
        self.assertEqual([0, 7], seen)


class OneLoginAfterADropTest(unittest.TestCase):
    def setUp(self):
        relogin_guard.guard.start_over()
        self.addCleanup(relogin_guard.guard.start_over)

    def test_leos_evening(self):
        guard = relogin_guard.ReloginGuard()
        guard.login_pressed(0)  # the first login of the day
        guard.lost(90)
        self.assertFalse(guard.refused())  # once again is fine
        guard.login_pressed(100)
        guard.lost(190)
        self.assertTrue(guard.refused())  # thrown out again: the other side has it
        guard.start_over()  # 开始
        self.assertFalse(guard.refused())

    def test_drops_far_apart_are_each_logged_in_after(self):
        guard = relogin_guard.ReloginGuard()
        for at in (0, 700, 1400):
            guard.lost(at)
            self.assertFalse(guard.refused())
            guard.login_pressed(at + 10)

    def test_the_login_stops_and_says_why(self):
        guard = relogin_guard.guard
        batch = _Batch()
        task = _task(batch)
        guard.lost(0)
        self.assertFalse(task._leave_account_to_other_side())
        guard.login_pressed(5)
        for names in (NOTICE_CN, NOTICE_TW):
            guard.lost_at = None
            task._server_notice_presses = []
            self.assertTrue(task._server_notice_blocks(_notice(names)))
            self.assertIsNotNone(guard.lost_at)
        guard.lost_at = 60
        cancelled = []
        task._cancel_with_report = lambda mode, note: cancelled.append(note) or batch.cancel_resume()
        with mock.patch.object(login_module.game_process, "game_opened", lambda: (frozenset({7}), 1.0)):
            self.assertTrue(task._leave_account_to_other_side())
            self.assertIn("别的电脑或手机", cancelled[0])
            self.assertTrue(task._resting())  # no more looks, no login
            before = len(task.warnings)
            self.assertTrue(task._leave_account_to_other_side())
            self.assertEqual(before, len(task.warnings))  # said once
        with mock.patch.object(login_module.game_process, "game_opened", lambda: (frozenset({8}), 2.0)):
            self.assertFalse(task._resting())  # the player opened the game anew
        self.assertFalse(guard.refused())


@unittest.skipIf(ONNXPaddleOcr is None, "needs the OCR model")
class RealPicturesTest(unittest.TestCase):
    def test_no_picture_of_it_is_loading_and_its_button_is_pressed(self):
        for name in PICTURES + TIMEOUTS:
            with self.subTest(name=name):
                frame = picture(name, (1920, 1080))
                nav = navigator_with_real_ocr()
                self.assertEqual(ScreenState.UNKNOWN, nav.classify_trade(frame))
                task = nav.task
                boxes = task.ocr(frame=frame)
                task._notice_look = server_notice.NoticeLook()
                error = task._notice_look.look(
                    frame, lambda one: BaseBD2Task._read_notice_box(task, one), 0.0
                )
                self.assertEqual("" if name in TIMEOUTS else "-6", error.code)
                clicks = []
                task.capture_frame = lambda frame=frame: frame
                task._ocr_box_center = lambda box: (box.x + box.width / 2, box.y + box.height / 2)
                task.operate_click = lambda x, y, **_k: clicks.append((x, y))
                task.log_info = task.log_warning = lambda *_a, **_k: None
                self.assertEqual("dismissed", recovery._handle_dialog(task, nav.vision))
                self.assertAlmostEqual(0.5, clicks[0][0], delta=0.02)
                self.assertAlmostEqual(0.565, clicks[0][1], delta=0.02)
                self.assertTrue(boxes)


if __name__ == "__main__":
    unittest.main()
