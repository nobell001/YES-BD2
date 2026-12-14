"""领取人气投票 stuck 20 minutes (Leo's 4K 桌面分身, YES-BD2 v0.5.42, 一键日常
2026-12-14 01:14-01:35 Taipei, 简中).

What the log and the stop picture showed (picture:
tests/fixtures/vote/vote_page_4k_cn_1214.jpg, the vote page when it was
stopped):

- 01:14:45 投票券任务 opened, 「全部领取」 read lit, pressed twice: nothing
  changed → 「按了领取，按钮一直亮着，没领到」 → 「第一次没成功…回主页再做一次」.
  The game day (08:00 reset) was still 12-13, whose run had already claimed
  the tickets: the 投票券任务 button has no red ◆ (人气投票's has one).  The
  popup's 全部领取 does not grey when nothing is left.
- From 01:14:56 the way home logged 「跑商：第N次返回主页未完成（当前页面没有
  已确认的安全返回路径，未执行点击）」 every ~48 s and 「恢复主页 第N次：loading」
  for all ten attempts: the page's white top edge carries a 「BROWNDUST2
  CHARACTER VOTE」 marquee, and the shared classify took the word 「browndust」
  in its top-left box for the loading logo.  Loading has no press, only a
  wait (45 s, twice a call): ten attempts x ~2.4 min, nothing ever pressed.
  One click on the back arrow (130, 72) went home.

Now: the logo word is loading only on a dark frame (navigator classify and
推剧情's screen alike); a "loading" screen that outlasted the trade
navigator's whole load wait unchanged and is not black is given up on (the
generic back / H / Esc go next); the vote task leaves its page by its own
取消 and back arrow before it gives up; and a lit 全部领取 that changed
nothing with no red ◆ on 投票券任务, before or after, is 「没有可领的」.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks.RewardClaimTasks import (
    VOTE_ENTRY_ROI,
    VOTE_MISSIONS_BADGE_STRIP,
    VOTE_PAGE_BUTTONS_ROI,
    VoteRewardTask,
)
from src.tasks.claim_page import find_red_badges
from src.tasks.main_story import screen
from src.tasks.main_story.screen import Kind
from src.tasks.map_trade.models import ScreenState
from src.utils import game_text
from src.utils.wait_limits import logo_loading_dark

FIXTURES = Path(__file__).parent / "fixtures"
VOTE_PAGE = FIXTURES / "vote" / "vote_page_4k_cn_1214.jpg"
LOADING_FRAMES = (
    "title/loading_logo_2k_clone.jpg",
    "map_trade/loading_live/cartridge_loading_grey_p95_22_p99_22.jpg",
    "map_trade/loading_live/teleport_loading_black_p95_0_p99_0.jpg",
    "map_trade/loading_live/teleport_loading_circle_small_p95_0_p99_37.jpg",
    "map_trade/loading_live/teleport_loading_circle_large_p95_33_p99_75.jpg",
)
# The 人气投票 button's own badge on the stop picture (centre ~ (915, 848)).
VOTE_BUTTON_BADGE = (903, 836, 26, 26)


def vote_page():
    frame = cv2.imread(str(VOTE_PAGE))
    assert frame is not None, VOTE_PAGE
    return frame


def with_missions_badge(frame):
    """The stop picture with the 人气投票 badge copied onto 投票券任务 (+420 px)."""
    frame = frame.copy()
    x, y, w, h = VOTE_BUTTON_BADGE
    frame[y : y + h, x + 420 : x + 420 + w] = frame[y : y + h, x : x + w]
    return frame


class LogoIsLoadingOnlyOnDarkTest(unittest.TestCase):
    def test_every_saved_loading_frame_is_dark_enough(self):
        for path in LOADING_FRAMES:
            with self.subTest(picture=path):
                frame = cv2.imread(str(FIXTURES / path))
                self.assertIsNotNone(frame, path)
                self.assertTrue(logo_loading_dark(frame))

    def test_the_bright_vote_page_is_not(self):
        self.assertFalse(logo_loading_dark(vote_page()))
        # Darkened a third (screen filter / HDR) it is still far from loading.
        self.assertFalse(logo_loading_dark((vote_page() * 0.66).astype(np.uint8)))

    def test_story_screen_logo_word_on_the_vote_page_is_no_loading(self):
        frame = vote_page()
        marquee = [SimpleNamespace(name="BROWNDUST2 CHARACTER VOTE", x=140, y=8, width=210, height=20)]
        self.assertNotEqual(Kind.LOADING, screen.read(frame, marquee).kind)
        black = np.zeros_like(frame)
        logo = [SimpleNamespace(name="BROWNDUSII", x=817, y=490, width=280, height=60)]
        self.assertEqual(Kind.LOADING, screen.read(black, logo).kind)


class MissionsBadgeTest(unittest.TestCase):
    def test_no_badge_on_the_stop_picture(self):
        self.assertEqual([], find_red_badges(vote_page(), VOTE_MISSIONS_BADGE_STRIP))

    def test_a_badge_there_is_found_on_darker_and_washed_out_screens(self):
        badged = with_missions_badge(vote_page())
        self.assertTrue(find_red_badges(badged, VOTE_MISSIONS_BADGE_STRIP))
        for gamma in (0.8, 1.25):
            table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], np.uint8)
            with self.subTest(gamma=gamma):
                self.assertTrue(find_red_badges(cv2.LUT(badged, table), VOTE_MISSIONS_BADGE_STRIP))
                self.assertEqual([], find_red_badges(cv2.LUT(vote_page(), table), VOTE_MISSIONS_BADGE_STRIP))

    def test_the_vote_buttons_own_badge_stays_outside_the_strip(self):
        frame = vote_page()
        self.assertTrue(find_red_badges(frame, (875, 815, 90, 70)))
        self.assertEqual([], find_red_badges(frame, VOTE_MISSIONS_BADGE_STRIP))


def boxes(rows, traditional):
    return [
        SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=w, height=h)
        for text, x, y, w, h in rows
    ]


HOME_RIGHT = [("人氣投票", 1510, 408, 66, 22)]
VOTE_BUTTONS = [
    ("榮譽殿堂", 604, 962, 80, 26),
    ("人氣投票", 814, 962, 80, 26),
    ("總排名", 1036, 962, 62, 26),
    ("投票券任務", 1228, 962, 100, 26),
]


class LitButNothingToClaimTest(unittest.TestCase):
    """The 01:14 run: 全部领取 lit, two presses, nothing changed."""

    def task(self, traditional, frame):
        task = object.__new__(VoteRewardTask)
        task.name = "领取人气投票"
        task._why = ""
        task.calls = []
        task.notes = []
        task.config = {}
        task.status = {}
        task.info_set = lambda key, value: task.status.__setitem__(key, value)
        task.log_info = lambda *_args, **_kw: None
        task.log_warning = lambda *_args, **_kw: None
        task._wait_for_home_confirmation = lambda *_args, **_kw: task.calls[-1:] == [("click", 130, 72)] or not task.calls
        reads = {
            VOTE_ENTRY_ROI: boxes(HOME_RIGHT, traditional),
            VOTE_PAGE_BUTTONS_ROI: boxes(VOTE_BUTTONS, traditional),
        }
        task._wait_boxes = lambda roi, *_args, **_kw: reads.get(roi, [])
        task._open_page_from_home = lambda label, point, _keys: task.calls.append(("open", label)) or True
        popup = {"open": False}
        task._popup_open = lambda: popup["open"]

        def press(label, press_fn, confirmed, **_kw):
            task.calls.append(("press", label))
            if label == "投票券任务":
                popup["open"] = True
            if label == "关闭投票券任务":
                popup["open"] = False
            return True

        def claim_all(label, _button, _keys):
            # The press changed nothing: _claim_all notes why and says False.
            task.calls.append(("claim", label))
            task._note_why("按了「全部领取/全部領取」，按钮一直亮着，没领到")
            return False

        task.press_and_confirm = press
        task._claim_all = claim_all
        task.capture_frame = lambda: frame
        cancel = "取消"
        task._reference_boxes = lambda *_args: boxes([(cancel, 800, 800, 60, 28)], traditional)
        task._click_reference = lambda x, y, after_sleep=0.0: task.calls.append(("click", x, y))
        task._save_flow_diagnostic = lambda *_args: None
        task._clear_home_popup = lambda label: None
        task.tap_escape = lambda after_sleep=0.0: task.calls.append("Esc") or True
        return task

    def run_claim(self, task):
        import src.tasks.RewardClaimTasks as module

        with mock.patch.object(module.run_report, "add_current_note", task.notes.append):
            return task.run_claim()

    def test_no_badge_is_nothing_to_claim_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                task = self.task(traditional, vote_page())
                self.assertTrue(self.run_claim(task))
                self.assertEqual("", task._why)
                self.assertEqual(
                    [
                        ("open", "人气投票"),
                        ("press", "投票券任务"),
                        ("claim", "投票券任务"),
                        ("press", "关闭投票券任务"),
                        ("click", 130, 72),
                    ],
                    task.calls,
                )
                self.assertTrue(any("没有可领的" in note for note in task.notes))

    def test_a_badge_left_fails_after_leaving_by_its_own_back(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                task = self.task(traditional, with_missions_badge(vote_page()))
                self.assertFalse(self.run_claim(task))
                # 取消, then the page's own back arrow, before giving up: the
                # redo then starts on 主页, not on a page read as loading.
                self.assertEqual(("press", "关闭投票券任务"), task.calls[3])
                self.assertEqual(("click", 130, 72), task.calls[4])
                self.assertIn("领取投票券任务失败", task.status["当前阶段"])
                self.assertIn("按钮一直亮着", task.status["当前阶段"])


class StaleLoadingIsGivenUpTest(unittest.TestCase):
    """The trade navigator's way home on a bright page read as loading."""

    def navigator(self, frame):
        from tests.test_trade_shop_back_dead_loop import _dead_shop_navigator

        navigator, presses, logs = _dead_shop_navigator(self, frame)
        navigator.classify = lambda *_a: ScreenState.LOADING
        navigator.wait_state = lambda *_a, **_k: ScreenState.LOADING
        navigator._closed_npc_panel_left_open = lambda: False
        return navigator, presses, logs

    def test_one_pass_then_the_generic_way_home(self):
        navigator, presses, logs = self.navigator(vote_page())
        result = navigator.return_home()
        self.assertFalse(result.success)
        self.assertTrue(navigator.return_home_changed_nothing)
        self.assertEqual([], presses)
        # Before: three passes of 45 s load waits per call, ten calls.
        self.assertEqual(1, sum("返回主页未完成" in line for line in logs), logs)

    def test_a_black_loading_screen_still_gets_its_waits(self):
        navigator, _presses, _logs = self.navigator(np.full((1080, 1920, 3), 5, np.uint8))
        navigator.return_home()
        self.assertFalse(navigator.return_home_changed_nothing)


if __name__ == "__main__":
    unittest.main()
