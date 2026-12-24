"""A notice that stays until the player closes it, above the page.

qfluentwidgets' InfoBar floats over the page: fine for a few seconds, but one
that stays hid what is under it, on every page: 今天's headline, 回报问题's
title and explanation, the version number in 设置 (2026-12-22).  This one has
its own row between the title bar and the page, which moves down for it.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QBoxLayout, QWidget

from src.ui.shell import icons, theme
from src.ui.shell.widgets import Alert, MiniButton, Text, hbox, vbox

# The page's own margins (Page), so the notice lines up with its cards.
MARGINS = (28, 0, 28, 8)
ICON = 18


class _Mark(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(ICON, ICON)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        icons.paint(painter, QRectF(self.rect()), "circle-alert", theme.color("warn"), 2.0)


class WindowNotice(QWidget):
    """``title`` and ``text`` are shown as they come (already translated)."""

    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.box = Alert("warn")
        row = hbox(self.box, (14, 10, 10, 10), 10)
        row.addWidget(_Mark(), 0, Qt.AlignTop)
        column = vbox(None, (0, 0, 0, 0), 2)
        self.heading = Text(title, "h3", wrap=True)
        self.body = Text(text, "sub", wrap=True)
        column.addWidget(self.heading)
        column.addWidget(self.body)
        row.addLayout(column, 1)
        self.close_button = MiniButton("x", "关闭", self.close, 26, "ink2")
        row.addWidget(self.close_button, 0, Qt.AlignTop)
        vbox(self, MARGINS).addWidget(self.box)
        theme.on_theme_changed(self, self.apply_style)
        self.apply_style()

    def apply_style(self) -> None:
        self.setStyleSheet(theme.style_sheet())


def show_above_page(window, title: str, text: str) -> WindowNotice:
    """Put a notice in ``window`` between its title bar and the page."""
    notice = WindowNotice(title, text)
    # ok's window (FluentWindow) holds the page stack alone in this layout.
    window.widgetLayout.setDirection(QBoxLayout.Direction.TopToBottom)
    window.widgetLayout.insertWidget(0, notice)
    return notice
