"""The page after a 相遇 is not always 「获得好感度动画！」 (YES-BD2 #187, v0.6.8
简中 2026-12-26): 「获得好感度特效！」 and 「获得心契之约！」 (10th 相遇) stood 60 s
each, 5 of 14 相遇, and 格鲁Talk ended as failed with every one of them done."""

import unittest
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.glu_talk import screen
from src.tasks.map_trade.vision import Vision
from tests import test_glu_talk as base

# What the player's log read at the bottom left.
PLAYER_BANNERS = ("获得好感度特效！", "获得心契之约！ 可通过主界面心契之约按钮进行互动。", "获得好感度动画！")


def no_banner(button=True):
    """The recorded page with its banner's words (and its button) painted over."""
    picture = base.frame("cg_page_tw").copy()
    picture[960:1040, 0:600] = 20
    if not button:
        picture[960:1040, 1500:1800] = 20
    return picture


class WordsTest(unittest.TestCase):
    def test_every_banner_the_player_saw(self):
        for banner in PLAYER_BANNERS:
            self.assertEqual(screen.SCENE_CG, screen.dialog_scene([], banner), banner)

    def test_the_button_in_both_languages(self):
        for button in ("主界面设置", "主画面设定"):
            self.assertEqual(screen.SCENE_CG, screen.dialog_scene([], "", button))
        self.assertEqual("", screen.dialog_scene([], "商店", "返回战场"))


@unittest.skipIf(base.ONNXPaddleOcr is None, "onnxocr not installed")
class PageTest(unittest.TestCase):
    def test_only_that_page_has_the_button(self):
        for path in sorted(base.FIXTURES.glob("*.jpg")):
            button = screen.joined(base.read(base.frame(path.stem), screen.CG_BUTTON_ROI))
            expected = screen.SCENE_CG if path.stem == "cg_page_tw" else ""
            self.assertEqual(expected, screen.dialog_scene([], "", button), path.stem)

    def test_its_back_arrow_is_seen_at_every_size(self):
        class Task:
            config = {}
            info_set = log_info = lambda *_a, **_k: None

        for size in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            picture = cv2.resize(no_banner(False), size)
            self.assertTrue(recovery.back_arrow_shown(Vision(Task()), picture), size)
        self.assertFalse(recovery.back_arrow_shown(Vision(Task()), np.zeros((1080, 1920, 3), np.uint8)))


class _Flow(base.FlowTest):
    def play(self, page):
        game = base.Game(self.clock, left=3, episodes=9, cg_at=2)
        plain = game.picture
        game.picture = lambda: page if game.over == "cg" else plain()
        return game, *self.run_task(game)


# Only the two new flows, not the inherited ones again.
for _name in [name for name in dir(base.FlowTest) if name.startswith("test_")]:
    setattr(_Flow, _name, None)


@unittest.skipIf(base.ONNXPaddleOcr is None, "onnxocr not installed")
class FlowTest(_Flow):
    def test_a_page_with_an_unknown_banner_is_left(self):
        game, task, result = self.play(no_banner())
        self.assertTrue(result, task.logs)
        self.assertEqual((3, 0), (game.events, game.left))
        self.assertEqual([], task.saved)
        self.assertFalse([line for line in task.logs if "F2" in line and "没有用" in line])

    def test_a_page_with_nothing_known_is_left_by_its_arrow(self):
        with mock.patch.object(base.GluTalkTask, "_back_arrow_shown", lambda _self, frame: frame[50, 173].max() > 100):
            game, task, result = self.play(no_banner(button=False))
        self.assertTrue(result, task.logs)
        self.assertEqual((3, 0), (game.events, game.left))
        self.assertEqual([], task.saved)
        self.assertTrue([line for line in task.logs if "返回箭头，点它" in line])


del _Flow

if __name__ == "__main__":
    unittest.main()
