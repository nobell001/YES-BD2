"""跑商 page: the 招募书 / 史莱姆 rows, 额外料理 and the calendar (Leo 2026-11-10)."""

import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from src.tasks.map_trade import asset_keep, sale_days
from src.tasks.map_trade.models import EXTRA_COOKING_RECIPES
from src.ui.shell import data, trade
from src.ui.shell.trade_assets import BalancedFlow, KeepBox, StepRow, hold

BEFORE = date(2026, 11, 10)  # the old table, the new one waits for 11/19
AFTER = date(2026, 11, 19)


def _task(**config):
    return SimpleNamespace(
        name=trade.TASK_NAME,
        config={"买": True, "卖": True, "制作料理": True, **config},
        config_type={
            "料理清单": {"options": ["香草牛排", "冰镇甜点", trade.LAST_DISH]},
            "5星料理": {"options": ["闪闪铁板虾"]},
            "额外料理": {"options": list(EXTRA_COOKING_RECIPES)},
        },
        config_description={},
    )


class TradePageAssetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def page(self, today=BEFORE, **config):
        task = _task(**config)
        for target, name, value in (
            (trade.TradePage, "task", lambda _self: task),
            (data, "sale_date", lambda now=None: today),
            (data, "current_task", lambda: None),
            (data, "done_today", lambda _name: False),
            (data, "trade_phases_done", lambda: {}),
            (trade.TradePage, "_refresh_bargain", lambda _self: None),
            (trade.actions, "can_start", lambda: True),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        page = trade.TradePage()
        self.addCleanup(page.deleteLater)
        page.refresh()
        return page, task

    # ------------------------------------------------------------ the boxes

    def test_nothing_is_filled_in_and_empty_means_not_sold(self):
        page, task = self.page(
            **{asset_keep.SELL_SLIMES_KEY: True, asset_keep.SELL_CONTRACTS_KEY: True}
        )
        self.assertEqual("", page.contract_box.text())
        self.assertTrue(all(box.text() == "" for box in page.slime_boxes.values()))
        self.assertEqual("还没填，不会卖", page.slime_block.state.full_text())
        self.assertEqual("还没填，不会卖", page.contract_block.state.full_text())
        self.assertEqual({}, data.asset_sale_days(task.config))

    def test_typing_saves_what_the_box_shows(self):
        page, task = self.page(**{asset_keep.SELL_SLIMES_KEY: True})
        box = page.slime_boxes["黄色史莱姆保留"]
        box.edit.setText("20000")
        box.edit.textEdited.emit("20000")
        self.assertEqual("20000", task.config["黄色史莱姆保留"])
        self.assertEqual(20000, asset_keep.parse_keep(task.config["黄色史莱姆保留"]))
        self.assertEqual("每月 10 号卖，各留这么多", page.slime_block.state.full_text())
        # Letters never get in.
        box.edit.setText("2a0")
        box.edit.textEdited.emit("2a0")
        self.assertEqual("20", task.config["黄色史莱姆保留"])

    def test_a_zero_is_warned_about(self):
        page, task = self.page(**{asset_keep.SELL_SLIMES_KEY: True})
        page.show()
        self.addCleanup(page.hide)
        box = page.slime_boxes["红色史莱姆保留"]
        box.edit.setText("0")
        box.edit.textEdited.emit("0")
        self.assertTrue(box.is_zero())
        self.assertEqual("填 0 会全卖", page.slime_block.state.full_text())
        self.assertIsNone(page.zero_note.anchor())
        box.settled.emit()  # typing paused
        self.assertIs(box, page.zero_note.anchor())
        self.assertIn("填 0 代表全卖", page.zero_note.TEXT)
        # Typing a real number takes the warning away again.
        box.edit.setText("05")
        box.edit.textEdited.emit("05")
        self.assertEqual(0.0, page.zero_note._fade.target)  # fading out
        self.assertEqual("05", task.config["红色史莱姆保留"])
        self.assertEqual(5, asset_keep.parse_keep(task.config["红色史莱姆保留"]))

    def test_the_warning_stays_inside_the_sell_card(self):
        # Live 2560x1440 2026-11-10: under the red slime box (the last one) it
        # stuck 12 px out of the 卖 card's right edge.
        from src.ui.shell.widgets import SHADOW_MARGINS

        page, _task = self.page(**{asset_keep.SELL_SLIMES_KEY: True})
        for width in (1100, 1600, 2300):
            with self.subTest(width=width):
                page.resize(width, 900)
                page.show()
                self.addCleanup(page.hide)
                QApplication.processEvents()
                box = page.slime_boxes["红色史莱姆保留"]
                box.edit.setText("0")
                box.edit.textEdited.emit("0")
                box.settled.emit()
                note = page.zero_note.geometry()
                card = page.sell_card
                left = card.mapTo(page.view, card.rect().topLeft()).x() + SHADOW_MARGINS[0]
                right = left + card.width() - SHADOW_MARGINS[0] - SHADOW_MARGINS[2]
                self.assertGreaterEqual(note.left(), left)
                self.assertLessEqual(note.right() + 1, right)

    def test_contract_box_steps_from_empty_and_warns_at_zero(self):
        page, task = self.page(**{asset_keep.SELL_CONTRACTS_KEY: True})
        page.show()
        self.addCleanup(page.hide)
        box = page.contract_box
        box._nudge(1)
        self.assertEqual("1", task.config[asset_keep.CONTRACT_KEEP_KEY])
        box._nudge(-1)
        self.assertEqual("0", task.config[asset_keep.CONTRACT_KEEP_KEY])
        self.assertIs(box, page.zero_note.anchor())
        box._nudge(-1)
        self.assertEqual("0", box.text())
        self.assertEqual("填 0 会全卖", page.contract_block.state.full_text())

    def test_the_contract_row_carries_the_hint(self):
        page, _task = self.page()
        self.assertIn("工具会自动计算招募书数量进行贩售", page.contract_block.info.toolTip())

    def test_switches_save_and_hide_the_boxes(self):
        page, task = self.page()
        self.assertFalse(page.slime_block.is_on())
        self.assertFalse(page.slime_block.controls.isVisibleTo(page.slime_block))
        self.assertEqual("不卖", page.slime_block.state.full_text())
        page.slime_block.toggle.click()
        self.assertTrue(task.config[asset_keep.SELL_SLIMES_KEY])
        page.contract_block.toggle.click()
        self.assertTrue(task.config[asset_keep.SELL_CONTRACTS_KEY])
        page.contract_block.toggle.click()
        self.assertFalse(task.config[asset_keep.SELL_CONTRACTS_KEY])

    def test_a_switched_off_row_still_shows_its_pictures(self):
        # Leo 2026-11-14: off, the row still shows what it sells.
        page, _task = self.page()
        page.resize(1500, 900)
        page.show()
        self.addCleanup(page.hide)
        self.app.processEvents()
        for block in (page.contract_block, page.slime_block):
            closed = block.sizeHint().height()
            for on in (True, False):
                block.set_on(on)
                self.assertEqual(3, len(block.pile._pixmaps))
                self.assertTrue(block.pile.isVisibleTo(block))
                self.assertEqual(on, block.controls.isVisibleTo(block))
                self.assertEqual(on, block.sizeHint().height() > closed)

    # ------------------------------------------------------------ calendar

    def test_set_up_assets_are_on_the_calendar_and_in_today(self):
        page, task = self.page(
            **{
                asset_keep.SELL_SLIMES_KEY: True,
                "黄色史莱姆保留": "20000",
                "红色史莱姆保留": "0",
                asset_keep.SELL_CONTRACTS_KEY: True,
                asset_keep.CONTRACT_KEEP_KEY: "3",
            }
        )
        self.assertEqual(["黄色史莱姆", "红色史莱姆"], page._cells[10].items[-2:])
        self.assertEqual(asset_keep.CONTRACTS_NAME, page._cells[1].items[-1])
        self.assertNotIn("蓝色史莱姆", page._cells[10].items)  # not filled in: not sold
        bundled = len(sale_days.bundled_sale_days(BEFORE).get(10, ()))
        self.assertEqual(str(bundled + 2), page.banner.number.text())
        # Switched off again: gone from the calendar.
        page.slime_block.toggle.click()
        self.assertNotIn("黄色史莱姆", page._cells[10].items)
        self.assertEqual(str(bundled), page.banner.number.text())

    def test_dates_after_the_change_show_the_new_table_and_wait(self):
        page, task = self.page()
        old = sale_days._table_days(sale_days.OLD_TABLE)
        new = sale_days._table_days(sale_days.NEXT_TABLE)
        self.assertEqual(sale_days.day_items(old[17]), page._cells[17].items)
        self.assertEqual(sale_days.day_items(new[24]), page._cells[24].items)
        self.assertNotEqual(sale_days.day_items(old[24]), page._cells[24].items)
        self.assertFalse(page.cal_change.isHidden())
        page._pick_day(25)
        self.assertIn("巧克力面包", page._panel_checks)
        self.assertTrue(page._panel_checks["巧克力面包"].isChecked())  # new goods start ticked
        self.assertFalse(page._panel_checks["巧克力面包"].isEnabled())
        before = dict(task.config)
        page._tick_item(25, "巧克力面包", False)
        self.assertEqual(before, task.config)

    def test_once_changed_the_whole_month_is_the_new_table(self):
        page, _task = self.page(today=AFTER)
        new = sale_days._table_days(sale_days.NEXT_TABLE)
        self.assertEqual(sale_days.day_items(new[2]), page._cells[2].items)
        self.assertTrue(page.cal_change.isHidden())
        self.assertEqual("最后才做", page.extra_note.full_text())

    # ------------------------------------------------------------ dishes

    def test_extra_dishes_toggle_and_say_when_they_start(self):
        page, task = self.page(**{"额外料理": list(EXTRA_COOKING_RECIPES)})
        self.assertEqual(list(EXTRA_COOKING_RECIPES), list(page.extra))
        self.assertEqual("11/19 改版后才做", page.extra_note.full_text())
        page.extra["土豆汤"].clicked.emit()
        self.assertNotIn("土豆汤", task.config["额外料理"])
        self.assertEqual(len(EXTRA_COOKING_RECIPES) - 1, len(task.config["额外料理"]))

    def test_ticking_puts_the_dish_last_and_the_badges_show_the_order(self):
        # A player 2026-12-01: cook in the order the dishes are clicked.
        page, task = self.page(**{"料理清单": ["香草牛排", "冰镇甜点", trade.LAST_DISH]})
        self.assertEqual("1", page.dishes["香草牛排"]._label)
        page.dishes["香草牛排"].clicked.emit()  # off
        page.dishes["香草牛排"].clicked.emit()  # on again: after 冰镇甜点
        self.assertEqual(["冰镇甜点", "香草牛排", trade.LAST_DISH], task.config["料理清单"])
        self.assertEqual("1", page.dishes["冰镇甜点"]._label)
        self.assertEqual("2", page.dishes["香草牛排"]._label)
        self.assertEqual(trade.t("末"), page.dishes[trade.LAST_DISH]._label)

    def test_chicken_ticked_first_is_still_saved_last(self):
        page, task = self.page(**{"料理清单": []})
        for name in (trade.LAST_DISH, "冰镇甜点", "香草牛排"):
            page.dishes[name].clicked.emit()
        self.assertEqual(["冰镇甜点", "香草牛排", trade.LAST_DISH], task.config["料理清单"])

    def test_five_star_and_extra_dishes_keep_the_click_order(self):
        page, task = self.page(**{"5星料理": [], "额外料理": []})
        page.five["闪闪铁板虾"].clicked.emit()
        self.assertEqual("1", page.five["闪闪铁板虾"]._label)
        page.extra["巧克力面包"].clicked.emit()
        page.extra["土豆汤"].clicked.emit()
        self.assertEqual(["巧克力面包", "土豆汤"], task.config["额外料理"])
        self.assertEqual("1", page.extra["巧克力面包"]._label)
        self.assertEqual("2", page.extra["土豆汤"]._label)


class FavoritesWindowTest(unittest.TestCase):
    """收藏清单 is a window over the page that can be dragged (Leo 2026-12-22)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from src.ui.shell.trade_favorites import FavoritesWindow

        self.host = QWidget()
        self.host.resize(1350, 876)
        self.addCleanup(self.host.deleteLater)
        self.window = FavoritesWindow(self.host)
        self.host.show()
        self.addCleanup(self.host.hide)

    def drag(self, by: QPoint) -> None:
        head = self.window.head
        start = QPoint(60, 12)
        QTest.mousePress(head, Qt.LeftButton, pos=start)
        here = head.mapToGlobal(start) + by
        QApplication.sendEvent(
            head,
            QMouseEvent(
                QEvent.MouseMove,
                QPointF(head.mapFromGlobal(here)),
                QPointF(here),
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            ),
        )
        QTest.mouseRelease(head, Qt.LeftButton, pos=start)

    def test_it_shows_the_whole_chart_inside_the_tool(self):
        self.window.open_now()
        self.app.processEvents()
        self.assertTrue(self.host.rect().contains(self.window.geometry()))
        bars = (self.window.sheet.verticalScrollBar(), self.window.sheet.horizontalScrollBar())
        self.assertEqual([0, 0], [bar.maximum() for bar in bars])

    def test_dragged_it_stays_where_it_was_left(self):
        self.window.open_now()
        before = self.window.pos()
        self.drag(QPoint(90, 40))
        self.assertEqual(before + QPoint(90, 40), self.window.pos())
        self.window.close_now()
        self.window.open_now()
        self.assertEqual(before + QPoint(90, 40), self.window.pos())
        # Never out of reach: a piece of its top stays inside the tool.
        self.drag(QPoint(5000, 5000))
        self.assertLessEqual(self.window.x(), 1350 - 80)
        self.assertLessEqual(self.window.y(), 876 - 60)

    def test_esc_and_the_cross_close_it(self):
        closed = []
        self.window.closed.connect(lambda: closed.append(1))
        self.window.open_now()
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.window.open_now()
        self.window.close_button.click()
        self.assertFalse(self.window.isVisible())
        self.assertEqual(2, len(closed))


class TradeLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_ten_tiles_split_evenly(self):
        box, flow = hold(BalancedFlow, 6)
        self.addCleanup(box.deleteLater)
        for _ in range(10):
            tile = QWidget()
            tile.setFixedSize(52, 52)
            flow.addWidget(tile)
        self.assertEqual(10, flow.per_row(flow.row_width()))
        self.assertEqual(5, flow.per_row(flow.row_width() - 1))
        self.assertEqual(5, flow.per_row(7 * 58))  # never 7 + 3
        self.assertEqual(4, flow.per_row(4 * 58))

    def test_cards_share_one_height_or_stack(self):
        box, row = hold(StepRow)
        self.addCleanup(box.deleteLater)
        cards = []
        for height in (100, 240, 180):
            card = QWidget()
            card.setMinimumHeight(height)
            row.addWidget(card)
            cards.append(card)
        box.resize(1040, row.heightForWidth(1040))
        row.setGeometry(box.rect())
        self.assertEqual({240}, {card.height() for card in cards})
        self.assertEqual(1040, cards[-1].geometry().right() + 1)
        self.assertLess(cards[0].width(), cards[2].width())
        self.assertIsNone(row.widths(600))
        self.assertEqual(100 + 240 + 180 + 2 * 14, row.heightForWidth(600))

    def test_keep_box_keeps_only_digits(self):
        box = KeepBox(digits=7)
        self.addCleanup(box.deleteLater)
        box.set_text("12,345")
        self.assertEqual("12345", box.text())
        box.set_text("")
        self.assertEqual("", box.text())
        self.assertFalse(box.is_zero())
        box.set_text("000")
        self.assertTrue(box.is_zero())


class AssetCalendarRulesTest(unittest.TestCase):
    def test_only_switched_on_and_filled_assets_are_listed(self):
        self.assertEqual({}, asset_keep.asset_sale_days({}))
        self.assertEqual(
            {},
            asset_keep.asset_sale_days({"黄色史莱姆保留": "5", asset_keep.CONTRACT_KEEP_KEY: "1"}),
        )
        days = asset_keep.asset_sale_days(
            {
                asset_keep.SELL_SLIMES_KEY: True,
                "蓝色史莱姆保留": "0",
                asset_keep.SELL_CONTRACTS_KEY: True,
                asset_keep.CONTRACT_KEEP_KEY: "2",
            }
        )
        self.assertEqual([asset_keep.AssetLine("蓝色史莱姆", 0)], days[asset_keep.SLIME_SALE_DAY])
        self.assertEqual(
            [asset_keep.AssetLine(asset_keep.CONTRACTS_NAME, 2, recruits=True)],
            days[asset_keep.CONTRACT_SALE_DAY],
        )

    def test_month_view_and_the_ticks_that_wait(self):
        days, change = sale_days.month_sale_days(BEFORE)
        self.assertEqual(sale_days.NEXT_CALENDAR_FROM, change)
        self.assertIn("巧克力面包", sale_days.day_items(days[25]))  # from 11/19: the new table
        self.assertIn("土豆", sale_days.day_items(days[17]))  # before it: still the old one
        days, change = sale_days.month_sale_days(AFTER)
        self.assertIsNone(change)
        self.assertEqual(sale_days._table_days(sale_days.NEXT_TABLE), days)
        self.assertEqual(
            (sale_days._table_days(sale_days.OLD_TABLE), None),
            sale_days.month_sale_days(date(2026, 10, 30)),
        )

    def test_ticks_after_change_match_the_real_carry_over(self):
        old = sale_days._table_days(sale_days.OLD_TABLE)
        for day in (17, 24, 25):
            kept = sale_days.day_items(old.get(day, ()))[:1]
            config = {sale_days.sale_day_key(day): list(kept)}
            expected = sale_days.ticks_after_change(config, day)
            sale_days.carry_checklists_over(config, AFTER)
            self.assertEqual(config[sale_days.sale_day_key(day)], expected, day)


if __name__ == "__main__":
    unittest.main()
