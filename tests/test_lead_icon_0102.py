"""An icon in front of words stands level with their first line (Leo
2027-01-02 「警告頁面 驚嘆號圖沒有對齊 明顯偏高」), measured on the drawn pixels."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

from src.ui import quest_theme
from src.ui.shell import about_page, guide_page
from src.ui.shell.widgets import LeadIcon, Text, hbox
from src.ui.shell.window_notice import WindowNotice

ONE = "国国国国"
MANY = "国国国国国国国国 " * 12


def first_band(widget: QWidget) -> float:
    """The middle of the first line of ink drawn in ``widget``."""
    image = widget.grab().toImage()
    back = image.pixelColor(image.width() - 1, 0)
    rows = [
        y
        for y in range(image.height())
        if any(
            abs(image.pixelColor(x, y).lightness() - back.lightness()) > 60
            for x in range(image.width())
        )
    ]
    last = rows[0]
    for y in rows[1:]:
        if y != last + 1:
            break
        last = y
    return (rows[0] + last + 1) / 2 / image.devicePixelRatio()


class LeadIconTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        # The offscreen platform has no fonts at all on the Windows runner:
        # empty boxes would be measured instead of letters.
        quest_theme.apply_app_font("zh_CN")

    def _row(self, words: str, height: int | None = None):
        holder = QWidget()
        self.addCleanup(holder.close)
        row = hbox(holder, (0, 0, 0, 0), 8)
        text = Text(words, "sub", wrap=True)
        icon = LeadIcon("circle-alert", 16, "warn", text)
        row.addWidget(icon)
        row.addWidget(text, 1)
        holder.setStyleSheet("background: white; color: black;")
        holder.resize(300, height or max(16, row.heightForWidth(300)))
        holder.show()
        self.app.processEvents()
        return icon, text

    def _check(self, icon, text):
        above = text.mapToGlobal(text.rect().topLeft()).y()
        above -= icon.mapToGlobal(icon.rect().topLeft()).y()
        self.assertAlmostEqual(first_band(text) + above, icon.icon_top() + 8, delta=1.0)

    def test_one_line(self):
        self._check(*self._row(ONE))

    def test_many_lines_level_with_the_first(self):
        icon, text = self._row(MANY)
        self.assertGreater(text.height(), 3 * text.fontMetrics().height())
        self._check(icon, text)
        self.assertLess(icon.icon_top(), text.fontMetrics().height())

    def test_row_taller_than_the_words(self):
        self._check(*self._row(ONE, height=80))

    def test_every_notice_uses_it(self):
        card = about_page.LegalCard()
        self.addCleanup(card.close)
        self.assertEqual(2, len(card.findChildren(LeadIcon)))
        notice = WindowNotice("标题", "内容")
        self.addCleanup(notice.close)
        self.assertEqual(1, len(notice.findChildren(LeadIcon)))
        self.assertTrue(hasattr(guide_page, "LeadIcon"))


if __name__ == "__main__":
    unittest.main()
