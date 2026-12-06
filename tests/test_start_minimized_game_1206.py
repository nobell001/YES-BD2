"""A minimized game is shown again before a start (player 2026-12-06).

「我已经链接到游戏，但为什么我推剧情执行不了，启动后等一段时间就超时了，
啥反应也没有」: ok's start looks at the game every 2 s and a minimized window
never passes, so 推剧情 (which never brought the game to front) waited
打开游戏最长等多久 twice and timed out.  Same class: 定时启动 / 打开就自动跑
(no window brought forward since 2026-12-04) with the game minimized.
No game text is read here, so there is nothing 繁中/简中 to tell apart.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import win32con
import win32gui

from src.tasks import MainStoryTask as story
from src.ui.shell import actions, clone_flow, data

ROOT = Path(__file__).resolve().parents[1]


class FakeGame:
    """IsIconic answers in turn; ShowWindow calls are written down."""

    def __init__(self, iconic):
        self.iconic = list(iconic)
        self.shown: list[tuple[int, int]] = []
        self.events: list[str] = []

    def is_iconic(self, _hwnd):
        return self.iconic.pop(0) if len(self.iconic) > 1 else self.iconic[0]

    def show(self, hwnd, how):
        self.shown.append((hwnd, how))
        self.events.append(f"show {how}")


class ShowMinimizedGameTest(unittest.TestCase):
    def run_helper(self, iconic, pressed):
        game = FakeGame(iconic)
        with (
            mock.patch.object(clone_flow, "_game_window", return_value=42),
            mock.patch.object(win32gui, "IsIconic", side_effect=game.is_iconic),
            mock.patch.object(win32gui, "ShowWindow", side_effect=game.show),
            mock.patch("src.tasks.BaseBD2Task._set_foreground_attached") as front,
        ):
            answer = actions.show_minimized_game(pressed, sleep=lambda _s: None)
        return answer, game, front

    def test_a_minimized_game_comes_back_behind_the_window_in_front(self):
        for pressed in (True, False):
            answer, game, front = self.run_helper([True, False], pressed)
            self.assertEqual("restored", answer)
            self.assertEqual([(42, win32con.SW_SHOWNOACTIVATE)], game.shown)
            front.assert_not_called()

    def test_a_game_not_minimized_is_left_alone(self):
        answer, game, front = self.run_helper([False], True)
        self.assertEqual("", answer)
        self.assertEqual([], game.shown)
        front.assert_not_called()

    def test_full_screen_that_minimizes_again_comes_to_front_on_a_press(self):
        answer, game, front = self.run_helper([True, True], True)
        self.assertEqual("front", answer)
        self.assertEqual([(42, win32con.SW_SHOWNOACTIVATE), (42, win32con.SW_RESTORE)], game.shown)
        front.assert_called_once_with(42)

    def test_nobody_pressed_never_takes_the_front(self):
        answer, game, front = self.run_helper([True, True], False)
        self.assertEqual("still", answer)
        self.assertEqual([(42, win32con.SW_SHOWNOACTIVATE)], game.shown)
        front.assert_not_called()

    def test_no_game_or_an_error_never_blocks_the_start(self):
        with mock.patch.object(clone_flow, "_game_window", return_value=None):
            self.assertEqual("", actions.show_minimized_game(True))
        with mock.patch.object(clone_flow, "_game_window", side_effect=OSError("denied")):
            self.assertEqual("", actions.show_minimized_game(True))


class StartShowsTheGameFirstTest(unittest.TestCase):
    """The game is shown before ok's start looks at it."""

    def start(self, task, **kwargs):
        events: list[str] = []
        controller = SimpleNamespace(start=lambda _task: events.append("ok start"))
        og = SimpleNamespace(app=SimpleNamespace(start_controller=controller))
        with (
            mock.patch.object(actions, "show_minimized_game", side_effect=lambda p: events.append(f"show {p}")),
            mock.patch.object(actions, "bring_game_to_front", side_effect=lambda: events.append("front")),
            mock.patch.object(data, "busy", return_value=False),
            mock.patch.object(data, "og", return_value=og),
            mock.patch.object(clone_flow, "busy_in_clone", return_value=False),
            mock.patch.object(clone_flow, "restart_outdated_clone", return_value=False),
            mock.patch.object(clone_flow, "hand_to_clone", return_value=False),
            mock.patch.object(clone_flow, "end_idle_clone", return_value=True),
            mock.patch.object(actions, "rearm_login_for_closed_game"),
            mock.patch("src.ui.shell.fps_notice.go_ahead", return_value=True),
            mock.patch("src.utils.clone_desktop.in_clone", return_value=False),
        ):
            self.assertTrue(actions.start(task, **kwargs))
        return events

    def story_task(self):
        return SimpleNamespace(
            name=story.LABEL, enabled=False, paused=False, stays_behind=story.MainStoryTask.stays_behind, config={}
        )

    def test_story_start_shows_a_minimized_game_but_never_raises_it(self):
        events = self.start(self.story_task(), window=object())
        self.assertEqual(["show True", "ok start"], events)

    def test_a_start_nobody_pressed_shows_it_without_the_front(self):
        task = SimpleNamespace(name="一键日常", enabled=False, paused=False, config={})
        events = self.start(task, window=None, by_player=False)
        self.assertEqual(["show False", "ok start"], events)

    def test_other_pressed_starts_still_come_to_front(self):
        task = SimpleNamespace(name="领取邮件", enabled=False, paused=False, config={})
        events = self.start(task, window=object())
        self.assertEqual(["show True", "ok start", "front"], events)

    def test_resuming_a_paused_story_shows_it_too(self):
        task = self.story_task()
        task.enabled, task.paused = True, True
        task.unpause = lambda: None
        with (
            mock.patch.object(actions, "show_minimized_game") as show,
            mock.patch.object(actions, "bring_game_to_front") as front,
        ):
            self.assertTrue(actions.start(task, window=object()))
        show.assert_called_once_with(True)
        front.assert_not_called()


class EveryStartGoesThroughItTest(unittest.TestCase):
    def test_actions_start_is_the_only_ok_start_for_a_task(self):
        """Other ok starts pass None (only unpause trigger tasks such as the
        auto-login, which waits for the game itself)."""
        calls = []
        for path in (ROOT / "src").rglob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "start_controller.start(" in line and not line.lstrip().startswith(("#", "def ")):
                    calls.append((path.relative_to(ROOT).as_posix(), line.strip()))
        others = [call for call in calls if call[0] != "src/ui/shell/actions.py"]
        self.assertTrue(others)
        for path, line in others:
            self.assertIn("start(None)", line, path)


if __name__ == "__main__":
    unittest.main()
