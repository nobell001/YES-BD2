"""快速狩猎: a rice row whose chosen 难度 is not open is skipped (YES-BD2 #156).

Player 12-19 (v0.5.59, 简中 1920x1080 window, 150%): both rows doubled, rice
to 金币 = 哥布林遗迹, its 难度 setting 极难; the row still read 「哥布林遗迹·普通」.
In the ☰ window 极难 lit and 确认 stayed grey (picture below).  The tool
pressed the grey 确认 twice, gave up with 「哥布林遗迹设置按了确认没关掉」,
and the whole 快速狩猎 was tried again three times before it failed.

Why 极难 is not open on that account is 推測 (its first clear not done, as
the 圣石洞穴 lock of YES-BD2 #125); the grey 确认 itself is the picture.  As
Leo said for the cave (12-15 「處理就是跳過 然後結算要說關卡未解鎖」): the row is
skipped, not failed, and the 结算 says so.
"""

import unittest
from pathlib import Path
from unittest import mock

import cv2

from src.utils import player_fix
from src.tasks import settle_quick_hunt as sqh
from tests.test_settle_quick_hunt import GOBLIN_WINDOW_CN, WindowFlow, frame

PLAYER = cv2.imread(
    str(Path(__file__).parent / "fixtures/daily_settle/settle_1219_cn_goblin_extreme_locked_player.jpg")
)
NOTE = "哥布林遗迹极难关卡未解锁，米饭未消耗，请至设定页修改关卡"


class ConfirmGreyTest(unittest.TestCase):
    def test_the_player_window_has_a_grey_confirm(self):
        window = sqh.settings_window(PLAYER)
        self.assertAlmostEqual(409, window.top, delta=3)
        self.assertEqual(2, sqh.lit_tab(PLAYER, window))
        self.assertTrue(sqh.confirm_grey(PLAYER, window))

    def test_lit_confirm_windows_are_not_grey(self):
        for name in (
            "settle_1203_cn_menu_goblin_player",
            "settle_1203_cn_menu_hunt",
            "settle_1203_cn_menu_crystal_end",
            "settle_1205_cn_menu_crystal_scrolled_player",
        ):
            with self.subTest(name=name):
                image = frame(name)
                self.assertFalse(sqh.confirm_grey(image, sqh.settings_window(image)))

    def test_no_window_is_not_grey(self):
        # The page itself: no lit 取消 to compare with.
        page = frame("settle_1203_cn_before")
        self.assertFalse(sqh.confirm_grey(page, sqh.settings_window(PLAYER)))
        self.assertFalse(sqh.confirm_grey(None))


class LockedFlow(WindowFlow):
    """The player's window: 确认 does nothing, 取消 closes it."""

    def _click_reference(self, x, y, after_sleep=0.0):
        self.clicks.append((x, y))
        if not self.open and abs(x - sqh.MENU_X) < 30:
            self.open = True
        elif self.open and abs(x - sqh.CANCEL_X) < 40 and 596 <= y <= 638:
            self.open = False

    def log_info(self, line, *_a, **_k):
        self.notes.append(line)


class SetupSkipsTest(unittest.TestCase):
    def test_grey_confirm_is_never_pressed_and_the_row_skips(self):
        flow = LockedFlow(PLAYER, GOBLIN_WINDOW_CN, (596, 638))
        self.assertFalse(flow._settle_hunt_setup(sqh.GOBLIN, 238))
        self.assertFalse(any(abs(x - sqh.CONFIRM_X) < 40 for x, _y in flow.clicks), flow.clicks)
        self.assertTrue(any(abs(x - sqh.CANCEL_X) < 40 for x, _y in flow.clicks), flow.clicks)
        self.assertFalse(flow.open)
        self.assertEqual(player_fix.mark(NOTE), flow._settle_row_skip)
        self.assertTrue(any("确认是灰的" in line for line in flow.notes), flow.notes)
        # Not a failure reason (_note_why), only the skip.
        self.assertFalse(any("没关掉" in line for line in flow.notes), flow.notes)

    def test_a_lit_confirm_still_confirms(self):
        flow = WindowFlow(frame("settle_1203_cn_menu_goblin_player"), GOBLIN_WINDOW_CN, (596, 638))
        self.assertTrue(flow._settle_hunt_setup(sqh.GOBLIN, 238), flow.notes)
        self.assertFalse(getattr(flow, "_settle_row_skip", ""))


class SkippedRowIsNoFailureTest(unittest.TestCase):
    def test_skip_noted_run_ok_no_retry(self):
        class Hunts(sqh.SettleQuickHuntMixin):
            config = {}

            def __init__(self):
                self.status = {}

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
                return {sqh.GOBLIN.label: True, sqh.SLIME.label: True}

            def _settle_hunt_setup(self, row, _y):
                self._settle_cave_skip = ""
                self._settle_row_skip = ""
                if row is sqh.GOBLIN:
                    self._settle_row_skip = NOTE
                    return False
                return True

            def _settle_any_window(self):
                return False

            def _settle_hunt_max(self, row, _y):
                return 5

        hunts = Hunts()
        with mock.patch.object(sqh, "usable_hunt_rows", lambda titles, locked: list(titles)), mock.patch.object(
            sqh.run_report, "add_current_note"
        ) as note:
            ok, maxed = hunts._settle_hunts_set_up()
        self.assertTrue(ok)  # skipped, not failed: no whole-快速狩猎 retry
        self.assertNotIn(sqh.GOBLIN.label, maxed)
        note.assert_called_once_with(NOTE)
        self.assertEqual(NOTE, hunts.status.get("快速狩猎米饭"))


if __name__ == "__main__":
    unittest.main()
