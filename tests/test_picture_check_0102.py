"""The captured picture lies over the game, whatever moved it (Leo 2027-01-02)."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from src.tasks import problem_report
from src.utils import picture_check
from src.utils.frozen_screen import PictureOff
from src.utils.picture_shift import Shift, find_shift

FIXTURES = Path(__file__).parent / "fixtures"
GOOD, OFF = Shift(0, 0, 20), Shift(-2, -11, 20)


def noise(seed=1, height=1080, width=1920):
    small = np.random.default_rng(seed).integers(0, 255, (height // 8, width // 8, 3), np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


def moved(picture, dx, dy):
    height, width = picture.shape[:2]
    return cv2.warpAffine(picture, np.float32([[1, 0, dx], [0, 1, dy]]), (width, height))


class FindShiftTests(unittest.TestCase):
    def test_same_and_moved(self):
        page = noise()
        self.assertFalse(find_shift(page, page.copy(), page).off)
        for dx, dy in ((-2, -11), (1, 8), (0, 2), (30, -40)):
            shift = find_shift(moved(page, dx, dy), page, moved(page, dx, dy))
            self.assertEqual((shift.dx, shift.dy), (dx, dy))
            self.assertTrue(shift.off)

    def test_darker_picture_is_not_a_shift(self):
        page = noise()
        dark = (page * 0.6).astype(np.uint8)
        self.assertFalse(find_shift(dark, page, dark).off)

    def test_passing_background_is_not_a_shift(self):
        smooth = cv2.GaussianBlur(noise(4), (0, 0), 12)
        smooth = cv2.normalize(smooth, None, 0, 255, cv2.NORM_MINMAX)
        for page in (noise(), smooth):
            for step in (1, 2, 3, 5, 10, 20):
                shift = find_shift(page, moved(page, step, 0), moved(page, 2 * step, 0))
                self.assertFalse(shift is not None and shift.off, step)
            # The controls stand still over it: only they count.
            first, drawn, later = (moved(page, s, 0) for s in (0, 3, 6))
            for picture in (first, drawn, later):
                picture[700:, :] = noise(9)[700:, :]
            self.assertFalse(find_shift(first, drawn, later).off)

    def test_no_answer(self):
        page = noise()
        black = np.zeros_like(page)
        for mine, window, later in (
            (black, black, black),
            (page, black, page),
            (black, page, black),
            (page, noise(2), page),  # another page
            (page, page, noise(3)),  # everything moves
            (page, page[:900], page),
            (None, page, page),
        ):
            self.assertIsNone(find_shift(mine, window, later))


class Task:
    def __init__(self, hwnd=77):
        self.raw = SimpleNamespace(Width=1924, Height=1127)
        self.capture = SimpleNamespace(
            last_size=self.raw, get_frame=lambda: noise(5)
        )
        self.window = SimpleNamespace(
            hwnd=hwnd, window_width=1924, window_height=1127, width=1920, height=1080, scaling=1.5
        )
        self.executor = SimpleNamespace(
            device_manager=SimpleNamespace(capture_method=self.capture, hwnd_window=self.window)
        )
        self.now = 0.0
        self.lines, self.why, self.info = [], "", {}

    def sleep(self, seconds):
        self.now += seconds

    def log_info(self, text):
        self.lines.append(text)

    log_warning = log_info

    def no_redo(self, why):
        self.why = why

    def info_set(self, key, value):
        self.info[key] = value


class LookTests(unittest.TestCase):
    def setUp(self):
        picture_check._fresh()
        picture_check._repairs["count"] = 0
        self.addCleanup(picture_check._fresh)
        learned = patch.dict(picture_check._learned, {"small": set(), "doubted": False})
        learned.start()
        self.addCleanup(learned.stop)
        self.screen, self.asked = [OFF], 0
        self.task = Task()
        self.answers = []
        self.looks = 0
        self.fixed = []

    def measure(self, _task):
        self.looks += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def remedy(self, name, effect=None):
        def run(task):
            self.fixed.append(name)
            if effect is not None:
                self.answers = [effect]
            return ""

        return name, run

    def witness(self, _task):
        self.asked += 1
        return self.screen.pop(0) if len(self.screen) > 1 else self.screen[0]

    def look(self, *remedies, start=False):
        call = picture_check.before_run if start else picture_check.look
        return call(
            self.task,
            measure=self.measure,
            monotonic=lambda: self.task.now,
            remedies=remedies or (self.remedy("one"), self.remedy("two")),
            witness=self.witness,
        )

    def test_fine_is_looked_at_once_and_then_seldom(self):
        self.answers = [GOOD]
        self.look(start=True)
        self.assertEqual(self.looks, 1)
        for _ in range(50):
            self.assertFalse(self.look())
        self.assertEqual(self.looks, 1)
        self.task.now += picture_check.AGAIN_SECONDS + 1
        self.look()
        self.assertEqual(self.looks, 2)
        self.assertEqual(self.task.lines, [])

    def test_window_change_is_looked_at_after_it_settled(self):
        self.answers = [GOOD]
        self.look(start=True)
        self.task.window.width = 2560
        self.look()
        self.assertEqual(self.looks, 1)
        self.task.now += picture_check.SETTLE_SECONDS + 0.1
        self.look()
        self.assertEqual(self.looks, 2)

    def test_capture_size_alone_is_a_change(self):
        self.answers = [GOOD]
        self.look(start=True)
        self.task.raw.Height = 1114  # 227: the window's own size stayed
        self.look()
        self.task.now += 5
        self.look()
        self.assertEqual(self.looks, 2)

    def test_put_right_goes_on(self):
        self.answers = [OFF]
        self.look(self.remedy("one"), self.remedy("two", GOOD), start=True)
        self.assertEqual(self.fixed, ["one", "two"])
        self.assertEqual(picture_check.stopped(), "")
        self.assertFalse(self.look())
        self.assertIn("已经对齐", self.task.lines[-1])

    def test_first_remedy_is_enough(self):
        self.answers = [OFF]
        self.look(self.remedy("one", GOOD), self.remedy("two"), start=True)
        self.assertEqual(self.fixed, ["one"])

    def test_stays_off_stops_with_what_to_do_and_a_picture(self):
        self.answers = [OFF]
        with patch.object(problem_report, "keep_skip_frame") as kept:
            self.look(start=True)
        self.assertIsNotNone(kept.call_args.args[1])
        self.assertIn("请先把游戏关掉", picture_check.stopped())
        self.assertEqual(self.task.why, picture_check.stopped())
        self.assertEqual(len(self.task.info), 1)
        for _ in range(3):
            with self.assertRaises(PictureOff):
                self.look()
        # A new run looks anew: the player may have put it right.
        self.answers = [GOOD]
        self.look(start=True)
        self.assertEqual(picture_check.stopped(), "")
        self.assertFalse(self.look())

    def test_a_small_shift_never_stops_and_is_repaired_once(self):
        small = Shift(0, 3, 20)
        self.answers = [small]
        self.look(start=True)
        self.assertEqual(self.fixed, ["one", "two"])
        for _ in range(20):
            self.task.now += picture_check.AGAIN_SECONDS + 1
            self.look()
        for _ in range(3):
            self.look(start=True)  # later runs
        self.assertEqual(self.fixed, ["one", "two"])
        self.assertEqual((picture_check.stopped(), self.asked), ("", 0))
        # A real one on top of it is still seen.
        self.answers = [OFF]
        self.look(start=True)
        self.assertNotEqual(picture_check.stopped(), "")

    def test_small_again_and_again_goes_on(self):
        self.answers = [GOOD]
        self.look(start=True)
        for dy in (2, 5, -3, -5, 2, 5):
            self.answers = [Shift(0, dy, 20)]
            self.task.now += picture_check.AGAIN_SECONDS + 1
            self.look(self.remedy("one", GOOD))
        self.assertEqual(picture_check.stopped(), "")

    def test_screen_says_otherwise_goes_on_and_looks_no_more(self):
        for other in (GOOD, Shift(0, 20, 9)):
            with patch.dict(picture_check._learned, {"small": set(), "doubted": False}):
                self.answers, self.screen = [OFF], [other]
                self.look(start=True)
                self.assertEqual(picture_check.stopped(), "")
                before = self.looks
                for _ in range(5):
                    self.task.now += picture_check.AGAIN_SECONDS + 1
                    self.look()
                self.look(start=True)
                self.assertEqual(self.looks, before)

    def test_screen_not_to_be_seen_is_asked_twice_then_stops(self):
        self.answers, self.screen = [OFF], [None]
        self.look(start=True)
        self.assertEqual(self.asked, 2)
        self.assertNotEqual(picture_check.stopped(), "")

    def test_one_odd_look_stops_nobody(self):
        for second in (GOOD, None, Shift(9, 30, 5)):
            self.answers = [OFF, second, GOOD]
            self.look(start=True)
            self.assertEqual(self.fixed, [])
            self.assertEqual(picture_check.stopped(), "")

    def test_no_answer_never_stops_and_slows_down(self):
        self.answers = [None]
        self.look(start=True)
        for _ in range(3000):
            self.assertFalse(self.look())
            self.task.now += 0.5  # 25 minutes
        self.assertEqual(self.fixed, [])
        self.assertLess(self.looks, 80)

    def test_off_again_and_again_stops(self):
        self.answers = [GOOD]
        self.look(start=True)
        with self.assertRaises(PictureOff):
            for _ in range(10):
                self.answers = [OFF]
                self.task.now += picture_check.AGAIN_SECONDS + 1
                self.look(self.remedy("one", GOOD))
        self.assertEqual(len(self.fixed), picture_check.REPAIRS_MOST)

    def test_remedy_that_fails_or_raises(self):
        self.answers = [OFF]

        def broken(_task):
            raise OSError("x")

        self.look(("one", broken), self.remedy("two", GOOD), start=True)
        self.assertEqual(picture_check.stopped(), "")

    def test_without_a_game_window_nothing_is_done(self):
        self.answers = [OFF]
        for hwnd in (0, None):
            self.task = Task(hwnd)
            self.look(start=True)
            self.assertFalse(self.look())
        self.assertFalse(picture_check.look(SimpleNamespace()))
        self.assertEqual(self.looks, 0)

    def test_trigger_task_is_left_alone(self):
        self.answers = [OFF]
        with patch.object(problem_report, "is_trigger", return_value=True):
            self.assertFalse(self.look())
        self.assertEqual(self.looks, 0)


class MeasureTests(unittest.TestCase):
    """The black bars are cut from the capture, not from the window."""

    def test_bars(self):
        from src.compat import bitblt_gdi, letterbox_capture

        whole = np.zeros((1200, 1920, 3), np.uint8)
        whole[60:1140] = noise(7)
        for dy in (0, 9):
            task = Task()
            picture = moved(whole, 0, dy)[60:1140]
            task.capture.get_frame = lambda picture=picture: picture
            vars(task.capture)[letterbox_capture._WINDOW] = (1920, 1200)
            vars(task.capture)[letterbox_capture._ORIGIN] = (0, 60)
            with patch.object(bitblt_gdi, "window_picture", return_value=whole):
                shift = picture_check.measure(task)
            self.assertEqual((shift.dx, shift.dy), (0, dy))

    def test_second_witness_brings_the_game_up_and_reads_the_screen(self):
        from src.compat import bitblt_gdi, letterbox_capture

        task, calls = Task(), []
        page = noise(7)
        task.capture.get_frame = lambda: moved(page, -2, -11)
        task._bring_game_to_foreground = lambda: calls.append("front")
        vars(task.capture)[letterbox_capture._WINDOW] = (1920, 1080)
        with (
            patch.object(bitblt_gdi, "screen_picture", return_value=page) as screen,
            patch.object(bitblt_gdi, "window_picture") as window,
        ):
            shift = picture_check._from_screen(task)
        self.assertEqual((shift.dx, shift.dy, calls), (-2, -11, ["front"]))
        screen.assert_called_once_with(77, 1920, 1080)
        window.assert_not_called()

    def test_error_is_no_answer(self):
        from src.compat import bitblt_gdi, letterbox_capture

        task = Task()
        vars(task.capture)[letterbox_capture._WINDOW] = (1920, 1080)
        for wrong in ({"side_effect": OSError("x")}, {"return_value": None}):
            with patch.object(bitblt_gdi, "window_picture", **wrong):
                self.assertIsNone(picture_check.measure(task))


class RunTests(unittest.TestCase):
    def test_a_run_ends_with_the_reason_and_is_not_done_again(self):
        from src.tasks import BaseBD2Task as base

        calls = []

        def run(_task):
            calls.append(1)
            raise PictureOff("截图没有对齐")

        task = SimpleNamespace(
            name="x", _why="", frozen_retry=True, failure_retry=True,
            log_warning=lambda _t: None, log_info=lambda _t: None,
        )
        with patch("src.tasks.recovery.recover_to_home", return_value=True) as home:
            self.assertFalse(base._run_watched(task, run, (), {}, watched=True))
        self.assertEqual(len(calls), 1)
        self.assertEqual(task._why, "截图没有对齐")
        home.assert_not_called()

    def test_batch_stops_and_says_so(self):
        from src.tasks.DailyBatchTask import ChildBatchTask

        batch = SimpleNamespace(
            batch_label="一键日常", lines=[], config={"失败后继续": True}
        )
        batch.log_warning = batch.lines.append
        with patch.object(picture_check, "stopped", return_value="x"):
            self.assertFalse(
                ChildBatchTask._continue_after_failure(batch, None, SimpleNamespace(config_key="a"))
            )
            self.assertIn("没有对齐", ChildBatchTask._stopped_note(batch))
        self.assertIn("没有对齐", batch.lines[0])

    def test_no_way_home_is_pressed(self):
        from src.tasks import recovery
        from src.tasks.BaseBD2Task import BaseBD2Task

        with (
            patch.object(picture_check, "stopped", return_value="x"),
            patch.object(recovery, "recover_to_home") as home,
        ):
            BaseBD2Task._leave_home_after_failed_run(SimpleNamespace())
        home.assert_not_called()


if __name__ == "__main__":
    unittest.main()
