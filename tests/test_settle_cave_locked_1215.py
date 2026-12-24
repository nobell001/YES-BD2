"""快速狩猎 圣石洞穴: a cave whose 难度 is still locked is skipped (YES-BD2 #125).

Player 12-14 (v0.5.46, 简中, 桌面分身 1920x1080): 圣石 「最少」 = 暗, 难度 极难,
黑暗洞穴's 极难 boss never beaten.  In the ☰ window its radio was lit, with
a lock and 「消灭该难度的首领后即可进行」 beside it, and 确认 grey.  The tool
pressed the grey 确认 twice per try, four times over, and failed with
「圣石洞穴设置按了确认没关掉」.  Now the lock line is read on the cave's row:
the cave is skipped, not failed (Leo 12-15 「處理就是跳過」), the run's
结算 says Leo's words 「关卡未解锁，材料未消耗，请至设定页修改关卡」, and the
other hunts and 一键进行 still go on.

The lock line's place is the player's words (「旁边」), not a frame: the same
row and the row just under are both taken.  The 繁中 wording is 推測 (the
简中 line in 繁体), read through the word table like every OCR box.
"""

import unittest

from src.utils import player_fix
from src.tasks import settle_quick_hunt as sqh
from tests.test_settle_cave_list_scroll import SCROLLED_CN, SCROLLED_TW, CaveFlow, _lit, read

LOCK_CN = "消灭该难度的首领后即可进行"
LOCK_TW = "消滅該難度的首領後即可進行"  # 推測
# 「最少」 = 暗, like the player's stones.
DARK_LEAST = {"火": 50, "水": 40, "风": 30, "光": 20, "暗": 10}


def with_lock(rows, text, y):
    return [*rows, (text, 760, y, 300, 24)]


class LockedFlow(CaveFlow):
    pass


class CaveLockedReadTest(unittest.TestCase):
    def test_lock_beside_or_under_the_cave_cn_and_tw(self):
        for text, traditional in ((LOCK_CN, False), (LOCK_TW, True)):
            for lock_y in (505, 530):  # same row as 黑暗洞穴 (503), just under it
                with self.subTest(text=text, lock_y=lock_y):
                    boxes = read(with_lock(SCROLLED_CN, text, lock_y), traditional)
                    caves = sqh.cave_boxes(boxes)
                    self.assertTrue(sqh.cave_locked(boxes, caves["暗"]))
                    self.assertFalse(sqh.cave_locked(boxes, caves["光"]))

    def test_no_lock_line_is_not_locked(self):
        boxes = read(SCROLLED_CN)
        self.assertFalse(sqh.cave_locked(boxes, sqh.cave_boxes(boxes)["暗"]))

    def test_cave_name_alone_is_not_a_lock(self):
        boxes = read(SCROLLED_CN + [("圣石洞穴 设置", 580, 250, 200, 30)])
        self.assertFalse(sqh.cave_locked(boxes, sqh.cave_boxes(boxes)["暗"]))


class PickLockedCaveTest(unittest.TestCase):
    def setUp(self):
        self._radio = sqh.radio_chosen
        self.flow = None
        sqh.radio_chosen = lambda _frame, y: _lit(self.flow, y)

    def tearDown(self):
        sqh.radio_chosen = self._radio

    def test_issue_125_locked_dark_cave_given_up_without_redo(self):
        for rows, text, traditional in (
            (SCROLLED_CN, LOCK_CN, False),
            (SCROLLED_TW, LOCK_TW, True),
        ):
            with self.subTest(traditional=traditional):
                # Radio already lit on 黑暗洞穴, like the player's window.
                flow = LockedFlow(
                    [with_lock(rows, text, 505)], "最少", "暗", counts=DARK_LEAST, traditional=traditional
                )
                self.flow = flow
                flow._settle_cave_difficulty = "极难"
                why = flow._settle_pick_cave("快速狩猎·圣石洞穴")
                self.assertEqual(player_fix.mark("关卡未解锁，材料未消耗，请至设置页修改关卡"), why)
                self.assertEqual(why, flow._settle_cave_skip)
                self.assertTrue(any("暗属性洞穴极难还没解锁" in line for line in flow.logs), flow.logs)
                self.assertEqual([], flow.clicks)

    def test_unlocked_cave_still_chosen_as_before(self):
        flow = LockedFlow([with_lock(SCROLLED_CN, LOCK_CN, 505)], "光", "暗")
        self.flow = flow
        self.assertIsNone(flow._settle_pick_cave("快速狩猎·圣石洞穴"))
        self.assertEqual("光", flow.chosen)
        self.assertFalse(getattr(flow, "_settle_cave_skip", ""))


class SetupStopsBeforeGreyConfirmTest(unittest.TestCase):
    """_settle_hunt_setup: a locked cave never reaches the 确认 press."""

    def test_confirm_not_pressed_on_locked_cave(self):
        class Setup(sqh.SettleQuickHuntMixin):
            config = {}

            def __init__(self):
                self.pressed = []
                self.window = sqh.TALL

            def _status_set(self, *_):
                pass

            def log_info(self, *_a, **_k):
                pass

            def _note_why(self, why):
                self.why = why

            def _save_flow_diagnostic(self, *_):
                pass

            def capture_frame(self):
                return None

            def _settle_window(self):
                return self.window

            def _settle_any_window(self):
                return True

            def press_and_confirm(self, label, press, confirmed, **_):
                self.pressed.append(label)
                return label.endswith("打开☰设置")

            def _settle_pick_cave(self, label):
                self._settle_cave_skip = sqh.CAVE_LOCKED_NOTE
                return sqh.CAVE_LOCKED_NOTE

        setup = Setup()
        lit = sqh.lit_tab
        sqh.lit_tab = lambda _frame, _window=None: 2
        try:
            self.assertFalse(setup._settle_hunt_setup(sqh.CRYSTAL, 252.0))
        finally:
            sqh.lit_tab = lit
        self.assertFalse(any(label.endswith("：确认") for label in setup.pressed), setup.pressed)
        self.assertTrue(any(label.endswith("：取消") for label in setup.pressed), setup.pressed)
        self.assertFalse(hasattr(setup, "why"))  # a skip, not a failure reason


class SkippedCaveIsNoFailureTest(unittest.TestCase):
    """_settle_hunts_set_up: the locked cave is left out, the run still OK,
    and the 结算 row carries Leo's line."""

    def test_skip_noted_and_rice_rows_go_on(self):
        from unittest import mock

        class Hunts(sqh.SettleQuickHuntMixin):
            config = {}

            def __init__(self):
                self.status = {}
                self.maxed = []

            def _status_set(self, key, value):
                self.status[key] = value

            def log_info(self, *_a, **_k):
                pass

            def _settle_hunt_titles(self):
                return {row.label: 300.0 + 150 * i for i, row in enumerate(sqh.HUNT_ROWS)}

            def _settle_hunt_locked(self, _titles):
                return set()

            def _settle_hunt_done(self, _titles):
                return set()

            def _settle_doubled_now(self, _titles):
                return {sqh.GOBLIN.label: False, sqh.SLIME.label: True}

            def _settle_hunt_setup(self, row, _y):
                if row is sqh.CRYSTAL:
                    self._settle_cave_skip = sqh.CAVE_LOCKED_NOTE
                    return False
                return True

            def _settle_any_window(self):
                return False

            def _settle_hunt_max(self, row, _y):
                self.maxed.append(row.label)
                return 5

        hunts = Hunts()
        with mock.patch.object(sqh, "usable_hunt_rows", lambda titles, locked: list(titles)), mock.patch.object(
            sqh.run_report, "add_current_note"
        ) as note:
            ok, maxed = hunts._settle_hunts_set_up()
        self.assertTrue(ok)
        self.assertNotIn(sqh.CRYSTAL.label, maxed)
        self.assertTrue(maxed)
        note.assert_called_once_with(player_fix.mark("关卡未解锁，材料未消耗，请至设置页修改关卡"))


if __name__ == "__main__":
    unittest.main()
