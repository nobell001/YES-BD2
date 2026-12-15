"""Steal popup: buttons re-read until they hold still (YES-BD2 #124, contributor PR #127)."""

import unittest
from unittest.mock import Mock, patch

from src.tasks.steal.panel import Popup
from src.tasks.steal.runner import StealRunner


def at(y):
    return Popup(True, steal_button=(1052, y), cancel_button=(820, y))


class PopupMotion(unittest.TestCase):
    def setUp(self):
        self.runner = object.__new__(StealRunner)
        self.runner.task = Mock()
        self.runner.look_popup = Mock()
        self.runner.click = Mock()

    def test_cancel_follows_animation(self):
        self.runner.look_popup.side_effect = [at(700), at(681), at(680), Popup(False)]
        self.assertTrue(self.runner.cancel_popup(at(725)))
        self.runner.click.assert_called_once_with((820, 680), after_sleep=0.4)

    def test_unstable_button_is_not_used(self):
        self.runner.look_popup.side_effect = [at(y) for y in (717, 709, 701, 693)]
        self.assertIsNone(self.runner._settled_popup(at(725), cancel=False).steal_button)

    def test_second_attempt_rechecks_cost_and_position(self):
        for last in (Popup(True, paid=True), Popup(False), at(680)):
            with self.subTest(last=last):
                runner = self.runner
                runner.vision = Mock()
                runner.status = Mock()
                runner.wait = lambda timeout, condition: condition()
                runner.cancel_popup = Mock()
                runner.click.reset_mock()
                runner.look_popup.side_effect = [at(725), at(700), at(699), last, last]

                def twice(label, press, confirmed, **options):
                    press()
                    press()
                    return False

                with patch("src.tasks.steal.runner.press_and_confirm", twice):
                    result = runner.steal_with(Mock(press_point=(100, 100)))
                points = [call.args[0] for call in runner.click.call_args_list]
                expected = [(100, 100), (1052, 699)]
                if last.steal_button:
                    expected.append((1052, 680))
                self.assertEqual(points, expected)
                self.assertEqual(result, "paid" if last.paid else "refused")
