"""Live 2K 2026-12-30: the cause was the sunlit turtle behind the cast button,
read as the lit charge ring; the run reeled every cast in (TurtleByDayTest).

A player, 2026-12-30: 「抛竿失败就自己回码头了…看一遍鱼笼，接着回到钓场，再抛竿，
失败，回码头重复」.  Players' logs: at :00 and :30 of every hour (night to day
and back) the game takes no cast for a while and puts the character back where
the sail started; three lost casts sent the run home."""

import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import FishingTask as task_file
from src.tasks.fishing import scene
from tests.test_fishing_task import Clock, FakeGame, WATER, _embed, fake_task

STEP = task_file.EDGE_STEP_SECONDS


class TurningGame(FakeGame):
    """``turn``: (casts landed before it, s without a cast taken).  ``mute``:
    the 「站的位置不能抛竿」 toast is never read.  ``blink``: with the toast up
    the coin pill is missed for one look."""

    def __init__(self, clock, turn=None, mute=False, blink=False, dead=False, **kw):
        super().__init__(clock, **kw)
        self.turn, self.mute, self.blink, self.dead = turn, mute, blink, dead
        self.deaf_until = 0.0
        self.lost = []
        self.blinks = 0

    def space(self, held=0.0):
        now = self.clock()
        if self.state == "idle":
            if self.turn and self.casts >= self.turn[0]:
                self.deaf_until, self.turn = now + self.turn[1], None
                self.place = [0.0, 0.0]
            if self.dead or now < self.deaf_until:
                self.lost.append(now)
                return
        super().space(held)

    def boxes(self, frame, roi, name):
        found = super().boxes(frame, roi, name)
        if self.mute and name == "抛竿提示":
            return []
        toast = self.edge_toasts and self.clock() - self.edge_toasts[-1] < 0.2
        if self.blink and toast and name == "钓鱼待机":
            self.blinks += 1
            return []
        return found


class DayTurnTest(unittest.TestCase):
    def run_task(self, count=3, cast_lit=None, **kw):
        clock = Clock()
        game = TurningGame(clock, **kw)
        task = fake_task(game, clock, count=count, home=False)
        if cast_lit is not None:
            task.cast_lit = cast_lit
        with mock.patch.object(task_file, "monotonic", clock):
            return task.run(), task, game

    def test_a_turn_is_waited_out_on_the_boat(self):
        for seconds in (6, 12, 25):
            for traditional in (True, False):
                with self.subTest(seconds=seconds, traditional=traditional):
                    ok, task, game = self.run_task(turn=(1, seconds), traditional=traditional)
                    self.assertTrue(ok, task.info.get("状态"))
                    self.assertEqual((3, 0), (task.caught, task.recoveries))
                    self.assertTrue(game.lost)

    def test_on_a_big_boat_it_walks_to_the_edge_again(self):
        ok, task, game = self.run_task(turn=(1, 9), edge=1.5 * STEP)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0), (task.caught, task.recoveries))
        self.assertEqual(("w", round(2 * STEP, 2)), game.walks[-1])

    def test_a_turn_no_longer_than_ever_seen_does_not_walk_a_small_boat(self):
        ok, task, game = self.run_task(turn=(1, 11))
        self.assertTrue(ok)
        self.assertEqual([], game.walks)

    def test_after_a_turn_on_a_big_boat_the_dim_button_is_enough(self):
        """The middle again and the toast never read: walks before a press."""
        ok, task, game = self.run_task(turn=(1, 6), edge=1.5 * STEP, mute=True)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0), (task.caught, task.recoveries))

    def test_a_button_that_always_looks_lit_still_gets_there(self):
        """Snow behind the button (1302x732): it reads lit in the middle too."""
        for mute in (False, True):
            with self.subTest(mute=mute):
                ok, task, game = self.run_task(edge=3.5 * STEP, cast_lit=lambda _frame: True, mute=mute)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((3, 0), (task.caught, task.recoveries))
                self.assertEqual([("w", round(STEP, 2))] * 5, game.walks[:5])

    def test_a_button_that_never_looks_lit_does_not_walk_a_good_place(self):
        ok, task, game = self.run_task(cast_lit=lambda _frame: False)
        self.assertTrue(ok)
        self.assertEqual([], game.walks)

    def test_the_toast_never_read_the_dim_button_says_it(self):
        ok, task, game = self.run_task(edge=2.5 * STEP, mute=True)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0), (task.caught, task.recoveries))
        self.assertTrue(game.walks)

    def test_the_toast_counts_with_the_coin_pill_missed(self):
        ok, task, game = self.run_task(edge=1.5 * STEP, blink=True)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertTrue(game.blinks)
        self.assertEqual((3, 0), (task.caught, task.recoveries))
        self.assertEqual(1, len(game.edge_toasts))

    def test_a_game_that_takes_no_cast_at_all_still_stops(self):
        ok, task, game = self.run_task(dead=True)
        self.assertFalse(ok)
        self.assertEqual(task_file.RECOVER_MAX, task.recoveries)
        self.assertIn("一直按抛竿", task.info["状态"])
        self.assertTrue(game.walks)  # Leo: a cast not taken = walk to the edge

    def test_only_the_dim_button_and_no_way_goes_home_first(self):
        ok, task, game = self.run_task(edge=1.0, mute=True, edge_blocked=("w", "a", "s", "d"))
        self.assertFalse(ok)
        self.assertEqual(task_file.RECOVER_MAX, task.recoveries)
        self.assertIn("一直按抛竿", task.info["状态"])

    def test_the_boat_as_it_refused_is_kept_for_a_report(self):
        with mock.patch.object(task_file.problem_report, "note_give_up") as kept:
            self.run_task(dead=True)
        self.assertEqual(task_file.RECOVER_MAX + 1, kept.call_count)


TURTLE = WATER | _embed("charge_off_turtle_line_out.png", scene.CHARGE_ROI)


class TurtleByDay(FakeGame):
    """Live 2K 2026-12-30 14:04: the line is out and the camera has turned the
    turtle's sunlit head behind the button; a press then reels the line in."""

    def _shot(self):
        return TURTLE.copy() if self.state == "waiting" else super()._shot()

    def space(self, held=0.0):
        if self.state == "waiting":
            self.reeled_in = getattr(self, "reeled_in", 0) + 1
            self.go("hud_in", 0.5)
            return
        super().space(held)


class CountedTurn(FakeGame):
    """Live 2K 2026-12-30 14:00: after ``after`` casts the game counts down
    3 s with a toast, is black for 6 s, then the character is in the middle."""

    def __init__(self, clock, after=1, **kw):
        super().__init__(clock, **kw)
        self.after, self.black_at, self.lost = after, None, 0

    def _phase(self):
        if self.black_at is None and self.state == "idle" and self.casts >= self.after:
            self.after, self.black_at = 10 ** 6, self.clock() + 3.0
        if self.black_at is not None:
            if self.clock() >= self.black_at + 6.0:
                self.black_at, self.state, self.place = None, "idle", [0.0, 0.0]
            elif self.clock() >= self.black_at:
                self.state = "black"

    def frame(self, *a, **k):
        self._phase()
        return super().frame(*a, **k)

    def space(self, held=0.0):
        self._phase()
        if self.black_at is not None:
            self.lost += 1
            return
        super().space(held)

    def boxes(self, frame, roi, name):
        self._phase()
        if name == "抛竿提示" and self.black_at is not None and self.state == "idle":
            # 繁中 「稍後將進入下一個時間段。3」 comes out of our OCR like this.
            return [SimpleNamespace(name="稍后将进入下一个时间段。3", x=750, y=228, width=420, height=22)]
        return super().boxes(frame, roi, name)


class LiveDayTest(unittest.TestCase):
    def run_game(self, kind, count=3, ring=None, **kw):
        clock = Clock()
        game = kind(clock, **kw)
        task = fake_task(game, clock, count=count, home=False)
        with mock.patch.object(task_file, "monotonic", clock):
            if ring is None:
                return task.run(), task, game
            with mock.patch.object(task_file.scene, "charge_ring", lambda _frame: ring(game)):
                return task.run(), task, game

    def test_a_sunlit_turtle_behind_the_button_is_no_charge(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_game(TurtleByDay, traditional=traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((3, 0, 3), (task.caught, task.recoveries, game.casts))

    def test_the_arc_glowing_on_after_a_cast_is_no_stuck_charge(self):
        """2K: 0.34-0.56 s after each cast; twice that on a slower PC."""
        ok, task, game = self.run_game(
            TurtleByDay, ring=lambda game: game.state == "waiting" and game.clock() - game.cast_at < 1.2)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0, 3), (task.caught, task.recoveries, game.casts))

    def test_any_picture_no_press_lets_go_is_believed_once_only(self):
        ok, task, game = self.run_game(TurtleByDay, ring=lambda game: game.state in ("waiting", "hud_in", "idle"))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0), (task.caught, task.recoveries))

    def test_the_games_countdown_is_waited_out(self):
        for traditional in (True, False):
            for edge in (None, 1.5 * STEP):
                with self.subTest(traditional=traditional, edge=edge):
                    ok, task, game = self.run_game(CountedTurn, traditional=traditional, edge=edge)
                    self.assertTrue(ok, task.info.get("状态"))
                    self.assertEqual((3, 0), (task.caught, task.recoveries))
                    self.assertLessEqual(game.lost, 1)
                    self.assertEqual(edge is not None, bool(game.walks))

    def test_the_ring_is_told_in_every_window_size(self):
        shown = {"charge_on.png": True, "charge_low.png": True, "charge_on_turtle_day.png": True,
                 "charge_off_turtle_day.png": False, "charge_off_turtle_line_out.png": False}
        for width in (1152, 1280, 1302, 1600, 2560, 3840):
            for name, lit in shown.items():
                with self.subTest(width=width, name=name):
                    frame = cv2.resize(_embed(name, scene.CHARGE_ROI), (width, width * 9 // 16),
                                       interpolation=cv2.INTER_AREA if width < 1920 else cv2.INTER_CUBIC)
                    self.assertEqual(lit, scene.charge_ring(frame))

    def test_black_is_the_whole_screen(self):
        dark = np.zeros((1080, 1920, 3), np.uint8)
        self.assertTrue(scene.black(dark))
        dark[:] = 12  # a night sea, darker than any seen
        self.assertFalse(scene.black(dark))
        self.assertFalse(scene.black(None))


if __name__ == "__main__":
    unittest.main()
