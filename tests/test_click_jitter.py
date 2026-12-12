"""点击随机偏移和延迟 (Leo 2026-12-11): off unless the player turns it on;
3~5 px inside the button, the 补按 at the original point, 10~30 ms."""

import math
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ok import BaseTask, Box

from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils import click_jitter

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 1920, 1080


class SettingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(click_jitter, "SETTINGS_FILE", Path(folder.name) / "configs" / "click_jitter.json")
        patch.start()
        self.addCleanup(patch.stop)
        click_jitter._cache["at"] = -1e9
        self.addCleanup(lambda: click_jitter._cache.update(at=-1e9, on=False))

    def test_off_unless_turned_on(self):
        self.assertFalse(click_jitter.enabled())

    def test_turned_on_is_saved(self):
        click_jitter.set_enabled(True)
        click_jitter._cache["at"] = -1e9
        self.assertTrue(click_jitter.enabled())
        click_jitter.set_enabled(False)
        click_jitter._cache["at"] = -1e9
        self.assertFalse(click_jitter.enabled())

    def test_broken_file_reads_off(self):
        click_jitter.SETTINGS_FILE.parent.mkdir(parents=True)
        click_jitter.SETTINGS_FILE.write_text("{nope", encoding="utf-8")
        self.assertFalse(click_jitter.enabled())


class OffsetPointTest(unittest.TestCase):
    def test_three_to_five_pixels_away(self):
        rng = random.Random(1)
        for _ in range(500):
            point = click_jitter.offset_point(960, 540, WIDTH, HEIGHT, rng=rng)
            distance = math.hypot(point[0] - 960, point[1] - 540)
            self.assertGreaterEqual(distance, 3.0 - 1e-9)
            self.assertLessEqual(distance, 5.0 + 1e-9)

    def test_whole_pixel_moves(self):
        """4K live test 2026-12-12: rounding later gave 2.8~5.4 px."""
        rng = random.Random(8)
        for _ in range(500):
            nx, ny = click_jitter.offset_point(960, 540, WIDTH, HEIGHT, rng=rng)
            self.assertEqual((nx, ny), (int(nx), int(ny)))
            self.assertTrue(3 <= math.hypot(nx - 960, ny - 540) <= 5)

    def test_stays_inside_the_button(self):
        rng = random.Random(2)
        area = (950, 530, 20, 20)  # a small icon
        for _ in range(500):
            point = click_jitter.offset_point(960, 540, WIDTH, HEIGHT, area, rng=rng)
            self.assertIsNotNone(point)
            self.assertTrue(951 <= point[0] <= 969 and 531 <= point[1] <= 549, point)

    def test_flat_text_box_still_inside(self):
        rng = random.Random(3)
        area = (900, 534, 120, 12)  # one line of small text
        for _ in range(300):
            point = click_jitter.offset_point(960, 540, WIDTH, HEIGHT, area, rng=rng)
            if point is not None:
                self.assertTrue(535 <= point[1] <= 545, point)

    def test_button_too_small_keeps_the_original_point(self):
        rng = random.Random(4)
        for _ in range(200):
            self.assertIsNone(click_jitter.offset_point(960, 540, WIDTH, HEIGHT, (957, 537, 6, 6), rng=rng))

    def test_never_leaves_the_picture(self):
        rng = random.Random(5)
        for corner in ((0, 0), (WIDTH - 1, HEIGHT - 1), (1, HEIGHT - 2)):
            for _ in range(200):
                point = click_jitter.offset_point(*corner, WIDTH, HEIGHT, rng=rng)
                if point is not None:
                    self.assertTrue(1 <= point[0] <= WIDTH - 2 and 1 <= point[1] <= HEIGHT - 2, point)


class TimingTest(unittest.TestCase):
    def test_delay_ten_to_thirty_ms(self):
        rng = random.Random(6)
        for _ in range(300):
            self.assertTrue(0.010 <= click_jitter.delay_before(rng) <= 0.030)

    def test_wait_after_plus_or_minus(self):
        rng = random.Random(7)
        seen = set()
        for _ in range(300):
            varied = click_jitter.vary_after(1.0, rng)
            self.assertTrue(0.010 - 1e-9 <= abs(varied - 1.0) <= 0.030 + 1e-9)
            seen.add(varied > 1.0)
        self.assertEqual({True, False}, seen)

    def test_short_waits_unchanged(self):
        for seconds in (0, 0.0, 0.05, -1):
            self.assertEqual(seconds, click_jitter.vary_after(seconds))


class RepeatPressTest(unittest.TestCase):
    def test_repeat_of_an_offset_press_goes_to_the_original_point(self):
        now = [0.0]
        memory = click_jitter.PressMemory(clock=lambda: now[0])
        self.assertTrue(memory.offset_allowed(100, 100))
        memory.remember(100, 100, True)
        now[0] = 1.5
        self.assertFalse(memory.offset_allowed(100.5, 100))  # 补按: original
        memory.remember(100.5, 100, False)
        now[0] = 3.0
        self.assertTrue(memory.offset_allowed(100, 100))  # then offset again
        self.assertTrue(memory.offset_allowed(400, 100))  # another button

    def test_long_after_counts_as_new(self):
        now = [0.0]
        memory = click_jitter.PressMemory(clock=lambda: now[0])
        memory.remember(100, 100, True)
        now[0] = click_jitter.REPEAT_EXACT_SECONDS + 1
        self.assertTrue(memory.offset_allowed(100, 100))


def _task():
    task = BaseBD2Task.__new__(BaseBD2Task)
    task._action_interval_lock = None
    return task


class TaskClickTest(unittest.TestCase):
    """BaseBD2Task.click: where ok's click is sent."""

    def setUp(self):
        self.sent = []

        def record(task, x, y, **kwargs):
            self.sent.append((x, y, kwargs.get("after_sleep")))
            return True

        for patch in (
            mock.patch.object(BaseTask, "click", record),
            mock.patch.object(BaseBD2Task, "width", new_callable=mock.PropertyMock, return_value=WIDTH),
            mock.patch.object(BaseBD2Task, "height", new_callable=mock.PropertyMock, return_value=HEIGHT),
            mock.patch.object(click_jitter.time, "sleep"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.on = mock.patch.object(click_jitter, "enabled", return_value=True)

    def test_off_presses_the_same_point(self):
        with mock.patch.object(click_jitter, "enabled", return_value=False):
            _task().click(0.5, 0.5, after_sleep=1.0)
            _task().click(300, 200)
        self.assertEqual([(0.5, 0.5, 1.0), (300, 200, 0)], self.sent)

    def test_on_moves_a_relative_point_three_to_five_pixels(self):
        task = _task()
        with self.on:
            for index in range(40):
                task.click(0.1 + index * 0.02, 0.5, after_sleep=1.0)
        for index, (x, y, after) in enumerate(self.sent):
            self.assertTrue(0 < x < 1 and 0 < y < 1)
            # The pixels ok really presses (click_relative cuts with int()).
            before = (int(WIDTH * (0.1 + index * 0.02)), int(HEIGHT * 0.5))
            pressed = (int(WIDTH * x), int(HEIGHT * y))
            distance = math.hypot(pressed[0] - before[0], pressed[1] - before[1])
            self.assertTrue(3.0 <= distance <= 5.0, distance)
            self.assertTrue(0.97 <= after <= 1.03 and after != 1.0)

    def test_on_moves_a_pixel_point(self):
        task = _task()
        with self.on:
            task.click(300, 200)
        x, y, _after = self.sent[0]
        self.assertIsInstance(x, int)
        self.assertTrue(3 <= math.hypot(x - 300, y - 200) <= 5)

    def test_repeat_press_goes_to_the_original_point(self):
        task = _task()
        with self.on:
            task.click(0.5, 0.5)
            task.click(0.5, 0.5)
        self.assertNotEqual((0.5, 0.5), self.sent[0][:2])
        self.assertEqual((0.5, 0.5), self.sent[1][:2])

    def test_exact_presses_the_same_point(self):
        task = _task()
        with self.on, click_jitter.exact(task):
            task.click(0.5, 0.5, after_sleep=0.4)
        self.assertEqual([(0.5, 0.5, 0.4)], self.sent)
        self.assertFalse(getattr(task, click_jitter.EXACT_ATTR))

    def test_known_area_keeps_the_press_on_the_button(self):
        task = _task()
        area = (950 / WIDTH, 530 / HEIGHT, 20 / WIDTH, 20 / HEIGHT)
        with self.on:
            for _ in range(60):
                task._click_jitter_memory = None
                with click_jitter.area(task, area):
                    task.click(960 / WIDTH, 540 / HEIGHT)
        for x, y, _after in self.sent:
            self.assertTrue(951 <= x * WIDTH <= 969 and 531 <= y * HEIGHT <= 549, (x * WIDTH, y * HEIGHT))

    def test_box_is_pressed_inside_itself(self):
        task = _task()
        with self.on:
            for _ in range(60):
                task._click_jitter_memory = None
                task.click(Box(900, 500, 40, 16, name="确认"))
        for x, y, _after in self.sent:
            self.assertTrue(901 <= x * WIDTH <= 939 and 501 <= y * HEIGHT <= 515, (x * WIDTH, y * HEIGHT))

    def test_centre_click_untouched(self):
        with self.on:
            _task().click(-1, -1)
        self.assertEqual([(-1, -1, 0)], self.sent)

    def test_offset_error_still_presses(self):
        task = _task()
        with self.on, mock.patch.object(click_jitter, "offset_point", side_effect=RuntimeError("x")):
            task.click(0.5, 0.5)
        self.assertEqual((0.5, 0.5), self.sent[0][:2])


class CallerTest(unittest.TestCase):
    def test_sale_slider_clicks_are_exact(self):
        """Where on the sale slider is how many: those presses never move."""
        source = (ROOT / "src" / "tasks" / "map_trade" / "trader_sell.py").read_text(encoding="utf-8")
        for line in ("self.task.operate_click(x, y, after_sleep=0.4)", "self.task.operate_click(best_x, y, after_sleep=0.4)"):
            at = source.index(line)
            self.assertIn("with click_jitter.exact(self.task):", source[max(0, at - 200) : at])

    def test_setting_words_both_chinese(self):
        from src.ui.traditional import to_traditional

        title = "点击随机偏移和延迟"
        self.assertEqual("點選隨機偏移和延遲", to_traditional(title))  # OpenCC Taiwan wording
        for locale in ("en_US", "ja_JP", "ko_KR"):
            po = (ROOT / "i18n" / locale / "LC_MESSAGES" / "ok.po").read_text(encoding="utf-8")
            self.assertIn(f'msgid "{title}"', po)


if __name__ == "__main__":
    unittest.main()
