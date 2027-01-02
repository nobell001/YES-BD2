"""推主线 (Leo 2026-11-06): which screen is which, and what each gets.

Pictures are parts of Leo's 4K recording (2560x1440 game, 繁中), scaled to
1080p and pasted back where they were on a black frame."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import MainStoryTask as story
from src.tasks.main_story import borrow, screen
from src.tasks.main_story.screen import Kind

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "main_story"


def frame_with(name: str, at: tuple[int, int]) -> np.ndarray:
    frame = np.zeros((1080, 1920, 3), np.uint8)
    part = cv2.imread(str(FIXTURES / name))
    x, y = at
    frame[y : y + part.shape[0], x : x + part.shape[1]] = part
    return frame


def box(name, x, y, w=80, h=30):
    return SimpleNamespace(name=name, x=x, y=y, width=w, height=h)


BLACK = np.zeros((1080, 1920, 3), np.uint8)


class PicturesTest(unittest.TestCase):
    def test_story_row_is_skip(self):
        reading = screen.read_pictures(frame_with("story_row_043.jpg", (1450, 0)))
        self.assertEqual(Kind.SKIP, reading.kind)
        x, y = reading.point
        self.assertLess(abs(x - 1640), 15)  # the skip icon, over its F2 cap

    def test_story_row_on_bright_maps(self):
        """A player 2026-11-09: 「地图有点亮的那种」 story frames were not known.
        Live 4K looks (snow, a pale sky, a gold hall): the white-only icon reads
        0.39-0.54 there, under SKIP_MIN; the caps' dark letters still tell it."""
        for name in (
            "story_row_bright_snow.jpg",
            "story_row_bright_snow2.jpg",
            "story_row_bright_pale.jpg",
            "story_row_bright_gold.jpg",
        ):
            frame = frame_with(name, (1450, 0))
            frame[170:, :] = 230  # the bright map goes on below
            self.assertLess(screen.skip_icon(frame)[0], screen.SKIP_MIN, name)  # the old cue alone missed it
            reading = screen.read_pictures(frame)
            self.assertIsNotNone(reading, name)
            self.assertEqual(Kind.SKIP, reading.kind, name)
            x, y = reading.point
            self.assertLess(abs(x - 1640), 15, name)
            self.assertLess(abs(y - 60), 15, name)

    def test_caps_letters_are_not_seen_without_the_row(self):
        for frame in (frame_with("field_top_020.jpg", (1450, 0)), BLACK, np.full((1080, 1920, 3), 235, np.uint8)):
            self.assertLess(screen.skip_keys(frame)[0], screen.SKIP_KEYS_MIN)

    def test_f1_or_f3_read_when_f2_is_lost(self):
        frame = np.full((1080, 1920, 3), 235, np.uint8)
        for cap, x in (("F1", 1505), ("F3", 1745)):
            reading = screen.read(frame, [box(cap, x, 95, 26, 20)])
            self.assertEqual(Kind.SKIP, reading.kind, cap)
            self.assertLess(abs(reading.point[0] - 1640), 15, cap)

    def test_skip_dialog_tall_and_short(self):
        for name, confirm_y in (("skip_dialog_tall_046.jpg", 780), ("skip_dialog_short_262.jpg", 628)):
            reading = screen.read_pictures(frame_with(name, (700, 560)))
            self.assertEqual(Kind.SKIP_DIALOG, reading.kind, name)
            self.assertLess(abs(reading.point[1] - confirm_y), 15, name)
            self.assertLess(abs(reading.point[0] - 1045), 15, name)

    def test_battle_pill_but_not_the_result_pill(self):
        self.assertEqual(Kind.BATTLE, screen.read_pictures(frame_with("battle_pill_268.jpg", (1550, 930))).kind)
        self.assertIsNone(screen.read_pictures(frame_with("result_pill_289.jpg", (1550, 930))))

    def test_field_tells_nothing_by_pictures_alone(self):
        self.assertIsNone(screen.read_pictures(frame_with("field_top_020.jpg", (1450, 0))))
        self.assertIsNone(screen.read_pictures(BLACK))

    def test_quick_pill_picture_when_its_text_is_not_read(self):
        frame = frame_with("field_quest_007.jpg", (1500, 110))
        reading = screen.read(frame, [])
        self.assertEqual(Kind.QUICK, reading.kind)
        x, y = reading.point
        self.assertLess(abs(y - 208), 15)


class QuestEPictureTest(unittest.TestCase):
    def test_e_cap_alone_is_the_guide(self):
        frame = BLACK.copy()
        frame[100:200, 1500:1900] = (120, 80, 140)
        cap = cv2.imread(str(screen.DATA / "quest_e.png"))
        frame[154:176, 1553:1573] = cap
        reading = screen.read(frame, [])
        self.assertEqual(Kind.GUIDE, reading.kind)
        x, y = reading.point
        self.assertLess(abs(x - 1633), 15)  # the quest line's text, right of the cap
        self.assertLess(abs(y - 165), 15)

    def test_no_cap_is_not_the_guide(self):
        self.assertEqual(Kind.OTHER, screen.read(BLACK, []).kind)

    def test_ocr_alone_still_is_the_guide(self):
        reading = screen.read(BLACK, [box("主線", 1640, 130)])
        self.assertEqual(Kind.GUIDE, reading.kind)
        self.assertEqual(screen.QUEST_LINE_POINT, reading.point)

    def test_e_then_e_then_the_quest_line(self):
        self.assertEqual((("e",), ("e",), ("click",)), story.LADDERS[Kind.GUIDE])


class PromptTest(unittest.TestCase):
    def test_both_samples_by_picture_come_before_quick(self):
        for name, gold in (("prompt_live.jpg", (1008, 402)), ("prompt2_live.jpg", (942, 346))):
            reading = screen.read(live(name), [box("快速進行任務", 1650, 195)])
            self.assertEqual(Kind.PROMPT, reading.kind, name)
            self.assertEqual(Kind.PROMPT, reading.kind, name)

    def test_any_npc_name_prompt_is_no_prompt(self):
        boxes = [box("F", 1030, 340, 18, 24), box("华特波尔长老", 1120, 335, 170, 28)]
        self.assertNotEqual(Kind.PROMPT, screen.read(live("npc_prompt_cn_live.jpg"), boxes).kind)

    def test_read_f_with_gold_beside_it(self):
        frame = live("prompt_live.jpg")
        frame[380:425, 990:1030] = frame[380:425, 990:1030]
        boxes = [box("F", 945, 390, 18, 24), box("聆聽口信", 1035, 388, 110, 28)]
        self.assertEqual("F 和金色图标", screen.prompt_point(frame, boxes)[1])

    def test_key_cap_with_another_gold_icon(self):
        # 第15章 「接受血刻印」: a gold box with a tick, not the diamond.
        frame = live("prompt3_cn_live.jpg")
        frame[855:915, 1385:1440] = 40  # no ❗ on the F button: the pill alone
        reading = screen.read(frame, [box("进行快速探索", 1650, 195)])
        self.assertEqual(Kind.PROMPT, reading.kind)
        self.assertLess(abs(reading.point[1] - 354), 15)

    def test_teleport_glow_behind_an_npc_name_is_no_prompt(self):
        frame = live("npc_prompt_glow_live.jpg")
        boxes = [box("F", 924, 326, 18, 24), box("好奇青年", 975, 324, 100, 28)]
        self.assertIsNone(screen.prompt_point(frame, boxes))

    def test_bang_on_the_f_button_alone(self):
        boxes = [box("进行快速探索", 1650, 195)]
        reading = screen.read(live("f_button_bang_live.jpg"), boxes)
        self.assertEqual(Kind.PROMPT, reading.kind)
        self.assertEqual(screen.F_BUTTON_POINT, reading.point)

    def test_speech_icon_on_the_f_button_is_no_prompt(self):
        self.assertIsNone(screen.prompt_point(live("npc_prompt_cn_live.jpg"), []))

    def test_no_action_word_is_stored(self):
        source = Path(screen.__file__).read_text(encoding="utf-8")
        code = [line for line in source.splitlines() if not line.lstrip().startswith("#")]
        self.assertNotIn("審問", "".join(code))

    def test_the_banner_alone_is_no_prompt(self):
        self.assertNotEqual(Kind.PROMPT, screen.read(BLACK, [box("已完成自動移動。", 870, 230)]).kind)

    def test_hud_f_button_is_no_prompt(self):
        boxes = [box("F", 1400, 930, 18, 24), box("SPACE", 1660, 960)]
        self.assertNotEqual(Kind.PROMPT, screen.read(BLACK, boxes).kind)

    def test_f_alone_or_far_text_is_no_prompt(self):
        self.assertNotEqual(Kind.PROMPT, screen.read(BLACK, [box("F", 945, 390, 18, 24)]).kind)
        far = [box("F", 945, 390, 18, 24), box("聆聽口信", 1200, 388, 110, 28)]
        self.assertNotEqual(Kind.PROMPT, screen.read(BLACK, far).kind)

    def test_ladders(self):
        self.assertEqual((("f",), ("f",), ("click",)), story.LADDERS[Kind.PROMPT])
        self.assertEqual((("click",), ("click",)), story.LADDERS[Kind.QUICK])


def live(name: str) -> np.ndarray:
    return cv2.imread(str(FIXTURES / name))


class DifficultySwitchTest(unittest.TestCase):
    """Real frames: 困難 cleared, the 冒險指南 book, then the shelf."""

    def test_book_by_its_button_picture_alone(self):
        reading = screen.read(live("book_live.jpg"), [])
        self.assertEqual(Kind.BOOK, reading.kind)
        self.assertLess(abs(reading.point[0] - 1650), 20)

    def test_book_by_text_alone(self):
        self.assertEqual(Kind.BOOK, screen.read(BLACK, [box("冒險指南", 960, 180)]).kind)
        go = box("前往遊戲卡帶收藏集", 1540, 975, 260, 30)
        self.assertEqual(Kind.BOOK, screen.read(BLACK, [go]).kind)

    def test_space_or_enter_is_no_field_on_the_book(self):
        boxes = [box("冒險指南", 960, 180), box("SPACE OR ENTER", 1600, 1030)]
        self.assertEqual(Kind.BOOK, screen.read(live("book_live.jpg"), boxes).kind)

    def test_book_all_done_only_with_three_done_and_nothing_next(self):
        done = [box("普通", 900, 410), box("完成", 900, 440), box("困難", 900, 500), box("完成", 900, 530)]
        frame = live("book_live.jpg")
        next_up = screen.read(frame, [*done, box("超困難", 900, 590), box("可進行", 900, 620)])
        self.assertNotEqual(screen.ALL_DONE, next_up.why)
        finished = screen.read(frame, [*done, box("超困難", 900, 590), box("完成", 900, 620)])
        self.assertEqual(screen.ALL_DONE, finished.why)

    def test_book_short_of_three_goes_on(self):
        self.assertNotEqual(screen.ALL_DONE, screen.read(live("book_live.jpg"), [box("完成", 900, 440)]).why)

    def test_shelf_presses_the_playing_cartridge_by_picture(self):
        reading = screen.read(live("shelf_live.jpg"), [])
        self.assertEqual(Kind.SHELF, reading.kind)
        x, y = reading.point
        self.assertLess(abs(x - 828), 30)
        self.assertLess(abs(y - 270), 30)

    def test_shelf_gold_bar_alone_finds_the_cartridge(self):
        frame = live("shelf_live.jpg")
        frame[270:320, 780:880] = 60  # the 遊戲中 label gone
        x, y = screen.playing_point(frame, [])
        self.assertLess(abs(x - 828), 15)
        self.assertLess(abs(y - 270), 15)

    def test_shelf_title_as_read_live(self):
        self.assertEqual(Kind.SHELF, screen.read(BLACK, [box("遊戲卡带收藏集？", 240, 35, 210, 30)]).kind)

    def test_shelf_by_text_with_the_playing_label_read(self):
        boxes = [box("遊戲卡帶收藏集", 240, 35, 210, 30), box("遊戲中", 800, 285, 60, 28)]
        reading = screen.read(BLACK, boxes)
        self.assertEqual(Kind.SHELF, reading.kind)
        self.assertLess(abs(reading.point[0] - 828), 30)

    def test_shelf_without_the_playing_label_has_no_point(self):
        reading = screen.read(BLACK, [box("遊戲卡帶收藏集", 240, 35, 210, 30)])
        self.assertEqual(Kind.SHELF, reading.kind)
        self.assertIsNone(reading.point)

    def test_ladders_have_a_second_way(self):
        self.assertEqual(3, len(story.LADDERS[Kind.BOOK]))
        self.assertEqual(("click",), story.LADDERS[Kind.SHELF][0])


class DialogTest(unittest.TestCase):
    def test_story_line_without_the_f2_row(self):
        self.assertEqual(Kind.DIALOG, screen.read_pictures(live("dialog_live.jpg")).kind)

    def test_f2_row_still_comes_first(self):
        frame = live("dialog_live.jpg")
        row = frame_with("story_row_043.jpg", (1450, 0))
        frame[0:170, 1450:1900] = row[0:170, 1450:1900]
        self.assertEqual(Kind.SKIP, screen.read_pictures(frame).kind)

    def test_cream_bubble_by_its_chevron(self):
        reading = screen.read_pictures(live("bubble_live.jpg"))
        self.assertEqual(Kind.DIALOG, reading.kind)
        self.assertLess(abs(reading.point[0] - 1291), 15)
        self.assertLess(abs(reading.point[1] - 447), 15)

    def test_band_by_text_alone(self):
        frame = live("dialog_live.jpg")
        frame[985:1020, 930:990] = 0  # no chevron yet: the line is still typing
        boxes = [box("威廉明娜", 900, 855, 120, 30), box("就算這個判斷的結果，是背叛了自己的信念", 570, 900, 780, 32)]
        self.assertEqual(Kind.DIALOG, screen.read(frame, boxes).kind)

    def test_bubble_by_text_on_cream(self):
        frame = live("bubble_live.jpg")
        frame[432:462, 1276:1306] = (225, 232, 238)  # no chevron yet
        boxes = [box("莎赫拉查德", 745, 322, 120, 28), box("…沒辦法，我沒辦法確認內部的狀態。", 745, 358, 390, 30)]
        self.assertEqual(Kind.DIALOG, screen.read(frame, boxes).kind)

    def test_name_and_line_on_a_field_are_no_dialog(self):
        boxes = [box("莎赫拉查德", 745, 322, 120, 28), box("…沒辦法，我沒辦法確認內部的狀態。", 745, 358, 390, 30)]
        self.assertNotEqual(Kind.DIALOG, screen.read(live("prompt_live.jpg"), boxes).kind)

    def test_presses_and_their_second_ways(self):
        self.assertEqual((("key", story.ENTER), ("key", story.SPACE), ("click",)), story.LADDERS[Kind.DIALOG])

    def test_other_keeps_its_ladder(self):
        self.assertEqual((("key", story.ENTER), ("key", story.ENTER), ("key", story.SPACE)), story.LADDERS[Kind.OTHER])


class SimplifiedQuickTest(unittest.TestCase):
    def test_pill_by_its_picture(self):
        self.assertEqual(Kind.QUICK, screen.read(live("npc_prompt_cn_live.jpg"), []).kind)

    def test_pill_by_its_words(self):
        self.assertEqual(Kind.QUICK, screen.read(BLACK, [box("进行快速探索", 1650, 195)]).kind)

    def test_step_list_words(self):
        for word in ("前往当前探索", "当前战斗力", "推荐战斗力"):
            boxes = [box(word, 200, 1000), box("自动进行", 1620, 1000)]
            self.assertEqual(Kind.LIST_AUTO, screen.read(BLACK, boxes).kind, word)

    def test_ask_goes_on(self):
        boxes = [box("进行快速探索", 900, 290, 120, 26), box("立刻前往", 1000, 410, 100, 28), box("取消", 790, 410, 60, 28)]
        reading = screen.read(live("quick_ask_cn_live.jpg"), boxes)
        self.assertEqual(Kind.QUICK_ASK, reading.kind)
        self.assertEqual((1050, 424), reading.point)

    def test_falling_snow_is_not_walking(self):
        before = live("npc_prompt_cn_live.jpg")
        after = before.copy()
        rng = np.random.default_rng(1)
        for _flake in range(100):
            x, y = int(rng.integers(0, 1900)), int(rng.integers(100, 1000))
            after[y : y + 6, x : x + 6] = 255
        self.assertFalse(screen.party_walking(before, after))


class HomeTest(unittest.TestCase):
    def test_two_groups_in_either_language(self):
        self.assertTrue(screen.home_seen([box("我的小屋", 20, 170), box("街機遊戲", 20, 300)]))
        self.assertTrue(screen.home_seen([box("格鲁TALK", 20, 240), box("抽抽乐", 1800, 800)]))

    def test_one_group_is_not_home(self):
        self.assertFalse(screen.home_seen([box("我的小屋", 20, 170)]))
        self.assertFalse(screen.home_seen([]))


class BothLanguagesTest(unittest.TestCase):
    def test_simplified_words_read_the_same_screens(self):
        cases = (
            (Kind.QUICK, [box("快速进行任务", 1650, 195)]),
            (Kind.LIST_AUTO, [box("前往当前任务", 190, 995), box("自动进行", 1620, 1000)]),
            (Kind.LIST_BATTLE, [box("可获得的奖励", 1200, 790), box("战斗", 1640, 1000)]),
            (Kind.REWARD, [box("点击画面将回到上一个画面", 700, 980)]),
            (Kind.BOOK, [box("冒险指南", 960, 180)]),
            (Kind.BOOK, [box("前往游戏卡带珍藏集", 1540, 975, 260, 30)]),
            (Kind.SHELF, [box("游戏卡带珍藏集", 240, 35, 210, 30)]),
            (Kind.GUIDE, [box("主线", 1640, 130)]),
            (Kind.WALKING, [box("自动移动中", 900, 200)]),
            (Kind.BATTLE, [box("自动战斗中", 60, 980)]),
            (Kind.SKIP_DIALOG, [box("跳过对话", 900, 300)]),
        )
        for kind, boxes in cases:
            self.assertEqual(kind, screen.read(BLACK, boxes).kind, boxes[0].name)


class WalkStuckTest(unittest.TestCase):
    def test_banner_gives_the_cancel_point_under_it(self):
        reading = screen.read(BLACK, [box("自動移動中：主線任務", 860, 898, 200, 30)])
        self.assertEqual(Kind.WALKING, reading.kind)
        self.assertLess(abs(reading.point[1] - 985), 15)

    def test_a_pan_is_walking(self):
        frame = live("walking_stuck_live.jpg")
        self.assertTrue(screen.party_walking(frame, np.roll(frame, 40, axis=1)))

    def test_a_scrolling_minimap_alone_is_walking(self):
        before = live("walking_stuck_live.jpg")
        after = before.copy()
        after[105:237, 140:272] = np.roll(after[105:237, 140:272], 25, axis=0)
        self.assertTrue(screen.party_walking(before, after))

    def test_a_trap_and_the_marquee_are_not_walking(self):
        before = live("walking_stuck_live.jpg")
        after = before.copy()
        after[350:600, 750:1250] = 255 - after[350:600, 750:1250]  # magic circle
        after[120:200, 1540:1880] = np.roll(after[120:200, 1540:1880], 60, axis=1)  # marquee
        self.assertFalse(screen.party_walking(before, after))

    def test_a_still_frame_is_not_walking(self):
        frame = live("walking_stuck_live.jpg")
        self.assertFalse(screen.party_walking(frame, frame.copy()))

    def test_rungs_one_each_eight_seconds_then_give_up(self):
        watch = story.WalkWatch()
        got = [watch.look(float(t), False) for t in range(0, 41)]
        self.assertEqual([1, 2, 3, 4, 5], [rung for rung in got if rung])
        self.assertEqual([8, 16, 24, 32, 40], [t for t, rung in enumerate(got) if rung])

    def test_walking_starts_it_over(self):
        watch = story.WalkWatch()
        for t in range(0, 9):
            watch.look(float(t), False)
        self.assertEqual(1, watch.rung)
        watch.look(9.0, True)
        self.assertEqual(0, watch.rung)
        got = [watch.look(float(t), False) for t in range(10, 18)]
        self.assertEqual([0, 0, 0, 0, 0, 0, 0, 1], got)

    def test_a_short_gap_keeps_the_rung_a_long_one_starts_over(self):
        watch = story.WalkWatch()
        for t in range(0, 9):
            watch.look(float(t), False)
        watch.look(10.0, False)  # ✕ then E: the banner away a moment
        self.assertEqual(1, watch.rung)
        watch.look(20.0, False)
        self.assertEqual(0, watch.rung)


class RemedyGapTest(unittest.TestCase):
    def test_first_press_at_once_then_longer(self):
        self.assertEqual(
            [0.0, 3.0, 5.0, 8.0, 8.0], [story.remedy_gap(Kind.QUICK, presses) for presses in range(5)]
        )

    def test_dialog_never_waits(self):
        self.assertEqual(0.0, story.remedy_gap(Kind.DIALOG, 9))


class PlayerStepTest(unittest.TestCase):
    def test_quest_line_without_its_mark_and_the_pill(self):
        boxes = [box("主线", 1640, 130), box("E", 1553, 155, 20, 22), box("依序拉动魔法装置", 1580, 160, 220, 26),
                 box("进行快速探索", 1650, 195)]
        self.assertEqual("依序拉动魔法装置", screen.quest_text(boxes))

    def test_waits_on_the_same_quest(self):
        for kind in (Kind.GUIDE, Kind.QUICK, Kind.MANUAL, Kind.PROMPT, Kind.WALKING, Kind.OTHER, Kind.LOADING, Kind.EXIT_MENU):
            self.assertFalse(story.player_step_over(kind, "拉动魔法装置", "拉动魔法装置"), kind)

    def test_an_unread_line_is_no_change(self):
        self.assertFalse(story.player_step_over(Kind.GUIDE, "", "拉动魔法装置"))
        self.assertFalse(story.player_step_over(Kind.GUIDE, "拉动魔法装置", ""))

    def test_done_when_another_quest_is_read_twice(self):
        self.assertFalse(story.player_step_over(Kind.GUIDE, "继续追踪黑魔法师", "拉动魔法装置"))
        self.assertTrue(story.player_step_over(Kind.GUIDE, "继续追踪黑魔法师", "拉动魔法装置", "继续追踪黑魔法师"))

    def test_the_banner_never_ends_it(self):
        self.assertFalse(story.player_step_over(Kind.MANUAL, "别的", "拉动魔法装置", "别的"))

    def test_the_same_line_read_cut_short_is_no_new_quest(self):
        self.assertFalse(story.new_quest("拉动魔法", "依序拉动魔法装置"))

    def test_the_banner_gets_no_press(self):
        self.assertIn(Kind.MANUAL, story.WAITS)

    def test_done_when_a_story_battle_or_list_shows(self):
        for kind in (Kind.SKIP, Kind.SKIP_DIALOG, Kind.DIALOG, Kind.BATTLE, Kind.RESULT, Kind.LIST_AUTO, Kind.LIST_BATTLE):
            self.assertTrue(story.player_step_over(kind, "", "拉动魔法装置"), kind)


class BorrowTest(unittest.TestCase):
    GAME, BROWSER = 10, 20

    def desk(self, front, refuse=()):
        state = {"front": front, "calls": []}

        def set_front(window):
            state["calls"].append(window)
            if window not in refuse:
                state["front"] = window

        return state, (lambda: state["front"]), set_front

    def test_press_then_the_front_goes_back(self):
        state, front, set_front = self.desk(self.BROWSER)
        seen = []
        result = borrow.borrow_foreground(self.GAME, lambda: seen.append(front()), front, set_front, lambda s: None)
        self.assertEqual((True, True), result)
        self.assertEqual([self.GAME], seen)
        self.assertEqual(self.BROWSER, state["front"])

    def test_game_already_in_front_is_left_alone(self):
        state, front, set_front = self.desk(self.GAME)
        self.assertEqual((True, True), borrow.borrow_foreground(self.GAME, lambda: None, front, set_front, lambda s: None))
        self.assertEqual([], state["calls"])

    def test_no_press_when_the_game_never_comes_to_the_front(self):
        state, front, set_front = self.desk(self.BROWSER, refuse=(self.GAME,))
        pressed = []
        result = borrow.borrow_foreground(self.GAME, lambda: pressed.append(1), front, set_front, lambda s: None)
        self.assertEqual((False, True), result)
        self.assertEqual([], pressed)

    def test_going_back_is_tried_twice_and_told(self):
        state, front, set_front = self.desk(self.BROWSER, refuse=(self.BROWSER,))
        result = borrow.borrow_foreground(self.GAME, lambda: None, front, set_front, lambda s: None)
        self.assertEqual((True, False), result)
        self.assertEqual([self.GAME, self.BROWSER, self.BROWSER], state["calls"])

    def test_the_front_goes_back_even_if_the_press_fails(self):
        state, front, set_front = self.desk(self.BROWSER)

        def boom():
            raise RuntimeError

        with self.assertRaises(RuntimeError):
            borrow.borrow_foreground(self.GAME, boom, front, set_front, lambda s: None)
        self.assertEqual(self.BROWSER, state["front"])

    def pinned(self, log):
        def pin(window):
            log.append(("pin", window))
            return lambda: log.append(("unpin", window))

        return pin

    def test_the_front_window_is_pinned_for_the_press_only(self):
        state, front, set_front = self.desk(self.BROWSER)
        log = []
        borrow.borrow_foreground(self.GAME, lambda: log.append("press"), front, set_front, lambda s: None, self.pinned(log))
        self.assertEqual([("pin", self.BROWSER), "press", ("unpin", self.BROWSER)], log)

    def test_unpinned_even_if_the_press_fails(self):
        state, front, set_front = self.desk(self.BROWSER)
        log = []

        def boom():
            raise RuntimeError

        with self.assertRaises(RuntimeError):
            borrow.borrow_foreground(self.GAME, boom, front, set_front, lambda s: None, self.pinned(log))
        self.assertEqual(("unpin", self.BROWSER), log[-1])

    def test_unpinned_when_the_game_never_comes(self):
        state, front, set_front = self.desk(self.BROWSER, refuse=(self.GAME,))
        log = []
        borrow.borrow_foreground(self.GAME, lambda: None, front, set_front, lambda s: None, self.pinned(log))
        self.assertEqual([("pin", self.BROWSER), ("unpin", self.BROWSER)], log)

    def test_nothing_pinned_with_the_game_in_front(self):
        state, front, set_front = self.desk(self.GAME)
        log = []
        borrow.borrow_foreground(self.GAME, lambda: None, front, set_front, lambda s: None, self.pinned(log))
        self.assertEqual([], log)

    def test_a_window_already_on_top_is_left_on_top(self):
        with mock.patch("win32gui.GetWindowLong", return_value=0x8), mock.patch("win32gui.SetWindowPos") as moved:
            borrow.pin_on_top(5)()
        moved.assert_not_called()

    def test_pin_and_unpin_a_normal_window(self):
        with mock.patch("win32gui.GetWindowLong", return_value=0), mock.patch("win32gui.SetWindowPos") as moved:
            borrow.pin_on_top(5)()
        self.assertEqual([-1, -2], [call.args[1] for call in moved.call_args_list])

    def test_mouse_moving_keeps_it_waiting(self):
        path = iter([(0, 0), (5, 0), (9, 0)] + [(9, 0)] * 50)
        waited = borrow.wait_mouse_quiet(lambda: next(path), lambda: False, lambda s: None)
        self.assertAlmostEqual(0.2 + borrow.MOUSE_QUIET, waited, places=5)

    def test_a_held_button_keeps_it_waiting_though_the_mouse_stands(self):
        held = iter([True] * 12 + [False] * 50)
        waited = borrow.wait_mouse_quiet(lambda: (1, 1), lambda: next(held), lambda s: None)
        self.assertAlmostEqual(1.2 + borrow.MOUSE_QUIET, waited, places=5)

    def test_a_still_mouse_waits_only_the_quiet_time(self):
        waited = borrow.wait_mouse_quiet(lambda: (1, 1), lambda: False, lambda s: None)
        self.assertAlmostEqual(borrow.MOUSE_QUIET, waited, places=5)


class Stop(Exception):
    pass


class WaitPressesNothingTest(unittest.TestCase):
    """The whole loop on a long wait: Leo 「這個狀態不要按」."""

    def run_on(self, kinds_after_banner, looks=900, first=Kind.MANUAL):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        seen = {"n": 0}
        pressed = []
        readings = [screen.Reading(first, (100, 100), "first")]
        boxes = [box("使用莎拉的炼金术", 1640, 165, 200, 26)]

        def sleep(seconds):
            clock["t"] += seconds

        def frame():
            seen["n"] += 1
            if seen["n"] > looks:
                raise Stop
            clock["t"] += 0.1
            return BLACK

        def read(_small, _boxes):
            at = seen["n"] - 1
            if at == 0:
                return readings[0]
            return screen.Reading(kinds_after_banner[at % len(kinds_after_banner)], (100, 100), "")

        for name, value in {
            "capture_frame": frame, "sleep": sleep, "_reference_boxes": lambda *a: boxes, "info_set": lambda *a: None,
            "log_info": lambda *a, **k: None, "log_warning": lambda *a, **k: None, "_test_shot": lambda *a: None,
            "_home_confirmation_ok": lambda *a: False, "pause": lambda: pressed.append("pause"),
            "tap_key": lambda key, *a: pressed.append(key) or True,
            "_key": lambda code, label: pressed.append(label) or True,
            "_click_reference": lambda *a, **k: pressed.append("click"),
        }.items():
            setattr(task, name, value)
        with mock.patch.object(screen, "read_pictures", return_value=None), mock.patch.object(screen, "read", read), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]), \
                mock.patch.object(screen, "moved", return_value=False):
            with self.assertRaises(Stop):
                task.run_state()
        return pressed, clock["t"]

    def test_no_press_on_any_screen_of_the_step_for_many_minutes(self):
        for kind in sorted(story.PLAYER_STEP_KINDS, key=lambda each: each.name):
            pressed, seconds = self.run_on([kind])
            self.assertEqual([], pressed, kind)
            self.assertGreater(seconds, story.STILL_PAUSE * 2, kind)

    def test_a_quest_e_cannot_walk_gets_its_ladder_once_and_no_esc(self):
        pressed, _seconds = self.run_on([Kind.GUIDE], first=Kind.GUIDE)
        self.assertEqual(["E", "E", "click"], pressed)

    def test_the_exit_menu_does_not_start_the_count_over(self):
        watch = story.ArrivedWatch()
        watch.pressed("塞住凹槽")
        watch.look(Kind.EXIT_MENU, False)
        self.assertEqual(1, watch.plain)

    def test_defeat_waits_with_no_press_and_does_not_end(self):
        for kinds in ([Kind.DEFEAT], [Kind.OTHER], [Kind.DEFEAT, Kind.OTHER]):
            pressed, seconds = self.run_on(kinds, first=Kind.DEFEAT)
            self.assertEqual([], pressed, kinds)
            self.assertGreater(seconds, story.STILL_PAUSE * 2, kinds)

    def test_goes_on_by_itself_after_the_retry(self):
        pressed, _seconds = self.run_on([Kind.SKIP], looks=6, first=Kind.DEFEAT)
        self.assertIn("F2", pressed)

    def test_a_retried_battle_presses_nothing(self):
        pressed, _seconds = self.run_on([Kind.BATTLE], looks=30, first=Kind.DEFEAT)
        self.assertEqual([], pressed)

    def test_a_lost_battle_is_fought_again_without_auto(self):
        # YES-BD2 #209: the player wanted to play the retry of a hard fight.
        for first, expected in ((Kind.DEFEAT, 0), (Kind.RESULT, 1)):
            with mock.patch.object(screen, "turn_one", return_value=True), \
                    mock.patch.object(screen, "sp_text", return_value=""), \
                    mock.patch.object(story.MainStoryTask, "_battle_preset", return_value=False) as preset, \
                    mock.patch.object(story.MainStoryTask, "_press_auto") as auto:
                self.run_on([Kind.BATTLE], looks=60, first=first)
            self.assertEqual(expected, min(1, auto.call_count), first)
            self.assertEqual(expected, preset.call_count, first)

    def test_a_story_or_the_field_before_the_retry_changes_nothing(self):
        # Until won (RESULT) the retry stays the player's, whatever comes first.
        for between, expected in ((Kind.SKIP, 0), (Kind.DIALOG, 0), (Kind.GUIDE, 0), (Kind.RESULT, 1)):
            with mock.patch.object(screen, "turn_one", return_value=True), \
                    mock.patch.object(screen, "sp_text", return_value=""), \
                    mock.patch.object(story.MainStoryTask, "_battle_preset", return_value=False), \
                    mock.patch.object(story.MainStoryTask, "_press_auto") as auto:
                self.run_on([Kind.DEFEAT, between] + [Kind.BATTLE] * 60, looks=60, first=Kind.DEFEAT)
            self.assertEqual(expected, min(1, auto.call_count), between)

    def test_every_lost_battle_calls_the_player(self):
        # Leo 2026-12-30 「但打輸要提醒」: at once, and again when the retry is lost too.
        calls = []
        with mock.patch.object(story.player_call, "call", lambda _task, message: calls.append(message)):
            self.run_on([Kind.BATTLE, Kind.DEFEAT, Kind.DEFEAT], looks=6, first=Kind.DEFEAT)
        self.assertEqual(2, len(calls), calls)
        self.assertTrue(all("战斗输了" in each and "不会再按自动战斗" in each for each in calls), calls)

    def test_no_press_with_the_screens_changing(self):
        pressed, _seconds = self.run_on(sorted(story.PLAYER_STEP_KINDS, key=lambda each: each.name))
        self.assertEqual([], pressed)


class StartTest(unittest.TestCase):
    def test_start_does_not_raise_the_game(self):
        self.assertTrue(story.MainStoryTask.stays_behind)
        source = (Path(__file__).resolve().parents[1] / "src/ui/shell/actions.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("bring_game_to_front()") - 1, source.count('"stays_behind"'))


class ArrivedTest(unittest.TestCase):
    def press_after_banner(self, watch, quest):
        watch.look(Kind.GUIDE, True)
        watch.look(Kind.GUIDE, False)  # gone by the press (live 11:08)
        return watch.pressed(quest)

    def test_the_third_e_after_the_banner_hands_over(self):
        watch = story.ArrivedWatch()
        self.assertEqual([False, False, True], [self.press_after_banner(watch, "解除魔力屏障") for _ in range(3)])

    def test_six_plain_e_on_one_quest_hand_over(self):
        watch = story.ArrivedWatch()
        self.assertEqual([False] * 5 + [True], [watch.pressed("解除魔力屏障") for _ in range(6)])

    def test_anything_else_on_screen_starts_over(self):
        watch = story.ArrivedWatch()
        for _press in range(9):
            watch.look(Kind.LOADING, False)
            self.assertFalse(watch.pressed("前往矿山"))

    def test_a_new_quest_starts_over(self):
        watch = story.ArrivedWatch()
        self.press_after_banner(watch, "一")
        self.press_after_banner(watch, "一")
        self.assertFalse(self.press_after_banner(watch, "二"))

    def test_the_banner_read(self):
        self.assertTrue(screen.arrived([box("已完成自動移動。", 870, 230)]))
        self.assertFalse(screen.arrived([box("自动移动中", 870, 900)]))


class ClickNeverPinsTest(unittest.TestCase):
    def test_a_click_waits_for_the_mouse_and_borrows_nothing(self):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        order = []
        task._mouse_quiet = lambda: order.append("quiet")
        with mock.patch.object(story.borrow, "borrow_foreground") as borrowed, \
                mock.patch.object(story.borrow, "pin_on_top") as pinned, \
                mock.patch("src.tasks.task_vision_mixin.TaskVisionMixin._click_reference",
                           lambda self, x, y, after_sleep=0.0: order.append("click")):
            task._click_reference(10, 20)
        self.assertEqual(["quiet", "click"], order)
        borrowed.assert_not_called()
        pinned.assert_not_called()


class ChapterDoneTest(unittest.TestCase):
    def test_quest_line_and_its_dialog_end_the_state(self):
        for word in ("再次挑战主线任务", "再次挑戰主線任務"):
            self.assertEqual(Kind.CHAPTER_DONE, screen.read(BLACK, [box(word, 1640, 165)]).kind)
        boxes = [box("再次挑战任务", 860, 300, 200, 30), box("同意", 1060, 715, 60, 28)]
        self.assertEqual(Kind.CHAPTER_DONE, screen.read(live("replay_ask_cn_live.jpg"), boxes).kind)
        boxes = [box("重新進行任務", 860, 330, 200, 30), box("接受", 1060, 730, 60, 28)]
        self.assertEqual(Kind.CHAPTER_DONE, screen.read(BLACK, boxes).kind)

    def test_it_is_never_pressed(self):
        self.assertNotIn(Kind.CHAPTER_DONE, story.LADDERS)


class NoQuickTest(unittest.TestCase):
    QUICK = screen.Reading(Kind.QUICK, (1716, 208), "pill")

    def test_quick_is_pressed_when_unset(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(story.NO_QUICK_ENV, None)
            self.assertEqual(Kind.QUICK, story.without_quick(self.QUICK, []).kind)

    def test_set_goes_the_e_way(self):
        with mock.patch.dict(os.environ, {story.NO_QUICK_ENV: "1"}):
            self.assertEqual(Kind.GUIDE, story.without_quick(self.QUICK, []).kind)
            ask = screen.Reading(Kind.QUICK_ASK, (1086, 635), "立刻前往")
            cancelled = story.without_quick(ask, [box("取消", 800, 635, 70, 28)])
            self.assertEqual(Kind.EXIT_MENU, cancelled.kind)
            self.assertNotIn(("key", story.ENTER), story.LADDERS[cancelled.kind])


class EscTest(unittest.TestCase):
    def test_exit_menu_gets_esc_only(self):
        for word in ("退出游戏", "結束遊戲", "返回标题", "回到標題"):
            self.assertEqual(Kind.EXIT_MENU, screen.read(BLACK, [box(word, 900, 500)]).kind)
        self.assertEqual((("key", story.ESC), ("key", story.ESC)), story.LADDERS[Kind.EXIT_MENU])

    def test_talent_menu_gets_esc_only(self):
        boxes = [box("天赋技能", 105, 690, 110, 26), box("偷窃", 190, 920, 60, 26), box("对话", 980, 395, 50, 24)]
        reading = screen.read(live("talent_menu_live.jpg"), boxes)
        self.assertEqual(Kind.EXIT_MENU, reading.kind)
        self.assertNotIn(("key", story.ENTER), story.LADDERS[reading.kind])

    def test_talent_words_in_a_story_line_are_no_menu(self):
        self.assertNotEqual(Kind.EXIT_MENU, screen.read(BLACK, [box("使用旅行者的天赋技能", 700, 200, 300, 28)]).kind)

    def test_leaving_words_hold_enter(self):
        self.assertTrue(story.spend_words_on([box("退出遊戲", 900, 500)]))


class ManualStepTest(unittest.TestCase):
    BANNER = box("无法自动进行的探索。", 850, 240, 300, 28)

    def test_banner_on_the_field_is_the_players_step(self):
        self.assertEqual(Kind.MANUAL, screen.read(BLACK, [box("主线", 1640, 130), self.BANNER]).kind)
        self.assertEqual(Kind.MANUAL, screen.read(BLACK, [box("無法自動進行的探索。", 850, 240, 300, 28)]).kind)

    def test_quick_still_comes_first(self):
        boxes = [box("进行快速探索", 1650, 195), self.BANNER]
        self.assertEqual(Kind.QUICK, screen.read(BLACK, boxes).kind)

    def test_no_quick_test_run_stops_there_too(self):
        boxes = [box("进行快速探索", 1650, 195), self.BANNER]
        with mock.patch.dict(os.environ, {story.NO_QUICK_ENV: "1"}):
            self.assertEqual(Kind.MANUAL, story.without_quick(screen.read(BLACK, boxes), boxes).kind)

    def test_it_is_never_pressed(self):
        self.assertNotIn(Kind.MANUAL, story.LADDERS)


class BattleWaitTest(unittest.TestCase):
    def test_turn_one_by_picture_or_text(self):
        self.assertTrue(screen.turn_one(frame_with("turn1_corner_live.jpg", (1550, 930)), []))
        self.assertTrue(screen.turn_one(BLACK, [box("TURN.1", 1620, 970), box("BATTLE", 1740, 970)]))
        self.assertFalse(screen.turn_one(BLACK, [box("TURN.2", 1620, 970)]))
        self.assertFalse(screen.turn_one(BLACK, [box("TURN.12", 1620, 970)]))

    def test_sp_read_with_or_without_its_icon(self):
        self.assertEqual("0/20", screen.sp_text([box("SP 0/20 ?", 840, 1045)]))
        self.assertEqual("0/20", screen.sp_text([box("0/20？", 880, 1045)]))
        self.assertEqual("", screen.sp_text([box("35,460/35,460", 1100, 90)]))

    def test_turn_one_alone_is_a_battle(self):
        self.assertEqual(Kind.BATTLE, screen.read(frame_with("turn1_corner_live.jpg", (1550, 930)), []).kind)

    def test_pressed_once_after_ten_seconds(self):
        # Leo 11-30 「過劇情1分鐘自動戰鬥改成10秒」.
        self.assertEqual(10.0, story.AUTO_AFTER)
        wait = story.BattleWait(0.0)
        self.assertFalse(wait.look(5.0, True, "sp0/20"))
        self.assertFalse(wait.look(9.0, True, "sp0/20"))
        self.assertTrue(wait.look(10.0, True, "sp0/20"))
        self.assertFalse(wait.look(11.0, True, "sp0/20"))

    def test_second_way_only_if_turn_one_stays_then_no_more(self):
        wait = story.BattleWait(0.0)
        self.assertTrue(wait.look(10.0, True, ""))
        self.assertFalse(wait.look(17.0, True, ""))
        self.assertTrue(wait.look(18.5, True, ""))
        self.assertFalse(wait.look(40.0, True, ""))

    def test_never_after_the_turn_ran(self):
        wait = story.BattleWait(0.0)
        wait.look(1.0, True, "")
        for at in (2.0, 3.0, 4.0):
            self.assertFalse(wait.look(at, False, ""))
        self.assertFalse(wait.look(70.0, True, ""))

    def test_one_missed_look_does_not_end_the_wait(self):
        wait = story.BattleWait(0.0)
        wait.look(1.0, True, "")
        wait.look(2.0, False, "")
        self.assertTrue(wait.look(10.0, True, ""))

    def test_never_after_the_player_acted(self):
        wait = story.BattleWait(0.0)
        wait.look(1.0, True, "0/20")
        wait.look(6.0, True, "0/20")
        self.assertFalse(wait.look(8.0, True, "3/20"))
        self.assertFalse(wait.look(70.0, True, "0/20"))

    def test_the_opening_sp_flash_is_no_player(self):
        # Live 第13章: 15/20 on the first look, 0/20 from then on.
        wait = story.BattleWait(0.0)
        wait.look(0.5, True, "15/20")
        wait.look(2.0, True, "0/20")
        self.assertFalse(wait.look(9.0, True, "0/20"))
        self.assertTrue(wait.look(10.0, True, "0/20"))

    def test_auto_already_on_is_never_pressed(self):
        wait = story.BattleWait(0.0)
        self.assertFalse(wait.look(70.0, False, ""))


class TextTest(unittest.TestCase):
    def kind(self, *boxes):
        return screen.read(BLACK, list(boxes)).kind

    def test_quick_first_then_e(self):
        # 「如果有 就優先按這個」: 快速進行任務 before the E guide.
        self.assertEqual(
            Kind.QUICK, self.kind(box("主線", 1650, 135), box("E", 1620, 165, 20), box("快速進行任務", 1700, 200, 150))
        )
        self.assertEqual(Kind.GUIDE, self.kind(box("主线", 1650, 135), box("前往賭場入口", 1650, 165, 150)))
        self.assertEqual(Kind.GUIDE, self.kind(box("E", 1620, 165, 20), box("往賭場入", 1650, 165, 150)))

    def test_skip_dialog_text(self):
        reading = screen.read(BLACK, [box("跳過對話", 900, 300, 150), box("確認", 1020, 770, 50)])
        self.assertEqual(Kind.SKIP_DIALOG, reading.kind)
        self.assertEqual((1045, 785), reading.point)

    def test_f2_text_alone(self):
        self.assertEqual(Kind.SKIP, self.kind(box("F2", 1625, 95, 25, 18)))

    def test_quick_list_auto_then_battle(self):
        listing = box("前往當前任務", 200, 1035, 130)
        self.assertEqual(Kind.LIST_AUTO, self.kind(listing, box("自動進行", 1680, 1035, 100)))
        self.assertEqual(Kind.LIST_BATTLE, self.kind(listing, box("戰鬥", 1700, 1035, 50)))
        self.assertEqual(Kind.REWARD, self.kind(box("REWARD", 900, 330), box("點擊畫面將回到上一個畫面。", 830, 1020, 260)))

    def test_battle_result_defeat(self):
        self.assertEqual(Kind.BATTLE, self.kind(box("自動戰鬥中", 90, 970), box("SP 3/20 ?", 680, 1090)))
        self.assertEqual(Kind.BATTLE, self.kind(box("SP 0/20 ?", 680, 1050)))  # by hand: no 自動 words
        self.assertEqual(Kind.RESULT, self.kind(box("MISSION COMPLETED", 1400, 90), box("離開", 1700, 1040, 50)))
        self.assertEqual(Kind.DEFEAT, self.kind(box("DEFEAT", 800, 500)))

    def test_walking_loading_field_other(self):
        self.assertEqual(Kind.WALKING, self.kind(box("自動移動中：主線任務", 900, 950, 200)))
        self.assertEqual(Kind.LOADING, self.kind(box("NOW", 1800, 1030), box("LOADING", 1850, 1030)))
        self.assertEqual(Kind.FIELD, self.kind(box("SPACE", 1730, 1000), box("TAB", 1770, 1085)))
        # Black narration (Leo's frame): Enter, line after line (player 2026-12-04).
        self.assertEqual(Kind.DIALOG, self.kind(box("黎維塔憑著神乎其技的賭技，接連", 780, 520, 450)))


NARRATION_TW = (box("黎維塔憑著神乎其技的賭技，接連", 742, 496, 436, 34), box("拿下勝利。", 886, 546, 148, 32))
NARRATION_CN = (box("本剧情发生在剧情游戏卡8「血之狂想曲」和剧情", 646, 498, 626, 34), box("游戏卡9「铁假面」之间。", 790, 546, 340, 32))


def narration(name="tw", bright=1.0, chevron=True) -> np.ndarray:
    frame = cv2.imread(str(FIXTURES / "full" / f"story_black_narration_{name}.jpg"))
    if not chevron:
        frame[930:1075, 850:1070] = 0
    return np.clip(frame.astype(np.float32) * bright, 0, 255).astype(np.uint8)


class BlackNarrationTest(unittest.TestCase):
    """Player 2026-12-04 「自动推剧情，如果剧情刚好在黑色背景纯文字的画面的时候，会卡住不动」.

    The ◇ under black narration is grey (203 at its brightest): cut at 200 for
    「white」, 2% darker read 0.00, so the screen was 其他画面; black, it counted
    as loading, and got one Enter and no second way."""

    def test_a_darker_chevron_is_still_the_next_line(self):
        for bright in (1.0, 0.98, 0.9, 0.8):
            reading = screen.read_pictures(narration(bright=bright))
            self.assertIsNotNone(reading, bright)
            self.assertEqual(Kind.DIALOG, reading.kind, bright)
        small = cv2.resize(narration(), (1280, 720), interpolation=cv2.INTER_AREA)
        self.assertEqual(Kind.DIALOG, screen.read_pictures(screen.to_1080(small)).kind)

    def test_the_lines_alone_in_either_language(self):
        for name, lines in (("tw", NARRATION_TW), ("cn", NARRATION_CN)):
            frame = narration(name, chevron=False)
            frame[:170] = 0  # the cn frame's F1/F2/F3 row away: no row, no ◇
            self.assertIsNone(screen.read_pictures(frame), name)
            reading = screen.read(frame, list(lines))
            self.assertEqual(Kind.DIALOG, reading.kind, name)
            self.assertEqual(screen.NARRATION_POINT, reading.point, name)
            self.assertTrue(reading.why.startswith(screen.NARRATION_WHY), name)

    def test_the_row_still_comes_first(self):
        self.assertEqual(Kind.SKIP, screen.read(narration("cn"), list(NARRATION_CN)).kind)

    def test_a_dark_dialog_with_buttons_is_no_narration(self):
        # The 重新挑戰 dialog over a lost battle (live 2K 2026-11-07, dimmed).
        boxes = [
            box("重新挑戰時·將重置我軍和敵軍的生命力及階", 740, 465, 440, 30), box("段，且戰鬥會重新開始。", 840, 500, 240, 30),
            box("確定要重新挑戰嗎？", 860, 536, 200, 30), box("讀取角色行動", 900, 602, 130, 28),
            box("取消", 740, 690, 60, 28), box("從上一回合開始", 900, 690, 140, 28), box("從最初開始", 1120, 690, 110, 28),
        ]
        self.assertEqual(Kind.OTHER, screen.read(narration(chevron=False), boxes).kind)
        self.assertEqual(Kind.OTHER, screen.read(narration(chevron=False), [box("取消", 900, 690, 60, 28)]).kind)

    def test_loading_and_the_logo_are_no_narration(self):
        dark = narration(chevron=False)
        dark[:] = 0
        self.assertEqual(Kind.LOADING, screen.read(dark, [box("BROWNDUSII", 817, 490, 280, 60)]).kind)
        self.assertEqual(Kind.LOADING, screen.read(dark, [box("NOW", 1590, 929), box("LOADING", 1590, 979)]).kind)
        self.assertIsNone(screen.read_narration(dark, [box("BROWN DUST II", 820, 496, 280, 60)]))

    def test_lines_on_a_bright_screen_are_no_narration(self):
        bright = np.full((1080, 1920, 3), 120, np.uint8)
        self.assertIsNone(screen.read_narration(bright, list(NARRATION_TW)))

    def test_lines_off_the_middle_are_no_narration(self):
        self.assertIsNone(screen.read_narration(narration(chevron=False), [box("背叛之夜", 100, 500, 200, 30)]))

    def test_a_short_new_line_is_a_new_line(self):
        # 「拿下勝利。」 alone moves the small copy 0.37: no change for moved(…, 1.0).
        before = narration()
        after = before.copy()
        after[530:590] = 0
        for point in (screen.NARRATION_POINT, screen.DIALOG_POINT):
            old, new = screen.dialog_line(before, point), screen.dialog_line(after, point)
            self.assertFalse(screen.moved(old, new, 1.0))
            self.assertTrue(screen.new_line(old, new), point)
            self.assertFalse(screen.new_line(old, screen.dialog_line(before.copy(), point)), point)

    def test_words_on_black_are_no_loading(self):
        self.assertTrue(screen.has_words(list(NARRATION_CN)))
        self.assertFalse(screen.has_words([box("NOW", 1590, 929), box("LOADING", 1590, 979), box("BROWNDUSII", 817, 490)]))


class DarkOtherLoopTest(unittest.TestCase):
    """The whole loop on a black 其他画面 that stays (narration not told)."""

    def run_on(self, boxes, looks=200):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        seen = {"n": 0}
        pressed = []
        dark = np.full((1080, 1920, 3), 1, np.uint8)

        def sleep(seconds):
            clock["t"] += seconds

        def frame():
            seen["n"] += 1
            if seen["n"] > looks:
                raise Stop
            clock["t"] += 0.1
            return dark

        for name, value in {
            "capture_frame": frame, "sleep": sleep, "_reference_boxes": lambda *a: list(boxes), "info_set": lambda *a: None,
            "log_info": lambda *a, **k: None, "log_warning": lambda *a, **k: None, "_test_shot": lambda *a: None,
            "_home_confirmation_ok": lambda *a: False, "pause": lambda: pressed.append("pause"),
            "_call_player": lambda *a: None, "_in_clone": lambda: False,
            "tap_key": lambda key, *a: pressed.append(key) or True,
            "_key": lambda code, label: pressed.append(label) or True,
            "_click_reference": lambda *a, **k: pressed.append("click"),
        }.items():
            setattr(task, name, value)
        other = screen.Reading(Kind.OTHER, None, "")
        with mock.patch.object(screen, "read_pictures", return_value=None), \
                mock.patch.object(screen, "read", lambda *_a: other), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]), \
                mock.patch.object(screen, "moved", return_value=False):
            with self.assertRaises(Stop):
                task.run_state()
        return pressed

    def test_black_with_words_gets_every_way(self):
        pressed = self.run_on(NARRATION_CN)
        self.assertEqual(["Enter", "Enter", "Space", "Esc", "pause"], pressed[:5])

    def test_black_without_words_is_still_loading(self):
        self.assertEqual(["Enter"], self.run_on([box("NOW", 1590, 929), box("LOADING", 1590, 979)]))


class MovingPopupLadderTest(unittest.TestCase):
    """Player 2026-12-12 (v0.5.41, 2560x1440 全屏, HDR): 「推图经常停在奖励…必须得
    手动点一下」.  Log: 「奖励（点击画面即可返回。）→ 点 奖励 (960,990)」 eight
    times with no 「第 2 次」, then Esc after 70 s, and the Esc took it away.
    REWARD's band and sparkles move by themselves; every look took that for
    progress and started the ladder over, so Enter was never tried."""

    def run_on(self, kind, word, looks=120, still=False):
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        seen = {"n": 0}
        pressed = []
        popup = live("full/reward_popup_tw.jpg")
        glow = popup.copy()
        glow[425:655] = np.roll(glow[425:655], 60, axis=1)  # the chevrons slide

        def sleep(seconds):
            clock["t"] += seconds

        def frame():
            seen["n"] += 1
            if seen["n"] > looks or "pause" in pressed:
                raise Stop
            clock["t"] += 0.1
            return popup if still or seen["n"] % 2 else glow

        for name, value in {
            "capture_frame": frame, "sleep": sleep, "_reference_boxes": lambda *a: [], "info_set": lambda *a: None,
            "log_info": lambda *a, **k: None, "log_warning": lambda *a, **k: None, "_test_shot": lambda *a: None,
            "_home_confirmation_ok": lambda *a: False, "pause": lambda: pressed.append("pause"),
            "_call_player": lambda *a: None, "_in_clone": lambda: False,
            "tap_key": lambda key, *a: pressed.append(key) or True,
            "_key": lambda code, label: pressed.append(label) or True,
            "_click_reference": lambda *a, **k: pressed.append("click"),
        }.items():
            setattr(task, name, value)
        reading = screen.Reading(kind, screen.REWARD_TAP_POINT if kind == Kind.REWARD else (960, 600), word)
        with mock.patch.object(screen, "read_pictures", return_value=None), \
                mock.patch.object(screen, "read", lambda *_a: reading), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]):
            with self.assertRaises(Stop):
                task.run_state()
        return pressed, clock["t"]

    def test_the_popup_really_moves_by_itself(self):
        popup = live("full/reward_popup_tw.jpg")
        glow = popup.copy()
        glow[425:655] = np.roll(glow[425:655], 60, axis=1)
        self.assertTrue(screen.moved(popup, glow))

    def test_reward_gets_every_way_in_seconds_both_languages(self):
        for word in ("点击画面即可返回。", "點擊畫面將回到上一個畫面。"):
            pressed, seconds = self.run_on(Kind.REWARD, word)
            self.assertEqual(["click", "Enter", "Esc", "pause"], pressed, word)
            self.assertLess(seconds, 30, word)  # was 8 clicks over 70 s

    def test_a_still_reward_is_unchanged(self):
        pressed, _seconds = self.run_on(Kind.REWARD, "点击画面即可返回。", still=True)
        self.assertEqual(["click", "Enter", "Esc", "pause"], pressed)

    def test_dialogs_over_a_playing_scene_too(self):
        for kind in (Kind.SKIP_DIALOG, Kind.QUICK_ASK):
            pressed, _seconds = self.run_on(kind, "-")
            ladder = [step[0] for step in story.LADDERS[kind]]
            self.assertEqual(len(ladder) + 2, len(pressed), kind)
            self.assertEqual(["Esc", "pause"], pressed[-2:], kind)

    def test_a_new_skip_row_still_starts_over(self):
        """F2 that worked brings the next scene with its own row: F2 again."""
        self.assertNotIn(Kind.SKIP, getattr(story, "POPUP_KINDS", ()))
        self.assertNotIn(Kind.DIALOG, getattr(story, "POPUP_KINDS", ()))


class HardStepListTest(unittest.TestCase):
    def test_the_players_hard_list(self):
        # 「眼镜与猫·困难」 (player 2026-12-04, 简中): the words as OCR read them from
        # the report picture, 前往当前探索 read wrong; 当前战斗力 tells it.
        boxes = [
            box("眼镜与猫-困难", 236, 28, 280, 40), box("当前战斗力X44801", 1192, 32, 216, 26),
            box("推荐战斗力X12862", 1422, 34, 212, 20), box("1.寻找通跑的", 266, 135, 124, 26),
            box("前往当前提累", 186, 997, 128, 27), box("自动进行", 1608, 991, 106, 35),
        ]
        reading = screen.read(BLACK, boxes)
        self.assertEqual(Kind.LIST_AUTO, reading.kind)
        self.assertEqual((1661, 1008), reading.point)


class GuardsTest(unittest.TestCase):
    def test_spend_words_hold_enter(self):
        self.assertEqual("購買", story.spend_words_on([box("確定要購買嗎？", 800, 500)]))
        self.assertEqual("", story.spend_words_on([box("黎維塔憑著神乎其技的賭技", 800, 500)]))

    def test_every_press_has_a_second_way(self):
        # Leo 2026-11-02: every harmless press needs a remedy if ignored.
        for kind, ladder in story.LADDERS.items():
            self.assertGreaterEqual(len(ladder), 2, kind)

    def test_battle_is_never_pressed(self):
        # 「戰鬥那邊我決定不要按自動戰鬥 讓玩家去操作」
        self.assertNotIn(Kind.BATTLE, story.LADDERS)
        self.assertIn(Kind.BATTLE, story.WAITS)

    def test_state_settings(self):
        self.assertFalse(story.MainStoryTask.start_from_home)
        self.assertFalse(story.MainStoryTask.recover_home_on_failure)
        self.assertTrue(story.MainStoryTask.status_bar_always)


class MovedTest(unittest.TestCase):
    def test_moved(self):
        a = np.zeros((1080, 1920, 3), np.uint8)
        b = a.copy()
        self.assertFalse(screen.moved(a, b))
        b[:, :960] = 200
        self.assertTrue(screen.moved(a, b))
        self.assertTrue(screen.moved(None, a))


if __name__ == "__main__":
    unittest.main()


LETTERBOX = Path(__file__).resolve().parent / "fixtures" / "letterbox"


class LetterboxTest(unittest.TestCase):
    """Player 2026-12-09 「它点的地方太高了，点不到自动战斗那个按钮」: on a window
    that is not 16:9 the game draws its picture between black bars, and the
    auto toggle point (measured on a 16:9 picture) landed in the top bar."""

    BATTLE = FIXTURES / "full" / "battle_auto_live.jpg"  # Leo's 4K battle, 1080p

    def battle_in(self, top=0, side=0):
        frame = cv2.imread(str(self.BATTLE))
        return cv2.copyMakeBorder(frame, top, top, side, side, cv2.BORDER_CONSTANT, value=0)

    @staticmethod
    def spot(frame, x, y):
        """The window pixel a 1920x1080 reference click lands on (operate_click is relative)."""
        height, width = frame.shape[:2]
        return frame[int(y / screen.REF_H * height), int(x / screen.REF_W * width)]

    def auto_lands_on(self, frame):
        """Run the state on a TURN-1 battle until it presses auto; where the click went."""
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        clicks, read_sizes = [], []

        class Stop(Exception):
            pass

        def capture():
            clock["t"] += 0.5
            if clock["t"] > story.AUTO_AFTER + 2:
                raise Stop
            return frame

        def read(small, _boxes):
            read_sizes.append(small.shape[:2])
            return screen.Reading(Kind.BATTLE, None, "")

        for name, value in {
            "capture_frame": capture, "sleep": lambda s: None, "_reference_boxes": lambda f, *a: read_sizes.append(f.shape[:2]) or [],
            "info_set": lambda *a: None, "log_info": lambda *a, **k: None, "log_warning": lambda *a, **k: None,
            "_test_shot": lambda *a: None, "_home_confirmation_ok": lambda *a: False, "_mouse_quiet": lambda: None,
            "_call_player": lambda *a: None, "_in_clone": lambda: False,
        }.items():
            setattr(task, name, value)
        with mock.patch.object(screen, "read_pictures", return_value=None), mock.patch.object(screen, "read", read), \
                mock.patch.object(screen, "turn_one", return_value=True), mock.patch.object(screen, "sp_text", return_value=""), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]), \
                mock.patch("src.tasks.task_vision_mixin.TaskVisionMixin._click_reference",
                           lambda self, x, y, after_sleep=0.0: clicks.append((x, y))):
            with self.assertRaises(Stop):
                task.run_state()
        return clicks, read_sizes

    def test_player_pictures_have_the_bars_found(self):
        jpg = cv2.imread(str(LETTERBOX / "home_2538x1544_bars_player.jpg"))
        self.assertEqual((0, 58, 2538, 1428), story.letterbox.content_rect(jpg))
        png = cv2.imread(str(LETTERBOX / "home_16x10_bars_player_preview.png"))
        self.assertEqual((0, 23, 727, 409), story.letterbox.content_rect(png))

    def test_16x9_and_a_filled_window_are_left_alone(self):
        self.assertIsNone(story.letterbox.content_rect(cv2.imread(str(self.BATTLE))))
        grey_pad = cv2.copyMakeBorder(cv2.imread(str(self.BATTLE)), 60, 60, 0, 0, cv2.BORDER_CONSTANT, value=(90, 90, 90))
        self.assertIsNone(story.letterbox.content_rect(grey_pad))
        self.assertIsNone(story.letterbox.content_rect(np.zeros((1081, 1920, 3), np.uint8)))  # a seam

    def test_the_old_point_lands_in_the_top_bar(self):
        frame = self.battle_in(top=60)  # 1920x1200, 16:10
        self.assertLess(int(self.spot(frame, *screen.AUTO_POINT).max()), 5)

    def test_auto_lands_on_the_toggle_with_bars_above_and_below(self):
        frame = self.battle_in(top=60)
        clicks, sizes = self.auto_lands_on(frame)
        self.assertEqual(1, len(clicks))
        self.assertTrue(all(size == (1080, 1920) for size in sizes), sizes)  # read without the bars
        x, y = clicks[0]
        self.assertAlmostEqual(52 + 60, y / screen.REF_H * 1200, delta=1)
        self.assertAlmostEqual(1488, x, delta=1)
        self.assertGreater(int(self.spot(frame, x, y).max()), 200)  # the toggle's white play mark

    def test_auto_lands_on_the_toggle_with_bars_at_the_sides(self):
        frame = self.battle_in(side=100)  # 2120x1080
        clicks, _sizes = self.auto_lands_on(frame)
        x, y = clicks[0]
        self.assertAlmostEqual(100 + 1488, x / screen.REF_W * 2120, delta=1)
        self.assertGreater(int(self.spot(frame, x, y).max()), 200)

    def test_16x9_clicks_are_unchanged(self):
        clicks, _sizes = self.auto_lands_on(self.battle_in())
        self.assertEqual([screen.AUTO_POINT], clicks)


class TwoButtonBookTest(unittest.TestCase):
    """YES-BD2 #119 (简中 2560x1440, 2026-12-09): after 困难 the book of a
    cartridge with NPC探索 has a 「指南」 tab and two buttons, 「前往游戏卡珍藏集」
    moved up over 「继续进行 / ESC」.  The tool read it as 场地 (from 「SPACE OR
    ENTER」) and waited for the player.  Boxes as the real OCR read the
    player's frame (the tool's own window over the middle masked)."""

    FRAME = "full/book_two_buttons_cn.jpg"
    TAB = box("指南", 766, 204, 50, 30)
    GO = box("前往游戏卡珍藏集", 1548, 850, 200, 33)
    KEYS = box("SPACE OR ENTER", 1596, 893, 108, 26)
    OTHER = box("进行其他探索", 1596, 927, 108, 20)
    STAY = box("继续进行", 1596, 973, 106, 36)
    ESC = box("ESC", 1630, 1020, 38, 24)

    def boxes(self, *leave_out):
        every = [self.TAB, box("苍蓝魔女", 752, 276, 108, 28), self.GO, self.KEYS, self.OTHER, self.STAY, self.ESC]
        return [b for b in every if b not in leave_out]

    def test_player_frame_is_the_book_not_the_field(self):
        reading = screen.read(live(self.FRAME), self.boxes())
        self.assertEqual(Kind.BOOK, reading.kind)
        x, y = reading.point
        self.assertLess(abs(x - 1648), 20)
        self.assertLess(abs(y - 866), 20)  # the shelf button, not 继续进行

    def test_each_cue_alone_tells_the_book(self):
        frame = live(self.FRAME)
        for cue, leave in (
            ("tab", (self.GO, self.STAY)),
            ("shelf button", (self.TAB, self.STAY)),
            ("继续进行 over ESC", (self.TAB, self.GO)),
        ):
            self.assertEqual(Kind.BOOK, screen.read(frame, self.boxes(*leave)).kind, cue)

    def test_never_clicks_the_old_spot_when_it_is_stay(self):
        """Without the shelf button read, (1650,991) is 继续进行 here: Enter /
        Space (the shelf button's keys) are the only presses."""
        reading = screen.read(BLACK, [self.STAY, self.ESC])
        self.assertEqual(Kind.BOOK, reading.kind)
        self.assertIsNone(reading.point)
        self.assertEqual(("key", story.ENTER), story.LADDERS[Kind.BOOK][0])

    def test_stay_without_esc_is_no_book(self):
        self.assertNotEqual(Kind.BOOK, screen.read(BLACK, [self.STAY]).kind)

    def test_one_button_book_unchanged(self):
        reading = screen.read(live("book_live.jpg"), [box("前往遊戲卡帶收藏集", 1540, 975, 260, 30)])
        self.assertEqual(Kind.BOOK, reading.kind)
        self.assertLess(abs(reading.point[1] - 990), 20)


SHELF_LIVE = "shelf_live.jpg"  # 4K 11-07: 店长 3 at Ⅱ marked 遊戲中, everything else Ⅲ
SHELF_ALL_DONE = "full/shelf_all_done_tw.jpg"  # 2K 12-10: every cartridge Ⅲ, 故事 scrolled to 14-20
PLAYING_SHELF = (828, 270)  # 店长 3 on SHELF_LIVE (playing_point)
STORY_ROW_Y = 554  # 故事 row's cartridge points on SHELF_LIVE: x = 271 + 280k


def icon_from(frame, x, y):
    """The Ⅰ/Ⅱ/Ⅲ icon of the cartridge pressed at (x, y), 36 px square."""
    cx, cy = x + screen.ICON_FROM_CARTRIDGE[0], y + screen.ICON_FROM_CARTRIDGE[1]
    return frame[cy - 18 : cy + 18, cx - 18 : cx + 18].copy()


def put_icon(frame, icon, x, y):
    cx, cy = x + screen.ICON_FROM_CARTRIDGE[0], y + screen.ICON_FROM_CARTRIDGE[1]
    frame[cy - 18 : cy + 18, cx - 18 : cx + 18] = icon


def shelf(name=SHELF_LIVE):
    return live(name).copy()


class NextCartridgeScreenTest(unittest.TestCase):
    """YES-BD2 #119, 「三个难度打完推下一张卡带」: which cartridge is next."""

    def setUp(self):
        self.frame = shelf()
        self.two = icon_from(self.frame, *PLAYING_SHELF)  # 店长 3's Ⅱ
        self.three = icon_from(self.frame, 271, 270)  # 店长 1's Ⅲ

    def test_the_two_is_not_done_the_three_is(self):
        done, score = screen.cartridge_done(self.frame, PLAYING_SHELF)
        self.assertFalse(done)
        self.assertLess(score, 0.75)
        self.assertTrue(screen.cartridge_done(self.frame, (271, 270))[0])
        every = live(SHELF_ALL_DONE)
        for x in range(271, 1800, 280):
            self.assertTrue(screen.cartridge_done(every, (x, 822))[0], x)  # 角色 1-6, 2K
        for x in range(111, 1800, 280):
            self.assertTrue(screen.cartridge_done(every, (x, 554))[0], x)  # 故事 14-19, 2K

    def test_end_of_the_row_has_no_next(self):
        put_icon(self.frame, self.three, *PLAYING_SHELF)
        pick = screen.next_cartridge(self.frame, PLAYING_SHELF)
        self.assertIsNone(pick.point)
        self.assertFalse(pick.past_edge)

    def test_done_ones_are_skipped_up_to_the_first_not_done(self):
        put_icon(self.frame, self.two, 1111, STORY_ROW_Y)  # 故事 4 at Ⅱ
        pick = screen.next_cartridge(self.frame, (271, STORY_ROW_Y))
        self.assertEqual((1111, STORY_ROW_Y), pick.point)

    def test_no_icon_at_all_is_not_done(self):
        """A cartridge with no difficulty done yet (推測: no icon)."""
        cx, cy = 831 + screen.ICON_FROM_CARTRIDGE[0], STORY_ROW_Y + screen.ICON_FROM_CARTRIDGE[1]
        self.frame[cy - 18 : cy + 18, cx - 18 : cx + 18] = 60
        self.assertEqual((831, STORY_ROW_Y), screen.next_cartridge(self.frame, (271, STORY_ROW_Y)).point)

    def test_all_done_up_to_the_edge_asks_for_a_scroll(self):
        pick = screen.next_cartridge(self.frame, (271, STORY_ROW_Y))
        self.assertIsNone(pick.point)
        self.assertTrue(pick.past_edge)

    def test_row_shift(self):
        moved = np.roll(self.frame, -560, axis=1)
        self.assertEqual(-560, screen.row_shift(self.frame, moved, STORY_ROW_Y))
        self.assertIsNone(screen.row_shift(self.frame, BLACK, STORY_ROW_Y))

    def test_replay_quest_both_languages(self):
        for words in ("重新進行主線任務", "重新进行主线任务"):
            self.assertTrue(screen.replay_quest([box(words, 1580, 152, 160, 26)]), words)
        self.assertFalse(screen.replay_quest([box("開始超困難難度", 1580, 152, 160, 26)]))
        self.assertFalse(screen.replay_quest([box("重新進行主線任務", 300, 600, 160, 26)]))  # not the quest line


class NextCartridgeLoopTest(unittest.TestCase):
    """The state with the two #119 choices, screen after screen."""

    def run_on(self, looks, next_on=True, stay_on=False):
        """``looks``: (frame, Reading, boxes) per look; returns (presses, logs, ended)."""
        task = story.MainStoryTask.__new__(story.MainStoryTask)
        clock = {"t": 0.0}
        seen = {"n": 0}
        pressed, logs = [], []

        def capture():
            if seen["n"] >= len(looks):
                raise Stop
            seen["n"] += 1
            clock["t"] += 5.0
            return looks[seen["n"] - 1][0]

        for name, value in {
            "capture_frame": capture, "sleep": lambda s: None,
            "_reference_boxes": lambda *a: looks[seen["n"] - 1][2], "info_set": lambda *a: None,
            "log_info": lambda message, **k: logs.append(message), "log_warning": lambda *a, **k: None,
            "_test_shot": lambda *a: None, "_home_confirmation_ok": lambda *a: False, "_mouse_quiet": lambda: None,
            "_call_player": lambda *a: None, "_in_clone": lambda: False,
            "tap_key": lambda key, *a: pressed.append(key) or True,
            "_key": lambda code, label: pressed.append(label) or True,
            "_click_reference": lambda x, y, after_sleep=0.0: pressed.append((x, y)),
            "drag_client": lambda start, end, **k: pressed.append(("drag", start, end)) or True,
        }.items():
            setattr(task, name, value)
        task._bars = None
        with mock.patch.object(screen, "read_pictures", return_value=None), \
                mock.patch.object(screen, "read", lambda small, boxes: looks[seen["n"] - 1][1]), \
                mock.patch.object(story.time, "monotonic", lambda: clock["t"]), \
                mock.patch.object(story.options, "next_cartridge", return_value=next_on), \
                mock.patch.object(story.options, "book_stay", return_value=stay_on):
            try:
                ended = task.run_state()
            except Stop:
                ended = None
        return pressed, logs, ended

    BOOK_DONE = screen.Reading(Kind.BOOK, (1648, 866), screen.ALL_DONE, (1649, 991))

    def test_home_at_the_start_and_home_out_of_the_story(self):
        """YES-BD2 #226: on 主页 from the start (and after 继续 there) the
        player is called; on the way out of the story it only pauses."""
        home = (BLACK, screen.Reading(Kind.OTHER), [box("我的小屋", 20, 170), box("街機遊戲", 20, 300)])
        scene = (BLACK, screen.Reading(Kind.SKIP), [])
        told = []
        with mock.patch.object(
            story.MainStoryTask, "_pause_on_home", lambda _task, from_story=False: told.append(from_story)
        ):
            self.run_on([home, home, scene, home, home])
        self.assertEqual([False, False, True, False], told)

    def test_all_done_book_ends_without_the_choice(self):
        pressed, _logs, ended = self.run_on([(BLACK, self.BOOK_DONE, [])], next_on=False)
        self.assertTrue(ended)
        self.assertEqual([], pressed)

    def test_all_done_book_goes_to_the_shelf_with_the_choice(self):
        for stay_on in (False, True):
            pressed, logs, ended = self.run_on([(BLACK, self.BOOK_DONE, [])], stay_on=stay_on)
            self.assertIsNone(ended)
            self.assertEqual(["Enter"], pressed, stay_on)  # the shelf button's key, never 继续进行's Esc
            self.assertTrue(any("下一张卡带" in line for line in logs))

    def test_stay_choice_on_a_book_not_done(self):
        book = screen.Reading(Kind.BOOK, (1648, 866), "前往游戏卡珍藏集", (1649, 991))
        pressed, _logs, _ended = self.run_on([(BLACK, book, [])], stay_on=True)
        self.assertEqual(["Esc"], pressed)

    def test_shelf_with_the_playing_cartridge_not_done_presses_it(self):
        reading = screen.Reading(Kind.SHELF, PLAYING_SHELF, "")
        pressed, _logs, _ended = self.run_on([(shelf(), reading, [])] * 2)  # one look to see it stand still
        self.assertEqual([PLAYING_SHELF], pressed)

    def test_shelf_without_the_choice_presses_the_playing_one_even_done(self):
        frame = shelf()
        put_icon(frame, icon_from(frame, 271, 270), *PLAYING_SHELF)
        pressed, _logs, _ended = self.run_on([(frame, screen.Reading(Kind.SHELF, PLAYING_SHELF, ""), [])], next_on=False)
        self.assertEqual([PLAYING_SHELF], pressed)

    def test_shelf_presses_the_next_not_done(self):
        frame = shelf()
        put_icon(frame, icon_from(frame, *PLAYING_SHELF), 1391, STORY_ROW_Y)  # 故事 5 at Ⅱ
        reading = screen.Reading(Kind.SHELF, (551, STORY_ROW_Y), "")  # 遊戲中 on 故事 2, Ⅲ
        pressed, logs, _ended = self.run_on([(frame, reading, [])] * 2)
        self.assertEqual([(1391, STORY_ROW_Y)], pressed)
        self.assertTrue(any("推下一张" in line for line in logs))

    def test_shelf_row_done_to_its_end_stops(self):
        frame = shelf()
        put_icon(frame, icon_from(frame, 271, 270), *PLAYING_SHELF)
        pressed, logs, ended = self.run_on([(frame, screen.Reading(Kind.SHELF, PLAYING_SHELF, ""), [])] * 2)
        self.assertTrue(ended)
        self.assertEqual([], pressed)
        self.assertTrue(any("后面没有卡带" in line for line in logs))

    def test_shelf_scrolls_then_finds_the_next_out_of_sight(self):
        before = shelf()
        after = np.roll(before, -560, axis=1)  # the row dragged left by two cartridges
        # What came in from the right: a cartridge at Ⅱ where 故事 7 was cut off.
        after[400:700, 1251:1531] = before[400:700, 1531:1811]
        put_icon(after, icon_from(before, *PLAYING_SHELF), 1391, STORY_ROW_Y)
        playing = screen.Reading(Kind.SHELF, (551, STORY_ROW_Y), "")
        gone = screen.Reading(Kind.SHELF, None, "")  # 遊戲中 scrolled out of sight
        glide = np.roll(after, 60, axis=1)  # still sliding the first look after the drag
        pressed, logs, _ended = self.run_on([(before, playing, [])] * 2 + [(glide, gone, []), (after, gone, []), (after, gone, [])])
        self.assertEqual("drag", pressed[0][0])
        self.assertGreater(pressed[0][1][0], pressed[0][2][0])  # right to left
        self.assertEqual((1391, STORY_ROW_Y), pressed[1] if len(pressed) > 1 else logs)

    def test_replay_field_stops(self):
        quest = [box("重新進行主線任務", 1580, 152, 160, 26)]
        guide = screen.Reading(Kind.GUIDE, (1600, 165), "E")
        for next_on in (True, False):  # 2K 繁中 2026-12-24: E over and over without the choice
            with self.subTest(next_cartridge=next_on):
                pressed, logs, ended = self.run_on([(BLACK, guide, quest)], next_on=next_on)
                self.assertTrue(ended)
                self.assertEqual([], pressed)
                self.assertTrue(any("不重打" in line for line in logs))

    def test_a_row_not_found_again_after_the_drag_stops_without_a_press(self):
        playing = screen.Reading(Kind.SHELF, (551, STORY_ROW_Y), "")
        gone = screen.Reading(Kind.SHELF, None, "")
        pressed, logs, ended = self.run_on([(shelf(), playing, [])] * 2 + [(BLACK, gone, [])] * (story.SHELF_SETTLE_LOOKS + 1))
        self.assertTrue(ended)
        self.assertEqual(["drag"], [each[0] for each in pressed])
        self.assertTrue(any("不乱点" in line for line in logs))

    def test_a_drag_that_moves_nothing_is_the_end_of_the_row(self):
        """2K 12-10: 故事 20 at the right edge; five more drags moved 0 px and
        the run ended saying more cartridges were out of sight."""
        frame = shelf()
        playing = screen.Reading(Kind.SHELF, (551, STORY_ROW_Y), "")
        pressed, logs, ended = self.run_on([(frame, playing, [])] * 4)
        self.assertTrue(ended)
        self.assertEqual(["drag", "drag"], [each[0] for each in pressed])  # one drag the game let pass is no end
        self.assertTrue(any("捲到这一排最后" in line for line in logs), logs)

    def test_done_ones_scrolled_out_count_as_passed(self):
        pick = screen.next_cartridge(shelf(), (271 - 560, STORY_ROW_Y))
        self.assertTrue(pick.past_edge)
        self.assertEqual(7, pick.skipped)  # 1 scrolled out on the left, 6 in sight

    def test_one_drag_the_game_let_pass_is_tried_again(self):
        """2K 12-10 r4: one drag of three did not move the row; it must not end it."""
        before = shelf()
        after = np.roll(before, -560, axis=1)
        after[400:700, 1251:1531] = before[400:700, 1531:1811]
        put_icon(after, icon_from(before, *PLAYING_SHELF), 1391, STORY_ROW_Y)
        playing = screen.Reading(Kind.SHELF, (551, STORY_ROW_Y), "")
        gone = screen.Reading(Kind.SHELF, None, "")
        pressed, logs, _ended = self.run_on([(before, playing, [])] * 3 + [(after, gone, [])] * 2)
        self.assertEqual(["drag", "drag"], [each[0] for each in pressed[:2]])
        self.assertEqual((1391, STORY_ROW_Y), pressed[2] if len(pressed) > 2 else logs)
