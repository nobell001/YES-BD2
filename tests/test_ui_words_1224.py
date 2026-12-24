"""简中 says 设置, not 设定 (Taiwan's word), wherever the player reads it.

Leo 2026-12-24: v0.6.0 still had 设定 in many places next to 设置.  The other
languages are looked up by these words, so the catalogs follow them.
"""

import ast
import unittest
from pathlib import Path

from scripts.compile_translations import read_catalog
from src.ui.traditional import to_traditional

ROOT = Path(__file__).resolve().parents[1]
# Not words of ours: what the game writes, and keys saved in the players' configs.
GAME_WORDS = {"设定", "未设定"}
SAVED_KEY_END = "新设定提示"
DEV_ONLY = {"src/compat/real_pc_guard.py"}


def _docstrings(tree) -> set[int]:
    kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, kinds) and node.body and isinstance(node.body[0], ast.Expr)
    }


class UiWordsTest(unittest.TestCase):
    def test_no_text_says_sheding(self):
        found = []
        for path in sorted((ROOT / "src").rglob("*.py")):
            name = path.relative_to(ROOT).as_posix()
            source = path.read_text(encoding="utf-8")
            if "设定" not in source or name in DEV_ONLY:
                continue
            tree = ast.parse(source)
            docs = _docstrings(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                text = node.value
                if "设定" not in text or id(node) in docs:
                    continue
                if text in GAME_WORDS or text.endswith(SAVED_KEY_END):
                    continue
                found.append(f"{name}:{node.lineno} {text[:40]}")
        self.assertEqual([], found, "写「设置」，不要写「设定」")

    def test_the_wechat_button_is_not_the_settings_page(self):
        # 「设定」 the button would have become 「设置」, which the catalogs
        # already hold as the page's name.
        for language, word in (("en_US", "Set up"), ("ja_JP", "設定"), ("ko_KR", "설정")):
            catalog = read_catalog(ROOT / "i18n" / language / "LC_MESSAGES" / "ok.po")
            self.assertEqual(word, catalog["开始设置"], language)

    def test_traditional_still_says_its_own_word(self):
        self.assertEqual("第一次設定", to_traditional("第一次设置"))


if __name__ == "__main__":
    unittest.main()
