"""The game's connection dropped in the middle of 每周跑图 (YES-BD2 #219).

v0.6.25 2560x1440, 2026-12-31 19:11: 「与服务器断开连接。重新开始游戏 (-6)」 came
up while 探查 was pressed in 第12章.  The notice covered the skill bar, so the
tool said 「打开了别的页面（那格不是探查）」, told the player to put the four
skills in one group (they were), and Esc closed the notice.  The game went to
its title; with 失败后继续 off the daily ended there, 10 s before the login was
home again.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.DailyBatchTask import DailyBatchTask
from src.tasks.map_trade.collector import Collector
from src.tasks.map_trade.collector_constants import BATTLE_ACTIONS
from src.utils import title_screen
from tests import test_recovery_dialogs as dialogs
from tests.test_map_battle_pause_menu import BarGoneAfterBlindPressTest as Blind
from tests.test_map_partial_skill_bar import BATTLE, CARD

try:
    from tests.test_page_lookalikes import FIXTURES, ONNXPaddleOcr, navigator_with_real_ocr
except ImportError:  # pragma: no cover
    ONNXPaddleOcr = None

NOTICE = "field/server_disconnect_6_over_town_issue219_1080.jpg"
WORDS_CN = ("说明", "与服务器断开连接。重新开始游戏（-6）", "确认")
WORDS_TW = ("公告", "與伺服器連接中斷。重新開始遊戲 (-6)", "確認")


def _box(name, x=900, y=600):
    return SimpleNamespace(name=name, x=x, y=y, width=60, height=20)


def _vision(names):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    return SimpleNamespace(capture=lambda: frame, ocr_boxes=lambda *_a, **_k: [_box(n) for n in names])


class ConnectionLostTest(unittest.TestCase):
    def test_notice_and_title_are_told_other_pages_are_not(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        for names in (WORDS_CN, WORDS_TW):
            self.assertIn("连接断了", recovery.connection_lost(_vision(names), frame))
        self.assertEqual(recovery.TITLE_WHY, recovery.connection_lost(_vision(["TOUCH TO START"]), frame))
        self.assertEqual("", recovery.connection_lost(_vision(["炼金术", "确认", "取消"]), frame))
        self.assertEqual("", recovery.connection_lost(SimpleNamespace(), frame))

    def test_simplified_client_still_starting(self):
        for words in ("游戏启动中", "启动游戏中", "啟動遊戲中"):
            self.assertTrue(title_screen.still_starting([_box(words)]), words)


class SkillPressTest(unittest.TestCase):
    def test_blind_press_no_esc_slot_stays_and_the_reason_is_the_connection(self):
        _game, collector, escapes = Blind()._collector_with_blind_press(battle_after_press=False)
        with mock.patch.object(recovery, "connection_lost", return_value="和游戏服务器的连接断了"):
            result = collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
        self.assertEqual([], escapes)
        self.assertFalse(result.completed)
        self.assertIn("连接断了", result.message)
        self.assertNotIn("别的页面", result.message)
        self.assertNotIn("压制", getattr(collector, "_bad_slots", None) or ())

    def test_any_skipped_card_names_the_connection_first(self):
        collector = object.__new__(Collector)
        collector.navigator = SimpleNamespace(vision=_vision(WORDS_CN))
        self.assertIn("连接断了", collector._connection_lost())
        collector.navigator = SimpleNamespace(vision=_vision(["M", "Q"]))
        self.assertEqual("", collector._connection_lost())
        collector.navigator = SimpleNamespace()
        self.assertEqual("", collector._connection_lost())


class GoOnOffBatchTest(dialogs.TitleScreenBatchTest):
    """失败后继续 off: the title screen still only pauses the run."""

    def _batch(self, calls):
        task = super()._batch(calls)
        task.config["失败后继续"] = False
        # The child's own way home met the title before the batch looks.
        look_up = task._executor.get_task_by_class

        def child(cls):
            found = look_up(cls)
            if getattr(found, "name", "") == "快速狩猎" and not hasattr(found, "_seen"):
                found._seen, run = True, found.run

                def on_title():
                    result = run()
                    found._recovery_saw_title = not result
                    if not result:
                        task._auto_login_pending = lambda: True
                    return result

                found.run = on_title
            return found

        task._executor.get_task_by_class = child
        return task

    def test_a_plain_failure_still_stops(self):
        task = self._batch([])
        task._auto_login_pending = lambda: True
        child = SimpleNamespace(_recovery_saw_title=False)
        with mock.patch.object(DailyBatchTask, "_recover_home") as home:
            self.assertFalse(task._continue_after_failure(child, task.child_tasks[1]))
        home.assert_not_called()
        self.assertFalse(getattr(task, "_start_after_login", False))


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerFrameTest(unittest.TestCase):
    def test_the_players_picture(self):
        vision = navigator_with_real_ocr().vision
        frame = cv2.imread(str(FIXTURES / NOTICE))
        self.assertIn("（-6）", recovery.connection_lost(vision, frame))


del dialogs


if __name__ == "__main__":
    unittest.main()
