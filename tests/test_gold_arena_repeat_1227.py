"""黄金竞技场 in the background is not 镜中之战 (player via Leo 2026-12-27).

「今天我在后台打黄金竞技场，但是被yesbd2给识别成了镜中之战后台运行，故而没有
打镜中之战」.  Both modes put the same words on 主页; the recent card under the
words and the icon's own picture tell them apart.  The 黄金竞技场 homes are
Leo's 4K 桌面分身 (简中, 2026-12-27, player names covered).
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks import home_cartridge_guard as guard
from src.utils import known_popups, pvp_repeat
from src.utils.pvp_repeat import DONE, MODE_ARENA, MODE_PVP, RUNNING, RepeatState
from tests.test_home_repeat_recent_1210 import ONNXPaddleOcr, _box, _OcrTask
from tests.test_pvp_background_mode import _task

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOME_REPEAT = FIXTURES / "home_repeat"


def _dialog(mode):
    return [
        _box("停止自动战斗", 880, 455, 160, 30),
        _box(f"是否要停止{mode}自动战斗？", 760, 505, 400, 26),
        _box("自动战斗进度（18/40）", 820, 540, 280, 26),
        _box("取消", 815, 600, 60, 30),
        _box("确认", 1035, 600, 60, 30),
    ]


class ModeWordsTest(unittest.TestCase):
    def test_names(self):
        for text, mode in (
            ("MIRROR WARS 返回战场", MODE_PVP),
            ("镜中之战 返回战场", MODE_PVP),  # the English client's words come translated
            ("Golden COLOSSEUM 返回場域", MODE_ARENA),
            ("黃金競技場", MODE_ARENA),
            ("FISHING VOYAGE 返回战场", None),
            ("", None),
            ("镜中之战和黄金竞技场", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(mode, pvp_repeat.mode_named(text))

    def _home(self, icon, card, logo="", art=None):
        return pvp_repeat.home_state(icon, card, lambda: logo, lambda: art)

    def test_the_logo_counts_only_under_the_repeat_words(self):
        self.assertIsNone(self._home("1/3 自动战斗", "", "MIRROR WARS").mode)
        self.assertEqual(MODE_PVP, self._home("", "自动战斗中 1/3", "MIRROR WARS").mode)

    def test_the_icon_picture_names_the_mode_without_the_card(self):
        self.assertEqual(MODE_ARENA, self._home("1/4 自动战斗", "", "MIRROR WARS", MODE_ARENA).mode)

    def test_two_modes_at_once_the_card_speaks(self):
        state = self._home("完成 自动战斗", "自动战斗中 1/40", "MIRROR WARS", MODE_ARENA)
        self.assertEqual(RepeatState(RUNNING, 1, 40, MODE_PVP, other=RepeatState(DONE, mode=MODE_ARENA)), state)

    def test_the_count_comes_from_whichever_has_it(self):
        self.assertEqual("1/4", self._home("自动战斗", "自动战斗中 1/4").count_words())
        self.assertEqual("1/4", self._home("1/4 自动战斗", "自动战斗中").count_words())
        # A running count is not the finished one's.
        self.assertEqual("", self._home("完成 自动战斗", "自动战斗中 1/4").count_words())
        self.assertIsNone(self._home("好友 公会", "游戏中"))

    def test_dialog_question_names_the_mode(self):
        self.assertEqual(MODE_PVP, pvp_repeat.interrupt_mode(_dialog("镜中之战")))
        self.assertEqual(MODE_ARENA, pvp_repeat.interrupt_mode(_dialog("黄金竞技场")))
        self.assertEqual(MODE_ARENA, pvp_repeat.interrupt_mode([_box("確定要中止黃金競技場的重複戰鬥嗎？")]))
        # 取消 for either: 确认 would stop the player's battles.
        self.assertEqual("取消", known_popups.pick(_dialog("黄金竞技场")).box.name)


class BeforeStartTest(unittest.TestCase):
    def _run(self, *states, own=None):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._own_battles = own
        task._other_repeat = None
        seen = list(states)
        task._repeat_now = lambda: seen.pop(0) if len(seen) > 1 else seen[0]
        task._open_repeat_result = lambda _r: False
        return PVPTask._repeat_before_start(task), task

    def test_gold_arena_running_does_not_skip_pvp(self):
        skipped, task = self._run(RepeatState(RUNNING, 2, 10, MODE_ARENA))
        self.assertFalse(skipped)
        self.assertEqual("", task.done_already_note)
        self.assertEqual(MODE_ARENA, task._other_repeat.mode)

    def test_unknown_mode_does_not_skip_pvp(self):
        skipped, task = self._run(RepeatState(RUNNING, 2, 10))
        self.assertFalse(skipped)
        self.assertEqual("", task.done_already_note)

    def test_logo_read_on_the_second_look(self):
        skipped, _ = self._run(RepeatState(RUNNING, 2, 10), RepeatState(RUNNING, 2, 10, MODE_PVP))
        self.assertTrue(skipped)

    def test_battles_this_tool_started_are_known_without_the_card(self):
        self.assertTrue(self._run(RepeatState(RUNNING, 2, 10), own=10)[0])
        self.assertFalse(self._run(RepeatState(RUNNING, 2, 30), own=10)[0])
        self.assertFalse(self._run(RepeatState(RUNNING, 2, 10, MODE_ARENA), own=10)[0])

    def test_a_finished_one_that_stays_is_not_the_new_one(self):
        skipped, task = self._run(RepeatState(DONE, 10, 10, MODE_ARENA))
        self.assertFalse(skipped)
        self.assertIsNotNone(task._other_repeat)


class AfterStartTest(unittest.TestCase):
    def _state(self, repeat, other):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._background_on = True
        task._other_repeat = other
        task.capture_frame = lambda: object()
        task._ocr_text = lambda *_a, **_k: ""
        task._season_settling_toast = lambda _f: False
        task._repeat_state_on = lambda _f: repeat
        return PVPTask._battle_start_state(task, 1)

    def test_the_other_modes_icon_is_not_a_start(self):
        arena = RepeatState(RUNNING, 2, 10, MODE_ARENA)
        self.assertIsNone(self._state(arena, arena))
        self.assertIsNone(self._state(RepeatState(RUNNING, 2, 10), arena))
        self.assertEqual("background", self._state(RepeatState(RUNNING, 0, 3, MODE_PVP), arena))
        self.assertEqual("background", self._state(RepeatState(RUNNING, 0, 3), None))


class StopDialogTest(unittest.TestCase):
    def _run(self, mode):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task._repeat_before_start = lambda: False
        clicks = []
        task.operate_click = lambda x, y, **_k: clicks.append((round(x * 1920), round(y * 1080)))
        task.home_after_done = lambda _n: True
        frame = SimpleNamespace(shape=(1080, 1920, 3))

        def hub():
            self.assertTrue(PVPTask._cancel_repeat_dialog(task, frame, _dialog(mode)))
            return False

        task._ensure_pvp_hub = hub
        return PVPTask.run(task), task, clicks

    def test_pvp_dialog_is_done_already(self):
        ok, task, clicks = self._run("镜中之战")
        self.assertTrue(ok)
        self.assertIn("还在后台", task.done_already_note)
        self.assertEqual([(845, 615)], clicks)

    def test_arena_dialog_is_not_reported_as_done(self):
        ok, task, clicks = self._run("黄金竞技场")
        self.assertFalse(ok)
        self.assertEqual("", task.done_already_note)
        self.assertEqual([(845, 615)], clicks)

    def test_no_dialog_presses_nothing(self):
        from src.tasks.PVPTask import PVPTask

        task = _task()
        task.operate_click = lambda *_a, **_k: self.fail("nothing to press")
        self.assertFalse(PVPTask._cancel_repeat_dialog(task, None, [_box("取消")]))


class FinishTest(unittest.TestCase):
    def test_the_arena_result_is_left_for_the_player(self):
        from unittest import mock

        from src.tasks.PVPTask import PVPTask

        task = _task()
        task.background_pending = True
        task._repeat_now = lambda: RepeatState(DONE, 10, 10, MODE_ARENA)
        task._open_repeat_result = lambda _r: self.fail("not ours")
        task._report_progress = lambda _r: self.fail("not ours")
        with mock.patch("src.tasks.recovery.recover_to_home", lambda _t: True):
            self.assertFalse(PVPTask.finish_background_battle(task))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class FramesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def _read(self, folder, name, height=None):
        image = cv2.imread(str(FIXTURES / folder / name))
        self.assertIsNotNone(image, name)
        if height:
            image = cv2.resize(image, (height * 16 // 9, height), interpolation=cv2.INTER_AREA)
        return guard.read_home_repeat(_OcrTask(self.engine, [image]))

    def test_real_frames(self):
        for folder, name, state, mode in (
            ("home_repeat", "home_running_tw_2k.jpg", RUNNING, MODE_PVP),
            ("home_repeat", "home_done_tw_2k.jpg", DONE, MODE_PVP),
            ("home_recent", "pvp_cn_1920.jpg", RUNNING, MODE_PVP),
            # The recent card is FISHING VOYAGE, the icon's picture tells.
            ("home_repeat", "home_done_guildwar_tw_2k.jpg", DONE, MODE_PVP),
            ("home_repeat", "home_running_arena_cn_1920.jpg", RUNNING, MODE_ARENA),
            # The recent card is MIRROR WARS already, the icon still 黄金竞技场's.
            ("home_repeat", "home_done_arena_recent_pvp_cn_1920.jpg", DONE, MODE_ARENA),
        ):
            with self.subTest(picture=name):
                seen = self._read(folder, name)
                self.assertIsNotNone(seen)
                self.assertEqual((state, mode), (seen.state, seen.mode))

    def test_plain_home_has_none(self):
        self.assertIsNone(self._read("home_recent", "square_cn_1920.jpg"))


class IconPictureTest(unittest.TestCase):
    """The icon's picture alone, at the window sizes players use."""

    HEIGHTS = (720, 900, 1080, 1440, 2160)

    def _modes(self, folder, name):
        image = cv2.imread(str(FIXTURES / folder / name))
        self.assertIsNotNone(image, name)
        for height in self.HEIGHTS:
            how = cv2.INTER_AREA if height < image.shape[0] else cv2.INTER_CUBIC
            yield height, pvp_repeat.icon_mode(cv2.resize(image, (height * 16 // 9, height), interpolation=how))

    def test_each_mode(self):
        for name, mode in (
            ("home_running_arena_cn_1920.jpg", MODE_ARENA),
            ("home_done_arena_recent_pvp_cn_1920.jpg", MODE_ARENA),
            ("home_running_tw_2k.jpg", MODE_PVP),
            ("home_done_tw_2k.jpg", MODE_PVP),
            ("home_done_guildwar_tw_2k.jpg", MODE_PVP),
            ("interrupt_cn_player_117.jpg", MODE_PVP),
            ("interrupt_tw_2k.jpg", MODE_PVP),
        ):
            for height, seen in self._modes("home_repeat", name):
                with self.subTest(picture=name, height=height):
                    self.assertEqual(mode, seen)

    def test_homes_without_the_icon(self):
        for path in sorted((FIXTURES / "home_recent").glob("*.jpg")):
            if path.name == "pvp_cn_1920.jpg":
                continue
            for height, seen in self._modes("home_recent", path.name):
                with self.subTest(picture=path.name, height=height):
                    self.assertIsNone(seen)


if __name__ == "__main__":
    unittest.main()
