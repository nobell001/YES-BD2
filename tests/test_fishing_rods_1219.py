"""自动买更好的钓竿 (Leo 12-11 ladder; 12-19 「每個檔位也可以選擇要不要買」
「那你其他檔位的 不能選嗎」「像我50000的我就點不下去」).

The 简中 readings are real OCR of Leo's 4K clone (12-11, all 15 rods owned);
the 繁中 shop is Leo's video picture (12-19), its text put at the picture's
places in 1920 reference pixels and passed through the 繁中 OCR fix.
"""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.tasks import FishingTask as task_file
from src.tasks.fishing import rods, scene
from src.utils.game_text import fix_boxes

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "fishing" / "rodshop_ocr_4k_1211.json"


def _boxes(items):
    return [SimpleNamespace(name=b["name"], x=b["x"], y=b["y"], width=b["width"], height=b["height"]) for b in items]


def _cn_reading(name):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return _boxes(data[name])


# Leo's 繁中 video shop (picture 2000 px wide of a 1920-wide game): each cell
# = name, then 購買完成 or 「◎ price」, then the limit line.
_TW_CELLS = [
    ("調節呼吸", 507, 394, "購買完成", "每個帳戶限1次1／1"),
    ("覺醒", 853, 394, "@5,000", "每個帳戶限1次0／1"),
    ("無我", 1199, 394, "@12,500", "每個帳戶限1次0／1"),
    ("鋼鐵錐", 1546, 394, "購買完成", "每個帳戶限1次1／1"),
    ("鑽入式長槍", 507, 509, "購買完成", "每個帳戶限1次1／1"),
    ("黑曜石楔子", 853, 509, "購買完成", "每個帳戶限1次1／1"),
    ("萬能竿", 1199, 509, "@1,000", "每個帳戶限1次0／1"),
    ("高功能竿", 1546, 509, "@5,000", "每個帳戶限1次0／1"),
    ("經典竿", 507, 623, "購買完成", "每個帳戶限1次1／1"),
    ("巨型拋竿", 853, 623, "購買完成", "每個帳戶限1次1／1"),
    ("泰坦拖網", 1199, 623, "@50,000", "每個帳戶限1次0／1"),
    ("幸運木釣竿", 1546, 623, "購買完成", "每個帳戶限1次1／1"),
    ("命運之線", 507, 738, "購買完成", "每個帳戶限1次1／1"),
]
_SCALE = 1920 / 2000


def _tw_shop():
    boxes = [
        SimpleNamespace(name="金幣", x=507 * _SCALE, y=279 * _SCALE - 12, width=44, height=28),
        SimpleNamespace(name="購買完成", x=507 * _SCALE, y=311 * _SCALE - 12, width=86, height=28),
        SimpleNamespace(name="面魚餌", x=1546 * _SCALE, y=279 * _SCALE - 12, width=66, height=28),
        SimpleNamespace(name="@300", x=1546 * _SCALE, y=311 * _SCALE - 12, width=60, height=28),
    ]
    for name, x, y, second, third in _TW_CELLS:
        for dy, text in ((0, name), (32, second), (66, third)):
            boxes.append(SimpleNamespace(name=text, x=x * _SCALE, y=(y + dy) * _SCALE - 12, width=24 * len(text), height=28))
    fix_boxes(boxes)
    return boxes


class ShopReadingTests(unittest.TestCase):
    def test_4k_simplified_shop_reads_every_rod_as_owned(self):
        cells = rods.shop_cells(_cn_reading("02_shop_buy_tab_all_owned.png"))
        seen = {cell.rod.id for cell in cells}
        self.assertTrue(set(rods.SURE_IN_SHOP) <= seen, set(rods.SURE_IN_SHOP) - seen)
        self.assertTrue(all(cell.owned for cell in cells), [(c.rod.cn, c.owned) for c in cells])

    def test_4k_shop_silver_reads(self):
        boxes = _cn_reading("02_shop_buy_tab_all_owned.png")
        x, y, w, h = rods.SILVER_ROI
        text = " ".join(b.name for b in boxes if x <= b.x <= x + w and y <= b.y <= y + h)
        self.assertEqual(3174755, rods.silver_of(text))

    def test_traditional_shop_reads_owned_and_prices(self):
        cells = {cell.rod.id: cell for cell in rods.shop_cells(_tw_shop())}
        self.assertTrue(set(rods.SURE_IN_SHOP) <= set(cells), set(rods.SURE_IN_SHOP) - set(cells))
        self.assertEqual((False, 5000), (cells["rod_awakening"].owned, cells["rod_awakening"].price))
        self.assertEqual((False, 12500), (cells["rod_selfless"].owned, cells["rod_selfless"].price))
        self.assertEqual((False, 1000), (cells["rod_all_purpose"].owned, cells["rod_all_purpose"].price))
        self.assertEqual((False, 5000), (cells["rod_high_performance"].owned, cells["rod_high_performance"].price))
        self.assertEqual((False, 50000), (cells["rod_titan_trawl"].owned, cells["rod_titan_trawl"].price))
        for rod_id in ("rod_breath_control", "rod_steel_awl", "rod_drill_lance", "rod_obsidian_wedge",
                       "rod_classic", "rod_giant_caster", "rod_lucky_wood", "rod_thread_of_fate"):
            self.assertIs(True, cells[rod_id].owned, rod_id)

    def test_a_cell_with_no_line_under_it_is_unknown_not_unowned(self):
        boxes = [SimpleNamespace(name="典藏款", x=500, y=600, width=70, height=28)]
        (cell,) = rods.shop_cells(boxes)
        self.assertIsNone(cell.owned)


class GearPageTests(unittest.TestCase):
    def test_worn_badge_follows_the_rod(self):
        self.assertEqual("rod_classic", rods.worn_rod(_cn_reading("04_gear_page_top.png")))
        self.assertEqual("rod_thread_of_fate", rods.worn_rod(_cn_reading("08_worn_badge_moved.png")))

    def test_third_row_rods_show_after_the_scroll(self):
        top = rods.gear_cards(_cn_reading("04_gear_page_top.png"))
        bottom = rods.gear_cards(_cn_reading("05_gear_page_bottom.png"))
        self.assertTrue(set(rods.SURE_IN_SHOP) <= set(top) | set(bottom))


class PickTests(unittest.TestCase):
    def _wanted(self, **picks):
        wanted = []
        for price in rods.TIER_PRICES:
            name = picks.get(f"p{price}", task_file.ROD_TIER_DEFAULTS[price])
            if name != task_file.NO_ROD:
                wanted.append(rods.BY_ID[rods.choice_id(price, name)])
        return tuple(wanted)

    def test_defaults_leave_the_50000_tier_off(self):
        self.assertEqual(task_file.NO_ROD, task_file.ROD_TIER_DEFAULTS[50000])
        self.assertEqual(["通用款", "高性能款", "典藏款"], [r.cn for r in self._wanted()])

    def test_dearest_affordable_wanted_rod(self):
        self.assertEqual("rod_classic", rods.pick(set(), 60000, self._wanted()).id)
        self.assertEqual("rod_all_purpose", rods.pick(set(), 3000, self._wanted()).id)
        self.assertIsNone(rods.pick(set(), 900, self._wanted()))
        self.assertIsNone(rods.pick(set(), None, self._wanted()))

    def test_each_tier_takes_its_own_pick(self):
        wanted = self._wanted(p12500="黑曜之楔", p50000="泰坦拖網")
        self.assertEqual("rod_titan_trawl", rods.pick(set(), 60000, wanted).id)
        self.assertEqual("rod_obsidian_wedge", rods.pick(set(), 20000, wanted).id)

    def test_same_or_lower_level_never_bought(self):
        # Leo 12-11 「用戶本來就有更好的釣竿了 就不要去買平級和低級的」.
        wanted = self._wanted(p50000="泰坦征服者")
        self.assertIsNone(rods.pick({"rod_thread_of_fate"}, 10**6, wanted))
        self.assertIsNone(rods.pick({"rod_selfless"}, 12000, wanted))
        self.assertEqual("rod_titan_trawl", rods.pick({"rod_selfless"}, 50000, wanted).id)
        self.assertEqual(50000, rods.cheapest_wanted({"rod_selfless"}, wanted))

    def test_the_masterpiece_is_never_a_choice(self):
        for ids in rods.TIER_CHOICES.values():
            self.assertNotIn("rod_masterpiece", ids)
        self.assertNotIn("rod_masterpiece", rods.SURE_IN_SHOP)

    def test_choice_names_in_both_clients(self):
        self.assertEqual("rod_titan_trawl", rods.choice_id(50000, "泰坦拖網"))
        self.assertEqual("rod_titan_trawl", rods.choice_id(50000, "泰坦征服者"))
        self.assertEqual("rod_thread_of_fate", rods.choice_id(50000, "something else"))

    def test_every_tier_has_a_setting_with_its_choices(self):
        for price in rods.TIER_PRICES:
            options = task_file.ROD_TIER_CHOICES[price]
            self.assertEqual(task_file.NO_ROD, options[0])
            self.assertEqual(len(rods.TIER_CHOICES[price]) + 1, len(options))
            self.assertIn(task_file.ROD_TIER_DEFAULTS[price], options)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class RodShopGame:
    """The fishing scene, its shop (购买 tab) and the bag's 渔具 page, as the
    tool's OCR hands them on (简中 words, 1920 reference pixels)."""

    COLUMNS = (480, 810, 1144, 1476)
    ROWS = (250, 360, 472, 580)

    def __init__(self, clock, owned=("rod_all_purpose",), silver=30000, worn="rod_all_purpose", price_shown=None, unread=()):
        self.clock = clock
        self.state = "scene"
        self.tab = None
        self.box = None
        self.owned = set(owned)
        self.silver = silver
        self.worn = worn
        self.picked = None
        self.gear = False
        self.price_shown = dict(price_shown or {})
        self.unread = set(unread)
        self.buy_presses = []
        self.sold = [r for r in rods.RODS if r.price is not None and r.price <= 50000]

    def tick(self, seconds):
        self.clock.t += max(0.0, float(seconds))

    def frame(self):
        self.tick(0.05)
        return None

    def key(self, key, _seconds, **_k):
        if self.state == "scene" and key == scene.SHOP_KEY:
            self.state, self.tab = "shop", None
        elif self.state == "scene" and key == scene.BAG_KEY:
            self.state, self.gear = "bag", False
        return True

    def _cell_at(self, index):
        return self.COLUMNS[index % 4], self.ROWS[index // 4]

    @staticmethod
    def _near(x, y, point, room=30):
        return abs(x - point[0]) <= room and abs(y - point[1]) <= room

    def click(self, x, y, *_a, **_k):
        self.tick(0.1)
        if self.state == "shop":
            if self.box is not None:
                if self._near(x, y, scene.BUY_POINT):
                    rod = self.box
                    self.buy_presses.append(rod.id)
                    self.silver -= rod.price
                    self.owned.add(rod.id)
                    self.box = None
                elif self._near(x, y, scene.BUY_CLOSE_POINT):
                    self.box = None
                return
            if self._near(x, y, scene.SHOP_TAB_POINT):
                self.tab = "buy"
            elif self._near(x, y, scene.SHOP_BACK_POINT):
                self.state = "scene"
            elif self.tab == "buy":
                for index, rod in enumerate(self.sold):
                    cx, cy = self._cell_at(index)
                    if self._near(x, y, (cx + rods.CELL_OFFSET[0], cy + rods.CELL_OFFSET[1])) and rod.id not in self.owned:
                        self.box = rod
        elif self.state == "bag":
            if self._near(x, y, rods.GEAR_TAB_POINT):
                self.gear = True
            elif self._near(x, y, scene.BAG_BACK_POINT):
                self.state = "scene"
            elif self.gear and self._near(x, y, rods.CHANGE_POINT):
                if self.picked in self.owned:
                    self.worn = self.picked
            elif self.gear:
                for rod_id, (cx, cy) in self._cards().items():
                    if self._near(x, y, (cx, cy), 60):
                        self.picked = rod_id

    def _cards(self):
        out = {}
        for index, rod in enumerate(r for r in rods.RODS if r.id in self.owned or r.id == "rod_old"):
            left, top = 847 + 171 * (index % 5), 151 + 400 * (index // 5)
            out[rod.id] = (left + 60, top + 149 + 14)
        return out

    def boxes(self, _frame, roi, _name):
        box = lambda text, x, y, w=120: SimpleNamespace(name=text, x=float(x), y=float(y), width=float(w), height=28.0)
        if roi == scene.TITLE_ROI:
            return [box({"shop": "商店", "bag": "钓鱼包"}.get(self.state, ""), 230, 30)] if self.state != "scene" else []
        if roi == scene.SCENE_WORDS_ROI and self.state == "scene":
            return [box("使用时间", 200, 120)]
        if roi == scene.IDLE_COINS_ROI and self.state == "scene":
            return [box(f"{self.silver:,}", 900, 35)]
        if self.state == "shop" and roi == rods.SILVER_ROI:
            return [box(f"{self.silver:,}", 1568, 38)]
        if self.state == "shop" and self.box is not None:
            if roi == scene.BUY_BOX_ROI:
                return [box(self.box.cn, 520, 330), box("购买", 1230, 720, 60)]
            if roi == scene.BUY_LINE_ROI:
                return [box(f"1个 {self.box.price:,}", 640, 620)]
            return []
        if self.state == "shop" and self.tab == "buy" and roi == rods.SHOP_GRID_ROI:
            out = []
            for index, rod in enumerate(self.sold):
                x, y = self._cell_at(index)
                out.append(box(rod.cn, x, y))
                if rod.id in self.unread:
                    continue
                if rod.id in self.owned:
                    out += [box("购买成功", x, y + 32), box("各账号限量1次 1／1", x, y + 66, 200)]
                else:
                    price = self.price_shown.get(rod.id, rod.price)
                    out += [box(f"◎{price:,}", x, y + 32), box("各账号限量1次 0／1", x, y + 66, 200)]
            return out
        if self.state == "bag" and self.gear and roi == rods.GEAR_ROI:
            out = []
            for rod_id, (cx, cy) in self._cards().items():
                out.append(box(rods.BY_ID[rod_id].cn, cx - 30, cy - 14, 60))
                if rod_id == self.worn:
                    out.append(box("穿戴中", cx - 50, cy - 160, 70))
            return out
        return []


def rod_task(game, **options):
    task = object.__new__(task_file.FishingTask)
    task.config = {task_file.BUY_ROD_KEY: True, **options}
    task.next_frame = task.capture_frame = game.frame
    task._boxes = game.boxes
    task._send_game_key = game.key
    task._click_reference = game.click
    task._click_reference_box = lambda b, *a, **k: game.click(b.x + b.width / 2, b.y + b.height / 2)
    task.scroll_client = lambda *a, **k: None
    task.sleep = game.tick
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda *_a, **_k: None
    task.warnings = []
    task.log_warning = lambda text, *_a, **_k: task.warnings.append(text)
    task._rod_due, task._rod_off, task._rod_owned, task.rods_bought = True, False, None, []
    return task


class UpgradeRodFlowTests(unittest.TestCase):
    def run_upgrade(self, game, **options):
        task = rod_task(game, **options)
        with mock.patch.object(task_file, "monotonic", game.clock):
            opened = task.upgrade_rod()
        return task, opened

    def test_buys_the_dearest_wanted_rod_and_wears_it(self):
        game = RodShopGame(Clock(), silver=30000)
        task, opened = self.run_upgrade(game)
        self.assertTrue(opened)
        self.assertEqual(["rod_classic"], game.buy_presses)
        self.assertEqual("rod_classic", game.worn)
        self.assertEqual("scene", game.state)
        self.assertEqual(["典藏款"], task.rods_bought)
        self.assertFalse(task._rod_off, task.warnings)

    def test_the_tier_pick_is_what_gets_bought(self):
        game = RodShopGame(Clock(), silver=30000)
        self.run_upgrade(game, **{task_file.ROD_TIER_KEYS[12500]: "黑曜之楔"})
        self.assertEqual(["rod_obsidian_wedge"], game.buy_presses)
        self.assertEqual("rod_obsidian_wedge", game.worn)

    def test_switch_off_or_tier_off_buys_nothing(self):
        game = RodShopGame(Clock(), silver=10**6)
        task, opened = self.run_upgrade(game, **{task_file.BUY_ROD_KEY: False})
        self.assertFalse(opened)
        self.assertEqual("scene", game.state)
        game = RodShopGame(Clock(), silver=10**6)
        self.run_upgrade(game, **{task_file.ROD_TIER_KEYS[price]: task_file.NO_ROD for price in (5000, 12500, 50000)})
        self.assertEqual([], game.buy_presses)

    def test_not_enough_silver_does_not_open_the_shop_again(self):
        # The first look learns what is owned (通用款); 4,000 pays for no
        # higher tier, so after that the shop stays shut until a sale.
        game = RodShopGame(Clock(), silver=4000, owned=("rod_all_purpose",))
        task, opened = self.run_upgrade(game)
        self.assertTrue(opened)
        self.assertEqual({"rod_all_purpose"}, task._rod_owned)
        self.assertEqual([], game.buy_presses)
        self.assertEqual("scene", game.state)
        task._rod_due = True
        with mock.patch.object(task_file, "monotonic", game.clock):
            self.assertFalse(task.upgrade_rod())
        self.assertEqual("scene", game.state)

    def test_a_better_rod_owned_blocks_every_lower_tier(self):
        game = RodShopGame(Clock(), silver=10**6, owned=("rod_thread_of_fate",), worn="rod_thread_of_fate")
        task, _opened = self.run_upgrade(game, **{task_file.ROD_TIER_KEYS[50000]: "泰坦征服者"})
        self.assertEqual([], game.buy_presses)
        self.assertEqual("rod_thread_of_fate", game.worn)
        self.assertEqual("scene", game.state)

    def test_a_price_that_does_not_match_is_never_pressed(self):
        game = RodShopGame(Clock(), silver=30000, price_shown={"rod_classic": 1250})
        task, _opened = self.run_upgrade(game)
        self.assertEqual([], game.buy_presses)
        self.assertTrue(task._rod_off)
        self.assertEqual("scene", game.state)

    def test_an_unreadable_cell_stops_before_buying(self):
        game = RodShopGame(Clock(), silver=30000, unread=("rod_selfless",))
        task, _opened = self.run_upgrade(game)
        self.assertEqual([], game.buy_presses)
        self.assertTrue(task._rod_off)
        self.assertEqual("scene", game.state)


if __name__ == "__main__":
    unittest.main()
