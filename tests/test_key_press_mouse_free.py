"""Player 2026-12-08 (v0.5.31, 每周偷窃 / 跑图顺便偷窃): 「人物在移动的时候 我的鼠标
会卡住 没办法正常操控 做别的事会被中断」.

Cause: every key press (each 0.3 s WASD step of the minimap walk, every
shortcut tap) ran through ``operate(block=True, restore_cursor=True)``, so
the player's mouse was held (mouse_guard in the takeover hook, BlockInput
without it) for the whole press, about 0.7 s with the front change, and the
cursor was put back afterwards.  A walk is hundreds of such steps: the mouse
was held most of the time.  A key press never moves the cursor, so nothing
needs holding (推剧情's keys never held it, Leo 2026-11-07 「那最少滑鼠要可以」).
"""

import ast
import inspect
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base
from src.tasks.BaseBD2Task import BaseBD2Task
from src.utils import mouse_guard

ROOT = Path(__file__).resolve().parents[1]


def _reset():
    mouse_guard.set_hooked(False)
    while mouse_guard.active():
        mouse_guard.stop()
    mouse_guard._depth = 0
    mouse_guard._last_player_mouse = 0.0
    mouse_guard._tool_busy = 0
    mouse_guard._tool_until = 0.0


def _key_task(fronts=None, waits=None):
    calls = []
    fronts = iter(fronts or [True, True, True, True])
    task = SimpleNamespace(
        _wait_unlocked=lambda: True,
        _bring_game_to_foreground=lambda: True,
        _game_in_foreground=lambda: next(fronts),
        log_info=lambda *_a, **_k: None,
        info_set=lambda *_a: None,
        log_warning=lambda *_a, **_k: None,
        sleep=lambda _s: None,
        _wait_player_mouse=lambda: (waits.append(True) if waits is not None else None) or 0.0,
    )

    def operate(action, **kwargs):
        calls.append(kwargs)
        return action()

    task.operate = operate
    return task, calls


def _api(keys):
    return SimpleNamespace(
        MapVirtualKey=lambda code, kind: 17,
        keybd_event=lambda code, scan, flags, extra: keys.append((code, flags)),
    )


class KeyPressesLeaveTheMouseAloneTest(unittest.TestCase):
    """The walk's steps and every shortcut tap: no hold, no cursor put back."""

    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def test_one_key_walk_step(self):
        task, calls = _key_task()
        keys = []
        with mock.patch.dict("sys.modules", {"win32api": _api(keys)}):
            self.assertTrue(BaseBD2Task._send_game_key(task, 0x57, 0.0))
        self.assertEqual([{"block": False, "restore_cursor": False, "cursor": False}], calls)
        self.assertEqual(2, len(keys))  # down and up

    def test_two_key_walk_step_of_the_minimap_walk(self):
        task, calls = _key_task()
        keys = []
        with mock.patch.dict("sys.modules", {"win32api": _api(keys)}):
            self.assertTrue(BaseBD2Task._send_game_keys(task, [(0x57, 0.0), (0x44, 0.0)]))
        self.assertEqual([{"block": False, "restore_cursor": False, "cursor": False}], calls)
        self.assertEqual(4, len(keys))

    def test_the_constant_says_no_hold(self):
        self.assertEqual({"block": False, "restore_cursor": False, "cursor": False}, base.KEY_PRESS_OPERATE)

    def test_a_press_that_lost_the_front_waits_for_the_player_before_taking_it_again(self):
        # The player clicked their own window during the step (their mouse is
        # free now): the second press first waits until their mouse is still.
        waits = []
        task, _calls = _key_task(fronts=[False, True], waits=waits)
        keys = []
        with mock.patch.dict("sys.modules", {"win32api": _api(keys)}):
            self.assertTrue(BaseBD2Task._send_game_key(task, 0x57, 0.0))
        self.assertEqual(1, len(waits))
        self.assertEqual(4, len(keys))

    def test_a_press_that_kept_the_front_does_not_wait_again(self):
        waits = []
        task, _calls = _key_task(fronts=[True], waits=waits)
        with mock.patch.dict("sys.modules", {"win32api": _api([])}):
            self.assertTrue(BaseBD2Task._send_game_keys(task, [(0x57, 0.0), (0x44, 0.0)]))
        self.assertEqual([], waits)


class _Task(BaseBD2Task):
    @property
    def executor(self):
        return self._executor


def _task(interaction=None):
    task = object.__new__(_Task)
    task._executor = SimpleNamespace(interaction=interaction, current_task=None)
    task.info_set = lambda *_a: None
    task.log_info = mock.Mock()
    task.sleep = lambda _s: None
    task._mouse_button_held = lambda: False
    return task


class PlayerMouseDuringAKeyPressTest(unittest.TestCase):
    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def test_moving_the_mouse_during_a_walk_step_is_the_players(self):
        # So the next step waits for it (「等鼠标停下再按」) instead of
        # taking the front from under a moving hand.
        mouse_guard.set_hooked(True)
        task = _task()
        task.operate(lambda: mouse_guard.note_player_mouse(), cursor=False)
        self.assertFalse(mouse_guard.mouse_quiet())

    def test_a_click_still_takes_its_own_cursor_echo_as_the_tools(self):
        mouse_guard.set_hooked(True)
        task = _task()
        task.operate(lambda: mouse_guard.note_player_mouse())
        mouse_guard._tool_until = 0.0
        self.assertTrue(mouse_guard.mouse_quiet())


class InteractionHoldTest(unittest.TestCase):
    """What block / restore_cursor mean on the real interaction."""

    def setUp(self):
        _reset()
        self.addCleanup(_reset)

    def _interaction(self):
        import threading

        from src.interaction import BD2Interaction as module

        interaction = object.__new__(module.BD2Interaction)
        interaction._input_lock = threading.RLock()
        interaction._operating = False
        interaction.user32 = SimpleNamespace(BlockInput=mock.Mock())
        return module, interaction

    def test_key_press_holds_nothing_and_leaves_the_cursor_where_the_player_put_it(self):
        mouse_guard.set_hooked(True)
        module, interaction = self._interaction()
        held = []
        with (
            mock.patch.object(module, "GetCursorPos", return_value=(10, 10)),
            mock.patch.object(module, "SetCursorPos") as put_back,
            mock.patch.object(module, "_in_clone", return_value=False, create=True),
        ):
            interaction.operate(lambda: held.append(mouse_guard.active()), block=False, restore_cursor=False)
        self.assertEqual([False], held)
        put_back.assert_not_called()
        interaction.user32.BlockInput.assert_not_called()

    def test_old_way_held_the_mouse_for_the_whole_step(self):
        # The cause, kept as a record: block=True holds it while the key is down.
        mouse_guard.set_hooked(True)
        module, interaction = self._interaction()
        held = []
        with (
            mock.patch.object(module, "GetCursorPos", return_value=(10, 10)),
            mock.patch.object(module, "SetCursorPos") as put_back,
            mock.patch.object(module, "_in_clone", return_value=False, create=True),
        ):
            interaction.operate(lambda: held.append(mouse_guard.active()), block=True, restore_cursor=True)
        self.assertEqual([True], held)
        put_back.assert_called_once()


_MOUSE_WORDS = ("SetCursorPos", "mouse_event", ".click(", ".scroll(", "swipe", "mouse_down", "SendInput")


class NoKeyPressHoldsTheMouseTest(unittest.TestCase):
    """The whole class: any press that only sends keys must not hold the
    player's mouse or put the cursor back (src/ scan)."""

    def test_key_only_operate_calls(self):
        offenders = []
        for path in sorted((ROOT / "src").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if ".operate(" not in text:
                continue
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                body = ast.get_source_segment(text, node) or ""
                if "keybd_event" not in body or any(word in body for word in _MOUSE_WORDS):
                    continue
                for call in ast.walk(node):
                    if not (
                        isinstance(call, ast.Call)
                        and isinstance(call.func, ast.Attribute)
                        and call.func.attr == "operate"
                    ):
                        continue
                    words = ast.get_source_segment(text, call) or ""
                    if "KEY_PRESS_OPERATE" in words:
                        continue
                    kwargs = {k.arg: k.value for k in call.keywords if k.arg}
                    block = kwargs.get("block")
                    restore = kwargs.get("restore_cursor")
                    if not (
                        isinstance(block, ast.Constant)
                        and block.value is False
                        and isinstance(restore, ast.Constant)
                        and restore.value is False
                    ):
                        offenders.append(f"{path.relative_to(ROOT)}:{call.lineno} {node.name}")
        self.assertEqual([], offenders)

    def test_scan_sees_the_two_base_key_senders(self):
        source = inspect.getsource(BaseBD2Task)
        self.assertEqual(2, source.count("**KEY_PRESS_OPERATE)"))


if __name__ == "__main__":
    unittest.main()
