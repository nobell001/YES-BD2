"""The task list on 今天: every item of 一键完成日常 in two columns.

An item's icon is its switch (lit = 一键日常 runs it), a click on the rest of
the row opens its settings beside the list, and the small ▷ runs only that
one (Leo 2026-12-22: no column of ticks).  While a run goes the same list
shows that run's items, one after another.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from src.ui.shell import icons, motion, theme
from src.ui.shell.widgets import MiniButton, StateIcon, Text, attach_hint, hbox, mix, t

ROW_MIN, ROW_MAX = 42, 58
COLUMN_GAP = 6
# Narrower than this the two columns become one.
TWO_COLUMNS_FROM = 400
SLIDE_MS = 380


@dataclass
class Item:
    """What one row shows."""

    key: str
    name: str
    icon: str = "circle-dashed"
    included: bool = True
    # wait / run / done / skip / fail / off
    state: str = "wait"
    info: str = ""  # on the right: the time, 「40× · MAX」, 「每周」
    tone: str = ""  # "week" = violet words
    hint: str = ""  # hover note of ``info``
    note: str = ""  # why it was skipped or failed (hover note of the row)


class IconSwitch(QAbstractButton):
    """The item's icon; pressed it leaves 一键日常 or comes back."""

    SIZE = 30
    lift = 0.0

    def __init__(self, icon_name: str, parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._live = True
        self.setCheckable(True)
        self.setChecked(True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setFocusPolicy(Qt.NoFocus)
        self._hover = motion.HoverFade(self, self.update)
        self._on = motion.Tween(self, self.update, 200, 1.0)
        self.toggled.connect(lambda on: self._on.go(1.0 if on else 0.0))
        self.set_live(True)

    def set_live(self, live: bool) -> None:
        """While a run goes the icon is only a picture."""
        self._live = live
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not live)
        self.setCursor(Qt.PointingHandCursor if live else Qt.ArrowCursor)

    def set_checked_quietly(self, on: bool) -> None:
        if self.isChecked() != on:
            self.blockSignals(True)
            self.setChecked(on)
            self.blockSignals(False)
            self._on.go(1.0 if on else 0.0)
        hint = t("点一下就不跑这项") if on else t("点一下恢复，照常跑")
        if hint != getattr(self, "_hint", None):
            self._hint = hint
            attach_hint(self, hint)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = float(self._on.value)
        hover = float(self._hover.value) if self._live else 0.0
        ground = mix(theme.color("inset"), theme.color("tag"), on)
        # White on the picked row, whose own ground is the tile's colour.
        ground = mix(ground, theme.color("card"), self.lift)
        ink = mix(theme.color("ink3", 0.55), theme.color("tag_ink"), on)
        painter.setPen(Qt.NoPen)
        painter.setBrush(mix(ground, theme.color("primary"), hover))
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)
        box = QRectF((self.SIZE - 17) / 2, (self.SIZE - 17) / 2, 17, 17)
        icons.paint(painter, box, self._icon, mix(ink, theme.color("on_primary"), hover), 1.9)


class TaskRow(QWidget):
    def __init__(self, item: Item, parent=None):
        super().__init__(parent)
        self.key = item.key
        self._selected = False
        self._state = ""
        self._run_view = False
        self._hover = motion.HoverFade(self, self._hovered)
        self._pick = motion.Tween(self, self._lifted, 180, 0.0)
        self.on_pick: Callable[[str], None] | None = None
        self.setCursor(Qt.PointingHandCursor)
        row = hbox(self, (8, 0, 6, 0), 10)
        self.icon = IconSwitch(item.icon)
        row.addWidget(self.icon)
        self.name = Text(item.name, "h3", elide=True)
        row.addWidget(self.name, 1)
        self.info = Text("", "muted")
        row.addWidget(self.info)
        # One place at the end: ▷, or how the item went.
        self.end = QWidget()
        self.end.setFixedSize(26, 26)
        self.mark = StateIcon("done", 16, self.end)
        self.mark.move(5, 5)
        self.play = MiniButton("play", "只跑这项", parent=self.end)
        row.addWidget(self.end)

    def show_item(self, item: Item, selected: bool, run_view: bool, can_run: bool) -> None:
        self._run_view = run_view
        self.icon.set_live(not run_view)
        self.icon.set_checked_quietly(item.included)
        self.name.set_text(item.name)
        off = not item.included or (run_view and item.state == "wait")
        self.name.set_role("off" if off else "h3")
        self.info.set_text(item.info)
        self.info.setVisible(bool(item.info))  # its place goes to a long name
        self.info.set_role("week" if item.tone == "week" else "muted")
        if item.hint != getattr(self, "_info_hint", None):
            self._info_hint = item.hint
            attach_hint(self.info, t(item.hint) if item.hint else "")
        if item.note != getattr(self, "_note", None):
            self._note = item.note
            attach_hint(self, t(item.note) if item.note else "")
        self._state = item.state
        shown = item.state if item.state in ("done", "skip", "fail", "run") else ""
        if shown:
            self.mark.set_state(shown)
        self.play.setEnabled(can_run)
        if selected != self._selected:
            self._selected = selected
            self._pick.go(1.0 if selected else 0.0)
        self._show_end()

    def _show_end(self) -> None:
        # ▷ takes the place of the mark while the mouse is on the row.
        inside = self._selected or self.underMouse()
        play = not self._run_view and inside
        self.play.setVisible(play)
        self.mark.setVisible(not play and self._state in ("done", "skip", "fail", "run"))

    def _lifted(self) -> None:
        self.icon.lift = float(self._pick.value)
        self.icon.update()
        self.update()

    def _hovered(self) -> None:
        self._show_end()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            if self.on_pick is not None:
                self.on_pick(self.key)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        shown = max(float(self._pick.value), 0.45 * float(self._hover.value))
        if self._run_view:
            shown = max(float(self._pick.value), 0.45 * float(self._hover.value))
        if shown <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        ground = theme.color("row_on")
        ground.setAlphaF(ground.alphaF() * shown)
        painter.setBrush(ground)
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)


class TaskList(QWidget):
    """The rows, first column down, then the second."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: dict[str, TaskRow] = {}
        self._order: list[str] = []
        self._run_view = False
        self._slides: list[QPropertyAnimation] = []
        self.on_pick: Callable[[str], None] | None = None
        self.on_include: Callable[[str, bool], None] | None = None
        self.on_run: Callable[[str], None] | None = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_items(
        self, items: list[Item], selected: str | None, run_view: bool = False, can_run: bool = True
    ) -> None:
        keys = [item.key for item in items]
        if set(keys) != set(self.rows) or run_view != self._run_view:
            for row in self.rows.values():
                row.setParent(None)
                row.deleteLater()
            self.rows = {}
            for item in items:
                row = TaskRow(item, self)
                row.on_pick = lambda key: self.on_pick and self.on_pick(key)
                row.icon.toggled.connect(
                    lambda on, key=item.key: self.on_include and self.on_include(key, on)
                )
                row.play.clicked.connect(
                    lambda *_, key=item.key: self.on_run and self.on_run(key)
                )
                self.rows[item.key] = row
                row.show()
            self._order = keys
            self._run_view = run_view
            self._place(animate=False)
            self.updateGeometry()
        elif keys != self._order:
            # 每周跑图 went to the front or the back: the rows slide over.
            self._order = keys
            self._place(animate=self.isVisible())
        for item in items:
            self.rows[item.key].show_item(item, item.key == selected, run_view, can_run)

    # ------------------------------------------------------------ places

    def columns(self, width: int | None = None) -> int:
        width = self.width() if width is None else width
        return 2 if width >= TWO_COLUMNS_FROM else 1

    def _lines(self, width: int | None = None) -> int:
        return max(1, math.ceil(len(self._order) / self.columns(width)))

    def rect_of(self, index: int) -> QRect:
        columns, lines = self.columns(), self._lines()
        wide = (self.width() - COLUMN_GAP * (columns - 1)) / columns
        step = min(ROW_MAX, max(ROW_MIN, self.height() / lines))
        column, line = divmod(index, lines)
        x = column * (wide + COLUMN_GAP)
        return QRect(round(x), round(line * step), round(wide), max(ROW_MIN - 2, round(step) - 2))

    def _place(self, animate: bool) -> None:
        for slide in self._slides:
            slide.stop()
        self._slides = []
        for index, key in enumerate(self._order):
            row, target = self.rows[key], self.rect_of(index)
            if not animate or row.geometry() == target:
                row.setGeometry(target)
                continue
            slide = QPropertyAnimation(row, b"geometry", self)
            slide.setStartValue(row.geometry())
            slide.setEndValue(target)
            slide.setDuration(SLIDE_MS)
            slide.setEasingCurve(QEasingCurve.InOutCubic)
            slide.start(QPropertyAnimation.DeleteWhenStopped)
            slide.finished.connect(partial(self._slid, slide))
            self._slides.append(slide)

    def _slid(self, slide: QPropertyAnimation) -> None:
        if slide in self._slides:
            self._slides.remove(slide)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place(animate=False)
        if self.columns(event.oldSize().width()) != self.columns():
            self.updateGeometry()

    def sizeHint(self) -> QSize:
        return QSize(TWO_COLUMNS_FROM, self._lines() * ROW_MIN)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, self._lines() * ROW_MIN)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.StyleChange:
            self.update()
