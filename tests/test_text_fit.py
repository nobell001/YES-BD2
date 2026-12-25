"""Even strokes in the Chinese fonts (Leo 2026-12-26 「好像字體筆劃粗細不一」
「繁體也會」)."""

import os
import re
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont, QFontDatabase, QTextLayout
from PySide6.QtWidgets import QApplication, QLabel

from src.ui import quest_theme, text_fit
from src.ui.shell import theme

DEFAULT = QFont.HintingPreference.PreferDefaultHinting
SMOOTH = QFont.HintingPreference.PreferNoHinting
FULL = QFont.HintingPreference.PreferFullHinting


class TextFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(self.app.setFont, self.app.font())
        self.addCleanup(quest_theme.apply_app_font)

    def _sizes(self, script, scale):
        text_fit.use(script, scale)
        return [text_fit.text_px(px) for px in (12, 13, 14, 15, 16, 17, 18)]

    def test_simplified_rows_leave_the_mixed_size_at_150(self):
        self.assertEqual([12, 13, 14, 14, 17, 17, 18], self._sizes(text_fit.SIMPLIFIED, 1.5))
        self.assertEqual(DEFAULT, text_fit.hinting())
        self.assertEqual(14, theme.size("text_lg"))
        self.assertEqual(40, theme.size("control_lg"))
        sheet = theme.style_sheet()
        self.assertIn('QLabel[role="h3"] { font-size: 14px; }', sheet)
        self.assertNotIn("15", re.findall(r"font-size: (\d+)px", sheet))

    def test_sizes_that_are_even_already_stay(self):
        plain = [12, 13, 14, 15, 16, 17, 18]
        for script, scale in (
            (text_fit.SIMPLIFIED, 1.0),
            (text_fit.SIMPLIFIED, 1.25),
            (text_fit.TRADITIONAL, 1.0),
            (text_fit.TRADITIONAL, 1.5),
            ("", 1.5),
            ("", 2.0),
        ):
            self.assertEqual(plain, self._sizes(script, scale), (script, scale))
            self.assertEqual(DEFAULT, text_fit.hinting())

    def test_where_every_size_is_mixed_the_drawing_changes_instead(self):
        plain = [12, 13, 14, 15, 16, 17, 18]
        for script, scale, way in (
            (text_fit.SIMPLIFIED, 1.75, SMOOTH),
            (text_fit.SIMPLIFIED, 2.0, FULL),
            (text_fit.TRADITIONAL, 2.0, SMOOTH),
        ):
            self.assertEqual(plain, self._sizes(script, scale), (script, scale))
            self.assertEqual(way, text_fit.hinting())

    def test_the_drawing_reaches_styled_labels(self):
        with mock.patch.object(text_fit, "screen_scale", return_value=1.75):
            quest_theme.apply_app_font("zh_CN")
        label = QLabel("每日结算")
        label.setProperty("role", "h3")
        label.setStyleSheet(theme.style_sheet())
        label.ensurePolished()
        self.assertEqual(15, label.font().pixelSize())
        self.assertEqual(SMOOTH, label.font().hintingPreference())
        label.deleteLater()


class FontAfterSwitchTest(unittest.TestCase):
    """Qt went on with the Chinese font of the language drawn first."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(self.app.setFont, self.app.font())
        self.addCleanup(quest_theme.apply_app_font)

    def _drawn(self) -> set[str]:
        layout = QTextLayout("中文", self.app.font())
        layout.beginLayout()
        layout.createLine()
        layout.endLayout()
        return {run.rawFont().familyName() for run in layout.glyphRuns()}

    def test_each_language_is_drawn_with_its_own_font(self):
        quest_theme.apply_app_font("zh_CN")
        here = {name.lower() for name in QFontDatabase.families()}
        for name in ("zh_CN", "zh_TW", "zh_CN", "ja_JP", "zh_TW", "en_US", "ko_KR"):
            quest_theme.apply_app_font(name)
            families = [part for part in quest_theme.font_families(name) if part.lower() in here]
            chinese = [part for part in families if not re.match("(?i)segoe|yes-bd2", part)]
            if name in ("zh_CN", "zh_TW"):
                self.assertEqual({chinese[0]}, self._drawn(), name)

    def test_no_two_languages_spell_the_first_font_alike(self):
        first = [
            quest_theme.font_families(name)[0]
            for name in ("zh_CN", "zh_TW", "en_US", "ja_JP", "ko_KR")
        ]
        self.assertEqual(len(first), len(set(first)))
        self.assertEqual({"segoe ui", "yes-bd2 round"}, {name.lower() for name in first})
        self.assertNotIn("Segoe UI", first)  # Qt's own default font on Windows


if __name__ == "__main__":
    unittest.main()
