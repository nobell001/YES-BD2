"""The minimap ≡ press closes an NPC's 天赋技能 panel that hides the field.

Player v0.5.31 2026-12-07 (4K fullscreen 简中, no clone, twice in a row):
每周偷窃 stole 33 times but both 第5章 NPCs ended 「没按到小地图的≡按钮：画面上
看不到地图界面的按键提示（C、H、M、Q 至少要看到两个）」.  An open 天赋技能 panel
hides the ≡ button and every key cap (real frames below: all four caps and
the ≡ template miss).  return_home (#758) and the 派遣 F (#749) already
closed such a panel; the ≡ press gave up at once, and so did every task
that goes on with ≡ (偷窃, 跑图 回主城/狩猎场, 跑商 商店).

Frames (1280x720 downscale): 繁中 2K 桌面分身 2026-11-24 beside 丝路商团商人
(field / panel with the 席比雅 story bubble over it, diag/steal-1124 111/112),
简中 4K 2026-12-05 坠入爱河的青年 (panel / field, diag/steal-1205 c5_012,
c5_d477_reached).  OCR texts are the saved reads of the same frames.

2K 桌面分身 2026-12-08 (diag/steal-ch5-1208): an NPC talk (对话) over the
field hides the keys too, Esc ×2 leaves it up, F2 (跳过) goes back to the
panel, Esc to the field; 偷窃's _back_to_field took the talk for the field
(the town circle by 丝路's stall reads as the minimap, rim 0.62-0.71) and
pressed nothing, and the next ≡ failed with the player's words (T4b).
Frames: talk + the panel after F2 (繁中; the F1/F2/F3 caps carry no words,
the 简中 main-story frames below show the same caps).
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.vision import Vision

FRAMES = Path(__file__).resolve().parent / "fixtures" / "steal" / "hud_covered_1208"

# Bottom-left panel reads of the panel frames (reference 1920x1080 boxes),
# raw OCR before the 简中 fix.
PANEL_TEXTS = {
    "tw_2k_c5_silk_panel_story_bubble.jpg": [
        "天賦技能", "討價還價", "偷竊", "偷竊", "選擇", "選擇", "選擇", "選擇", "達人", "達人", "傳說", "達人",
    ],
    "cn_4k_c5_love_panel.jpg": ["天赋技能", "偷窃", "偷窃", "偷窃", "选择", "选择", "选择", "升星", "升星", "达人"],
}
TALK = "tw_2k_c5_talk_dialog.jpg"
TALK_PANEL = "tw_2k_c5_talk_after_f2_panel.jpg"
PANEL_TEXTS[TALK_PANEL] = [
    "天賦技能", "5日", "5日", "5日", "討價還價", "選擇", "選擇", "選擇", "選擇", "傳說", "傳說", "傳說", "達人",
]
STORY_CN = Path(__file__).resolve().parent / "fixtures" / "main_story" / "full"
CASES = {
    "繁中": ("tw_2k_c5_silk_panel_story_bubble.jpg", "tw_2k_c5_silk_shop_field.jpg"),
    "简中": ("cn_4k_c5_love_panel.jpg", "cn_4k_c5_love_field.jpg"),
}


def _frame(name):
    frame = cv2.imdecode(np.fromfile(str(FRAMES / name), np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None, name
    return frame


class _Game:
    """The screen: ``panel`` until Esc closes it (``esc_closes`` presses),
    then ``field``.  Records every key and click."""

    def __init__(self, panel, field, esc_closes=1, talk=False, f2_skips=True):
        self.panel_name, self.field_name = panel, field
        self.panel, self.field = _frame(panel), _frame(field)
        self.talk_frame = _frame(TALK) if talk else None
        self.talking = talk
        self.f2_skips = f2_skips
        self.open = True
        self.esc_left = esc_closes
        self.events = []
        self.clock = 0.0

    def frame(self):
        if self.talking:
            return self.talk_frame
        return self.panel if self.open else self.field

    def texts(self):
        if self.talking:
            return ["拉德爾", "你好！請問有水袋嗎？"]
        return PANEL_TEXTS[self.panel_name] if self.open else ["F", "对话"]

    def key(self, key, after_sleep=0.0):
        self.events.append(f"key:{key.upper()}")
        if key.upper() == "F2" and self.talking and self.f2_skips:
            self.talking = False
        return True

    def esc(self, after_sleep=0.0):
        self.events.append("esc")
        if self.talking:
            return True  # Esc does not close a talk (live, twice)
        if self.esc_left is not None:
            self.esc_left -= 1
            if self.esc_left <= 0:
                self.open = False
        return True


def _navigator(game, with_closer=True):
    from src.tasks.BaseBD2Task import BaseBD2Task

    def sleep(seconds=0.0, *_a):
        game.clock += max(float(seconds or 0.0), 0.05)

    def ocr(*, frame=None, name="", **_kwargs):
        game.events.append(f"ocr:{name}")
        return [SimpleNamespace(name=text) for text in game.texts()]

    task = object.__new__(BaseBD2Task)
    task.name = "偷窃"
    task.config = {}
    task.vision_threshold_key = "跑图跑商识图阈值"
    task.info_set = lambda *_a, **_k: None
    task.log_info = mock.Mock()
    task.log_warning = mock.Mock()
    task.sleep = sleep
    task.capture_frame = game.frame
    task.ocr = ocr
    task.tap_escape = game.esc
    task.tap_key = game.key
    task._save_flow_diagnostic = mock.Mock()
    task.operate_click = lambda x, y, **_k: game.events.append(f"click:{x:.3f},{y:.3f}")
    if not with_closer:
        # A task without the shared helpers (old callers): nothing to close.
        task.npc_panel_open = None
        task.close_open_npc_panel = None
    navigator = Navigator(task, Vision(task))
    navigator._status = lambda *_a: None
    navigator.leave_field_battle_first = lambda *_a, **_k: None
    navigator._close_teleport_page_left_open = lambda: False
    navigator._area_map_open = lambda: False
    navigator.classify = lambda frame=None: ScreenState.UNKNOWN if game.open else ScreenState.SANDBOX
    return navigator


class RealFramesTest(unittest.TestCase):
    def test_panel_hides_every_key_cap_and_the_nav_button(self):
        for client, (panel, field) in CASES.items():
            game = _Game(panel, field)
            navigator = _navigator(game)
            with self.subTest(client):
                self.assertFalse(navigator._nav_button_field_seen(game.panel))
                self.assertTrue(navigator._nav_button_field_seen(game.field))


class NavButtonUnderPanelTest(unittest.TestCase):
    def setUp(self):
        self.clock = mock.patch("src.tasks.map_trade.vision.monotonic", side_effect=self._now)
        self.game = None
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def _now(self):
        return self.game.clock if self.game is not None else 0.0

    def test_panel_closed_then_nav_button_pressed_both_clients(self):
        for client, (panel, field) in CASES.items():
            with self.subTest(client):
                self.game = _Game(panel, field)
                navigator = _navigator(self.game)
                self.assertTrue(navigator._open_minimap_nav_menu())
                self.assertEqual(1, self.game.events.count("esc"))
                clicks = [event for event in self.game.events if event.startswith("click:")]
                self.assertEqual(1, len(clicks), self.game.events)
                # The ≡ button is the minimap's top right (reference 290,110).
                x, y = (float(v) for v in clicks[0][6:].split(","))
                self.assertAlmostEqual(290 / 1920, x, delta=0.02)
                self.assertAlmostEqual(110 / 1080, y, delta=0.03)
                self.assertEqual("", navigator._nav_button_miss)

    def test_panel_that_stays_open_says_so(self):
        panel, field = CASES["简中"]
        self.game = _Game(panel, field, esc_closes=None)
        navigator = _navigator(self.game)
        self.assertFalse(navigator._open_minimap_nav_menu())
        self.assertIn("天赋技能面板", navigator._nav_button_miss)
        # One look after each Esc, never two in a row (two go to 主页).
        self.assertEqual(2, self.game.events.count("esc"))
        self.assertFalse(any(event.startswith("click:") for event in self.game.events))

    def test_nothing_open_keeps_the_old_reason_and_presses_nothing(self):
        panel, field = CASES["繁中"]
        self.game = _Game(panel, field)
        self.game.texts = lambda: ["席比雅", "在"]  # covered, but by no panel
        navigator = _navigator(self.game)
        self.assertFalse(navigator._open_minimap_nav_menu())
        self.assertIn("C、H、M、Q", navigator._nav_button_miss)
        self.assertNotIn("esc", self.game.events)

    def test_without_the_shared_helpers_old_behaviour(self):
        panel, field = CASES["简中"]
        self.game = _Game(panel, field)
        navigator = _navigator(self.game, with_closer=False)
        self.assertFalse(navigator._open_minimap_nav_menu())
        self.assertNotIn("esc", self.game.events)

    def test_field_shown_presses_without_any_panel_read(self):
        panel, field = CASES["简中"]
        self.game = _Game(panel, field)
        self.game.open = False
        navigator = _navigator(self.game)
        self.assertTrue(navigator._open_minimap_nav_menu())
        self.assertFalse(any(event.startswith("ocr:NPC") for event in self.game.events))


class TalkDialogTest(unittest.TestCase):
    def setUp(self):
        self.game = None
        clock = mock.patch("src.tasks.map_trade.vision.monotonic", side_effect=lambda: self.game.clock)
        clock.start()
        self.addCleanup(clock.stop)

    def test_talk_caps_read_on_talks_and_stories_only(self):
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg", talk=True)
        navigator = _navigator(self.game)
        self.assertTrue(navigator._talk_dialog_shown(_frame(TALK)))
        # 简中: the main story plays with the same F1/F2/F3 caps.
        for name in ("story_bright_snow_cn.jpg", "story_black_narration_cn.jpg"):
            frame = cv2.imdecode(np.fromfile(str(STORY_CN / name), np.uint8), cv2.IMREAD_COLOR)
            with self.subTest(name):
                self.assertTrue(navigator._talk_dialog_shown(frame))
        for name in (
            TALK_PANEL,
            "tw_2k_c5_silk_shop_field.jpg",
            "tw_2k_c5_silk_panel_story_bubble.jpg",
            "cn_4k_c5_love_panel.jpg",
            "cn_4k_c5_love_field.jpg",
        ):
            with self.subTest(name):
                self.assertFalse(navigator._talk_dialog_shown(_frame(name)))

    def test_talk_then_panel_cleared_before_nav_button(self):
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg", talk=True)
        navigator = _navigator(self.game)
        self.assertTrue(navigator._open_minimap_nav_menu())
        keys = [event for event in self.game.events if event.startswith(("key:", "esc"))]
        # F2 skips the talk (Esc would not), Esc closes the panel behind it.
        self.assertEqual(["key:F2", "esc"], keys)
        self.assertTrue(any(event.startswith("click:") for event in self.game.events))

    def test_talk_that_stays_says_so_and_presses_f2_twice_at_most(self):
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg", talk=True, f2_skips=False)
        navigator = _navigator(self.game)
        self.assertFalse(navigator._open_minimap_nav_menu())
        self.assertIn("对话框", navigator._nav_button_miss)
        self.assertEqual(2, self.game.events.count("key:F2"))
        self.assertNotIn("esc", self.game.events)

    def test_f2_never_pressed_on_the_field(self):
        # F2 on the field is 丝路商团商人's shop key.
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg")
        self.game.open = False
        navigator = _navigator(self.game)
        self.assertEqual("", navigator._skip_talk_dialog("测试"))
        self.assertNotIn("key:F2", self.game.events)


class StealBackToFieldTest(unittest.TestCase):
    """偷窃's look after an F that opened no panel of his."""

    def setUp(self):
        self.game = None
        clock = mock.patch("src.tasks.map_trade.vision.monotonic", side_effect=lambda: self.game.clock)
        clock.start()
        self.addCleanup(clock.stop)

    def runner(self, game):
        from src.tasks.steal.runner import StealRunner

        navigator = _navigator(game)
        navigator._field_keycaps_shown = lambda frame=None: navigator._nav_button_field_seen(game.frame())
        return StealRunner(navigator.task, navigator.vision, navigator)

    def test_talk_is_not_taken_for_the_field(self):
        from src.utils import minimap_nav

        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg", talk=True)
        # The talk's scene has a minimap-like circle (the town circle).
        self.assertIsNotNone(minimap_nav.find_minimap(_frame(TALK)))
        runner = self.runner(self.game)
        self.assertTrue(runner._back_to_field("按 F 后没出现坠入爱河的青年的天赋技能"))
        self.assertEqual(["key:F2", "esc"], [e for e in self.game.events if e.startswith(("key:", "esc"))])
        self.assertFalse(self.game.talking or self.game.open)

    def test_plain_field_presses_nothing(self):
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg")
        self.game.open = False
        runner = self.runner(self.game)
        self.assertTrue(runner._back_to_field("测试"))
        self.assertEqual([], [e for e in self.game.events if e.startswith(("key:", "esc"))])


class ReturnHomeTalkTest(unittest.TestCase):
    def setUp(self):
        self.game = None
        clock = mock.patch("src.tasks.map_trade.vision.monotonic", side_effect=lambda: self.game.clock)
        clock.start()
        self.addCleanup(clock.stop)

    def test_talk_left_by_steal_is_skipped_then_panel_closed(self):
        # T4b: the talk made 第6章 「回不到主页」.
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg", talk=True)
        navigator = _navigator(self.game)
        navigator.classify = lambda frame=None: (
            ScreenState.SANDBOX if not (self.game.talking or self.game.open) else ScreenState.UNKNOWN
        )
        self.assertTrue(navigator._closed_npc_panel_left_open())
        self.assertEqual(["key:F2", "esc"], [e for e in self.game.events if e.startswith(("key:", "esc"))])


class TalkCapsLookalikeTest(unittest.TestCase):
    """F2 is pressed only where these caps read: every saved 16:9 game
    picture is tried (a template-only look, no OCR)."""

    # Pictures of a story/talk playing (F1 记录 / F2 跳过 / F3 自动 top right).
    TALKS = {
        "affinity/story_playing_tw_1080p.jpg",
        "main_story/full/story_bright_snow_cn.jpg",
        "main_story/full/story_black_narration_cn.jpg",
        "soul_wager/opening_story_en.jpg",
        "steal/hud_covered_1208/tw_2k_c5_talk_dialog.jpg",
    }

    def test_caps_read_only_on_talk_pictures(self):
        self.game = _Game(TALK_PANEL, "tw_2k_c5_silk_shop_field.jpg")
        navigator = _navigator(self.game)
        root = Path(__file__).resolve().parent / "fixtures"
        seen, tried = set(), 0
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in (".png", ".jpg"):
                continue
            frame = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
            if frame is None or abs(frame.shape[1] / frame.shape[0] - 16 / 9) > 0.02:
                continue
            tried += 1
            if navigator._talk_dialog_shown(frame):
                seen.add(path.relative_to(root).as_posix())
        self.assertGreater(tried, 300)
        self.assertEqual(self.TALKS, seen)


if __name__ == "__main__":
    unittest.main()
