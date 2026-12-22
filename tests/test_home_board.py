import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.ui.shell import data
from src.ui.shell.task_list import Item, TaskList


class TaskRowTest(unittest.TestCase):
    """Leo 2026-10-08: a click on the item itself decides whether 一键日常 runs
    it; the rest of the row still opens its settings.  2026-12-22: the icon is
    that switch (「首頁左邊前面不用一堆勾」)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, included=True, run_view=False):
        self.opened, self.included, self.ran = [], [], []
        rows = TaskList()
        rows.on_pick = self.opened.append
        rows.on_include = lambda key, on: self.included.append((key, on))
        rows.on_run = self.ran.append
        rows.resize(300, 120)
        rows.set_items([Item("领取邮件", "邮件", "mail", included)], None, run_view=run_view)
        rows.show()
        self.addCleanup(rows.hide)
        QApplication.processEvents()
        return rows.rows["领取邮件"]

    def test_icon_follows_the_batch_setting(self):
        self.assertTrue(self.make(True).icon.isChecked())
        self.assertFalse(self.make(False).icon.isChecked())

    def test_clicking_the_icon_switches_the_item_without_opening_it(self):
        row = self.make(True)
        QTest.mouseClick(row.icon, Qt.LeftButton)
        self.assertEqual(self.included, [("领取邮件", False)])
        self.assertEqual(self.opened, [])
        QTest.mouseClick(row.icon, Qt.LeftButton)
        self.assertEqual(self.included[-1], ("领取邮件", True))

    def test_clicking_the_rest_of_the_row_opens_its_settings(self):
        row = self.make(True)
        QTest.mouseClick(row, Qt.LeftButton, Qt.NoModifier, QPoint(120, 20))
        self.assertEqual(self.opened, ["领取邮件"])
        self.assertEqual(self.included, [])
        self.assertTrue(row.icon.isChecked())

    def test_the_play_mark_runs_only_this_item(self):
        row = self.make(True)
        row.play.click()
        self.assertEqual((["领取邮件"], [], []), (self.ran, self.opened, self.included))

    def test_nothing_to_switch_while_a_run_goes(self):
        row = self.make(True, run_view=True)
        self.assertTrue(row.icon.testAttribute(Qt.WA_TransparentForMouseEvents))
        self.assertTrue(row.play.isHidden())


class HomeIncludeTest(unittest.TestCase):
    def test_switch_writes_the_same_key_as_the_settings_page(self):
        from unittest import mock

        from src.ui.shell.home import HomePage

        batch = mock.Mock(config={"领取邮件": True})
        page = mock.Mock()
        with mock.patch.object(data, "task_by_name", return_value=batch):
            HomePage._set_included(page, "领取邮件", False)
        self.assertIs(batch.config["领取邮件"], False)
        page.refresh.assert_called_once()


class MapOrderTest(unittest.TestCase):
    """Leo 2026-10-21: 每周跑图 goes to the front of 一键日常 or back to the end;
    its row slides there.  2026-12-22: 跑图顺序 in its settings."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_order_follows_the_setting(self):
        from src.tasks.DailyBatchTask import (
            DAILY_BATCH_CHILDREN,
            MAP_CHILD_KEY,
            MAP_FIRST_KEY,
            STEAL_CHILD_KEY,
            DailyBatchTask,
            ordered_children,
        )

        self.assertEqual(ordered_children(DAILY_BATCH_CHILDREN, False), DAILY_BATCH_CHILDREN)
        first = ordered_children(DAILY_BATCH_CHILDREN, True)
        self.assertEqual(first[0].config_key, MAP_CHILD_KEY)
        # 偷窃 rides right behind 每周跑图 (Leo 2026-12-07 「排在跑圖後面」).
        self.assertEqual(first[1].config_key, STEAL_CHILD_KEY)
        self.assertEqual(first[2:], DAILY_BATCH_CHILDREN[:-2])
        task = object.__new__(DailyBatchTask)
        task.config = {MAP_FIRST_KEY: False}
        self.assertEqual(
            [c.config_key for c in task.child_tasks[-2:]], [MAP_CHILD_KEY, STEAL_CHILD_KEY]
        )
        task.config[MAP_FIRST_KEY] = True
        self.assertEqual(
            [c.config_key for c in task.child_tasks[:2]], [MAP_CHILD_KEY, STEAL_CHILD_KEY]
        )
        task.child_tasks = DAILY_BATCH_CHILDREN[:2]  # tests may still set their own
        self.assertEqual(task.child_tasks, DAILY_BATCH_CHILDREN[:2])

    def test_choice_moves_the_row_and_the_run(self):
        from unittest import mock

        from src.tasks.DailyBatchTask import (
            DAILY_BATCH_CHILDREN,
            MAP_CHILD_KEY,
            MAP_FIRST_KEY,
            STEAL_CHILD_KEY,
            ordered_children,
        )
        from src.ui.shell.home import HomePage
        from src.ui.shell.task_pane import FIRST, LAST

        class Batch:
            name = data.DAILY_BATCH
            info = {}
            config = {}

            @property
            def child_tasks(self):
                return ordered_children(DAILY_BATCH_CHILDREN, self.config.get(MAP_FIRST_KEY))

        batch = Batch()
        with (
            mock.patch.object(data, "task_by_name", lambda name: batch),
            mock.patch.object(data, "busy", lambda: False),
            mock.patch.object(data, "executor", lambda: None),
        ):
            page = HomePage(lambda *_a: None, lambda *_a: None)
            page.resize(900, 1000)
            page.show()
            self.addCleanup(page.hide)
            page._refresh_idle()
            QApplication.processEvents()
            keys = lambda: page.tasks._order  # noqa: E731
            # 偷窃 right behind 每周跑图, though a 周常.
            self.assertEqual([MAP_CHILD_KEY, STEAL_CHILD_KEY], keys()[-2:])
            page.select("领取邮件")
            self.assertIsNone(page.pane.order)
            page.select(MAP_CHILD_KEY)
            row = page.tasks.rows[MAP_CHILD_KEY]
            page.pane.order.button(FIRST).click()
            self.assertTrue(batch.config[MAP_FIRST_KEY])
            self.assertEqual([MAP_CHILD_KEY, STEAL_CHILD_KEY], keys()[:2])
            self.assertIs(row, page.tasks.rows[MAP_CHILD_KEY])
            page.pane.order.button(LAST).click()
            self.assertFalse(batch.config[MAP_FIRST_KEY])
            self.assertEqual([MAP_CHILD_KEY, STEAL_CHILD_KEY], keys()[-2:])


class StartTest(unittest.TestCase):
    """Leo 2026-12-22 「開始要按兩下不直覺」: one press starts, where and what
    is chosen beside it."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from types import SimpleNamespace
        from unittest import mock

        from src.tasks.DailyBatchTask import DAILY_BATCH_CHILDREN
        from src.ui.shell import actions, clone_flow, start_place
        from src.ui.shell.home import HomePage

        self.batch = SimpleNamespace(
            name=data.DAILY_BATCH, info={}, config={}, child_tasks=DAILY_BATCH_CHILDREN
        )
        self.done, self.clone = set(), False
        self.started = mock.Mock(return_value=True)
        self.opened = mock.Mock(return_value=True)
        for patch in (
            mock.patch.object(data, "task_by_name", lambda name: self.batch),
            mock.patch.object(data, "busy", lambda: False),
            mock.patch.object(data, "executor", lambda: None),
            mock.patch.object(data, "child_done", lambda child: child.key in self.done),
            mock.patch.object(clone_flow, "available", lambda: True),
            mock.patch.object(clone_flow, "ready_to_go", lambda: True),
            mock.patch.object(clone_flow, "open_clone", self.opened),
            mock.patch.object(start_place, "place", self._place),
            mock.patch.object(actions, "start", self.started),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.page = HomePage(lambda *_a: None, lambda *_a: None)
        self.addCleanup(self.page.deleteLater)
        self.page.refresh()

    def _place(self):
        from src.ui.shell import start_place

        return start_place.CLONE if self.clone else start_place.HERE

    def test_one_press_starts_what_is_left_here(self):
        from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE

        self.page.start_all.click()
        self.started.assert_called_once()
        task, _window, mode = self.started.call_args.args
        self.assertIs(self.batch, task)
        self.assertEqual(RUN_MODE_INCOMPLETE, mode)
        self.assertTrue(self.started.call_args.kwargs["here"])

    def test_all_ticked_runs_the_done_ones_too(self):
        from src.tasks.DailyBatchTask import RUN_MODE_ALL
        from src.ui.shell.today_strip import MODE_TICKED

        self.done = {"领取邮件"}
        self.page.refresh()
        total = len(self.page.tasks.rows)
        self.assertEqual(str(total - 1), self.page.banner.number.text())
        self.page.options.mode.button(MODE_TICKED).click()
        self.assertEqual(str(total), self.page.banner.number.text())
        self.page.start_all.click()
        self.assertEqual(RUN_MODE_ALL, self.started.call_args.args[2])

    def test_the_clone_opens_when_chosen(self):
        self.clone = True
        self.page.start_all.click()
        self.started.assert_not_called()
        self.opened.assert_called_once()

    def test_nothing_ticked_cannot_start(self):
        for key in list(self.page.tasks.rows):
            data.set_included(self.batch, key, False)
        self.page.refresh()
        self.assertFalse(self.page.start_all.isEnabled())

    def test_all_on_or_off_in_one_press(self):
        self.page.options.every.click()
        self.assertFalse(any(row.icon.isChecked() for row in self.page.tasks.rows.values()))
        self.page.options.every.click()
        self.assertTrue(all(row.icon.isChecked() for row in self.page.tasks.rows.values()))

    def test_settle_alone_takes_only_its_items_to_the_clone(self):
        self.clone = True
        self.page._run_one(data.SETTLE_KEY)
        self.assertEqual(list(data.SETTLE_PARTS), self.opened.call_args.kwargs["items"])


class SlidingPillTest(unittest.TestCase):
    """Leo 2026-12-22 「我剛點關閉遊戲 一開始按鈕會這樣 卡在中間」: a choice that
    appears after a press shows its pill on the chosen option at once."""

    def test_the_pill_is_on_the_option_when_the_choice_appears(self):
        from PySide6.QtWidgets import QVBoxLayout, QWidget

        from src.ui.shell.widgets import FlowRow, Segmented

        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.resize(700, 80)
        row = FlowRow(8)
        choice = Segmented(("全部成功才关", "跑失败也关"), "全部成功才关", small=True)
        row.add(choice)
        QVBoxLayout(window).addWidget(row)
        choice.hide()
        window.show()
        self.addCleanup(window.hide)
        app.processEvents()
        choice.show()
        choice.set_value("跑失败也关")
        app.processEvents()
        app.processEvents()
        chosen = choice.button("跑失败也关")
        self.assertGreater(chosen.width(), 40)
        self.assertFalse(
            choice._pill.running() and choice._pill.target != chosen.geometry().toRectF()
        )


if __name__ == "__main__":
    unittest.main()
