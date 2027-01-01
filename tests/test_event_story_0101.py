"""活动每日战斗: the event page's new 剧情 is watched before the battles (Leo
2027-01-01 「活動頁面如果有劇情 就把他點完 模式有點像好感度的」).

Pictures: Leo's own 4K 简中 (the badge on 「剧情」; Episode.01 watched, 02 ready,
03-06 locked), brought to 1080p, and the same two pages of the 繁中 client
(2K clone, 1080p): 「故事」 there, 「一般戰鬥」.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import event_story, run_report, story_skip
from src.tasks.claim_page import BACK_BUTTON_POINT, PAGE_TITLE_ROI, find_red_badges
from src.tasks.EventBattleTask import HUB_BUTTON_ROI, MODES, EventBattleTask, mode_name_in
from src.tasks.EventRewardTask import button_lit
from src.utils.game_text import to_tool_text
from tests.test_affinity_talk import box, real_reference_boxes

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "event_story"
HUB = "hub_badge_cn"
LIST = "list_ep2_ready_cn"
HUBS = (HUB, "hub_badge_tw")
LISTS = (LIST, "list_ep2_ready_tw")


def frame(name: str, size=(1920, 1080)):
    image = cv2.imread(str(FIXTURES / f"{name}.jpg"))
    return image if image.shape[1::-1] == size else cv2.resize(image, size, interpolation=cv2.INTER_AREA)


def reads(name: str, roi):
    found = real_reference_boxes(FIXTURES / f"{name}.jpg", roi)
    for item in found:
        item.name = to_tool_text(item.name, True)
    return found


def gamma(image, value: float):
    return cv2.LUT(image, np.array([((i / 255.0) ** value) * 255 for i in range(256)], np.uint8))


def without_badges(image, *places):
    image = image.copy()
    for x, y in places:
        image[y - 16 : y + 16, x - 16 : x + 16] = (60, 40, 30)
    return image


def hub_button(image, boxes):
    modes = [next((b for b in boxes if mode_name_in(b.name, mode)), None) for mode in MODES]
    return event_story.hub_story_button(image, boxes, modes)


class HubTest(unittest.TestCase):
    def test_badged_story_button(self):
        for name in HUBS:
            with self.subTest(name):
                x, y = hub_button(frame(name), reads(name, HUB_BUTTON_ROI))
                self.assertAlmostEqual(x, 490, delta=6)
                self.assertAlmostEqual(y, 958, delta=6)

    def test_sizes_and_brightness(self):
        boxes = reads(HUB, HUB_BUTTON_ROI)
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            self.assertIsNotNone(hub_button(frame(HUB, size), boxes), size)
        for value in (0.8, 1.25):
            self.assertIsNotNone(hub_button(gamma(frame(HUB), value), boxes), value)

    def test_name_unread_is_found_left_of_the_modes(self):
        boxes = [b for b in reads(HUB, HUB_BUTTON_ROI) if b.name not in event_story.STORY_NAMES]
        x, _y = hub_button(frame(HUB), boxes)
        self.assertAlmostEqual(x, 490, delta=12)

    def test_no_badge_is_nothing_to_watch(self):
        self.assertIsNone(hub_button(without_badges(frame(HUB), (521, 816)), reads(HUB, HUB_BUTTON_ROI)))

    def test_another_buttons_badge_does_not_count(self):
        image = frame(HUB)
        badge = image[800:832, 505:537].copy()
        image = without_badges(image, (521, 816))
        image[800:832, 693:725] = badge  # on 普通战斗
        self.assertIsNone(hub_button(image, reads(HUB, HUB_BUTTON_ROI)))

    def test_names_of_both_clients(self):
        image = frame(HUB)
        for name in ("剧情", to_tool_text("劇情", True), to_tool_text("故事", True)):
            self.assertIsNotNone(event_story.hub_story_button(image, [box(name, 470, 948, 40, 20)], []), name)


class ListTest(unittest.TestCase):
    def row(self, image, boxes):
        return event_story.ready_row(image, boxes, lambda b: button_lit(image, b))

    def test_title(self):
        for page in LISTS:
            self.assertTrue(event_story.is_list_title(reads(page, PAGE_TITLE_ROI)), page)
        for page in HUBS:
            self.assertFalse(event_story.is_list_title(reads(page, PAGE_TITLE_ROI)), page)
        self.assertTrue(event_story.is_list_title([box(to_tool_text("劇情", True) + "?")]))
        self.assertFalse(event_story.is_list_title([box("剧情游戏卡带")]))

    def test_the_ready_episode(self):
        for name in LISTS:
            with self.subTest(name):
                boxes = reads(name, event_story.ROWS_ROI)
                x, y = self.row(frame(name), boxes)
                self.assertAlmostEqual(x, 1682, delta=20)
                self.assertAlmostEqual(y, 286, delta=8)
                self.assertEqual(event_story.episode_at(boxes, y), 2)

    def test_badge_alone_and_lit_button_alone(self):
        boxes = reads(LIST, event_story.ROWS_ROI)
        no_words = [b for b in boxes if "查看" not in b.name]
        self.assertAlmostEqual(self.row(frame(LIST), no_words)[1], 286, delta=6)
        bare = without_badges(frame(LIST), (1766, 242))
        self.assertEqual(find_red_badges(bare, event_story.PLAY_BADGE_ROI), [])
        self.assertAlmostEqual(self.row(bare, boxes)[1], 286, delta=8)

    def test_locked_rows_are_never_pressed(self):
        # Episode.03 to 06: dark 「查看」, no badge.
        image = without_badges(frame(LIST), (1766, 242))
        locked = [b for b in reads(LIST, event_story.ROWS_ROI) if b.y > 340]
        locked += [box("查看", 1660, y, 44, 22) for y in (388, 500, 612, 724)]
        for value in (0.8, 1.0, 1.25):
            self.assertIsNone(self.row(gamma(image, value), locked), value)

    def test_sizes(self):
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            self.assertEqual(len(find_red_badges(frame(LIST, size), event_story.PLAY_BADGE_ROI)), 1, size)


class FlowTest(unittest.TestCase):
    """The whole walk on a scripted game: hub → list → stories → hub."""

    def make(self, episodes=3, rewards=True, start=True, skip=True, counts=True):
        task = object.__new__(EventBattleTask)
        game = SimpleNamespace(now="hub", left=episodes, done=0)
        task.game, task.clicks, task.logs = game, [], []
        task.config, task.info = {}, {}
        task.info_set = lambda key, value: task.info.__setitem__(key, value)
        task.log_info = task.log_warning = lambda text, **_k: task.logs.append(text)
        task.sleep = lambda *_a: None
        task._save_flow_diagnostic = lambda *_a: None
        task._save_reward_picture = lambda *_a: None
        task._quick_vision = lambda: None
        task.capture_frame = lambda *_a: np.full((1080, 1920, 3), 90, np.uint8)
        task.press_and_confirm = lambda label, press, confirmed, **_k: (press(), confirmed())[1]
        task._wait_for_hub = lambda timeout=0: game.now == "hub"
        task._story_list_open = lambda frame=None: game.now == "list"
        task._event_story_button = lambda: (490, 958) if game.left else None
        task._story_rows = 6

        def ready():
            task._story_rows = 6
            return ((1682, 286 + 112 * game.done), game.done + 1) if game.left else None

        def click(x, y, after_sleep=0):
            task.clicks.append((x, y))
            if (x, y) == (490, 958):
                game.now = "list"
            elif (x, y) == BACK_BUTTON_POINT and game.now == "list":
                game.now = "hub"
            elif x == 1682 and start:
                game.now = "story"

        def leave(*_a, **_k):
            if game.now != "story":
                return "none"
            if not skip:
                return "stuck"
            if counts:
                game.left, game.done = game.left - 1, game.done + 1
            game.now = "reward" if rewards else "list"
            return "left"

        def reward(frame=None):
            if game.now != "reward":
                return False
            game.now = "list"
            return True

        task._ready_episode, task._click_reference, task._close_story_reward = ready, click, reward
        task._reset_story()
        for patch in (
            mock.patch.object(story_skip, "leave_story", leave),
            mock.patch.object(event_story, "wait_for", lambda check, *_a, **_k: check()),
            mock.patch.object(event_story, "CHANGED_LOAD_SECONDS", 0.0),
            mock.patch.object(event_story.EventStoryMixin, "_poll", lambda _s, check, _t: check()),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        return task

    def notes(self):
        patch = mock.patch.object(run_report, "add_skip_note")
        self.addCleanup(patch.stop)
        return patch.start()

    def test_every_episode_then_back_to_the_event_page(self):
        for rewards in (True, False):
            with self.subTest(rewards=rewards):
                notes = self.notes()
                task = self.make(rewards=rewards)
                self.assertTrue(task._watch_event_stories())
                self.assertEqual(
                    task.clicks, [(490, 958), (1682, 286), (1682, 398), (1682, 510), BACK_BUTTON_POINT]
                )
                self.assertEqual((task._stories_seen, task.game.now), (3, "hub"))
                notes.assert_not_called()

    def test_once_a_run(self):
        task = self.make()
        task._watch_event_stories()
        task.game.left, task.clicks = 1, []
        self.assertTrue(task._watch_event_stories())
        self.assertEqual(task.clicks, [])

    def test_no_badge_presses_nothing(self):
        task = self.make(episodes=0)
        self.assertTrue(task._watch_event_stories())
        self.assertEqual(task.clicks, [])

    def test_switched_off(self):
        task = self.make()
        task.config[event_story.STORY_ON_KEY] = False
        self.assertTrue(task._watch_event_stories())
        self.assertEqual(task.clicks, [])

    def test_a_story_that_will_not_start_is_told_and_the_battles_go_on(self):
        notes, task = self.notes(), self.make(start=False)
        self.assertTrue(task._watch_event_stories())
        self.assertIn("没开始", notes.call_args[0][0])
        self.assertEqual(task.game.now, "hub")

    def test_an_episode_that_stays_new_is_not_watched_forever(self):
        notes, task = self.notes(), self.make(counts=False)
        self.assertTrue(task._watch_event_stories())
        self.assertIn("还是没算看完", notes.call_args[0][0])
        self.assertEqual(task.clicks.count((1682, 286)), 1)

    def test_a_story_that_cannot_be_left_goes_home_and_in_again(self):
        self.notes()
        task = self.make(skip=False)
        entered = []
        task._hub_unsure = False

        def enter():
            entered.append(task.game.now)
            task.game.now = "hub"
            return "ok"

        task._enter_hub = enter
        task._open_mode_from_hub = lambda mode: "ok"
        self.assertEqual(task._open_mode("普通战斗"), "ok")
        self.assertEqual(entered, ["hub", "story"])

    def test_a_reward_or_story_that_never_goes_away_ends(self):
        for what in ("reward", "story"):
            with self.subTest(what=what):
                notes, task = self.notes(), self.make()
                went = []
                if what == "reward":
                    task._close_story_reward = lambda frame=None: (
                        task.game.now == "reward" and not went.append(1)
                    )
                else:
                    leave = mock.patch.object(
                        story_skip, "leave_story", lambda *_a, **_k: went.append(1) or "left"
                    )
                    leave.start()
                    self.addCleanup(leave.stop)
                pictures = []
                task._save_flow_diagnostic = lambda *_a: pictures.append(_a)
                self.assertFalse(task._watch_event_stories())  # home and in again, then the battles
                self.assertLess(len(went), 20)
                self.assertEqual(len(pictures), 1)
                self.assertIn("没回到剧情页", notes.call_args[0][0])


class SettingTest(unittest.TestCase):
    def test_on_by_default_and_shown(self):
        from src.ui.shell.config_form import HINTS_KEPT, visible_keys

        task = EventBattleTask(executor=SimpleNamespace(scene=None), app=SimpleNamespace())
        self.assertIs(task.default_config[event_story.STORY_ON_KEY], True)
        task.config = dict(task.default_config)
        self.assertIn(event_story.STORY_ON_KEY, visible_keys(task))
        self.assertIn(event_story.STORY_ON_KEY, HINTS_KEPT["EventBattleTask"])


if __name__ == "__main__":
    unittest.main()
