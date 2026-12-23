"""The picture in front of a preset's name, chosen on the 推剧情 page.

Leo 2026-12-16 「預設隊伍前面會有自定圖示…可以讓程式和遊戲裡面的圖示一樣。這個可以讓用戶設定」:
the same 21 pictures × 6 colours as the game's 「設定預設資訊」
(main_story/preset_icons.py), laid out like it: six a row, the colours
below.  The pictures sit on the game's dark tile so the white one shows on
a light page too.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QWidget

from src.tasks.main_story import preset_icons
from src.ui.shell import theme
from src.ui.shell.floating import Panel
from src.ui.shell.widgets import Button, Text, attach_hint, hbox, t, tf, vbox

TILE = QColor(58, 61, 65)  # the game's name bar behind the picture
COLUMNS = 6  # as the game's picker


@lru_cache(maxsize=256)
def _tinted(number: int, color: str, side: int) -> QPixmap:
    mask = QImage(str(preset_icons.icon_path(number)))
    pixmap = QPixmap(side, side)
    pixmap.fill(Qt.transparent)
    if mask.isNull():
        return pixmap
    mask = mask.convertToFormat(QImage.Format_Grayscale8)
    red, green, blue = preset_icons.COLORS.get(color or "white", (255, 255, 255))
    glyph = QImage(mask.size(), QImage.Format_ARGB32)
    glyph.fill(QColor(red, green, blue))
    glyph.setAlphaChannel(mask)
    scaled = glyph.scaled(QSize(side, side), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter = QPainter(pixmap)
    painter.drawImage((side - scaled.width()) // 2, (side - scaled.height()) // 2, scaled)
    painter.end()
    return pixmap


def glyph_pixmap(number: int, color: str = "", side: int = 24) -> QPixmap:
    return _tinted(int(number), color or "white", int(side))


def describe(number: int, color: str) -> str:
    """「不看图示」 / 「图示 5 · 蓝」 / 「图示 5 · 任何颜色」 for the card."""
    if not number:
        return t("不看图示")
    if color:
        return tf("图示 {n} · {color}", n=number, color=t(preset_icons.COLOR_WORDS[color]))
    return tf("图示 {n} · 任何颜色", n=number)


class IconTile(QWidget):
    """One picture on the game's dark tile; a ring when it is the chosen one."""

    def __init__(
        self,
        number: int,
        color: str = "",
        side: int = 40,
        on_click: Callable[[], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.number, self.color = number, color
        self.current = False
        self._on_click = on_click
        self.setFixedSize(side, side)
        if on_click is not None:
            self.setCursor(Qt.PointingHandCursor)

    def set_icon(self, number: int, color: str) -> None:
        self.number, self.color = number, color
        self.update()

    def set_current(self, current: bool) -> None:
        self.current = current
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.setPen(QPen(theme.color("primary"), 3) if self.current else Qt.NoPen)
        painter.setBrush(TILE)
        painter.drawRoundedRect(box, 8, 8)
        side = int(self.width() * 0.62)
        if self.number:
            painter.drawPixmap(
                (self.width() - side) // 2,
                (self.height() - side) // 2,
                glyph_pixmap(self.number, self.color, side),
            )
        else:
            painter.setPen(QColor(150, 154, 160))
            painter.drawText(self.rect(), Qt.AlignCenter, "—")
        painter.end()

    def mouseReleaseEvent(self, event):
        if self._on_click is not None and self.rect().contains(event.position().toPoint()):
            self._on_click()
        super().mouseReleaseEvent(event)


class ColorDot(QWidget):
    """One of the six colours (or 「任何颜色」 when color is "")."""

    def __init__(self, color: str, on_click: Callable[[], None], parent=None):
        super().__init__(parent)
        self.color = color
        self.current = False
        self._on_click = on_click
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        attach_hint(self, t(preset_icons.COLOR_WORDS[color]) if color else t("任何颜色"))

    def set_current(self, current: bool) -> None:
        self.current = current
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ring = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if self.current:
            painter.setPen(QPen(theme.color("primary"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(ring)
        dot = ring.adjusted(4, 4, -4, -4)
        painter.setPen(QColor(120, 124, 130) if not self.color else Qt.NoPen)
        if self.color:
            painter.setBrush(QColor(*preset_icons.COLORS[self.color]))
            if self.color == "white":
                painter.setPen(QColor(160, 164, 170))
        else:
            painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(dot)
        if not self.color:
            painter.drawLine(dot.bottomLeft() + QPoint(3, -3), dot.topRight() + QPoint(-3, 3))
        painter.end()

    def mouseReleaseEvent(self, event):
        if self.rect().contains(event.position().toPoint()):
            self._on_click()
        super().mouseReleaseEvent(event)


class IconPicker(QWidget):
    """A pop-up like the game's 「設定預設資訊」: 21 pictures, the colours, and
    「不看图示」.  Each pick is saved through on_pick(number, color) at once."""

    def __init__(
        self, number: int, color: str, on_pick: Callable[[int, str], None], window: QWidget
    ):
        super().__init__(window, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(theme.style_sheet())
        self.number, self.color = number, color
        self._on_pick = on_pick
        self.panel = Panel(self)
        pad = Panel.SHADOW
        column = vbox(self.panel, (pad + 16, pad - 6 + 14, pad + 16, pad + 6 + 14), 10)
        column.addWidget(Text("游戏里这组名字前面的图示", "h3"))
        column.addWidget(Text("在游戏的预设阵形按名字右边的铅笔可以看到和改", "muted", wrap=True))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tiles: list[IconTile] = []
        for number_ in range(1, preset_icons.ICON_COUNT + 1):
            tile = IconTile(number_, "", 44, lambda n=number_: self._pick_icon(n))
            grid.addWidget(tile, (number_ - 1) // COLUMNS, (number_ - 1) % COLUMNS)
            self.tiles.append(tile)
        column.addLayout(grid)
        colours = hbox(None, (0, 4, 0, 0), 6)
        colours.addWidget(Text("颜色", "muted"), 0, Qt.AlignVCenter)
        self.dots = [
            ColorDot(name, lambda c=name: self._pick_color(c))
            for name in ("", *preset_icons.COLORS)
        ]
        for dot in self.dots:
            colours.addWidget(dot, 0, Qt.AlignVCenter)
        colours.addStretch(1)
        column.addLayout(colours)
        buttons = hbox(None, (0, 4, 0, 0), 8)
        buttons.addWidget(Button("不看图示", "secondary", on_click=self._clear))
        buttons.addStretch(1)
        buttons.addWidget(Button("好了", "primary", on_click=self.close))
        column.addLayout(buttons)
        self._mark()
        self.panel.adjustSize()
        self.resize(self.panel.sizeHint())
        self.panel.resize(self.size())

    def _mark(self) -> None:
        for tile in self.tiles:
            tile.set_icon(tile.number, self.color)
            tile.set_current(tile.number == self.number)
        for dot in self.dots:
            dot.set_current(bool(self.number) and dot.color == self.color)

    def _save(self) -> None:
        self._mark()
        self._on_pick(self.number, self.color if self.number else "")

    def _pick_icon(self, number: int) -> None:
        self.number = number
        self._save()

    def _pick_color(self, color: str) -> None:
        self.number = self.number or 1  # a colour alone: the game's default flag
        self.color = color
        self._save()

    def _clear(self) -> None:
        self.number, self.color = 0, ""
        self._save()
        self.close()

    def show_below(self, anchor: QWidget) -> None:
        """Under ``anchor``; over it where the screen ends too soon (2K
        2026-12-23: 「好了」 was under the task bar), and never off the screen."""
        point = anchor.mapToGlobal(QPoint(0, anchor.height()))
        x, y = point.x() - Panel.SHADOW, point.y() - Panel.SHADOW + 10
        at = QGuiApplication.screenAt(point) or anchor.screen()
        if at is not None:
            room = at.availableGeometry()
            if y + self.height() - Panel.SHADOW > room.bottom():
                above = anchor.mapToGlobal(QPoint(0, 0)).y() - 10 - self.height() + Panel.SHADOW
                y = above if above + Panel.SHADOW >= room.top() else (
                    room.bottom() - self.height() + Panel.SHADOW
                )
            x = max(room.left() - Panel.SHADOW, min(x, room.right() - self.width() + Panel.SHADOW))
        self.move(x, y)
        self.show()
