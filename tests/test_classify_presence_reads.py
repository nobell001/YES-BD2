"""Leo 2026-12-12 「1234可以改」 (優化 1): the screen classifier no longer
reads an empty box three more times.

Every read in ``Navigator._classify_frame`` only asks whether a page's words
are there, and on most pages most of those boxes are empty.  Each empty one
was read again bordered, then enlarged 2× and 3× (ocr_reread): about half of
every classify (cloud CPU: field frame 0.57 s → 0.21 s, other pages 1.2-2.2 s
→ 0.5-0.95 s).  The loading-screen title keeps its re-read: its text is used
(arrival skips the map page when it names the target).  On 311 saved frames
(繁中 and 简中) every page and loading title came out the same.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision
from src.utils import ocr_reread

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class _ReadTask:
    """A task whose ocr notes what each read was asked (``reread``) and runs
    the real engine when given one."""

    def __init__(self, engine=None):
        self.engine = engine
        self.config = {}
        self.vision_threshold_key = "跑图跑商识图阈值"
        self.asked: list[tuple[str, bool]] = []
        self.rereads = 0

    def info_set(self, *_a):
        pass

    def log_info(self, *_a, **_k):
        pass

    def sleep(self, *_a):
        pass

    def _raw(self, frame, threshold):
        boxes = []
        for points, (text, score) in (self.engine.ocr(frame)[0] or []) if self.engine else []:
            if score < threshold:
                continue
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            boxes.append(
                SimpleNamespace(
                    name=text, x=min(xs), y=min(ys), width=max(xs) - min(xs),
                    height=max(ys) - min(ys), confidence=score,
                )
            )
        return boxes

    def ocr(self, *, frame, threshold=0.2, reread=True, name="", **_kwargs):
        """BaseBD2Task.ocr's re-read rule, on the real engine."""
        self.asked.append((name, reread))
        boxes = self._raw(frame, threshold)
        if not reread or ocr_reread.trusted(boxes) or not ocr_reread.qualifies(frame):
            return boxes
        height, width = frame.shape[:2]
        for attempt in ocr_reread.reread_images(frame):
            self.rereads += 1
            found = ocr_reread.trusted(self._raw(attempt.image, threshold))
            if found and ocr_reread.keeps_first_read(boxes, found):
                return ocr_reread.map_back(found, attempt, width, height)
        return boxes


def _navigator(task):
    navigator = Navigator(task, Vision(task))
    navigator._status = lambda *_a: None
    return navigator


class PresenceReadsTest(unittest.TestCase):
    def test_classify_asks_no_reread_but_for_the_loading_title(self):
        task = _ReadTask()
        frame = cv2.imread(str(FIXTURES / "map_trade/cooking_list_tw_2k_20261110.jpg"))
        _navigator(task)._classify_frame(frame)
        asked = dict(task.asked)
        self.assertGreater(len(asked), 5)
        self.assertTrue(asked.pop("界面分类加载"))
        self.assertFalse(any(asked.values()), asked)

    def test_other_reads_keep_their_reread(self):
        task = _ReadTask()
        navigator = _navigator(task)
        frame = cv2.imread(str(FIXTURES / "map_trade/cooking_list_tw_2k_20261110.jpg"))
        navigator._classify_frame(frame)
        task.asked.clear()
        navigator.vision.ocr_text(frame, "别处", relative_roi=(0.1, 0.1, 0.3, 0.2))
        self.assertEqual([("别处", True)], task.asked)

    def test_the_scope_ends_when_classify_throws(self):
        task = _ReadTask()
        navigator = _navigator(task)
        navigator._classify_read = lambda _frame: (_ for _ in ()).throw(RuntimeError("x"))
        with self.assertRaises(RuntimeError):
            navigator._classify_frame(cv2.imread(str(FIXTURES / "map_trade/field_circle_snow_leo_tw.jpg")))
        self.assertEqual(0, navigator.vision._presence_depth)

    def test_a_stand_in_vision_without_the_scope_still_classifies(self):
        navigator = _navigator(_ReadTask())
        navigator.vision = SimpleNamespace(
            capture=lambda: None,
            match=lambda *_a: SimpleNamespace(score=0.0),
            threshold_for=lambda *_a: 1.0,
        )
        navigator._home_confirmation_signals = lambda _f: (True, 0, 0.0, "")
        self.assertEqual(ScreenState.HOME, navigator._classify_frame(object()))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealFramesSamePageTest(unittest.TestCase):
    """繁中 and 简中 frames: the same page as with every re-read, no re-reads."""

    FRAMES = {
        # 繁中
        "map_trade/field_circle_snow_leo_tw.jpg": ScreenState.SANDBOX,
        "map_trade/merchant_prompt_tw_ch1_2k_clone_as_1080.jpg": ScreenState.SANDBOX,
        "map_trade/map_pages/port_city_inn_menu_leo_2k_as_1080.jpg": ScreenState.SANDBOX_MAP,
        "map_trade/trade_shop/price_list_owned_only_leo_2k_as_1080.jpg": ScreenState.SHOP,
        "steal/hud_covered_1208/tw_2k_c5_silk_shop_field.jpg": ScreenState.SANDBOX,
        # 简中
        "map_trade/field_circle_hand_cn_4k_clone_1080.jpg": ScreenState.SANDBOX,
        "map_trade/map_pages/ruins_front_teleport_page_cn_4k_clone_1080.jpg": ScreenState.AREA_MAP,
        "steal/hud_covered_1208/cn_4k_c5_love_field.jpg": ScreenState.SANDBOX,
        "square/square_roz_beside_cn_4k_clone_as_1080.jpg": ScreenState.SANDBOX,
        # Loading screens and the card menu (no game text that differs)
        "map_trade/loading_live/teleport_loading_circle_large_p95_33_p99_75.jpg": ScreenState.LOADING,
        "quick_switch/life_gameplay_selected_fhd.png": ScreenState.CARD_MENU,
    }

    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def test_every_page_is_still_told(self):
        for name, want in self.FRAMES.items():
            with self.subTest(name):
                frame = cv2.imread(str(FIXTURES / name))
                self.assertIsNotNone(frame, name)
                task = _ReadTask(self.engine)
                self.assertEqual(want, _navigator(task)._classify_frame(frame))

    def test_a_field_frame_reads_nothing_twice(self):
        task = _ReadTask(self.engine)
        frame = cv2.imread(str(FIXTURES / "map_trade/field_circle_snow_leo_tw.jpg"))
        self.assertEqual(ScreenState.SANDBOX, _navigator(task)._classify_frame(frame))
        self.assertEqual(0, task.rereads)


if __name__ == "__main__":
    unittest.main()
