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
from unittest import mock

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


def slime_up_frame():
    """settle_1203_cn_before with the ↑ ribbon moved from 哥布林遗迹 to 史莱姆王国."""
    page = sqh.reference_frame(frame("settle_1203_cn_before")).copy()
    goblin = page[210:250, 236:268].copy()
    page[329:369, 236:268] = goblin  # 史莱姆王国 title 119 px lower
    page[210:250, 236:268] = page[90:130, 236:268]  # 狩猎场's plain corner
    return page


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

    def test_double_is_the_up_ribbon_not_the_difficulty_pill(self):
        # Player via Leo 12-09: 「史莱姆up好像也是打金币」.  12-03 was a 金币UP
        # day: only 哥布林遗迹 has the ↑ ribbon, but 哥布林/史莱姆/圣石 (all
        # 极难) have the 「+100%」 难度 pill, which was read as 「都双倍」.
        image = frame("settle_1203_cn_before")
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        doubled = sqh.rows_doubled(image, titles)
        self.assertEqual(
            doubled, {"狩猎场": False, "哥布林遗迹": True, "史莱姆王国": False, "圣石洞穴": False}
        )
        self.assertEqual(sqh.double_case(doubled), "金币")
        self.assertEqual(sqh.double_case({"哥布林遗迹": True, "史莱姆王国": True}), "都")
        self.assertEqual(sqh.double_case({"史莱姆王国": True}), "史莱姆")
        self.assertIsNone(sqh.double_case({"圣石洞穴": True}))

    def test_slime_up_day_reads_slime_only(self):
        # The same page with the ribbon on 史莱姆王国 instead (a 史莱姆UP day;
        # made from the 12-03 frame: the ribbon moved down one row).
        image = slime_up_frame()
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        doubled = sqh.rows_doubled(image, titles)
        self.assertEqual(
            doubled, {"狩猎场": False, "哥布林遗迹": False, "史莱姆王国": True, "圣石洞穴": False}
        )
        self.assertEqual(sqh.double_case(doubled), "史莱姆")

    def test_up_ribbon_through_brightness_and_row_shift(self):
        page = sqh.reference_frame(frame("settle_1203_cn_before")).astype(float)
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        variants = {
            "dark 80%": page * 0.8,
            "bright 120%": page * 1.2,
            "gamma 1.5": 255 * (page / 255) ** 1.5,
            "gamma 0.7": 255 * (page / 255) ** 0.7,
            "-20": page - 20,
            "+20": page + 20,
            "HDR grey": page * 0.6 + 0.4 * page.mean(axis=2, keepdims=True),
        }
        for name, picture in variants.items():
            picture = np.clip(picture, 0, 255).astype(np.uint8)
            self.assertEqual(sqh.double_case(sqh.rows_doubled(picture, titles)), "金币", name)
        image = frame("settle_1203_cn_before")
        for moved in (-11, -6, 6, 11):  # the OCR title box drifting
            shifted = {label: y + moved for label, y in titles.items()}
            self.assertEqual(sqh.double_case(sqh.rows_doubled(image, shifted)), "金币", moved)

    def test_no_ribbon_on_rows_hunted_or_under_a_window(self):
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        for name in (
            "settle_1203_cn_after",
            "settle_1203_cn_menu_hunt",
            "settle_1203_cn_menu_crystal_end",
            "settle_1203_cn_menu_goblin_player",
            "settle_1205_cn_menu_crystal_scrolled_player",
        ):
            self.assertFalse(any(sqh.rows_doubled(frame(name), titles).values()), name)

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

    def _settle_doubled(self, _frame, titles, _boxes=()):
        return {label: self._doubled.get(label, False) for label in titles}

    def sleep(self, _seconds):
        pass

    def _reference_boxes(self, frame, roi, name):
        return []

    def _settle_any_window(self):
        return False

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

    def test_locked_target_row_is_skipped_and_told(self):
        # Leo 12-30 「不要直接挑戰低難度的」「就跳過提醒」: 狩猎场 does not
        # take the rice in its place.
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        flow = FakeFlow({}, {"史莱姆王国": True}, {"狩猎场": 6, "圣石洞穴": 3}, titles=titles)
        flow._settle_hunt_locked = lambda _titles: {"哥布林遗迹"}
        flow.config = {"史莱姆双倍时": "金币"}  # 金币 = 哥布林遗迹, locked
        with mock.patch.object(sqh.run_report, "add_skip_note") as told:
            self.assertTrue(flow._settle_quick_hunt_on_page())
        self.assertNotIn(("setup", "狩猎场", "极难"), flow.calls)
        self.assertEqual(("one_click", ("圣石洞穴",)), flow.calls[-1])
        told.assert_called_once_with(
            "【需要你处理】哥布林遗迹没解锁，米饭未消耗。"
            "请在游戏里解锁，或至设置页把「史莱姆双倍时」改成能打的"
        )


# 每日结算 after its hunts ran (settle_1203_cn_after: Leo's 4K 12-03 after
# 一键进行), list ROI as the app's onnx OCR reads it at 1080p.  Every hunt
# row is greyed with a 「完成」 button, no 「+100%」 pill, a dim ☰.
AFTER_CN = [
    ("狩猎场", 253, 109, 152, 43),
    ("0次", 1328, 118, 42, 26),
    ("9.守山人休息处·中游", 255, 160, 197, 28),
    ("MAX", 1588, 165, 47, 24),
    ("完成", 1738, 157, 49, 29),
    ("哥布林遗迹", 286, 233, 164, 36),
    ("哥布林遗迹·极难", 257, 280, 156, 28),
    ("MAX", 1588, 285, 47, 25),
    ("完成", 1738, 276, 50, 30),
    ("史莱姆王国", 255, 353, 195, 37),
    ("史莱姆王国·极难", 257, 401, 155, 28),
    ("完成", 1738, 396, 50, 31),
    ("圣石洞穴 ", 255, 476, 175, 37),
    ("火之洞穴·极难", 255, 521, 138, 28),
    ("完成", 1738, 515, 50, 32),
    ("LV.30餐馆营业额现状", 258, 599, 312, 28),
    ("结算", 1743, 640, 42, 23),
    ("Lv.3渔笼收获情况", 253, 713, 280, 42),
    ("回收", 1743, 759, 42, 24),
    ("任务奖励", 293, 837, 137, 32),
]


class ClearedTodayTest(unittest.TestCase):
    """Player v0.5.6 12-04 (1080p 桌面分身): 每日结算 cleared by hand, then
    一键日常 stopped with 「没认出哥布林遗迹/史莱姆王国的 +100%」 and 「按了☰，
    没看到「圣石洞穴 设置」」: a hunted row has no pill and its ☰ opens nothing."""

    def test_done_rows_by_word_and_by_grey(self):
        after = frame("settle_1203_cn_after")
        boxes = read(AFTER_CN)
        titles = sqh.hunt_row_titles(boxes)
        self.assertEqual(4, len(titles))
        everything = {row.label for row in sqh.HUNT_ROWS}
        self.assertEqual(everything, sqh.hunt_rows_done(after, boxes, titles))  # both ways
        self.assertEqual(everything, sqh.hunt_rows_done(None, boxes, titles))  # 「完成」 alone
        self.assertEqual(everything, sqh.hunt_rows_done(after, [], titles))  # grey alone
        # 繁中 words too.
        self.assertEqual(everything, sqh.hunt_rows_done(None, read(AFTER_CN, True), titles))

    def test_rows_still_to_hunt_are_not_done(self):
        before = frame("settle_1203_cn_before")
        boxes = read(BEFORE_CN)
        self.assertEqual(set(), sqh.hunt_rows_done(before, boxes, sqh.hunt_row_titles(boxes)))
        for size in ((1920, 1080), (2560, 1440)):
            scaled = cv2.resize(before, size, interpolation=cv2.INTER_LINEAR)
            self.assertEqual(set(), sqh.hunt_rows_done(scaled, [], sqh.hunt_row_titles(boxes)))

    def test_cleared_page_is_not_a_failure(self):
        flow = ClearedFlow(frame("settle_1203_cn_after"), AFTER_CN)
        self.assertTrue(flow._settle_quick_hunt_on_page(), flow.calls)
        self.assertEqual([("one_click", ())], [c for c in flow.calls if c[0] != "log"])

    def test_doubled_rows_hunted_by_hand_crystal_left(self):
        # 哥布林遗迹 / 史莱姆王国 done by hand, 圣石洞穴 still open: only the
        # torches are set up, the rice is not looked for again.
        rows = [r for r in AFTER_CN if r[0] != "完成" or r[2] < 500]
        flow = ClearedFlow(None, rows)
        flow._settle_hunt_done = lambda titles: {"狩猎场", "哥布林遗迹", "史莱姆王国"} & set(titles)
        flow._counts = {"圣石洞穴": 6}
        self.assertTrue(flow._settle_quick_hunt_on_page(), flow.calls)
        self.assertEqual(
            [("setup", "圣石洞穴"), ("max", "圣石洞穴"), ("one_click", ("圣石洞穴",))],
            [c for c in flow.calls if c[0] != "log"],
        )


class ClearedFlow(sqh.SettleQuickHuntMixin):
    """The real page reads (done rows, ribbons) on one frame; presses scripted."""

    def __init__(self, page, rows):
        self.config = {}
        self._page = page
        self._hunt_boxes = read(rows)
        self._counts = {}
        self.calls = []

    def capture_frame(self):
        return self._page

    def _settle_hunt_titles(self):
        return sqh.hunt_row_titles(self._hunt_boxes)

    def _reference_boxes(self, frame, roi, name):
        return list(self._hunt_boxes)

    def sleep(self, _seconds):
        pass

    def _status_set(self, *_args):
        pass

    def log_info(self, text, *_args, **_kwargs):
        self.calls.append(("log", text))

    def _note_why(self, why):
        self.calls.append(("why", why))

    def _save_flow_diagnostic(self, name):
        self.calls.append(("diag", name))

    def _settle_hunt_setup(self, row, _title_y):
        self.calls.append(("setup", row.label))
        return True

    def _settle_hunt_max(self, row, _title_y):
        self.calls.append(("max", row.label))
        return self._counts.get(row.label, 0)

    def _settle_one_click(self, rows):
        self.calls.append(("one_click", tuple(rows)))
        return True


class RibbonLookTest(unittest.TestCase):
    def test_ribbon_looked_at_again_while_none_is_seen(self):
        flow = ClearedFlow(None, BEFORE_CN)
        pictures = [frame("settle_1203_cn_menu_hunt"), frame("settle_1203_cn_before")]
        flow.capture_frame = lambda: pictures.pop(0)
        titles = sqh.hunt_row_titles(read(BEFORE_CN))
        doubled = flow._settle_doubled_now({k: titles[k] for k in ("哥布林遗迹", "史莱姆王国")})
        self.assertEqual({"哥布林遗迹": True, "史莱姆王国": False}, doubled)
        self.assertEqual([], pictures)

    def test_slime_up_page_sends_rice_to_the_players_slime_choice(self):
        # The player's settings: 金币UP → 金币, 史莱姆UP → 狩猎场 (都双倍时 left 金币).
        for traditional in (False, True):
            flow = ClearedFlow(slime_up_frame(), BEFORE_CN)
            if traditional:
                flow._hunt_boxes = read(BEFORE_TW, True)
            flow.config = {"金币双倍时": "金币", "史莱姆双倍时": "狩猎场", "都双倍时": "金币"}
            flow._counts = {"狩猎场": 18, "圣石洞穴": 6}
            self.assertTrue(flow._settle_quick_hunt_on_page(), traditional)
            self.assertIn(("setup", "狩猎场"), flow.calls, traditional)
            self.assertNotIn(("setup", "哥布林遗迹"), flow.calls, traditional)
            self.assertIn(("one_click", ("狩猎场", "圣石洞穴")), flow.calls, traditional)

    def test_gold_up_page_sends_rice_to_gold(self):
        for traditional in (False, True):
            flow = ClearedFlow(frame("settle_1203_cn_before"), BEFORE_CN)
            if traditional:
                flow._hunt_boxes = read(BEFORE_TW, True)
            flow.config = {"金币双倍时": "金币", "史莱姆双倍时": "狩猎场", "都双倍时": "狩猎场"}
            flow._counts = {"哥布林遗迹": 18, "圣石洞穴": 6}
            self.assertTrue(flow._settle_quick_hunt_on_page(), traditional)
            self.assertIn(("one_click", ("哥布林遗迹", "圣石洞穴")), flow.calls, traditional)


class OldRouteNotWalkedTest(unittest.TestCase):
    def test_quick_hunt_task_runs_the_settle_page(self):
        from src.tasks.QuickHuntTask import QuickHuntTask

        self.assertIs(QuickHuntTask.run_quick_hunt, sqh.SettleQuickHuntMixin.run_quick_hunt)


if __name__ == "__main__":
    unittest.main()


# A player's 1080p 简中 summary, v0.5.0 12-03 (桌面分身): 一键日常 stopped at
# 「按了哥布林遗迹的☰，没看到设置窗口」 with the 哥布林遗迹 window open in its
# last frame.  That window holds only 难度, so it is short (edges y 409-670)
# where the 狩猎场 / 圣石洞穴 ones are tall (204-875); the title was looked
# for at y 238-302 only.  OCR: the app's onnx OCR in the cloud on that frame.
GOBLIN_WINDOW_CN = [
    ("MIN", 1070, 288, 34, 16),
    ("-10", 1244, 286, 36, 24),
    ("哥布林遗迹 设置", 854, 454, 208, 34),
    ("难度", 600, 518, 52, 28),
    ("++100%", 680, 522, 86, 24),
    ("中游", 848, 516, 52, 32),
    ("困难", 1028, 516, 52, 32),
    ("极难", 1210, 516, 50, 32),
    ("取消", 818, 596, 58, 40),
    ("确认", 1044, 598, 54, 32),
]
HUNT_WINDOW_CN = [
    ("狩猎场设置", 882, 252, 154, 32),
    ("中游", 848, 314, 50, 28),
    ("困难", 1034, 316, 42, 22),
    ("极难", 1210, 312, 48, 30),
    ("6.封印指定室", 640, 404, 120, 32),
]
PAGE_ONLY_CN = [
    ("MIN", 1068, 286, 36, 22),
    ("-10", 1250, 290, 26, 16),
    ("MIN", 1068, 406, 36, 22),
]


def inside(boxes, roi):
    x0, y0, w, h = roi
    return [b for b in boxes if x0 <= b.x and b.x + b.width <= x0 + w and y0 <= b.y and b.y + b.height <= y0 + h]


class WindowHeightTest(unittest.TestCase):
    def test_edges_of_both_window_heights(self):
        for name, edges in (
            ("settle_1203_cn_menu_hunt", (204, 875)),
            ("settle_1203_cn_menu_crystal_end", (204, 875)),
            ("settle_1203_cn_menu_goblin_player", (409, 670)),
        ):
            top, bottom = sqh.window_edges(frame(name))
            self.assertAlmostEqual(edges[0], top, delta=3, msg=name)
            self.assertAlmostEqual(edges[1], bottom, delta=3, msg=name)

    def test_no_window_on_the_bare_page_or_reward(self):
        self.assertIsNone(sqh.window_edges(frame("settle_1203_cn_before")))
        self.assertIsNone(sqh.window_edges(frame("settle_1203_cn_after")))
        self.assertIsNone(sqh.window_edges(np.zeros((720, 1280, 3), np.uint8)))

    def test_short_window_title_tabs_and_buttons(self):
        image = frame("settle_1203_cn_menu_goblin_player")
        title = sqh.settings_title(inside(read(GOBLIN_WINDOW_CN), sqh.SETTINGS_TITLE_ROI), sqh.GOBLIN.titles)
        self.assertIsNotNone(title)
        window = sqh.settings_window(image, sqh.box_centre_y(title))
        self.assertAlmostEqual(533, window.tab_y, delta=6)  # tabs drawn 512-555
        self.assertAlmostEqual(616, window.button_y, delta=6)  # 取消/确认 596-638
        self.assertEqual(2, sqh.lit_tab(image, window))  # 极难
        # Where the tall window's tabs would be, nothing is lit.
        self.assertIsNone(sqh.lit_tab(image))

    def test_tall_window_keeps_its_old_points(self):
        image = frame("settle_1203_cn_menu_hunt")
        title = sqh.settings_title(read(HUNT_WINDOW_CN), sqh.HUNTING_GROUND.titles)
        window = sqh.settings_window(image, sqh.box_centre_y(title))
        self.assertEqual((1071, 821), window.confirm_point)
        self.assertEqual((848, 821), window.cancel_point)
        self.assertEqual(328, window.tab_y)
        self.assertEqual(0, sqh.lit_tab(image, window))

    def test_title_only_when_the_edges_are_not_seen(self):
        # Centred on y 540: the title alone places the short window too.
        window = sqh.settings_window(np.zeros((720, 1280, 3), np.uint8), 471)
        self.assertAlmostEqual(533, window.tab_y, delta=8)
        self.assertAlmostEqual(616, window.button_y, delta=8)

    def test_title_on_both_clients_and_not_on_the_page(self):
        for traditional in (False, True):
            boxes = read(GOBLIN_WINDOW_CN, traditional)
            self.assertIsNotNone(sqh.settings_title(boxes, sqh.GOBLIN.titles))
            self.assertIsNone(sqh.settings_title(boxes, sqh.SLIME.titles))
        # 「哥布林遗迹」 and 「设置」 read as two boxes on one line.
        split = read([("哥布林遗迹", 854, 454, 140, 34), ("设置", 1010, 456, 52, 32)])
        self.assertIsNotNone(sqh.settings_title(split, sqh.GOBLIN.titles))
        self.assertIsNone(sqh.settings_title(read(PAGE_ONLY_CN)))
        # Any hunt's window by default; a bare 「设置」 (battle pause menu) is not one.
        self.assertIsNotNone(sqh.settings_title(read(GOBLIN_WINDOW_CN)))
        self.assertIsNone(sqh.settings_title(read([("设置", 930, 300, 60, 30)])))


class WindowWithoutTitleTest(unittest.TestCase):
    """The window's title not read: its edges plus two 难度 tab words."""

    def test_both_heights_by_edges_and_tabs(self):
        for name, rows, edges in (
            ("settle_1203_cn_menu_goblin_player", GOBLIN_WINDOW_CN, (409, 670)),
            ("settle_1203_cn_menu_hunt", HUNT_WINDOW_CN, (204, 875)),
        ):
            for traditional in (False, True):
                no_title = [r for r in rows if "设置" not in r[0]]
                window = sqh.settings_window_by_tabs(frame(name), read(no_title, traditional))
                self.assertIsNotNone(window, name)
                self.assertAlmostEqual(edges[0], window.top, delta=3)
                self.assertAlmostEqual(edges[1], window.bottom, delta=3)

    def test_not_on_the_page_or_without_tabs(self):
        self.assertIsNone(sqh.settings_window_by_tabs(frame("settle_1203_cn_before"), read(PAGE_ONLY_CN)))
        self.assertIsNone(sqh.settings_window_by_tabs(frame("settle_1203_cn_after"), read(AFTER_CN)))
        # Edges alone (no tab words read) are not enough.
        self.assertIsNone(sqh.settings_window_by_tabs(frame("settle_1203_cn_menu_hunt"), read(PAGE_ONLY_CN)))
        self.assertIsNone(sqh.settings_window_by_tabs(None, read(HUNT_WINDOW_CN)))

    def test_setup_goes_on_when_the_title_is_not_read(self):
        no_title = [r for r in GOBLIN_WINDOW_CN if "设置" not in r[0]]
        flow = WindowFlow(frame("settle_1203_cn_menu_goblin_player"), no_title, (596, 638))
        self.assertTrue(flow._settle_hunt_setup(sqh.GOBLIN, 238), flow.notes)
        self.assertFalse(flow.open)


class WindowFlow(sqh.SettleQuickHuntMixin):
    """☰ → the window frame; 确认 closes it only when pressed on the button."""

    def __init__(self, window_frame, window_boxes, confirm_rows):
        self.config = {}
        self._page = frame("settle_1203_cn_before")
        self._window = window_frame
        self._window_boxes = read(window_boxes)
        self._confirm_rows = confirm_rows
        self.open = False
        self.clicks = []
        self.notes = []

    def capture_frame(self):
        return self._window if self.open else self._page

    def _reference_boxes(self, frame, roi, name):  # same names as ClaimPageMixin (test_claim_page)
        return inside(self._window_boxes if self.open else read(PAGE_ONLY_CN), roi)

    def _click_reference(self, x, y, after_sleep=0.0):
        self.clicks.append((x, y))
        if not self.open and abs(x - sqh.MENU_X) < 30:
            self.open = True
        elif self.open and abs(x - 1071) < 40 and self._confirm_rows[0] <= y <= self._confirm_rows[1]:
            self.open = False

    def press_and_confirm(self, _label, press, confirmed, still_before=None, timeout=0.0, **_kw):
        press()
        if confirmed():
            return True
        if still_before is not None and still_before():
            press()
            return bool(confirmed())
        return False

    def sleep(self, _seconds):
        pass

    def _status_set(self, *_args):
        pass

    def log_info(self, *_args, **_kwargs):
        pass

    def _note_why(self, why):
        self.notes.append(why)

    def _save_flow_diagnostic(self, _name):
        pass


class ShortWindowFlowTest(unittest.TestCase):
    def test_goblin_window_opens_and_confirms(self):
        flow = WindowFlow(frame("settle_1203_cn_menu_goblin_player"), GOBLIN_WINDOW_CN, (596, 638))
        self.assertTrue(flow._settle_hunt_setup(sqh.GOBLIN, 238), flow.notes)
        self.assertEqual(2, len(flow.clicks), flow.clicks)  # ☰ once, 确认 once
        self.assertFalse(flow.open)
        self.assertFalse(flow.notes)
