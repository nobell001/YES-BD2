"""YES-BD2 #179 (v0.6.0 简中 1920x1080): 深渊巨口 by day only, 40 s waits
without a bite (the unpressed 「!」 comes back every ~6 s, so it was there
and not read).

Deduced, not seen (28 day casts on 2K read every 「!」): the player's costume
has a big lit figure right behind the 「!」, and by day its skin is as cream
as the 「!」, so both were one blob.  The skin backdrop here is made up; the
「!」 on it is the real one of 2K 2026-12-24, its grey edge worn thin.

Same live round: 码头 → 主页 pressed the top-right button once more while 主页
was still fading in, which opens the ≡ menu there.
"""

import unittest
from unittest import mock

import cv2
import numpy as np

from src.tasks.fishing import scene
from tests import test_fishing_task as tf

DAY = tf._embed("bite_day_yes.jpg", scene.BITE_ROI)
DAY_WATER = tf._embed("bite_day_no.jpg", scene.BITE_ROI)
SKIN = (178, 222, 252)  # BGR of lit skin: hue 36, S 75, V 252


def _mark_alone():
    """How much of each pixel is the 「!」 (its yellow and a thin edge)."""
    hsv = cv2.cvtColor(DAY, cv2.COLOR_BGR2HSV)
    core = (hsv[..., 0] >= 8) & (hsv[..., 0] <= 33) & (hsv[..., 1] >= 40) & (hsv[..., 2] >= 190)
    core[:, :935] = core[:, 985:] = False
    core[:265] = core[385:] = False
    core = cv2.dilate(core.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(float)
    return cv2.GaussianBlur(core, (3, 3), 0)[..., None]


def _on(backdrop):
    share = _mark_alone()
    return (backdrop * (1 - share) + DAY * share).astype(np.uint8)


def _figure(skin=SKIN):
    """A lit figure behind the girl, over the whole middle of the box."""
    frame = DAY_WATER.copy()
    frame[225:445, 860:1060] = skin
    return frame


# What the least-S / least-V masks all merge: skin as yellow and as bright as
# the 「!」 itself.  Only that it was not there a moment ago tells it.
SAME_AS_MARK = (170, 246, 254)


class SkinGame(tf.FakeGame):
    FIGURE = _figure()
    BITTEN = _on(FIGURE)

    def _shot(self):
        if self.state == "bite":
            return self.BITTEN.copy()
        if self.state == "waiting":
            return self.FIGURE.copy()
        return super()._shot()


class BiteOnBrightTest(unittest.TestCase):
    run_task = tf.FishingRunTest.run_task

    def test_the_mark_by_day(self):
        self.assertEqual(1, len(scene.bite_marks(DAY)))
        self.assertEqual([], scene.bite_marks(DAY_WATER))

    def test_the_mark_on_lit_skin(self):
        self.assertEqual([], scene.bite_marks(SkinGame.FIGURE))
        marks = scene.bite_marks(SkinGame.BITTEN)
        self.assertEqual(1, len(marks))
        self.assertTrue(scene.same_mark(marks[0], scene.bite_marks(DAY)[0]))

    def test_a_fish_is_landed_with_lit_skin_behind_the_mark(self):
        with mock.patch.object(tf, "FakeGame", SkinGame):
            ok, task, game = self.run_task(count=2, bite_after=3.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((2, 2, 0), (game.casts, game.landed, game.lost_presses))


class LateBiteTest(unittest.TestCase):
    run_task = tf.FishingRunTest.run_task

    def test_a_new_bar_is_told_from_the_look_before(self):
        before, now = _figure(SAME_AS_MARK), _on(DAY_WATER)
        self.assertTrue(scene.new_bar(scene.bite_box(now), scene.bite_box(DAY_WATER)))
        self.assertFalse(scene.new_bar(scene.bite_box(DAY_WATER), scene.bite_box(DAY_WATER)))
        self.assertFalse(scene.new_bar(scene.bite_box(DAY_WATER), scene.bite_box(now)))  # it went
        # The whole figure coming in is no bar.
        self.assertFalse(scene.new_bar(scene.bite_box(before), scene.bite_box(DAY_WATER)))

    def test_a_bar_without_a_dot_counts_only_after_the_longest_real_wait(self):
        bar_only = DAY.copy()
        x, y, w, h = scene.bite_marks(DAY)[0]
        bar_only[y + h : y + h + 45, x - 10 : x + w + 10] = DAY_WATER[y + h : y + h + 45, x - 10 : x + w + 10]
        self.assertEqual([], scene.bite_marks(bar_only))

        class Game(tf.FakeGame):
            def _shot(self):
                if self.state == "waiting":
                    since = self.clock() - self.cast_at
                    return (bar_only if 3.0 <= since < 4.2 else DAY_WATER).copy()
                return bar_only.copy() if self.state == "bite" else super()._shot()

        with mock.patch.object(tf, "FakeGame", Game):
            ok, task, game = self.run_task(count=1, bite_after=9.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((1, 1, 0), (game.casts, game.landed, game.lost_presses))
        self.assertIn("新冒出", task.info["上钩"])

    def test_scenery_that_went_away_does_not_hide_the_bite_for_good(self):
        # A 「!」 look where the bite comes, 0.3-0.6 s after the cast only.
        # The bite shows 1.2 s and comes back 6 s later, as in the game.
        class Game(tf.FakeGame):
            def _shot(self):
                if self.state == "bite" and (self.clock() - self.cast_at - self.bite_after) % 6.0 > 1.2:
                    return tf.WATER.copy()
                return super()._shot()

        with mock.patch.object(tf, "FakeGame", Game):
            ok, task, game = self.run_task(count=1, bite_after=3.0, ghost_bite=(0.3, 0.3), home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((1, 1), (game.casts, game.landed))

    def test_a_wait_without_a_bite_keeps_its_own_screen(self):
        kept = []
        with mock.patch.object(tf.task_file.problem_report, "note_give_up", lambda task, frame: kept.append(frame)):
            ok, _task, game = self.run_task(count=1, bite_after=999, home=False)
        self.assertFalse(ok)
        self.assertEqual(game.casts, len(kept))
        self.assertTrue(all(np.array_equal(frame, tf.WATER) for frame in kept))


class HomeFadingInTest(unittest.TestCase):
    run_task = tf.FishingRunTest.run_task

    def test_the_house_is_not_pressed_again_once_the_dock_is_gone(self):
        presses = []

        class SlowHome(tf.FakeGame):
            def click(self, x, y, after_sleep=0.0):
                if tf.near((x, y), *scene.DOCK_HOME_POINT, slack=20):
                    presses.append(self.state)
                    if self.state == "dock":
                        self.tick(0.02)
                        self.go("loading_home", 5.0)
                        return
                super().click(x, y, after_sleep)

        with mock.patch.object(tf, "FakeGame", SlowHome):
            ok, task, game = self.run_task(count=1)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(["dock"], presses)
        self.assertEqual("home", game.state)

    def test_a_press_the_dock_did_not_take_is_made_again(self):
        presses = []

        class DeafDock(tf.FakeGame):
            def click(self, x, y, after_sleep=0.0):
                if tf.near((x, y), *scene.DOCK_HOME_POINT, slack=20):
                    presses.append(self.state)
                    if len(presses) == 1:
                        self.tick(0.02)
                        return
                super().click(x, y, after_sleep)

        with mock.patch.object(tf, "FakeGame", DeafDock):
            ok, task, game = self.run_task(count=1)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(["dock", "dock"], presses)


if __name__ == "__main__":
    unittest.main()
