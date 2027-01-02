"""The banner every run page opens with (Leo's 2026-12-22 design).

From the left: a big thin number, the page's title with a row of chips, the
page's picture in a column of its own (words never lie on it), then where to
run and the one start button.  A page adds a row of its own along the
banner's foot with :meth:`Hero.add_strip` (釣魚's spots).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from src.ui import text_fit
from src.ui.shell import hero_art, icons, motion, sound_watch, start_place, theme
from src.ui.shell.widgets import (
    SHADOW_MARGINS,
    Button,
    Card,
    FlowRow,
    Segmented,
    Text,
    attach_hint,
    card_body,
    hbox,
    t,
    vbox,
)
from src.utils import game_sound

ART_DIR = Path(__file__).resolve().parents[3] / "assets" / "ui" / "hero"
LAYERS = (("body", "hero_body", 1.0), ("tone", "hero_tone", 0.2), ("line", "hero_line", 1.0))
DARK_TONE = 0.42  # the shading layer is black in 深色, so it needs more of it
PIXEL_ART = ("map", "powder")  # drawn pixel by pixel, never smoothed
REVEAL_MS = 760
SMALL_CONTROL = 28  # the height of a small choice (今天's options)
TALL, LOW, FLAT = 200, 144, 128


class Figure(QWidget):
    """The page's picture: three layers coloured for 淡紫 or 深色."""

    def __init__(self, name: str, height: int, parent=None):
        super().__init__(parent)
        self._name = name
        self._masks: list[QImage] = []
        for layer, _colour, _alpha in LAYERS:
            image = QImage(str(ART_DIR / f"{name}-{layer}.png"))
            if not image.isNull():
                self._masks.append(image.convertToFormat(QImage.Format_Grayscale8))
        self._drawn: tuple[tuple, QPixmap] | None = None
        self._reveal = motion.Tween(self, self.update, REVEAL_MS, 1.0, QEasingCurve.InOutCubic)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if self.has_picture():
            share = 0.88 if name in PIXEL_ART else 1.0
            source = self._masks[0]
            high = round(height * share)
            self.setFixedSize(round(high * source.width() / source.height()), high)
        else:
            self.setFixedSize(0, height)

    def has_picture(self) -> bool:
        return len(self._masks) == len(LAYERS)

    def play(self) -> None:
        self._reveal.go(0.0, animate=False)
        self._reveal.go(1.0)

    def _picture(self) -> QPixmap:
        ratio = self.devicePixelRatioF()
        colours = tuple(theme.color(colour).rgba() for _layer, colour, _alpha in LAYERS)
        key = (self.width(), self.height(), ratio, colours)
        if self._drawn is not None and self._drawn[0] == key:
            return self._drawn[1]
        size = QSize(round(self.width() * ratio), round(self.height() * ratio))
        smooth = Qt.FastTransformation if self._name in PIXEL_ART else Qt.SmoothTransformation
        whole = QImage(size, QImage.Format_ARGB32_Premultiplied)
        whole.fill(Qt.transparent)
        painter = QPainter(whole)
        for mask, (layer, colour, alpha) in zip(self._masks, LAYERS):
            if layer == "tone" and theme.isDarkTheme():
                alpha = DARK_TONE
            tint = theme.color(colour, alpha)
            painter.drawImage(0, 0, _tinted(mask.scaled(size, Qt.IgnoreAspectRatio, smooth), tint))
        painter.end()
        picture = QPixmap.fromImage(whole)
        picture.setDevicePixelRatio(ratio)
        self._drawn = (key, picture)
        return picture

    def paintEvent(self, _event):
        if not self.has_picture():
            return
        painter = QPainter(self)
        shown = float(self._reveal.value)
        if shown < 1.0:
            painter.setClipRect(QRectF(0, 0, self.width() * shown, self.height()))
        painter.drawPixmap(QPointF(0, 0), self._picture())


def _tinted(mask: QImage, colour: QColor) -> QImage:
    """``colour`` as strong as ``mask`` is bright at each pixel."""
    layer = QImage(mask.size(), QImage.Format_ARGB32_Premultiplied)
    layer.fill(colour)
    size, line = (mask.width(), mask.height()), mask.bytesPerLine()
    alpha = QImage(mask.constBits(), *size, line, QImage.Format_Alpha8)
    painter = QPainter(layer)
    painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    painter.drawImage(0, 0, alpha)
    painter.end()
    return layer


class BigNumber(QWidget):
    """The banner's big thin number; a new value rolls in digit by digit."""

    def __init__(self, size: int = 68, parent=None):
        super().__init__(parent)
        self._size = size
        self._text = ""
        self._old = ""
        self._of = ""
        self._roll = motion.Tween(self, self.update, 420, 1.0)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set_value(self, value, of: str = "") -> None:
        """``of``: the small part after it (「/ 31」)."""
        text = str(value)
        if (text, of) == (self._text, self._of):
            return
        self._old, self._text, self._of = self._text, text, of
        self.updateGeometry()
        self._roll.go(0.0, animate=False)
        self._roll.go(1.0)

    def text(self) -> str:
        return self._text

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(self._size)
        return theme.thin(font)

    def _small_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(round(self._size * 0.38))
        return theme.thin(font)

    def _cells(self, metrics: QFontMetrics) -> list[int]:
        """How wide each character's place is: one width for every digit, so
        that they roll in place; a comma only takes its own."""
        digit = max(metrics.horizontalAdvance(char) for char in "0123456789")
        return [metrics.horizontalAdvance(char) if char == "," else digit for char in self._text]

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self._font())
        width = sum(self._cells(metrics))
        if self._of:
            width += 10 + QFontMetrics(self._small_font()).horizontalAdvance(self._of)
        return QSize(width + 4, round(self._size * 0.95))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = self._font()
        metrics = QFontMetrics(font)
        base = (self.height() + metrics.capHeight()) / 2
        painter.setFont(font)
        painter.setPen(theme.color("ink"))
        rolled = float(self._roll.value)
        old = self._old.rjust(len(self._text))[-len(self._text) :] if self._text else ""
        left = 0
        for index, (digit, step) in enumerate(zip(self._text, self._cells(metrics))):
            x = left + (step - metrics.horizontalAdvance(digit)) / 2
            before = left + (step - metrics.horizontalAdvance(old[index])) / 2
            left += step
            if rolled >= 1.0 or old[index] == digit:
                painter.drawText(QPointF(x, base), digit)
                continue
            painter.drawText(QPointF(x, base + self.height() * (1.0 - rolled)), digit)
            painter.drawText(QPointF(before, base - self.height() * rolled), old[index])
        if self._of:
            painter.setFont(self._small_font())
            painter.setPen(theme.color("ink3"))
            painter.drawText(QPointF(left + 10, base), self._of)


class ChipButton(QAbstractButton):
    """A small box with an icon and a few words on the banner.

    A plain one only tells something; one that can be pressed lights up under
    the mouse, and a checkable one is white with violet words while on.
    """

    HEIGHT = 30

    def __init__(
        self,
        text: str = "",
        icon_name: str = "",
        on_click: Callable | None = None,
        hint: str = "",
        checkable: bool = False,
        solid: bool = False,
        small: bool = False,
        parent=None,
    ):
        """``solid``: on a white card: a grey box, filled violet while on."""
        super().__init__(parent)
        self._icon = icon_name
        self._solid = solid
        self._small = small
        self._live = on_click is not None or checkable
        self._lit = False
        self.setCheckable(checkable)
        self.setText(t(text))
        self.setFocusPolicy(Qt.NoFocus)
        if self._live:
            self.setCursor(Qt.PointingHandCursor)
        if on_click is not None:
            self.clicked.connect(lambda *_: on_click())
        self._hover = motion.HoverFade(self, self.update)
        self._on = motion.Tween(self, self.update, 180, 0.0)
        self.toggled.connect(lambda on: self._on.go(1.0 if on else 0.0))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_hint(hint)

    def set_hint(self, hint: str) -> None:
        attach_hint(self, t(hint) if hint else "")

    def set_text(self, text: str) -> None:
        text = t(text)
        if text != self.text():
            self.setText(text)
            self.updateGeometry()

    def set_icon(self, name: str) -> None:
        if name != self._icon:
            self._icon = name
            self.update()

    def set_lit(self, on: bool) -> None:
        """Drawn as on without being a switch (「定时 21:00」 while one is set)."""
        if on != self._lit:
            self._lit = on
            self._on.go(1.0 if on or self.isChecked() else 0.0)

    def set_checked_quietly(self, on: bool) -> None:
        if self.isChecked() != on:
            self.blockSignals(True)
            self.setChecked(on)
            self.blockSignals(False)
            self._on.go(1.0 if on else 0.0, animate=False)

    def _font(self) -> QFont:
        font = theme.body_font(self.font())
        font.setPixelSize(theme.size("text_sm" if self._small else "text_md"))
        return font

    def sizeHint(self) -> QSize:
        width = QFontMetrics(self._font()).horizontalAdvance(self.text())
        icon = 14 + (7 if self.text() else 0) if self._icon else 0
        if self._small:
            return QSize(width + icon + 20, SMALL_CONTROL)
        return QSize(width + icon + 24, theme.size("control_md") if self._solid else self.HEIGHT)

    def minimumSizeHint(self) -> QSize:
        """Long words (the last result) are cut short in a narrow window."""
        size = self.sizeHint()
        return QSize(min(size.width(), 150), size.height())

    def paintEvent(self, _event):
        from src.ui.shell.widgets import mix

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = float(self._on.value)
        hover = float(self._hover.value) if self._live and self.isEnabled() else 0.0
        if self._solid:
            ground = mix(theme.color("well"), theme.color("well2"), 0.5 * hover)
            ground = mix(ground, theme.color("primary"), on)
            ink = mix(theme.color("ink2"), theme.color("on_primary"), on)
        else:
            ground = mix(theme.color("glass"), theme.color("card"), max(on, hover))
            ink = mix(theme.color("ink2"), theme.color("tag_ink"), max(on, hover))
        if not self.isEnabled():
            ink = theme.color("ink3")
        painter.setPen(Qt.NoPen)
        painter.setBrush(ground)
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)
        # Icon and words together in the middle (Leo 2026-12-22 「確保框裡面的字都置中」).
        spare = self.width() - self.sizeHint().width()
        x = (10.0 if self._small else 12.0) + max(0.0, spare / 2)
        if self._icon:
            box = QRectF(x, (self.height() - 14) / 2, 14, 14)
            icons.paint(painter, box, self._icon, ink, 2.0)
            x += 14 + (7 if self.text() else 0)
        painter.setPen(ink)
        painter.setFont(self._font())
        words = QRectF(x, 0, self.width() - x, self.height())
        shown = self.text()
        if self.width() < self.sizeHint().width():
            room = int(words.width()) - 10
            shown = painter.fontMetrics().elidedText(shown, Qt.ElideRight, room)
        text_fit.draw(painter, words, Qt.AlignVCenter | Qt.AlignLeft, shown)


class SoundButton(QAbstractButton):
    """One loudspeaker like the one at the right of Windows' taskbar: a press
    mutes the game at once, the next gives the sound back (Leo 2026-12-30
    「點擊有動效的這種 比較不占位置」「點擊就生效」「顏色 圖標有區隔就好」).

    Violet with waves: sound.  Red with a cross: muted.  On a press the waves
    go back into the loudspeaker and the cross is drawn, or the other way.
    """

    SIDE = 36  # as high as the choice of place beside it
    ICON = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(self.SIDE, self.SIDE)
        self._hover = motion.HoverFade(self, self.update)
        self._muted = motion.Tween(self, self.update, 320, 0.0)
        self._press = motion.Tween(self, self.update, 260, 0.0, QEasingCurve.OutBack)
        self.pressed.connect(lambda: self._press.go(1.0))
        self.released.connect(lambda: self._press.go(0.0))
        self.clicked.connect(lambda on: sound_watch.set_muted(on, always=True))
        sound_watch.changes.changed.connect(self._show)
        self._show(game_sound.enabled())

    def _show(self, on: bool) -> None:
        self.setChecked(on)
        self._muted.go(1.0 if on else 0.0)
        attach_hint(self, t("已静音，点一下恢复声音" if on else "点一下游戏马上静音"))

    def showEvent(self, event):
        # The tool in 桌面分身 shares the setting and may have changed it.
        self._show(game_sound.enabled())
        super().showEvent(event)

    def paintEvent(self, _event):
        from src.ui.shell.widgets import mix

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        muted, hover = float(self._muted.value), float(self._hover.value)
        ground = mix(theme.color("glass"), theme.color("card"), hover)
        ground = mix(ground, theme.color("bad_soft"), muted)
        ink = mix(theme.color("tag_ink"), theme.color("bad"), muted)
        painter.setPen(Qt.NoPen)
        painter.setBrush(ground)
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)
        # The lines of the icons volume-2 and volume-x, on their 24 px square.
        size = self.ICON / 24 * (1.0 - 0.14 * float(self._press.value) + 0.06 * hover)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(size, size)
        painter.translate(-12, -12)
        painter.setPen(QPen(ink, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(_loudspeaker())
        # First half: the outer wave goes, then the inner one; second half: one
        # line of the cross, then the other.
        for middle, radius, half, gone in ((12.0, 5.0, 37.0, 0.25), (13.0, 9.0, 45.0, 0.0)):
            left = 1.0 - _part(muted, gone, gone + 0.25)
            if left > 0:
                box = QRectF(middle - radius, 12 - radius, 2 * radius, 2 * radius)
                painter.drawArc(box, round(-half * left * 16), round(2 * half * left * 16))
        for start, end, begins in (((16.5, 9.5), (21.5, 14.5), 0.5), ((21.5, 9.5), (16.5, 14.5), 0.75)):
            drawn = _part(muted, begins, begins + 0.25)
            if drawn > 0:
                first, last = QPointF(*start), QPointF(*end)
                painter.drawLine(first, first + (last - first) * drawn)


def _part(value: float, begin: float, end: float) -> float:
    return min(1.0, max(0.0, (value - begin) / (end - begin)))


def _loudspeaker() -> QPainterPath:
    path = QPainterPath(QPointF(11, 5))
    path.lineTo(6, 8.4)
    path.lineTo(3, 8.4)
    path.quadTo(2, 8.4, 2, 9.4)
    path.lineTo(2, 14.6)
    path.quadTo(2, 15.6, 3, 15.6)
    path.lineTo(6, 15.6)
    path.lineTo(11, 19)
    path.closeSubpath()
    return path


class StartBox(QWidget):
    """「这台桌面 | 桌面分身」 and the game's sound over the page's one start button.

    ``here`` and ``clone`` are what a press does in each place; the place is
    shared by every page (:mod:`start_place`).  A page without a clone run
    leaves ``clone`` out.
    """

    place_changed = Signal(str)

    def __init__(
        self,
        text: str,
        here: Callable[[], None],
        clone: Callable[[], None] | None = None,
        icon_name: str = "play",
        parent=None,
    ):
        super().__init__(parent)
        self._here, self._clone = here, clone
        column = vbox(self, (0, 0, 0, 0), 8)
        over = hbox(None, (0, 0, 0, 0), 6)
        self.where: Segmented | None = None
        if clone is not None:
            self.where = Segmented(
                (start_place.HERE, start_place.CLONE),
                start_place.place(),
                stretch=True,
                icon_names={start_place.HERE: "mouse", start_place.CLONE: "monitor"},
            )
            attach_hint(self.where.button(start_place.HERE), t("执行时请别动键盘和鼠标"))
            attach_hint(
                self.where.button(start_place.CLONE),
                t("纯后台执行：游戏在独立的分身窗口里跑，缩小也照跑；你照常用电脑，鼠标键盘不会被抢"),
            )
            self.where.changed.connect(start_place.set_place)
            start_place.changes.changed.connect(self._place_changed)
            self.where.setVisible(start_place.available())
            over.addWidget(self.where, 1)
        over.addStretch(0)  # keeps the loudspeaker on the right when it is alone
        self.sound = SoundButton()
        over.addWidget(self.sound)
        column.addLayout(over)
        self.button = Button(text, "primary", icon_name, on_click=self.press)
        self.button.setProperty("tall", "xl")
        self.button.setMinimumWidth(200)
        self.button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        column.addWidget(self.button)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def add(self, widget: QWidget) -> QWidget:
        self.layout().addWidget(widget)
        return widget

    def in_clone(self) -> bool:
        return self._clone is not None and start_place.in_clone()

    def press(self) -> None:
        (self._clone if self.in_clone() else self._here)()

    def _place_changed(self, place: str) -> None:
        if self.where is not None:
            self.where.set_value(place)
        self.place_changed.emit(place)

    def set_busy(self, busy: bool) -> None:
        """While a run goes there is nothing to choose."""
        if self.where is not None:
            self.where.setVisible(start_place.available() and not busy)


class Hero(Card):
    """See the module's text.  ``art`` names the drawing and the picture."""

    FOOT_LIFT = 22  # how much the words make room for a foot

    def __init__(
        self, title: str, art: str = "", height: int = TALL, lead: int = 0, parent=None
    ):
        """``lead``: how far the words may reach over the picture's left edge
        (its empty part), so that a big picture leaves them their one line."""
        super().__init__(parent, corner=float(theme.shape("hero")))
        self._art = art
        self._ground: tuple[tuple, QPixmap] | None = None
        self._reveal = motion.Tween(self, self.update, REVEAL_MS, 1.0, QEasingCurve.InOutCubic)
        # The picture before a change (another lake) fades out over the new one.
        self._before: QPixmap | None = None
        self._change = motion.Tween(self, self.update, 450, 1.0)
        whole = vbox(self, (0, 0, 0, 0), 0)
        self.top = QWidget(self)
        self.top.setMinimumHeight(height)
        row = hbox(self.top, (24, 0, 22, 0), 20)
        self.number = BigNumber()
        self.number.hide()
        row.addWidget(self.number, 0, Qt.AlignVCenter)
        self.words = vbox(None, (0, 12, 0, 12), 9)
        self.words.addStretch(1)
        self.title = Text(title, "h1", wrap=True)
        self.words.addWidget(self.title)
        self.chips = FlowRow(6)
        self.words.addWidget(self.chips)
        self.words.addStretch(1)
        row.addLayout(self.words, 1)
        self.figure = Figure(art, height, self.top)
        self._lead = lead if self.figure.has_picture() else 0
        self._room = QWidget(self.top)  # the picture's place between words and button
        self._room.setFixedWidth(max(0, self.figure.width() - self._lead))
        self._room.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._room.installEventFilter(self)
        row.addWidget(self._room)
        self.figure.lower()
        self.side = vbox(None, (0, 12, 0, 12), 8)
        row.addLayout(self.side)
        row.setAlignment(self.side, Qt.AlignVCenter)
        self.top.installEventFilter(self)
        whole.addWidget(self.top)
        self.strip: QWidget | None = None
        self.foot: QWidget | None = None
        self.start: StartBox | None = None

    # ------------------------------------------------------------ parts

    def set_title(self, text: str) -> None:
        self.title.set_text(text)

    def set_number(self, value, of: str = "") -> None:
        """The big number; None hides it."""
        self.number.setVisible(value is not None)
        if value is not None:
            self.number.set_value(value, of)

    def add_chip(self, chip: QWidget) -> QWidget:
        self.chips.add(chip)
        return chip

    def set_start(self, box: StartBox) -> StartBox:
        """The page's start button."""
        self.start = box
        self.side.addWidget(box)
        return box

    def add_strip(self, margins=(24, 12, 24, 14), spacing: int = 11):
        """A row along the banner's foot; returns its column layout."""
        self.strip = QWidget(self)
        self.layout().addWidget(self.strip)
        return vbox(self.strip, margins, spacing)

    def set_foot(self, widget: QWidget) -> QWidget:
        """A thin row along the banner's lower edge, over the picture (今天's
        cells; Leo 2026-12-22 「首頁我比較喜歡 上面這樣的設」)."""
        self.foot = widget
        widget.setParent(self.top)
        self.top.layout().setContentsMargins(24, 0, 22, self.FOOT_LIFT)
        self._place_figure()
        return widget

    def eventFilter(self, watched, event):
        # The foot is as wide as ``top``, which a layout may widen without
        # moving the picture's place.
        if watched in (self._room, self.top) and event.type() in (QEvent.Move, QEvent.Resize):
            self._place_figure()
        return super().eventFilter(watched, event)

    def _place_figure(self) -> None:
        high = self.top.height()
        right = self._room.geometry().right() + 1
        self.figure.move(right - self.figure.width(), high - self.figure.height())
        if self.foot is not None:
            tall = self.foot.minimumHeight()
            self.foot.setGeometry(24, high - tall - 13, max(0, self.top.width() - 48), tall)
            self.foot.raise_()

    # ------------------------------------------------------------ drawing

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_figure()
        if not event.spontaneous():
            self._reveal.go(0.0, animate=False)
            self._reveal.go(1.0)
            self.figure.play()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_figure()

    def _fit_figure(self) -> None:
        """A narrow window keeps the words and the button and drops the picture."""
        need = 24 + 22 + 60 + self._room.maximumWidth() + 250
        if not self.number.isHidden():
            need += self.number.sizeHint().width() + 20
        if self.start is not None:
            need += self.start.sizeHint().width()
        room = self.width() - SHADOW_MARGINS[0] - SHADOW_MARGINS[2]
        shown = self.figure.has_picture() and room >= need
        self.figure.setVisible(shown)
        self._room.setVisible(shown)

    def _banner(self) -> QRectF:
        return card_body(QRectF(self.rect()))

    def _shape(self, box: QRectF) -> QPainterPath:
        corner = float(theme.shape("hero"))
        path = QPainterPath()
        path.addRoundedRect(box, corner, corner)
        return path

    def paint_ground(self, painter: QPainter, box: QRectF) -> None:
        """The banner's colour and drawing (釣魚 shows the lake instead)."""
        painter.fillRect(box, theme.color("hero"))
        hero_art.paint(painter, box, self._art)

    def ground_key(self) -> tuple:
        return ()

    def change_ground(self) -> None:
        """Call when :meth:`ground_key` has changed: the old picture fades out."""
        self._before = self._ground[1] if self._ground is not None else None
        self._change.go(0.0, animate=False)
        self._change.go(1.0)

    def _ground_picture(self, size: QSize) -> QPixmap:
        ratio = self.devicePixelRatioF()
        key = (size.width(), size.height(), ratio, theme.color("hero").rgba(), self.ground_key())
        if self._ground is not None and self._ground[0] == key:
            return self._ground[1]
        picture = QPixmap(round(size.width() * ratio), round(size.height() * ratio))
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        self.paint_ground(painter, QRectF(0, 0, size.width(), size.height()))
        painter.end()
        self._ground = (key, picture)
        return picture

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = self._banner()
        path = self._shape(box)
        painter.fillPath(path, theme.color("hero"))
        shown = float(self._reveal.value)
        painter.setClipPath(path)
        if shown < 1.0:
            wide = QRectF(box.left(), box.top(), box.width() * shown, box.height())
            painter.setClipRect(wide, Qt.IntersectClip)
        painter.drawPixmap(box.topLeft(), self._ground_picture(box.size().toSize()))
        gone = 1.0 - float(self._change.value)
        if gone > 0 and self._before is not None:
            painter.setOpacity(gone)
            painter.drawPixmap(box.topLeft(), self._before)
