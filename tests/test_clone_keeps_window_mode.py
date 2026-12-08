"""桌面分身 never changes the game's own 画面模式.

A player on 2026-12-05 (简中, via Leo): 「我现在用那个系统镜像，怎么会把我游戏搞全屏，
怎么设置都换不回来窗口化」.  The tool in the clone pressed Alt+Enter on any
windowed game (twice per game window, and again for every new game window),
so 窗口模式 chosen in the game's 设置 was switched back to fullscreen.  Now
nothing sends Alt+Enter; a framed window that does not fit the clone's screen
is laid over it only for the run and given back when the run ends.
"""

import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from src.ui.traditional import to_simplified, to_traditional
from src.utils import game_size

ROOT = Path(__file__).resolve().parents[1]


def _executor(width=1920, height=1080):
    method = SimpleNamespace(width=width, height=height, connected=lambda: True)
    window = SimpleNamespace(exists=True, width=width, height=height)
    return SimpleNamespace(device_manager=SimpleNamespace(capture_method=method, hwnd_window=window))


class _Task:
    def __init__(self, found):
        self.executor = found
        self.info = {}
        self.infos = []
        self.warnings = []

    def info_set(self, key, value):
        self.info[key] = value

    def log_info(self, message, notify=False):
        self.infos.append(message)

    def log_warning(self, message, notify=False):
        self.warnings.append(message)


def _reset():
    game_size._last_notified["at"] = 0.0
    game_size._last_failed_fix.clear()
    game_size._last_failed_fix["at"] = 0.0
    game_size._to_restore.clear()


class NoAltEnterTest(unittest.TestCase):
    def test_nothing_in_the_tool_sends_alt_enter(self):
        # Alt+Enter toggles the game's own 全屏/窗口模式 and the game keeps it.
        offenders = [
            str(path.relative_to(ROOT))
            for path in (ROOT / "src").rglob("*.py")
            if re.search(r"\bVK_RETURN\b", path.read_text(encoding="utf-8"))
        ]
        self.assertEqual([], offenders)

    def test_clone_no_longer_switches_the_game_to_fullscreen(self):
        from src.ui.shell import clone_flow

        self.assertFalse(hasattr(clone_flow, "_make_game_fullscreen"))
        self.assertNotIn("fullscreen", clone_flow._publish.__code__.co_names)


class CloneCoverForRunTest(unittest.TestCase):
    def setUp(self):
        _reset()

    def tearDown(self):
        _reset()

    def _cover(self, found, why=""):
        calls = []

        def cover(target):
            calls.append(target)
            if not why:
                game_size._to_restore.clear()
                game_size._to_restore.update(
                    id=next(game_size._restore_ids),
                    manager=target.device_manager,
                    result="the framed window",
                    borderless=True,
                )
            return why

        cover.calls = calls
        return cover

    def test_framed_window_off_the_clone_screen_is_covered_then_given_back(self):
        found = _executor()
        task = _Task(found)
        cover = self._cover(found)
        given_back = []
        with game_size.fixed_for_run(
            task, off_screen=lambda e: True, cover=cover,
            restore=lambda entry: given_back.append(entry) or "",
        ):
            self.assertEqual([found], cover.calls)
            self.assertEqual([], given_back)
            self.assertEqual(game_size.clone_cover_message(), task.info[game_size.NOTICE_KEY])
        self.assertEqual(1, len(given_back))
        self.assertEqual("the framed window", given_back[0]["result"])
        self.assertEqual([], task.warnings)

    def test_window_that_fits_or_outside_the_clone_is_left_alone(self):
        found = _executor()
        task = _Task(found)
        cover = self._cover(found)
        with game_size.fixed_for_run(task, off_screen=lambda e: False, cover=cover):
            pass
        self.assertEqual([], cover.calls)
        self.assertEqual({}, task.info)

    def test_cover_that_failed_says_why_and_the_run_goes_on(self):
        found = _executor()
        task = _Task(found)
        cover = self._cover(found, why="游戏窗口已最小化，请先恢复窗口。")
        self.assertFalse(game_size.fix_or_warn(task, off_screen=lambda e: True, cover=cover))
        self.assertEqual(1, len(task.infos))
        self.assertIn("最小化", task.infos[0])
        self.assertEqual({}, game_size._to_restore)

    def test_outside_the_clone_nothing_is_checked(self):
        # Not in the clone (Linux test run: in_clone() is False).
        self.assertFalse(game_size.clone_window_off_screen(_executor()))

    def test_cover_keeps_the_games_own_size(self):
        seen = []
        original = game_size.resize_to_fix
        try:
            game_size.resize_to_fix = lambda e, target=None, fit_screen=False: (
                seen.append((target, fit_screen)) or ""
            )
            self.assertEqual("", game_size.cover_clone_screen(_executor(1920, 1080)))
            self.assertEqual("", game_size.cover_clone_screen(_executor(1919, 1080)))
            self.assertNotEqual("", game_size.cover_clone_screen(_executor(1467, 824)))
        finally:
            game_size.resize_to_fix = original
        self.assertEqual([((1920, 1080), True), ((1920, 1080), True)], seen)


class CoverMessageLanguagesTest(unittest.TestCase):
    """No game text is read; the notice reads right in both tool languages."""

    def test_simplified(self):
        text = to_simplified(game_size.clone_cover_message())
        self.assertIn("桌面分身", text)
        self.assertIn("跑完会改回原来的窗口", text)
        self.assertIn("画面模式", text)

    def test_traditional(self):
        text = to_traditional(game_size.clone_cover_message())
        self.assertIn("桌面分身", text)
        self.assertIn("跑完會改回原來的視窗", text)
        self.assertIn("畫面模式", text)


if __name__ == "__main__":
    unittest.main()
