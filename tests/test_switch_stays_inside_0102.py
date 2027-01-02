"""Leo 2027-01-02 「你的滑動開關 都會超出框外 才收回來」「你要保留原有的q彈感」: on every
frame of the slide the moving part is inside its frame, and it still bounces."""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication

from src.ui.shell import motion
from src.ui.shell.widgets import Segmented, Toggle


class SwitchStaysInsideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def show(self, widget):
        widget.show()
        self.addCleanup(widget.close)
        self.app.processEvents()
        return widget

    def frames(self, animation, rect):
        """``rect()`` at every 4 ms of ``animation``, without waiting for it."""
        animation.pause()
        drawn = []
        for now in range(0, animation.duration(), 4):
            animation.setCurrentTime(now)
            drawn.append(rect())
        animation.stop()
        return drawn

    def test_toggle(self):
        for small in (False, True):
            for start in (False, True):
                with self.subTest(small=small, start=start):
                    toggle = self.show(Toggle(start, small=small))
                    toggle.setChecked(not start)
                    drawn = self.frames(toggle._anim, toggle._thumb)
                    rim = toggle.INSET
                    for thumb in drawn:
                        self.assertGreaterEqual(thumb.left(), rim - 1e-6)
                        self.assertLessEqual(thumb.right(), toggle._w - rim + 1e-6)
                        self.assertGreaterEqual(thumb.top(), 2 - 1e-6)
                        self.assertLessEqual(thumb.bottom(), toggle._h - 2 + 1e-6)
                    narrowest = min(thumb.width() for thumb in drawn)
                    self.assertLess(narrowest, drawn[0].width() - 2, "the bounce is gone")
                    toggle._pos = float(toggle.isChecked())
                    self.assertEqual(toggle._thumb().width(), toggle._thumb().height())

    def test_segmented(self):
        for options in (("这台桌面", "桌面分身"), ("一", "两个字", "三个字的", "最后这一个")):
            for first, last in ((options[0], options[-1]), (options[-1], options[0])):
                with self.subTest(options=options, to=last):
                    row = self.show(Segmented(options, first))
                    row.set_value(last)
                    button = row.button(last)
                    self.assertTrue(row._pill.running())
                    room = QRectF(row.button(options[0]).geometry()).united(
                        QRectF(row.button(options[-1]).geometry())
                    )
                    drawn = self.frames_of_pill(row, button)
                    for pill in drawn:
                        self.assertTrue(
                            room.adjusted(-1e-6, -1e-6, 1e-6, 1e-6).contains(pill), (room, pill)
                        )
                    narrowest = min(pill.width() for pill in drawn)
                    self.assertLess(narrowest, button.width() - 2, "the bounce is gone")
                    self.assertEqual(QRectF(button.geometry()), row._pill_rect(button))

    def frames_of_pill(self, row, button):
        # A paused animation does not count as running.
        with mock.patch.object(row._pill, "running", return_value=True):
            return self.frames(row._pill._anim, lambda: row._pill_rect(button))

    def test_a_bounce_between_other_options_is_left_alone(self):
        frame = QRectF(3, 3, 300, 30)
        middle = QRectF(110, 3, 80, 30)
        self.assertEqual(middle, motion.keep_inside(middle, frame))

    def test_a_hard_landing_never_flattens_it_away(self):
        frame = QRectF(3, 3, 300, 30)
        pill = motion.keep_inside(QRectF(400, 3, 80, 30), frame)
        self.assertEqual(frame.right(), pill.right())
        self.assertGreaterEqual(pill.width(), 80 * (1 - motion.SQUASH_MOST))


if __name__ == "__main__":
    unittest.main()
