"""每周跑图 sat 20 s on a field battle's open 暂停 menu, then stopped.

Player summary v0.4.19 2026-11-27 21:01 (1918x1078 window, 2560x1440 125 %,
no 桌面分身), 第14章战斗区域2:

    21:00:02 撞到怪进了战斗，按 Esc 叫出选单逃跑。 ... 21:00:08 已逃跑
    21:00:24 按召集的固定栏位后技能栏不见了（打开了别的页面），按 Esc 退回。
    21:00:32 第14章战斗区域2技能操作失败 ...，继续下一张图。
    21:00:43 卡在「寻找快速切换按钮」：画面 10 秒没有变化（最后在认「小地图导航」）

Every frame of the last 10 s is the battle's 暂停 menu (逃跑 / 重新挑战 /
点击继续, the 技能过场动画 settings).  The skill bar was gone because a
battle had begun; the blind-press check took it for "another page" and sent
Esc, which in a battle opens that menu.  From then on no look knew the menu:
``in_battle`` wants TURN.n or the auto line, the bottom strip wants a battle
word, so the collector's run-away answered "none", 前往下一张图 looked for
its area map on the menu, and the still-screen guard ended the card.

Now the open menu is a battle (``field_battle.pause_menu`` / ``battle_shown``)
for the run-away, the look before every map step and the way home, and a bar
gone after a blind press is first asked whether a battle shows (then no Esc;
the map is run from and done again).  简中 and 繁中.
"""

import unittest
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import recovery
from src.tasks.map_trade.collector_constants import BATTLE_ACTIONS
from src.tasks.map_trade.collector_skills import BATTLE_AFTER_PRESS_MESSAGE
from src.utils import field_battle, known_popups
from src.utils.ocr_count import CountRead
from tests.test_field_battle import FIELD, GAME_FLEE_DIALOG, _boxes, _Clock, _Task
from tests.test_field_battle_before_map_step import _navigator
from tests.test_map_count_never_blocks import AVAILABLE
from tests.test_map_partial_skill_bar import ABSENT, BATTLE, CARD, _player_collector

try:
    from tests.test_page_lookalikes import FIXTURES, ONNXPaddleOcr, load_pages, navigator_with_real_ocr
except ImportError:  # pragma: no cover
    ONNXPaddleOcr = None

PLAYER_MENU = "field/battle_pause_menu_player_summary_as_1080.jpg"

# The menu as the player's frame reads (简中), and the 繁中 client's words
# (暫停 / 重新挑戰 / 繼續 from Leo's 4K 繁中 塔洛斯 menu 2026-11-19; a field
# battle shows 逃跑 where 塔洛斯 shows 離開).
MENU_CN = ("暂停", "技能过场动画", "关闭", "逃跑", "重新挑战", "点击继续")
MENU_TW = ("暫停", "技能詮釋動畫", "關閉", "逃跑", "重新挑戰", "繼續")
STRIP_CN = ("逃跑", "C", "重新挑战", "点击继续", "EE")
STRIP_TW = ("逃跑", "C", "重新挑戰", "》", "繼續")


def _menu(names):
    """The menu with its bottom row at the player's 1080 positions."""
    boxes = []
    for i, name in enumerate(names):
        bottom = name in ("逃跑", "重新挑战", "重新挑戰", "点击继续", "繼續")
        y = 990 if bottom else 205 + 40 * i
        boxes.append(SimpleNamespace(name=name, x=700 + 150 * i, y=y, width=60, height=28))
    return boxes


class OpenMenuIsABattleTest(unittest.TestCase):
    def test_menu_is_seen_both_clients(self):
        for names in (MENU_CN, MENU_TW):
            with self.subTest(menu=names[0]):
                boxes = _menu(names)
                # The old look (in_battle) never knew it: the cause.
                self.assertFalse(field_battle.in_battle(boxes))
                self.assertTrue(field_battle.pause_menu(boxes))
                self.assertTrue(field_battle.battle_shown(boxes))

    def test_bottom_strip_knows_the_menu_both_clients(self):
        for strip in (STRIP_CN, STRIP_TW):
            with self.subTest(strip=strip):
                self.assertTrue(field_battle.bottom_strip_cue(_boxes(*strip)))

    def test_not_the_menu(self):
        for names in (
            FIELD,
            ("探查", "吸收", "召集", "压制"),
            ("逃跑",),  # one cue only
            ("继续", "设置"),  # no 逃跑
            ("確認", "取消", "繼續閱讀"),
        ):
            with self.subTest(names=names):
                self.assertFalse(field_battle.pause_menu(_boxes(*names)))
                self.assertFalse(field_battle.battle_shown(_boxes(*names)))


class RunAwayFromTheOpenMenuTest(unittest.TestCase):
    def setUp(self):
        from unittest import mock

        self.clock = _Clock()
        self.patch = mock.patch("src.tasks.BaseBD2Task.monotonic", self.clock)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_menu_open_its_run_away_is_pressed_no_esc(self):
        for names in (MENU_CN, MENU_TW):
            with self.subTest(menu=names[0]):
                task = _Task([GAME_FLEE_DIALOG, FIELD], self.clock)
                menu = _menu(names)
                self.assertEqual("left", task.leave_field_battle("跑图", menu))
                self.assertEqual([], task.escapes)
                flee = next(box for box in menu if box.name == "逃跑")
                self.assertEqual(
                    (round((flee.x + flee.width / 2) / 1920, 3), round((flee.y + flee.height / 2) / 1080, 3)),
                    task.clicks[0],
                )
                self.assertEqual(2, len(task.clicks))  # menu 逃跑, dialog 逃跑

    def test_way_home_hands_the_open_menu_to_the_run_away(self):
        # Never 点击继续 (that only goes back into the fight).
        for names in (MENU_CN, MENU_TW):
            with self.subTest(menu=names[0]):
                task = SimpleNamespace(
                    FIELD_BATTLE_ESCAPE=True,
                    capture_frame=lambda: np.zeros((1080, 1920, 3), np.uint8),
                    log_info=lambda *a, **k: None,
                )
                vision = SimpleNamespace(ocr_boxes=lambda frame, name, names=names: _menu(names))
                self.assertEqual("battle", recovery._handle_dialog(task, vision))

    def test_look_before_a_map_step_finds_the_open_menu(self):
        for strip in (STRIP_CN, STRIP_TW):
            with self.subTest(strip=strip):
                navigator = _navigator(strip)
                result = navigator.leave_field_battle_first("前往下一张图", stop_after_flee=True)
                self.assertEqual(["跑图前往下一张图"], navigator.task.left)
                self.assertTrue(result.fled_battle)


class BarGoneAfterBlindPressTest(unittest.TestCase):
    """The press itself: bar gone because a battle began is no "other page"."""

    def _collector_with_blind_press(self, battle_after_press):
        game, collector = _player_collector({"吸收": [None], "召集": [None], "压制": [None]})

        def read(action, *_a, **_k):
            collector._last_count_read = CountRead(None, ("12",) if action.name == "压制" else ())
            return None

        collector._read_count = read
        escapes = []
        collector.task.tap_escape = lambda **_k: escapes.append(1) or True
        battle = {"on": False}
        collector.task.field_battle_on_screen = lambda: battle["on"]
        real_press = game.press

        def press(action):
            feedback = real_press(action)
            if action.name == "压制":  # the bar is gone
                game.icons.update({"吸收": ABSENT, "召集": ABSENT, "制服": ABSENT, "探查": ABSENT})
                battle["on"] = battle_after_press
            return feedback

        collector._read_action_feedback = press
        return game, collector, escapes

    def test_battle_no_esc_map_handed_to_the_run_away(self):
        game, collector, escapes = self._collector_with_blind_press(battle_after_press=True)
        result = collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
        self.assertEqual([], escapes)
        self.assertFalse(result.completed)
        self.assertFalse(result.depleted)
        self.assertEqual(BATTLE_AFTER_PRESS_MESSAGE, result.message)
        # The slot was right: still pressed blind on later maps.
        self.assertNotIn("压制", getattr(collector, "_bad_slots", set()))
        # Every press of this map is done again after the run-away.
        for name in ("吸收", "召集", "压制"):
            record = collector.progress.get_action_record(CARD, BATTLE, name)
            if record is not None:
                self.assertEqual("void", record["state"], name)

    def test_another_page_still_gets_esc(self):
        _game, collector, escapes = self._collector_with_blind_press(battle_after_press=False)
        result = collector._use_actions(BATTLE_ACTIONS, card_id=CARD, map_role=BATTLE)
        self.assertEqual([1], escapes)
        self.assertIn("打开了别的页面", result.message)
        self.assertIn("压制", collector._bad_slots)


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PlayerMenuFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navigator = navigator_with_real_ocr()

    def frame(self, path):
        image = cv2.imread(str(FIXTURES / path))
        self.assertIsNotNone(image, path)
        return image

    def test_players_last_frame_is_a_battle_to_run_from(self):
        frame = self.frame(PLAYER_MENU)
        boxes = self.navigator.task.ocr(frame=frame)
        strip = self.navigator.vision.ocr_boxes(
            frame, "野外战斗底栏", relative_roi=field_battle.BOTTOM_STRIP_RELATIVE_ROI
        )
        self.assertFalse(field_battle.in_battle(boxes))  # why it was missed
        self.assertTrue(field_battle.pause_menu(boxes))
        self.assertTrue(field_battle.bottom_strip_cue(strip))
        self.assertIsNotNone(field_battle.flee_button(boxes))
        # The shared popup closer knows it as the battle menu too.
        self.assertTrue(known_popups.is_battle_menu(boxes))

    def test_listed_as_the_battle_pause_menu(self):
        self.assertEqual("battle_pause_menu", load_pages()[PLAYER_MENU])


if __name__ == "__main__":
    unittest.main()
