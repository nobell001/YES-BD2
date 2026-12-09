"""亲密度：panel 故事 badge → watch the new episode (Leo 2026-12-03).

「好感度右上角的筆記自動閱讀」, 「觸發時間只有打開該角色有剛好看到筆記處有紅色驚嘆號
就把他解掉」.  Frames: 4K clone 繁中 2026-12-03 (diag/affinity-note-1203: 印鑑掠奪者
盧班希亞 and 奇蹟聖誕 馬莫尼勒 with the badge, Episode.02 not watched; 引退的傳奇
奧利維爾 故事 1/6 without one) and 2K clone 繁中 2026-11-25 (the story and its
「跳過對話」 box, diag/affinity-story-1125).
"""

from __future__ import annotations

import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks.affinity import screen, story
from src.tasks.claim_page import find_red_badges
from tests.test_affinity_talk import box, real_reference_boxes

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "affinity"
BADGED = ("story_panel_badge_tw_1080p", "story_panel_badge_red_dress_tw_1080p")
# 印鑑掠奪者 (2K clone 繁中 2026-12-09): the photo's red coat touches the badge.
ON_RED_ART = "story_panel_badge_on_red_art_tw_1080p"
# 海洋先鋒 6/6 watched; 沙漠之刺 with red art near the polaroid.
CLEAN = ("story_panel_watched_tw_1080p", "story_panel_red_art_tw_1080p")


def frame(name: str, size=(1920, 1080)):
    image = cv2.imread(str(FIXTURES / f"{name}.jpg"))
    if image.shape[1::-1] != size:
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    return image


def tool_boxes(name: str, roi):
    """OCR as the task sees it on the 繁中 client (traditional → its 简中 words)."""
    from src.utils.game_text import to_tool_text

    found = real_reference_boxes(FIXTURES / f"{name}.jpg", roi)
    for item in found:
        item.name = to_tool_text(item.name, True)
    return found


def text(boxes) -> str:
    return " ".join(b.name for b in boxes)


class PanelBadgeTest(unittest.TestCase):
    def test_badge_on_the_new_costumes(self):
        for name in BADGED:
            self.assertTrue(story.card_badge(frame(name)), name)

    def test_no_badge_on_watched_or_red_art(self):
        # The count is no cue and red art is no badge.
        for name in CLEAN:
            self.assertFalse(story.card_badge(frame(name)), name)

    def test_any_16_9_size(self):
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            self.assertTrue(story.card_badge(frame(BADGED[0], size)), size)
            self.assertFalse(story.card_badge(frame(CLEAN[0], size)), size)

    def test_darker_and_washed_out_screens(self):
        for gamma in (0.8, 1.25):
            table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], np.uint8)
            self.assertTrue(story.card_badge(cv2.LUT(frame(BADGED[1]), table)), gamma)
            self.assertFalse(story.card_badge(cv2.LUT(frame(CLEAN[1]), table)), gamma)

    def test_badge_touching_red_photo_art(self):
        # The coat and the badge made one red patch of 520 (badges are 80-400):
        # dropped as card art, the story left unwatched (#779 live test).
        image = frame(ON_RED_ART)
        self.assertFalse(find_red_badges(image, story.STORY_BADGE_ROI))  # the wide look alone misses it
        self.assertTrue(story.card_badge(image))
        for size in ((1280, 720), (2560, 1440), (3840, 2160)):
            self.assertTrue(story.card_badge(frame(ON_RED_ART, size)), size)
        for gamma in (0.8, 1.25):
            table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], np.uint8)
            self.assertTrue(story.card_badge(cv2.LUT(image, table)), gamma)

    def test_badge_square_alone_finds_the_known_badges_and_no_art(self):
        for name in BADGED + (ON_RED_ART,):
            self.assertTrue(find_red_badges(frame(name), story.STORY_BADGE_BOX), name)
        for name in CLEAN:
            self.assertFalse(find_red_badges(frame(name), story.STORY_BADGE_BOX), name)

    def test_no_frame(self):
        self.assertFalse(story.card_badge(None))
        self.assertEqual(story.popup_badges(None), [])


class PopupTest(unittest.TestCase):
    def test_badged_episode_row(self):
        (y,) = story.popup_badges(frame("story_popup_badge_tw_1080p"))
        self.assertAlmostEqual(y, 414, delta=4)

    def test_locked_rows_have_no_badge(self):
        # 奧利維爾 故事 1/6: Episode.02 waits for LV.3, its grey 播放 still reads.
        name = "story_popup_locked_tw_1080p"
        self.assertEqual(story.popup_badges(frame(name)), [])
        self.assertIn("播放", text(tool_boxes(name, story.POPUP_BADGE_ROI)))

    def test_play_point_on_the_badged_row_only(self):
        name = "story_popup_badge_tw_1080p"
        (y,) = story.popup_badges(frame(name))
        x, py = story.play_point(y, tool_boxes(name, story.POPUP_BADGE_ROI))
        self.assertLess(abs(x - 1185), 30)
        self.assertLess(abs(py - 433), 12)  # Episode.02, not the grey 03 at 523

    def test_play_point_without_a_read(self):
        self.assertEqual(story.play_point(414, []), (1185, 433))
        # A grey 播放 two rows down is not taken.
        self.assertEqual(story.play_point(414, [box("播放", 1165, 513, 40, 20)]), (1185, 433))

    def test_popup_title_both_clients(self):
        self.assertTrue(story.is_story_title(text(tool_boxes("story_popup_badge_tw_1080p", story.STORY_TITLE_ROI))))
        self.assertFalse(story.is_story_title(text(tool_boxes(BADGED[0], story.STORY_TITLE_ROI))))
        self.assertFalse(story.is_story_title(text(tool_boxes("story_playing_tw_1080p", story.STORY_TITLE_ROI))))
        self.assertTrue(story.is_story_title("剧情"))  # 简中 (剧情6/6 on the 简中 panel)

    def test_skip_dialog_both_clients(self):
        boxes = tool_boxes("story_skip_dialog_tw_1080p", story.SKIP_DIALOG_ROI)
        self.assertTrue(story.is_skip_dialog(text(boxes)))
        self.assertTrue(any("确认" in b.name for b in boxes))
        self.assertFalse(story.is_skip_dialog(text(tool_boxes("story_playing_tw_1080p", story.SKIP_DIALOG_ROI))))
        self.assertTrue(story.is_skip_dialog("跳过对话"))


class RewardTest(unittest.TestCase):
    """First watch (4K clone 2026-12-04): 「REWARD / 獲得1種」 + 钻石 80 over the
    popup, whose 「故事」 title still shows: read before the popup."""

    def reads(self, name):
        title = text(tool_boxes(name, story.REWARD_ROI))
        line = text(tool_boxes(name, story.REWARD_LINE_ROI))
        return story.is_reward(title, line)

    def test_reward_banner_over_the_popup(self):
        name = "story_reward_tw_1080p"
        self.assertTrue(self.reads(name))
        self.assertTrue(story.is_story_title(text(tool_boxes(name, story.STORY_TITLE_ROI))))

    def test_no_reward_on_popup_panel_or_story(self):
        for name in ("story_popup_badge_tw_1080p", BADGED[0], "story_playing_tw_1080p", "story_skip_dialog_tw_1080p"):
            self.assertFalse(self.reads(name), name)

    def test_words_of_both_clients(self):
        self.assertTrue(story.is_reward("REWARD 获得1种", ""))
        self.assertTrue(story.is_reward("", "点击画面将回到上一个画面。"))
        self.assertFalse(story.is_reward("Episode.01 卡尔塔市最佳车手 80", "送礼 谈心 快速谈心"))


class FakeTask:
    """The parts of AffinityTalkTask the story code uses, on a scripted screen."""

    def __new__(cls, screens):
        from src.tasks.AffinityTalkTask import AffinityTalkTask

        task = AffinityTalkTask.__new__(AffinityTalkTask)
        task.screens = screens  # state name, moved by the presses below
        task.sent, task.clicks, task.logs, task.notes = [], [], [], []
        task.info_set = lambda *a, **k: None
        task.info_add = lambda *a, **k: None
        task.log_info = task.logs.append
        task.log_warning = task.logs.append
        task.sleep = lambda s: None
        task._save_flow_diagnostic = lambda *a, **k: None
        task.capture_frame = lambda: task.screens["now"]
        task._poll = lambda check, seconds: check()
        task.press_and_confirm = lambda label, press, confirmed, **k: (press(), confirmed())[1]
        task._close_reward = lambda *a: False
        task._roi_boxes = lambda *a: []
        task._reference_boxes = lambda *a: []
        task._story_popup_open = lambda frame=None: task.screens["now"] == "popup"
        task._skip_dialog = lambda frame=None: (
            box("确认", 1030, 770, 30, 20) if task.screens["now"] == "skip" else None
        )
        return task


class WatchFlowTest(unittest.TestCase):
    def setUp(self):
        self.badge = {"panel": True, "popup": [414]}
        self.reward = False
        for patch in (
            unittest.mock.patch.object(story, "card_badge", side_effect=lambda f: f == "panel" and self.badge["panel"]),
            unittest.mock.patch.object(story, "popup_badges", side_effect=lambda f: self.badge["popup"]),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def flow_task(self, enter_works=True, f2_works=True):
        screens = {"now": "panel"}
        task = FakeTask(screens)
        detail = screen.Detail("印鉴掠夺者", "卢班希亚", 5, (0, 15), 1, False)

        def click(x, y, after_sleep=0.0):
            task.clicks.append((x, y))
            now = screens["now"]
            if now == "panel" and (x, y) == story.STORY_CARD_POINT:
                screens["now"] = "popup"
            elif now == "popup" and (x, y) == story.play_point(414, []):
                screens["now"] = "story"
            elif now == "story" and (x, y) == story.SKIP_BUTTON_POINT:
                screens["now"] = "skip"
            elif now == "skip":
                screens["now"] = "popup"
                self.badge.update(panel=False, popup=[])

        def key(code, seconds):
            task.sent.append(code)
            now = screens["now"]
            if code == 0x71 and now == "story" and f2_works:
                screens["now"] = "skip"
            elif code == 0x0D and now == "skip" and enter_works:
                screens["now"] = "reward" if self.reward else "popup"
                self.badge.update(panel=False, popup=[])
            return True

        def escape(after_sleep=0.0):
            task.sent.append(0x1B)
            if screens["now"] == "reward":
                screens["now"] = "popup"
            elif screens["now"] == "popup":
                screens["now"] = "panel"
            return True

        task._click_reference = click
        task._send_game_key = key
        task.tap_escape = escape
        task._read_detail = lambda key=None, frame=None: detail if screens["now"] == "panel" else None
        task._settled_detail = lambda key, label: detail
        task._story_reward = lambda frame: [] if frame == "reward" else None
        task._save_reward_picture = lambda frame: task.notes.append("reward picture")
        # The popup's title still shows under the reward banner.
        task._story_popup_open = lambda frame=None: (screens["now"] if frame is None else frame) in ("popup", "reward")
        return task, detail

    def test_badged_panel_watches_the_new_episode_by_keys(self):
        task, detail = self.flow_task()
        card = screen.Card("印鉴掠夺者", "卢班希亚", 5, (572, 690))
        self.assertIs(task._read_new_story(card, detail), detail)
        self.assertEqual(task.clicks, [story.STORY_CARD_POINT, (1185, 433)])
        self.assertEqual(task.sent, [0x71, 0x0D, 0x1B])  # F2, Enter, Esc
        self.assertEqual(task.screens["now"], "panel")

    def test_first_watch_reward_is_closed_before_leaving(self):
        # Live 12-04: the banner took the popup's Esc; the ✕ then closed the popup.
        self.reward = True
        task, detail = self.flow_task()
        card = screen.Card("印鉴掠夺者", "卢班希亚", 5, (572, 690))
        self.assertIs(task._read_new_story(card, detail), detail)
        self.assertEqual(task.sent, [0x71, 0x0D, 0x1B, 0x1B])  # F2, Enter, Esc reward, Esc popup
        self.assertNotIn(story.STORY_CLOSE_POINT, task.clicks)
        self.assertEqual(task.notes, ["reward picture"])
        self.assertTrue(any("奖励弹窗" in line for line in task.logs))
        self.assertEqual(task.screens["now"], "panel")

    def test_mouse_when_keys_do_nothing(self):
        task, detail = self.flow_task(enter_works=False, f2_works=False)
        patch = unittest.mock.patch.object(story, "SKIP_DIALOG_SECONDS", 0.0)
        patch.start()
        self.addCleanup(patch.stop)
        card = screen.Card("印鉴掠夺者", "卢班希亚", 5, (572, 690))
        task._read_new_story(card, detail)
        self.assertIn(story.SKIP_BUTTON_POINT, task.clicks)
        self.assertIn((1045, 780), task.clicks)  # 确认 on the skip box
        self.assertEqual(task.screens["now"], "panel")

    def test_no_badge_no_press(self):
        task, detail = self.flow_task()
        self.badge["panel"] = False
        card = screen.Card("海洋先锋", "卢班希亚", 20, (804, 480))
        self.assertIs(task._read_new_story(card, detail), detail)
        self.assertEqual((task.clicks, task.sent), ([], []))

    def test_popup_without_a_badged_row_is_told_not_failed(self):
        from src.tasks import run_report

        task, detail = self.flow_task()
        self.badge["popup"] = []
        card = screen.Card("印鉴掠夺者", "卢班希亚", 5, (572, 690))
        with unittest.mock.patch.object(run_report, "add_current_note") as note:
            self.assertIs(task._read_new_story(card, detail), detail)
        self.assertIn("新故事没看成", note.call_args[0][0])
        self.assertEqual(task.screens["now"], "panel")

    def test_open_card_reads_the_story_before_the_talk(self):
        task, detail = self.flow_task()
        card = screen.Card("印鉴掠夺者", "卢班希亚", 5, (572, 690))
        task._scrolled = 0
        task._grid_cards = lambda: [card]
        task._unowned_toast = lambda: False
        clicks = []
        task._click_reference = lambda x, y, after_sleep=0.0: clicks.append((x, y))
        task._settled_detail = lambda key, label: detail
        with unittest.mock.patch.object(type(task), "_read_new_story", return_value=detail) as read:
            self.assertIs(task._open_card(card), detail)
        read.assert_called_once_with(card, detail)


class AfterTalkTest(unittest.TestCase):
    """Leo's 4K clone 2026-12-08 (简中, v0.5.33): 印鉴掠夺者 LV9→10 and 奇迹圣诞
    LV6→7 talked, the level up opened the next episode, its badge stayed on
    the panel (「談心完後沒有點畫面右上方的故事」).  The panel is looked at
    again after each talk."""

    setUp = WatchFlowTest.setUp
    flow_task = WatchFlowTest.flow_task

    def talk_task(self, level_before=9, level_after=10, badge_after=True, settled=True):
        from src.tasks.affinity import record

        task, _detail = self.flow_task()
        self.badge["panel"] = False  # none when the panel opens
        before = screen.Detail("印鉴掠夺者", "卢班希亚", level_before, (4, 15), 1, False)
        after = screen.Detail("印鉴掠夺者", "卢班希亚", level_after, (5, 15), 0, False)
        task._record = record.TalkRecord()
        task._today = "2026-12-08"
        task.waits, task.back = [], []
        task._open_card = lambda card: before

        def talk_once(card, first_answer):
            self.badge["panel"] = badge_after
            self.badge["popup"] = [414] if badge_after else []
            return True

        poll = task._poll
        task._poll = lambda check, seconds: task.waits.append(seconds) or poll(check, seconds)
        task._talk_once = talk_once
        task._settled_detail = lambda key, label: after if settled else None
        task._read_detail = lambda key=None, frame=None: after if task.screens["now"] == "panel" else None
        task._back_to_list = lambda: task.back.append(task.screens["now"]) or True
        patch = unittest.mock.patch.object(record, "save", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        return task

    card = screen.Card("印鉴掠夺者", "卢班希亚", 9, (572, 690))

    def test_level_up_badge_is_watched_before_leaving(self):
        task = self.talk_task()
        self.assertEqual(task._daily_talk(self.card), "talked")
        self.assertEqual(task.clicks, [story.STORY_CARD_POINT, (1185, 433)])
        self.assertEqual(task.sent, [0x71, 0x0D, 0x1B])  # F2, Enter, Esc
        self.assertEqual(task.back, ["panel"])  # back to the list from the panel
        self.assertTrue(any("故事有红色惊叹号" in line for line in task.logs))

    def test_badge_without_a_level_up_is_watched_too(self):
        task = self.talk_task(level_before=9, level_after=9)
        self.assertEqual(task._daily_talk(self.card), "talked")
        self.assertIn(story.STORY_CARD_POINT, task.clicks)
        self.assertNotIn(story.AFTER_LEVEL_UP_SECONDS, task.waits)  # no wait without a level up

    def test_no_badge_no_press_and_no_wait(self):
        task = self.talk_task(level_after=9, badge_after=False)
        self.assertEqual(task._daily_talk(self.card), "talked")
        self.assertEqual((task.clicks, task.sent, task.waits), ([], [], []))  # 0 s extra

    def test_level_up_without_a_badge_waits_a_moment_only(self):
        task = self.talk_task(badge_after=False)
        self.assertEqual(task._daily_talk(self.card), "talked")
        self.assertEqual(task.waits, [story.AFTER_LEVEL_UP_SECONDS])
        self.assertEqual((task.clicks, task.sent), ([], []))

    def test_unsettled_numbers_still_look_at_the_panel(self):
        task = self.talk_task(settled=False)
        self.assertEqual(task._daily_talk(self.card), "talked")
        self.assertIn(story.STORY_CARD_POINT, task.clicks)

    def test_lv20_finish_looks_after_its_talks(self):
        task = self.talk_task(level_before=20, level_after=20)
        full = screen.Detail("印鉴掠夺者", "卢班希亚", 20, (15, 15), None, False)
        task._open_card = lambda card: screen.Detail("印鉴掠夺者", "卢班希亚", 20, (14, 15), None, False)
        task._settled_detail = lambda key, label: full
        self.assertEqual(task._finish_costume(self.card), "")
        self.assertIn(story.STORY_CARD_POINT, task.clicks)
        self.assertIn("印鉴掠夺者/卢班希亚", task._record.done)


if __name__ == "__main__":
    unittest.main()
