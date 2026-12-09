"""跑商: another item's 价目表 row is not taken for a good of the sale calendar.

A player's report (2026-12-09, via Leo): 「卖：出售日历和游戏不一致：游戏价目表写
橄榄油意面每月9日↑120%，程序的出售日历写3号，请回报给作者」.  The calendar was
right: BD2DB 市场数据 (Synae's daily game prices, 2026-12-09) shows 橄榄油意面
next at ↑120% on 2027-01-03 and 橄榄油 (olive oil, an ingredient) at ↑120%
that day, next on 2027-01-09.  The row was 橄榄油: its name is the start of
橄榄油意面, and the 价目表 reader takes a name that is half or more of a good's
name for a cut read of that good.  橄榄油 is not on the calendar, so nothing
told the two apart.

Fixed two ways:

* the game's own 价目表 item names (assets/map_trade/price_list_items.v1.json)
  are known: a whole name of another item is that item, never a cut good;
* the 「出售日历和游戏不一致」 line is only said for a row read with a good's
  whole name.

The 繁中 client reads the same way: OCR text passes through src/utils/game_text
(橄欖油 → 橄榄油, 橄欖油義大利麵 → 橄榄油意面) before the reader sees it.
"""

import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

from src.tasks import run_report
from src.tasks.map_trade.models import CalendarEntry
from src.tasks.map_trade.sale_days import (
    bundled_sale_days,
    day_items,
    every_bundled_entry,
    price_list_items,
)
from src.tasks.map_trade.trader_sell import confusable_goods, owned_name_owner
from src.utils.game_text import to_tool_text

# Real items of the game's 价目表 whose whole name is the start, or a part, of
# a good on the calendar (BD2DB 市场数据, 2026-12-09).
OTHER_ITEM_FOR_GOOD = {
    "橄榄油": "橄榄油意面",
    "香草": "香草牛排",
    "蘑菇": "能量蘑菇",
    "铁块": "钢铁块",
    "煤炭": "煤炭饼干",
}

# 每月N日 of goods in BD2DB 市场数据 on 2026-12-09 (下次最高价日期; a good at
# ↑120% that day shows the 9th of next month).
MARKET_DATA_DAYS = {
    "橄榄油意面": 3,  # next 2027-01-03
    "能量粉末": 9,  # ↑120% on 2026-12-09
    "土豆汤": 11,  # next 2026-12-11
}


def _trader(rates=None, peaks=None, sale_date=date(2026, 12, 9)):
    from src.tasks.map_trade.trader import Trader

    trader = object.__new__(Trader)
    logs = []
    trader.task = SimpleNamespace(log_info=logs.append, log_warning=logs.append, config={})
    trader.vision = SimpleNamespace(simplify=lambda value: value)
    trader._sale_calendar_date = sale_date
    trader._sold_today = None

    def read():
        trader._price_list_rates = dict(rates or {})
        trader._price_list_peak_days = dict(peaks or {})
        return {name for name, at_max in (rates or {}).items() if at_max is not False}

    trader.owned_items_at_max_rate = read
    return trader, logs


class PriceListItemsTest(unittest.TestCase):
    def test_every_calendar_good_is_on_the_games_list(self):
        names = {
            name for entry in price_list_items() for name in (entry.item, *entry.aliases)
        }
        for entry in every_bundled_entry():
            if entry.asset:
                continue
            with self.subTest(item=entry.item):
                self.assertTrue({entry.item, *entry.aliases} & names)

    def test_both_languages_are_listed(self):
        items = {entry.item: entry.aliases for entry in price_list_items()}
        self.assertIn("橄榄油", items)
        self.assertIn("橄欖油", items["橄榄油"])
        self.assertIn("橄欖油義大利麵", items["橄榄油意面"])


class OwnerTest(unittest.TestCase):
    def setUp(self):
        trader, _ = _trader()
        self.normal = trader._normal
        self.goods = trader._known_goods([])
        self.exact_only = confusable_goods(self.goods)
        self.others = trader._other_price_list_names(self.goods)

    def owner(self, name, others=None):
        return owned_name_owner(
            self.normal(name),
            self.goods,
            self.exact_only,
            self.others if others is None else others,
        )

    def test_another_items_whole_name_is_that_item(self):
        for other, good in OTHER_ITEM_FOR_GOOD.items():
            with self.subTest(other=other):
                # Without the game's list the row was taken for the good.
                self.assertEqual(good, self.owner(other, others=frozenset()))
                self.assertIsNone(self.owner(other))

    def test_traditional_client_reads_the_same(self):
        olive_oil = to_tool_text("橄欖油", traditional_client=True)
        pasta = to_tool_text("橄欖油義大利麵", traditional_client=True)
        self.assertIsNone(self.owner(olive_oil))
        self.assertEqual("橄榄油意面", self.owner(pasta))

    def test_the_goods_themselves_still_match(self):
        for good in OTHER_ITEM_FOR_GOOD.values():
            with self.subTest(good=good):
                self.assertEqual(good, self.owner(good))
        # A cut read that is no other item's name still counts.
        self.assertEqual("橄榄油意面", self.owner("橄榄油意"))
        self.assertEqual("能量粉末", self.owner("能量粉末"))

    def test_calendar_goods_are_never_others(self):
        for entry in every_bundled_entry():
            with self.subTest(item=entry.item):
                self.assertNotIn(self.normal(entry.item), self.others)


class OliveOilRowTest(unittest.TestCase):
    def setUp(self):
        self.notes = []
        patcher = mock.patch.object(run_report, "add_current_note", self.notes.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_players_9th_says_no_calendar_slip(self):
        # 12-09: 能量粉末 not owned, 橄榄油 at ↑120% 每月9日, 橄榄油意面 owned
        # below 120% (每月3日).
        trader, logs = _trader(
            {"橄榄油": True, "橄榄油意面": False},
            {"橄榄油": 9, "橄榄油意面": 3},
        )
        kept = trader._keep_owned_at_max_rate([CalendarEntry("能量粉末", "S11")])
        self.assertEqual([], kept)
        self.assertEqual(
            ["卖：12月9号出售日历上的能量粉末，价目表（仅显示已拥有）里没看到，所以没卖"],
            self.notes,
        )
        self.assertTrue(any("另有120%但不在今日清单的：橄榄油" in line for line in logs))

    def test_the_3rd_does_not_blame_olive_oil(self):
        # 3号 with only 橄榄油 in the bag: the pasta is not there at all.
        trader, _ = _trader({"橄榄油": False}, {"橄榄油": 9}, date(2027, 1, 3))
        trader._keep_owned_at_max_rate([CalendarEntry("橄榄油意面", "S18")])
        self.assertEqual(
            ["卖：1月3号出售日历上的橄榄油意面，价目表（仅显示已拥有）里没看到，所以没卖"],
            self.notes,
        )

    def test_a_loose_read_never_reports_a_slip(self):
        trader, _ = _trader({"橄榄油意": True, "能量粉末": True}, {"橄榄油意": 9})
        trader._keep_owned_at_max_rate([CalendarEntry("能量粉末", "S11")])
        self.assertEqual([], self.notes)

    def test_a_whole_name_still_reports_a_slip(self):
        trader, _ = _trader({"橄榄油意面": True, "能量粉末": True}, {"橄榄油意面": 9})
        trader._keep_owned_at_max_rate([CalendarEntry("能量粉末", "S11")])
        self.assertEqual(
            ["卖：出售日历和游戏不一致：游戏价目表写橄榄油意面每月9日↑120%，程序的出售日历写3号，请回报给作者"],
            self.notes,
        )


class MarketDataDaysTest(unittest.TestCase):
    def test_the_calendar_dates(self):
        table = bundled_sale_days(date(2026, 12, 9))
        for item, game_day in MARKET_DATA_DAYS.items():
            with self.subTest(item=item):
                days = [day for day, entries in table.items() if item in day_items(entries)]
                self.assertEqual([game_day], days)


if __name__ == "__main__":
    unittest.main()
