"""每日精炼 never picks 「+N」 for a refine number (player 问题摘要, 2026-12-07).

v0.5.27, 一键完成日常, 2560x1440 全屏: the player's first bag screen had only
UR items not yet fully enhanced (no refine star anywhere).  The only number
read on the whole screen was a lone 「4」 at row 3 column 2 (「精炼值：2,1=4」),
the 「+4」 of such an item read without its plus.  每日精炼 opened it (兔子游侠,
穿戴中, buttons 卸除/强化 only), closed it, had nothing else to try and failed;
the retry went home and opened the same item again, and failed again.

A real refine number always sits on a four-pointed star; 「+N」 has none.  The
frames are Leo's real bags (4K, scaled to 1080) holding stars, 「+7」, 「+6」
and blank cells.  The star check is pixels only, so it is the same on the
繁中 and 简中 clients.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks.GearTasks import refine_candidate, star_badges

FIXTURES = Path(__file__).parent / "fixtures"
# Where each grid crop sits on a 1920x1080 frame (as in the tests that own
# them: test_refine_purple_badge, test_junk_gear_badge_pixels).
REFINE_GRID = ("refine/bag_grid_badges_4k_at_1080.jpg", (720, 145))
SR_GRID = ("junk_gear/grid_sr_badges_leo_4k_at_1080.jpg", (700, 150))
# This crop starts 10 px higher than the other junk_gear grids.
UR_GRID = ("junk_gear/grid_ur_no_marks_leo_4k_at_1080.jpg", (700, 140))
NEW_GRID = ("junk_gear/grid_new_marked_leo_4k_at_1080.jpg", (700, 140))
R_GRID = ("junk_gear/grid_r_no_badges_leo_4k_at_1080.jpg", (700, 150))


def bag(fixture, height=1080, alpha=1.0):
    name, (x, y) = fixture
    crop = cv2.imread(str(FIXTURES / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    if height != 1080:
        frame = cv2.resize(frame, (height * 16 // 9, height), interpolation=cv2.INTER_AREA)
    return cv2.convertScaleAbs(frame, alpha=alpha) if alpha != 1.0 else frame


class StarBadgeTest(unittest.TestCase):
    def test_every_refine_number_shows_its_star(self):
        everything = {(r, c) for r in range(6) for c in range(8)}
        for height in (720, 1080, 1440, 2160):
            for alpha in (1.0, 0.6):
                with self.subTest(height=height, alpha=alpha):
                    self.assertEqual(everything, star_badges(bag(REFINE_GRID, height, alpha)))

    def test_plus_seven_and_blank_cells_have_no_star(self):
        # Row 1: 14 15 14 18 10 13 on stars, 「+7」, a sword with nothing.
        for height in (1080, 1440):
            with self.subTest(height=height):
                stars = star_badges(bag(SR_GRID, height))
                self.assertEqual({(0, c) for c in range(6)}, {cell for cell in stars if cell[0] == 0})
                self.assertFalse({(1, 0), (1, 1), (1, 2)} & stars)

    def test_plus_six_among_ur_stars(self):
        stars = star_badges(bag(UR_GRID))
        self.assertNotIn((1, 5), stars)  # 「+6」
        self.assertNotIn((1, 2), stars)  # nothing in the spot
        self.assertIn((1, 4), stars)
        self.assertIn((1, 6), stars)

    def test_single_digit_stars_count(self):
        # 8, 9 and 7 on green stars, and a row of new items with nothing.
        stars = star_badges(bag(NEW_GRID))
        for cell in ((1, 5), (2, 0), (3, 4), (4, 6), (5, 1)):
            self.assertIn(cell, stars)
        self.assertFalse({(0, c) for c in range(8)} & stars)
        self.assertFalse({(4, 0), (4, 1)} & stars)

    def test_darker_or_brighter_screens_keep_the_answer(self):
        # The 2026-12-05 brightness stress variants (HDR, night light, clone).
        from tests.test_brightness_stress_1205 import VARIANTS, shifted

        refine, sr = bag(REFINE_GRID), bag(SR_GRID)
        for kind, value in VARIANTS:
            with self.subTest(kind=kind, value=value):
                self.assertEqual(48, len(star_badges(shifted(refine, kind, value))))
                stars = star_badges(shifted(sr, kind, value))
                self.assertNotIn((0, 6), stars)  # 「+7」
                self.assertIn((0, 5), stars)

    def test_plain_r_items_have_no_star(self):
        self.assertFalse(star_badges(bag(R_GRID)))

    def test_no_frame_is_not_checked(self):
        self.assertIsNone(star_badges(None))
        self.assertEqual(set(), star_badges(np.zeros((1080, 1920, 3), np.uint8)))


class CandidateTest(unittest.TestCase):
    def test_the_players_lone_four_without_a_star_is_not_chosen(self):
        self.assertIsNone(refine_candidate([(2, 1, 4)], set(), set()))

    def test_a_lone_digit_on_a_star_is_still_chosen(self):
        # A cut-off 22 read as 「2」, or a real 9.
        self.assertEqual((2, 1, 4), refine_candidate([(2, 1, 4)], set(), {(2, 1)}))
        self.assertEqual((5, 1, 9), refine_candidate([(2, 1, 4), (5, 1, 9)], set(), {(5, 1)}))

    def test_two_digit_numbers_are_unchanged(self):
        self.assertEqual((0, 7, 22), refine_candidate([(0, 7, 22)], set(), set()))

    def test_not_checked_keeps_the_old_order(self):
        self.assertEqual((2, 1, 4), refine_candidate([(2, 1, 4)], set(), None))


def _task(cells, outcomes):
    from src.tasks.GearTasks import DailyRefineTask

    task = object.__new__(DailyRefineTask)
    task.name = "每日精炼一次"
    task.info, task.logs, task.tried = {}, [], []
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda message, *_a, **_k: task.logs.append(message)
    task.log_warning = lambda *_a, **_k: None
    task._open_equipment_bag = lambda: True
    task._restore_bag_detail_view = lambda: None
    task._leave_to_home = lambda *_a: True
    task._wait_for_grid_cells = lambda: cells
    task.done_already_note = ""
    results = iter(outcomes)
    task._refine_cell = lambda row, column: task.tried.append((row, column)) or next(results)
    return task


class PlayerRunTest(unittest.TestCase):
    def setUp(self):
        from src.tasks import GearTasks

        self.stars = set()
        self.enterContext(mock.patch.object(GearTasks, "star_badges", lambda _f: self.stars))
        self.enterContext(mock.patch.object(GearTasks, "purple_badges", lambda _f: set()))

    def test_the_players_screen_opens_nothing_and_is_a_skip(self):
        task = _task([(2, 1, 4)], [])
        task._next_bag_page = lambda _page: None  # the end of the bag
        self.assertTrue(task.run_claim())
        self.assertEqual([], task.tried)
        self.assertEqual("背包第一页没有强化满、能精炼的装备", task.done_already_note)
        self.assertTrue(any("第3行第2列读到「4」" in line and "+N" in line for line in task.logs))

    def test_an_item_without_refine_and_nothing_else_is_a_skip_not_a_retry(self):
        # The first read had a star there, the popup said otherwise: closed,
        # nothing else on the screen, so no failure that reruns the same item.
        self.stars = {(2, 1)}
        task = _task([(2, 1, 4)], ["no_button"])
        task._next_bag_page = lambda _page: None
        self.assertTrue(task.run_claim())
        self.assertEqual([(2, 1)], task.tried)
        self.assertEqual("背包第一页没有强化满、能精炼的装备", task.done_already_note)

    def test_another_item_is_tried_after_one_without_refine(self):
        self.stars = {(2, 1)}
        task = _task([(2, 1, 4), (3, 0, 12)], ["no_button", "refined"])
        self.assertTrue(task.run_claim())
        self.assertEqual([(3, 0), (2, 1)], task.tried)
        self.assertEqual("", task.done_already_note)

    def test_a_refine_is_not_a_skip(self):
        self.stars = {(0, 5)}
        task = _task([(0, 5, 18)], ["refined"])
        self.assertTrue(task.run_claim())
        self.assertEqual("", task.done_already_note)


class NextScreenTest(unittest.TestCase):
    """Leo 2026-12-07 on the card: 往下滑再找（最多兩頁）."""

    def setUp(self):
        from src.tasks import GearTasks

        self.enterContext(mock.patch.object(GearTasks, "star_badges", lambda *_a: set()))
        self.enterContext(mock.patch.object(GearTasks, "purple_badges", lambda *_a: set()))

    def test_the_second_screen_is_refined(self):
        task = _task([(2, 1, 4)], ["refined"])
        pages = []
        task._next_bag_page = lambda page: pages.append(page) or ([(8, 3, 12)], set(), None)
        task._back_to_bag_top = lambda: pages.append("top")
        self.assertTrue(task.run_claim())
        self.assertEqual([(8, 3)], task.tried)
        self.assertEqual([1, "top"], pages)
        self.assertEqual("", task.done_already_note)

    def test_at_most_two_more_screens_then_a_skip(self):
        task = _task([], [])
        pages = []
        task._next_bag_page = lambda page: pages.append(page) or ([], set(), set())
        self.assertTrue(task.run_claim())
        self.assertEqual([1, 2], pages)
        self.assertEqual("背包前几页都没有强化满、能精炼的装备", task.done_already_note)

    def test_a_refine_found_on_the_first_screen_never_scrolls(self):
        task = _task([(0, 5, 18)], ["refined"])
        task._next_bag_page = lambda _page: self.fail("scrolled")
        self.assertTrue(task.run_claim())

    def test_the_click_goes_to_the_row_on_screen(self):
        from src.tasks.GearTasks import DailyRefineTask, GRID_COLUMNS

        task = object.__new__(DailyRefineTask)
        task.presses, task.logs = [], []
        task._sleep_after_recognition = lambda: None
        task.capture_frame = lambda: None
        task._click_reference = lambda x, y, **_k: task.presses.append((x, y))
        task._wait_boxes = lambda *_a, **_k: [mock.Mock(name="box")]
        task._row_y = {7: 333, 8: 459}
        with mock.patch("src.tasks.GearTasks.popup_shown", lambda _b: True):
            task._open_item_popup(8, 3)
        self.assertEqual([(GRID_COLUMNS[3], 459)], task.presses)


def long_bag():
    """Two of Leo's bag screens one under the other: a list to scroll."""
    first = cv2.imread(str(FIXTURES / REFINE_GRID[0]))[:, :1000]
    second = cv2.imread(str(FIXTURES / NEW_GRID[0]))[:, :1000]
    return np.vstack([first, second])


def screen(content, scrolled, height=1080):
    from src.tasks.GearTasks import GRID_ROI

    x, y, w, h = GRID_ROI
    frame = np.full((1080, 1920, 3), 30, np.uint8)
    frame[y : y + h, x : x + w] = content[scrolled : scrolled + h]
    if height != 1080:
        frame = cv2.resize(frame, (height * 16 // 9, height), interpolation=cv2.INTER_AREA)
    return frame


class ScrollMeasureTest(unittest.TestCase):
    def test_the_move_is_measured(self):
        from src.tasks.GearTasks import scroll_shift

        content = long_bag()
        for height in (1080, 1440, 2160):
            for start, move in ((0, 0), (0, 40), (0, 126), (100, 250), (300, 280)):
                with self.subTest(height=height, start=start, move=move):
                    shift = scroll_shift(screen(content, start, height), screen(content, start + move, height))
                    self.assertIsNotNone(shift)
                    self.assertAlmostEqual(move, shift, delta=2)

    def test_too_far_or_nothing_to_see_is_not_guessed(self):
        from src.tasks.GearTasks import scroll_shift

        content = long_bag()
        self.assertIsNone(scroll_shift(screen(content, 0), screen(content, 700)))
        blank = np.full((1080, 1920, 3), 30, np.uint8)
        self.assertIsNone(scroll_shift(blank, blank))
        self.assertIsNone(scroll_shift(None, blank))

    def test_rows_on_screen(self):
        from src.tasks.GearTasks import GRID_ROWS, visible_rows

        self.assertEqual(list(enumerate(GRID_ROWS)), visible_rows(0))
        self.assertEqual([(r, GRID_ROWS[r - 5]) for r in range(5, 11)], visible_rows(630))
        rows = visible_rows(700)
        self.assertTrue(all(195 <= y <= 850 for _r, y in rows))
        self.assertEqual(list(range(6, 11)), [r for r, _y in rows])


class ScrollPageTest(unittest.TestCase):
    """The scroll itself, on a list that moves 90 px (1080) per notch."""

    def _task(self, per_notch=90, limit=830):
        from src.tasks.GearTasks import DailyRefineTask

        content = long_bag()
        task = object.__new__(DailyRefineTask)
        task.logs, task.info, task.wheels = [], {}, []
        task.offset = 0
        task.log_info = lambda message, *_a, **_k: task.logs.append(message)
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.sleep = lambda *_a: None
        task.capture_frame = lambda: screen(content, task.offset)

        def wheel(_point, amount, count=1, **_k):
            task.wheels.append(amount)
            if amount < 0:
                task.offset = min(limit, task.offset - amount * per_notch)
            else:
                task.offset = 0

        task.scroll_client = wheel
        task._scrolled = 0.0
        # One star 12 read at list row 8, column 4, wherever it is on screen.
        task._grid_boxes = lambda _frame: [
            mock.Mock(name="b", x=1156 + 30, y=207 + 8 * 126 - task.offset + 6, width=14, height=20)
        ]
        return task

    def test_one_screen_down_reads_rows_by_their_place_in_the_list(self):
        from src.tasks import GearTasks

        task = self._task()
        boxes = task._grid_boxes

        def named(frame):
            out = boxes(frame)
            for box in out:
                box.name = "12"
            return out

        task._grid_boxes = named
        with mock.patch.object(GearTasks, "star_badges", lambda _f, rows: {(r, 3) for r in range(len(rows))}):
            cells, _purple, stars = task._next_bag_page(1)
        self.assertGreaterEqual(task.offset, 5 * 126)
        self.assertEqual(task.offset, task._scrolled)
        self.assertIn((8, 3, 12), cells)
        self.assertIn((8, 3), stars)
        self.assertEqual(-1, task.wheels[0])  # one notch first, then sized
        self.assertTrue(all(abs(task.wheels[i]) <= 3 for i in range(len(task.wheels))))
        # Row 8 is where it shows now, and the bag goes back to the top after.
        self.assertEqual(round(207 + 8 * 126 - task.offset), task._row_y[8])
        task._back_to_bag_top()
        self.assertEqual(0, task.offset)

    def test_the_end_of_the_list_stops(self):
        task = self._task(limit=0)
        self.assertIsNone(task._next_bag_page(1))
        self.assertTrue(any("到底" in line for line in task.logs))

    def test_a_move_too_big_to_measure_stops(self):
        task = self._task(per_notch=700, limit=900)
        self.assertIsNone(task._next_bag_page(1))
        self.assertTrue(any("认不出滑了多少" in line for line in task.logs))


if __name__ == "__main__":
    unittest.main()
