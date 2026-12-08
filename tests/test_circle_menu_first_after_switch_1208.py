"""Player v0.5.31 2026-12-08 (简中, 4K 200 %, no clone): 每周跑图 with 偷窃.
After the steal the area map's circle opened its stacked menu 「魔法阵 /
探索告示板」; the tool pressed 魔法阵 again and again, nothing walked, and
the run went round by ≡ 狩猎场.

Cause (2K 桌面分身 繁中 2026-12-08, 25 tries, diag/circle-menu-1208
REPORT.md): the FIRST circle menu after a cartridge switch (or entering
the field from the collection) takes the 魔法阵 press (sparkle) but never
walks and stays open, however often it is pressed (E1t1, E5t1, A1, B1:
4 of 4; A1r2/A1r3/A1low pressed again: nothing).  A new menu walks: the
circle icon pressed again (A1re, B1re) or the map closed, opened and the
icon pressed again (E1t2, E5t2).  F prompts, a fresh teleport and the
distance to the circle made no difference (17 of 17 walked).  每周跑图
switches the cartridge, steals by ≡, then opens the map: that first menu.
The tool kept pressing the same menu for 4 s (≈5 presses), then gave up.

Now: a 魔法阵 press after which the same row stays up with no walk for
CIRCLE_MENU_IGNORED_SECONDS counts as ignored; the map is closed and opened
again and the circle pressed once more (a new menu), once per walk."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_sandbox import (
    CIRCLE_MENU_IGNORED_SECONDS,
    COVERED_CIRCLE_ICONS,
)
from src.tasks.map_trade.vision import MatchResult
from src.utils import game_text

MODULE = "src.tasks.map_trade.navigator_sandbox"
ROW = (385, 505)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _navigator(clock, logs=None, clicks=None):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    vision = SimpleNamespace(
        capture=lambda: frame,
        click_client=lambda point, shape, after_sleep=0: (clicks if clicks is not None else []).append(point),
        simplify=lambda text: text,
    )
    task = SimpleNamespace(
        sleep=clock.sleep,
        log_info=(logs.append if logs is not None else (lambda *_a: None)),
        info_set=lambda *_a: None,
    )
    navigator = Navigator(task, vision)
    navigator._status = lambda *_a: None
    navigator._log_info = lambda *_a: None
    return navigator, frame


class PressIgnoredTest(unittest.TestCase):
    """The look after one 魔法阵 press."""

    def _ignored(self, rows, texts=None, map_open=True):
        clock = FakeClock()
        navigator, _frame = _navigator(clock)
        rows = iter(rows)
        texts = iter(texts or [])
        navigator._walk_text = lambda _f: next(texts, "")
        navigator._sandbox_navigation_page_has_keyword = lambda _f: map_open
        navigator._sandbox_navigation_menu_teleport_option = lambda _f: next(rows, ROW)
        with patch(f"{MODULE}.monotonic", clock):
            return navigator._circle_menu_press_ignored(ROW), clock.now

    def test_the_same_row_staying_up_is_ignored(self):
        ignored, spent = self._ignored([])
        self.assertTrue(ignored)
        self.assertGreaterEqual(spent, CIRCLE_MENU_IGNORED_SECONDS)
        self.assertLess(spent, CIRCLE_MENU_IGNORED_SECONDS + 1.0)

    def test_the_walk_banner_is_no_ignored_press(self):
        ignored, _ = self._ignored([], ["", "自动移动中：魔法阵"])
        self.assertFalse(ignored)

    def test_the_menu_gone_is_no_ignored_press(self):
        ignored, _ = self._ignored([ROW, None])
        self.assertFalse(ignored)

    def test_a_row_elsewhere_is_no_ignored_press(self):
        # A confirm dialog or another menu came instead: the loop reads it.
        ignored, _ = self._ignored([(385, 600)])
        self.assertFalse(ignored)

    def test_a_map_that_closed_is_no_ignored_press(self):
        ignored, _ = self._ignored([], map_open=False)
        self.assertFalse(ignored)


class FollowMenuTest(unittest.TestCase):
    """The menu after the circle press: the ignored row is pressed once."""

    def test_an_ignored_menu_is_not_pressed_over_and_over(self):
        clock = FakeClock()
        logs = []
        navigator, _frame = _navigator(clock, logs)
        presses = []
        navigator._walk_text = lambda _f: ""
        navigator._sandbox_navigation_page_has_keyword = lambda _f: True
        navigator._sandbox_navigation_menu_teleport_option = lambda _f: ROW
        navigator._click_sandbox_navigation_destination_confirmation = lambda _f: False

        def press(_f):
            presses.append(ROW)
            return ROW

        navigator._click_sandbox_navigation_menu_teleport = press
        with patch(f"{MODULE}.monotonic", clock):
            result = navigator._follow_teleport_icon_press()

        self.assertEqual((False, False), result)
        self.assertTrue(navigator._circle_menu_ignored)
        # Before 2026-12-08 the same row was pressed every 0.8 s for 4 s.
        self.assertEqual(1, len(presses))
        self.assertTrue(any("关掉地图重开" in line for line in logs))

    def test_a_menu_that_walks_is_no_ignored_menu(self):
        clock = FakeClock()
        navigator, _frame = _navigator(clock)
        texts = iter(["", "", "自动移动中：魔法阵"])
        navigator._walk_text = lambda _f: next(texts, "自动移动中：魔法阵")
        navigator._sandbox_navigation_page_has_keyword = lambda _f: True
        navigator._sandbox_navigation_menu_teleport_option = lambda _f: ROW
        navigator._click_sandbox_navigation_menu_teleport = lambda _f: ROW
        navigator._click_sandbox_navigation_destination_confirmation = lambda _f: False
        with patch(f"{MODULE}.monotonic", clock):
            result = navigator._follow_teleport_icon_press()

        self.assertEqual((True, False), result)
        self.assertFalse(navigator._circle_menu_ignored)


class WalkReopensMapTest(unittest.TestCase):
    """_walk_to_sandbox_teleport_interaction: a new menu after an ignored one."""

    def _walk(self, follows):
        clock = FakeClock()
        clicks = []
        navigator, frame = _navigator(clock, clicks=clicks)
        teleport = MatchResult(0.96, (480, 440), (40, 40), pixel_score=0.93, zncc_score=0.9)
        navigator.leave_field_battle_first = lambda *_a: None
        navigator._open_field_map = lambda: "安全 达雷普镇"
        navigator._sandbox_navigation_page_has_keyword = lambda _f: True
        navigator._sandbox_navigation_teleport = lambda _f: teleport
        follows = iter(follows)

        def follow():
            confirmed, ignored = next(follows)
            navigator._circle_menu_ignored = ignored
            return confirmed, False

        navigator._follow_teleport_icon_press = follow
        undone = []

        def undo():
            undone.append(True)
            return frame

        navigator._undo_map_icon_press = undo
        navigator._circle_press_left_nothing = lambda _f: None
        navigator._close_confirmed_map_page = lambda *a, **k: None
        navigator._close_field_map_if_open = lambda: None
        navigator._close_map_left_open_by_walk = lambda: None
        navigator._wait_auto_move_finished = lambda _t: "done"
        navigator._map_page_marks = lambda _f: False
        navigator._click_sandbox_teleport_interaction = lambda **_k: True
        navigator._loading_timeout = lambda: 1.0
        navigator._open_circle_page = lambda how: NavigationResult(True, ScreenState.AREA_MAP, how)
        with patch(f"{MODULE}.monotonic", clock):
            result = navigator._walk_to_sandbox_teleport_interaction()
        return result, clicks, undone, teleport

    def test_an_ignored_menu_is_followed_by_a_reopened_map(self):
        result, clicks, undone, teleport = self._walk([(False, True), (True, False)])
        self.assertTrue(result.success)
        self.assertEqual([True], undone)
        self.assertEqual([teleport.center, teleport.center], clicks)

    def test_the_map_is_reopened_only_once(self):
        result, clicks, undone, teleport = self._walk([(False, True), (False, True)])
        self.assertFalse(result.success)
        self.assertEqual([True], undone)
        self.assertEqual([teleport.center, teleport.center], clicks)

    def test_a_press_that_opened_nothing_keeps_its_old_way(self):
        # Not an ignored menu: no reopen, the old "press once more" rule.
        result, clicks, undone, _teleport = self._walk([(False, False)])
        self.assertFalse(result.success)
        self.assertEqual([], undone)
        self.assertEqual(1, len(clicks))


class CoveredCircleReopenTest(unittest.TestCase):
    """The circle under another icon (第16章 inn): same remedy."""

    def test_an_ignored_menu_of_the_covering_icon_is_made_again(self):
        clock = FakeClock()
        clicks = []
        navigator, frame = _navigator(clock, clicks=clicks)
        title, label = next(iter(COVERED_CIRCLE_ICONS.items()))
        icon = MatchResult(0.9, (600, 400), (40, 40))
        navigator._area_map_title = lambda _f: title
        navigator._icon_under_label = lambda _f, _l: icon
        navigator._icon_press_outcome = lambda _l: "menu"
        follows = iter([(False, True), (True, False)])

        def follow():
            confirmed, ignored = next(follows)
            navigator._circle_menu_ignored = ignored
            return confirmed, False

        navigator._follow_teleport_icon_press = follow
        undone = []
        navigator._undo_map_icon_press = lambda: undone.append(True) or frame
        with patch(f"{MODULE}.monotonic", clock):
            result = navigator._circle_under_other_icon(frame)

        self.assertEqual((True, False), result)
        self.assertEqual([True], undone)
        self.assertEqual([icon.center, icon.center], clicks)
        self.assertEqual(label, label)  # the label is what was looked up


def _box(name, x, y, width, height=40):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


class MenuRowBothClientsTest(unittest.TestCase):
    """The 魔法阵 row of both clients' menus (words as the tool reads them)."""

    def _row(self, boxes):
        clock = FakeClock()
        navigator, frame = _navigator(clock)
        navigator.vision.ocr_boxes = lambda _f, _name: boxes
        return navigator._sandbox_navigation_menu_teleport_option(frame)

    def test_tw_menu_from_the_2k_clone(self):
        # 2K 桌面分身 繁中 B1re_2menu (達雷普鎮, three rows), after fix_texts.
        boxes = [
            _box("魔法陣", 550, 454, 112),
            _box("戰鬥區域", 552, 517, 134),
            _box("①任務布告欄", 554, 578, 152),
        ]
        game_text.note_boxes(boxes)
        game_text.fix_boxes(boxes)
        self.assertEqual((606, 474), self._row(boxes))

    def test_cn_menu_from_the_4k_desktop(self):
        # 4K 简中 2026-12-06 cause1 ring02 (避难所166, 魔法阵 / 探索告示板).
        boxes = [_box("魔法阵", 590, 480, 100), _box("探索告示板", 590, 542, 150)]
        self.assertEqual((640, 500), self._row(boxes))

    def test_the_walk_banner_is_no_menu_row(self):
        boxes = [_box("自动移动中：魔法阵", 860, 892, 200)]
        self.assertIsNone(self._row(boxes))


if __name__ == "__main__":
    unittest.main()
