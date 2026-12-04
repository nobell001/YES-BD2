"""After a remote stream ends, the game takes no posted click (player v0.4.26
2026-12-02, 简中, 1920x1080 windowed at 125%, no 桌面分身).

The player's 问题摘要: 每日跑商 finished, the way home stopped on the shop
page with 「恢复主页：商店页的返回、补按和 Esc 都没反应，画面一直没变，回不到
主页。」  Their own words: 「正常好像是可以，我远程串流退出串流之后就会有问题」.

Clicks reach the game as posted messages (``BD2Interaction.click``), not as
the player's mouse.  Which part of the game's input the stream left stuck is
not proven (no report pack, no 「Windows 那边看到」 line); what is known is
that runs without streaming are fine.  So once the posted back, its 补按 and
Esc all left the screen as it was, the back is pressed once more with the
real mouse, the player's own way, after any key or mouse button Windows still
reports held is let go.  The stop line now carries what Windows saw.

No screen words are new here: 繁中 and 简中 clients take the same path.
"""

import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import BaseBD2Task as base
from src.tasks import recovery
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator

FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "map_trade"
    / "trade_shop"
    / "sell_page_back_dead_player_1080_v046.jpg"
)


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 0.5
        return self.now


def _shop_navigator(test, real_click):
    """The trade navigator on a shop page that ignores every posted press;
    ``real_click`` decides whether the real mouse closes it."""

    patcher = mock.patch("src.tasks.map_trade.navigator_trade.monotonic", _Clock())
    patcher.start()
    test.addCleanup(patcher.stop)
    frame = cv2.imread(str(FIXTURE))
    presses, logs = [], []
    state = {"screen": ScreenState.SHOP}

    def real(point, label):
        presses.append(("真鼠标", label))
        return real_click(state)

    task = SimpleNamespace(
        config={},
        operate_click=lambda *a, **_k: presses.append(("click", *a)),
        sleep=lambda *_a: None,
        log_info=lambda message, **_k: logs.append(message),
        log_warning=lambda message, **_k: logs.append(message),
        tap_escape=lambda after_sleep=0.0: presses.append("Esc") or True,
        real_mouse_click=real,
        say_why_presses_did_nothing=lambda *a, **k: presses.append("say_why") or "",
    )
    navigator = Navigator(task, SimpleNamespace(capture=lambda: frame))
    navigator._status = lambda *_a: None
    navigator._close_sale_dialog_before_return = lambda: True
    navigator._click_shop_close_control = lambda after_sleep=0.0: presses.append("返回")
    navigator._wait_for_ocr_keywords = lambda *_a, **_k: False
    navigator._discount_close_dialog_shown = lambda: False
    navigator._shop_state_at_once = lambda: None  # the screen comes from classify here
    navigator.classify_trade = lambda *_a: state["screen"]
    navigator.classify = lambda *_a: state["screen"]
    return navigator, presses, logs


class ShopBackRealMouseTest(unittest.TestCase):
    def test_real_mouse_closes_the_shop_the_posted_presses_did_not(self):
        def closes(state):
            state["screen"] = ScreenState.MERCHANT_DIALOG
            return True

        navigator, presses, logs = _shop_navigator(self, closes)
        closed = navigator._press_shop_back(
            navigator._shop_close_answered, navigator._back_at_merchant_after_close
        )
        # Before: back, 补按, Esc and False (the run stopped on the shop).
        self.assertTrue(closed)
        self.assertEqual(["返回", "返回", "Esc", ("真鼠标", "跑商：商店的返回")], presses)
        self.assertTrue(any("真鼠标点了商店的返回" in line for line in logs), logs)

    def test_still_the_shop_then_windows_is_asked_why(self):
        navigator, presses, _logs = _shop_navigator(self, lambda _state: True)
        closed = navigator._press_shop_back(
            navigator._shop_close_answered, navigator._back_at_merchant_after_close
        )
        self.assertFalse(closed)
        self.assertEqual(["返回", "返回", "Esc", ("真鼠标", "跑商：商店的返回"), "say_why"], presses)

    def test_real_mouse_refused_goes_on_as_before(self):
        navigator, presses, _logs = _shop_navigator(self, lambda _state: False)
        self.assertFalse(
            navigator._press_shop_back(
                navigator._shop_close_answered, navigator._back_at_merchant_after_close
            )
        )
        self.assertEqual("say_why", presses[-1])

    def test_one_real_press_per_pass(self):
        navigator, presses, _logs = _shop_navigator(self, lambda _state: True)
        navigator.return_home()
        self.assertEqual(1, sum(1 for press in presses if isinstance(press, tuple) and press[0] == "真鼠标"))

    def test_a_late_close_dialog_is_answered_not_real_clicked(self):
        navigator, presses, _logs = _shop_navigator(self, lambda _state: True)
        shown = iter([False, False, True])
        navigator._discount_close_dialog_shown = lambda: next(shown, True)
        navigator._press_shop_back(navigator._shop_close_answered, navigator._back_at_merchant_after_close)
        self.assertNotIn(("真鼠标", "跑商：商店的返回"), presses)


class HeldInputsTest(unittest.TestCase):
    def test_reads_what_windows_holds(self):
        held = base._held_inputs(lambda code: 0x8000 if code in (0x12, 0x01) else 0)
        self.assertEqual(["Alt", "鼠标左键"], [word for _code, word, _up in held])
        self.assertEqual("Alt、鼠标左键", base._held_words(held))

    def test_nothing_held_nothing_sent(self):
        sent = []
        released = base._release_held_inputs(
            [], keybd_event=lambda *a: sent.append(a), mouse_event=lambda *a: sent.append(a)
        )
        self.assertEqual([], released)
        self.assertEqual([], sent)

    def test_alt_and_left_button_let_go_quietly(self):
        keys, mouse = [], []
        held = base._held_inputs(lambda code: 0x8000 if code in (0x12, 0x01) else 0)
        base._release_held_inputs(
            held, keybd_event=lambda *a: keys.append(a), mouse_event=lambda *a: mouse.append(a)
        )
        # An unassigned key first, so the lone Alt release opens no menu.
        self.assertEqual((base.QUIET_KEY_CODE, 0, 0, 0), keys[0])
        self.assertEqual((base.QUIET_KEY_CODE, 0, 0x0002, 0), keys[1])
        self.assertEqual((0x12, 0, 0x0002, 0), keys[2])
        self.assertEqual([(0x0004, 0, 0, 0, 0)], mouse)  # MOUSEEVENTF_LEFTUP

    def test_ctrl_alone_needs_no_quiet_key(self):
        keys = []
        held = base._held_inputs(lambda code: 0x8000 if code == 0x11 else 0)
        base._release_held_inputs(held, keybd_event=lambda *a: keys.append(a), mouse_event=lambda *a: None)
        self.assertEqual([(0x11, 0, 0x0002, 0)], keys)


class RealMouseClickTest(unittest.TestCase):
    def _task(self, in_front=True, on_game=True):
        logs, operated = [], []
        capture = SimpleNamespace(get_abs_cords=lambda x, y: (x + 100, y + 200))
        task = SimpleNamespace(
            width=1920,
            height=1080,
            executor=SimpleNamespace(interaction=SimpleNamespace(capture=capture)),
            log_info=lambda message, **_k: logs.append(message),
            info_set=lambda *a: None,
            _bring_game_to_foreground=lambda: in_front,
            _foreground_why="最前面是 x.exe（X），Windows 拒绝把游戏换到前面",
            _point_on_game=lambda _point: on_game,
            operate=lambda action, **kw: operated.append(kw) or action(),
        )
        return task, logs, operated

    def _win32(self):
        events = []
        api = ModuleType("win32api")
        api.SetCursorPos = lambda point: events.append(("move", tuple(point)))
        api.mouse_event = lambda flag, *a: events.append(("mouse", flag))
        api.keybd_event = lambda code, scan, flag, extra: events.append(("key", code, flag))
        con = ModuleType("win32con")
        con.MOUSEEVENTF_LEFTDOWN = 0x0002
        con.MOUSEEVENTF_LEFTUP = 0x0004
        return events, {"win32api": api, "win32con": con}

    def test_presses_the_back_with_the_real_mouse(self):
        task, logs, operated = self._task()
        events, modules = self._win32()
        with (
            mock.patch.dict(sys.modules, modules),
            mock.patch.object(base, "_held_inputs", lambda state=None: []),
            mock.patch.object(base.time, "sleep", lambda *_a: None),
        ):
            pressed = base.BaseBD2Task.real_mouse_click(task, (0.0427, 0.0333), "跑商：商店的返回")
        self.assertTrue(pressed)
        self.assertEqual([("move", (182, 236)), ("mouse", 0x0002), ("mouse", 0x0004)], events)
        # The player's mouse is held off meanwhile and the cursor goes back.
        self.assertEqual([{"block": True, "restore_cursor": True}], operated)
        self.assertTrue(any("改用真鼠标点一下" in line for line in logs), logs)

    def test_lets_go_of_a_held_alt_first(self):
        task, logs, _operated = self._task()
        events, modules = self._win32()
        held = [(0x12, "Alt", 0)]
        with (
            mock.patch.dict(sys.modules, modules),
            mock.patch.object(base, "_held_inputs", lambda state=None: list(held)),
            mock.patch.object(base.time, "sleep", lambda *_a: None),
        ):
            base.BaseBD2Task.real_mouse_click(task, (0.05, 0.05), "恢复主页：左上角返回")
        self.assertEqual(("key", 0x12, 0x0002), events[2])
        self.assertLess(events.index(("key", 0x12, 0x0002)), events.index(("mouse", 0x0002)))
        self.assertTrue(any("Alt 还按着" in line for line in logs), logs)

    def test_no_real_press_when_the_game_is_not_in_front(self):
        task, logs, _operated = self._task(in_front=False)
        events, modules = self._win32()
        with (
            mock.patch.dict(sys.modules, modules),
            mock.patch.object(base, "_held_inputs", lambda state=None: []),
        ):
            self.assertFalse(base.BaseBD2Task.real_mouse_click(task, (0.05, 0.05), "跑商：商店的返回"))
        self.assertEqual([], [event for event in events if event[0] == "mouse"])
        self.assertTrue(any("没能换到最前面" in line for line in logs), logs)

    def test_no_real_press_where_another_window_covers_the_game(self):
        task, logs, _operated = self._task(on_game=False)
        events, modules = self._win32()
        with (
            mock.patch.dict(sys.modules, modules),
            mock.patch.object(base, "_held_inputs", lambda state=None: []),
            mock.patch.object(base, "_window_at_words", lambda _point: " note.exe（N）的窗口"),
        ):
            self.assertFalse(base.BaseBD2Task.real_mouse_click(task, (0.05, 0.05), "跑商：商店的返回"))
        self.assertEqual([], [event for event in events if event[0] == "mouse"])
        self.assertTrue(any("盖住" in line for line in logs), logs)


class StopLineSaysWhatWindowsSawTest(unittest.TestCase):
    def test_reason_carries_the_facts(self):
        task = SimpleNamespace(game_input_facts_words=lambda: "游戏有响应；游戏在最前面")
        self.assertEqual(
            "回不到主页（Windows 那边看到：游戏有响应；游戏在最前面）",
            recovery._with_windows_facts(task, "回不到主页"),
        )

    def test_no_facts_no_brackets(self):
        self.assertEqual("回不到主页", recovery._with_windows_facts(SimpleNamespace(), "回不到主页"))
        task = SimpleNamespace(game_input_facts_words=lambda: "")
        self.assertEqual("回不到主页", recovery._with_windows_facts(task, "回不到主页"))

    def test_held_keys_named_in_the_facts(self):
        task = SimpleNamespace(_game_window_handles=lambda: {1}, _game_in_foreground=lambda: True)
        with (
            mock.patch.object(base, "_game_hung", lambda _h: False),
            mock.patch.object(base, "_held_inputs", lambda state=None: [(0x12, "Alt", 0)]),
        ):
            facts = base._game_input_facts(task)
        self.assertIn("Windows 认为 Alt 还按着（串流或远程断开时可能没放开）", facts)


class RecoveryRealBackTest(unittest.TestCase):
    """The generic way home (not the trade navigator): back, H, Esc, then
    the back once with the real mouse."""

    def _recover(self, task, state=ScreenState.UNKNOWN):
        frame = np.full((1080, 1920, 3), 90, np.uint8)

        class FakeNavigator:
            def __init__(self, _task, _vision):
                self.vision = SimpleNamespace(capture=lambda: frame, click_client=lambda *a, **k: None)
                self.return_home_changed_nothing = False

            def _home_confirmation_signals(self, _frame):
                return (False, 0, 0.0, "")

            def classify(self):
                return state

            def clear_home_announcement(self, _frame, _clicks=0):
                return False

            def return_home(self):
                return NavigationResult(False, state, "")

        with (
            mock.patch.object(recovery, "Navigator", FakeNavigator),
            mock.patch.object(recovery, "Vision", lambda task: SimpleNamespace(ocr_boxes=lambda *a, **k: [])),
            mock.patch.object(recovery, "_handle_dialog", lambda *_a: "none"),
            mock.patch.object(recovery, "_keep_failure_picture", lambda *_a: None),
            mock.patch.object(recovery, "top_right_home_button", lambda *_a: None),
            mock.patch.object(recovery, "channel_button_at_back", lambda *_a: False),
            mock.patch.object(recovery, "monotonic", iter(range(0, 100000)).__next__),
        ):
            return recovery.recover_to_home(task)

    def _task(self, real_works=True):
        presses, logs = [], []
        task = SimpleNamespace(
            info_set=lambda *a: None,
            log_info=lambda message, **_k: logs.append(message),
            log_warning=lambda message, **_k: logs.append(message),
            sleep=lambda *_a: None,
            operate_click=lambda *a, **_k: presses.append("返回"),
            tap_key=lambda key, after_sleep=0.0: presses.append(key) or True,
            tap_escape=lambda after_sleep=0.0: presses.append("Esc") or True,
            release_move_keys=lambda after_sleep=0.0: True,
            real_mouse_click=lambda point, label: presses.append(("真鼠标", label)) or real_works,
            game_input_facts_words=lambda: "游戏有响应；游戏在最前面",
        )
        return task, presses, logs

    def test_real_back_once_after_esc(self):
        task, presses, _logs = self._task()
        self.assertFalse(self._recover(task))
        real = [index for index, press in enumerate(presses) if isinstance(press, tuple)]
        self.assertEqual(1, len(real), presses)
        self.assertEqual(("真鼠标", "恢复主页：左上角返回"), presses[real[0]])
        self.assertLess(presses.index("Esc"), real[0])
        self.assertLess(presses.index("H"), real[0])

    def test_stop_line_says_what_windows_saw(self):
        task, _presses, _logs = self._task()
        self._recover(task)
        self.assertIn("Windows 那边看到：游戏有响应；游戏在最前面", task._recovery_why)

    def test_without_the_real_mouse_the_old_order_stays(self):
        task, presses, _logs = self._task()
        del task.real_mouse_click
        self._recover(task)
        self.assertFalse(any(isinstance(press, tuple) for press in presses))


class StreamShapeHintTest(unittest.TestCase):
    """Player's own screenshot 2026-12-03: streaming with Sunshine 基地版 to
    an iPad turned the game into 1296x972 (4:3)."""

    def test_ipad_shape_names_the_stream(self):
        from src.utils import game_size

        text = game_size.message((1296, 972), "当前显示器无法容纳 1920×1080 游戏客户区。")
        self.assertIn("1296×972", text)
        self.assertIn("串流", text)
        self.assertIn("16:9", text)

    def test_sixteen_by_nine_says_nothing_of_streams(self):
        from src.utils import game_size

        for size in ((1600, 900), (1280, 720), (1366, 768)):
            self.assertNotIn("串流", game_size.message(size))
        self.assertEqual("", game_size.stream_hint((1600, 900)))
        self.assertNotEqual("", game_size.stream_hint((1680, 1050)))


if __name__ == "__main__":
    unittest.main()
