"""YES-BD2 #214 (2026-12-31): the game keeps its window at the size saved in its
own settings when that is not 16:9, and every normal resize is refused without
an error.  每周跑图 then ran at 1445x885 and found no 吸收."""

import unittest

import win32con

from src.ui.manual_resolution import (
    ManualResolutionError,
    RESIZE_TIMEOUT_SECONDS,
    RESIZE_UI_TIMEOUT_MS,
    UNASKED_TIMEOUT_SECONDS,
    resize_game_window,
    restore_game_window,
)
from tests.test_manual_resolution_ui import _FakeBackend, _FakeDeviceManager

SAVED = (1445, 885)
FRAMED = win32con.WS_OVERLAPPEDWINDOW


def _wide(size):
    return abs(size[0] / size[1] - 16 / 9) < 0.02


class _KeepsItsSize(_FakeBackend):
    """The game as measured on the 2K PC, 2026-12-31."""

    def __init__(self, *, never=False, **kwargs):
        kwargs.setdefault("style", FRAMED)
        kwargs.setdefault("rect", (237, 109, 237 + SAVED[0] + 16, 109 + SAVED[1] + 39))
        super().__init__(**kwargs)
        self.never = never
        self.placed_framed = bool(self.style & win32con.WS_CAPTION)
        self.unasked = 0

    def set_window_pos(self, _hwnd, rect, *, frame_changed, ask_game=True):
        self.calls.append(("position", rect, frame_changed, ask_game))
        framed = bool(self.style & win32con.WS_CAPTION)
        extra = (16, 39) if framed else (0, 0)
        want = (rect[2] - rect[0] - extra[0], rect[3] - rect[1] - extra[1])
        if ask_game:
            taken = want == self.client_size or (_wide(self.client_size) and _wide(want))
            if not taken and _wide(self.client_size):
                want, taken = SAVED, True
        else:
            self.unasked += 1
            taken = self.placed_framed and not framed and not self.never
        size = want if taken else self.client_size
        self.placed_framed = framed
        self.rect = (rect[0], rect[1], rect[0] + size[0] + extra[0], rect[1] + size[1] + extra[1])
        self.client_size = size


def _clock():
    now = {"t": 0.0}

    def sleep(seconds):
        now["t"] += seconds

    return now, (lambda: now["t"]), sleep


class WindowSizeRefusedTest(unittest.TestCase):
    def _resize(self, backend, target=(1920, 1080)):
        now, monotonic, sleep = _clock()
        result = resize_game_window(
            _FakeDeviceManager(), target, backend=backend, monotonic=monotonic, sleep=sleep,
        )
        return result, now["t"]

    def test_player_case_reaches_1080p_on_a_1080p_screen(self):
        backend = _KeepsItsSize(
            monitor_area=(0, 0, 1920, 1040), monitor_bounds=(0, 0, 1920, 1080),
        )
        result, took = self._resize(backend)
        self.assertEqual((1920, 1080), backend.client_size)
        self.assertEqual((0, 0, 1920, 1080), backend.rect)
        self.assertTrue(result.changed)
        self.assertTrue(result.borderless)
        self.assertLess(took, RESIZE_UI_TIMEOUT_MS / 1000)

        # The run's end gives the player's own window back, frame and all.
        self.assertEqual("", restore_game_window(_FakeDeviceManager(), result, backend=backend))
        self.assertEqual(SAVED, backend.client_size)
        self.assertTrue(backend.style & win32con.WS_CAPTION)
        self.assertEqual(result.original_rect, backend.rect)

    def test_a_screen_with_room_keeps_the_title_bar(self):
        backend = _KeepsItsSize(monitor_area=(0, 0, 2560, 1400), monitor_bounds=(0, 0, 2560, 1440))
        result, _took = self._resize(backend)
        self.assertEqual((1920, 1080), backend.client_size)
        self.assertTrue(backend.style & win32con.WS_CAPTION)
        self.assertFalse(result.borderless)

    def test_a_window_already_without_a_frame_gets_one_first(self):
        backend = _KeepsItsSize(
            style=win32con.WS_POPUP, rect=(0, 0, *SAVED),
            monitor_area=(0, 0, 1920, 1040), monitor_bounds=(0, 0, 1920, 1080),
        )
        self._resize(backend)
        self.assertEqual((1920, 1080), backend.client_size)

    def test_a_game_that_takes_the_size_is_asked_as_before(self):
        backend = _KeepsItsSize(rect=(100, 100, 1396, 859), monitor_area=(0, 0, 2560, 1440))
        self.assertEqual((1280, 720), backend.client_size)
        self._resize(backend)
        self.assertEqual(0, backend.unasked)

    def test_still_refused_puts_the_window_back_and_says_so(self):
        backend = _KeepsItsSize(
            never=True, monitor_area=(0, 0, 1920, 1040), monitor_bounds=(0, 0, 1920, 1080),
        )
        rect, style = backend.rect, backend.style
        # The game's 4 : 3 option: only its own setting helps.
        with self.assertRaisesRegex(ManualResolutionError, "1445 × 885.*「16 : 9」"):
            self._resize(backend)
        self.assertEqual(1, backend.unasked)
        self.assertEqual((rect, style), (backend.rect, backend.style))

    def test_the_card_waits_longer_than_both_ways_together(self):
        longest = RESIZE_TIMEOUT_SECONDS + 3 * (UNASKED_TIMEOUT_SECONDS + 0.2)
        self.assertGreater(RESIZE_UI_TIMEOUT_MS / 1000, longest)


if __name__ == "__main__":
    unittest.main()
