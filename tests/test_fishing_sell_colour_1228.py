"""Selling fish on a picture whose colours are off (player 2026-12-28: 「钓鱼
没法自动卖，总是点到日常去请鱼笼，背包里的卖不掉」).

The kind of a fish was told by its shells' colours alone.  With a driver
filter or a washed-out picture that refused every sale, and each refusal went
home over 每日结算 and the 鱼笼.  Now the shells are counted when the colours
do not fit, a sale that failed is tried once more in the bag, and the stop
says what it failed at.
"""

import unittest
from unittest import mock

import cv2
import numpy as np

import src.tasks.FishingTask as task_file
from src.tasks.fishing import scene
from tests.test_fishing_task import FIXTURES, GRID_XY, Clock, FakeGame, fake_task


def _full(name):
    frame = np.full((1080, 1920, 3), 235, np.uint8)
    crop = cv2.imread(str(FIXTURES / "bag" / name))
    x, y = GRID_XY
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return frame


def _table(change):
    return np.clip(change(np.arange(256, dtype=np.float32)), 0, 255).astype(np.uint8)


def _lut(change):
    table = _table(change)
    return lambda frame: cv2.LUT(frame, table)


def _warm(blue, green):
    tables = np.dstack([_table(lambda v: v * blue), _table(lambda v: v * green), _table(lambda v: v)])
    return lambda frame: cv2.LUT(frame, tables)


def _pale(frame):
    grey = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return cv2.addWeighted(frame, 0.6, grey, 0.4, 0)


COLOURS = {
    "as it is": lambda frame: frame,
    "bright": _lut(lambda v: v * 1.2 + 10),
    "dim": _lut(lambda v: v * 0.7),
    "grey veil": _lut(lambda v: v * 0.62 + 45),
    "washed out": _lut(lambda v: 255 * (v / 255) ** 0.6),
    "gamma": _lut(lambda v: 255 * (v / 255) ** 1.5),
    "warm": _warm(0.7, 0.92),
    "very warm": _warm(0.5, 0.8),
    "pale": _pale,
}
# The colours alone refuse every fish in these (what the player's words fit).
REFUSED_BEFORE = ("grey veil", "washed out", "very warm", "pale")

# Real bags with one kind on screen, before and after 全选.
BAGS = (
    ("grid_normal.jpg", "normal", False),
    ("grid_normal_picked.jpg", "normal", True),
    ("grid_rare.jpg", "rare", False),
    ("grid_rare_live.webp", "rare", False),
    ("grid_rare_live_picked.webp", "rare", True),
)
SIZES = ((1920, 1080), (1280, 720))


class CountedShellsTest(unittest.TestCase):
    def test_one_kind_is_told_whatever_the_colours(self):
        for name, kind, picked in BAGS:
            bag = _full(name)
            for size in SIZES:
                small = cv2.resize(bag, size, interpolation=cv2.INTER_AREA)
                for colour, change in COLOURS.items():
                    with self.subTest(bag=name, size=size, colour=colour):
                        frame = change(small)
                        self.assertTrue(scene.counted_only(frame, kind, scene.bag_cells(frame, picked=picked)))

    def test_the_colours_alone_refused_them(self):
        bag = _full("grid_normal.jpg")
        for colour in REFUSED_BEFORE:
            with self.subTest(colour=colour):
                self.assertFalse(scene.only_kind(scene.bag_cells(COLOURS[colour](bag)), "normal"))

    def test_a_mixed_or_empty_bag_is_no_kind(self):
        # 筛选 全体: 9 传说 (8 locked MAX 美人鱼), 7 稀有 and the 一般.
        for name in ("grid_all.jpg", "grid_all_picked.jpg", "grid_empty.jpg"):
            bag = _full(name)
            for colour, change in COLOURS.items():
                with self.subTest(bag=name, colour=colour):
                    kinds = set(scene.bag_cells_counted(change(bag))) - {"empty", "unknown"}
                    # The locked 传说 can be hard to tell under 全选's wash.
                    self.assertTrue({"normal", "rare"} <= kinds if "all" in name else not kinds, kinds)

    def test_no_fish_is_taken_for_another_kind(self):
        true = scene.bag_cells(_full("grid_all.jpg"))
        for colour, change in COLOURS.items():
            with self.subTest(colour=colour):
                counted = scene.bag_cells_counted(change(_full("grid_all.jpg")))
                wrong = [(a, b) for a, b in zip(true, counted) if a != b and b != "unknown"]
                self.assertEqual([], wrong)

    def test_another_kind_seen_by_its_colour_still_refuses(self):
        # One fish the count cannot tell: the colours decide on it while they
        # are right about the others.
        counted = ["normal"] * 20 + ["unknown"]
        with mock.patch.object(scene, "bag_cells_counted", return_value=counted):
            self.assertFalse(scene.counted_only(None, "normal", ["normal"] * 20 + ["rare"]))
            self.assertTrue(scene.counted_only(None, "normal", ["normal"] * 20 + ["unknown"]))
            # ... and not when they call the 一般 稀有 as well.
            self.assertTrue(scene.counted_only(None, "normal", ["rare"] * 20 + ["rare"]))

    def test_the_count_of_picked_fish(self):
        for text, some in (("00", False), ("0 ▸ 0", False), ("", False), ("12975", True), ("70 7,000", True)):
            with self.subTest(text=text):
                self.assertEqual(some, scene.some_selected(text))


BAG_FRAMES = {name.rsplit(".", 1)[0]: _full(name) for name, _kind, _picked in BAGS}


class ShiftedGame(FakeGame):
    """The real bags in a picture with its colours changed."""

    def __init__(self, clock, colour="as it is", **kw):
        super().__init__(clock, **kw)
        self.colour = COLOURS[colour]

    def _bag_shot(self):
        name = {"normal": "grid_normal", "rare": "grid_rare_live"}.get(self.filter)
        frame = super()._bag_shot()
        if name and self.on_screen():
            toggle = frame[985:1025, 1500:1640].copy()
            picked = self.state == "select" and self.toggle_on
            frame = BAG_FRAMES[name + ("_picked" if picked else "")].copy()
            if self.state == "select":
                frame[985:1025, 1500:1640] = toggle
        return self.colour(frame)


class SellRunTest(unittest.TestCase):
    def run_sale(self, prepare=None, **kw):
        clock = Clock()
        game = ShiftedGame(clock, bag_full_after=1, **kw)
        task = fake_task(game, clock, count=2, home=False, **{task_file.SELL_RARE_KEY: True})
        lines = []
        task.log_info = task.log_warning = lambda line, *_a, **_k: lines.append(line)
        if prepare:
            prepare(task, game)
        with mock.patch.object(task_file, "monotonic", clock):
            ok = task.run()
        return ok, task, game, lines

    def test_a_full_bag_is_sold_whatever_the_colours(self):
        for colour in COLOURS:
            with self.subTest(colour=colour):
                ok, task, game, lines = self.run_sale(colour=colour, rare=4)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(["normal", "rare"], game.sold_kinds)
                self.assertEqual(0, task.recoveries)
                self.assertFalse([line for line in lines if "再试一次" in line])

    def test_select_all_left_on_from_before(self):
        def left_on(_task, game):
            game.toggle_on = True

        for colour in ("as it is", "washed out"):
            with self.subTest(colour=colour):
                ok, task, game, _lines = self.run_sale(left_on, colour=colour)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(["normal"], game.sold_kinds)
                self.assertEqual(0, task.recoveries)

    def test_a_filter_press_not_taken_is_tried_again_in_the_bag(self):
        # 筛选没切到稀有鱼，不卖 (player logs #193 1280x720, #194 1536x864):
        # the 稀有 stayed and the bag was full again soon.
        def first_rare_fails(task, _game):
            real, asked = task._set_filter, []

            def set_filter(kind):
                asked.append(kind)
                return False if kind == "rare" and asked.count("rare") == 1 else real(kind)

            task._set_filter = set_filter

        ok, task, game, lines = self.run_sale(first_rare_fails, rare=4)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(["normal", "rare"], game.sold_kinds)
        self.assertEqual(0, task.recoveries)
        self.assertEqual(1, len([line for line in lines if "稀有鱼没卖成，在背包里再试一次" in line]))

    def test_the_stop_says_what_the_sale_failed_at(self):
        ok, task, game, _lines = self.run_sale(filter_stuck=True)
        self.assertFalse(ok)
        self.assertEqual([], game.sold_kinds)
        self.assertIn("背包满了，卖鱼没有完成（", task.info["状态"])
        self.assertIn("筛选", task.info["状态"])

    def test_no_second_sale_after_the_confirm(self):
        # 确认 pressed and the box still there: the fish may be gone already.
        asked = []

        def confirm_hangs(task, _game):
            def sell_kind(kind):
                asked.append(kind)
                task._sell_confirmed, task._sell_why = True, "出售的确认框按了「确认」没关掉"
                return "failed"

            task._sell_kind = sell_kind

        ok, task, _game, _lines = self.run_sale(confirm_hangs)
        self.assertFalse(ok)
        self.assertEqual(task.recoveries + 1, len(asked))


if __name__ == "__main__":
    unittest.main()
