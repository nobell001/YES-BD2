"""Live 4K 2026-12-09 (自动钓鱼 round 3): 一键日常 started on the fishing boat
waited for a login that never came ("长时间未识别到登录页，也未确认在游戏内")
until it was taken back to the 码头 by hand.  The boat has no page title
and none of the navigator's pages; its way home is the anchor (H) →
「返回码头」 确认 → 码头 → the 码头's house."""

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks import recovery
from src.tasks.fishing import scene as fishing_scene
from src.tasks.map_trade.models import ScreenState

WORDS = {
    True: {  # 繁中 client
        "scene": "使用時間",
        "dialog": ("返回碼頭", "確認"),
        "dock": "碼頭",
        "notice": ("魚的體力尚未耗盡。，error:150402", "確認"),
    },
    False: {
        "scene": "使用时间",
        "dialog": ("返回码头", "确认"),
        "dock": "码头",
        "notice": ("鱼的体力尚未耗尽。，error:150402", "确认"),
    },
}


def _box(name, roi):
    x, y, w, h = roi
    return SimpleNamespace(name=name, x=x + w / 4, y=y + h / 4, width=w / 2, height=h / 2)


def _rel(roi):
    # Vision's relative_roi is left, top, right, bottom.
    x, y, w, h = roi
    return (x / 1920, y / 1080, (x + w) / 1920, (y + h) / 1080)


class FakeBoat:
    """The boat → dialog → 码头 → 主页, as the presses move it."""

    def __init__(self, traditional, start="scene", anchor_works=True, esc_works=False):
        self.where = start
        self.words = WORDS[traditional]
        self.anchor_works = anchor_works
        self.esc_works = esc_works  # a boat without its HUD (2K 12-14 13:51)
        self.keys, self.clicks = [], []
        self.frame = np.zeros((1080, 1920, 3), np.uint8)

    def ocr_boxes(self, _frame, _name, roi=None, relative_roi=None, **_k):
        if relative_roi == _rel(fishing_scene.DIALOG_ROI) and self.where == "dialog":
            title, ok = self.words["dialog"]
            return [
                _box(title, (900, 390, 140, 40)),
                _box("取消", (750, 620, 200, 50)),
                _box(ok, (970, 620, 200, 50)),
            ]
        if relative_roi == _rel(fishing_scene.DIALOG_ROI) and self.where == "notice":
            text, ok = self.words["notice"]
            return [_box(text, (780, 500, 360, 32)), _box(ok, (860, 570, 200, 46))]
        if relative_roi == _rel(fishing_scene.SCENE_WORDS_ROI) and self.where in ("scene", "notice"):
            return [_box(self.words["scene"], (230, 140, 80, 30))]
        if relative_roi == _rel(fishing_scene.TITLE_ROI) and self.where == "dock":
            return [_box(self.words["dock"], (120, 30, 80, 40))]
        return []

    def tap_key(self, key, after_sleep=0.0):
        self.keys.append(key)
        if key == "H" and self.where == "scene" and self.anchor_works:
            self.where = "dialog"
        return True

    def tap_escape(self, after_sleep=0.0):
        self.keys.append("Esc")
        if self.where == "scene" and self.esc_works:
            self.where = "dialog"
        return True

    def operate_click(self, x, y, after_sleep=0.0):
        point = (round(x * 1920), round(y * 1080))
        self.clicks.append(point)
        if self.where == "notice" and 860 <= point[0] <= 1060 and 570 <= point[1] <= 616:
            self.where = "scene"
        elif self.where == "dialog" and 970 <= point[0] <= 1170 and 620 <= point[1] <= 670:
            self.where = "dock"
        elif self.where == "dock" and abs(point[0] - fishing_scene.DOCK_HOME_POINT[0]) < 20:
            self.where = "home"


class FishingScreenTest(unittest.TestCase):
    def test_each_fishing_screen_on_both_clients(self):
        for traditional in (True, False):
            for where in ("scene", "dialog", "dock", "home"):
                with self.subTest(traditional=traditional, where=where):
                    boat = FakeBoat(traditional, start=where)
                    expected = "" if where == "home" else where
                    self.assertEqual(expected, recovery.fishing_screen(boat, boat.frame))


class InGamePageTest(unittest.TestCase):
    def test_boat_counts_as_in_game(self):
        # The login's 180 s check: the boat was not "in game" before.
        for where, expected in (("scene", True), ("dialog", True), ("home", False)):
            with self.subTest(where=where):
                boat = FakeBoat(False, start=where)

                class FakeNavigator:
                    def __init__(self, task, _vision):
                        pass

                    def _home_confirmation_signals(self, _frame):
                        return (False, 0, 0.0, "")

                    def classify(self, *_a):
                        return ScreenState.UNKNOWN

                vision = SimpleNamespace(
                    ocr_boxes=boat.ocr_boxes, capture=lambda: boat.frame + 90, ocr_text=lambda *a, **k: ""
                )
                task = SimpleNamespace(info_set=lambda *a: None)
                with (
                    mock.patch.object(recovery, "Navigator", FakeNavigator),
                    mock.patch.object(recovery, "Vision", lambda task: vision),
                ):
                    self.assertEqual(expected, recovery.in_game_page(task))


class FishingRecoveryTest(unittest.TestCase):
    def _run(self, boat, state=ScreenState.UNKNOWN):
        vision = SimpleNamespace(ocr_boxes=boat.ocr_boxes, capture=lambda: boat.frame)

        class FakeNavigator:
            def __init__(self, task, _vision):
                self.vision = vision

            def _home_confirmation_signals(self, _frame):
                return (boat.where == "home", 0, 0.0, "")

            def classify(self, *_a):
                if boat.where == "home":
                    return ScreenState.HOME
                return state if boat.where == "scene" else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=boat.operate_click,
            tap_key=boat.tap_key,
            tap_escape=boat.tap_escape,
            release_move_keys=lambda after_sleep=0.0: True,
            _ocr_box_center=lambda box: (box.x + box.width / 2, box.y + box.height / 2),
            capture_frame=lambda: boat.frame,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: vision),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "_leave_task_fight", lambda *_a: "none"),
            mock.patch.object(recovery, "_note_leaving_step", lambda *_a: None),
            mock.patch.object(recovery, "top_right_home_button", lambda *_a: None),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
        ):
            return recovery.recover_to_home(task)

    def test_boat_to_home_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                boat = FakeBoat(traditional)
                self.assertTrue(self._run(boat))
                self.assertEqual("home", boat.where)
                self.assertEqual(["H"], boat.keys)  # the anchor, never Esc
                self.assertIn(fishing_scene.DOCK_HOME_POINT, boat.clicks)

    def test_starts_on_the_return_dialog_or_the_dock(self):
        for start in ("dialog", "dock"):
            with self.subTest(start=start):
                boat = FakeBoat(True, start=start)
                self.assertTrue(self._run(boat))
                self.assertEqual([], boat.keys)

    def test_a_server_notice_over_the_boat_is_closed_first_on_both_clients(self):
        # 2K 天空 12-14 13:36: 「魚的體力尚未耗盡。，error:150402」 over the
        # boat; H did nothing under it 10 times, the run stopped.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                boat = FakeBoat(traditional, start="notice")
                self.assertEqual("notice", recovery.fishing_screen(boat, boat.frame))
                self.assertTrue(self._run(boat))
                self.assertEqual("home", boat.where)
                self.assertEqual(["H"], boat.keys)

    def test_boat_read_as_a_field_still_leaves_by_the_anchor(self):
        # Live 2K round 5: classify() said SANDBOX on the boat.
        boat = FakeBoat(True)
        self.assertTrue(self._run(boat, state=ScreenState.SANDBOX))
        self.assertEqual("home", boat.where)

    def test_a_boat_without_its_buttons_leaves_by_esc(self):
        # 2K 12-14 13:37: after a server notice H did nothing 10 times and
        # the run stopped; Esc opened 返回碼頭.
        boat = FakeBoat(True, anchor_works=False, esc_works=True)
        self.assertTrue(self._run(boat))
        self.assertEqual("home", boat.where)
        self.assertEqual(["H", "Esc"], boat.keys)

    def test_anchor_that_does_nothing_is_not_pressed_forever(self):
        boat = FakeBoat(False, anchor_works=False)
        self.assertFalse(self._run(boat))
        self.assertLessEqual(boat.keys.count("H"), recovery.FISHING_LEAVE_STEPS + 1)


if __name__ == "__main__":
    unittest.main()
