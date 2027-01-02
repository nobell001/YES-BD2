"""Wording slips a player's scan listed on 2027-01-02, kept from coming back."""

import ast
import contextlib
import importlib.util
import io
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scripts.compile_translations import read_catalog
from src.ui.traditional import mainland_words, to_simplified, to_traditional

ROOT = Path(__file__).resolve().parents[1]
CHINESE = re.compile("[\u4e00-\u9fff]")
# What a 繁中 player must never read.
WRONG_TW = re.compile("游戲|幹擾|沒采|賬戶|賬號|臺|窗口|周常|周\\{|超時|(?<!死)魂之盤|程式碼 ?\\d")


def catalog(language):
    return read_catalog(ROOT / "i18n" / language / "LC_MESSAGES" / "ok.po")


def source_strings():
    """Every Chinese string in src/ui that is not a docstring."""
    for path in sorted((ROOT / "src").rglob("*.py")):
        if path.name == "traditional.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skipped = {
            id(node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in skipped
                and CHINESE.search(node.value)
            ):
                yield f"{path.name}:{node.lineno}", node.value


class TaiwanWordsTest(unittest.TestCase):
    def test_words_the_converter_gets_wrong(self):
        for source, shown in (
            ("点一下游戏马上静音", "點一下遊戲馬上靜音"),
            ("会干扰", "會干擾"),
            ("代码 516", "代碼 516"),
            ("代码 {code}", "代碼 {code}"),
            ("周常", "週常"),
            ("下次 · 周{weekday}", "下次 · 週{weekday}"),
            ("周围和四周", "周圍和四周"),
            ("游戏窗口", "遊戲視窗"),
            ("等待超时", "等待逾時"),
            ("图像", "圖像"),
            ("魂之盘", "死魂之盤"),
            ("死魂之盘", "死魂之盤"),
        ):
            with self.subTest(source):
                self.assertEqual(shown, to_traditional(source))

    def test_no_wrong_word_reaches_a_traditional_screen(self):
        translated = catalog("zh_TW")
        shown = [(f"ok.po {key[:20]}", value) for key, value in translated.items() if key]
        shown += [
            (where, translated.get(text) or to_traditional(text))
            for where, text in source_strings()
        ]
        wrong = [(where, text) for where, text in shown if WRONG_TW.search(text)]
        self.assertEqual([], wrong)


class MainlandWordsTest(unittest.TestCase):
    def test_taiwan_words_in_the_source_are_said_the_mainland_way(self):
        self.assertEqual("请重新打开窗口，文件夹在这里", to_simplified("请重新打开视窗，资料夹在这里"))
        self.assertEqual("账号和杀毒软件", mainland_words("帐号和防毒软件"))
        self.assertEqual("账号和窗口", mainland_words("账号和窗口"))


class OtherLanguagesTest(unittest.TestCase):
    def test_no_chinese_left_in_english_and_korean(self):
        # A language is listed under its own name.
        allowed = re.compile("简体中文|繁體中文|简中|繁中|日本語|[一二三四五六日]")
        for language in ("en_US", "ko_KR"):
            left = {
                key: value
                for key, value in catalog(language).items()
                if key and CHINESE.search(allowed.sub("", value))
            }
            self.assertEqual({}, left, language)

    def test_a_game_cartridge_has_one_name(self):
        self.assertEqual([], [v for v in catalog("ja_JP").values() if "カートリッジ" in v])
        self.assertEqual([], [v for v in catalog("ko_KR").values() if "카트리지" in v])
        self.assertEqual([], [v for v in catalog("ko_KR").values() if "강화 가루" in v])


class BuildPoTest(unittest.TestCase):
    """Running the old script again would have dropped some 600 translations."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "build_po", ROOT / "tools" / "i18n" / "build_po.py"
        )
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        shutil.copytree(ROOT / "i18n", folder / "i18n")
        shutil.copytree(ROOT / "scripts", folder / "scripts")
        self.folder = folder

    def read(self, language):
        return read_catalog(self.folder / "i18n" / language / "LC_MESSAGES" / "ok.po")

    def test_every_translation_is_still_there_after_a_run(self):
        languages = ("en_US", "ja_JP", "ko_KR", "zh_TW")
        entries = self.tool.workbook_entries()
        before = {language: self.read(language) for language in languages}
        entries["ja_JP"]["一键完成日常"] = "上書き"  # an existing one
        entries["ja_JP"]["新的一句"] = "新しい文"
        with mock.patch.object(self.tool, "REPO", str(self.folder)):
            with contextlib.redirect_stdout(io.StringIO()):
                for language in languages:
                    self.tool.add_missing(language, entries[language], write=True)
        for language in languages:
            after = self.read(language)
            self.assertEqual(before[language], {k: after[k] for k in before[language]}, language)
        self.assertEqual("新しい文", self.read("ja_JP")["新的一句"])

    def test_nothing_is_written_without_being_asked(self):
        path = self.folder / "i18n" / "ja_JP" / "LC_MESSAGES" / "ok.po"
        before = path.read_bytes()
        with mock.patch.object(self.tool, "REPO", str(self.folder)):
            with contextlib.redirect_stdout(io.StringIO()):
                self.tool.add_missing("ja_JP", {"新的一句": "新しい文"})
        self.assertEqual(before, path.read_bytes())


class HeroTitleTest(unittest.TestCase):
    """The title stands after the big number and must read on from it."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def drop(self, page):
        import shiboken6

        self.addCleanup(lambda: shiboken6.isValid(page) and shiboken6.delete(page))
        return page

    def test_the_map_title_says_cards_done_only_with_a_number(self):
        from src.ui.shell import data, map_page

        found = {"value": None}
        for name, value in (
            ("task_by_name", lambda _name: None),
            ("map_progress", lambda: found["value"]),
            ("current_task", lambda: None),
        ):
            patcher = mock.patch.object(data, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        page = self.drop(map_page.MapPage())
        page.refresh()
        self.assertEqual("这周的跑图进度", page.banner.title.full_text())
        self.assertTrue(page.banner.number.isHidden())
        card = data.CardProgress("a", "S1", 1, "血骑士", True, 3, 3, True)
        found["value"] = data.MapProgress([card], {"吸收": 1}, {"吸收": 21})
        page.refresh()
        self.assertEqual("张卡带这周跑完", page.banner.title.full_text())
        self.assertFalse(page.banner.number.isHidden())

    def test_the_home_summary_counts_the_done_items_once(self):
        from src.ui.shell.home import HomePage
        from src.tasks import run_report

        page = self.drop(HomePage(lambda *_a: None, lambda *_a: None))
        rows = [{"name": "a", "state": run_report.DONE}] * 8
        rows += [{"name": "b", "state": run_report.FAIL}]
        for ended, title in (
            (run_report.ENDED_DONE, "项跑完了"),
            (run_report.ENDED_FAILED, "项完成，1 项失败"),
            (run_report.ENDED_STOPPED, "项完成，手动停止了"),
        ):
            with self.subTest(ended):
                page._summary = {"ended": ended, "rows": rows, "started": 1798900000.0, "finished": 1798900600.0}
                page._refresh_summary()
                self.assertEqual(title, page.banner.title.full_text())


if __name__ == "__main__":
    unittest.main()
