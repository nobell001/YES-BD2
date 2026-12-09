"""No minimap on the steal walk's first looks (player v0.5.33 1920x1080
简中, 2026-12-08, 跑图+顺便偷窃: 坠入爱河的青年 twice 「小地图认不出位置
（最像的分数 s05_1 0.00）」, the recorded walk from wherever he stood ran
into the wall by 丝路商团商人's tent).  0.00 means nothing to match, not a
weak match: the walk now clears what covers the HUD, looks a while longer
and logs what the frame was, before falling back to the recorded walk.
Real frames of both clients: the player's own (简中), the 2K clone (繁中)."""

from __future__ import annotations

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.tasks.steal import map_walk
from src.tasks.steal import runner as runner_module
from src.tasks.steal.runner import StealRunner
from src.tasks.steal.targets import TARGETS

FIXTURES = Path(__file__).parent / "fixtures" / "steal"
LOVE = next(t for t in TARGETS if t.name == "坠入爱河的青年")
LEGS = map_walk.LEGS["坠入爱河的青年"]


def corner(name: str) -> np.ndarray:
    """A 1080p frame from a top-left corner fixture (the rest black)."""
    part = cv2.imread(str(FIXTURES / "minimap" / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[: part.shape[0], : part.shape[1]] = part
    return frame


def scaled(name: str) -> np.ndarray:
    """A whole frame fixture (720p) at 1080p."""
    return cv2.resize(cv2.imread(str(FIXTURES / "hud_covered_1208" / name)), (1920, 1080), interpolation=cv2.INTER_CUBIC)


# The player's frame at the stop (问题摘要, 21:03:38): beside 丝路's tent.
PLAYER_CN = "player_c5_silk_tent_cn_1080_topleft.jpg"
# 2K 桌面分身 繁中 2026-12-08: beside 丝路's tent; his panel; a talk over it.
CLONE_TW = "tw_2k_c5_silk_shop_field.jpg"
PANEL_CN = "cn_4k_c5_love_panel.jpg"
TALK_TW = "tw_2k_c5_talk_dialog.jpg"


class _Task:
    def __init__(self):
        self.logs = []
        self.sleeps = 0

    def sleep(self, _seconds):
        self.sleeps += 1

    def log_info(self, message):
        self.logs.append(message)

    log_warning = log_info

    def info_set(self, *_args):
        pass


class _Vision:
    """The frames in turn, the last one again and again; counts captures."""

    def __init__(self, *frames):
        self.frames = list(frames)
        self.captures = 0

    def capture(self):
        self.captures += 1
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]


class _Nav:
    """_clear_over_hud as the navigator's: None nothing, "" cleared, else why."""

    def __init__(self, vision, cleared_to=None, answer=""):
        self.vision = vision
        self.cleared_to = cleared_to
        self.answer = answer
        self.clears = []

    def _clear_over_hud(self, step):
        self.clears.append(step)
        if self.cleared_to is not None:
            self.vision.frames = [self.cleared_to]
            return self.answer
        return None

    def _field_keycap_count(self, _frame):
        return 0


def pick(vision, nav=None):
    runner = StealRunner(_Task(), vision, nav)
    return runner, runner._pick_leg(LOVE, LEGS, runner._leg_locators(LOVE, LEGS))


class RealFramesTest(unittest.TestCase):
    def test_both_clients_place_him_by_the_tent(self):
        for name, frame in (("简中 player", corner(PLAYER_CN)), ("繁中 clone", scaled(CLONE_TW))):
            with self.subTest(name):
                _runner, picked = pick(_Vision(frame))
                self.assertIsNotNone(picked)
                x, y = picked[1]
                self.assertLess(abs(x - 240), 15)
                self.assertLess(abs(y - 142), 15)

    def test_covered_frames_score_nothing(self):
        # Both clients: his panel (简中) and a talk (繁中, whose town circle
        # passes for a minimap frame) leave nothing to match.
        for name in (PANEL_CN, TALK_TW):
            with self.subTest(name):
                runner, picked = pick(_Vision(scaled(name)))
                self.assertIsNone(picked)
                self.assertIn("s05_1 0.00", runner.task.logs[-1])


class AbsentMinimapTest(unittest.TestCase):
    def test_a_panel_over_the_hud_is_closed_and_he_is_placed(self):
        for name, after in ((PANEL_CN, corner(PLAYER_CN)), (TALK_TW, scaled(CLONE_TW))):
            with self.subTest(name):
                vision = _Vision(scaled(name))
                nav = _Nav(vision, cleared_to=after)
                runner, picked = pick(vision, nav)
                self.assertIsNotNone(picked)
                self.assertEqual(1, len(nav.clears))
                self.assertTrue(any("画面上找不到小地图（画面 1920×1080，地图按键提示看到 0 个）" in line for line in runner.task.logs))

    def test_a_minimap_drawn_a_moment_later_is_waited_for(self):
        black = np.zeros((1080, 1920, 3), np.uint8)
        frames = [black] * (runner_module.MINIMAP_LOOKS + 3) + [corner(PLAYER_CN)]
        vision = _Vision(*frames)
        runner, picked = pick(vision, _Nav(vision))
        self.assertIsNotNone(picked)

    def test_still_nothing_says_so_and_falls_back(self):
        vision = _Vision(np.zeros((1080, 1920, 3), np.uint8))
        runner, picked = pick(vision, _Nav(vision))
        self.assertIsNone(picked)
        self.assertTrue(any("再等了一下还是画面上找不到小地图" in line for line in runner.task.logs))
        self.assertIn("最像的分数 s05_1 0.00", runner.task.logs[-1])
        # The first looks, the frame for the log twice, the longer looks.
        self.assertEqual(runner_module.MINIMAP_LOOKS + runner_module.MINIMAP_ABSENT_LOOKS + 2, vision.captures)

    def test_a_panel_that_stays_is_said_and_no_longer_looks(self):
        vision = _Vision(scaled(PANEL_CN))
        nav = _Nav(vision, cleared_to=scaled(PANEL_CN), answer="NPC 的天赋技能面板开着，按 Esc 也关不掉")
        runner, picked = pick(vision, nav)
        self.assertIsNone(picked)
        self.assertTrue(any("按 Esc 也关不掉，小地图看不到" in line for line in runner.task.logs))
        self.assertEqual(runner_module.MINIMAP_LOOKS + 1, vision.captures)

    def test_a_weak_match_does_not_look_longer(self):
        # A minimap that is there but does not place him (another town's
        # floor: of the 4K 简中 steal frames the lowest on s05_1, 0.52) is the
        # old case: no clearing, no extra looks.
        vision = _Vision(corner("02_s01_6_cn_1080_topleft.jpg"))
        nav = _Nav(vision)
        runner, picked = pick(vision, nav)
        self.assertIsNone(picked)
        self.assertEqual([], nav.clears)
        self.assertEqual(runner_module.MINIMAP_LOOKS, vision.captures)
        self.assertGreaterEqual(float(runner.task.logs[-1].split("s05_1 ")[1][:4]), runner_module.MINIMAP_ABSENT_SCORE)

    def test_old_navigators_without_the_helpers_still_work(self):
        vision = _Vision(np.zeros((1080, 1920, 3), np.uint8))
        runner, picked = pick(vision, None)
        self.assertIsNone(picked)
        self.assertTrue(any("画面上找不到小地图（画面 1920×1080）" in line for line in runner.task.logs))


if __name__ == "__main__":
    unittest.main()
