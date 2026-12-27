"""魂之盘's token shop: the page and the amount window read by the real OCR
from 简中 and 繁中 pictures (4K clone 2026-12-27), and what gets bought."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks import SoulWagerTask as module
from src.tasks.soul_wager import token_shop
from src.tasks.soul_wager.token_shop import Ware
from src.tasks.SoulWagerTask import SoulWagerTask
from src.utils import game_text
from src.utils.press_confirm import press_and_confirm

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except Exception:  # pragma: no cover - the real OCR is optional here
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "soul_wager"


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

    def boxes(self, name, roi):
        file = FIXTURES / f"{name}.jpg"
        picture = cv2.imread(str(file if file.exists() else file.with_suffix(".png")))
        x, y, w, h = roi
        found = []
        for points, (text, _score) in self.engine.ocr(picture[y : y + h, x : x + w])[0] or []:
            xs, ys = [p[0] + x for p in points], [p[1] + y for p in points]
            found.append(
                SimpleNamespace(
                    name=game_text.to_tool_text(text, False),
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                )
            )
        return found

    def test_the_bought_window_in_both_languages(self):
        for name in ("token_bought_cn", "token_bought_tw"):
            with self.subTest(name):
                point = token_shop.bought_point(self.boxes(name, token_shop.BOUGHT_ROI))
                self.assertLess(abs(point[0] - 960) + abs(point[1] - 593), 12)
                self.assertIsNone(token_shop.read_wares(self.boxes(name, token_shop.GRID_ROI)))
        for name in ("token_shop_cn", "token_shop_tw", "token_shop_live_cn"):
            with self.subTest(name):
                self.assertIsNone(token_shop.bought_point(self.boxes(name, token_shop.BOUGHT_ROI)))

    def test_the_page_after_five_were_bought(self):
        wares = token_shop.read_wares(self.boxes("token_shop_sold_cn", token_shop.GRID_ROI))
        by_name = {ware.name: ware for ware in wares}
        self.assertEqual(10, len(wares))
        for name in ("女神之泪", "顶级招募契约书", "高级招募契约书", "精炼粉末", "金币"):
            self.assertEqual((0, None), (by_name[name].left, by_name[name].price), name)
        for name in ("火圣石", "水圣石", "风圣石", "光明圣石", "黑暗圣石"):
            self.assertEqual((0, 10), (by_name[name].bought, by_name[name].left), name)

    def test_all_ten_cards_in_both_languages(self):
        for name in ("token_shop_cn", "token_shop_tw"):
            with self.subTest(name):
                self.assertTrue(token_shop.on_shop(self.boxes(name, token_shop.TITLE_ROI)))
                self.assertIsNotNone(token_shop.tab_point(self.boxes(name, token_shop.TAB_ROI)))
                self.assertEqual(
                    5000, token_shop.read_tokens(self.boxes(name, token_shop.TOKENS_ROI))
                )
                wares = token_shop.read_wares(self.boxes(name, token_shop.GRID_ROI))
                self.assertEqual(set(token_shop.names()), {ware.name for ware in wares})
                by_name = {ware.name: ware for ware in wares}
                for one in token_shop.wares():
                    ware = by_name[one["name"]]
                    self.assertEqual(
                        (0, one["limit"], one["price"]), (ware.bought, ware.limit, ware.price)
                    )
                self.assertLess(abs(by_name["精炼粉末"].at[0] - 825), 12)
                self.assertLess(abs(by_name["黑暗圣石"].at[1] - 575), 12)

    def test_the_page_as_the_game_s_own_frame_reads(self):
        """Lossless, as live: 「0/10」 comes as 「010」 and two cards' lines as one
        text (4K clone 2026-12-27); the JPEGs above read clean."""
        wares = token_shop.read_wares(self.boxes("token_shop_live_cn", token_shop.GRID_ROI))
        self.assertEqual(
            {one["name"]: (0, one["limit"], one["price"]) for one in token_shop.wares()},
            {ware.name: (ware.bought, ware.limit, ware.price) for ware in wares},
        )
        self.assertEqual(
            5000, token_shop.read_tokens(self.boxes("token_shop_live_cn", token_shop.TOKENS_ROI))
        )

    def test_the_chip_read_as_a_digit_in_the_amount_line(self):
        box = token_shop.read_box(self.boxes("token_box_chip_as_digit_tw", token_shop.BOX_ROI))
        self.assertEqual(("光明圣石", 10, 1000, 10), (box.name, box.amount, box.total, box.most))

    def test_the_reward_layer_and_the_pages_read_by_the_ocr(self):
        from src.tasks.soul_wager import missions

        shown = self.boxes("missions_reward_cn", missions.REWARD_ROI)
        self.assertTrue(missions.reward_up(shown))
        for name in ("missions_taken_cn", "missions_taken_tw", "missions_claimable_cn"):
            with self.subTest(name):
                self.assertTrue(missions.on_page(self.boxes(name, missions.TITLE_ROI)))
                self.assertFalse(missions.reward_up(self.boxes(name, missions.REWARD_ROI)))
                self.assertEqual(
                    missions.ALL_POINT[1],
                    round(missions.all_point(self.boxes(name, missions.ALL_ROI))[1], -1) + 3,
                )

    def test_the_amount_line_read_as_two_words(self):
        box = token_shop.read_box(self.boxes("token_box_two_words_cn", token_shop.BOX_ROI))
        self.assertEqual(("高级招募契约书", 1, 500, 2), (box.name, box.amount, box.total, box.most))

    def test_a_bought_out_card(self):
        wares = token_shop.read_cards(self.boxes("token_shop_other_tab_cn", token_shop.GRID_ROI))
        by_name = {ware.name: ware for ware in wares}
        self.assertEqual(
            (10, 10, None, 0),
            (
                by_name["金币"].bought,
                by_name["金币"].limit,
                by_name["金币"].price,
                by_name["金币"].left,
            ),
        )
        self.assertEqual([], token_shop.plan(wares, 5000, token_shop.names()))

    def test_the_amount_window(self):
        box = token_shop.read_box(self.boxes("token_box_max_cn", token_shop.BOX_ROI))
        self.assertEqual(("精炼粉末", 10, 1000, 10), (box.name, box.amount, box.total, box.most))
        box = token_shop.read_box(self.boxes("token_box_min_tw", token_shop.BOX_ROI))
        self.assertEqual(("精炼粉末", 1, 100, 10), (box.name, box.amount, box.total, box.most))

    def test_the_shop_page_is_not_the_window(self):
        self.assertIsNone(token_shop.read_box(self.boxes("token_shop_cn", token_shop.BOX_ROI)))
        for name, up in (
            ("token_shop_cn", False),
            ("token_shop_tw", False),
            ("token_shop_live_cn", False),
            ("token_box_max_cn", True),
            ("token_box_min_tw", True),
            ("token_box_two_words_cn", True),
        ):
            self.assertIs(up, token_shop.box_up(self.boxes(name, token_shop.BOX_ROI)), name)


def ware(name, bought=0):
    one = next(item for item in token_shop.wares() if item["name"] == name)
    done = bought >= one["limit"]
    return Ware(name, (0, 0), bought, one["limit"], None if done else one["price"])


class PlanTest(unittest.TestCase):
    def all(self, **bought):
        return [ware(name, bought.get(name, 0)) for name in token_shop.names()]

    def buys(self, shown, tokens, wanted=None):
        wanted = token_shop.names() if wanted is None else wanted
        return [(one.name, amount) for one, amount in token_shop.plan(shown, tokens, wanted)]

    def test_five_thousand_buys_the_first_five_in_full(self):
        self.assertEqual(
            [
                ("顶级招募契约书", 1),
                ("女神之泪", 1),
                ("高级招募契约书", 2),
                ("精炼粉末", 10),
                ("金币", 10),
            ],
            self.buys(self.all(), 5000),
        )

    def test_only_what_is_chosen_in_the_order_it_was_chosen(self):
        self.assertEqual(
            [("火圣石", 10), ("金币", 5)], self.buys(self.all(), 1500, ["火圣石", "金币"])
        )
        self.assertEqual(
            [("金币", 10), ("火圣石", 5)], self.buys(self.all(), 1500, ["金币", "火圣石"])
        )

    def test_what_is_left_of_a_limit_and_of_the_chips(self):
        shown = self.all(**{"顶级招募契约书": 1, "高级招募契约书": 1, "精炼粉末": 7})
        self.assertEqual(
            [("女神之泪", 1), ("高级招募契约书", 1), ("精炼粉末", 3), ("金币", 2)],
            self.buys(shown, 2050),
        )

    def test_too_few_chips_for_a_dear_one_go_to_the_next(self):
        self.assertEqual([("高级招募契约书", 1), ("精炼粉末", 4)], self.buys(self.all(), 900))
        self.assertEqual([], self.buys(self.all(), 99))

    def test_a_card_that_was_not_seen_is_not_bought(self):
        shown = [ware("金币")]
        self.assertEqual([("金币", 10)], self.buys(shown, 5000))


class ReadTest(unittest.TestCase):
    @staticmethod
    def box(name, x, y, width=80, height=24):
        return SimpleNamespace(
            name=name, x=x - width / 2, y=y - height / 2, width=width, height=height
        )

    def test_a_card_read_in_part_has_nothing_to_buy(self):
        boxes = [self.box("金币", 1169, 287), self.box("100", 1187, 361)]
        part = token_shop.read_cards(boxes)[0]
        self.assertEqual((None, 0), (part.bought, part.left))
        self.assertEqual([], token_shop.plan([part], 5000, ["金币"]))
        boxes.append(self.box("各账号限量10次3/10", 1169, 328, 150))
        self.assertEqual([Ware("金币", (1169, 287), 3, 10, 100)], token_shop.read_cards(boxes))

    def test_a_neighbour_s_lines_are_not_taken(self):
        boxes = [
            self.box("金币", 1169, 287),
            self.box("各账号限量2次1/2", 1341, 328, 150),
            self.box("500", 1359, 361),
        ]
        self.assertIsNone(token_shop.read_cards(boxes)[0].bought)

    def test_a_sold_out_card_without_its_count_is_full(self):
        boxes = [
            self.box("女神之泪", 996, 286),
            self.box("各账号限量1次1/", 994, 328, 150),
            self.box("购买成功", 996, 362),
        ]
        self.assertEqual([Ware("女神之泪", (996, 286), 1, 1, None)], token_shop.read_cards(boxes))

    def test_limit_lines_as_the_ocr_gives_them(self):
        for line, bought in (
            ("各账号限量10次010", 0),
            ("各账号限量10次3／10", 3),
            ("每个帐户限10次1010", 10),
        ):
            boxes = [
                self.box("金币", 1169, 287),
                self.box("100", 1187, 361),
                self.box(line, 1169, 328, 150),
            ]
            self.assertEqual(bought, token_shop.read_cards(boxes)[0].bought, line)
        for line in ("各账号限量10次10", "各账号限量10次12/10", "各账号限量10次"):
            boxes = [
                self.box("金币", 1169, 287),
                self.box("100", 1187, 361),
                self.box(line, 1169, 328, 150),
            ]
            self.assertIsNone(token_shop.read_cards(boxes)[0].bought, line)

    def test_two_cards_lines_in_one_text(self):
        boxes = [
            self.box("光明圣石", 1169, 575),
            self.box("黑暗圣石", 1341, 575),
            self.box("各账号限量10次2/10各账号限量10次010", 1255, 616, 325),
            self.box("100", 1187, 649),
            self.box("100", 1359, 649),
        ]
        wares = {ware.name: ware.bought for ware in token_shop.read_cards(boxes)}
        self.assertEqual({"光明圣石": 2, "黑暗圣石": 0}, wares)

    def test_a_page_with_cards_missing_is_no_page(self):
        boxes = []
        for index, one in enumerate(token_shop.wares()):
            x, y = 825 + 172 * (index % 6), 287 + 288 * (index // 6)
            boxes += [
                self.box(one["name"], x, y),
                self.box(f"各账号限量{one['limit']}次0/{one['limit']}", x, y + 41, 150),
                self.box(f"{one['price']:,}", x + 18, y + 74),
            ]
        self.assertEqual(10, len(token_shop.read_wares(boxes)))
        self.assertIsNone(token_shop.read_wares(boxes[:18] + boxes[27:]))

    def test_the_bought_window_needs_its_button(self):
        words = [self.box("购买完成", 1168, 648)]  # a sold-out card on the 繁中 client
        self.assertIsNone(token_shop.bought_point(words))
        words.append(self.box("确认", 960, 593))
        self.assertEqual((960, 593), token_shop.bought_point(words))

    def test_the_chip_read_as_a_digit_is_no_price(self):
        boxes = [
            self.box("火圣石", 1685, 287),
            self.box("各账号限量10次0/10", 1685, 328, 150),
            self.box("3", 1660, 361, 30),
            self.box("100", 1703, 361),
        ]
        self.assertEqual(0, token_shop.read_cards(boxes)[0].bought)
        self.assertIsNone(token_shop.read_cards(boxes[:3])[0].bought)

    def test_two_numbers_are_no_chip_count(self):
        self.assertIsNone(token_shop.read_tokens([self.box("5,000", 0, 0), self.box("12", 90, 0)]))
        self.assertEqual(350, token_shop.read_tokens([self.box("350", 0, 0)]))


def word(name, x, y, width=80, height=24):
    return SimpleNamespace(name=name, x=x - width / 2, y=y - height / 2, width=width, height=height)


def near(point, spot, reach=30):
    return abs(point[0] - spot[0]) <= reach and abs(point[1] - spot[1]) <= reach


class Shop:
    """The lobby, the shop page and the amount window, as words and presses."""

    def __init__(self, tokens=5000, bought=None, deaf=(), other_tab=False):
        self.tokens, self.bought = tokens, dict(bought or {})
        self.page, self.open, self.amount = "lobby", None, 1
        self.deaf = set(deaf)  # names whose 「购买」 does nothing
        self.other_tab = other_tab
        self.buys = []
        self.bought_up = False  # 「购买完成」 over the page, as the game shows it
        self.eaten = 0  # presses that only closed it somewhere else than its button

    def spot(self, index):
        return 825 + 172 * (index % 6), 287 + 288 * (index // 6)

    def left(self, one):
        return one["limit"] - self.bought.get(one["name"], 0)

    def most(self, one):
        return min(self.left(one), self.tokens // one["price"])

    def words(self):
        if self.page == "lobby":
            return [word("棋盘列表", 170, 125)]
        found = [
            word("玩法商店", 324, 50),
            word("魂之盘商店", 295, 500),
            word(f"{self.tokens:,}", 1755, 58),
        ]
        if self.other_tab:
            return found + [word("钓鱼竿", 825, 287)]
        for index, one in enumerate(token_shop.wares()):
            x, y = self.spot(index)
            if self.bought_up and index in (6, 7, 8):  # under the window
                continue
            used = self.bought.get(one["name"], 0)
            found.append(word(one["name"], x, y))
            found.append(word(f"各账号限量{one['limit']}次{used}/{one['limit']}", x, y + 41, 150))
            found.append(
                word("购买成功" if used >= one["limit"] else f"{one['price']:,}", x + 18, y + 74)
            )
        if self.bought_up:
            found += [word("购买完成。", 954, 515), word("确认", 960, 593)]
        if self.open is not None:
            one = self.open
            found.append(word(one["name"], 551, 353))
            found.append(word(f"{self.amount}个{self.amount * one['price']:,}", 732, 617))
            found.append(word(f"可购买{self.most(one)}个", 1351, 689))
            found.append(word("购买", 1311, 728))
            found.append(word("MIN", 562, 721))
            found.append(word("MAX", 901, 721))
        return found

    def click(self, x, y, **_):
        point = (x, y)
        if self.page == "lobby":
            if near(point, token_shop.BAG_POINT):
                self.page = "shop"
            return
        if self.bought_up:  # any press closes it and does nothing else
            self.bought_up = False
            self.eaten += not near(point, (960, 593))
            return
        if self.open is not None:
            one = self.open
            if near(point, token_shop.CLOSE_POINT):
                self.open = None
            elif near(point, token_shop.MAX_POINT):
                self.amount = max(1, self.most(one))
            elif near(point, token_shop.MIN_POINT):
                self.amount = 1
            elif near(point, token_shop.MORE_POINT, 12):
                self.amount = min(self.amount + 1, max(1, self.most(one)))
            elif near(point, token_shop.BUY_POINT) and one["name"] not in self.deaf:
                self.tokens -= self.amount * one["price"]
                self.bought[one["name"]] = self.bought.get(one["name"], 0) + self.amount
                self.buys.append((one["name"], self.amount))
                self.open = None
                self.bought_up = True
            return
        if near(point, token_shop.BACK_POINT):
            self.page = "lobby"
        elif self.other_tab and near(point, (295, 500), 60):
            self.other_tab = False
        elif not self.other_tab:
            for index, one in enumerate(token_shop.wares()):
                if near(point, self.spot(index), 60) and self.left(one):
                    self.open, self.amount = one, 1


class ExchangeTest(unittest.TestCase):
    def task(self, shop, wanted=None):
        clock = [0.0]
        task = object.__new__(SoulWagerTask)
        task.config = {
            module.SHOP_KEY: True,
            module.WARES_KEY: token_shop.names() if wanted is None else wanted,
        }
        task.logged = []
        task.sleep = lambda seconds=0: clock.__setitem__(0, clock[0] + seconds)
        task.info_set = lambda *_: None
        task.log_info = task.logged.append
        task._save_flow_diagnostic = task.logged.append
        task.capture_frame = lambda: None
        task._reference_boxes = lambda _frame, roi, _name: [
            box
            for box in shop.words()
            if roi[0] <= box.x + box.width / 2 <= roi[0] + roi[2]
            and roi[1] <= box.y + box.height / 2 <= roi[1] + roi[3]
        ]

        def click(x, y, after_sleep=0.0):
            shop.click(x, y)
            task.sleep(after_sleep)

        task._click_reference = click
        task._lobby = lambda: True if shop.page == "lobby" else None
        task.press_and_confirm = lambda label, press, confirmed, **options: press_and_confirm(
            label, press, confirmed, sleep=task.sleep, log=task.logged.append, **options
        )
        return task

    def test_five_thousand_chips_buy_the_first_five(self):
        shop = Shop()
        words = self.task(shop)._exchange()
        self.assertEqual(
            [
                ("顶级招募契约书", 1),
                ("女神之泪", 1),
                ("高级招募契约书", 2),
                ("精炼粉末", 10),
                ("金币", 10),
            ],
            shop.buys,
        )
        self.assertEqual((0, "lobby"), (shop.tokens, shop.page))
        self.assertIn("金币×10", words)
        self.assertEqual(0, shop.eaten)  # 「购买完成」 closed by its own button every time

    def test_the_stones_under_the_bought_window_are_bought_too(self):
        shop = Shop(tokens=3000)
        task = self.task(shop, ["水圣石", "风圣石", "光明圣石"])
        task._exchange()
        self.assertEqual([("水圣石", 10), ("风圣石", 10), ("光明圣石", 10)], shop.buys)
        self.assertEqual((0, "lobby", 0), (shop.tokens, shop.page, shop.eaten))
        self.assertNotIn("soul_wager_token_buy_failed", task.logged)

    def test_the_player_s_order_is_the_buying_order(self):
        shop = Shop(tokens=1500)
        self.task(shop, ["金币", "女神之泪", "火圣石"])._exchange()
        self.assertEqual([("金币", 10), ("火圣石", 5)], shop.buys)
        shop = Shop(tokens=2100)
        self.task(shop, ["火圣石", "女神之泪", "金币"])._exchange()
        self.assertEqual([("火圣石", 10), ("女神之泪", 1), ("金币", 1)], shop.buys)

    def test_only_the_ticked_ones_and_what_is_left_of_them(self):
        shop = Shop(tokens=1250, bought={"金币": 4, "火圣石": 10})
        self.task(shop, ["金币", "火圣石", "水圣石"])._exchange()
        self.assertEqual([("金币", 6), ("水圣石", 6)], shop.buys)
        self.assertEqual(50, shop.tokens)

    def test_nothing_ticked_does_not_open_the_shop(self):
        shop = Shop()
        self.assertIn("没勾", self.task(shop, [])._exchange())
        self.assertEqual(("lobby", []), (shop.page, shop.buys))

    def test_no_chips_buys_nothing_and_comes_back(self):
        shop = Shop(tokens=50)
        self.assertIn("没有换到", self.task(shop)._exchange())
        self.assertEqual(("lobby", []), (shop.page, shop.buys))

    def test_a_buy_that_does_not_take_is_pressed_once_and_stops_it(self):
        shop = Shop(deaf={"女神之泪"})
        task = self.task(shop)
        task._exchange()
        self.assertEqual([("顶级招募契约书", 1)], shop.buys)
        self.assertEqual((4000, "lobby", None), (shop.tokens, shop.page, shop.open))
        self.assertIn("soul_wager_token_buy_failed", task.logged)

    def test_a_window_that_is_not_read_is_closed_again(self):
        shop = Shop()
        task = self.task(shop)
        words = shop.words
        shop.words = lambda: [box for box in words() if not (shop.open and box.name == "购买")]
        said = task._exchange()
        self.assertEqual(([], 5000, None, "lobby"), (shop.buys, shop.tokens, shop.open, shop.page))
        self.assertIn("没换成", said)
        self.assertNotIn("筹码不够", said)

    def test_the_shop_opened_on_another_tab(self):
        shop = Shop(tokens=100, other_tab=True)
        self.task(shop, ["金币"])._exchange()
        self.assertEqual([("金币", 1)], shop.buys)

    def test_off_by_default(self):
        task = SoulWagerTask.__new__(SoulWagerTask)
        self.assertNotIn(module.SHOP_KEY, getattr(task, "config", {}) or {})


if __name__ == "__main__":
    unittest.main()
