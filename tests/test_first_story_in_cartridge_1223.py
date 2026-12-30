"""A cartridge that plays its opening story on the way in (YES-BD2 #177).

Player v0.6.2 2026-12-23, 简中 1080p fullscreen, 每周跑图: 角色卡3 had never
been opened.  Its story played in a pale room, the skip icon's one picture
(image/UI_Skip.png) did not match, the entry waited 45 s in front of it, the
way home pressed F2, did not know the 「跳过对话」 box F2 opens, and the stuck
guard ended the whole run there.  角色卡1 and 2 got past their stories, had no
skill bar, and were reported as a skill that failed (角色卡1 run twice).

Frames: the player's box; the 简中 snow story UI_Skip.png misses the same way;
the 繁中 story and box of the 2K 桌面分身.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import story_skip
from src.tasks.map_trade import collector as collector_module
from src.tasks.map_trade.card_status import (
    CollectionCardSelectionOutcome,
    CollectionCardSelectionResult,
)
from src.tasks.map_trade.collector import STORY_ONLY_STARTED, Collector
from src.tasks.map_trade.collector_constants import SkillExecutionResult
from src.tasks.map_trade.models import CARD_BY_ID, NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_constants import (
    FIRST_CARD_PAID_DIALOG_MESSAGE,
    FIRST_CARD_SKIP_TEMPLATE,
)
from src.tasks.map_trade.progress import UTC_PLUS_8, ProgressStore
from src.tasks.map_trade.vision import Vision
from src.utils import player_fix
from src.utils.frozen_screen import FrozenScreen, FrozenWatch, ItemTooLong

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLAYER_BOX = "story_skip/box_over_first_story_cn_issue177_1080.jpg"
SNOW_STORY = "main_story/full/story_bright_snow_cn.jpg"
CLIENTS = {
    "简中": (
        SNOW_STORY,
        PLAYER_BOX,
        ["跳过对话", "主线在派对会场安装窃听器", "为了销毁在此进行交易的危险药物，三个间谍", "是否结束剧情观看？", "取消", "确认"],
    ),
    "繁中": (
        "affinity/story_playing_tw_1080p.jpg",
        "affinity/story_skip_dialog_tw_1080p.jpg",
        ["跳過對話", "在疲憊的一天結束後，使用", "取消", "確認"],
    ),
}


def _frame(name):
    frame = cv2.imdecode(np.fromfile(str(FIXTURES / name), np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None, name
    return frame


class _Game:
    """story → F2 (or its skip icon) → box → Enter (or 确认) → field."""

    def __init__(self, client="简中", now="story", f2=True, enter=True, box_texts=None):
        story, box, self.box_texts = CLIENTS[client]
        if box_texts is not None:
            self.box_texts = box_texts
        self.frames = {
            "story": _frame(story),
            "box": _frame(box),
            "field": _frame("steal/hud_covered_1208/cn_4k_c5_love_field.jpg"),
        }
        self.now, self.f2, self.enter = now, f2, enter
        self.events = []

    def key(self, key, after_sleep=0.0):
        self.events.append(key.upper())
        if key.upper() == "F2" and self.f2 and self.now == "story":
            self.now = "box"
        return True

    def send(self, code, _seconds):
        self.events.append("Enter" if code == 0x0D else code)
        if code == 0x0D and self.enter and self.now == "box":
            self.now = "field"
        return True

    def click(self, x, y, **_k):
        point = (round(x * 1920), round(y * 1080))
        self.events.append(point)
        if self.now == "story" and abs(point[0] - 1640) < 25 and point[1] < 120:
            self.now = "box"
        elif self.now == "box" and abs(point[0] - 1045) < 25 and abs(point[1] - 780) < 25:
            self.now = "field"


def _navigator(game):
    from src.tasks.BaseBD2Task import BaseBD2Task

    clock = [0.0]

    def sleep(seconds=0.0, *_a):
        clock[0] += max(float(seconds or 0.0), 0.05)

    def ocr(*, name="", **_k):
        if game.now != "box" or name not in ("跳过对话框", "首次卡带对话", "首次卡带确认"):
            return []
        return [
            SimpleNamespace(name=text, x=1000, y=760, width=90, height=40, confidence=0.99)
            for text in game.box_texts
        ]

    task = object.__new__(BaseBD2Task)
    task.name = "每周跑图"
    task.config = {"加载页面等待秒数": 45.0}
    task.vision_threshold_key = "跑图跑商识图阈值"
    task.info_set = lambda *_a, **_k: None
    task.log_info = mock.Mock()
    task.log_warning = mock.Mock()
    task.sleep = sleep
    task.capture_frame = lambda *_a: game.frames[game.now]
    task.ocr = ocr
    task.tap_escape = lambda after_sleep=0.0: game.events.append("esc") or True
    task.tap_key = game.key
    task._send_game_key = game.send
    task.operate_click = game.click
    task.close_open_npc_panel = lambda _why: True
    task.save_frame = lambda name, _frame: Path(f"{name}.png")
    task._handle_recent_cartridge_special_pages = lambda **_k: None
    navigator = Navigator(task, Vision(task))
    navigator._status = lambda *_a: None
    navigator.leave_field_battle_first = lambda *_a, **_k: None
    navigator._auto_moving = lambda _frame: False
    navigator.classify = lambda _frame=None: (
        ScreenState.SANDBOX if game.now == "field" else ScreenState.UNKNOWN
    )
    return navigator, clock


class FirstStoryOnEntryTest(unittest.TestCase):
    def enter(self, game):
        navigator, clock = _navigator(game)
        with (
            mock.patch("src.tasks.map_trade.navigator_sandbox.monotonic", lambda: clock[0]),
            mock.patch("src.tasks.map_trade.navigator_story.monotonic", lambda: clock[0]),
            mock.patch.object(story_skip, "step_clock", lambda: clock[0]),
        ):
            result = navigator._wait_for_story_sandbox(3)
        return navigator, result, clock[0]

    def test_the_old_icon_picture_misses_this_story(self):
        navigator, _clock = _navigator(_Game())
        frame = _frame(SNOW_STORY)
        spec = FIRST_CARD_SKIP_TEMPLATE
        self.assertFalse(navigator.vision.passes(navigator.vision.match(frame, spec), spec))
        self.assertEqual(story_skip.SKIP, story_skip.reading_of(frame).kind)

    def test_story_is_skipped_and_the_field_reached_both_clients(self):
        for client in CLIENTS:
            with self.subTest(client):
                game = _Game(client)
                navigator, result, seconds = self.enter(game)
                self.assertTrue(result.success, result.message)
                self.assertLess(seconds, 15.0)
                self.assertTrue(navigator.opening_story_skipped)
                self.assertNotIn("esc", game.events)  # Esc only cancels the box

    def test_f2_not_taken_then_the_skip_icon_is_clicked(self):
        game = _Game(f2=False, enter=False)
        _navigator_, result, _seconds = self.enter(game)
        self.assertTrue(result.success, result.message)
        self.assertEqual("F2", game.events[0])
        self.assertLess(abs(game.events[1][0] - 1640), 25)

    def test_box_already_open_with_a_spend_word_in_the_story_line(self):
        # 「使用」 in the story's own summary is no purchase.
        game = _Game("繁中", now="box")
        _navigator_, result, _seconds = self.enter(game)
        self.assertTrue(result.success, result.message)
        self.assertEqual("Enter", game.events[0])

    def test_a_box_that_spends_is_still_refused(self):
        game = _Game(now="box", box_texts=["是否消耗钻石购买该游戏卡", "取消", "确认"])
        navigator, result, _seconds = self.enter(game)
        self.assertFalse(result.success)
        self.assertEqual(FIRST_CARD_PAID_DIALOG_MESSAGE, result.message)
        self.assertEqual([], game.events)
        self.assertFalse(getattr(navigator, "opening_story_skipped", False))

    def test_plain_field_presses_nothing(self):
        game = _Game(now="field")
        _navigator_, result, _seconds = self.enter(game)
        self.assertTrue(result.success)
        self.assertEqual([], game.events)


class WayHomeThroughAStoryTest(unittest.TestCase):
    def test_story_or_its_box_is_confirmed_on_the_way_home(self):
        for client in CLIENTS:
            for now, keys in (("story", ["F2", "Enter"]), ("box", ["Enter"])):
                with self.subTest(client=client, now=now):
                    game = _Game(client, now=now)
                    navigator, _clock = _navigator(game)
                    self.assertTrue(navigator._closed_npc_panel_left_open())
                    self.assertEqual(keys, game.events)

    def test_another_box_with_the_same_keys_is_left_alone(self):
        game = _Game(now="box", box_texts=["是否消耗钻石", "取消", "确认"])
        navigator, _clock = _navigator(game)
        self.assertEqual("", navigator._skip_talk_dialog("回主页"))
        self.assertEqual([], game.events)


class CollectorTest(unittest.TestCase):
    """What the run says and does about such a cartridge."""

    CARDS = ("Q_cp1", "Q_cp2")

    def run_cards(self, *, story=True, entered=True, earlier=(), return_home=None, recover=True):
        events, warnings = [], []
        with tempfile.TemporaryDirectory() as temp_dir:
            progress = ProgressStore(
                Path(temp_dir) / "progress.json",
                lambda: datetime(2026, 12, 23, 22, tzinfo=UTC_PLUS_8),
            )
            progress.load()
            for card_id in earlier:
                progress.note_story_unfinished(card_id)
            task = SimpleNamespace(
                config={"卡带单步重试次数": 1},
                log_warning=lambda message, *_a, **_k: warnings.append(message),
                log_info=lambda *_a, **_k: None,
                info_set=lambda *_a: None,
                capture_frame=lambda: None,
                _frozen_watch=FrozenWatch(),
            )
            task.first_watch = task._frozen_watch
            navigator = SimpleNamespace(no_circle_frame=None)

            def select(card_id, **_k):
                events.append(card_id)
                navigator.opening_story_skipped = story
                return CollectionCardSelectionResult(
                    CollectionCardSelectionOutcome.ENTERED if entered else CollectionCardSelectionOutcome.FAILED,
                    NavigationResult(entered, ScreenState.SANDBOX, "" if entered else "入场确认超时"),
                )

            navigator.select_collection_card = select
            navigator.current_collection_target = lambda card: card.targets[0]
            navigator.prepare_collection_main_area = lambda *_a, **_k: NavigationResult(
                True, ScreenState.SANDBOX
            )
            navigator.return_home = return_home or (lambda: NavigationResult(True, ScreenState.HOME))
            collector = Collector(task, object(), navigator, progress)
            no_bar = SkillExecutionResult(False, message="未确认采集技能栏")
            collector._absorb_used_up = lambda **_k: None
            collector._ensure_search = lambda **_k: events.append("skill") or no_bar
            collector._use_actions = lambda *_a, **_k: no_bar
            collector._suppress_first = lambda *_a, **_k: no_bar
            with (
                mock.patch.object(
                    collector_module, "COLLECTABLE_CARDS", tuple(CARD_BY_ID[c] for c in self.CARDS)
                ),
                mock.patch("src.tasks.problem_report.note_skip", lambda *_a, **_k: None),
                mock.patch("src.tasks.problem_report.note_stuck", lambda *_a: None),
                mock.patch("src.tasks.recovery.recover_to_home", lambda *_a: events.append("recover") or recover),
            ):
                result = collector.run()
            self.remembered = progress.load().story_unfinished
        return result, events, warnings, task

    def check_reminder(self, result):
        self.assertFalse(result.success)
        self.assertTrue(player_fix.is_fix(result.message))
        said = player_fix.strip(result.message)
        self.assertTrue(said.startswith(f"{STORY_ONLY_STARTED}：角色卡1、角色卡2"), said)
        self.assertIn("这次没有跑图", said)
        self.assertIn("请先在游戏里通关剧情，并手动开启所有传送阵", said)
        self.assertNotIn("技能操作失败", said)
        self.assertEqual(list(self.CARDS), self.remembered)

    def test_story_played_the_card_is_not_run_and_the_player_is_told(self):
        # Leo 2026-12-24 「會跳過 但直接跳過跑圖:並提醒玩家」.
        for entered in (True, False):
            with self.subTest(entered=entered):
                result, events, _warnings, _task = self.run_cards(entered=entered)
                self.assertEqual(list(self.CARDS), events)  # each once, no skill looked for
                self.check_reminder(result)

    def test_a_later_run_without_the_story_still_says_it(self):
        # The story plays only once; the bar is still not there.
        result, events, _warnings, _task = self.run_cards(story=False, earlier=self.CARDS)
        self.assertEqual(1, events.count("Q_cp1"))
        self.check_reminder(result)

    def test_remembered_over_the_week_and_forgotten_once_a_map_is_done(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            now = [datetime(2026, 12, 23, 22, tzinfo=UTC_PLUS_8)]
            progress = ProgressStore(Path(temp_dir) / "progress.json", lambda: now[0])
            progress.load()
            progress.note_story_unfinished("Q_cp1")
            now[0] = datetime(2026, 12, 30, 22, tzinfo=UTC_PLUS_8)
            self.assertEqual(["Q_cp1"], progress.load().story_unfinished)
            progress._target_actions_ready = lambda *_a: True
            progress.mark_target("Q_cp1", CARD_BY_ID["Q_cp1"].targets[0].key)
            self.assertEqual([], progress.load().story_unfinished)

    def test_no_bar_without_a_story_is_reported_and_retried_as_before(self):
        result, events, _warnings, _task = self.run_cards(story=False)
        self.assertGreater(events.count("Q_cp1"), 1)
        self.assertNotIn(STORY_ONLY_STARTED, result.message)
        self.assertIn("未确认采集技能栏", result.message)

    def test_stuck_on_the_way_home_goes_on_with_the_next_card(self):
        def stuck():
            raise FrozenScreen("停了 20 秒没有往下走")

        result, events, warnings, task = self.run_cards(return_home=stuck)
        self.assertNotIn("skill", events)
        self.assertEqual(["Q_cp1", "recover", "Q_cp2", "recover"], events)
        self.assertIsNot(task.first_watch, task._frozen_watch)  # the fired watch starts over
        self.assertTrue(any("停了 20 秒" in w for w in warnings))
        self.assertNotIn("停止跑图", result.message)

    def test_stuck_and_no_general_way_home_stops_the_run(self):
        def stuck():
            raise FrozenScreen("停了 20 秒没有往下走")

        result, events, _warnings, _task = self.run_cards(return_home=stuck, recover=False)
        self.assertEqual(["Q_cp1", "recover"], events)
        self.assertIn("回不到主页", result.message)

    def test_item_over_its_time_is_not_caught(self):
        def over():
            raise ItemTooLong("超时")

        with self.assertRaises(ItemTooLong):
            self.run_cards(return_home=over)


if __name__ == "__main__":
    unittest.main()
