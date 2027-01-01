"""每周偷窃 left an NPC's 天赋技能 panel open, then ch5-8 could not go home
(player v0.5.29 2026-12-07, 1920x1080 windowed, 简中).

Summary: 第4章吹风的青年 stole 2 (steps show 3 presses of 偷窃), then
「天赋技能出来了，但一张卡都没读到」; the last frame 4 minutes later still shows
his panel with three grey 「6天」 cards and green 升星 (read fine by the tool's
OCR: tests below use those words).  ch5/ch5/ch6/ch6 then all failed
「回不到主页，没打开卡带选择页（当前页面没有已确认的安全返回路径，未执行点击）」:
the panel hides the field's keys, the classify does not know it, nothing
pressed Esc.

Fixed and covered here (each failed before):
- a look with no card is followed by close + talk again before giving up;
- the panel counts as shown by any card, and as closed only when no panel is
  read AND the field's keys are back; a third close press (Esc) after the
  back arrow;
- going home presses Esc on an open NPC panel (one look after each press)
  before 「没有已确认的安全返回路径」.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.tasks.map_trade.models import ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.steal import panel as screen
from src.tasks.steal import runner as steal_runner
from src.tasks.steal.runner import NpcOutcome
from tests.test_steal import cn, fake_clock, make_runner, target
from tests.test_steal_grey_cards_1207 import GreyScripted

# The player's last frame (1359x765 in the summary, read at 1920x1080).
PLAYER_PANEL = cn(
    (168, 701, "天赋技能"),
    (189, 912, "6天"), (313, 912, "6天"), (436, 912, "6天"),
    (188, 934, "偷窃"), (314, 934, "偷窃"), (436, 934, "偷窃"),
    (188, 956, "选择"), (314, 956, "选择"), (437, 956, "选择"),
    (187, 1002, "升星"), (312, 1003, "升星"), (436, 1003, "升星"),
)


class PlayerFrameTest(unittest.TestCase):
    def test_player_frame_is_done(self):
        panel = screen.read_panel(PLAYER_PANEL)
        self.assertTrue(panel.has_steal)
        self.assertEqual((), panel.usable)
        self.assertEqual((), panel.unread)

    def test_cards_without_title_are_the_panel(self):
        self.assertTrue(screen.read_panel([box for box in PLAYER_PANEL if box.text != "天赋技能"]).shown)
        only_star = [box for box in PLAYER_PANEL if box.text in ("6天", "升星")]
        self.assertTrue(screen.read_panel(only_star).shown)


class BlindAfterSteal(GreyScripted):
    """After the last steal the card row reads nothing (title only) until the
    panel is closed and opened again."""

    def __init__(self, cards, **kwargs):
        super().__init__(cards, **kwargs)
        self.blind = False

    def boxes(self):
        if self.blind and self.panel_open:
            return [SimpleNamespace(name="天赋技能", x=150, y=690, width=40, height=20)]
        return super().boxes()

    def click(self, x, y):
        before = self.steals
        super().click(x, y)
        if self.steals > before and all(card["used"] for card in self.cards):
            self.blind = True

    def key(self, key):
        if key == "esc":
            self.blind = False
        super().key(key)


class HiddenPanel(GreyScripted):
    """The panel is open but no look reads it (neither title nor cards)."""

    def boxes(self):
        if self.panel_open:
            return []
        return super().boxes()


def run_npc(scripted, nav=None):
    runner = make_runner(scripted)
    if nav is not None:
        runner.nav = nav
    outcome = NpcOutcome(target("好奇青年"))
    with mock.patch.object(steal_runner, "monotonic", fake_clock()):
        runner.open_panel(target("好奇青年"))
        runner.steal_all(target("好奇青年"), outcome)
        closed = runner.close_panel()
    return outcome, closed


class RunnerRemedyTest(unittest.TestCase):
    def test_no_card_after_last_steal_reopens_and_reads_done(self):
        scripted = BlindAfterSteal([(189, "偷窃", True), (313, "偷窃", False)])
        outcome, closed = run_npc(scripted)
        self.assertTrue(outcome.ok, outcome.why)
        self.assertEqual(1, outcome.stolen)
        self.assertTrue(closed)
        self.assertIn("esc", scripted.keys)

    def test_unread_panel_is_closed_by_the_field_keys(self):
        scripted = HiddenPanel([(189, "偷窃", True)])
        scripted.panel_open = True
        runner = make_runner(scripted)
        runner.nav = SimpleNamespace(_field_keycaps_shown=lambda: not scripted.panel_open)
        with mock.patch.object(steal_runner, "monotonic", fake_clock()):
            self.assertTrue(runner.close_panel())
        self.assertFalse(scripted.panel_open)
        self.assertEqual(["esc"], scripted.keys)


class ReturnHomeClosesNpcPanelTest(unittest.TestCase):
    def navigator(self, *, closer):
        clicks = []
        task = SimpleNamespace(
            config={},
            operate_click=lambda *a, **k: clicks.append(a),
            sleep=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
        )
        if closer is not None:
            task.close_open_npc_panel = closer
        vision = SimpleNamespace(capture=lambda: np.zeros((1080, 1920, 3), np.uint8), ocr_boxes=lambda *_a, **_k: [])
        navigator = Navigator(task, vision)
        navigator._discount_close_dialog_shown = lambda: False
        navigator._shop_state_at_once = lambda: None
        navigator._merchant_menu_shown = lambda: False
        homes = []
        navigator._click_chapter_home_button = lambda *a, **k: homes.append("H")
        navigator._wait_for_cartridge_home = lambda **_k: True
        return navigator, homes

    def test_open_panel_is_closed_then_home(self):
        states = iter((ScreenState.UNKNOWN, ScreenState.SANDBOX))
        closer = mock.Mock(return_value=True)
        navigator, homes = self.navigator(closer=closer)
        navigator.classify = lambda: next(states)
        result = navigator._return_home_pass()
        self.assertTrue(result.success, result.message)
        closer.assert_called_once()
        self.assertIn("天赋技能", closer.call_args.args[0])
        self.assertEqual(["H"], homes)

    def test_panel_not_closed_still_stops_without_presses(self):
        navigator, homes = self.navigator(closer=mock.Mock(return_value=False))
        navigator.classify = lambda: ScreenState.UNKNOWN
        result = navigator._return_home_pass()
        self.assertFalse(result.success)
        self.assertIn("没有已确认的安全返回路径", result.message)
        self.assertEqual([], homes)

    def test_task_without_closer_unchanged(self):
        navigator, homes = self.navigator(closer=None)
        navigator.classify = lambda: ScreenState.UNKNOWN
        result = navigator._return_home_pass()
        self.assertFalse(result.success)
        self.assertEqual([], homes)


if __name__ == "__main__":
    unittest.main()
