"""YES-BD2 #152 (v0.5.56, 2026-12-18, 繁中 2560x1440 125%, no clone):
每周跑图 第7章, the party in the 狩猎场 蜥蜴人祭壇.  The tool pressed the area
map's circle; 4 s later the walk banner's place read 「« TURN.1 》
BATTLEREADY」 (the walk had run into a monster).  The wait after the press
only knew the menu, the 确认, the walk banner and the patrol's words, so it
waited out its time, called the press 「未确认目的地按钮」, pressed F in the
battle and skipped the card.

Now the battle read there counts as a walk that began: the walk's own wait
(``_wait_auto_move_finished``) runs from the battle and walks again."""

import unittest
from unittest.mock import patch

from src.utils import field_battle
from tests.test_circle_menu_first_after_switch_1208 import MODULE, FakeClock, _navigator


class BattleTextTest(unittest.TestCase):
    def test_the_players_read_is_a_battle(self):
        self.assertTrue(field_battle.text_shows_battle("« TURN.1 》 BATTLEREADY"))
        self.assertTrue(field_battle.text_shows_battle("«turn.1»battleready"))
        self.assertTrue(field_battle.text_shows_battle("切換視角 切換畫面 TURN. 1 BATTLE"))

    def test_walk_banners_are_no_battle(self):
        for text in ("自动移动中：狩猎场", "自動移動中：狩獵場", "已完成自动移动", "« TURN.1 》", "", None):
            self.assertFalse(field_battle.text_shows_battle(text), text)


class FollowPressTest(unittest.TestCase):
    def test_a_battle_after_the_press_is_a_walk_that_began(self):
        clock = FakeClock()
        navigator, _frame = _navigator(clock)
        texts = iter(["", "«turn.1»battleready"])
        navigator._walk_text = lambda _f: next(texts, "«turn.1»battleready")
        navigator._sandbox_navigation_page_has_keyword = lambda _f: False
        navigator._click_sandbox_navigation_menu_teleport = lambda _f: None
        navigator._click_sandbox_navigation_destination_confirmation = lambda _f: False
        navigator._walk_began_unread = lambda *_a: False
        with patch(f"{MODULE}.monotonic", clock):
            result = navigator._follow_teleport_icon_press()
        self.assertEqual((True, False), result)
        # Seen at once, not after the whole wait (before: False after the time ran out).
        self.assertLess(clock.now, 3.0)


if __name__ == "__main__":
    unittest.main()
