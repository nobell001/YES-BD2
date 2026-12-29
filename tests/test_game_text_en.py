"""The English game client: OCR text becomes the 简中 client's words (Leo
2026-12-22).  The rules of the step itself; the real screens' words are
checked with frames in the tests of each task."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.tasks import problem_report
from src.tasks.affinity import answers
from src.utils import game_language, game_text, game_text_en

WORDS = {
    "home_labels": ["Alpha Menu", "Beta Menu", "Gamma"],
    "ui": {"Start Battle": "战斗开始", "Battle": "战斗", "Skip": "跳过", "Sell Price List": "价目表", "Leave Shop": "离开商店"},
    "patterns": {"Battle {a} of {b}": "第{a}次/共{b}次", "Story Pack {n}": "剧情游戏卡带{n}"},
    "names": {"Rice": "米", "Fried Rice": "炒饭", "Lugo Inn": "卢戈旅馆"},
}


def box(name, x=100, y=100, w=200, h=30):
    return SimpleNamespace(name=name, x=x, y=y, width=w, height=h, confidence=0.9)


class WithTable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "en.json"
        path.write_text(json.dumps(WORDS, ensure_ascii=False), encoding="utf-8")
        patch = mock.patch.object(game_text_en, "TABLE_PATH", path)
        patch.start()
        self.addCleanup(patch.stop)
        game_text_en.table.cache_clear()
        self.addCleanup(game_text_en.table.cache_clear)
        game_language.reset()
        self.addCleanup(game_language.reset)


class LineTest(WithTable):
    def check(self, wanted, *reads):
        for read in reads:
            with self.subTest(read=read):
                self.assertEqual(wanted, game_text_en.to_cn(read))

    def test_ocr_spaces_case_and_lookalikes(self):
        self.check("战斗开始", "Start Battle", "StartBattle", "START BATTLE", "Start  Batt1e", "start battIe")

    def test_a_word_starts_and_ends_at_its_edge(self):
        self.check("Price", "Price")  # holds Rice
        self.check("Battlefield", "Battlefield")

    def test_a_longer_word_wins(self):
        self.check("炒饭", "Fried Rice")

    def test_a_single_word_only_when_nothing_else_is_left(self):
        self.check("米", "Rice")
        self.check("米12", "Rice 12")
        self.check("I want to eat Rice", "I want to eat Rice")

    def test_numbers(self):
        self.check("第2次/共10次", "Battle 2 of 10", "Battle 2of10")
        self.check("剧情游戏卡带12", "Story Pack 12", "StoryPack12")

    def test_a_number_is_never_cut(self):
        self.assertNotIn("剧情游戏卡带1", game_text_en.to_cn("Story Pack 1F"))

    def test_chinese_and_numbers_stay(self):
        self.check("战斗开始", "战斗开始")
        self.check("12/40", "12/40")


class TwoLinesTest(WithTable):
    def names(self, *boxes):
        boxes = list(boxes)
        game_text_en.fix_boxes(boxes)
        return [b.name for b in boxes]

    def test_one_label_on_two_lines(self):
        boxes = [box("Sell Price", y=100, w=120), box("List", x=140, y=134, w=40), box("Skip", y=400)]
        game_text_en.fix_boxes(boxes)
        self.assertEqual(["价目表", "跳过"], [b.name for b in boxes])
        self.assertEqual((100, 100, 120, 64), (boxes[0].x, boxes[0].y, boxes[0].width, boxes[0].height))

    def test_two_buttons_stay_two(self):
        self.assertEqual(["跳过", "战斗"], self.names(box("Skip", y=100), box("Battle", y=134)))
        self.assertEqual(["Leave", "Shop"], self.names(box("Leave", y=100), box("Shop", y=260)))
        self.assertEqual(["Leave", "Shop"], self.names(box("Leave", x=100, y=100, w=60), box("Shop", x=700, y=134, w=60)))


class ReadsOfTheRealClientTest(unittest.TestCase):
    """With the shipped table: how OCR really cut the lines (2K 2026-12-22)."""

    def setUp(self):
        game_text_en.table.cache_clear()

    def names(self, *boxes):
        boxes = list(boxes)
        game_text_en.fix_boxes(boxes)
        return [b.name for b in boxes]

    def test_words_of_one_label_read_apart(self):
        self.assertEqual(["服装抽抽乐"], self.names(box("Draw", x=286, w=70), box("Costume", x=366, w=140)))
        far_apart = self.names(box("Draw", x=286, w=70), box("Costume", x=900, w=140))
        self.assertEqual(2, len(far_apart))

    def test_two_tight_lines_of_known_words(self):
        self.assertEqual(
            ["一键购买全部收藏"],
            self.names(box("Buy All", x=1411, y=980, w=72, h=26), box("Favorites", x=1401, y=1005, w=92, h=26)),
        )

    def test_glued_start_button(self):
        for read in ("40 timesBattle Start 40", "40 timesBattle Start40", "40timesBattleStart40"):
            with self.subTest(read=read):
                self.assertEqual("40倍战斗开始40", game_text_en.to_cn(read).replace(" ", ""))

    def test_a_cut_name_is_completed(self):
        self.assertEqual(game_text_en.to_cn("Beauty Impossible"), game_text_en.to_cn("Beauty Impos···"))

    def test_a_sentence_without_its_end_mark(self):
        """第10章's 探查: the dot was not read in 6 reads (2K 2026-12-29)."""
        said = "Detects the location of hidden objects for 240 seconds"
        for read in (said, f"{said}.", f"{said} ", said.replace(" ", "")):
            with self.subTest(read=read):
                self.assertEqual("在240秒内确认隐藏物品的位置", game_text_en.to_cn(read))
        # with more words after it, it is another sentence
        self.assertIn("Detects", game_text_en.to_cn(f"{said} on this map"))

    def test_common_words_stay(self):
        for read in ("Christmas", "December 3, 2026", "Win the battle"):
            self.assertEqual(read, game_text_en.to_cn(read))


class ClientTest(WithTable):
    def test_a_lone_chinese_label_does_not_leave_english(self):
        """The Chinese legal line of the English gacha page."""
        game_language.note_text("AlphaMenu Beta Menu", now=1.0)
        game_language.note_text("本抽抽樂的Pickup對象及日程可能會在後續有所變動", now=2.0)
        self.assertTrue(game_language.client_is_english())
        game_language.note_text("格魯TALK 街機遊戲 親密度", now=3.0)
        self.assertTrue(game_language.client_is_traditional())

    def test_two_home_labels_name_the_client(self):
        game_language.note_text("Alpha Menu", now=1.0)
        self.assertFalse(game_language.client_is_english())
        game_language.note_text("AlphaMenu Beta Menu", now=2.0)
        self.assertTrue(game_language.client_is_english())
        self.assertFalse(game_language.client_is_traditional())
        self.assertEqual("英文", problem_report.environment(None)["game_language"])
        game_language.note_text("格鲁TALK 街机游戏", now=3.0)
        self.assertFalse(game_language.client_is_english())
        self.assertEqual("", game_language.client_label())

    def test_a_chinese_client_is_never_rewritten(self):
        for home in ("街机游戏", "街機遊戲"):
            game_language.reset()
            game_language.note_text(home, now=1.0)
            boxes = [box("Start Battle"), box("Skip")]
            game_text.fix_boxes(boxes)
            self.assertEqual(["Start Battle", "Skip"], [b.name for b in boxes])

    def test_before_home_only_whole_known_lines(self):
        boxes = [box("Start Battle"), box("Skip"), box("Lugo Inn"), box("Start Battle now")]
        game_text.fix_boxes(boxes)
        self.assertEqual(["战斗开始", "Skip", "Lugo Inn", "Start Battle now"], [b.name for b in boxes])


class ShippedTableTest(unittest.TestCase):
    def setUp(self):
        game_text_en.table.cache_clear()

    def test_title_under_a_mission_banner(self):
        for title in ("Pack Collec", "Pack Collectid rEvent Mission", "Pack Collecti!Event Mission"):
            boxes = [box(title), box("Event Mission")]
            game_text_en.fix_boxes(boxes)
            self.assertEqual("游戏卡珍藏集", boxes[0].name)
        for title in ("Pack Collec", "Event Mission", "Daily Mission"):  # no banner, or the banner alone
            boxes = [box(title)]
            game_text_en.fix_boxes(boxes)
            self.assertNotEqual("游戏卡珍藏集", boxes[0].name)

    def test_a_count_glued_to_its_title(self):
        # The fishing bag (2K 2026-12-29): not known as open, so nothing was sold.
        self.assertEqual("钓鱼背包63/300", game_text_en.to_cn("Fishing Bag63/300"))
        self.assertEqual("钓鱼背包9/300", game_text_en.to_cn("Fishing Bag 9/300"))

    def test_names(self):
        for english, cn_word in (("Lugo Inn", "卢戈旅馆"), ("Pool Party", "泳池派对场"), ("Herb Tracker", "草药猎人")):
            self.assertEqual(cn_word, game_text_en.to_cn(english))

    def test_every_costume_reads_as_its_cn_name(self):
        data = json.loads(
            (Path(answers.__file__).parents[1] / "fiend_hunt" / "data" / "characters.json").read_text(encoding="utf-8")
        )
        missing = [
            costume["name_en"]
            for character in data["characters"]
            for costume in character["costumes"]
            if costume.get("name_en") and costume.get("name_zh_cn")
            and game_text_en.to_cn(costume["name_en"]) != costume["name_zh_cn"]
            and costume["name_en"] != "Pool Party"  # also a map; 亲密度 has both names
        ]
        self.assertEqual([], missing)


class AffinityBankTest(unittest.TestCase):
    def test_every_english_answer_is_picked_right(self):
        """Both orders of the two buttons, with the question on screen."""
        data = json.loads(answers.BANK_FILE.read_text(encoding="utf-8"))
        wrong = []
        for costume, entry in zip(answers.bank(), data["costumes"]):
            for question in entry["questions"]:
                best, other = question["answers"][:2]
                if best["exp"] == other["exp"]:
                    continue
                lines = [best["text"]["en"], other["text"]["en"]]
                for order, wanted in ((lines, 0), (lines[::-1], 1)):
                    pick = answers.pick_answer(order, costume, question["prompt"]["en"])
                    if not pick.known or pick.index != wanted:
                        wrong.append((entry["id"], question["id"], order))
        self.assertEqual([], wrong)


if __name__ == "__main__":
    unittest.main()
