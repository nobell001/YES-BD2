"""回到主页 from the gear pages (2K live 2026-12-22): two back presses had
worked, the third would have been 主页, but the way home then pressed where
the house sits.  In the gear bag that is 「比较」, and its page cost 15 s."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.map_trade.home_house import HOUSE_POINT
from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.vision import Vision

FIXTURES = Path(__file__).parent / "fixtures"
BAG_TW = "recovery/gear_bag_header_tw_2k_clone_20261222.png"
EVENT_CN = "recovery/event_stage_header_cn_4k_clone_20261211.jpg"
BAG_CN_BEHIND_POPUP = "junk_gear/detail_sr_tall_hunter_bow_player_1440_at_1080.jpg"


def page(name, shade=70):
    """The saved picture (or its header strip) as a 1920x1080 frame."""
    picture = cv2.imread(str(FIXTURES / name))
    frame = np.full((1080, 1920, 3), shade, np.uint8)
    frame[: picture.shape[0], : picture.shape[1]] = picture
    return frame


class _Task:
    config = {}

    def info_set(self, *_a):
        pass

    def log_info(self, *_a, **_k):
        pass


class BackArrowReadTest(unittest.TestCase):
    def setUp(self):
        self.vision = Vision(_Task())

    def test_shown_in_both_languages_at_every_size(self):
        for name in (BAG_TW, EVENT_CN, BAG_CN_BEHIND_POPUP):
            for width, height in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
                with self.subTest(name=name, width=width):
                    frame = cv2.resize(
                        page(name), (width, height),
                        interpolation=cv2.INTER_AREA if width < 1920 else cv2.INTER_CUBIC,
                    )
                    self.assertTrue(recovery.back_arrow_shown(self.vision, frame))

    def test_shown_on_a_paler_or_darker_screen(self):
        for change in (lambda x: 0.8 * x, lambda x: 56 + 0.72 * x, lambda x: 255 * (x / 255) ** 0.7):
            frame = np.clip(change(page(BAG_TW).astype(np.float32)), 0, 255).astype(np.uint8)
            self.assertTrue(recovery.back_arrow_shown(self.vision, frame))

    def test_not_shown_where_the_house_is_the_way_home(self):
        self.assertFalse(recovery.back_arrow_shown(self.vision, page("field/restaurant_1080.jpg")))
        self.assertFalse(recovery.back_arrow_shown(self.vision, np.full((1080, 1920, 3), 120, np.uint8)))


class WayHomeTest(unittest.TestCase):
    def _run(self, pages, back_works=True):
        """``pages`` from the innermost to the last before 主页; what is
        pressed until 主页 shows."""
        home = np.full((1080, 1920, 3), 200, np.uint8)
        screens = [*pages, home]
        at, pressed = [0], []
        look = Vision(_Task())

        def operate_click(x, y, after_sleep=0.0):
            if (x, y) == recovery.BACK_BUTTON_POINT:
                pressed.append("返回")
                if back_works:
                    at[0] = min(at[0] + 1, len(screens) - 1)
            else:
                pressed.append("小房子" if (x, y) == HOUSE_POINT else (x, y))

        vision = SimpleNamespace(
            capture=lambda: screens[at[0]], match=look.match, passes=look.passes,
            click_client=lambda *_a, **_k: pressed.append("认到的小房子"),
        )

        class FakeNavigator:
            def __init__(self, _task, _vision):
                self.vision = vision

            def _home_confirmation_signals(self, frame):
                return (frame is home, 0, 0.0, "")

            def classify(self):
                return ScreenState.HOME if screens[at[0]] is home else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        task = SimpleNamespace(
            config={},
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=operate_click,
            tap_key=lambda key, after_sleep=0.0: pressed.append("H") and False,
            tap_escape=lambda after_sleep=0.0: pressed.append("Esc") and False,
            release_move_keys=lambda after_sleep=0.0: None,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=lambda *a, **k: [])),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_leave_story", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
        ):
            reached = recovery.recover_to_home(task)
        return reached, pressed

    def test_recipe_list_bag_home_is_three_back_presses(self):
        for bag in (page(BAG_TW), page(BAG_CN_BEHIND_POPUP)):
            pages = [page(BAG_TW, 110), page(BAG_TW, 160), bag]
            self.assertEqual((True, ["返回"] * 3), self._run(pages))

    def test_a_back_arrow_that_leads_nowhere_ends_at_h_never_at_the_house(self):
        # Pages that keep changing behind the arrow: H still gets its turn.
        pages = [page(BAG_TW, 70 + 20 * n) for n in range(9)]
        _reached, pressed = self._run(pages)
        self.assertNotIn("小房子", pressed)
        self.assertEqual(recovery.BACK_MOVES_WITH_ARROW, pressed.index("H"))

    def test_a_dead_back_arrow_goes_on_to_h_and_esc(self):
        reached, pressed = self._run([page(BAG_TW)], back_works=False)
        self.assertFalse(reached)
        self.assertEqual(["返回", "H", "Esc"], pressed[:3])
        self.assertNotIn("小房子", pressed)

    def test_pages_without_the_arrow_keep_their_two_presses_then_the_house(self):
        plain = [np.full((1080, 1920, 3), 70 + 40 * n, np.uint8) for n in range(4)]
        _reached, pressed = self._run(plain)
        self.assertEqual(["返回", "返回", "小房子"], pressed[:3])


if __name__ == "__main__":
    unittest.main()
