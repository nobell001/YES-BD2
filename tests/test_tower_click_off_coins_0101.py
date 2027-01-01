"""YES-BD2 #221 (v0.6.28, 1080p clone, 2027-01-01): one step below the 魔王城
altar its marker stood at (963, 82), under the gold at the top of the screen.
Every click on it opened the gold's window, the next click closed it: 12 clicks
and 70 s.  The ground beside a button is clicked instead."""

import unittest
from unittest import mock

import numpy as np

from src.tasks import RedemptionTowerTask as tower
from src.tasks.DoomBookTask import DoomBookTask
from src.utils.stage_walk import FIELD_HUD_BOXES, MARKER_TARGET, ground_point


def inside(point, box):
    return box[0] <= point[0] < box[2] and box[1] <= point[1] < box[3]


class GroundPointTest(unittest.TestCase):
    def test_marker_under_the_gold_is_clicked_just_below_it(self):
        x, y = ground_point((963, 82))
        self.assertLess(abs(x - 963), 5)
        # The circle reaches 145 px below its marker (field_altar_marker_2k).
        self.assertTrue(115 <= y <= 82 + 100, y)

    def test_free_ground_is_clicked_itself(self):
        for point in ((970, 169), (955, 250), (1877, 160), (400, 500)):
            self.assertEqual(point, ground_point(point))

    def test_never_on_a_button(self):
        for x in range(5, 1920, 45):
            for y in range(5, 1080, 35):
                point = ground_point((x, y))
                self.assertFalse(any(inside(point, box) for box in FIELD_HUD_BOXES), (x, y, point))
                self.assertLessEqual(abs(point[1] - MARKER_TARGET[1]), abs(y - MARKER_TARGET[1]) + 1)


class TowerClickTest(unittest.TestCase):
    def run_click_up(self, opens_after, markers):
        task = tower.RedemptionTowerTask.__new__(tower.RedemptionTowerTask)
        clicks = []
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), np.uint8)
        task._reference = lambda frame: frame
        task._field_visible = lambda _frame: True
        task._castle_page_visible = lambda _frame: bool(clicks) and opens_after(clicks)
        task._wait_for = lambda check, timeout: check(None)
        task._click_reference = lambda x, y, after_sleep=0: clicks.append((x, y))
        task.info_set = task.log_info = lambda *_a, **_k: None
        marks = iter(markers)
        with (
            mock.patch.object(tower, "find_castle_marker", lambda _f: next(marks)),
            mock.patch("src.tasks.PVPTask.clicks_moved_nothing", lambda _t: False),
        ):
            return task._click_up(), clicks

    def test_the_players_field_opens_on_the_first_marker_click(self):
        on_gold = lambda point: inside(point, (630, 30, 1290, 95))
        done, clicks = self.run_click_up(
            lambda clicks: len(clicks) > 1 and not on_gold(clicks[-1]),
            [None, (963, 82)] + [None, (963, 82)] * 6,
        )
        self.assertTrue(done)
        self.assertEqual(2, len(clicks))

    def test_a_marker_that_stays_put_is_not_clicked_twelve_times(self):
        done, clicks = self.run_click_up(lambda _clicks: False, [None, (963, 82)] * 7)
        self.assertFalse(done)
        self.assertEqual(2, sum(1 for point in clicks if point != tower.CLICK_UP_POINT))

    def test_a_marker_that_comes_nearer_is_clicked_on(self):
        places = [(963, 60 + 40 * step) for step in range(12)]
        _done, clicks = self.run_click_up(lambda _clicks: False, places)
        self.assertEqual(tower.CLICK_UP_MAX, len(clicks))


class DoomBookClickTest(unittest.TestCase):
    def test_marker_under_a_button_is_clicked_beside_it(self):
        task = DoomBookTask.__new__(DoomBookTask)
        clicks = []
        task.capture_frame = lambda: np.zeros((1080, 1920, 3), np.uint8)
        task._field_visible = lambda _frame: True
        task._doom_page_visible = lambda _frame: bool(clicks)
        task._wait_for = lambda check, timeout: check(None)
        task._click_reference = lambda x, y, after_sleep=0: clicks.append((x, y))
        task.info_set = task.log_info = lambda *_a, **_k: None
        with mock.patch("src.tasks.DoomBookTask.find_marker", lambda _f: (1000, 70)):
            self.assertTrue(task._click_to_marker())
        self.assertFalse(any(inside(clicks[0], box) for box in FIELD_HUD_BOXES))


class SingleRunReportTest(unittest.TestCase):
    """2K live 2027-01-01: 救赎之塔 started on its own, no level cleared this
    season: 今日报表 showed a ✓ and no reason."""

    def entry(self, note_age):
        import tempfile
        import time
        from types import SimpleNamespace

        from src.tasks import run_log
        from src.tasks.BaseBD2Task import BaseBD2Task
        from src.tasks.run_history import _log_single_run

        task = SimpleNamespace(name="救赎之塔")
        BaseBD2Task.done_already(task, "这一期还没通过任何一关。")
        now = time.time()
        with tempfile.TemporaryDirectory() as folder:
            _log_single_run(task, {}, True, now - 30 + note_age, now + 60, folder)
            return run_log.entries(folder=folder)[0]

    def test_skipped_with_the_reason(self):
        entry = self.entry(0)
        self.assertEqual("skip", entry["state"])
        self.assertIn("还没通过任何一关", entry["note"])

    def test_a_note_of_an_earlier_run_is_not_this_runs(self):
        entry = self.entry(60)
        self.assertEqual("done", entry["state"])
        self.assertNotIn("还没通过", entry["note"])


if __name__ == "__main__":
    unittest.main()
