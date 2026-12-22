"""A yes / no question over the tool (游戏还没开, 换语言, 在桌面分身跑 ...)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from src.ui.shell.floating import Floating
from src.ui.shell.widgets import Button, HeadTile, Text, hbox


class AskBox(Floating):
    """``no`` empty: only one button.  Enter answers yes, Esc no."""

    PANEL_WIDTH = 440
    MARGIN = 64
    PAD = (24, 20)

    def __init__(
        self, window: QWidget | None, title: str, text: str, yes: str, no: str = "取消",
        icon_name: str = "info",
    ):
        super().__init__(window)
        head = hbox(None, (0, 0, 0, 0), 12)
        head.addWidget(HeadTile(icon_name, 36))
        head.addWidget(Text(title, "h1", wrap=True), 1)
        self.column.addLayout(head)
        self.column.addWidget(Text(text, "sub", wrap=True))
        buttons = hbox(None, (0, 6, 0, 0), 10)
        buttons.addStretch(1)
        self.no_button = None
        if no:
            self.no_button = Button(no, "secondary", parent=self.panel, on_click=self.reject)
            buttons.addWidget(self.no_button)
        self.yes_button = Button(yes, "primary", parent=self.panel, on_click=self.accept)
        buttons.addWidget(self.yes_button)
        self.column.addLayout(buttons)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.accept()
            return
        super().keyPressEvent(event)


def ask(
    window: QWidget | None, title: str, text: str, yes: str, no: str = "取消",
    icon_name: str = "info",
) -> bool:
    return bool(AskBox(window, title, text, yes, no, icon_name).exec())
