"""A 16:10 screen in the game's own 全屏 (player photo 2026-12-24).

「一点自动跑，游戏界面就会变成窗口模式，画面会缩小，然后点半天点不到返回主页」: the
photo shows 主页 with a black bar of 5.1% of the picture's height under it
(16:10 gives 5.6% of 900 = 50; measured 901 to 951), and the log pressing
back, H and back again on it.
"""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from src.compat import letterbox_capture
from src.utils import game_size
from src.utils.game_text import to_tool_text
from src.utils.letterbox import BarCutter
from tests.test_page_lookalikes import FIXTURES, ONNXPaddleOcr, navigator_with_real_ocr


def barred(picture, width, height):
    """``picture`` as the game shows it in a window of another shape."""
    scale = min(width / 1920, height / 1080)
    w, h = round(1920 * scale), round(1080 * scale)
    frame = np.zeros((height, width, 3), np.uint8)
    x, y = (width - w) // 2, (height - h) // 2
    frame[y:y + h, x:x + w] = cv2.resize(picture, (w, h), interpolation=cv2.INTER_AREA)
    return frame


def page(name):
    return cv2.imread(str(FIXTURES / name))


class Capture:
    """ok-script's window capture with canned frames."""

    def __init__(self, *frames):
        self.exit_event = threading.Event()
        self._size = (0, 0)
        self._hwnd_window = SimpleNamespace(get_abs_cords=lambda x, y: (100 + x, 200 + y))
        self.frames = list(frames)

    def do_get_frame(self):
        return self.frames.pop(0)

    @property
    def width(self):
        return self._size[0]

    @property
    def height(self):
        return self._size[1]


letterbox_capture.install(Capture)
HOME = "home_recent/pvp_cn_1920.jpg"


class BarCutterTest(unittest.TestCase):
    def test_a_16_by_10_screen_is_the_16_by_9_picture(self):
        for (width, height), rect in {
            (2560, 1600): (0, 80, 2560, 1440),
            (1920, 1200): (0, 60, 1920, 1080),
            (2880, 1800): (0, 90, 2880, 1620),
            (3440, 1440): (440, 0, 2560, 1440),
        }.items():
            with self.subTest(size=(width, height)):
                self.assertEqual(rect, BarCutter().rect(barred(page(HOME), width, height)))

    def test_a_16_by_9_window_is_never_cut(self):
        dark_edges = page(HOME).copy()
        dark_edges[:60] = dark_edges[-60:] = 0
        for frame in (page(HOME), dark_edges, np.zeros((1080, 1920, 3), np.uint8)):
            self.assertIsNone(BarCutter().rect(frame))

    def test_a_game_that_fills_the_window_is_not_cut(self):
        cutter = BarCutter()
        self.assertIsNone(cutter.rect(np.full((1600, 2560, 3), 90, np.uint8)))

    def test_a_dark_frame_is_cut_like_the_page_before_it(self):
        cutter = BarCutter()
        rect = cutter.rect(barred(page(HOME), 2560, 1600))
        self.assertEqual(rect, cutter.rect(np.zeros((1600, 2560, 3), np.uint8)))
        self.assertEqual(rect, BarCutter().rect(np.zeros((1600, 2560, 3), np.uint8)))

    def test_a_dark_scene_edge_does_not_move_the_picture(self):
        scene = page(HOME).copy()
        scene[:26] = 0  # black scenery right at the picture's top
        cutter = BarCutter()
        cutter.rect(barred(scene, 2560, 1600))
        self.assertEqual((0, 80, 2560, 1440), cutter.rect(barred(page(HOME), 2560, 1600)))
        self.assertEqual((0, 80, 2560, 1440), cutter.rect(barred(scene, 2560, 1600)))

    def test_the_players_window_with_wider_bars_is_measured(self):
        x, y, width, height = BarCutter().rect(page("letterbox/home_2538x1544_bars_player.jpg"))
        self.assertEqual((0, 2538), (x, width))
        self.assertAlmostEqual(76, y, delta=3)
        self.assertAlmostEqual(1398, height, delta=6)

    def test_another_window_size_is_measured_anew(self):
        cutter = BarCutter()
        cutter.rect(barred(page(HOME), 2560, 1600))
        self.assertIsNone(cutter.rect(page(HOME)))
        self.assertEqual((0, 60, 1920, 1080), cutter.rect(barred(page(HOME), 1920, 1200)))


class CaptureTest(unittest.TestCase):
    def test_frame_size_and_points_are_the_pictures(self):
        capture = Capture(barred(page(HOME), 2560, 1600))
        frame = capture.get_frame()
        self.assertEqual((1440, 2560), frame.shape[:2])
        self.assertEqual((2560, 1440), (capture.width, capture.height))
        self.assertEqual((110, 200 + 80 + 20), capture.get_abs_cords(10, 20))
        self.assertEqual((10, 100), letterbox_capture.to_client(capture, 10, 20))

    def test_a_16_by_9_window_is_as_before(self):
        picture = page(HOME)
        capture = Capture(np.dstack([picture, picture[:, :, 0]]))
        self.assertTrue(np.array_equal(picture, capture.get_frame()))
        self.assertEqual((110, 220), capture.get_abs_cords(10, 20))

    def test_the_bars_go_with_the_window(self):
        capture = Capture(barred(page(HOME), 2560, 1600), page(HOME))
        capture.get_frame()
        capture.get_frame()
        self.assertEqual((110, 220), capture.get_abs_cords(10, 20))

    def test_the_run_leaves_a_16_by_10_fullscreen_game_alone(self):
        capture = Capture(barred(page(HOME), 2560, 1600))
        capture.get_frame()
        capture.connected = lambda: True
        said, resized = [], []
        task = SimpleNamespace(
            executor=SimpleNamespace(device_manager=SimpleNamespace(capture_method=capture)),
            info_set=lambda *a: said.append(a),
            log_info=lambda *a, **k: said.append(a),
            log_warning=lambda *a, **k: said.append(a),
        )
        still_bad = game_size.fix_or_warn(
            task,
            resize=lambda _executor: resized.append(1) or "",
            off_screen=lambda _executor: False,
        )
        self.assertEqual((False, [], []), (still_bad, resized, said))

    def test_ok_scripts_own_start_check_passes(self):
        """It resized the window before the tool's own look (non-16:9)."""
        capture = Capture(barred(page(HOME), 2560, 1600))
        capture.get_frame()
        self.assertLessEqual(abs(capture.width / capture.height - 16 / 9), 0.01 * 16 / 9)


class InteractionTest(unittest.TestCase):
    def setUp(self):
        from src.interaction import BD2Interaction as module

        self.module = module
        self.capture = Capture(barred(page(HOME), 2560, 1600))
        self.capture.get_frame()
        self.interaction = object.__new__(module.BD2Interaction)
        self.interaction._input_lock = threading.RLock()
        self.interaction._operating = True
        self.interaction._activate_required = False
        self.interaction.capture = self.capture
        self.posted = []
        self.interaction.post = lambda _message, _w=0, lparam=0, hwnd=None: (
            self.posted.append(lparam)
        )

    def test_click_and_drag_are_posted_inside_the_bars(self):
        cursor = []
        with (
            patch.object(self.module, "SetCursorPos", cursor.append),
            patch.object(self.module, "GetCursorPos", lambda: (0, 0)),
            patch.object(self.module.win32api, "MAKELONG", lambda x, y: (x, y), create=True),
            patch.object(self.module.time, "sleep", lambda _s: None),
        ):
            self.interaction.click(30, 40)
            self.assertEqual({(30, 120)}, set(self.posted))
            self.assertEqual([(130, 320)], cursor)
            self.posted.clear()
            self.interaction.click()
            self.assertEqual({(1280, 800)}, set(self.posted))
            self.posted.clear()
            self.interaction.post_swipe(10, 20, 50, 60, duration=0.0, steps=2)
            self.assertEqual((10, 100), self.posted[0])
            self.assertEqual((50, 140), self.posted[-1])


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class HomeRecognisedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav = navigator_with_real_ocr()

    def home(self, frame, traditional=False):
        task, plain = self.nav.task, self.nav.task.ocr

        def ocr(**kwargs):
            boxes = plain(**kwargs)
            return [
                SimpleNamespace(**{**vars(box), "name": to_tool_text(box.name, traditional)})
                for box in boxes
            ]

        with patch.object(task, "ocr", ocr):
            return self.nav._home_confirmation_signals(frame)[0]

    def test_home_on_screens_that_are_not_16_by_9(self):
        frames = {
            f"{name} {size}": barred(page(name), *size)
            for name in (HOME, "home_recent/story_tw_2560.jpg")
            for size in ((2560, 1600), (1920, 1200), (2880, 1800), (3440, 1440))
        }
        frames["player 2538x1544"] = page("letterbox/home_2538x1544_bars_player.jpg")
        for label, frame in frames.items():
            with self.subTest(label):
                tw = "_tw_" in label
                self.assertFalse(self.home(frame, tw))  # what the player's run saw
                self.assertTrue(self.home(Capture(frame).get_frame(), tw))


if __name__ == "__main__":
    unittest.main()
