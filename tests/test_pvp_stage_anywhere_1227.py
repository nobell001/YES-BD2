"""YES-BD2 #190 (v0.6.10, English client): 镜中之战 stayed at 「寻找 PVP 舞台」.

1. The hub opened with the stage right of the middle; the stage picture was
   only looked for left of x 1090, so 10 s went by with the stage in view.
2. Clicks did not walk the character; the keyboard came only after three
   clicks with 10 s each and new searches between them, over a minute.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import PVPTask as module
from src.tasks.PVPTask import STAGE_MOVE_CLICK, STAGE_RESET_STILL, PVPTask
from src.utils.stage_walk import beside_the_floor, find_stage_marker, find_stages, sure_stage
from src.utils.wait_limits import only_flickers, scene, scene_moved

FIXTURES = Path(__file__).parent / "fixtures"
CLONE = FIXTURES / "pvp" / "stage_clone_1227"
PLAYER = FIXTURES / "pvp" / "stage_right_english_issue190_1080.jpg"


def read(path):
    frame = cv2.imread(str(path))
    assert frame is not None, path
    return frame


def clone(name):
    """A hub picture of the 4K clone 2026-12-27, half size, player names cut."""
    return cv2.resize(read(CLONE / f"{name}_960.jpg"), (1920, 1080), interpolation=cv2.INTER_CUBIC)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class SureStageTest(unittest.TestCase):
    def test_found_anywhere_on_screen(self):
        for name, near in (
            (PLAYER.name, (1170, 471)),
            ("stage_curtain_player_1080.jpg", (1238, 408)),
            ("hub_dispatch_crowd_leo_1080.jpg", (502, 597)),
        ):
            with self.subTest(name):
                x, y = sure_stage(read(FIXTURES / "pvp" / name))
                self.assertLess(abs(x - near[0]) + abs(y - near[1]), 20)

    def test_the_carpet_piece_without_its_marker_is_not_the_stage(self):
        for name in ("stage_offscreen_bar_2k_1080.jpg", "stage_loading_issue189_1080.jpg"):
            with self.subTest(name):
                self.assertIsNone(sure_stage(read(FIXTURES / "pvp" / name)))


    def test_the_party_in_front_of_the_marker(self):
        # 4K clone: the ✕ is read on this picture only because the panel is
        # half size; taken out by hand it is the live case.
        frame = clone("marker_covered")
        cv2.rectangle(frame, (1125, 300), (1165, 350), (60, 30, 60), -1)
        self.assertIsNone(find_stage_marker(frame))
        x, y = sure_stage(frame)
        self.assertLess(abs(x - 1136) + abs(y - 482), 20)

    def test_the_carpet_at_the_bar(self):
        frame = clone("at_the_bar")
        self.assertTrue(find_stages(frame))  # a piece of it has the stage's shape
        self.assertIsNone(sure_stage(frame))
        self.assertTrue(beside_the_floor(frame))
        for name in ("marker_covered", "under_arrow_pad"):
            self.assertFalse(beside_the_floor(clone(name)))

    def test_a_stage_under_the_arrow_pad_is_clicked_beside_it(self):
        x, y = sure_stage(clone("under_arrow_pad"))
        self.assertGreater(x, 410)  # the pad ends at x 400
        self.assertLess(x, 490)  # still on the stage
        self.assertLess(abs(y - 855), 45)


class Base(unittest.TestCase):
    def task(self, frame):
        clock = Clock()
        patcher = mock.patch.object(module, "monotonic", clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        task = object.__new__(PVPTask)
        task.config = {"舞台移动方式": STAGE_MOVE_CLICK}
        task.name = "镜中之战"
        task.clock = clock
        task.logs, task.clicks, task.view = [], [], frame
        task._templates, task._match_pause_until = {}, 0.0
        task._missing_template_names, task._match_error_names = set(), set()
        task.info_set = lambda *_a, **_k: None
        task.log_info = task.log_warning = lambda text, *_a, **_k: task.logs.append(text)
        task._save_flow_diagnostic = lambda *_a, **_k: None
        task.capture_frame = lambda: task.view
        task._ocr_text = lambda *_a, **_k: ""
        task._mf_roi = lambda *roi: roi
        task.clear_followers_in_way = lambda: False

        def sleep(seconds):
            clock.now += seconds

        def click(x, y, after_sleep=0.0):
            task.clicks.append((round(x * 1920), round(y * 1080)))
            task.on_click()
            clock.now += after_sleep

        task.on_click = lambda: None
        task.sleep, task.operate_click = sleep, click
        return task

    def start(self, task):
        """Up to the pre-battle dialog, which is not tested here."""
        task._auto_battle_menu_roi = mock.Mock(side_effect=InterruptedError)
        with mock.patch.object(module.run_report, "add_current_note") as note:
            try:
                return task._start_auto_battle(1), note
            except InterruptedError:
                return "dialog", note


class PlayerFrameTest(Base):
    def test_the_stage_is_clicked_at_the_first_look(self):
        for scale in (1.0, 4 / 3):
            with self.subTest(scale):
                task = self.task(cv2.resize(read(PLAYER), None, fx=scale, fy=scale))
                self.assertTrue(task._click_pvp_stage_once(10.0))
                ((x, y),) = task.clicks
                self.assertLess(abs(x - 1170) + abs(y - 471), 25)
                self.assertLess(task.clock.now, 5.0)


class ClicksThatDoNothingTest(Base):
    def test_two_still_clicks_then_the_keyboard(self):
        task = self.task(read(PLAYER))
        walked_at = []
        task._walk_onto_stage = lambda: walked_at.append(task.clock.now) or True
        state, note = self.start(task)
        self.assertEqual("dialog", state)
        self.assertEqual(2, len(task.clicks))
        self.assertLess(walked_at[0], 15.0)
        note.assert_called_once_with(module.MOVE_MODE_NOTES[module.STAGE_MOVE_WASD])

        # The next round of the same run does not click again.
        task.clicks.clear()
        task._wait_for_ocr_patterns = lambda *_a, **_k: (True, "自动战斗")
        self.start(task)
        self.assertEqual([], task.clicks)
        self.assertEqual(2, len(walked_at))

    def test_a_click_that_walks_keeps_its_full_wait(self):
        task = self.task(read(PLAYER))
        moved = np.roll(task.view, (-60, -200), axis=(0, 1))
        task.on_click = lambda: setattr(task, "view", moved)
        task._click_pvp_stage_once(10.0)
        still, seen = task._stage_click_watch()
        for _ in range(12):
            self.assertFalse(still(task.capture_frame()))
            task.sleep(1.0)
        self.assertTrue(seen["moved"])
        self.assertFalse(seen["still"])

    def test_a_loading_screen_is_the_click_working(self):
        task = self.task(read(PLAYER))
        task._clicked_frame = task.view
        still, seen = task._stage_click_watch()
        self.assertFalse(still(read(FIXTURES / "pvp" / "stage_loading_issue189_1080.jpg")))
        task.sleep(5.0)
        self.assertFalse(still(task.view))
        self.assertTrue(seen["moved"])

    def test_one_swallowed_click_is_clicked_again_not_walked(self):
        task = self.task(read(PLAYER))
        moved = np.roll(task.view, (-60, -200), axis=(0, 1))

        def on_click():
            if len(task.clicks) == 2:
                task.view = moved
                task._ocr_text = lambda _frame, name="", **_k: "自动战斗" if name == "PVP 自动战斗" else ""

        task.on_click = on_click
        task._walk_onto_stage = lambda: self.fail("walked")
        state, note = self.start(task)
        self.assertEqual("dialog", state)
        note.assert_not_called()

    def test_a_failed_walk_tries_both_ways_again(self):
        task = self.task(read(PLAYER))
        task._walk_onto_stage = lambda: False
        state, _note = self.start(task)
        self.assertEqual("failed", state)
        self.assertFalse(task._clicks_dont_walk)

    def test_the_walk_skips_the_reset_click(self):
        task = self.task(read(PLAYER))
        task._press_stage_reset = mock.Mock(return_value=True)
        task.hold_keys = lambda *_a, **_k: False  # the first step ends the walk here
        task._clicks_dont_walk = True
        self.assertFalse(task._walk_onto_stage())
        task._press_stage_reset.assert_not_called()

    def test_a_reset_that_stood_still_is_one_of_the_two(self):
        blank = np.full((1080, 1920, 3), 90, dtype=np.uint8)
        task = self.task(blank)

        def recover():
            task._stage_reset_result = STAGE_RESET_STILL
            task.view = read(PLAYER)

        task._recover_stage_position = recover
        task._walk_onto_stage = lambda: True
        self.start(task)
        self.assertEqual(1, len(task.clicks))

    def test_a_new_run_clicks_again(self):
        task = self.task(read(PLAYER))
        task._clicks_dont_walk = True
        task._target_multiplier = lambda: 1
        task._repeat_before_start = lambda: True
        task.run()
        self.assertFalse(task._clicks_dont_walk)


class FromTheBarTest(Base):
    """4K clone 2026-12-27, click-to-move: from the bar a piece of its carpet
    was clicked, the view stood still, and the report said the movement
    setting was wrong."""

    def test_walked_at_once_without_a_word_about_the_setting(self):
        task = self.task(clone("at_the_bar"))
        walked_at = []
        task._walk_onto_stage = lambda: walked_at.append(task.clock.now) or True
        state, note = self.start(task)
        self.assertEqual("dialog", state)
        self.assertEqual([], task.clicks)
        self.assertLess(walked_at[0], 2.0)
        note.assert_not_called()
        self.assertFalse(getattr(task, "_clicks_dont_walk", False))

    def test_the_carpet_is_not_clicked_when_the_walk_fails(self):
        task = self.task(clone("at_the_bar"))
        task._walk_onto_stage = lambda: False
        state, _note = self.start(task)
        self.assertEqual("failed", state)
        self.assertEqual([], task.clicks)


class FlickerTest(unittest.TestCase):
    def test_fire_is_not_a_walk_and_a_walk_is_not_fire(self):
        frame = read(PLAYER)
        rng = np.random.default_rng(1)
        glow = frame.copy()
        for x, y in rng.integers((420, 300), (1480, 900), (60, 2)):
            cv2.circle(glow, (int(x), int(y)), 40, (90, 190, 255), -1)
        glow = cv2.addWeighted(glow, 0.35, frame, 0.65, 0)
        self.assertTrue(scene_moved(scene(frame), scene(glow)))
        self.assertTrue(only_flickers(scene(frame), scene(glow)))
        for shift in (10, 40, 200):
            with self.subTest(shift):
                self.assertFalse(only_flickers(scene(frame), scene(np.roll(frame, shift, axis=1))))
        self.assertFalse(only_flickers(scene(frame), scene(np.zeros_like(frame))))


class OtherFieldsTest(unittest.TestCase):
    """末日之书 and 救赎之塔 click their way the same way."""

    def field(self, cls, moved):
        frames = [np.full((1080, 1920, 3), grey, dtype=np.uint8) for grey in (90, 200 if moved else 90)]
        task = object.__new__(cls)
        task.clicks = []
        task.info_set = task.log_info = lambda *_a, **_k: None
        task.capture_frame = lambda: frames[1]
        task._scene_at_press = scene(frames[0])
        task._field_visible = lambda *_a: True
        task._wait_for = lambda *_a, **_k: False
        task._click_reference = lambda *point, **_k: task.clicks.append(point)
        return task

    def test_doom_book(self):
        from src.tasks import DoomBookTask as doom

        for moved, clicks in ((False, doom.CLICK_STILL_TRIES), (True, doom.CLICK_MAX_TRIES)):
            with self.subTest(moved=moved), mock.patch.object(doom, "find_marker", lambda *_a: (1561, 313)):
                task = self.field(doom.DoomBookTask, moved)
                task._doom_page_visible = lambda *_a: False
                self.assertFalse(doom.CartridgeFieldTask._click_to_marker(task))
                self.assertEqual(clicks, len(task.clicks))

    def test_tower(self):
        from src.tasks import RedemptionTowerTask as tower

        for moved, clicks in ((False, tower.CLICK_STILL_TRIES), (True, tower.CLICK_UP_MAX)):
            with self.subTest(moved=moved), mock.patch.object(tower, "find_castle_marker", lambda *_a: None):
                task = self.field(tower.RedemptionTowerTask, moved)
                task._castle_page_visible = lambda *_a: False
                task._reference = lambda frame: frame
                self.assertFalse(task._click_up())
                self.assertEqual(clicks, len(task.clicks))


if __name__ == "__main__":
    unittest.main()
