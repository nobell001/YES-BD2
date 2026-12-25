"""YES-BD2 #184: the full fishing bag was never sold on a small window.

At 1302x732 OCR read the bag's buttons as 「键锁定 键出售」 (the thin 「一」 lost,
5 of 5 looks); only the whole 「一键出售」 was looked for."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import FishingTask as task_file
from src.tasks.fishing import scene
from src.utils import game_language
from tests.test_fishing_task import Clock, FakeGame, fake_task
from tests.test_page_lookalikes import navigator_with_real_ocr

BUTTONS = Path(__file__).parent / "fixtures" / "fishing" / "small_window" / "bag_buttons_1302.png"


def read_as(change):
    """``change(text)`` → what OCR makes of a line (None: not read)."""
    lines = FakeGame.lines

    def misread(game):
        out = []
        for x, y, text in lines(game):
            text = change(text)
            if text is not None:
                out.append((x, y, text))
        return out

    return mock.patch.object(FakeGame, "lines", misread)


def no_first_stroke(text):
    return text[1:] if text.startswith("一") else text


def no_buttons(text):
    return None if text.startswith("一") else text


class SellWordTest(unittest.TestCase):
    def run_game(self, change, traditional=False):
        """Four casts with the bag full after the second."""
        clock = Clock()
        game = FakeGame(clock, traditional=traditional, bag_full_after=2)
        task = fake_task(game, clock, count=4, home=False)
        with read_as(change), mock.patch.object(task_file, "monotonic", clock):
            return game, task, task.run()

    def test_the_players_reading(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                game, task, ok = self.run_game(no_first_stroke, traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(5, game.sold)
                self.assertEqual((0, 4), (task.recoveries, game.landed))

    def test_a_row_not_read_at_all_is_pressed_at_its_place(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                game, task, ok = self.run_game(no_buttons, traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(5, game.sold)
                self.assertEqual((0, 4), (task.recoveries, game.landed))

    def test_the_lock_button_is_never_taken(self):
        for name in ("一键锁定", "键锁定", "键锁定出"):
            box = mock.Mock()
            box.name = name
            self.assertIsNone(task_file.FishingTask._find([box], scene.SELL_ALL_WORDS), name)

    def test_every_fishing_word_with_a_leading_stroke_has_its_short_reading(self):
        """The class: OCR drops a leading 「一」, so no list may need it."""
        groups = {}
        for key, value in vars(scene).items():
            if isinstance(value, dict):
                groups.update({f"{key}[{k}]": v for k, v in value.items() if isinstance(v, tuple)})
            elif isinstance(value, tuple):
                groups[key] = value
        seen = 0
        for key, words in groups.items():
            for word in words:
                if isinstance(word, str) and word.startswith("一"):
                    seen += 1
                    with self.subTest(list=key, word=word):
                        self.assertIn(word[1:], words)
        self.assertGreaterEqual(seen, 2)


class RealPictureTest(unittest.TestCase):
    """The bag's bottom right corner at 1302x732 (4K clone, 简中, 2026-12-25)."""

    def test_the_real_button_is_found(self):
        game_language.reset()
        self.addCleanup(game_language.reset)
        read = navigator_with_real_ocr().task.ocr
        frame = np.full((732, 1302, 3), 255, np.uint8)
        frame[640:732, 872:1302] = cv2.imread(str(BUTTONS))

        class Task(task_file.FishingTask):
            config = {}
            info_set = log_info = log_warning = lambda *_a, **_k: None

            def ocr(self, *_a, frame=None, threshold=0.2, **_k):
                return [SimpleNamespace(**vars(box)) for box in read(frame=frame, threshold=threshold)]

            def next_frame(self):
                return frame

        task = object.__new__(Task)
        button = task._sell_button()
        self.assertIsNotNone(button, task._words(frame, scene.SELL_ROW_ROI, "x"))
        x, y = scene.SELL_ALL_POINT  # inside the box read: the backup point is right too
        self.assertTrue(button.x <= x <= button.x + button.width, (button.x, button.width))
        self.assertTrue(button.y <= y <= button.y + button.height, (button.y, button.height))


if __name__ == "__main__":
    unittest.main()
