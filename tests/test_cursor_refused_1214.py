"""A press whose cursor move Windows refuses no longer ends the item.

Player v0.5.46 2026-12-14 23:17 (每周跑图 · 点击最近卡带, on 主页):
「(232, 'SetCursorPos', '管道正在被关闭。')」 then 「restore cursor exception」.
SetCursorPos only works while the tool's desktop is the input desktop; a PC
locked, on the UAC or Ctrl+Alt+Del screen or under a screen saver refuses
it.  Key presses already waited for the unlock (_wait_unlocked); a click
raised straight through operate() and the item failed.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

from src.tasks import BaseBD2Task as base
from src.tasks.BaseBD2Task import BaseBD2Task


class _WinError(Exception):
    """pywintypes.error's shape: (code, function, words)."""


def _refused(call="SetCursorPos"):
    return _WinError(232, call, "管道正在被关闭。")


class _Interaction:
    def __init__(self, failures):
        self.failures = list(failures)
        self.calls = 0

    def operate(self, func, block=True, restore_cursor=True):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return func()


def _task(interaction):
    task = SimpleNamespace(
        executor=SimpleNamespace(interaction=interaction),
        warnings=[],
        slept=[],
        unlock_waits=[],
        _wait_player_mouse=lambda: 0.0,
    )
    task.log_warning = lambda text, *a, **k: task.warnings.append(text)
    task.sleep = task.slept.append
    task._wait_unlocked = lambda what="按键": task.unlock_waits.append(what) or True
    task._wait_cursor_back = lambda call, exc: BaseBD2Task._wait_cursor_back(task, call, exc)
    return task


class CursorRefusedTest(unittest.TestCase):
    def test_reads_the_cursor_calls_only(self):
        self.assertEqual("SetCursorPos", base.cursor_call_refused(_refused()))
        self.assertEqual("GetCursorPos", base.cursor_call_refused(_refused("GetCursorPos")))
        self.assertEqual("", base.cursor_call_refused(_WinError(5, "OpenProcess", "拒绝访问")))
        self.assertEqual("", base.cursor_call_refused(ValueError("x")))
        self.assertEqual("", base.cursor_call_refused(RuntimeError()))

    def test_unlocked_pc_pauses_and_presses_again(self):
        interaction = _Interaction([_refused()])
        task = _task(interaction)
        with mock.patch.object(base, "_input_desktop_open", return_value=True):
            result = BaseBD2Task.operate(task, lambda: "pressed", cursor=True)
        self.assertEqual("pressed", result)
        self.assertEqual(2, interaction.calls)
        self.assertEqual([base.CURSOR_REFUSED_PAUSE_SECONDS], task.slept)
        self.assertIn("SetCursorPos 出错 232", task.warnings[0])
        self.assertEqual([], task.unlock_waits)

    def test_locked_pc_waits_for_unlock_then_presses(self):
        interaction = _Interaction([_refused()])
        task = _task(interaction)
        with mock.patch.object(base, "_input_desktop_open", return_value=False):
            result = BaseBD2Task.operate(task, lambda: "pressed")
        self.assertEqual("pressed", result)
        self.assertEqual(["鼠标点击"], task.unlock_waits)
        self.assertEqual(2, interaction.calls)

    def test_refused_twice_fails_in_player_words(self):
        interaction = _Interaction([_refused(), _refused()])
        task = _task(interaction)
        with mock.patch.object(base, "_input_desktop_open", return_value=True):
            with self.assertRaises(RuntimeError) as caught:
                BaseBD2Task.operate(task, lambda: "pressed")
        words = str(caught.exception)
        self.assertIn("Windows 不让工具移动鼠标", words)
        self.assertIn("UAC", words)
        self.assertEqual(2, interaction.calls)

    def test_still_locked_after_the_wait_fails_without_pressing(self):
        interaction = _Interaction([_refused()])
        task = _task(interaction)
        task._wait_unlocked = lambda what="按键": False
        with mock.patch.object(base, "_input_desktop_open", return_value=False):
            with self.assertRaises(RuntimeError) as caught:
                BaseBD2Task.operate(task, lambda: "pressed")
        self.assertIn("电脑锁屏了", str(caught.exception))
        self.assertEqual(1, interaction.calls)

    def test_other_errors_pass_through_untouched(self):
        interaction = _Interaction([ValueError("boom")])
        task = _task(interaction)
        with self.assertRaises(ValueError):
            BaseBD2Task.operate(task, lambda: "pressed")
        self.assertEqual(1, interaction.calls)
        self.assertEqual([], task.warnings)

    def test_wait_unlocked_names_the_click(self):
        info = {}
        task = SimpleNamespace(
            info_set=info.__setitem__,
            log_warning=lambda text, *a, **k: info.setdefault("warn", text),
            log_info=lambda *a, **k: None,
            sleep=lambda s: None,
            _frozen_watch=None,
        )
        states = iter([False, True, True])
        with mock.patch.object(base, "_input_desktop_open", side_effect=lambda: next(states)):
            self.assertTrue(BaseBD2Task._wait_unlocked(task, what="鼠标点击"))
        self.assertIn("不让鼠标点击送到游戏", info["warn"])
        self.assertEqual("电脑锁屏中，等解锁再按", info["鼠标点击"])


if __name__ == "__main__":
    unittest.main()
