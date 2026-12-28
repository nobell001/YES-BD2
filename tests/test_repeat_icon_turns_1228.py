"""镜中之战 and 黄金竞技场 both in the background: one icon, shown in turns.

Live on the 2K 桌面分身 (繁中, 2026-12-28, scratch/pr975-live-1228): the game
fights both at once; 主页's one 「重複戰鬥」 icon changes between them about
every 3 s.  The tool knew from the card that 镜中之战 was done and pressed the
icon while it showed 黄金竞技场: once the game asked whether to stop it (4/6),
once the arena's result was closed and 镜中之战's stayed.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2

from src.tasks import home_cartridge_guard as guard
from src.utils import pvp_repeat
from src.utils.chinese import to_simplified
from src.utils.press_confirm import press_and_confirm
from src.utils.pvp_repeat import DONE, MODE_ARENA, MODE_PVP, RUNNING, RepeatState
from tests.test_home_repeat_recent_1210 import ONNXPaddleOcr, _box, _ocr_boxes, _OcrTask
from tests.test_pvp_background_mode import _task

HOME_REPEAT = Path(__file__).resolve().parent / "fixtures" / "home_repeat"
TURN = 3.0
RESULT = "重复战斗结果 已完成1次的战斗。 攻击战绩 积分变化"
QUESTION = "重复战斗中断 确定要中止黄金竞技场的重复战斗吗？ 重复战斗进度（4／6） 取消 确认"


class FakeHome:
    """主页 with a turning icon; pressing it opens what it shows right then."""

    def __init__(self, modes, *, start=0.0, card=True, press_delay=0.3):
        self.modes = dict(modes)  # mode -> RepeatState
        self.now = start
        self.card = card  # the recent card is MIRROR WARS
        self.press_delay = press_delay
        self.popup = None
        self.closed = []
        self.asked = 0
        self.stopped = []

    def sleep(self, seconds):
        self.now += seconds

    def shown(self):
        modes = list(self.modes)
        return modes[int(self.now // TURN) % len(modes)] if modes else None

    def state(self):
        self.now += 0.3  # the OCR of one look
        shown = self.shown()
        if shown is None:
            return None
        own = self.modes.get(MODE_PVP)
        if self.card and own is not None and shown != MODE_PVP:
            return RepeatState(own.state, own.done_count, own.total, MODE_PVP, other=self.modes[shown])
        return self.modes[shown]

    def press_icon(self):
        self.now += self.press_delay
        if self.popup is None and self.shown() is not None:
            mode = self.shown()
            self.popup = ("result" if self.modes[mode].done else "question", mode)
            self.asked += self.popup[0] == "question"

    def text(self):
        self.now += 0.2
        return {None: "", "result": RESULT, "question": QUESTION}[self.popup and self.popup[0]]

    def close_result(self):
        if self.popup and self.popup[0] == "result":
            self.closed.append(self.popup[1])
            del self.modes[self.popup[1]]
            self.popup = None

    def cancel(self):
        if self.popup and self.popup[0] == "question":
            self.popup = None


PVP_DONE = RepeatState(DONE, 1, 1, MODE_PVP)
PVP_RUNNING = RepeatState(RUNNING, 0, 1, MODE_PVP)
ARENA_RUNNING = RepeatState(RUNNING, 4, 6, MODE_ARENA)
ARENA_DONE = RepeatState(DONE, 6, 6, MODE_ARENA)
STARTS = [0.1 * n for n in range(0, 60)]


def _pvp_task(home):
    from src.tasks.PVPTask import PVPTask

    task = _task()
    task.background_pending = True
    task._other_repeat = None
    task._repeat_dialog_mode = None
    task.sleep = home.sleep
    task.capture_frame = lambda: SimpleNamespace(size=0, shape=(1080, 1920, 3))
    task._repeat_now = home.state
    task._repeat_popup_text = home.text
    task._ocr_boxes = lambda _f, name, roi=None, **_k: (
        [_box("重复战斗", 310, 49, 80, 24)]
        if name == "PVP 重复战斗图标"
        else [_box("重复战斗中断"), _box("取消", 815, 600, 60, 30), _box("确认", 1035, 600, 60, 30)]
    )
    task._roi_frame = lambda _f, _roi: (110, 135, None)
    task._click_client = lambda *_a, **_k: home.press_icon()
    task._click_screen_reference = lambda *_a, **_k: home.close_result()

    def operate_click(x, _y, **_k):
        (home.cancel if x < 0.5 else home.stopped.append)(*(() if x < 0.5 else ("确认",)))

    task.operate_click = operate_click
    task.close_known_popup = lambda *_a, **_k: False
    task.press_and_confirm = lambda label, press, confirmed, **options: press_and_confirm(
        label, press, confirmed, sleep=home.sleep, log=lambda *_a: None, clock=lambda: home.now, **options
    )
    return PVPTask, task


class _Turning(unittest.TestCase):
    def home(self, *args, **kwargs):
        home = FakeHome(*args, **kwargs)
        patcher = mock.patch.object(pvp_repeat, "icon_mode", lambda _frame: home.shown())
        patcher.start()
        self.addCleanup(patcher.stop)
        recover = mock.patch("src.tasks.recovery.recover_to_home", lambda _t, *a, **k: True)
        recover.start()
        self.addCleanup(recover.stop)
        return home


class FinishTest(_Turning):
    def test_pvp_done_while_the_arena_still_fights(self):
        for start in STARTS:
            for card in (True, False):
                with self.subTest(start=start, card=card):
                    home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING}, start=start, card=card)
                    PVPTask, task = _pvp_task(home)
                    self.assertTrue(PVPTask.finish_background_battle(task))
                    self.assertEqual([MODE_PVP], home.closed)
                    # The first look can fall into 镜中之战's turn, the arena
                    # unknown and the turn ending: asked once, 取消, never 确认.
                    self.assertLessEqual(home.asked, 1)
                    self.assertEqual([], home.stopped)
                    self.assertIsNone(home.popup)
                    self.assertIn(MODE_ARENA, home.modes)
                    self.assertFalse(task.background_pending)

    def test_known_turns_are_never_pressed_wrong(self):
        for start in STARTS:
            with self.subTest(start=start):
                home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING}, start=start)
                PVPTask, task = _pvp_task(home)
                task._other_repeat = ARENA_RUNNING  # seen before 镜中之战 was started
                self.assertTrue(PVPTask.finish_background_battle(task))
                self.assertEqual((0, [MODE_PVP]), (home.asked, home.closed))

    def test_both_done_pvps_result_is_always_opened(self):
        for start in STARTS:
            with self.subTest(start=start):
                home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_DONE}, start=start)
                PVPTask, task = _pvp_task(home)
                self.assertTrue(PVPTask.finish_background_battle(task))
                self.assertEqual(MODE_PVP, home.closed[-1])
                self.assertNotIn(MODE_PVP, home.modes)

    def test_pvp_still_running_nothing_is_pressed(self):
        for start in (0.0, 1.5, 3.0, 4.5):
            home = self.home({MODE_PVP: PVP_RUNNING, MODE_ARENA: ARENA_DONE}, start=start, card=False)
            PVPTask, task = _pvp_task(home)
            self.assertFalse(PVPTask.finish_background_battle(task))
            self.assertEqual(([], None), (home.closed, home.popup))

    def test_alone_it_is_pressed_without_waiting_for_a_turn(self):
        home = self.home({MODE_PVP: PVP_DONE})
        PVPTask, task = _pvp_task(home)
        self.assertTrue(PVPTask.finish_background_battle(task))
        self.assertEqual([MODE_PVP], home.closed)
        self.assertLess(home.now, 6.0)


class WrongPressTest(_Turning):
    """The press lands on the other mode all the same (a slow click)."""

    def test_the_question_gets_cancel_and_one_more_press(self):
        home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING})
        PVPTask, task = _pvp_task(home)
        slow = [3.0]
        task._click_client = lambda *_a, **_k: (home.sleep(slow.pop() if slow else 0), home.press_icon())
        self.assertTrue(PVPTask.finish_background_battle(task))
        self.assertEqual((1, [], [MODE_PVP]), (home.asked, home.stopped, home.closed))
        self.assertIsNone(task._repeat_dialog_mode)  # not 「镜中之战 could not start」

    def test_the_other_ones_result_is_not_taken_for_ours(self):
        home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_DONE})
        PVPTask, task = _pvp_task(home)
        slow = [3.0]
        task._click_client = lambda *_a, **_k: (home.sleep(slow.pop() if slow else 0), home.press_icon())
        self.assertTrue(PVPTask.finish_background_battle(task))
        self.assertEqual([MODE_ARENA, MODE_PVP], home.closed)

    def test_always_wrong_ends_after_two_and_leaves_no_question(self):
        home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING})
        PVPTask, task = _pvp_task(home)
        task._click_client = lambda *_a, **_k: (home.sleep(3.0), home.press_icon())
        self.assertFalse(PVPTask.finish_background_battle(task))
        self.assertEqual((2, [], None), (home.asked, home.stopped, home.popup))
        self.assertTrue(task.background_pending)


class BeforeStartTest(_Turning):
    def test_pvp_running_is_found_behind_the_arenas_turn(self):
        for start in (0.0, 1.5, 3.0, 4.5):
            with self.subTest(start=start):
                home = self.home({MODE_PVP: PVP_RUNNING, MODE_ARENA: ARENA_RUNNING}, start=start, card=False)
                PVPTask, task = _pvp_task(home)
                self.assertTrue(PVPTask._repeat_before_start(task))

    def test_the_arena_alone_does_not_skip_pvp(self):
        home = self.home({MODE_ARENA: ARENA_RUNNING})
        PVPTask, task = _pvp_task(home)
        self.assertFalse(PVPTask._repeat_before_start(task))
        self.assertEqual(MODE_ARENA, task._other_repeat.mode)

    def test_the_arena_stays_known_after_pvps_old_result_is_closed(self):
        home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING})
        PVPTask, task = _pvp_task(home)
        self.assertFalse(PVPTask._repeat_before_start(task))
        self.assertEqual([MODE_PVP], home.closed)
        self.assertEqual(MODE_ARENA, task._other_repeat.mode)


class GuardTest(_Turning):
    """The same press before the recent cartridge (跑商 and others)."""

    def _close(self, home):
        clicks = []

        def click(x, y, after_sleep=0.0):
            clicks.append((round(x * 1920), round(y * 1080)))
            if home.popup is None:
                home.press_icon()
            elif home.popup[0] == "question":
                home.cancel()
                self.assertLess(clicks[-1][0], 960)
            else:
                home.close_result()

        def ocr(frame=None, name="", log=False, **_kwargs):
            if name == "主页重复战斗图标":
                return [_box("重复战斗", 310, 49, 80, 24)]
            home.now += 0.3
            return {
                None: [],
                "result": [_box(word, 760, 300 + 40 * i, 200, 24) for i, word in enumerate(RESULT.split())],
                "question": [_box(QUESTION.split()[1], 760, 505, 400, 26), _box("取消", 815, 600, 60, 30)],
            }[home.popup and home.popup[0]]

        from src.tasks.BaseBD2Task import BaseBD2Task
        import numpy as np

        task = SimpleNamespace(
            capture_frame=lambda: np.zeros((1080, 1920, 3), dtype=np.uint8),
            ocr=ocr, operate_click=click, sleep=home.sleep, info_set=lambda *_a: None,
            log_info=lambda *_a: None, log_warning=lambda *_a: None,
            _ocr_box_center=BaseBD2Task._ocr_box_center,
        )
        with mock.patch.object(guard, "monotonic", lambda: home.now), mock.patch.object(
            guard, "read_home_repeat", lambda _t, _f=None: home.state()
        ):
            return guard.close_repeat_result(task, "跑商", home.state())

    def test_only_the_cards_own_result_is_opened(self):
        for start in STARTS:
            with self.subTest(start=start):
                home = self.home({MODE_PVP: PVP_DONE, MODE_ARENA: ARENA_RUNNING}, start=start)
                self.assertTrue(self._close(home))
                self.assertEqual([MODE_PVP], home.closed)
                self.assertIn(MODE_ARENA, home.modes)

    def test_question_is_cancelled(self):
        home = self.home({MODE_ARENA: ARENA_RUNNING})
        home.state = lambda: PVP_DONE  # read wrong: the icon's own turn never comes
        self.assertFalse(self._close(home))
        self.assertIsNone(home.popup)


class WaitTurnTest(unittest.TestCase):
    def _wait(self, shown, mode=MODE_PVP, turning=False):
        seen = iter(shown)
        slept = []
        with mock.patch.object(pvp_repeat, "icon_mode", lambda _f: next(seen, shown[-1])):
            return pvp_repeat.wait_icon_turn(lambda: None, mode, turning=turning, sleep=slept.append), len(slept)

    def test_turns(self):
        self.assertEqual((True, 0), self._wait([MODE_PVP]))
        self.assertEqual((True, 0), self._wait([None], mode=None))
        self.assertEqual((True, 3), self._wait([MODE_ARENA, MODE_ARENA, None, MODE_PVP]))
        # Another mode is known to be there: not the tail of the own turn.
        self.assertEqual((True, 4), self._wait([MODE_PVP, MODE_PVP, MODE_ARENA, None, MODE_PVP], turning=True))
        self.assertEqual((True, 20), self._wait([MODE_PVP], turning=True))
        # A picture never told apart does not hold the press back.
        self.assertEqual((True, 2), self._wait([None]))
        self.assertFalse(self._wait([MODE_ARENA])[0])


class ReadTest(unittest.TestCase):
    def test_started_toast_of_both_clients(self):
        for text in ("镜中之战自动战斗已开始。", "已開始鏡中之戰的重複戰鬥。"):
            self.assertTrue(pvp_repeat.started_toast_read(text), text)
        self.assertFalse(pvp_repeat.started_toast_read("鏡中之戰全新賽季開始"))

    def test_card_text_without_its_first_character(self):
        # 2K 桌面分身 2026-12-28 08:37:14: icon 「重复战斗 076」, card 「复战斗中 0/6」.
        state = pvp_repeat.home_state("重复战斗 076", "复战斗中 0/6 ASON", lambda: "GOLDEN COLOSSEUM", lambda: MODE_ARENA)
        self.assertEqual(RepeatState(RUNNING, 0, 6, MODE_ARENA), state)

    def test_icon_between_two_pictures_does_not_end_the_cards_battle(self):
        state = pvp_repeat.home_state("完成 重复战斗", "重复战斗中 3/40", lambda: "MIRROR WARS", lambda: None)
        self.assertEqual(RepeatState(RUNNING, 3, 40, MODE_PVP), state)


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class FramesTest(unittest.TestCase):
    """The live pictures (names covered)."""

    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def _image(self, name):
        image = cv2.imread(str(HOME_REPEAT / name))
        self.assertIsNotNone(image, name)
        return image

    def test_card_says_pvp_while_the_icon_shows_the_arena(self):
        state = guard.read_home_repeat(_OcrTask(self.engine, [self._image("home_both_arena_turn_tw_2k.jpg")]))
        self.assertEqual((DONE, MODE_PVP), (state.state, state.mode))
        self.assertEqual((RUNNING, MODE_ARENA), (state.other.state, state.other.mode))

    def test_the_question_about_the_arena(self):
        boxes = _ocr_boxes(self.engine, self._image("interrupt_arena_tw_2k.jpg"))
        self.assertEqual("取消", pvp_repeat.interrupt_cancel_box(boxes).name)
        self.assertEqual(MODE_ARENA, pvp_repeat.interrupt_mode(boxes))

    def test_the_toast(self):
        boxes = _ocr_boxes(self.engine, self._image("started_toast_tw_2k.jpg"))
        self.assertTrue(pvp_repeat.started_toast_read(to_simplified(" ".join(box.name for box in boxes))))


if __name__ == "__main__":
    unittest.main()
