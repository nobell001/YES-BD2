"""YES-BD2 #188: on the 码头, but its white title lies on snow and white sails.

The player's 1302x732 pictures: OCR reads nothing where 「码头」 stands, both
buttons bottom right read fine.  8 trips on 2026-12-25 ended as 「按了鱼笼旁的
前往图示，没到码头」 after 40 s of waiting on the 码头 itself."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import FishingTask as task_file
from src.tasks import recovery
from src.tasks.fishing import scene
from src.utils import game_language, game_text
from tests.test_english_client_pages import ENGLISH_HOME
from tests.test_fishing_task import Clock, FakeGame, fake_task
from tests.test_page_lookalikes import navigator_with_real_ocr

FIXTURES = Path(__file__).parent / "fixtures"
SNOW = FIXTURES / "fishing" / "small_window" / "dock_snow_1302_issue188.jpg"
NIGHT_TW = FIXTURES / "home_repeat" / "fishing_dock_tw_2k.jpg"
ENGLISH = FIXTURES / "english_client" / "fish_dock.jpg"


def title_unread(also=()):
    """The 码头 as the player's OCR gave it: no title there."""
    lines = FakeGame.lines

    def misread(game):
        out = lines(game)
        if game.state == "dock":
            x, y, w, h = scene.TITLE_ROI
            out = [
                line for line in out
                if not (x <= line[0] <= x + w and y <= line[1] <= y + h) and line[2] not in also
            ]
        return out

    return mock.patch.object(FakeGame, "lines", misread)


class DockWithoutTitleTest(unittest.TestCase):
    def test_a_run_from_the_dock_and_back_home(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                clock = Clock()
                game = FakeGame(clock, traditional=traditional, start="dock")
                task = fake_task(game, clock, count=2)
                with title_unread(), mock.patch.object(task_file, "monotonic", clock):
                    self.assertTrue(task.run(), task.info.get("状态"))
                self.assertEqual((2, "home"), (game.landed, game.state))

    def test_the_way_home_from_the_boat_does_not_wait(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                clock = Clock()
                game = FakeGame(clock, traditional=traditional)
                task = fake_task(game, clock)
                with title_unread(), mock.patch.object(task_file, "monotonic", clock):
                    before = clock()
                    self.assertTrue(task.leave_to_home())
                    self.assertLess(clock() - before, 20.0)
                self.assertEqual("home", game.state)

    def test_one_button_alone_is_not_the_dock(self):
        for word in ("多人游戏", "开始钓鱼"):
            with self.subTest(missing=word):
                clock = Clock()
                game = FakeGame(clock, traditional=False, start="dock")
                task = fake_task(game, clock)
                with title_unread(also=(word,)):
                    self.assertFalse(task._at_dock())


class RealPictureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navigator = navigator_with_real_ocr()

    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)

    def task(self, frame):
        read = self.navigator.task.ocr

        class Task(task_file.FishingTask):
            config = {}
            info_set = log_info = log_warning = lambda *_a, **_k: None

            def ocr(self, *_a, frame=None, threshold=0.2, **_k):
                boxes = [SimpleNamespace(**vars(box)) for box in read(frame=frame, threshold=threshold)]
                game_text.fix_boxes(boxes)
                return boxes

            def next_frame(self):
                return frame

        return object.__new__(Task)

    def test_the_players_snowy_dock(self):
        frame = cv2.imread(str(SNOW))
        self.assertEqual((732, 1302), frame.shape[:2])
        task = self.task(frame)
        self.assertFalse(task._has(task._title(frame), scene.DOCK_TITLE))  # why it failed
        self.assertTrue(task._at_dock())
        self.assertEqual("dock", recovery.fishing_screen(self.navigator.vision, frame))

    def test_the_buttons_are_read_on_every_client(self):
        for path, home in ((SNOW, "我的小屋"), (NIGHT_TW, "我的小屋 每日結算 親密度"), (ENGLISH, ENGLISH_HOME)):
            with self.subTest(picture=path.name):
                game_language.reset()
                game_language.note_text(home)
                task = self.task(cv2.imread(str(path)))
                self.assertTrue(task._at_dock(title="-"), task._words(task.next_frame(), scene.DOCK_BUTTONS_ROI, "x"))


if __name__ == "__main__":
    unittest.main()
