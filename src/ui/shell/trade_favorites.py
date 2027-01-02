"""跑商's 收藏清单: a chart of which shop goods to favourite, for the player to
copy into the game (Leo 2026-11-13: 「只是讓玩家去看而已」).

The 买 card shows one row; pressed, a window that can be dragged opens with
every shop cartridge drawn as a grid of cells, four to a row as in the game's
shop.  A violet cell is a product to favourite.  Nothing here
is clickable but the row: the tool buys whatever is favourited in the game.
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QWidget
from qfluentwidgets import ScrollArea

from src.tasks.map_trade.data import (
    SHOP_PRODUCT_COUNTS,
    SHOP_SPARE_FAVORITE_POINTS,
    SHOP_UNFAVORITED_POINTS,
)
from src.ui import text_fit
from src.ui.shell import data, icons, motion, theme
from src.ui.shell.floating import Shade
from src.ui.shell.widgets import (
    Button,
    Card,
    HeadTile,
    IconLabel,
    MiniButton,
    Picture,
    Text,
    attach_hint,
    draw_fitted,
    hbox,
    mix,
    t,
    vbox,
)

COLUMNS = 4  # the shop lists its goods four to a row
# The chart's columns, as on the chart players pass around: 剧情卡带 in three
# columns, then 角色卡带 and 活动卡带.  (kind word, cartridge codes)
KINDS = {"S": "剧情卡", "R": "角色卡", "E": "活动卡"}
SHEET = (
    tuple(f"S{n}" for n in range(1, 8)),
    tuple(f"S{n}" for n in range(8, 14)),
    tuple(f"S{n}" for n in range(14, 20)),
    tuple(code for code in SHOP_PRODUCT_COUNTS if code.startswith("R")),
    tuple(code for code in SHOP_PRODUCT_COUNTS if code.startswith("E")),
)


# Leo 2027-01-02 「收藏清單多一個說明:請砍價進入商店，否則格子會對不上」.
BARGAIN_FIRST_NOTE = "请用「砍价」进入商店，否则格子会对不上"
SPARE_FAVORITES_NOTE = "斜线格是高价的蘑菇、虾、袋装鸡胸肉，做完料理还剩很多时可以取消收藏"
# Leo's video on the 2026-11-19 跑商 changes (Leo 2026-11-19 「收藏清單 加個
# 超連結連到我的新影片」).  Opens in the player's browser; nothing is fetched.
TRADE_VIDEO_URL = "https://www.bilibili.com/video/BV1qQst6BE4e/"
TRADE_VIDEO_LABEL = "看视频"


def open_trade_video() -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl(TRADE_VIDEO_URL))


def chart_cells(code: str) -> list[bool]:
    """One flag per product of the cartridge, in shop order: favourite it or not."""
    skipped = SHOP_UNFAVORITED_POINTS.get(code, frozenset())
    return [slot not in skipped for slot in range(1, SHOP_PRODUCT_COUNTS.get(code, 0) + 1)]


def chart_spare(code: str) -> frozenset[int]:
    """Indexes (from 0) of favourited goods that may be dropped (striped)."""
    return frozenset(slot - 1 for slot in SHOP_SPARE_FAVORITE_POINTS.get(code, ()))


def chart_label(code: str) -> str:
    return f"{t(KINDS[code[0]])} {code[1:]}"


def _paint_cell(painter: QPainter, rect: QRectF, lit: bool, spare: bool = False) -> None:
    """A plain square: violet = favourite it, empty = leave it (Leo 2026-11-13:
    「不要用星星 用紫色格子就好」, no rounded cards).  Violet diagonal stripes =
    may be dropped once there is plenty (Leo 2026-11-19 「用斜紫線標註」)."""
    painter.setPen(QPen(theme.color("ink3"), 1))
    painter.setBrush(theme.color("primary") if lit and not spare else theme.color("card"))
    painter.drawRect(rect)
    if not spare:
        return
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setClipRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
    painter.setPen(QPen(theme.color("primary"), 2.0))
    step = 4.0
    offset = -rect.height()
    while offset < rect.width():
        painter.drawLine(
            QPointF(rect.left() + offset, rect.bottom()),
            QPointF(rect.left() + offset + rect.height(), rect.top()),
        )
        offset += step
    painter.restore()


class ExpandMark(QWidget):
    """The arrows at the end of the 收藏清单 row.  A ring pulses around them
    until the chart has been opened once (Leo 2026-11-13: 「要做個圖示提醒用戶
    展開」)."""

    SIDE = 34

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIDE, self.SIDE)
        self._pulse = QVariantAnimation(self)
        self._pulse.setStartValue(0.0)
        self._pulse.setEndValue(1.0)
        self._pulse.setDuration(1800)
        self._pulse.setEasingCurve(QEasingCurve.OutCubic)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(lambda _value: self.update())
        self._reminding = True

    def seen(self) -> None:
        self._reminding = False
        self._pulse.stop()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self._reminding:
            self._pulse.start()

    def hideEvent(self, event):
        self._pulse.stop()
        super().hideEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        middle = QRectF(self.rect()).center()
        if self._reminding and self._pulse.state() == QVariantAnimation.Running:
            beat = float(self._pulse.currentValue() or 0.0)
            reach = 9 + 7 * beat
            painter.setPen(QPen(theme.color("primary", 0.7 * (1.0 - beat)), 2))
            painter.drawEllipse(middle, reach, reach)
        icon = QRectF(middle.x() - 8, middle.y() - 8, 16, 16)
        icons.paint(painter, icon, "maximize-2", theme.color("ink2"), 2.0)


class Shelf(QWidget):
    """A row of the 买 card that opens something: a picture, two lines and a
    mark at the end.  The whole row is the button."""

    clicked = Signal()

    def __init__(self, picture: QWidget, title: str, sub: str, mark: QWidget, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.hover = motion.HoverFade(self, self.update)
        self._on = motion.Tween(self, self.update, 180, 0.0)
        row = hbox(self, (12, 8, 8, 8), 12)
        row.addWidget(picture)
        texts = vbox(None, (0, 0, 0, 0), 1)
        texts.addStretch(1)  # the row can be taller than its two lines
        texts.addWidget(Text(title, "h3", elide=True))
        texts.addWidget(Text(sub, "muted", elide=True))
        texts.addStretch(1)
        row.addLayout(texts, 1)
        row.addWidget(mark)

    def set_open(self, on: bool) -> None:
        self._on.go(1.0 if on else 0.0)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        ground = mix(theme.color("inset"), theme.color("row_on"), float(self._on.value))
        hover = float(self.hover.value) if self.isEnabled() else 0.0
        painter.setBrush(mix(ground, theme.color("well"), hover))
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)


class FavoritesRow(Shelf):
    """收藏清单 inside the 买 card: the cartridge of the place the run trades at."""

    def __init__(self, picture: str | None, parent=None):
        shown, arrow = Picture(picture, fixed=QSize(56, 48), radius=6), ExpandMark()
        super().__init__(shown, "收藏清单", "看要收藏哪些商品", arrow, parent)
        self.picture, self.arrow = shown, arrow

    def set_picture(self, picture: str | None) -> None:
        if picture != getattr(self, "_picture_path", None):
            self._picture_path = picture
            self.picture.set_path(picture)

    def set_open(self, on: bool) -> None:
        super().set_open(on)
        if on:
            self.arrow.seen()


class CartridgeChart(QWidget):
    """One cartridge: its picture and name on the left, its goods as a grid
    of squares."""

    CELL = 13
    GAP = 8  # between the name and the grid
    PICTURE = QSize(40, 28)

    def __init__(self, code: str, label_width: int, parent=None):
        super().__init__(parent)
        self._cells = chart_cells(code)
        self._spare = chart_spare(code)
        self._label = chart_label(code)
        self._label_width = max(label_width, self.PICTURE.width())
        self._pixmap = QPixmap(data.cartridge_picture(code) or "")
        rows = max(1, math.ceil(len(self._cells) / COLUMNS))
        self.setFixedSize(
            self._label_width + self.GAP + COLUMNS * self.CELL + 1,
            max(self.PICTURE.height() + 17, rows * self.CELL + 1),
        )

    @classmethod
    def label_font(cls, base: QFont) -> QFont:
        font = QFont(base)
        font.setPixelSize(12)
        return theme.body_font(font)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        size = self.PICTURE
        if not self._pixmap.isNull():
            box = QRectF(0, 0, size.width(), size.height())
            draw_fitted(painter, box, self._pixmap, self.devicePixelRatioF())
        painter.setFont(self.label_font(self.font()))
        painter.setPen(theme.color("ink2"))
        words = QRectF(0, size.height() + 1, self._label_width, 16)
        text_fit.draw(painter, words, Qt.AlignLeft | Qt.AlignVCenter, self._label)
        left = self._label_width + self.GAP + 0.5
        for index, lit in enumerate(self._cells):
            x = left + (index % COLUMNS) * self.CELL
            y = 0.5 + (index // COLUMNS) * self.CELL
            _paint_cell(painter, QRectF(x, y, self.CELL, self.CELL), lit, index in self._spare)


class LegendCell(QWidget):
    def __init__(self, lit: bool, spare: bool = False, parent=None):
        super().__init__(parent)
        self._lit = lit
        self._spare = spare
        self.setFixedSize(15, 15)

    def paintEvent(self, _event):
        painter = QPainter(self)
        _paint_cell(painter, QRectF(0.5, 0.5, 14, 14), self._lit, self._spare)


class FavoritesWindow(Card):
    """收藏清单 as a small window over the page: dragged by its top, it stays
    while the player copies the stars into the game (Leo 2026-12-22 「收藏清單
    改成懸浮視窗」).  The tool behind it is dimmed, and a click there closes it
    (Leo 2027-01-02)."""

    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.shade = Shade(parent, self.close_now)
        self.destroyed.connect(self.shade.deleteLater)
        self.setStyleSheet(theme.style_sheet())
        theme.on_theme_changed(self, lambda: self.setStyleSheet(theme.style_sheet()))
        self._grab: QPoint | None = None
        self._moved = False
        self._shown = motion.Tween(self, self._fade, 160, 0.0)
        column = vbox(self, (18, 12, 14, 16), 9)
        self.head = QWidget()
        head = hbox(self.head, (0, 0, 0, 0), 10)
        head.addWidget(HeadTile("star"))
        head.addWidget(Text("收藏清单", "h2"))
        head.addWidget(Text("照着在游戏商店里点星星", "muted", elide=True), 1)
        for lit, spare, words in (
            (True, False, "要收藏"),
            (True, True, "有剩可取消"),
            (False, False, "不用收藏"),
        ):
            head.addWidget(LegendCell(lit, spare))
            head.addWidget(Text(words, "muted"))
        self.close_button = MiniButton("x", "关闭", self.close_now, 28, "ink2")
        head.addWidget(self.close_button)
        self.head.setCursor(Qt.SizeAllCursor)
        self.head.installEventFilter(self)
        column.addWidget(self.head)
        column.addLayout(self._note("circle-alert", BARGAIN_FIRST_NOTE))
        # Leo 2026-11-13: 「裡面也要提醒用戶把料理技能放在任一個格子上」.
        column.addLayout(self._note("chef-hat", "出发前请把料理技能放在任一个技能格上"))
        # Leo's trade sheet of 2026-11-19 (「高價的收藏可以取消掉 要列出來」):
        # these may go once the bag clearly has more than cooking needs.
        note = self._note("info", SPARE_FAVORITES_NOTE)
        self.video_button = Button(
            TRADE_VIDEO_LABEL, "secondary", "play", size="sm", on_click=open_trade_video
        )
        attach_hint(self.video_button, TRADE_VIDEO_URL)
        note.addWidget(self.video_button, 0, Qt.AlignVCenter)
        column.addLayout(note)

        metrics = QFontMetrics(CartridgeChart.label_font(self.font()))
        sheet = QWidget()
        strips = hbox(sheet, (0, 4, 0, 0), 26)
        for codes in SHEET:
            if not codes:
                continue
            width = max(metrics.horizontalAdvance(chart_label(code)) for code in codes) + 2
            charts = vbox(None, (0, 0, 0, 0), 10)
            for code in codes:
                charts.addWidget(CartridgeChart(code, width))
            charts.addStretch(1)
            strips.addLayout(charts)
        strips.addStretch(1)
        self.sheet = ScrollArea()
        self.sheet.setWidgetResizable(True)
        self.sheet.setFrameShape(QFrame.NoFrame)
        self.sheet.setWidget(sheet)
        self.sheet.enableTransparentBackground()  # the card shows through
        column.addWidget(self.sheet, 1)
        self.hide()

    @staticmethod
    def _note(icon_name: str, words: str):
        line = hbox(None, (0, 0, 0, 0), 8)
        line.addWidget(IconLabel(icon_name, 16, "tag_ink"), 0, Qt.AlignVCenter)
        line.addWidget(Text(words, "sub", wrap=True), 1)
        return line

    # ------------------------------------------------------------ open, close

    def open_now(self) -> None:
        self._fit()
        self.shade.open_now()
        self.show()
        self.raise_()
        self.setFocus()
        self._shown.go(1.0)

    def close_now(self) -> None:
        if self.isVisible():
            self.hide()
            self.shade.close_now()
            self._shown.go(0.0, animate=False)
            self.closed.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close_now()
            return
        super().keyPressEvent(event)

    def _fade(self) -> None:
        shown = float(self._shown.value)
        if shown >= 1.0 or not self.isVisible():
            self.setGraphicsEffect(None)
            return
        effect = self.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
        effect.setOpacity(shown)

    # ------------------------------------------------------------ place

    def _fit(self) -> None:
        """As big as the chart when the tool's window has the room; in the
        middle, or where the player left it."""
        room = self.parentWidget().size()
        column = self.layout()
        margins = column.contentsMargins()
        sheet = self.sheet.widget().sizeHint()
        edge = self.contentsMargins()  # the card's shadow
        beside = margins.left() + margins.right() + edge.left() + edge.right()
        width = min(max(sheet.width() + beside + 14, 640), room.width() - 24)
        above = margins.top() + margins.bottom() + edge.top() + edge.bottom()
        above += column.spacing() * (column.count() - 1)
        for index in range(column.count()):
            item = column.itemAt(index)
            if item.widget() is not self.sheet:
                tall = item.heightForWidth(width - beside) if item.hasHeightForWidth() else 0
                above += max(tall, item.sizeHint().height())
        height = min(above + sheet.height() + 6, room.height() - 60)
        self.resize(width, height)
        if not self._moved:
            self.move((room.width() - width) // 2, max(44, (room.height() - height) // 2))
        else:
            self._put(self.pos())

    def _put(self, spot: QPoint) -> None:
        room = self.parentWidget().size()
        self.move(
            max(80 - self.width(), min(room.width() - 80, spot.x())),
            max(0, min(room.height() - 60, spot.y())),
        )

    def eventFilter(self, watched, event):
        if watched is self.head:
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._grab = event.globalPosition().toPoint() - self.pos()
                self.raise_()
            elif event.type() == QEvent.MouseMove and self._grab is not None:
                self._moved = True
                self._put(event.globalPosition().toPoint() - self._grab)
            elif event.type() == QEvent.MouseButtonRelease:
                self._grab = None
        return super().eventFilter(watched, event)
