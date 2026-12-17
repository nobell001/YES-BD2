"""跑商 卖: 角色游戏卡13-17 (the old 活动 shops, ids E1-E7) seen in the list.

2K 一键日常 2026-12-16 22:41 (v0.5.52, 繁中): 维生素B浓缩液 was not sold,
「商店左边的卡带清单里找不到「角色游戏卡13 夏日骑士」，可能还没解锁」 on an
account with every cartridge.  The 12-03 game update turned the 活动 cartridges
into 角色游戏卡13-17 with a new blue shell; the OCR side learned the new labels
then, but the crops still showed the old grey 「活动游戏卡」 cartridges and
scored 0.71-0.77 on the real rows, under the 0.78 floor, so the rows were
dropped before the OCR was even asked.  The crops are cut again from the 2K
clone's sell page (diag/trade-e-cartridges-1216 @ba97277), selected state as
every other crop.

The frames keep only the cartridge list (x < 560, the rest black).  Their
rows sit 94 px apart, separators at y = 139 + 94 k; the OCR reads below are
the live label/name positions on those rows (real OCR is not run here).
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2

from src.tasks.map_trade.data import SHOP_CARTRIDGE_BRIGHTNESS, SHOP_PURCHASE_REFERENCES
from src.tasks.map_trade.trader import Trader
from src.tasks.map_trade.vision import Vision
from src.utils import game_language

FIXTURES = Path(__file__).parent / "fixtures" / "map_trade" / "trade_shop"
TW_SEL13 = FIXTURES / "shop_list_char13_17_tw_2k_clone_sel13.png"
CN_SEL17 = FIXTURES / "shop_list_char13_17_cn_2k_clone_sel17.png"

# Rows from the top of the frame (separator above each row = 139 + 94 k).
ROWS = (
    ("R3", 3, "美丽无望"),
    ("R4", 4, "大逃脱"),
    ("R5", 5, "鲁的迷宫"),
    ("R6", 6, "御剑传"),
    ("R7", 7, "合约之战"),
    ("E1", 13, "夏日骑士"),
    ("E2", 14, "恶梦之冬"),
    ("E3", 15, "海滨天使"),
    ("E5", 16, "记忆边缘"),
    ("E7", 17, "戏水女王"),
)


def _ocr_boxes():
    """What the tool's OCR hands over (already in 简中 tool words)."""
    boxes = []
    for index, (_shop_id, number, name) in enumerate(ROWS):
        separator = 139 + 94 * index
        boxes.append(
            SimpleNamespace(
                name=f"角色游戏卡带{number}", confidence=0.98,
                x=318, y=separator + 19, width=150, height=23,
            )
        )
        boxes.append(
            SimpleNamespace(
                name=name, confidence=0.99, x=318, y=separator + 45, width=90, height=24
            )
        )
    return boxes


def _task():
    return SimpleNamespace(
        config={"跑商识图阈值": 0.72},
        vision_threshold_key="跑商识图阈值",
        info_set=lambda *args, **kwargs: None,
        log_warning=lambda *args, **kwargs: None,
        log_info=lambda *args, **kwargs: None,
    )


class EventCartridgeCropsTest(unittest.TestCase):
    def setUp(self):
        game_language.reset()
        self.addCleanup(game_language.reset)
        task = _task()
        self.vision = Vision(task)
        self.vision.ocr_boxes = lambda _frame, _name, **_kwargs: _ocr_boxes()
        self.trader = object.__new__(Trader)
        self.trader.task = task
        self.trader.vision = self.vision

    def _frame(self, path, traditional):
        if traditional:
            game_language.note_text("街機遊戲 抽抽樂", now=1.0)
        frame = cv2.imread(str(path))
        self.assertIsNotNone(frame, path)
        return frame

    def _confirmed(self, frame):
        return self.trader._confirmed_shop_cartridge_detections(frame)

    def _selected(self, frame, detection):
        spec = self.trader._cartridge_spec(detection.best.shop_id, detection.best.template)
        ratio = self.vision.template_brightness_ratio(
            frame,
            spec,
            detection.best.result,
            minimum_template_gray=SHOP_CARTRIDGE_BRIGHTNESS.foreground_min_gray,
        )
        return SHOP_CARTRIDGE_BRIGHTNESS.is_selected(ratio)

    def _check_list(self, path, traditional, selected_id):
        frame = self._frame(path, traditional)
        confirmed = self._confirmed(frame)
        for index, (shop_id, _number, _name) in enumerate(ROWS):
            with self.subTest(shop_id=shop_id):
                self.assertIn(shop_id, confirmed)
                detection = confirmed[shop_id]
                # On its own row, with a clear lead over every other crop.
                self.assertAlmostEqual(
                    139 + 94 * index + 47, detection.best.result.center[1], delta=12
                )
                self.assertGreaterEqual(detection.margin, 0.15)
        for shop_id in ("E1", "E2", "E3", "E5", "E7"):
            with self.subTest(selected=shop_id):
                self.assertEqual(
                    shop_id == selected_id, self._selected(frame, confirmed[shop_id])
                )

    def test_traditional_rows_13_to_17_are_seen_and_13_is_the_selected_one(self):
        self._check_list(TW_SEL13, traditional=True, selected_id="E1")

    def test_simplified_rows_13_to_17_are_seen_and_17_is_the_selected_one(self):
        self._check_list(CN_SEL17, traditional=False, selected_id="E7")

    def test_misread_nightmare_winter_still_names_cartridge_14(self):
        # 2K live 12-17 (PR #847 select test): OCR read 夢魘冬季 as 夢曆冬季
        # (also 夢醫/夢壓 on the capture run): name 0.50 < 0.70, E2 refused.
        from src.utils import game_text

        game_language.note_text("街機遊戲 抽抽樂", now=1.0)
        for misread in ("夢魘冬季", "夢曆冬季", "夢醫冬季", "夢壓冬季"):
            with self.subTest(misread=misread):
                boxes = [
                    SimpleNamespace(name="角色遊戲卡帶 14", confidence=0.98, x=318, y=722, width=150, height=23),
                    SimpleNamespace(name=misread, confidence=0.99, x=318, y=748, width=90, height=24),
                ]
                game_text.fix_boxes(boxes)
                self.vision.ocr_boxes = lambda _frame, _name, _b=boxes, **_kwargs: _b
                rows = self.trader._shop_cartridge_ocr_rows(cv2.imread(str(TW_SEL13)))
                self.assertEqual(["E2"], [row.shop_id for row in rows])
                self.assertEqual(1.0, rows[0].name_similarity)

    def test_the_new_crops_are_the_blue_character_shell(self):
        # Same framing for both clients, wide enough for the two-digit number.
        templates = Path(__file__).resolve().parents[1] / "recognition-assets" / "template-assets"
        for shop_id in ("E1", "E2", "E3", "E5", "E7"):
            for name in SHOP_PURCHASE_REFERENCES[shop_id].match_templates:
                with self.subTest(template=name):
                    crop = cv2.imread(str(templates / name))
                    self.assertEqual((76, 245), crop.shape[:2])


if __name__ == "__main__":
    unittest.main()
