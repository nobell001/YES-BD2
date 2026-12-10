"""跑商 卖 card: today's goods can be switched off right there, and that is
the calendar's own tick (a player, 2026-12-10: 「不是按第三步的卖来出售商品，
而是得要在出售日历上选择」 — 10号 铜矿石 stayed ticked in the calendar and was
sold although the player only wanted 冰镇甜点 and 玉米)."""

import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

from PySide6.QtWidgets import QApplication

from src.tasks.map_trade import sale_days
from src.tasks.map_trade.models import EXTRA_COOKING_RECIPES
from src.ui import traditional
from src.ui.shell import data, trade

DAY10 = date(2026, 12, 10)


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


class SellCardTicksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def page(self, today=DAY10, **config):
        task = _task(**config)
        for target, name, value in (
            (trade.TradePage, "task", lambda _self: task),
            (data, "sale_date", lambda now=None: today),
            (data, "sale_days", lambda: sale_days.bundled_sale_days(today)),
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

    def test_day10_card_lists_every_calendar_good(self):
        page, _task = self.page()
        self.assertEqual(["冰镇甜点", "铜矿石", "玉米"], list(page._sale_icons))
        self.assertFalse(any(icon.off for icon in page._sale_icons.values()))
        self.assertEqual("今天卖 3 件", page.sell_title.full_text())

    def test_click_on_card_unticks_the_calendar_too(self):
        page, task = self.page()
        page._sale_icons["铜矿石"].clicked.emit()
        key = sale_days.sale_day_key(10)
        self.assertEqual(["冰镇甜点", "玉米"], task.config[key])
        self.assertTrue(page._sale_icons["铜矿石"].off)
        self.assertEqual("今天卖 2 件", page.sell_title.full_text())
        page._pick_day(10)
        self.assertFalse(page._panel_checks["铜矿石"].isChecked())
        self.assertTrue(page._panel_checks["玉米"].isChecked())
        # The run reads the same setting: 铜矿石 is not sold.
        entries = sale_days.bundled_sale_days(DAY10)[10]
        keep, dropped = sale_days.apply_sale_checklist(task.config, 10, entries, entries)
        self.assertEqual(["冰镇甜点", "玉米"], [entry.item for entry in keep])
        self.assertEqual(["铜矿石"], [entry.item for entry in dropped])
        # Clicked again: sold again, in the calendar's order.
        page._sale_icons["铜矿石"].clicked.emit()
        self.assertEqual(["冰镇甜点", "铜矿石", "玉米"], task.config[key])
        self.assertFalse(page._sale_icons["铜矿石"].off)
        self.assertTrue(page._panel_checks["铜矿石"].isChecked())

    def test_calendar_untick_shows_on_card(self):
        page, task = self.page(**{sale_days.sale_day_key(10): ["冰镇甜点", "玉米"]})
        self.assertTrue(page._sale_icons["铜矿石"].off)
        self.assertFalse(page._sale_icons["玉米"].off)
        self.assertEqual("今天卖 2 件", page.sell_title.full_text())
        page._pick_day(10)
        page._panel_checks["铜矿石"].click()
        self.assertFalse(page._sale_icons["铜矿石"].off)
        self.assertEqual("今天卖 3 件", page.sell_title.full_text())

    def test_traditional_and_simplified_wording(self):
        # 简中 is the source text; 繁中 is converted (src/ui/traditional.py).
        for text, traditional_text in (
            ("点图示决定卖不卖，和出售日历同步", "點圖示決定賣不賣，和出售日曆同步"),
            ("{item}：今天不卖，点一下改成卖", "{item}：今天不賣，點一下改成賣"),
            ("铜矿石", "銅礦石"),
        ):
            self.assertEqual(traditional_text, traditional.to_traditional(text))


if __name__ == "__main__":
    unittest.main()
