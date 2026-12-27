"""魂之盘's page: five board tiles, one start button, and which boards are cleared."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.tasks import SoulWagerTask as task_file
from src.tasks.soul_wager import run_state, token_shop
from src.ui.shell import soul_wager_page


class SoulWagerPageTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.boards = Path(folder.name) / "boards.json"
        self.config = {}
        self.task = SimpleNamespace(config=self.config, info={}, enabled=False, name="魂之盘")
        self.current = None
        self.remote = None
        for patch in (
            mock.patch.object(run_state, "BOARDS_FILE", self.boards),
            mock.patch.object(soul_wager_page.data, "task_by_class_name", lambda name: self.task),
            mock.patch.object(soul_wager_page.data, "current_task", lambda: self.current),
            mock.patch.object(soul_wager_page.data, "busy", lambda: self.current is not None),
            mock.patch.object(soul_wager_page.actions, "can_start", lambda: True),
            mock.patch.object(soul_wager_page.clone_flow, "remote_task", lambda: self.remote),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.page = soul_wager_page.SoulWagerPage()
        self.addCleanup(self.page.deleteLater)

    def test_the_settings_are_the_task_s(self):
        self.page.tiles[3].click()
        self.page.runs.setValue(9)
        self.assertEqual(
            {task_file.BOARD_KEY: "第 3 盘", task_file.RUNS_KEY: 9},
            {key: self.config[key] for key in (task_file.BOARD_KEY, task_file.RUNS_KEY)},
        )
        self.assertFalse(self.page.again.toggle.isChecked())
        self.page.again.toggle.click()
        self.assertIs(self.config[task_file.AGAIN_KEY], True)

    def test_a_second_press_on_the_picked_board_plays_them_all(self):
        self.page.tiles[3].click()
        self.assertEqual(3, self.page.picked())
        self.page.tiles[3].click()
        self.assertEqual(0, self.page.picked())
        self.assertNotEqual("第 3 盘", self.config[task_file.BOARD_KEY])

    def test_the_notice_is_always_there(self):
        self.page.refresh()
        self.assertFalse(self.page.luck.isHidden())
        self.assertIn("6成以上通关率", soul_wager_page.LUCK)

    def test_one_press_starts_it_and_the_next_stops_it(self):
        with (
            mock.patch.object(soul_wager_page.start_place, "in_clone", lambda: False),
            mock.patch.object(soul_wager_page.start_place, "start") as start,
        ):
            self.page.start_box.press()
        self.assertIs(self.task, start.call_args.args[1])
        self.current = self.task
        with mock.patch.object(soul_wager_page.actions, "stop") as stop:
            self.page.start_box.press()
        stop.assert_called_once_with(self.task)
        self.assertFalse(self.page.runs.isEnabled())

    def test_while_it_waits_for_the_login_it_can_be_stopped(self):
        self.task._start_after_login = True
        self.task.info["当前阶段"] = "等自动登录进到主页，然后自动开始打"
        self.page.refresh()
        self.assertFalse(self.page.now.isHidden())
        with mock.patch.object(soul_wager_page.actions, "stop") as stop:
            self.page.start_box.press()
        stop.assert_called_once_with(self.task)

    def test_a_run_in_the_clone_shows_where_it_is(self):
        self.remote = SimpleNamespace(
            name="魂之盘", info={"当前阶段": "第 2 盘 第 4/10 关：战斗中"}
        )
        self.page.refresh()
        self.assertFalse(self.page.now.isHidden())
        self.assertFalse(self.page.runs.isEnabled())
        self.assertIn("正在打", self.page.tiles[2].word())
        self.assertNotIn("正在打", self.page.tiles[1].word())

    def test_only_the_board_being_played_says_so(self):
        self.remote = SimpleNamespace(
            name="魂之盘", info={"当前阶段": "第 5 盘 第 12/15 关：买东西"}
        )
        self.page.refresh()
        self.assertIn("正在打", self.page.tiles[5].word())
        self.assertNotIn("正在打", self.page.tiles[4].word())

    def test_the_shop_switch_is_off_until_pressed_and_shows_the_pictures(self):
        self.assertFalse(self.page.shop.toggle.isChecked())
        self.assertTrue(self.page.wares.isHidden())
        self.page.shop.toggle.click()
        self.assertIs(self.config[task_file.SHOP_KEY], True)
        self.assertFalse(self.page.wares.isHidden())
        names = token_shop.names()
        self.assertEqual(names, self.page.wanted())
        for tile in self.page.ticks.values():
            self.assertFalse(tile._pixmap.isNull(), tile.name)

    def test_a_press_takes_a_thing_out_and_the_next_puts_it_last(self):
        names = token_shop.names()
        self.page.ticks["女神之泪"].click()
        self.assertEqual([n for n in names if n != "女神之泪"], self.config[task_file.WARES_KEY])
        self.assertEqual(
            (0, 2), (self.page.ticks["女神之泪"].place, self.page.ticks[names[2]].place)
        )
        self.page.ticks["女神之泪"].click()
        self.assertEqual("女神之泪", self.config[task_file.WARES_KEY][-1])
        self.assertEqual(10, self.page.ticks["女神之泪"].place)

    def test_the_saved_order_comes_back(self):
        self.config[task_file.SHOP_KEY] = True
        self.config[task_file.WARES_KEY] = ["金币", "女神之泪"]
        self.page._load()
        self.assertEqual(["金币", "女神之泪"], self.page.wanted())
        self.assertEqual(
            (1, 2, 0), tuple(self.page.ticks[n].place for n in ("金币", "女神之泪", "火圣石"))
        )
        self.assertFalse(self.page.wares.isHidden())

    def test_in_a_small_window_the_cards_go_one_under_the_other(self):
        from PySide6.QtCore import QCoreApplication, QEvent, QSize
        from PySide6.QtGui import QResizeEvent
        from PySide6.QtWidgets import QBoxLayout

        def resized(width):  # only the cards hear of it, as when the page is shown later
            self.page.cards.resize(width, 400)
            event = QResizeEvent(QSize(width, 400), QSize(0, 0))
            QCoreApplication.sendEvent(self.page.cards, event)
            self.assertEqual(QEvent.Resize, event.type())

        resized(soul_wager_page.SIDE_BY_SIDE - 1)
        self.assertEqual(QBoxLayout.TopToBottom, self.page.sides.direction())
        resized(soul_wager_page.SIDE_BY_SIDE)
        self.assertEqual(QBoxLayout.LeftToRight, self.page.sides.direction())

    def test_each_board_says_whether_it_is_cleared(self):
        self.assertEqual("unknown", self.page.tiles[2].state)
        run_state.note_board(1, True)
        run_state.note_board(2, False)
        self.page.refresh()
        states = [self.page.tiles[board].state for board in (1, 2, 3)]
        self.assertEqual(["done", "todo", "unknown"], states)
        run_state.note_board(2, True)
        self.page.refresh()
        self.assertEqual("done", self.page.tiles[2].state)

    def test_another_season_s_record_is_not_shown(self):
        self.boards.write_text(json.dumps({"season": -1, "boards": {"1": True}}), encoding="utf-8")
        self.page.refresh()
        self.assertEqual("unknown", self.page.tiles[1].state)
        self.boards.write_text("broken", encoding="utf-8")
        self.assertEqual({}, run_state.boards_cleared())


if __name__ == "__main__":
    unittest.main()
