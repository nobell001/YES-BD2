"""「額外料理」 and the 10000-per-batch cap (Leo 2026-11-10).

Six dishes the game's 2026-11-19 update starts selling: cooked after
everything else, from that date on, each one can be unticked.  A dish whose
card is still bright after a batch (one batch makes 10000 at most) is cooked
again until the card turns grey.
"""

import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade.calendar import UTC_PLUS_8
from src.tasks.map_trade.models import (
    COOKING_RECIPE_TEMPLATES,
    DEFAULT_COOKING_RECIPES,
    EXTRA_COOKING_KEY,
    EXTRA_COOKING_RECIPES,
    FINAL_COOKING_RECIPE,
    OPTIONAL_COOKING_RECIPES,
)
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.trader_cooking import (
    COOKING_BATCH_LIMIT,
    COOKING_IDENTITY_SPECS,
    COOKING_TEMPLATE_DIR,
    CookingFlowMixin,
    CookingRecipeOutcome,
)
from src.tasks.map_trade.vision import Vision
from src.utils.game_text import fix_boxes

try:
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
except ImportError:  # pragma: no cover - the tool always ships onnxocr
    ONNXPaddleOcr = None

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade"
# Where each dish sits in Leo's cooking list (row, column from 1), checked
# against the six detail pages he sent (the dish's name over the same art).
CELLS = {
    "巧克力面包": (1, 3),
    "土豆汤": (1, 4),
    "水果冰沙": (1, 6),
    "黑啤酒炖锅": (2, 7),
    "藏红花甜茶": (4, 4),
    "凯洛养身汤": (5, 1),
    # Leo's sheet of 2026-11-19: the seventh, cut from the 繁中 list at
    # 2560x1440 (the sheet's 22号 picture is the same salmon nigiri).
    "三文鱼芥末寿司": (4, 6),
}
BEFORE = datetime(2026, 11, 18, 12, tzinfo=UTC_PLUS_8)
AFTER = datetime(2026, 11, 19, 12, tzinfo=UTC_PLUS_8)


def _cell(center, shape):
    """The list cell a point is in (cards are 104 wide, 126 apart at 1080p)."""

    scale = shape[0] / 1080
    column = int((center[0] / scale - 745) // 126) + 1
    row = int((center[1] / scale - 137) // 126) + 1
    return row, column


class ExtraDishCardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        task = SimpleNamespace(config={}, info_set=lambda *_a: None)
        cls.vision = Vision(task)
        cls.frames = {}
        for name in ("cooking_list_cn_2k_20261110.jpg", "cooking_list_tw_2k_20261110.jpg"):
            frame = cv2.imread(str(FIXTURES / name))
            assert frame is not None, name
            cls.frames[name, "2K"] = frame
            cls.frames[name, "1080p"] = cv2.resize(
                frame, (1920, 1080), interpolation=cv2.INTER_AREA
            )
            cls.frames[name, "4K"] = cv2.resize(
                frame, (3840, 2160), interpolation=cv2.INTER_CUBIC
            )

    def test_every_extra_dish_has_its_card_picture(self):
        self.assertEqual(set(CELLS), set(EXTRA_COOKING_RECIPES))
        for recipe in EXTRA_COOKING_RECIPES:
            path = COOKING_TEMPLATE_DIR / COOKING_RECIPE_TEMPLATES[recipe]
            with self.subTest(recipe=recipe):
                self.assertTrue(path.is_file(), path)
                self.assertEqual((80, 80), cv2.imread(str(path)).shape[:2])

    def test_each_card_is_found_in_its_own_cell_at_every_size(self):
        for (name, size), frame in self.frames.items():
            for recipe, cell in CELLS.items():
                spec = COOKING_IDENTITY_SPECS[recipe]
                match = self.vision.match(frame, spec)
                with self.subTest(frame=name, size=size, recipe=recipe):
                    self.assertTrue(self.vision.passes(match, spec), match.score)
                    self.assertEqual(cell, _cell(match.center, frame.shape))
                    # All six were cookable, except 凯洛养身汤 in the earlier
                    # (繁中) frame: its card was grey there and is still known.
                    grey = recipe == "凯洛养身汤" and "_tw_" in name
                    self.assertIs(
                        not grey, CookingFlowMixin._cooking_card_enabled(frame, match)
                    )

    def test_no_two_dishes_are_read_in_the_same_cell(self):
        frame = self.frames["cooking_list_cn_2k_20261110.jpg", "2K"]
        seen = {}
        for recipe, spec in COOKING_IDENTITY_SPECS.items():
            match = self.vision.match(frame, spec)
            if not self.vision.passes(match, spec):
                continue
            cell = _cell(match.center, frame.shape)
            self.assertNotIn(cell, seen, f"{recipe} and {seen.get(cell)} share {cell}")
            seen[cell] = recipe
        self.assertLessEqual(set(EXTRA_COOKING_RECIPES), set(seen.values()))


DETAIL_FRAMES = {
    "巧克力面包": "chocolate_bread",
    "土豆汤": "potato_soup",
    "水果冰沙": "fruit_smoothie",
    "黑啤酒炖锅": "dark_beer_stew",
    "藏红花甜茶": "saffron_sweet_tea",
    "凯洛养身汤": "kello_wellness_soup",
}


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class ExtraDishDetailPagesTest(unittest.TestCase):
    """Leo's six detail pages (简中 2560x1440, 2026-11-10): after the card is
    pressed the page must be read as that dish, with a usable 料理 button."""

    @classmethod
    def setUpClass(cls):
        engine = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True, use_npu=False)

        def ocr(*, frame, threshold=0.2, **_kwargs):
            boxes = []
            for points, (text, score) in engine.ocr(frame)[0] or []:
                if score < threshold:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                boxes.append(
                    SimpleNamespace(
                        name=text,
                        x=min(xs),
                        y=min(ys),
                        width=max(xs) - min(xs),
                        height=max(ys) - min(ys),
                        confidence=score,
                    )
                )
            return boxes

        cls.ocr = staticmethod(ocr)

    def _trader(self):
        task = SimpleNamespace(config={}, ocr=self.ocr, info_set=lambda *_a: None)
        trader = object.__new__(Trader)
        trader.task = task
        trader.vision = Vision(task)
        trader._status = lambda *_a: None
        return trader

    def test_each_page_is_read_as_its_own_dish_and_can_be_cooked(self):
        trader = self._trader()
        for recipe, name in DETAIL_FRAMES.items():
            frame = cv2.imread(str(FIXTURES / f"cooking_detail_cn_2k_{name}.jpg"))
            self.assertIsNotNone(frame, name)
            with self.subTest(recipe=recipe):
                detail = trader._cooking_detail_snapshot(recipe, frame)
                self.assertIsNotNone(detail)
                self.assertTrue(detail.enabled)

    def test_a_page_is_not_taken_for_another_dish(self):
        trader = self._trader()
        frame = cv2.imread(str(FIXTURES / "cooking_detail_cn_2k_potato_soup.jpg"))
        for recipe in ("凯洛养身汤", "巧克力面包", "香草牛排"):
            with self.subTest(recipe=recipe):
                self.assertIsNone(trader._cooking_detail_snapshot(recipe, frame))

    def test_the_traditional_chinese_page_is_read_too(self):
        trader = self._trader()
        frame = cv2.imread(str(FIXTURES / "cooking_detail_tw_2k_chocolate_bread_max.jpg"))
        self.assertIsNotNone(trader._cooking_detail_snapshot("巧克力面包", frame))


class SushiOnLeosListOf19thTest(unittest.TestCase):
    """Leo's 繁中 2K list of 2026-11-19: the six extras already cooked (grey),
    the salmon nigiri still bright in row 4, column 6."""

    def test_sushi_card_is_found_and_bright_the_others_grey(self):
        task = SimpleNamespace(config={}, info_set=lambda *_a: None)
        vision = Vision(task)
        frame2k = cv2.imread(str(FIXTURES / "cooking_list_tw_2k_20261119.jpg"))
        self.assertIsNotNone(frame2k)
        frames = {
            "2K": frame2k,
            "1080p": cv2.resize(frame2k, (1920, 1080), interpolation=cv2.INTER_AREA),
            "4K": cv2.resize(frame2k, (3840, 2160), interpolation=cv2.INTER_CUBIC),
        }
        for size, frame in frames.items():
            for recipe, cell in CELLS.items():
                spec = COOKING_IDENTITY_SPECS[recipe]
                match = vision.match(frame, spec)
                with self.subTest(size=size, recipe=recipe):
                    self.assertTrue(vision.passes(match, spec), match.score)
                    self.assertEqual(cell, _cell(match.center, frame.shape))
                    bright = recipe == "三文鱼芥末寿司"
                    self.assertIs(
                        bright, CookingFlowMixin._cooking_card_enabled(frame, match)
                    )


@unittest.skipIf(ONNXPaddleOcr is None, "onnxocr not installed")
class SushiDetailPageTest(unittest.TestCase):
    """Leo's 繁中 鮭魚芥末壽司 page (2K, 2026-11-19), read the way the task
    reads it: OCR text goes through the 繁中 word table first."""

    @classmethod
    def setUpClass(cls):
        ExtraDishDetailPagesTest.setUpClass()
        plain = ExtraDishDetailPagesTest.ocr

        def ocr(**kwargs):
            boxes = plain(**kwargs)
            fix_boxes(boxes)
            return boxes

        cls.ocr = staticmethod(ocr)

    def _trader(self):
        return ExtraDishDetailPagesTest._trader(self)

    def test_page_is_read_as_the_sushi_and_can_be_cooked(self):
        trader = self._trader()
        frame = cv2.imread(str(FIXTURES / "cooking_detail_tw_2k_salmon_wasabi_sushi.jpg"))
        self.assertIsNotNone(frame)
        detail = trader._cooking_detail_snapshot("三文鱼芥末寿司", frame)
        self.assertIsNotNone(detail)
        self.assertTrue(detail.enabled)
        for other in ("凯洛养身汤", "土豆汤", "巧克力面包"):
            with self.subTest(other=other):
                self.assertIsNone(trader._cooking_detail_snapshot(other, frame))


class ExtraDishChoiceTest(unittest.TestCase):
    def _trader(self, config, now):
        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(config=config)
        trader.now_provider = lambda: now
        return trader

    def test_extras_are_cooked_after_everything_else(self):
        config = {
            "5星料理": list(OPTIONAL_COOKING_RECIPES),
            EXTRA_COOKING_KEY: list(EXTRA_COOKING_RECIPES),
        }
        recipes = self._trader(config, AFTER)._selected_cooking_recipes()
        self.assertEqual(
            (
                *DEFAULT_COOKING_RECIPES,
                *OPTIONAL_COOKING_RECIPES,
                FINAL_COOKING_RECIPE,
                *EXTRA_COOKING_RECIPES,
            ),
            recipes,
        )

    def test_not_cooked_before_the_19th(self):
        config = {EXTRA_COOKING_KEY: list(EXTRA_COOKING_RECIPES)}
        recipes = self._trader(config, BEFORE)._selected_cooking_recipes()
        self.assertEqual((*DEFAULT_COOKING_RECIPES, FINAL_COOKING_RECIPE), recipes)

    def test_they_start_with_the_sale_day_at_23_on_the_18th(self):
        config = {EXTRA_COOKING_KEY: ["土豆汤"]}
        evening = datetime(2026, 11, 18, 22, 59, tzinfo=UTC_PLUS_8)
        self.assertNotIn("土豆汤", self._trader(config, evening)._selected_cooking_recipes())
        night = datetime(2026, 11, 18, 23, 0, tzinfo=UTC_PLUS_8)
        self.assertEqual("土豆汤", self._trader(config, night)._selected_cooking_recipes()[-1])

    def test_unticked_extras_are_not_cooked(self):
        # Ticked 水果冰沙 first: cooked first (2026-12-01 click order).
        config = {EXTRA_COOKING_KEY: ["水果冰沙", "凯洛养身汤"]}
        recipes = self._trader(config, AFTER)._selected_cooking_recipes()
        self.assertEqual(("水果冰沙", "凯洛养身汤"), recipes[-2:])
        self.assertNotIn("巧克力面包", recipes)

    def test_all_unticked_cooks_none(self):
        recipes = self._trader({EXTRA_COOKING_KEY: []}, AFTER)._selected_cooking_recipes()
        self.assertEqual(FINAL_COOKING_RECIPE, recipes[-1])

    def test_all_are_ticked_by_default(self):
        from src.tasks.MapTradeTask import MapTradeTask

        task = MapTradeTask(SimpleNamespace(scene=None), SimpleNamespace())
        self.assertEqual(list(EXTRA_COOKING_RECIPES), task.default_config[EXTRA_COOKING_KEY])
        self.assertEqual(
            list(EXTRA_COOKING_RECIPES), task.config_type[EXTRA_COOKING_KEY]["options"]
        )


class SeventhDishTickedForSavedSettingsTest(unittest.TestCase):
    """三文鱼芥末寿司 (Leo's sheet of 2026-11-19) joins the six: settings saved
    with the six ticked must cook it too, without undoing a player's choice."""

    def _load(self, legacy):
        from src.tasks.MapTradeTask import EXTRA_COOKING_OPTIONS_KEY, _tick_new_extra_dishes

        config = {EXTRA_COOKING_KEY: list(EXTRA_COOKING_RECIPES)}  # ok-script fills defaults
        if EXTRA_COOKING_KEY in legacy:
            config[EXTRA_COOKING_KEY] = legacy[EXTRA_COOKING_KEY]
        _tick_new_extra_dishes(legacy, config)
        self.assertEqual(list(EXTRA_COOKING_RECIPES), config[EXTRA_COOKING_OPTIONS_KEY])
        return config[EXTRA_COOKING_KEY]

    def test_the_six_saved_become_seven(self):
        from src.tasks.map_trade.models import EXTRA_COOKING_FIRST_SIX

        ticked = self._load({EXTRA_COOKING_KEY: list(EXTRA_COOKING_FIRST_SIX)})
        self.assertEqual(list(EXTRA_COOKING_RECIPES), ticked)

    def test_a_dish_the_player_unticked_stays_off(self):
        ticked = self._load({EXTRA_COOKING_KEY: ["凯洛养身汤", "水果冰沙"]})
        self.assertEqual(["凯洛养身汤", "水果冰沙", "三文鱼芥末寿司"], ticked)

    def test_the_saved_click_order_is_kept_and_the_new_one_goes_last(self):
        ticked = self._load({EXTRA_COOKING_KEY: ["巧克力面包", "土豆汤"]})
        self.assertEqual(["巧克力面包", "土豆汤", "三文鱼芥末寿司"], ticked)
        from src.tasks.MapTradeTask import EXTRA_COOKING_OPTIONS_KEY

        legacy = {
            EXTRA_COOKING_KEY: ["三文鱼芥末寿司", "水果冰沙"],
            EXTRA_COOKING_OPTIONS_KEY: list(EXTRA_COOKING_RECIPES),
        }
        self.assertEqual(["三文鱼芥末寿司", "水果冰沙"], self._load(legacy))

    def test_all_six_unticked_still_gets_the_new_one(self):
        self.assertEqual(["三文鱼芥末寿司"], self._load({EXTRA_COOKING_KEY: []}))

    def test_unticking_the_new_one_later_sticks(self):
        from src.tasks.MapTradeTask import EXTRA_COOKING_OPTIONS_KEY

        legacy = {
            EXTRA_COOKING_KEY: ["土豆汤"],
            EXTRA_COOKING_OPTIONS_KEY: list(EXTRA_COOKING_RECIPES),
        }
        self.assertEqual(["土豆汤"], self._load(legacy))

    def test_a_fresh_install_keeps_the_default(self):
        self.assertEqual(list(EXTRA_COOKING_RECIPES), self._load({}))

    def test_it_is_cooked_last(self):
        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(config={EXTRA_COOKING_KEY: list(EXTRA_COOKING_RECIPES)})
        trader.now_provider = lambda: AFTER
        self.assertEqual("三文鱼芥末寿司", trader._selected_cooking_recipes()[-1])


class RepeatBatchTest(unittest.TestCase):
    """One batch makes 10000 at most: the same dish again while it stays bright."""

    def _trader(self, outcomes):
        logs = []
        trader = object.__new__(Trader)
        trader.task = SimpleNamespace(
            config={},
            log_info=lambda message, **_k: logs.append(("info", message)),
            log_warning=lambda message, **_k: logs.append(("warning", message)),
            info_set=lambda *_a: None,
        )
        trader._status = lambda *_a: None
        calls = []
        pending = iter(outcomes)

        def cook(recipe, *, again=False):
            calls.append((recipe, again))
            return next(pending)

        trader._cook_one_recipe = cook
        return trader, calls, logs

    def test_cooked_again_until_the_card_turns_grey(self):
        cooked, grey = CookingRecipeOutcome.COOKED, CookingRecipeOutcome.UNAVAILABLE
        trader, calls, logs = self._trader([cooked, cooked, grey])
        self.assertTrue(trader._cook_remaining_batches("香草牛排"))
        self.assertEqual([("香草牛排", True)] * 3, calls)
        self.assertIn(("info", "料理：香草牛排 材料还够，已做第3次。"), logs)

    def test_a_grey_card_right_away_cooks_nothing_more(self):
        trader, calls, logs = self._trader([CookingRecipeOutcome.UNAVAILABLE])
        self.assertTrue(trader._cook_remaining_batches("香草牛排"))
        self.assertEqual(1, len(calls))
        self.assertEqual([], [m for kind, m in logs if kind == "warning"])

    def test_a_card_no_longer_read_ends_it_without_failing(self):
        trader, calls, _logs = self._trader([CookingRecipeOutcome.ABSENT])
        self.assertTrue(trader._cook_remaining_batches("香草牛排"))

    def test_a_batch_that_fails_halfway_is_a_failure(self):
        trader, _calls, _logs = self._trader(
            [CookingRecipeOutcome.COOKED, CookingRecipeOutcome.FAILED]
        )
        self.assertFalse(trader._cook_remaining_batches("香草牛排"))

    def test_a_card_that_never_turns_grey_stops_at_the_limit(self):
        trader, calls, logs = self._trader([CookingRecipeOutcome.COOKED] * 200)
        self.assertTrue(trader._cook_remaining_batches("香草牛排"))
        self.assertEqual(COOKING_BATCH_LIMIT - 1, len(calls))
        self.assertTrue(any(kind == "warning" and "还是亮的" in m for kind, m in logs))

    def test_the_run_goes_on_to_the_next_dish_after_the_batches(self):
        cooked, grey = CookingRecipeOutcome.COOKED, CookingRecipeOutcome.UNAVAILABLE
        # 香草牛排: 3 batches then grey; 冰镇甜点: grey from the start.
        trader, calls, logs = self._trader([cooked, cooked, cooked, grey, grey])
        trader._selected_cooking_recipes = lambda: ("香草牛排", "冰镇甜点")
        trader._enter_cooking_list = lambda: setattr(trader, "_cooking_opened", True) or True
        trader._leave_cooking_to_q_sp6 = lambda: True
        trader._restore_skill_group = lambda **_k: None
        self.assertTrue(trader.run_cooking())
        self.assertEqual(
            [("香草牛排", False), ("香草牛排", True), ("香草牛排", True), ("香草牛排", True),
             ("冰镇甜点", False)],
            calls,
        )
        infos = [m for kind, m in logs if kind == "info"]
        self.assertIn("料理：本次已完成 香草牛排。", infos)
        self.assertTrue(any("这次跳过：冰镇甜点" in m for m in infos))

    def test_a_failed_later_batch_stops_the_run(self):
        cooked, failed = CookingRecipeOutcome.COOKED, CookingRecipeOutcome.FAILED
        trader, calls, logs = self._trader([cooked, failed])
        trader._selected_cooking_recipes = lambda: ("香草牛排", "冰镇甜点")
        trader._enter_cooking_list = lambda: setattr(trader, "_cooking_opened", True) or True
        trader._leave_cooking_to_q_sp6 = lambda: True
        trader._restore_skill_group = lambda **_k: None
        self.assertFalse(trader.run_cooking())
        self.assertEqual([("香草牛排", False), ("香草牛排", True)], calls)


if __name__ == "__main__":
    unittest.main()
