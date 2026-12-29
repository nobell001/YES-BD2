"""Recovery closes only harmless dialogs and hands the title screen to login."""

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery, run_report, scheduler
from src.tasks.DailyBatchTask import (
    RUN_MODE_ALL,
    RUN_MODE_INCOMPLETE,
    DailyBatchChild,
    DailyBatchTask,
)
from src.tasks.run_history import RunHistoryStore, set_default_store

_report_dir = None


def setUpModule():
    # Batches save a run report; keep it out of the real configs folder.
    global _report_dir
    _report_dir = tempfile.TemporaryDirectory()
    run_report.set_report_file(f"{_report_dir.name}/run_reports.json")


def tearDownModule():
    run_report.set_report_file(None)
    _report_dir.cleanup()


def _box(name, x=100, y=100):
    return SimpleNamespace(name=name, x=x, y=y, width=40, height=20)


def _task(names):
    clicks = []
    task = SimpleNamespace(
        capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
        log_info=lambda *a, **k: None,
        operate_click=lambda x, y, after_sleep=0: clicks.append((x, y)),
        _ocr_box_center=lambda box: (box.x + 20, box.y + 10),
    )
    vision = SimpleNamespace(ocr_boxes=lambda frame, name: [_box(n) for n in names])
    return task, vision, clicks


class HandleDialogTest(unittest.TestCase):
    def test_title_screen_is_reported_not_clicked(self):
        task, vision, clicks = _task(["TOUCH TO START", "BrownDust2"])
        self.assertEqual("title", recovery._handle_dialog(task, vision))
        self.assertEqual([], clicks)

    def test_info_only_confirm_needs_its_title(self):
        task, vision, clicks = _task(["获得道具", "确认"])
        self.assertEqual("dismissed", recovery._handle_dialog(task, vision))
        self.assertEqual(1, len(clicks))

    def test_a_purchase_confirm_is_never_pressed(self):
        task, vision, clicks = _task(["是否购买", "消耗 100 钻石", "确认"])
        self.assertEqual("none", recovery._handle_dialog(task, vision))
        self.assertEqual([], clicks)

    def test_the_only_button_of_an_info_page(self):
        """An unknown page with one 确认 at the bottom centre (2K 2026-12-29:
        the English rank-down page stopped 一键日常)."""

        def handled(extra=(), x=939, y=990):
            task, vision, clicks = _task([])
            confirm = SimpleNamespace(name="确认", x=x, y=y, width=42, height=24)
            lines = [_box(name) for name in ("Dia II", "Unknown words", *extra)]
            vision.ocr_boxes = lambda frame, name: [*lines, confirm]
            return recovery._handle_dialog(task, vision), len(clicks)

        self.assertEqual(("dismissed", 1), handled())
        for extra in (("消耗 100",), ("Purchase",), ("Leave now?",), tuple("abcdefgh")):
            with self.subTest(extra=extra):
                self.assertEqual(("none", 0), handled(extra))
        self.assertEqual(("none", 0), handled(x=1100))  # right one of two buttons
        self.assertEqual(("none", 0), handled(y=600))  # a dialog in the middle

    def test_tap_anywhere_overlays_are_closed(self):
        task, vision, clicks = _task(["点击空白处关闭"])
        self.assertEqual("dismissed", recovery._handle_dialog(task, vision))

    def test_cancel_still_wins_over_confirm(self):
        task, vision, clicks = _task(["获得道具", "确认", "取消"])
        # 取消 is tried first; the click lands on the 取消 box.
        self.assertEqual("dismissed", recovery._handle_dialog(task, vision))


class TitleScreenBatchTest(unittest.TestCase):
    def _batch(self, calls):
        """第一项 done, then 失败项 lands on the title screen once, then 后续项."""

        class First:
            pass

        class Failed:
            pass

        class Later:
            pass

        def child(name, result=lambda: True):
            def run():
                calls.append(name)
                return result()

            return SimpleNamespace(name=name, config={}, info_clear=lambda: None, run=run)

        title = {"left": 1}

        def on_title():
            title["left"] -= 1
            return title["left"] < 0

        children = {
            First: child("公会、小屋、酒馆"),
            Failed: child("快速狩猎", on_title),
            Later: child("广场女神像"),
        }
        task = object.__new__(DailyBatchTask)
        task.child_tasks = (
            DailyBatchChild("第一项", First),
            DailyBatchChild("失败项", Failed),
            DailyBatchChild("后续项", Later),
        )
        task.config = {"启用": True, "第一项": True, "失败项": True, "后续项": True}
        task.info = {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = task.log_warning = task.log_error = lambda *a, **k: None
        task._executor = SimpleNamespace(
            get_task_by_class=lambda cls: children.get(cls),
            reset_scene=lambda **k: None,
        )
        task._auto_login_pending = lambda: False

        def recover(child):
            child._recovery_saw_title = True
            task._auto_login_pending = lambda: True  # recovery re-armed login
            return False

        patcher = mock.patch.object(DailyBatchTask, "_recover_home", staticmethod(recover))
        patcher.start()
        self.addCleanup(patcher.stop)
        return task

    def _logged_in(self, task, calls):
        task._auto_login_pending = lambda: False
        calls.clear()

    def test_batch_waits_for_login_and_keeps_later_children_due(self):
        calls = []
        task = self._batch(calls)
        schedule = mock.Mock()
        with mock.patch("src.tasks.scheduler.default_store", return_value=schedule):
            self.assertFalse(DailyBatchTask.run(task, RUN_MODE_ALL))
        self.assertEqual(["公会、小屋、酒馆", "快速狩猎"], calls)
        self.assertTrue(task._start_after_login)
        # The mode the player picked (here 跑勾选的), not 跑没跑完的.
        self.assertEqual(RUN_MODE_ALL, task._take_run_mode(None))
        # Not their fault: neither the interrupted child nor the later ones
        # wait out a failure backoff in the run after login.
        waits = schedule.delay_after_run.call_args_list
        self.assertNotIn(mock.call("快速狩猎", ok=False), waits)
        self.assertNotIn(mock.call("广场女神像", ok=False), waits)

    def test_the_run_after_the_login_goes_on_from_where_it_was(self):
        # 跑勾选的: what this run did is not done again, the interrupted one is.
        calls = []
        task = self._batch(calls)
        with mock.patch("src.tasks.scheduler.default_store", return_value=mock.Mock()):
            DailyBatchTask.run(task, RUN_MODE_ALL)
            self._logged_in(task, calls)
            self.assertTrue(DailyBatchTask.run(task))
        self.assertEqual(["快速狩猎", "广场女神像"], calls)
        self.assertEqual(run_report.ENDED_DONE, task._report_ended)

    def test_a_left_items_run_does_the_interrupted_child_after_the_login(self):
        # It used to wait out a 5-minute failure backoff, so the run after
        # the login skipped it and still ended 完成.
        calls = []
        task = self._batch(calls)
        with tempfile.TemporaryDirectory() as folder:
            schedule = scheduler.TaskScheduleStore(f"{folder}/schedule.json")
            scheduler.set_default_store(schedule)
            set_default_store(RunHistoryStore(f"{folder}/history.json"))
            try:
                DailyBatchTask.run(task, RUN_MODE_INCOMPLETE)
                self.assertEqual(RUN_MODE_INCOMPLETE, task._requested_run_mode)
                self._logged_in(task, calls)
                self.assertTrue(DailyBatchTask.run(task))
            finally:
                scheduler.set_default_store(None)
                set_default_store(None)
        self.assertEqual(["快速狩猎", "广场女神像"], calls)


if __name__ == "__main__":
    unittest.main()


class FastRecoveryTest(unittest.TestCase):
    """Live 2026-09-27: leaving the event took 15 s of unchanged screens."""

    def test_home_after_a_back_press_is_seen_without_reclassifying(self):
        from src.tasks.map_trade.models import ScreenState

        presses, classified = [], []
        home = [False]

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: None)

            def _home_confirmation_signals(self, _frame):
                return (home[0], 0, 0.0, "")

            def classify(self):
                classified.append(1)
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def press(*_a, **_k):
            presses.append(1)
            home[0] = len(presses) == 2

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=press,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: None),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "monotonic", iter(range(0, 1000)).__next__),
        ):
            self.assertTrue(recovery.recover_to_home(task))
        self.assertEqual(2, len(presses))
        self.assertEqual(2, len(classified))

    def _run(self, frames, announcement=lambda frame: False):
        """recover_to_home over a scripted frame list; returns back presses."""
        from src.tasks.map_trade.models import ScreenState

        presses = []
        state = {"frames": list(frames)}

        def capture():
            return state["frames"][0] if len(state["frames"]) == 1 else state["frames"].pop(0)

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=capture)

            def _home_confirmation_signals(self, frame):
                return (frame is HOME, 0, 0.0, "")

            def classify(self):
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, frame, _clicks=0):
                if announcement(frame):
                    state["frames"] = [HOME]
                    return True
                return False

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=lambda *_a, **_k: presses.append(1),
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: None),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "monotonic", iter(range(0, 1000)).__next__),
        ):
            reached = recovery.recover_to_home(task)
        return reached, presses

    def test_h_key_once_when_back_presses_do_not_bring_home(self):
        # Leo 2026-10-11 「在餐廳也可以按H回主頁」: a screen recovery can't read.
        from src.tasks.map_trade.models import ScreenState

        unknown = np.full((1080, 1920, 3), 120, np.uint8)
        state = {"frame": unknown}
        presses, keys = [], []

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: state["frame"])

            def _home_confirmation_signals(self, frame):
                return (frame is HOME, 0, 0.0, "")

            def classify(self):
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def tap_key(key, after_sleep=0.0):
            keys.append(key)
            state["frame"] = HOME
            return True

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=lambda *_a, **_k: presses.append(1),
            tap_key=tap_key,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: None),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "monotonic", iter(range(0, 1000)).__next__),
        ):
            self.assertTrue(recovery.recover_to_home(task))
        # The back arrow first, then (back did nothing: 餐厅-like page) the
        # top-right house's own spot once, by mouse (#518), then H.
        self.assertEqual(2, len(presses))
        self.assertEqual(["H"], keys)

    def test_back_that_moved_a_page_is_pressed_again_before_h(self):
        # Live 2K 2026-10-13: event stage page -> back -> event hub; H there
        # did nothing for ~6 s.  A back that moved gets another back first.
        from src.tasks.map_trade.models import ScreenState

        stage = np.full((1080, 1920, 3), 120, np.uint8)
        hub = np.full((1080, 1920, 3), 60, np.uint8)
        pages = [stage, hub, HOME]
        state = {"page": 0}
        presses, keys = [], []

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: pages[state["page"]])

            def _home_confirmation_signals(self, frame):
                return (frame is HOME, 0, 0.0, "")

            def classify(self):
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def back(*_a, **_k):
            presses.append(1)
            state["page"] += 1

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=back,
            tap_key=lambda key, after_sleep=0.0: keys.append(key) or True,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: None),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "monotonic", iter(range(0, 1000)).__next__),
        ):
            self.assertTrue(recovery.recover_to_home(task))
        self.assertEqual(2, len(presses))
        self.assertEqual([], keys)

    def test_black_loading_screen_is_waited_out_not_pressed(self):
        # Live 2K 2026-09-29: back pressed 4 times into the event->home loading.
        black = np.zeros((1080, 1920, 3), np.uint8)
        reached, presses = self._run([black, black, black, black, HOME])
        self.assertTrue(reached)
        self.assertEqual([], presses)

    def test_update_notice_over_home_is_cleared(self):
        notice = np.full((1080, 1920, 3), 120, np.uint8)
        reached, presses = self._run([notice], announcement=lambda frame: frame is notice)
        self.assertTrue(reached)
        self.assertEqual([], presses)


class ChannelButtonTest(unittest.TestCase):
    """Player v0.2.29 2026-11-03: the square's buttons were hidden after the
    goddess wish.  Each 「左上角返回」 hit the channel button 「Ch.137」 and
    opened 选择频道; 取消 closed it; eight times, and H never got its turn."""

    def _run(self, channel, click_client=None):
        from src.tasks.map_trade.models import ScreenState

        square = np.full((1080, 1920, 3), 120, np.uint8)
        presses, keys, escapes, warnings = [], [], [], []

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: square, click_client=click_client)

            def _home_confirmation_signals(self, frame):
                return (False, 0, 0.0, "")

            def classify(self):
                return ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def ocr_boxes(frame, name, relative_roi=None, **_k):
            return [_box("Ch.137", x=70, y=38)] if channel else []

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda text, **k: warnings.append(text),
            sleep=lambda *_a: None,
            operate_click=lambda *_a, **_k: presses.append(1),
            tap_key=lambda key, after_sleep=0.0: keys.append(key) or True,
            tap_escape=lambda after_sleep=0.0: escapes.append(1) or True,
            release_move_keys=lambda after_sleep=0.0: keys.append("移动键") or True,
            game_input_facts_words=lambda: "前景是游戏",
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=ocr_boxes)),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "monotonic", iter(range(0, 10000)).__next__),
        ):
            reached = recovery.recover_to_home(task)
        return reached, presses, keys, escapes, task, warnings

    def test_channel_button_is_never_pressed_h_and_esc_are(self):
        reached, presses, keys, escapes, task, warnings = self._run(channel=True)
        self.assertFalse(reached)
        self.assertEqual([], presses)
        # A held movement key hides 主页/H (4K live 2026-11-04): let go first.
        self.assertEqual(["移动键", "H"], keys)
        self.assertEqual(recovery.ESCAPE_STEPS_MAX, len(escapes))
        self.assertIn("主页按钮没有出现", task._recovery_why)
        self.assertEqual(1, len(warnings))

    def test_house_pressed_in_the_square_is_not_reported_as_missing(self):
        """Player v0.5.33 2026-12-08 (beside 洛兹 in the square): the house
        showed and was pressed, H and Esc too, and the game took none of
        them; the stop line said the house had not shown."""
        house = SimpleNamespace(center=(1801, 72), score=0.95, cue="H")
        clicks = []

        def run():
            with (
                mock.patch.object(recovery, "top_right_home_button", lambda *_a: house),
                mock.patch.object(recovery, "_wait_after_back", lambda *_a, **_k: False),
            ):
                return self._run(channel=True, click_client=lambda *a, **k: clicks.append(a[0]))

        reached, presses, keys, escapes, task, warnings = run()
        self.assertFalse(reached)
        self.assertEqual([], presses)  # never the channel button
        self.assertEqual([(1801, 72)] * recovery.TOP_RIGHT_HOME_PRESSES_MAX, clicks)
        self.assertEqual(["移动键", "H"], keys)
        self.assertEqual(recovery.ESCAPE_STEPS_MAX, len(escapes))
        self.assertNotIn("没有出现", task._recovery_why)
        self.assertIn(f"右上角主页按钮点了 {recovery.TOP_RIGHT_HOME_PRESSES_MAX} 次", task._recovery_why)
        self.assertIn("Windows 那边看到：前景是游戏", task._recovery_why)
        self.assertEqual(1, len(warnings))

    def test_a_real_back_arrow_is_still_pressed(self):
        reached, presses, keys, _escapes, task, _warnings = self._run(channel=False)
        self.assertFalse(reached)
        self.assertTrue(presses)
        # Movement keys are let go before H even without the 「Ch.」 read:
        # with W held the game ignores clicks (4K 桌面分身 2026-11-06).
        self.assertEqual(["移动键", "H"], keys)
        self.assertEqual("", task._recovery_why)


class ChannelDialogCueTest(unittest.TestCase):
    """Player report 2026-11-06 (桌面分身): after the goddess wish the way
    home kept pressing the channel button.  The button's own read is one
    cue; the 选择频道 dialog that press opens is a second one."""

    def _run(self, button_read, dialog_after_press=True, h_works=False):
        from src.tasks.map_trade.models import ScreenState

        square = np.full((1080, 1920, 3), 120, np.uint8)
        presses, keys, escapes = [], [], []
        state = {"dialog": False, "home": False}

        class FakeNavigator:
            def __init__(self, task, vision):
                self.vision = SimpleNamespace(capture=lambda: square)

            def _home_confirmation_signals(self, frame):
                return (state["home"], 0, 0.0, "")

            def classify(self):
                return ScreenState.HOME if state["home"] else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def ocr_boxes(frame, name, relative_roi=None, **_k):
            return [_box(button_read, x=70, y=38)] if button_read else []

        def handle_dialog(*_a):
            if state["dialog"]:
                state["dialog"] = False
                return "channel"
            return "none"

        def press(*_a, **_k):
            presses.append(1)
            state["dialog"] = dialog_after_press

        def tap_key(key, after_sleep=0.0):
            keys.append(key)
            if key == "H" and h_works and "移动键" in keys:
                state["home"] = True
            return True

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=press,
            tap_key=tap_key,
            tap_escape=lambda after_sleep=0.0: escapes.append(1) or True,
            release_move_keys=lambda after_sleep=0.0: keys.append("移动键") or True,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=ocr_boxes)),
            mock.patch.object(recovery, "_handle_dialog", handle_dialog),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "_frames_differ", lambda *_a: True),
            mock.patch.object(recovery, "monotonic", iter(range(0, 10000)).__next__),
        ):
            reached = recovery.recover_to_home(task)
        return reached, presses, keys, escapes, task

    def test_button_misread_the_dialog_stops_the_presses(self):
        # 「Ch.137」 read as something else: one press opens 选择频道, never two.
        reached, presses, keys, _escapes, _task = self._run("Gh.I37")
        self.assertFalse(reached)
        self.assertEqual(1, len(presses))
        self.assertEqual(["移动键", "H"], keys)

    def test_button_misread_still_reaches_home(self):
        reached, presses, keys, _escapes, _task = self._run("Gh.I37", h_works=True)
        self.assertTrue(reached)
        self.assertEqual(1, len(presses))
        self.assertEqual(["移动键", "H"], keys)

    def test_misread_digits_still_count_as_the_button(self):
        for text in ("Ch.l37", "Ch.1O", "CH.65", "Ch 137", "ch:2"):
            with self.subTest(text=text):
                reached, presses, keys, _escapes, _task = self._run(text)
                self.assertEqual([], presses)
                self.assertEqual(["移动键", "H"], keys)

    def test_dialog_words_and_grid(self):
        self.assertTrue(recovery._channel_dialog([_box("选择频道")]))
        self.assertTrue(recovery._channel_dialog([_box("選擇頻道")]))
        self.assertTrue(recovery._channel_dialog([_box("當前頻道 Ch.137")]))
        self.assertTrue(
            recovery._channel_dialog([_box("Ch.1"), _box("Ch.2"), _box("Ch. 3")])
        )
        self.assertFalse(recovery._channel_dialog([_box("Ch.1"), _box("取消")]))
        self.assertFalse(recovery._channel_dialog([_box("活动"), _box("确认")]))

    def test_cancel_unread_closes_the_dialog_by_esc(self):
        escapes = []
        task = SimpleNamespace(
            capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
            log_info=lambda *a, **k: None,
            tap_escape=lambda after_sleep=0.0: escapes.append(1) or True,
        )
        vision = SimpleNamespace(ocr_boxes=lambda *_a, **_k: [_box("选择频道"), _box("Ch.1")])
        self.assertEqual("channel", recovery._handle_dialog(task, vision))
        self.assertEqual([1], escapes)

    def test_cancel_pressed_on_the_dialog_reports_channel(self):
        clicks = []
        task = SimpleNamespace(
            capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
            log_info=lambda *a, **k: None,
            operate_click=lambda *a, **k: clicks.append(a),
            _ocr_box_center=lambda box: (box.x + 20, box.y + 10),
        )
        vision = SimpleNamespace(
            ocr_boxes=lambda *_a, **_k: [
                _box("选择频道", 590, 290), _box("Ch.1", 607, 360), _box("取消", 830, 748), _box("确认", 1060, 748)
            ]
        )
        self.assertEqual("channel", recovery._handle_dialog(task, vision))
        self.assertEqual(1, len(clicks))
        self.assertAlmostEqual((830 + 20) / 1920, clicks[0][0])

    def test_real_back_arrow_still_pressed(self):
        reached, presses, keys, _escapes, _task = self._run(None, dialog_after_press=False)
        self.assertGreaterEqual(len(presses), 2)
        self.assertEqual(["移动键", "H"], keys)


HOME = np.full((1080, 1920, 3), 200, np.uint8)
