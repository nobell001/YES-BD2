"""跑商 制作料理: a bar without the cooking skill, every slot made out.

YES-BD2 #204 (v0.6.18, 简中 1920x1080 window, 2026-12-29): group 1 held
制作装备, 探查, 吸收 (used, grey) and 炼金术, groups 2 and 3 were empty.  The
player was told 「已经放了还这样，请用「一键回报」发给作者」 and sent a report,
and the phase went home and looked at the same bar again.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.map_trade import skill_layout
from src.tasks.map_trade.action_icons import ActionIconDetector, selected_skill_group
from src.tasks.map_trade.models import NavigationResult
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_cooking import COOKING_ICON, COOKING_SKILL_GROUP_POINTS
from src.tasks.map_trade.vision import Vision
from src.utils import player_fix
from tests import test_map_skills_moved_1226 as moved

FIXTURES = Path(__file__).parent / "fixtures"
ISSUE_204 = "skill_bar_1229/issue204_group_{}.jpg"
WITH_COOKING = "skill_bar_1228/group_{}.jpg"
IN_GROUP_1 = ("制作装备", "探查", "吸收", "炼金术")


def bar(pattern, group):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[660:1080, 1340:1900] = cv2.imread(str(FIXTURES / pattern.format(group)))
    return frame


class _Game(moved._Task):
    """The three groups on screen; ``stuck``: the group buttons do nothing."""

    config = {}

    def __init__(self, pattern, stuck=False):
        self.frames = {group: bar(pattern, group) for group in (1, 2, 3)}
        self.group, self.stuck = 3, stuck
        self.logs, self.info, self.redo = [], {}, []

    def operate_click(self, x, y, **_kwargs):
        if not self.stuck:
            self.group = COOKING_SKILL_GROUP_POINTS.index((x, y)) + 1

    def log_info(self, line, *_a, **_k):
        self.logs.append(line)

    log_warning = log_error = log_info

    def info_set(self, key, value):
        self.info[key] = value

    def sleep(self, *_a):
        pass

    def no_redo(self, why):
        self.redo.append(why)


def trader_on(game):
    trader = object.__new__(Trader)
    trader.task = game
    trader._status = lambda *_a: None
    trader._group_switched = False
    vision = Vision(game)
    vision.capture = lambda: game.frames[game.group]
    # The icon never passes: also on a bar that does hold it.
    vision.click_stable_template = lambda *_a, **_k: False
    trader.vision = vision
    trader.navigator = SimpleNamespace(
        go_to_trade_merchant=lambda: NavigationResult(True, None, ""),
        wait_for_q_sp6_sandbox=lambda _timeout: True,
    )
    return trader


class CookingNotOnTheBarTest(unittest.TestCase):
    def test_the_players_bar(self):
        detector = ActionIconDetector(Vision(_Game(ISSUE_204)))
        for group, names in {1: IN_GROUP_1, 2: (), 3: ()}.items():
            frame = bar(ISSUE_204, group)
            self.assertEqual(group, selected_skill_group(frame))
            self.assertEqual(names, skill_layout.group_holds(detector, frame))

    def test_says_what_is_there_and_does_not_do_it_again(self):
        game = _Game(ISSUE_204)
        self.assertFalse(trader_on(game)._enter_cooking_list())
        fix = game.info[player_fix.INFO_KEY]
        self.assertIn("没有「制作料理」（第1组是制作装备、探查、吸收、炼金术，第2、3组是空的）", fix)
        self.assertIn("把「制作料理」放到技能栏", fix)
        self.assertNotIn("一键回报", fix)
        self.assertEqual([fix], game.redo)

    def may_be_our_miss(self, game):
        self.assertFalse(trader_on(game)._enter_cooking_list())
        self.assertIn("一键回报", game.info[player_fix.INFO_KEY])
        self.assertEqual([], game.redo)

    def test_the_skill_is_there_and_its_icon_was_missed(self):
        self.may_be_our_miss(_Game(WITH_COOKING))

    def test_one_slot_not_told_for_sure(self):
        game = _Game(ISSUE_204)
        game.frames[1][840:930, 1485:1575] = 90  # slot 2 covered
        self.may_be_our_miss(game)

    def test_a_swallowed_group_press_is_no_proof(self):
        self.may_be_our_miss(_Game(ISSUE_204, stuck=True))

    def test_the_cooking_icon_is_on_neither_group(self):
        vision = Vision(_Game(ISSUE_204))
        for group in (1, 2, 3):
            match = vision.match(bar(ISSUE_204, group), COOKING_ICON.template)
            self.assertFalse(vision.passes(match, COOKING_ICON.template))


if __name__ == "__main__":
    unittest.main()
