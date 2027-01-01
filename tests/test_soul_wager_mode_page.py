"""魂之盘's page that asks 「PVE模式」 or 「PVP模式」 (game v2.42.10).

2K clone 2027-01-01, 繁中: the cartridge opened on it, the tool waited 25 s for
the board list, went home, tried again and gave up: 「卡在卡带机 → 魂之盘」.
Four entries, all the same.  The words are spelled alike in 简中 and 繁中.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import src.tasks.SoulWagerTask as module
from src.tasks.soul_wager import screen
from src.tasks.SoulWagerTask import SoulWagerTask


def box(name, x, y):
    return SimpleNamespace(name=name, x=x - 60, y=y - 15, width=120, height=30)


MODE_PAGES = {
    "简中": [box("PVE模式", 777, 571), box("PVP模式", 1140, 569)],
    "繁中": [box("PVE模式", 777, 571), box("PVP模式", 1140, 569), box("棋盤列表", 800, 687)],
}


class ModePageTaskTest(unittest.TestCase):
    def task(self, pages):
        """``pages``: what is shown, turned one on by each press."""
        task = object.__new__(SoulWagerTask)
        task.shown, task.pressed, task.logged = list(pages), [], []
        task.capture_frame = lambda: task.shown[0]
        task._boxes = lambda _roi, _name, frame=None: (
            task.shown[0] if isinstance(task.shown[0], list) else []
        )
        task._lobby = lambda: "lobby" if task.shown[0] == "lobby" else None
        task.log_info = task.logged.append
        task.sleep = lambda _seconds: None

        def click(x, y, after_sleep=0.0):
            task.pressed.append((x, y))
            if len(task.shown) > 1:
                task.shown.pop(0)

        task._click_reference = click
        return task

    def test_pve_is_pressed_and_the_lobby_follows(self):
        for language, page in MODE_PAGES.items():
            with (
                self.subTest(language=language),
                mock.patch.object(module.story_skip, "reading_of", lambda _frame: None),
            ):
                task = self.task([page, "lobby"])
                self.assertEqual(task._lobby_past_story(), "lobby")
                self.assertEqual(task.pressed, [(777, 571)])

    def test_a_press_the_game_did_not_take_is_made_again(self):
        with mock.patch.object(module.story_skip, "reading_of", lambda _frame: None):
            task = self.task([MODE_PAGES["简中"], MODE_PAGES["简中"], "lobby"])
            self.assertIsNone(task._lobby_past_story())
            self.assertEqual(task._lobby_past_story(), "lobby")
        self.assertEqual(task.pressed, [(777, 571)] * 2)

    def test_the_lobby_itself_gets_no_press(self):
        with mock.patch.object(module.story_skip, "reading_of", lambda _frame: None):
            task = self.task(["lobby"])
            self.assertEqual(task._lobby_past_story(), "lobby")
            task = self.task([[box("棋盘列表", 200, 130)]])
            self.assertIsNone(task._lobby_past_story())
        self.assertEqual(task.pressed, [])

    def test_a_run_started_on_that_page_goes_on(self):
        with mock.patch.object(module.story_skip, "reading_of", lambda _frame: None):
            task = self.task([MODE_PAGES["繁中"], "lobby"])
            task._wait = lambda check, _seconds: check()
            self.assertTrue(task._open_lobby())
        self.assertEqual(task.pressed, [(777, 571)])

    def test_pvp_is_never_pressed(self):
        for page in MODE_PAGES.values():
            x, _y = screen.pve_point(page)
            self.assertLess(x, 960)


if __name__ == "__main__":
    unittest.main()
