"""The 立即前往 dialog left up after a ≡ trip is pressed again, not waited out.

Player v0.5.39 2026-12-13 23:52 (1920x1080 windowed, no clone): 每周偷窃
第6章 「没走到仓库管理石怪旁（前往商店后没认出地图画面）」, then
「跑商：区域地图上未识别到商人图标」 (the steal's own fallback, not 跑商).
His 问题摘要: ≡商店 at 23:52:11, the field wait ran out a minute later
(OCR 界面分类加载圈 ×5 = frames that were no field), then 11 s before the
end the minimap's ≡ menu was still open with 商店 listed, and the last
frame shows him still beside 魔塔见习魔法师.  The ≡ menu stays open only
under the 立即前往 dialog; with the menu alone the field reads at once
(classify SANDBOX on the open menu, 2K 2026-11-24 frame 123).  So the
dialog stayed up after the 确认 press (or came after the 4 s look): it dims
the field, every key cap misses, and nothing pressed 确认 again.

Real frames (real OCR): the dialog in 繁中 (2K 桌面分身 2026-12-08, 第5章,
diag/steal-ch5-love-1208 L1a) and 简中 (4K 桌面分身 2026-12-07, 梦幻广场,
diag/square-merchant-1207-results probe run1 003, 1280x720 → 1080) reads
as the dialog and not as the field; the player's last frame (from his
summary picture, 1360x765 → 1080) reads as the field and not as the dialog.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - CI without OCR
    ONNXPaddleOcr = None

from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    MERCHANT_NAV_CANCEL_OCR_ROI,
    MERCHANT_NAV_CONFIRM_OCR_ROI,
    TRAVEL_CONFIRM_PRESSES,
)
from src.tasks.map_trade.vision import Vision

FRAMES = Path(__file__).resolve().parent / "fixtures" / "steal" / "travel_dialog_1213"
DIALOGS = {
    "繁中": "tw_2k_c5_travel_dialog_1080.jpg",
    "简中": "cn_4k_square_travel_dialog_as_1080.jpg",
}
PLAYER_FIELD = "player_c6_mage_field_cn_1080.jpg"
TITLES = {"繁中": "立即前往 確定要立即前往所選目的地嗎？", "简中": "立即前往 是否立即前往所选目的地？"}


def _frame(name):
    frame = cv2.imdecode(np.fromfile(str(FRAMES / name), np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None, name
    return frame


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RealFramesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def _navigator(self):
        engine = self.engine

        def ocr(*, frame, threshold=0.2, **_kwargs):
            boxes = []
            for points, (text, score) in engine.ocr(frame)[0] or []:
                if score < threshold:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    SimpleNamespace(
                        name=text, x=min(xs), y=min(ys),
                        width=max(xs) - min(xs), height=max(ys) - min(ys), confidence=score,
                    )
                )
            return boxes

        task = SimpleNamespace(
            config={},
            vision_threshold_key="跑图跑商识图阈值",
            info_set=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
            sleep=lambda *_a: None,
            ocr=ocr,
        )
        navigator = Navigator(task, Vision(task))
        navigator._status = lambda *_a: None
        return navigator

    def test_the_dialog_reads_and_hides_the_field_both_clients(self):
        navigator = self._navigator()
        for client, name in DIALOGS.items():
            with self.subTest(client):
                frame = _frame(name)
                self.assertTrue(navigator._travel_dialog_shown(frame))
                # Why the wait after the trip ran out: no field cue shows.
                self.assertFalse(navigator.sandbox_cues_shown(frame))

    def test_cancel_reads_in_its_box_and_not_in_the_confirm_box(self):
        navigator = self._navigator()
        for client, name in DIALOGS.items():
            with self.subTest(client):
                frame = _frame(name)

                def names(roi):
                    return [box.name for box in navigator.vision.ocr_boxes(frame, "前往按钮", roi)]

                self.assertIn("取消", names(MERCHANT_NAV_CANCEL_OCR_ROI))
                self.assertNotIn("取消", names(MERCHANT_NAV_CONFIRM_OCR_ROI))

    def test_the_players_field_is_no_dialog(self):
        navigator = self._navigator()
        frame = _frame(PLAYER_FIELD)
        self.assertFalse(navigator._travel_dialog_shown(frame))
        self.assertTrue(navigator.sandbox_cues_shown(frame))


class _Dialog:
    """The 立即前往 dialog: up until ``closes_on`` 确认 presses (None: never)."""

    def __init__(self, client="简中", closes_on=1, up=True):
        self.title = TITLES[client]
        self.closes_on = closes_on
        self.up = up
        self.presses = []
        self.clock = 0.0

    def ocr_text(self, _frame, name, roi=None, **_kwargs):
        if name == "前往确认" and self.up:
            return self.title
        return ""

    def click_ocr(self, patterns, roi, after_sleep=0.0, name=""):
        self.presses.append(patterns[0])
        if not self.up:
            return False
        if patterns[0] == "确认":
            if self.closes_on is not None and self.presses.count("确认") >= self.closes_on:
                self.up = False
        elif patterns[0] == "^取消$":
            # 取消 is left of 确认: only a box that holds it finds it
            # (2K 桌面分身 2026-12-15, #810 T4: the 确认 box pressed nothing).
            if roi != MERCHANT_NAV_CANCEL_OCR_ROI:
                return False
            self.up = False
        return True

    def sleep(self, seconds=0.0, *_a):
        self.clock += max(float(seconds or 0.0), 0.05)

    def now(self):
        self.clock += 0.01
        return self.clock


def _navigator(dialog):
    vision = SimpleNamespace(
        capture=lambda: np.zeros((1080, 1920, 3), np.uint8),
        ocr_text=dialog.ocr_text,
        click_ocr=dialog.click_ocr,
        simplify=lambda text: text,
    )
    task = SimpleNamespace(
        config={},
        sleep=dialog.sleep,
        log_info=mock.Mock(),
        log_warning=mock.Mock(),
        info_set=lambda *_a: None,
    )
    navigator = Navigator(task, vision)
    navigator._status = lambda *_a: None
    navigator._merchant_prompt_box = lambda _frame: None
    return navigator


class ConfirmTravelTest(unittest.TestCase):
    def _run(self, dialog, call):
        with mock.patch("src.tasks.map_trade.navigator_trade.monotonic", side_effect=dialog.now), mock.patch(
            "src.tasks.map_trade.navigator_trade.is_loading_dark", return_value=False
        ):
            return call()

    def test_a_lost_confirm_press_is_pressed_again_both_clients(self):
        for client in TITLES:
            with self.subTest(client):
                dialog = _Dialog(client, closes_on=2)
                navigator = _navigator(dialog)
                self.assertEqual("moving", self._run(dialog, navigator._confirm_travel))
                self.assertEqual(["确认", "确认"], dialog.presses)
                self.assertFalse(dialog.up)

    def test_a_dialog_that_stays_is_cancelled_and_named(self):
        dialog = _Dialog(closes_on=None)
        navigator = _navigator(dialog)
        self.assertEqual("stuck", self._run(dialog, navigator._confirm_travel))
        self.assertEqual(TRAVEL_CONFIRM_PRESSES, dialog.presses.count("确认"))
        self.assertEqual("^取消$", dialog.presses[-1])
        self.assertFalse(dialog.up)
        self.assertIn("确认窗还在", navigator._travel_stuck_why)

    def test_one_press_that_takes_is_pressed_once(self):
        dialog = _Dialog(closes_on=1)
        navigator = _navigator(dialog)
        self.assertEqual("moving", self._run(dialog, navigator._confirm_travel))
        self.assertEqual(["确认"], dialog.presses)

    def test_left_up_dialog_after_the_trip_gets_confirm(self):
        dialog = _Dialog(closes_on=1)
        navigator = _navigator(dialog)
        self.assertTrue(navigator.press_travel_dialog_left_up())
        self.assertEqual(["确认"], dialog.presses)
        # Nothing up: nothing pressed.
        self.assertFalse(navigator.press_travel_dialog_left_up())
        self.assertEqual(["确认"], dialog.presses)


class NavMenuTripTest(unittest.TestCase):
    """_travel_via_nav_menu (偷窃 ≡商店, 跑图 ≡狩猎场/艾琳): the dialog that came
    after the 4 s look is pressed when the field wait runs out."""

    def _navigator(self, dialog, field_after_confirm=True):
        navigator = _navigator(dialog)
        navigator._in_hunting_ground = lambda: False
        navigator._open_minimap_nav_menu = lambda: True
        navigator._nav_menu_choice = lambda entries: (entries[0], (340, 175), (1080, 1920, 3))
        navigator._nav_menu_listed = lambda _texts: True
        navigator._area_map_title_in = lambda _frame: False
        navigator._nav_entry_taken = lambda _entry: True
        navigator.vision.click_client = lambda *_a, **_k: None
        navigator._confirm_travel = lambda: "moving"  # the dialog came after its look
        navigator._loading_timeout = lambda: 45.0
        navigator._wait_auto_move_finished = lambda _timeout: "done"
        self.waits = []

        def wait(**_kwargs):
            self.waits.append(dialog.up)
            ok = not dialog.up and field_after_confirm
            return NavigationResult(ok, ScreenState.SANDBOX if ok else ScreenState.UNKNOWN)

        navigator._wait_for_field_hud = wait
        return navigator

    def test_dialog_over_the_field_is_confirmed_and_the_trip_goes_on(self):
        for client in TITLES:
            with self.subTest(client):
                dialog = _Dialog(client, closes_on=1)
                navigator = self._navigator(dialog)
                self.assertEqual("商店", navigator._travel_via_nav_menu("商店"))
                self.assertEqual(["确认"], dialog.presses)
                self.assertEqual([True, False], self.waits)

    def test_no_dialog_keeps_the_old_failure(self):
        dialog = _Dialog(up=False)
        navigator = self._navigator(dialog, field_after_confirm=False)
        self.assertIsNone(navigator._travel_via_nav_menu("商店"))
        self.assertEqual([], dialog.presses)
        self.assertEqual("前往商店后没认出地图画面", navigator._nav_failure)
        self.assertEqual([False], self.waits)

    def test_dialog_that_will_not_close_says_so(self):
        dialog = _Dialog(closes_on=None)
        navigator = self._navigator(dialog)
        self.assertIsNone(navigator._travel_via_nav_menu("商店"))
        self.assertEqual(["确认", "^取消$"], dialog.presses)
        self.assertIn("确认窗还在", navigator._nav_failure)


class TradeTripTest(unittest.TestCase):
    def test_trade_trip_presses_the_left_up_dialog_before_the_area_map(self):
        dialog = _Dialog(closes_on=1)
        navigator = _navigator(dialog)
        navigator._open_minimap_nav_menu = lambda: True
        navigator._click_merchant_nav_destination = lambda: True
        navigator._confirm_travel = lambda: "moving"
        navigator._walk_via_area_map = lambda: self.fail("the dialog first, no area map")
        navigator._wait_for_merchant_prompt = lambda _timeout: not dialog.up
        navigator.classify = lambda *_a: ScreenState.UNKNOWN if dialog.up else ScreenState.SANDBOX
        self.assertTrue(navigator._walk_to_merchant())
        self.assertEqual(["确认"], dialog.presses)


if __name__ == "__main__":
    unittest.main()
