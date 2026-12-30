"""YES-BD2 #208 (2026-12-29, 12-30, 简中 1080p 桌面分身): 亲密度谈心 pressed
确认, the talk opened more than 2 s later and was given up on as 「按了谈心没有
反应」.  The talk then stood at its two answers, which the way home could not
leave, and 16 costumes were looked for on that screen, 33 s each."""

from __future__ import annotations

import json
import unittest
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery, story_answers, story_skip
from src.tasks.affinity import answers, record, screen
from src.tasks.AffinityTalkTask import TALK_UNFINISHED, AffinityTalkTask
from src.tasks.map_trade.models import ScreenState

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ANSWERS = "affinity/talk_answers_cn_1080p.jpg"


def picture(name: str) -> np.ndarray:
    return cv2.imread(str(FIXTURES / name))


def box(text, x, y, w=140, h=30):
    return SimpleNamespace(name=text, x=x, y=y, width=w, height=h)


class AnswerButtonsTest(unittest.TestCase):
    def test_the_players_answers(self):
        self.assertEqual([y for y, _bottom in story_answers.buttons(picture(ANSWERS))], [451, 556])

    def test_at_other_window_sizes_and_brightness(self):
        frame = picture(ANSWERS)
        for height in (720, 900, 1440, 2160):
            scaled = cv2.resize(frame, (height * 16 // 9, height), interpolation=cv2.INTER_AREA)
            with self.subTest(height=height):
                self.assertEqual(len(story_answers.buttons(scaled)), 2)
        for gain, offset in ((0.7, 0), (0.7, 60), (1.3, 0)):
            lit = np.clip(frame.astype(np.float32) * gain + offset, 0, 255).astype(np.uint8)
            with self.subTest(gain=gain, offset=offset):
                self.assertEqual(len(story_answers.buttons(lit)), 2)

    def test_no_other_page_has_them(self):
        pages = json.loads((FIXTURES / "pages.json").read_text(encoding="utf-8"))["pages"]
        for name, page in pages.items():
            if page == "talk_answers":
                continue
            frame = picture(name)
            with self.subTest(name):
                self.assertEqual(story_answers.buttons(frame), [])

    def test_no_picture(self):
        self.assertEqual(story_answers.buttons(None), [])


class PickAnywhereTest(unittest.TestCase):
    def test_the_banks_better_answer_in_either_order(self):
        for question in answers.bank()[0].questions:
            (good, good_exp), (bad, bad_exp) = question
            if good_exp < bad_exp:
                good, bad = bad, good
            with self.subTest(good[0]):
                self.assertEqual(answers.pick_anywhere([good[0], bad[0]]), 0)
                self.assertEqual(answers.pick_anywhere([bad[0], good[0]]), 1)

    def test_one_look_alike_or_nothing_read_is_the_first(self):
        good = answers.bank()[0].questions[0][0][0][0]
        self.assertEqual(answers.pick_anywhere(["完全不在题库里的一句话", good]), 0)
        self.assertEqual(answers.pick_anywhere(["", ""]), 0)
        self.assertEqual(answers.pick_anywhere([]), 0)


class ReadAnswersTest(unittest.TestCase):
    """2K clone 2026-12-30: the buttons' words were read from the wrong place
    (Vision's roi counts in 1440p), so the way home always took the first."""

    def test_the_real_reader_reads_both_answers_at_any_size(self):
        from tests import test_page_lookalikes as pages

        if pages.ONNXPaddleOcr is None:
            self.skipTest("onnxocr missing")
        vision = pages.navigator_with_real_ocr().vision
        for height in (720, 1080, 1440, 2160):
            frame = cv2.resize(picture(ANSWERS), (height * 16 // 9, height), interpolation=cv2.INTER_AREA)
            with self.subTest(height=height):
                texts = story_answers._texts(vision, frame, story_answers.buttons(frame))
                # One wrong character is another PC's OCR, not another place.
                self.assertEqual(len(texts), 2)
                for text, meant in zip(texts, ("温情剧情片", "恐怖惊悚片")):
                    self.assertGreaterEqual(SequenceMatcher(None, text, meant).ratio(), 0.6, texts)


class WayHomeAnswersTest(unittest.TestCase):
    """The way home on the player's own screen."""

    def recover(self, keys_work=True, texts=("温情剧情片", "恐怖惊悚片"), after="panel"):
        frames = {
            "answers": picture(ANSWERS),
            "story": picture("affinity/story_playing_tw_1080p.jpg"),
            "box": picture("affinity/story_skip_dialog_tw_1080p.jpg"),
            "panel": np.full((1080, 1920, 3), 90, np.uint8),
            "home": np.full((1080, 1920, 3), 200, np.uint8),
        }
        state = {"now": "answers"}
        pressed = []

        def ocr(_frame, name, **_k):
            if state["now"] != "answers" or name != "故事选项":
                return []
            return [box(text, 890, y) for text, y in zip(texts, (472, 577)) if text]

        vision = SimpleNamespace(capture=lambda: frames[state["now"]], ocr_boxes=ocr)

        class FakeNavigator:
            def __init__(self, task, _vision):
                self.vision = vision

            def _home_confirmation_signals(self, _frame):
                return (state["now"] == "home", 0, 0.0, "")

            def classify(self, _frame=None):
                return ScreenState.HOME if state["now"] == "home" else ScreenState.UNKNOWN

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

        def operate_click(x, y, **_k):
            point = (round(x * 1920), round(y * 1080))
            pressed.append(point)
            if state["now"] == "answers" and 325 < point[0] < 1595 and (451 < point[1] < 521 or 556 < point[1] < 626):
                state["now"] = after
            elif state["now"] == "panel" and point == (150, 50):
                state["now"] = "home"

        def send(code, _seconds):
            pressed.append(code)
            if keys_work and state["now"] == "answers" and code in (0x31, 0x32):
                state["now"] = after
            elif state["now"] == "box" and code == 0x0D:
                state["now"] = "panel"
            return True

        def tap_key(key, after_sleep=0.0):
            pressed.append(key)
            if key == "F2" and state["now"] == "story":
                state["now"] = "box"
            return True

        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda *a, **k: None,
            log_warning=lambda *a, **k: None,
            sleep=lambda *_a: None,
            operate_click=operate_click,
            tap_key=tap_key,
            _send_game_key=send,
            tap_escape=lambda after_sleep=0.0: pressed.append("esc") or True,
        )
        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda _task: vision),
            mock.patch.object(recovery, "special_page", lambda *_a: ""),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "_press_top_right_home", lambda *a, **k: None),
            mock.patch.object(recovery, "channel_button_at_back", lambda *_a: False),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
        ):
            return recovery.recover_to_home(task), pressed

    def test_answered_by_its_key_then_home(self):
        reached, pressed = self.recover()
        self.assertTrue(reached)
        self.assertIn(pressed[0], (0x31, 0x32))
        self.assertNotIn("esc", pressed)
        self.assertNotIn((1761, 60), pressed)  # F3, the auto play: not a skip button

    def test_the_banks_better_answer(self):
        question = next(
            q for c in answers.bank() for q in c.questions if q[0][0][0] and q[0][1] != q[1][1]
        )
        good, bad = sorted(question, key=lambda a: -a[1])
        _reached, pressed = self.recover(texts=(bad[0][0], good[0][0]))
        self.assertEqual(pressed[0], 0x32)

    def test_clicked_when_the_key_does_nothing(self):
        reached, pressed = self.recover(keys_work=False)
        self.assertTrue(reached)
        self.assertTrue(any(isinstance(p, tuple) and 451 < p[1] < 626 for p in pressed))

    def test_unread_answers_get_the_first(self):
        reached, pressed = self.recover(texts=("", ""))
        self.assertTrue(reached)
        self.assertEqual(pressed[0], 0x31)

    def test_the_story_going_on_after_the_answer_is_skipped(self):
        reached, pressed = self.recover(after="story")
        self.assertTrue(reached)
        self.assertEqual(pressed[1:3], ["F2", 0x0D])

    def test_no_story_and_no_answers_press_nothing(self):
        vision = SimpleNamespace(capture=lambda: np.full((1080, 1920, 3), 90, np.uint8))
        self.assertEqual(story_skip.leave_story(SimpleNamespace(), vision, "测试"), "none")


class SlowTalkTest(unittest.TestCase):
    """确认, then the talk that takes its time."""

    def confirm(self, opens_after, dialog_closes=True):
        """The dialog goes 1 s after a press, the panel ``opens_after`` s."""
        from src.tasks import AffinityTalkTask as module
        from src.utils import press_confirm

        task = AffinityTalkTask.__new__(AffinityTalkTask)
        clock = {"t": 0.0}
        state = {"pressed": None}
        task.clicks, task.logs, task.whys = [], [], []

        def sleep(seconds):
            clock["t"] += max(seconds, 0.05)

        def click(x, y, after_sleep=0.0):
            task.clicks.append((x, y))
            if state["pressed"] is None and dialog_closes:
                state["pressed"] = clock["t"]
            sleep(after_sleep)

        def since():
            return -1.0 if state["pressed"] is None else clock["t"] - state["pressed"]

        task.sleep = sleep
        task._click_reference = click
        task.info_set = lambda *a, **k: None
        task.log_info = lambda line, *a, **k: task.logs.append(line)
        task._talk_dialog = lambda frame=None: box("确认", 1040, 640, 60) if since() < 1.0 else None
        task._read_detail = lambda *a, **k: None if since() >= opens_after else object()
        task._wait_ring_after_press = lambda label, done: "none"
        task.close_known_popup = lambda *a, **k: False
        task._save_flow_diagnostic = lambda name: None
        task.tap_escape = lambda after_sleep=0.0: task.logs.append("esc")
        task._note_why = task.whys.append
        now = lambda: clock["t"]  # noqa: E731
        with (
            mock.patch.object(module, "monotonic", now),
            mock.patch("src.tasks.BaseBD2Task.monotonic", now),
            mock.patch.object(press_confirm.wait_for, "__kwdefaults__", {**press_confirm.wait_for.__kwdefaults__, "clock": now}),
            mock.patch.object(press_confirm.press_and_confirm, "__kwdefaults__", {**press_confirm.press_and_confirm.__kwdefaults__, "clock": now}),
            mock.patch.object(press_confirm.keep_looking, "__kwdefaults__", {**press_confirm.keep_looking.__kwdefaults__, "clock": now}),
        ):
            opened = task._confirm_talk(SimpleNamespace(costume="纯白圣诞"))
        return opened, task, clock["t"]

    def test_a_talk_that_opens_late_is_waited_for_and_confirmed_once(self):
        for seconds in (1.5, 4, 12, 25):
            with self.subTest(seconds):
                opened, task, spent = self.confirm(seconds)
                self.assertTrue(opened)
                self.assertEqual(len(task.clicks), 1)
                self.assertLess(spent, seconds + 2)

    def test_a_talk_that_never_opens_says_so(self):
        opened, task, spent = self.confirm(9999)
        self.assertFalse(opened)
        self.assertEqual(len(task.clicks), 1)
        self.assertLess(spent, 45)
        self.assertIn("谈心画面还没打开", task._talk_why)
        self.assertNotIn("esc", task.logs)

    def test_a_dialog_that_stays_is_pressed_again_then_closed(self):
        opened, task, _spent = self.confirm(9999, dialog_closes=False)
        self.assertFalse(opened)
        self.assertEqual(len(task.clicks), 3)
        self.assertEqual(task.clicks[-1], screen.TALK_DIALOG_CONFIRM_POINT)
        self.assertIn("esc", task.logs)
        self.assertIn("确认框", task._talk_why)


class ListLostTest(unittest.TestCase):
    def test_no_costume_is_looked_for_once_the_list_is_lost(self):
        task = AffinityTalkTask.__new__(AffinityTalkTask)
        task.config = {}
        task.logs, task.whys, asked = [], [], []
        task.info_set = lambda *a, **k: None
        task.log_info = task.logs.append
        task._open_list = lambda: True
        cards = [screen.Card(name, "某人", 16, (0, 0)) for name in ("纯白圣诞", "传奇退役", "叛夜")]
        task._read_list = lambda: (cards, 3)
        task._report_keys = lambda: None
        task._go_home = lambda: True
        task._note_why = task.whys.append
        task._claim_fail = lambda step: False

        def talk(card, _waiting):
            asked.append(card.costume)
            task._list_lost = True  # what _back_to_list says when nothing helped
            return TALK_UNFINISHED

        task._daily_talk = talk
        with (
            mock.patch.object(record, "load", return_value=record.TalkRecord()),
            mock.patch.object(record, "save", return_value=True),
        ):
            self.assertFalse(task.run_claim())
        self.assertEqual(len(asked), 1)
        self.assertTrue(task.whys)

    def open_card(self, back):
        task = AffinityTalkTask.__new__(AffinityTalkTask)
        scrolls, backs = [], []
        task._scrolled = 0
        task._grid_cards = lambda: []
        task.capture_frame = lambda: None
        task.log_info = lambda *a: None
        task._list_visible = lambda _frame: False
        task.scroll_client = lambda *a, **k: scrolls.append(a)
        task._back_to_list = lambda: backs.append(1) or back
        found = task._open_card(screen.Card("叛夜", "某人", 16, (0, 0)))
        return found, scrolls, backs

    def test_a_card_is_not_scrolled_for_on_another_screen(self):
        self.assertEqual(self.open_card(back=False), (None, [], [1]))

    def test_back_on_the_list_it_is_looked_for(self):
        _found, scrolls, _backs = self.open_card(back=True)
        self.assertTrue(scrolls)


if __name__ == "__main__":
    unittest.main()
