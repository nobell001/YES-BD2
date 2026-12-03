"""快速狩猎 through 每日结算 (game update 2026-12-03, Leo 「先點三條線 看數字
然後選好下面一鍵進行」, 「難度要讓用戶選 預設都極難」).

Frames: Leo's 解放版 简中 4K client, 12-03 (kept at 1280x720 here, so every
pixel check also runs through the resize).  OCR reads: the same frames read
by the app's onnx OCR in the cloud, and the same words as the 繁中 client
shows them, through the word table.
"""

import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from src.tasks import settle_quick_hunt as sqh
from src.tasks.quick_hunt import (
    QUICK_HUNT_CHILD_CONFIG_KEYS,
    QUICK_HUNT_DIFFICULTY_KEYS,
    QuickHuntConfigMixin,
)
from src.utils import game_text

FIXTURES = Path(__file__).parent / "fixtures" / "daily_settle"


def frame(name):
    image = cv2.imread(str(FIXTURES / f"{name}.png"))
    assert image is not None, name
    return image


def read(rows, traditional=False):
    return [
        SimpleNamespace(name=game_text.to_tool_text(text, traditional), x=x, y=y, width=w, height=h)
        for text, x, y, w, h in rows
    ]


# 每日结算 at the top, before 一键进行 (settle_1203_cn_before), list ROI.
BEFORE_CN = [
    ("风狩猎场", 257, 116, 148, 34),
    ("0次", 1330, 118, 40, 26),
    ("9.守山人休息处，中游", 255, 160, 197, 28),
    ("MAX", 1588, 167, 47, 22),
    ("狩猎", 1745, 159, 35, 24),
    ("哥布林遗迹", 293, 238, 159, 28),
    ("0次", 1330, 238, 38, 26),
    ("++100%", 1722, 222, 83, 23),
    ("哥布林遗迹，极难", 257, 284, 153, 22),
    ("狩猎", 1740, 279, 47, 24),
    ("史莱姆王国", 292, 357, 158, 28),
    ("+100%", 1723, 342, 82, 23),
    ("史莱姆王国极难", 257, 404, 156, 23),
    ("圣石洞穴", 253, 476, 177, 35),
    ("+100%", 1718, 456, 88, 31),
    ("火之洞穴极难", 255, 521, 140, 28),
    ("Lv.30 餐馆营业额现状", 258, 599, 312, 28),
    ("结算", 1738, 635, 49, 31),
    ("Lv.3 渔笼收获情况", 253, 713, 280, 42),
    ("任务奖励", 295, 837, 135, 32),
]
# The same rows as the 繁中 client words them.
BEFORE_TW = [
    ("狩獵場", 257, 116, 148, 34),
    ("9.守山人休息處・中游", 255, 160, 197, 28),
    ("哥布林遺跡", 293, 238, 159, 28),
    ("史萊姆王國", 292, 357, 158, 28),
    ("聖石洞穴", 253, 476, 177, 35),
    ("火之洞穴・極難", 255, 521, 140, 28),
    ("Lv.30 餐廳營業額現狀", 258, 599, 312, 28),
]
# Leo's new account, 繁中 原版 12-03 (2000x1125 frame scaled to 1920x1080):
# the locked rows sit under 任务奖励, each with its 「…後可解鎖」 line.
NEW_ACCOUNT_TW = [
    ("狩獵場", 298, 121, 72, 30),
    ("1.野豬洞穴·普通", 262, 162, 158, 25),
    ("0次", 1334, 120, 33, 26),
    ("免費抽抽樂－服裝", 300, 239, 192, 30),
    ("免費抽抽樂－裝備", 300, 359, 192, 30),
    ("遊戲內容獎勵", 300, 479, 144, 30),
    ("任務獎勵", 300, 599, 96, 30),
    ("哥布林遺跡", 300, 719, 120, 30),
    ("完成冒險航線遊戲卡帶所有主線任務後可解鎖。", 260, 763, 410, 25),
    ("史萊姆王國", 300, 839, 120, 30),
    ("完成冒險航線遊戲卡帶所有主線任務後可解鎖。", 260, 883, 410, 25),
    ("聖石洞穴", 300, 957, 96, 22),
]
STAGES_CN = [
    ("6.封印指定室", 638, 411, 121, 21),
    ("7.蜥蜴人祭坛", 630, 508, 129, 24),
    ("8.角斗士竞技场", 638, 611, 141, 21),
    ("消灭该难度的首领后即可进行", 965, 609, 262, 24),
    ("9.守山人休息处", 633, 709, 146, 24),
]


class PageReadTest(unittest.TestCase):
    def test_four_hunt_rows_by_title_cn_and_tw(self):
        for rows, traditional in ((BEFORE_CN, False), (BEFORE_TW, True)):
            titles = sqh.hunt_row_titles(read(rows, traditional))
            self.assertEqual(list(titles), [row.label for row in sqh.HUNT_ROWS])
            self.assertEqual(titles["哥布林遗迹"], 238)  # title, not the 「…·极难」 line
            self.assertEqual(titles["圣石洞穴"], 476)

    def test_menu_and_max_points_land_on_the_live_buttons(self):
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        # ☰ at y 177 / 297 / 417 / 537, MAX at 178 / 298 / 418 / 538 (live 4K).
        for label, menu_y in (("狩猎场", 177), ("哥布林遗迹", 297), ("史莱姆王国", 417), ("圣石洞穴", 537)):
            self.assertLessEqual(abs(titles[label] + sqh.MENU_BELOW_TITLE - menu_y), 3, label)
            self.assertLessEqual(abs(titles[label] + sqh.MAX_BELOW_TITLE - menu_y - 1), 3, label)

    def test_double_pills(self):
        image = frame("settle_1203_cn_before")
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        doubled = {label: sqh.badge_doubled(image, y) for label, y in titles.items()}
        self.assertEqual(
            doubled, {"狩猎场": False, "哥布林遗迹": True, "史莱姆王国": True, "圣石洞穴": True}
        )
        self.assertEqual(sqh.double_case(doubled), "都")
        self.assertEqual(sqh.double_case({"哥布林遗迹": True}), "金币")
        self.assertEqual(sqh.double_case({"史莱姆王国": True}), "史莱姆")
        self.assertIsNone(sqh.double_case({"圣石洞穴": True}))

    def test_one_click_lit_before_grey_after(self):
        self.assertTrue(sqh.one_click_lit(frame("settle_1203_cn_before")))
        self.assertFalse(sqh.one_click_lit(frame("settle_1203_cn_after")))
        self.assertFalse(sqh.one_click_lit(frame("settle_1203_cn_menu_hunt")))  # dimmed under ☰

    def test_counts(self):
        self.assertEqual(sqh.count_value("0次"), 0)
        self.assertEqual(sqh.count_value("30次"), 30)
        self.assertEqual(sqh.count_value("O次"), 0)
        self.assertEqual(sqh.count_value("1,200次"), 1200)
        self.assertIsNone(sqh.count_value("MAX"))


class MenuIconAnchorTest(unittest.TestCase):
    """v0.5.0 player 12-03 (1280x720 window, 桌面分身): 「按了哥布林遗迹的☰，
    没看到设置窗口」 twice.  The press went to y 288, title box top 229 + 59;
    the ☰ lines are 289-305 there (1 px under the press), the title box read
    11 px high (the row's 「+100%」 badge above it).  The ☰ itself is the
    anchor now."""

    def test_icon_centre_of_every_row(self):
        before = frame("settle_1203_cn_before")
        for title_y, icon in ((116, 177), (238, 297), (357, 417), (476, 537)):
            self.assertAlmostEqual(icon, sqh.menu_icon_y(before, title_y), delta=2)

    def test_a_title_read_high_is_moved_onto_its_icon(self):
        before = frame("settle_1203_cn_before")
        titles = {"狩猎场": 116, "哥布林遗迹": 229, "史莱姆王国": 357, "圣石洞穴": 476}
        anchored = sqh.anchored_titles(before, titles)
        self.assertAlmostEqual(238, anchored["哥布林遗迹"], delta=2)
        menu_y = anchored["哥布林遗迹"] + sqh.MENU_BELOW_TITLE
        self.assertTrue(289 <= menu_y <= 305, menu_y)  # on the lines, not above them
        # Same at the window size the player had, and at 4K-ish sizes.
        for size in ((1280, 720), (2560, 1440)):
            scaled = cv2.resize(before, size, interpolation=cv2.INTER_LINEAR)
            self.assertAlmostEqual(238, sqh.anchored_titles(scaled, titles)["哥布林遗迹"], delta=2)

    def test_no_icon_keeps_the_title(self):
        # Under the REWARD overlay the icons are dimmed: nothing to anchor on.
        after = frame("settle_1203_cn_after")
        titles = {"哥布林遗迹": 229}
        self.assertEqual(titles, sqh.anchored_titles(after, titles))
        self.assertIsNone(sqh.menu_icon_y(np.zeros((720, 1280, 3), np.uint8), 238))


class SettingsWindowTest(unittest.TestCase):
    def test_lit_difficulty_tab(self):
        self.assertEqual(sqh.lit_tab(frame("settle_1203_cn_menu_hunt")), 0)  # 中游
        self.assertEqual(sqh.lit_tab(frame("settle_1203_cn_menu_crystal_end")), 2)  # 极难
        self.assertIsNone(sqh.lit_tab(frame("settle_1203_cn_before")))

    def test_chosen_stage_and_locked_stage(self):
        image = frame("settle_1203_cn_menu_hunt")
        stages = sqh.stage_rows(read(STAGES_CN))
        self.assertEqual([locked for _y, locked in stages], [False, False, True, False])
        self.assertEqual([sqh.radio_chosen(image, y) for y, _ in stages], [False, False, False, True])

    def test_no_cave_chosen_after_scrolling(self):
        image = frame("settle_1203_cn_menu_crystal_end")
        self.assertFalse(any(sqh.radio_chosen(image, y) for y in (421, 521, 621, 721)))

    def test_difficulty_setting_values(self):
        self.assertEqual(sqh.difficulty_index("中游"), 0)
        self.assertEqual(sqh.difficulty_index("困难"), 1)
        self.assertEqual(sqh.difficulty_index("极难"), 2)
        self.assertEqual(sqh.difficulty_index(""), 2)  # unknown → default 极难
        self.assertEqual(sqh.difficulty_index("困難"), 2)


class DifficultyConfigTest(unittest.TestCase):
    def test_four_rows_default_hardest(self):
        defaults = QuickHuntConfigMixin.quick_hunt_default_config
        for key in QUICK_HUNT_DIFFICULTY_KEYS:
            self.assertEqual(defaults[key], "极难")
            self.assertIn(key, QUICK_HUNT_CHILD_CONFIG_KEYS)
            self.assertIn(key, QuickHuntConfigMixin.quick_hunt_config_description)
        self.assertEqual(sqh.DIFFICULTY_KEYS, QUICK_HUNT_DIFFICULTY_KEYS)
        types = QuickHuntConfigMixin()._quick_hunt_type_config()
        for key in QUICK_HUNT_DIFFICULTY_KEYS:
            self.assertEqual(types[key]["options"], ["中游", "困难", "极难"])
            self.assertEqual(types[key]["type"], "drop_down")  # ok-script builds it too
            self.assertIn(key, types["执行快速狩猎"]["sub_configs"][True])


class FakeFlow(sqh.SettleQuickHuntMixin):
    """The page flow with the screen parts replaced by a script."""

    def __init__(self, config, doubled, counts, titles=None):
        self.config = config
        self._doubled = doubled
        self._counts = counts
        self._titles = titles if titles is not None else sqh.hunt_row_titles(read(BEFORE_CN))
        self.calls = []
        self.status = {}

    def _status_set(self, key, value):
        self.status[key] = value

    def log_info(self, *_args, **_kwargs):
        pass

    def _note_why(self, why):
        self.calls.append(("why", why))

    def _save_flow_diagnostic(self, name):
        self.calls.append(("diag", name))

    def capture_frame(self):
        return None

    def _settle_hunt_titles(self):
        return dict(self._titles)

    def _settle_doubled(self, _frame, titles):
        return {label: self._doubled.get(label, False) for label in titles}

    def _settle_hunt_setup(self, row, _title_y):
        self.calls.append(("setup", row.label, self.config.get(row.difficulty_key, "极难")))
        return True

    def _settle_hunt_max(self, row, _title_y):
        self.calls.append(("max", row.label))
        return self._counts.get(row.label, 0)

    def _settle_one_click(self, rows):
        self.calls.append(("one_click", tuple(rows)))
        return True


class PageFlowTest(unittest.TestCase):
    def test_both_doubled_default_rice_to_gold_and_torches_to_crystal(self):
        flow = FakeFlow({}, {"哥布林遗迹": True, "史莱姆王国": True}, {"哥布林遗迹": 18, "圣石洞穴": 6})
        self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertEqual(
            flow.calls,
            [
                ("setup", "哥布林遗迹", "极难"),
                ("setup", "圣石洞穴", "极难"),
                ("max", "哥布林遗迹"),
                ("max", "圣石洞穴"),
                ("one_click", ("哥布林遗迹", "圣石洞穴")),
            ],
        )

    def test_player_target_and_difficulty(self):
        config = {"史莱姆双倍时": "狩猎场", "狩猎场难度": "困难", "圣石洞穴难度": "中游"}
        flow = FakeFlow(config, {"史莱姆王国": True}, {"狩猎场": 6, "圣石洞穴": 6})
        self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertEqual(flow.calls[0], ("setup", "狩猎场", "困难"))
        self.assertEqual(flow.calls[1], ("setup", "圣石洞穴", "中游"))
        self.assertEqual(flow.calls[-1], ("one_click", ("狩猎场", "圣石洞穴")))

    def test_nothing_to_hunt_still_one_click(self):
        # Leo 12-03 「你一開始就要按一鍵進行」: it also settles 收菜, 任务奖励
        # and 游戏内容奖励, so it is pressed with no hunt too.
        flow = FakeFlow({}, {"哥布林遗迹": True}, {})
        self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertEqual(("one_click", ()), flow.calls[-1])

    def test_no_pill_read_spends_torches_only_and_reports(self):
        flow = FakeFlow({}, {}, {"圣石洞穴": 6})
        self.assertFalse(flow._settle_quick_hunt_on_page())
        self.assertEqual([c for c in flow.calls if c[0] == "setup"], [("setup", "圣石洞穴", "极难")])
        self.assertIn(("one_click", ("圣石洞穴",)), flow.calls)

    def test_no_hunt_row_still_one_click(self):
        # 一键进行 also does the free 抽抽乐 (Leo 12-03): pressed even when no
        # hunt could be set up, the step still reports the miss.
        flow = FakeFlow({}, {}, {}, titles={})
        self.assertFalse(flow._settle_quick_hunt_on_page())
        self.assertEqual(("one_click", ()), flow.calls[-1])
        self.assertFalse([c for c in flow.calls if c[0] in {"setup", "max"}])

    def test_new_account_locked_rows_rice_to_hunting_ground(self):
        # Leo's new account 12-03: 哥布林遗迹 / 史莱姆王国 locked and moved under
        # 任务奖励, 圣石洞穴 cut by the 一键进行 bar.
        boxes = read(NEW_ACCOUNT_TW, traditional=True)
        titles = sqh.hunt_row_titles(boxes)
        self.assertEqual({"哥布林遗迹", "史莱姆王国"}, sqh.hunt_rows_locked(boxes, titles))
        self.assertEqual(["狩猎场"], sqh.usable_hunt_rows(titles, sqh.hunt_rows_locked(boxes, titles)))
        flow = FakeFlow({}, {}, {"狩猎场": 18}, titles=titles)
        flow._hunt_boxes = boxes
        self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertEqual(
            [("setup", "狩猎场", "极难"), ("max", "狩猎场"), ("one_click", ("狩猎场",))],
            [c for c in flow.calls if c[0] != "why"],
        )

    def test_locked_rows_on_the_simplified_client_too(self):
        # The same page on 简中 (独立客户端): 「…后可解锁。」 under the title.
        from src.ui.traditional import to_simplified

        rows = [(to_simplified(text), *box) for text, *box in NEW_ACCOUNT_TW]
        self.assertTrue(any("后可解锁" in text for text, *_box in rows))
        boxes = read(rows, traditional=False)
        titles = sqh.hunt_row_titles(boxes)
        self.assertEqual({"哥布林遗迹", "史莱姆王国"}, sqh.hunt_rows_locked(boxes, titles))
        self.assertEqual(["狩猎场"], sqh.usable_hunt_rows(titles, sqh.hunt_rows_locked(boxes, titles)))

    def test_locked_target_row_falls_back_to_hunting_ground(self):
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        flow = FakeFlow({}, {"史莱姆王国": True}, {"狩猎场": 6, "圣石洞穴": 3}, titles=titles)
        flow._settle_hunt_locked = lambda _titles: {"哥布林遗迹"}
        flow.config = {"史莱姆双倍时": "金币"}  # 金币 = 哥布林遗迹, locked
        self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertIn(("setup", "狩猎场", "极难"), flow.calls)
        self.assertEqual(("one_click", ("狩猎场", "圣石洞穴")), flow.calls[-1])


class OldRouteNotWalkedTest(unittest.TestCase):
    def test_quick_hunt_task_runs_the_settle_page(self):
        from src.tasks.QuickHuntTask import QuickHuntTask

        self.assertIs(QuickHuntTask.run_quick_hunt, sqh.SettleQuickHuntMixin.run_quick_hunt)


if __name__ == "__main__":
    unittest.main()
