"""跑商「一直卡在主页」 (player via Leo 2026-12-10): the recent cartridge
pressed under a 镜中之战 重复战斗 (背景模式), or a recent card with no field.

Proven on Leo's 2K 桌面分身 (繁中, v0.5.38, diag/home-stuck-1210):
- running: the press opens 「重複戰鬥中斷」 (確認 would stop the battles);
- finished: it opens 「重複戰鬥結果」, which waits for a tap;
- FISHING VOYAGE as the recent card: the press opens the 码头, no field.
简中 中断 words from YES-BD2 #117 (a player's 桌面分身, 2026-12-09: 「停止自动
战斗」); the 简中 result popup is not seen yet (its words are guessed).
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import home_cartridge_guard as guard
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.utils import known_popups, pvp_repeat

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOME_REPEAT = FIXTURES / "home_repeat"


def _box(name, x=0, y=0, width=80, height=30):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height, confidence=0.9)


# 繁中 as on Leo's 2K client; 简中 as on YES-BD2 #117's picture (player,
# 2026-12-09).
INTERRUPT_WORDS = {
    True: ("重複戰鬥中斷", "確定要中止鏡中之戰的重複戰鬥嗎？", "重複戰鬥進度（1/3）", "取消", "確認"),
    False: ("停止自动战斗", "是否要停止镜中之战自动战斗？", "自动战斗进度（18/40）", "取消", "确认"),
}
RESULT_WORDS = {
    True: ("重複戰鬥結果", "積分2460", "已完成3次的戰鬥。", "攻擊戰績", "積分變化", "鬥魂獎牌獲得量"),
    False: ("重复战斗结果", "积分2460", "已完成3次的战斗。", "攻击战绩", "积分变化", "斗魂奖牌获得量"),
}


def _interrupt_boxes(traditional):
    title, question, progress, cancel, confirm = INTERRUPT_WORDS[traditional]
    return [
        _box(title, 880, 455, 160, 30),
        _box(question, 760, 505, 400, 26),
        _box(progress, 820, 540, 280, 26),
        _box(cancel, 815, 600, 60, 30),
        _box(confirm, 1035, 600, 60, 30),
    ]


def _result_boxes(traditional):
    title, points, done, attack, change, medals = RESULT_WORDS[traditional]
    return [
        _box(title, 880, 215, 160, 30),
        _box(points, 905, 335, 110, 26),
        _box(done, 860, 365, 200, 26),
        _box(attack, 745, 420, 90, 22),
        _box(change, 745, 445, 90, 22),
        _box(medals, 745, 470, 160, 22),
    ]


class RepeatDialogWordsTest(unittest.TestCase):
    def test_interrupt_gets_its_cancel_never_confirm(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                press = known_popups.pick(_interrupt_boxes(traditional))
                self.assertEqual(known_popups.REPEAT_INTERRUPT_LABEL, press.label)
                self.assertEqual(815, press.box.x)
                # Mid-task too (stray: never filtered as a plain 取消).
                self.assertTrue(press.stray)

    def test_interrupt_question_alone_is_enough(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                boxes = _interrupt_boxes(traditional)
                del boxes[0]  # the title not read
                self.assertIs(boxes[2], pvp_repeat.interrupt_cancel_box(boxes))

    def test_interrupt_title_alone_without_cancel_presses_nothing(self):
        boxes = [box for box in _interrupt_boxes(False) if box.name != "取消"]
        self.assertIsNone(pvp_repeat.interrupt_cancel_box(boxes))

    def test_result_gets_the_blank_beside_it(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                press = known_popups.pick(_result_boxes(traditional))
                self.assertEqual(known_popups.REPEAT_RESULT_LABEL, press.label)
                # Left of the popup, at its middle: the backdrop.
                self.assertLess(press.box.x, 745 * 0.5)
                self.assertGreater(press.box.y, 215)

    def test_result_read_without_its_title(self):
        boxes = _result_boxes(False)[1:]
        self.assertIsNotNone(known_popups.repeat_result_spot(boxes))

    def test_home_icon_words_alone_are_no_dialog(self):
        for text in ("0/3 重复战斗", "完成 重复战斗", "重複戰鬥中 1/3"):
            with self.subTest(text=text):
                self.assertIsNone(known_popups.pick([_box(text, 420, 160)]))

    def test_busy_word_matches_the_guard(self):
        from src.tasks.BaseBD2Task import RECENT_CARTRIDGE_BUSY

        self.assertEqual(guard.RUNNING, RECENT_CARTRIDGE_BUSY)


def _ocr_boxes(engine, image):
    out = []
    for points, (text, score) in engine.ocr(image)[0] or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        out.append(
            SimpleNamespace(
                name=text, x=min(xs), y=min(ys),
                width=max(xs) - min(xs), height=max(ys) - min(ys), confidence=score,
            )
        )
    return out


class _OcrTask:
    """Just enough of a task for the guard's reads, with the real OCR."""

    def __init__(self, engine, frames):
        self.engine = engine
        self.frames = list(frames)
        self.config = {}
        self.infos = {}
        self.logs = []
        self.clicks = []

    def capture_frame(self):
        return self.frames[0] if len(self.frames) == 1 else self.frames.pop(0)

    def ocr(self, frame=None, name=None, log=False, **_kwargs):
        return _ocr_boxes(self.engine, frame)

    def info_set(self, key, value):
        self.infos[key] = value

    def log_info(self, message, **_kwargs):
        self.logs.append(message)

    log_warning = log_info


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class RepeatFramesTest(unittest.TestCase):
    """Leo's 2K 桌面分身 pictures (繁中, 1920x1080, name blurred)."""

    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def frame(self, name, folder=HOME_REPEAT):
        image = cv2.imread(str(folder / name))
        self.assertIsNotNone(image, name)
        return image

    def test_home_reads_running_and_done(self):
        for name, done in (("home_running_tw_2k.jpg", False), ("home_done_tw_2k.jpg", True)):
            with self.subTest(picture=name):
                task = _OcrTask(self.engine, [self.frame(name)])
                state = guard.read_home_repeat(task)
                self.assertIsNotNone(state)
                self.assertEqual(done, state.done)

    def test_running_home_is_never_pressed(self):
        task = _OcrTask(self.engine, [self.frame("home_running_tw_2k.jpg")])
        task.operate_click = lambda *a, **_k: self.fail("nothing is pressed while it runs")
        self.assertEqual(guard.RUNNING, guard.before_recent_cartridge(task, "测试"))

    def test_interrupt_dialog_gets_cancel(self):
        press = known_popups.pick(_ocr_boxes(self.engine, self.frame("interrupt_tw_2k.jpg")))
        self.assertEqual(known_popups.REPEAT_INTERRUPT_LABEL, press.label)
        center_x = press.box.x + press.box.width / 2
        center_y = press.box.y + press.box.height / 2
        # 取消 is the left button (2K live (874, 628) as 1080p ≈ (848, 613)).
        self.assertAlmostEqual(848, center_x, delta=40)
        self.assertAlmostEqual(613, center_y, delta=30)

    def test_cn_interrupt_dialog_gets_cancel(self):
        # YES-BD2 #117: the player's 简中 「停止自动战斗」 over 主页 (window
        # picture, 2018x1172 as 1920x1080, name blurred).
        press = known_popups.pick(
            _ocr_boxes(self.engine, self.frame("interrupt_cn_player_117.jpg"))
        )
        self.assertEqual(known_popups.REPEAT_INTERRUPT_LABEL, press.label)
        self.assertEqual("取消", press.box.name)
        # The left button of the two (取消 ≈ x 875, 确认 ≈ x 1045 as 1080p).
        self.assertLess(press.box.x + press.box.width / 2, 960)

    def test_result_popup_gets_the_blank_spot(self):
        press = known_popups.pick(_ocr_boxes(self.engine, self.frame("result_tw_2k.jpg")))
        self.assertEqual(known_popups.REPEAT_RESULT_LABEL, press.label)
        # Live: a tap at (169, 615) closed it.
        self.assertLess(press.box.x, 400)
        self.assertAlmostEqual(600, press.box.y, delta=60)

    def test_no_press_on_the_other_pages(self):
        for name in (
            "home_running_tw_2k.jpg",
            "home_done_tw_2k.jpg",
            "fishing_dock_tw_2k.jpg",
            "fiend_lobby_tw_2k.jpg",
        ):
            with self.subTest(picture=name):
                boxes = _ocr_boxes(self.engine, self.frame(name))
                self.assertIsNone(pvp_repeat.interrupt_cancel_box(boxes))
                self.assertIsNone(known_popups.repeat_result_spot(boxes))

    def test_square_card_found_on_the_collection_shelf(self):
        # 简中 4K 珍藏集 pictures (2026-10-21), as 1080p.
        folder = FIXTURES / "redemption_tower"
        for name, expected in (
            ("collection_scrolled_4k.jpg", (528, 580)),
            ("collection_evil_castle_playing_4k.jpg", (528, 740)),
        ):
            with self.subTest(picture=name):
                frame = self.frame(name, folder)
                if frame.shape[1] != 1920:
                    frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA)
                task = _OcrTask(self.engine, [frame])
                point = guard._shelf_square_point(task, frame, {})
                self.assertIsNotNone(point)
                self.assertAlmostEqual(expected[0], point[0], delta=20)
                self.assertAlmostEqual(expected[1], point[1], delta=20)

    def test_no_square_card_on_home(self):
        frame = self.frame("home_running_tw_2k.jpg")
        task = _OcrTask(self.engine, [frame])
        self.assertIsNone(guard._shelf_square_point(task, frame, {}))


class GuardTest(unittest.TestCase):
    def _task(self, state):
        calls = []
        task = SimpleNamespace(
            log_info=lambda *_a, **_k: None,
            calls=calls,
        )
        return task, calls

    def test_states(self):
        cases = (
            (None, guard.FREE, []),
            (pvp_repeat.RepeatState(pvp_repeat.RUNNING, 1, 3), guard.RUNNING, []),
            (pvp_repeat.RepeatState(pvp_repeat.DONE, 3, 3), guard.FREE, ["close"]),
        )
        original_read = guard.read_home_repeat
        original_close = guard.close_repeat_result
        try:
            for state, verdict, closed in cases:
                with self.subTest(state=state):
                    task, calls = self._task(state)
                    guard.read_home_repeat = lambda _task, _frame=None, s=state: s
                    guard.close_repeat_result = lambda _task, _label, _repeat=None: calls.append("close") or True
                    self.assertEqual(verdict, guard.before_recent_cartridge(task, "测试"))
                    self.assertEqual(closed, calls)
        finally:
            guard.read_home_repeat = original_read
            guard.close_repeat_result = original_close

    def test_a_read_error_is_free(self):
        task = SimpleNamespace(capture_frame=lambda: (_ for _ in ()).throw(OSError("x")))
        self.assertEqual(guard.FREE, guard.before_recent_cartridge(task, "测试"))


def _quick_switch_task(verdict, events, *, left_no_field=False):
    from src.tasks.BaseBD2Task import CartridgeSpecialPageResult

    return SimpleNamespace(
        _recent_cartridge_guard=lambda label: events.append(("guard", label)) or verdict,
        _square_by_collection=lambda label, _home: events.append("collection") or True,
        _recent_cartridge_left_no_field=lambda _home: left_no_field,
        _quick_switch_from_collection=lambda *a: events.append("from_collection") or True,
        _press_field_quick_switch_by_keycaps=lambda: False,
        _recent_cartridge_is_pvp=lambda: False,
        _sleep_after_recognition=lambda: None,
        info_set=lambda *_a: None,
        log_info=lambda *_a, **_k: None,
        operate_click=lambda *a, **_k: events.append(("click", a)),
        _handle_recent_cartridge_special_pages=lambda **_k: CartridgeSpecialPageResult.ABSENT,
        _retry_recent_cartridge_entry=lambda **_k: events.append("retry") or False,
        _quick_switch_by_key=lambda *_a, **_k: events.append("keys") or False,
        _save_flow_diagnostic=lambda _n: events.append("diagnostic"),
        tap_key=lambda key, after_sleep=0.0: events.append(("key", key)) or True,
    )


class QuickSwitcherTest(unittest.TestCase):
    def test_running_battles_go_through_the_collection(self):
        from src.tasks.BaseBD2Task import BaseBD2Task

        events = []
        opened = BaseBD2Task.open_cartridge_quick_switcher(
            _quick_switch_task(guard.RUNNING, events),
            ensure_home=lambda: True,
            click_quick_switch=lambda: events.append("quick") or True,
            confirm_quick_switch_page=lambda: True,
        )
        self.assertTrue(opened)
        self.assertEqual([("guard", "进卡带"), "collection", "quick"], events)

    def test_free_home_presses_the_recent_card_as_before(self):
        from src.tasks.BaseBD2Task import CARTRIDGE_RECENT_ENTRY_POINT, BaseBD2Task

        events = []
        BaseBD2Task.open_cartridge_quick_switcher(
            _quick_switch_task(guard.FREE, events),
            ensure_home=lambda: True,
            click_quick_switch=lambda: events.append("quick") or True,
            confirm_quick_switch_page=lambda: True,
        )
        self.assertEqual(
            [("guard", "进卡带"), ("click", CARTRIDGE_RECENT_ENTRY_POINT), "quick"], events
        )

    def test_recent_card_with_no_field_goes_through_the_collection(self):
        # FISHING VOYAGE → 码头 (2K 2026-12-10): no F or P there.
        from src.tasks.BaseBD2Task import BaseBD2Task

        events = []
        opened = BaseBD2Task.open_cartridge_quick_switcher(
            _quick_switch_task(guard.FREE, events, left_no_field=True),
            ensure_home=lambda: True,
            click_quick_switch=lambda: events.append("quick") or False,
            confirm_quick_switch_page=lambda: False,
            home_shown=lambda: False,
        )
        self.assertTrue(opened)
        self.assertIn("from_collection", events)
        self.assertNotIn("keys", events)

    def test_a_loading_field_still_gets_the_keys(self):
        from src.tasks.BaseBD2Task import BaseBD2Task

        events = []
        BaseBD2Task.open_cartridge_quick_switcher(
            _quick_switch_task(guard.FREE, events, left_no_field=False),
            ensure_home=lambda: True,
            click_quick_switch=lambda: False,
            confirm_quick_switch_page=lambda: False,
            home_shown=lambda: False,
        )
        self.assertIn("keys", events)
        self.assertNotIn("from_collection", events)

    def test_keys_never_send_f_while_battles_run(self):
        from src.tasks.BaseBD2Task import QUICK_SWITCH_KEY, RECENT_CARTRIDGE_KEY, BaseBD2Task

        events = []
        opened = BaseBD2Task._quick_switch_by_key(
            _quick_switch_task(guard.RUNNING, events),
            lambda: True,
            lambda: True,
            home_shown=lambda: True,
        )
        self.assertTrue(opened)
        self.assertNotIn(("key", RECENT_CARTRIDGE_KEY), events)
        self.assertEqual(
            [("guard", "快捷键进卡带"), "collection", ("key", QUICK_SWITCH_KEY)], events
        )

    def test_retry_never_presses_the_card_while_battles_run(self):
        from src.tasks.BaseBD2Task import BaseBD2Task

        events = []
        BaseBD2Task._retry_recent_cartridge_entry(
            _quick_switch_task(guard.RUNNING, events),
            ensure_home=lambda: True,
            click_quick_switch=lambda: events.append("quick") or True,
        )
        self.assertEqual([("guard", "重试进卡带"), "collection", "quick"], events)


class TradeSquareTest(unittest.TestCase):
    def _navigator(self, verdict, landings, events, recent_square=True):
        task = SimpleNamespace(
            config={},
            sleep=lambda *_a: None,
            log_info=lambda *_a, **_k: None,
            log_warning=lambda *_a, **_k: None,
            info_set=lambda *_a: None,
            operate_click=lambda *point, **_k: events.append(("click", point)),
            _recent_cartridge_is_pvp=lambda: False,
            _recent_cartridge_guard=lambda label: verdict,
            _square_by_collection=lambda label, home: events.append("collection") or True,
        )
        navigator = Navigator(task, SimpleNamespace(capture=lambda: None))
        navigator._status = lambda *_a: None
        # These cover a recent card that showed the square's logo but led
        # elsewhere; any other recent card is never pressed (test below).
        navigator._recent_card_is_square = lambda: recent_square
        navigator.return_home = lambda: (
            events.append("home") or NavigationResult(True, ScreenState.HOME, "")
        )
        navigator._open_story_quick_switcher = lambda category: (
            events.append(("switch", category))
            or NavigationResult(False, ScreenState.CARD_MENU, "")
        )
        landings = list(landings)
        navigator._wait_for_field_or_square = lambda: landings.pop(0)
        navigator.classify = lambda *_a: ScreenState.UNKNOWN
        return navigator

    def test_running_battles_never_press_the_recent_card(self):
        events = []
        result = self._navigator(guard.RUNNING, [], events)._enter_square()
        self.assertTrue(result.success, result.message)
        self.assertEqual(["home", "collection"], events)

    def test_no_field_page_the_trade_does_not_know_goes_home_the_generic_way(self):
        from src.tasks.BaseBD2Task import CARTRIDGE_RECENT_ENTRY_POINT

        events = []
        navigator = self._navigator(guard.FREE, [None], events)
        # 主页 at the start; the 码头 after the press is no page it knows.
        answers = [
            NavigationResult(True, ScreenState.HOME, ""),
            NavigationResult(False, ScreenState.UNKNOWN, "未执行点击"),
        ]
        navigator.return_home = lambda: events.append("home") or answers.pop(0)
        navigator._generic_home = lambda why: events.append("generic") or True
        result = navigator._enter_square()
        self.assertTrue(result.success, result.message)
        self.assertEqual(
            ["home", ("click", CARTRIDGE_RECENT_ENTRY_POINT), "home", "generic", "collection"],
            events,
        )

    def test_recent_card_that_is_not_the_square_is_never_pressed(self):
        # Leo 2026-12-12: 钓鱼的码头 as the recent card cost 22 s.
        events = []
        result = self._navigator(guard.FREE, [], events, recent_square=False)._enter_square()
        self.assertTrue(result.success, result.message)
        self.assertEqual(["home", "collection"], events)

    def test_recent_card_with_no_field_is_not_pressed_again(self):
        from src.tasks.BaseBD2Task import CARTRIDGE_RECENT_ENTRY_POINT

        events = []
        result = self._navigator(guard.FREE, [None], events)._enter_square()
        self.assertTrue(result.success, result.message)
        self.assertEqual(
            ["home", ("click", CARTRIDGE_RECENT_ENTRY_POINT), "home", "collection"], events
        )


if __name__ == "__main__":
    unittest.main()
