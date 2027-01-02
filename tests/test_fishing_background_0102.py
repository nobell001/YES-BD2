"""Player 2027-01-02: 「钓鱼总是出现抛不出去杆的情况，一直卡在蓄力条。启动之后不能
切后台只要切后台就会出现这个情况」.

Another window in front: each Space takes the front for a moment and gives it
back.  Given back at once after the key-up, the game (it reads its keys once a
picture, and only while it has the front) never saw the key come up: the cast
charged for good, and the presses that should let it go went the same way.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base
from src.tasks import FishingTask as task_file
from src.tasks.fishing import planner
from src.utils import mouse_guard
from tests.test_fishing_task import Clock, FakeGame, fake_task

GAME, BROWSER = 100, 555
KEYUP = 2
PICTURE = 1 / 30  # s between two of the game's pictures


class Windows:
    """The front, the keys and the clock, with a game that reads its keys once
    a picture while it is in front.  Keys not read by then are lost."""

    def __init__(self, front=BROWSER, refuse=False, plain=True):
        self.t = 50.0
        self.front = front
        self.refuse = refuse  # Windows gives no front to the game
        self.plain = plain  # a plain SetForegroundWindow is enough
        self.plain_asks = 0
        self.fronts = []  # (window, when)
        self.queue = []
        self.held = False  # what the game thinks of Space
        self.downs = self.ups = 0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        end = self.t + seconds
        while True:
            picture = (int(self.t / PICTURE + 1e-6) + 1) * PICTURE
            if picture > end:
                break
            self.t = picture
            if self.front == GAME:
                for down in self.queue:
                    self.held = down
                    self.downs += down
                    self.ups += not down
                self.queue.clear()
        self.t = end

    def set_front(self, window):
        if window == GAME and self.refuse:
            return ""
        if window != self.front:
            self.queue.clear()
            self.front = window
            self.fronts.append((window, self.t))
        return "attach"

    def plain_front(self, window):
        self.plain_asks += 1
        return self.set_front(window) if self.plain else None

    def key(self, _code, _scan, flags, _extra):
        if self.front == GAME:
            self.queue.append(not flags & KEYUP)

    def patches(self):
        clock = SimpleNamespace(monotonic=self.now, sleep=self.sleep, time=self.now)
        return (
            mock.patch.dict(
                "sys.modules",
                {"win32api": SimpleNamespace(MapVirtualKey=lambda *_a: 57, keybd_event=self.key)},
            ),
            mock.patch("win32gui.GetForegroundWindow", side_effect=lambda: self.front),
            mock.patch("win32gui.SetForegroundWindow", side_effect=self.plain_front),
            mock.patch("src.tasks.main_story.borrow.pin_on_top", side_effect=lambda _w: (lambda: None)),
            mock.patch.object(base, "_set_foreground_attached", side_effect=self.set_front),
            mock.patch.object(task_file, "_set_foreground_attached", side_effect=self.set_front),
            mock.patch.object(base, "_input_desktop_open", return_value=True),
            mock.patch.object(base, "_what_is_in_front", return_value=""),
            mock.patch.object(base, "time", clock),
            mock.patch.object(task_file, "time", clock),
            mock.patch.object(task_file, "monotonic", self.now),
        )


class _Fishing(task_file.FishingTask):
    @property
    def executor(self):
        return self._executor


class _Other(base.BaseBD2Task):
    @property
    def executor(self):
        return self._executor


def make(cls, windows):
    task = object.__new__(cls)
    window = SimpleNamespace(hwnd=GAME, top_hwnd=GAME, hwnds=[])
    task._executor = SimpleNamespace(interaction=SimpleNamespace(hwnd_window=window), current_task=None)
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = mock.Mock()
    task.log_warning = mock.Mock()
    task.sleep = windows.sleep
    task._mouse_button_held = lambda: False
    return task


def reset_mouse():
    mouse_guard.set_hooked(False)
    while mouse_guard.borrowing():
        mouse_guard.borrow_stop()
    mouse_guard._last_player_mouse = 0.0
    mouse_guard._tool_busy = 0
    mouse_guard._tool_until = 0.0


class _Case(unittest.TestCase):
    def setUp(self):
        reset_mouse()
        self.addCleanup(reset_mouse)

    def start(self, cls=_Fishing, **kwargs):
        windows = Windows(**kwargs)
        for patch in windows.patches():
            patch.start()
            self.addCleanup(patch.stop)
        return make(cls, windows), windows


class KeyUpReachesTheGameTest(_Case):
    def test_given_back_at_once_the_game_takes_space_as_held(self):
        # The player's case: what the old code did.
        task, windows = self.start()
        task.key_up_taken = 0.0
        task._press_button(0.21)
        self.assertEqual((1, 0, True), (windows.downs, windows.ups, windows.held))

    def test_a_cast_from_behind_a_window_is_let_go(self):
        task, windows = self.start()
        task._press_button(0.21)
        self.assertEqual((1, 1, False), (windows.downs, windows.ups, windows.held))
        self.assertEqual(BROWSER, windows.front)

    def test_every_other_task_key_is_let_go_too(self):
        # W A S D held for a walk, shortcut keys: the same press.
        task, windows = self.start(_Other)
        self.assertTrue(task._send_game_key(0x57, 0.3))
        self.assertFalse(windows.held)
        self.assertEqual(1, windows.ups)
        self.assertTrue(task._send_game_keys([(0x57, 0.1), (0x44, 0.2)]))
        self.assertFalse(windows.held)
        self.assertEqual(BROWSER, windows.front)

    def test_the_game_in_front_waits_for_nothing_more(self):
        task, windows = self.start(front=GAME)
        task._press_button(0.03)
        self.assertEqual([0.03], windows.sleeps)
        self.assertEqual([], windows.fronts)
        self.assertEqual(0.0, task._front_took)

    def test_a_charge_that_stuck_all_the_same_gets_longer_presses(self):
        # A game drawing 4 pictures a second: 0.1 s is not enough for it.
        task, windows = self.start()
        task.next_frame = lambda: None
        task._click_reference = mock.Mock()
        windows.held = True
        gone = iter((False, True))
        task._charge_gone = lambda: next(gone)
        self.assertTrue(task._release_charge())
        self.assertIn(task_file.CHARGE_KEY_UP_TAKEN, windows.sleeps)
        self.assertIn(base.KEY_UP_TAKEN_SECONDS, windows.sleeps)
        self.assertEqual(base.KEY_UP_TAKEN_SECONDS, task.key_up_taken)
        task._click_reference.assert_not_called()


class QuickFrontTest(_Case):
    def test_the_bar_does_not_wait_the_shared_0_4_s(self):
        task, windows = self.start()
        started = windows.t
        task._timed_button()
        self.assertLess(task._key_down_at - started, 0.1)
        self.assertEqual((1, 1, False), (windows.downs, windows.ups, windows.held))
        self.assertGreater(task._front_took, 0.0)
        self.assertAlmostEqual(task._front_took, task._front_cost())

    def test_a_refused_plain_way_goes_on_to_the_stronger_one_and_is_dropped(self):
        task, windows = self.start(plain=False)
        for _press in range(5):
            task._timed_button()
        self.assertEqual((5, 5, False), (windows.downs, windows.ups, windows.held))
        self.assertEqual(task_file.FRONT_PLAIN_REFUSALS, windows.plain_asks)

    def test_the_cost_is_nothing_with_the_game_in_front(self):
        task, windows = self.start()
        self.assertEqual(task_file.FRONT_COST_FIRST, task._front_cost())
        windows.front = GAME
        self.assertEqual(0.0, task._front_cost())

    def test_refused_by_windows_no_key_is_sent(self):
        task, windows = self.start(refuse=True)
        task._click_reference = mock.Mock()
        task._press_button(0.2)
        self.assertEqual(0, windows.downs)
        task._click_reference.assert_called_once()  # the button itself, as before
        self.assertIsNone(task._key_down_at)

    def test_a_hits_delay_is_learned_without_the_front(self):
        decision = planner.Decision("press", kind="blue", why="", speed=400.0, send_x=900.0)
        self.assertAlmostEqual(0.07, planner.measured_delay(decision, 900.0 + 400 * 0.13, 0.06))
        self.assertAlmostEqual(0.13, planner.measured_delay(decision, 900.0 + 400 * 0.13))

    def test_a_bar_press_is_never_sent_twice(self):
        # The player clicked their window during it: a second press = a MISS.
        task, windows = self.start(front=GAME)
        task._game_in_foreground = mock.Mock(side_effect=[True, False, False])
        task._timed_button()
        windows.sleep(0.2)
        self.assertEqual((1, 1), (windows.downs, windows.ups))


class PlayersMouseTest(_Case):
    def setUp(self):
        super().setUp()
        mouse_guard.set_hooked(True)

    def test_the_bar_does_not_wait_for_a_moving_mouse(self):
        task, _windows = self.start()
        with mock.patch.object(mouse_guard, "mouse_quiet", return_value=False):
            task._timed_press = True
            self.assertEqual(0.0, task._wait_player_mouse())
            self.assertFalse(task._player_dragging())

    def test_a_cast_still_waits_for_it(self):
        task, _windows = self.start()
        quiet = iter((False, False, True))
        with mock.patch.object(mouse_guard, "mouse_quiet", side_effect=lambda *_a, **_k: next(quiet)):
            self.assertGreater(task._wait_player_mouse(), 0.0)

    def test_a_drag_is_never_cut(self):
        task, _windows = self.start()
        task._mouse_button_held = lambda: True
        mouse_guard._last_player_mouse = base.time.monotonic()
        with mock.patch.object(mouse_guard, "player_still_for", return_value=0.0):
            self.assertTrue(task._player_dragging())


class BehindGame(FakeGame):
    """Every Space waits for the front first and comes back after it is given back."""

    TOOK = 0.09
    task = None

    def key(self, code, seconds, until=None):
        if code == task_file.SPACE:
            self.tick(self.TOOK)
            self.task._front_took = self.TOOK
            self.task._front_costs = (self.TOOK,)
            self.task._key_down_at = self.clock()
        sent = super().key(code, seconds, until=until)
        if code == task_file.SPACE:
            self.task._key_up_at = self.clock()
            self.tick(base.KEY_UP_TAKEN_SECONDS + 0.02)
        return sent


class FishingFromBehindTest(unittest.TestCase):
    def test_fish_are_landed_with_another_window_in_front(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                clock = Clock()
                game = BehindGame(clock, traditional=traditional, speed=450.0, zones=((), ((1000, 1034),)))
                task = fake_task(game, clock, count=3)
                game.task = task
                task._game_in_foreground = lambda: False
                with mock.patch.object(task_file, "monotonic", clock):
                    self.assertTrue(task.run(), task.info.get("状态"))
                self.assertEqual((3, 3), (task.rounds, task.caught))
                self.assertEqual(0, game.misses)
                self.assertEqual(0, game.frozen_presses)


if __name__ == "__main__":
    unittest.main()
