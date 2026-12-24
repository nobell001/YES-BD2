"""Title words (DEFEAT, VICTORY, REWARD, SPACE, TAB) count only in a box of
their own: the English client also has them inside sentences."""

import unittest
from types import SimpleNamespace

import numpy as np

from src.tasks import EventBattleTask
from src.tasks.main_story import preset, screen
from src.utils import field_battle
from src.utils.ocr_utils import plain_latin, title_word_read


def box(name, x=900, y=500, width=120, height=30):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


class TitleWords(unittest.TestCase):
    def test_a_word_in_a_sentence_is_no_title(self):
        for line in (
            "Use your Characters' skills to defeat your enemies!",
            "Defeat all enemies within 10 turns",
            "Determined to claim victory at any cost",
        ):
            self.assertFalse(title_word_read([box(line)], ("defeat", "victory")), line)
        self.assertFalse(title_word_read([box("Beef steak for table three!")], ("space", "tab")))
        self.assertFalse(title_word_read([box("Section Reward")], ("reward",)))
        for line in ("Defeat Ran", "Defeated", "Defeat Ran 2"):  # a boss with a short name
            self.assertFalse(title_word_read([box(line)], ("defeat",)), line)

    def test_the_title_itself(self):
        for name in ("DEFEAT", "D E F E A T", "-DEFEAT-"):
            self.assertTrue(title_word_read([box("返回"), box(name)], ("defeat",)), name)
        self.assertTrue(title_word_read([box("IVICTORY")], ("victory",)))
        self.assertTrue(title_word_read([box("SPACE TAB 12")], ("space", "tab")))
        self.assertTrue(title_word_read([box("SPACE")], ("space", "tab")))
        self.assertFalse(title_word_read([], ("defeat",)))

    def test_accents_read_on_plain_english(self):
        for read, plain in (("TÉSTA", "TESTA"), ("Recèntly Used", "Recently Used"), ("90 à 120", "90 à 120"),
                            ("À1", "À1"), ("à120", "à120"), ("がば 확인 设定", "がば 확인 设定")):
            self.assertEqual(plain, plain_latin(read))
            self.assertEqual(len(read), len(plain_latin(read)))

    def test_preset_dialog_name_read_with_an_accent(self):
        asked = [box("是否要使用TÉSTB预设？", 1150, 680, 300, 30)]
        self.assertTrue(preset.dialog_names(asked, "TESTB"))
        self.assertFalse(preset.dialog_names(asked, "TESTA"))

    def test_won_stage_battle_with_a_defeat_mission_line_is_left(self):
        back = box("返回", 1500, 990)
        won = [box("VICTORY"), box("Defeat the enemies within 10 turns"), back, box("重新挑战", 1700, 990)]
        self.assertIs(back, field_battle.leave_button(won))
        lost = [box("DEFEAT"), back, box("重新挑战", 1700, 990)]
        self.assertIsNone(field_battle.leave_button(lost))

    def test_english_quest_line_reads_the_same_every_look(self):
        def quest(*names):
            return screen.quest_text([box(name, 1560, 130 + 30 * n, 160, 26) for n, name in enumerate(names)])

        looks = {quest("日 Cook with fresh", "OMain", "快速进行任务"), quest("Cook with fresh ↓", "Main"),
                 quest("Cook with fresh…", "◆ⅠMain", "E")}
        self.assertEqual({"cookwithfresh"}, looks)
        self.assertEqual("goto格伦希尔", quest("OMain", "日 Go to 格伦希尔"))  # a known name stays
        self.assertEqual("前往賭場入口", quest("Ⅱ 主線", "E", "前往賭場入口"))

    def test_step_list_line_is_no_lost_battle(self):
        black = np.zeros((1080, 1920, 3), np.uint8)
        steps = [box("11.Defeat t", 240, 495, 150, 28), box("13.Defeat t…", 240, 636, 150, 28),
                 box("前往当前任务", 195, 990, 140, 40), box("战斗", 1600, 990, 90, 30)]
        self.assertEqual(screen.Kind.LIST_BATTLE, screen.read(black, steps).kind)
        self.assertEqual(screen.Kind.DEFEAT, screen.read(black, [box("DEFEAT", 860, 447, 198, 103)]).kind)

    def test_event_battle_defeat_needs_the_title(self):
        task = EventBattleTask.EventBattleTask.__new__(EventBattleTask.EventBattleTask)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        shown = []
        task._defeat_boxes = lambda frame=None: shown
        shown[:] = [box("VICTORY"), box("Defeat the enemies within 10 turns")]
        self.assertFalse(task._defeat_shown(frame))
        shown[:] = [box("VICTORY"), box("Defeat")]  # a mission line cut in two
        self.assertFalse(task._defeat_shown(frame))
        shown[:] = [box("DEFEAT")]
        self.assertTrue(task._defeat_shown(frame))


if __name__ == "__main__":
    unittest.main()
