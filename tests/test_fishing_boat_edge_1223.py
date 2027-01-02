"""YES-BD2 #174 (v0.5.70 简中, 2026-12-23): on a big boat (a turtle) every sail
starts in its middle.  The game answered each cast with 「当前位置无法抛竿。
请移至船边重新尝试。」; the tool pressed again, went home and back in three
times, started in the middle each time, and stopped."""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from src.tasks import FishingTask as task_file
from src.tasks.fishing import scene
from tests import test_fishing_task as fakes
from tests.test_fishing_task import Clock, FakeGame, fake_task

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fishing"
STEP = 0.4


class EdgeWalkTest(unittest.TestCase):
    def ways(self, walk):
        out = []
        while (step := walk.next()) is not None:
            out.append(step)
        return out

    def reach(self, walk, ways=10**6):
        """How far from the start each way ever gets."""
        place, far = {"ws": 0.0, "ad": 0.0}, dict.fromkeys("wasd", 0.0)
        for key, seconds, _last in self.ways(walk)[:ways]:
            axis = "ws" if key in "ws" else "ad"
            place[axis] += seconds if key in "wd" else -seconds
            far[key] = max(far[key], place[axis] if key in "wd" else -place[axis])
        return far

    def test_each_round_goes_further(self):
        # YES-BD2 #223: two rounds of five steps each way only went round the
        # same spot, +-2 s from where they began.
        self.assertLess(5.0, min(self.reach(task_file._EdgeWalk()).values()))

    def test_each_side_is_looked_at_on_the_way(self):
        """A way along a rail faces along it, the button stays grey there."""
        ways = self.ways(task_file._EdgeWalk())
        for (key, seconds, _last), *after in zip(ways, ways[1:], ways[2:]):
            if seconds > 1:
                self.assertEqual(list(task_file.EDGE_SIDES[key]), [side for side, _s, _l in after])
        self.assertEqual(12, sum(last for _key, _seconds, last in ways))  # a cast at the end of each way

    def test_the_walk_that_worked_is_first(self):
        walk = task_file._EdgeWalk((("w", 2.0), ("a", 0.8)))
        self.assertEqual([("w", 2.0, False), ("w", 1.0, False)], [walk.next(), walk.next()])
        walk.went("w", 2.1)
        key, seconds, last = walk.next()
        self.assertEqual(("a", True), (key, last))
        self.assertAlmostEqual(1.2, seconds)
        walk.went("a", 0.5)
        self.assertEqual((("w", 2.1), ("a", 0.5)), walk.way())
        self.assertEqual("w", walk.next()[0])

    def test_a_walk_that_only_grew_is_not_kept(self):
        walk = task_file._EdgeWalk()
        for key, seconds, _last in self.ways(walk):
            walk.went(key, seconds)
        self.assertIsNone(walk.way())


class CastButtonTest(unittest.TestCase):
    """The hook on the button, real pictures: the player's (middle of the
    turtle) and 2K 繁中 at the edge."""

    def frame(self, name, size=(1920, 1080)):
        x, y, w, h = scene.CAST_LIT_ROI
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[y : y + h, x : x + w] = cv2.imread(str(FIXTURES / name))
        return frame if size == (1920, 1080) else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)

    def test_dim_where_a_cast_is_refused_white_at_the_edge(self):
        for size in ((1920, 1080), (1280, 720), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                self.assertFalse(scene.cast_lit(self.frame("cast_button_dim_cn.png", size)))
                self.assertTrue(scene.cast_lit(self.frame("cast_button_lit_tw.png", size)))

    def test_foam_behind_a_grey_hook_is_not_white(self):
        """YES-BD2 #223: bright water went past behind the button, the tool
        took it for the edge, cast, and was refused again."""
        for name in ("cast_button_foam_cn.png", "cast_button_turtle_cn.png"):
            with self.subTest(name):
                self.assertFalse(scene.cast_lit(self.frame(name)))
        foam = self.frame("cast_button_dim_cn.png")
        x, y, w, h = scene.CAST_LIT_ROI
        foam[y + 150 : y + h, x : x + w] = 250
        self.assertFalse(scene.cast_lit(foam))

    def test_a_darker_or_brighter_screen(self):
        for name, lit in (("cast_button_dim_cn.png", False), ("cast_button_lit_tw.png", True)):
            for gain in (0.6, 0.8, 1.3):
                with self.subTest(name, gain=gain):
                    frame = np.clip(self.frame(name) * gain, 0, 255).astype(np.uint8)
                    self.assertEqual(lit, scene.cast_lit(frame))

    def test_no_picture(self):
        self.assertFalse(scene.cast_lit(None))


class BoatEdgeTest(unittest.TestCase):
    def run_task(self, **kw):
        return fakes.FishingRunTest.run_task(self, **kw)

    def test_walks_to_the_edge_and_fishes_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, traditional=traditional, edge=2.5 * STEP, home=False)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((3, 0), (task.caught, task.recoveries))
                self.assertEqual([("w", 1.0)], game.walks)  # let go as it lights
                self.assertEqual(1, len(game.edge_toasts))  # no cast before the button lights

    def test_something_in_the_way_takes_the_next_way(self):
        ok, task, game = self.run_task(count=2, edge=1.5 * STEP, edge_blocked=("w",), home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((2, 0), (task.caught, task.recoveries))
        self.assertEqual(["w", "a"], [key for key, _seconds in task._edge_way][:2])

    def test_a_button_never_seen_lit_still_gets_there(self):
        clock = Clock()
        game = FakeGame(clock, edge=2.5 * STEP)
        task = fake_task(game, clock, count=2, home=False)
        task.cast_lit = lambda _frame: False
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.run())
        self.assertEqual((2, 0), (task.caught, task.recoveries))

    def test_a_full_bag_at_the_edge_keeps_the_way(self):
        clock = Clock()
        game = FakeGame(clock, edge=1.5 * STEP, bag_full_after=0)
        task = fake_task(game, clock, count=2, sell=False, home=False)
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertFalse(task.run())
        self.assertIn("背包满了", task.info["状态"])
        self.assertEqual(["w"], [key for key, _seconds in task._edge_way])

    def test_the_next_sail_walks_there_at_once(self):
        ok, task, game = self.run_task(count=2, edge=2.5 * STEP, home=False)
        self.assertTrue(ok)
        game.place, game.walks, game.edge_toasts, game.state = [0.0, 0.0], [], [], "idle"
        with mock.patch.object(task_file, "monotonic", game.clock):
            task.run()
        self.assertEqual([("w", 1.0)], game.walks)
        self.assertEqual([], game.edge_toasts)  # the dim button is known: walks before any press

    def test_no_way_stops_and_says_what_to_do(self):
        ok, task, game = self.run_task(count=2, edge=1.0, edge_blocked=("w", "a", "s", "d"), home=False)
        self.assertFalse(ok)
        self.assertEqual((1, 0), (task.recoveries, game.casts))  # one new sail, then it is the boat
        self.assertIn("船边", task.info["状态"])

    def test_the_rail_is_far_and_the_button_needs_facing_the_water(self):
        """#223: 3.9 s from the rail, and white only while facing the water."""
        for start in ((0.0, 0.0), (-3.9, 3.9)):
            with self.subTest(start=start):
                clock = Clock()
                game = FakeGame(clock, edge=3.9)
                game.place, game.facing = list(start), "s"
                there = game.at_edge

                def faces(game=game, there=there):
                    side = {"w": game.place[0], "s": -game.place[0], "d": game.place[1], "a": -game.place[1]}
                    return there() and side[game.facing] >= 3.89

                game.at_edge = faces
                task = fake_task(game, clock, count=2, home=False)
                with mock.patch.object(task_file, "monotonic", clock):
                    self.assertTrue(task.run(), task.info.get("状态"))
                self.assertEqual((2, 0), (task.caught, task.recoveries))

    def test_a_corner_with_no_way_out_is_left_by_a_new_sail(self):
        """The walk ends where nothing lights; from the middle W is enough."""
        clock = Clock()
        game = FakeGame(clock, edge=1.0, edge_blocked=("w", "a", "s", "d"))
        task = fake_task(game, clock, count=2, home=False)
        recover = task._recover

        def sail_again(why, attempt):
            game.edge_blocked = ()
            return recover(why, attempt)

        task._recover = sail_again
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.run(), task.info.get("状态"))
        self.assertEqual((2, 1), (task.caught, task.recoveries))

    def test_the_key_did_not_go_out(self):
        clock = Clock()
        game = FakeGame(clock, edge=1.0)
        task = fake_task(game, clock, count=1, home=False)
        task.hold_key = lambda *_a, **_k: False
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertFalse(task.run())
        self.assertEqual([], game.walks)

    def test_an_ordinary_boat_never_walks(self):
        ok, task, game = self.run_task(count=3, home=False)
        self.assertTrue(ok)
        self.assertEqual(([], None), (game.walks, task._edge_way))

    def test_the_words_are_not_taken_for_each_other(self):
        task = fake_task(FakeGame(Clock()), Clock(), count=0)
        for text, want in (
            ("当前位置无法抛竿。请移至船边重新尝试。", "off_edge"),
            ("目前位置無法拋竿，請到船邊再試一次。", "off_edge"),
            ("背包已满，请清理背包。", "bag_full"),
            ("背包已滿，請清理背包。", "bag_full"),
            ("已使用1个面鱼饵", None),
            ("", None),
        ):
            with self.subTest(text=text), mock.patch.object(task, "_words", return_value=text):
                self.assertEqual(want, task.cast_refused(None))


if __name__ == "__main__":
    unittest.main()
