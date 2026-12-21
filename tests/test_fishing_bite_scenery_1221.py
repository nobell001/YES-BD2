"""YES-BD2 #167 (v0.5.63 简中 2560x1440, 浅岸): every cast was pressed 1.6 s
after it (15 of 15; the earliest a bite may be taken) and every fish ran
off, while the same player's 367 casts at another spot waited 5.2 s on
average.  Something 「!」-like sat in the bite box the whole wait.

A bite is now a 「!」 WITH its dot under the bar, and a NEW one: whatever
「!」 shape shows before a fish could bite is scenery for that cast.
"""

import unittest
from unittest import mock

from src.tasks.fishing import scene
from tests import test_fishing_task as tf

# The real 「!」 in bite_tw_yes, reference px: bar x952-967 y272-340, dot
# under it to y366.
MARK = (slice(262, 376), slice(944, 976))
SHIFT = 120  # the scenery copy, to the right inside the box


def _with_scenery(frame):
    frame = frame.copy()
    rows, cols = MARK
    frame[rows, cols.start + SHIFT : cols.stop + SHIFT] = tf.BITE[rows, cols]
    return frame


class SceneryGame(tf.FakeGame):
    """A 「!」-shaped thing beside the float from the cast on (on the water
    and with the real bite)."""

    def _shot(self):
        shot = super()._shot()
        if self.state in ("waiting", "bite"):
            shot = _with_scenery(shot)
        return shot


class SceneryRunTest(unittest.TestCase):
    run_task = tf.FishingRunTest.run_task

    def test_a_bite_like_thing_there_from_the_cast_is_not_a_bite(self):
        with mock.patch.object(tf, "FakeGame", SceneryGame):
            ok, task, game = self.run_task(count=2, bite_after=3.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.lost_presses)
        self.assertEqual(2, game.landed)
        self.assertIn("景物", task.info.get("上钩", ""))


class BiteMarkTest(unittest.TestCase):
    def test_the_real_mark_has_its_dot(self):
        for client in ("tw", "cn"):
            with self.subTest(client=client):
                frame = tf._embed(f"bite_{client}_yes.jpg", scene.BITE_ROI)
                marks = scene.bite_marks(frame)
                self.assertEqual(1, len(marks))
                x, y, w, h = marks[0]
                self.assertTrue(945 <= x <= 960 and 265 <= y <= 280, marks)

    def test_a_bar_without_its_dot_is_no_mark(self):
        # A bird's white wing, a lit pole, hair: tall, thin, cream, no dot.
        frame = tf.BITE.copy()
        frame[350:372, 944:976] = tf.WATER[350:372, 944:976]
        self.assertEqual([], scene.bite_marks(frame))
        self.assertFalse(scene.bite_mark(frame))

    def test_scenery_is_left_out_and_a_new_mark_is_not(self):
        scenery = scene.bite_marks(_with_scenery(tf.WATER))
        self.assertEqual(1, len(scenery))
        self.assertFalse(scene.bite_mark(_with_scenery(tf.WATER), scenery=scenery))
        self.assertTrue(scene.bite_mark(_with_scenery(tf.BITE), scenery=scenery))

    def test_same_mark_moves_a_little_only(self):
        a = (952, 272, 14, 68)
        self.assertTrue(scene.same_mark(a, (956, 276, 13, 64)))
        self.assertFalse(scene.same_mark(a, (952 + SHIFT, 272, 14, 68)))
        self.assertFalse(scene.same_mark(a, (952, 272 + 60, 14, 68)))


if __name__ == "__main__":
    unittest.main()
