"""The frame every new page shares: a scrolling view with a header."""

from __future__ import annotations

from ok import Logger
from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QFrame, QLayout, QWidget
from qfluentwidgets import ScrollArea

from src.ui.shell import theme
from src.ui.shell.widgets import SHADOW_MARGINS, Card, Text, hbox, set_prop, vbox

logger = Logger.get_logger(__name__)

PAGE_MARGINS = (22, 2, 22, 10)
PAGE_WIDTH = 1252  # a very wide window centres the page instead of stretching it
PAGE_GAP = 2  # the cards' own shadow room makes the rest of the gap
# A card's body starts this far inside its widget (the room for its shadow);
# titles, notes and buttons outside cards move in as far, so their edges line
# up with the cards' edges (2026-10-22 check: everything else sat 6 px out).
CARD_EDGE = SHADOW_MARGINS[0]


def _has_card(item) -> bool:
    widget = item.widget() if hasattr(item, "widget") else item
    if isinstance(widget, QWidget):
        return isinstance(widget, Card) or bool(widget.findChildren(Card))
    layout = item.layout() if hasattr(item, "layout") else None
    if layout is None:
        return False
    return any(_has_card(layout.itemAt(index)) for index in range(layout.count()))


def _empty(item) -> bool:
    """A container with nothing in it yet (filled later, maybe with cards)."""
    widget = item.widget() if hasattr(item, "widget") else item
    if isinstance(widget, QWidget):
        return widget.layout() is not None and not widget.findChildren(QWidget)
    layout = item.layout() if hasattr(item, "layout") else None
    if layout is None:
        return True
    return all(_empty(layout.itemAt(index)) for index in range(layout.count()))


def _inset(target: QWidget | QLayout) -> None:
    if target.property("cardEdge"):
        return
    margins = target.contentsMargins()
    target.setContentsMargins(
        margins.left() + CARD_EDGE, margins.top(), margins.right() + CARD_EDGE, margins.bottom()
    )
    target.setProperty("cardEdge", True)


def align_to_cards(layout: QLayout) -> None:
    """Move what is not a card in ``layout`` in to the cards' edges.

    Containers that hold cards are walked into (a column of a title and a
    card); a grid of cards is left alone.  Safe to call again after a page
    adds rows: what was moved already is marked and kept.
    """
    for index in range(layout.count()):
        item = layout.itemAt(index)
        widget = item.widget()
        child = item.layout()
        if widget is not None:
            if widget.isWindow() or isinstance(widget, Card) or _empty(widget):
                continue
            if not _has_card(widget):
                _inset(widget)
            elif isinstance(widget.layout(), QBoxLayout):
                align_to_cards(widget.layout())
        elif child is not None and not _empty(child):
            if not _has_card(child):
                _inset(child)
            elif isinstance(child, QBoxLayout):
                align_to_cards(child)


class ListScroll(ScrollArea):
    """A list inside a card, as tall as its rows up to :meth:`set_room`; a
    longer one scrolls by itself, so that the page never has to."""

    LEAST = 150

    def __init__(self, parent=None):
        super().__init__(parent)
        self._room: int | None = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setStyleSheet("background: transparent;")
        self.holder = QWidget()
        self.holder.setObjectName("listHolder")
        self.holder.setStyleSheet("QWidget#listHolder { background: transparent; }")
        self.holder.installEventFilter(self)
        self.setWidget(self.holder)

    def set_room(self, room: int | None) -> None:
        """The most it may take (None: whatever the rows need)."""
        room = None if room is None else max(self.LEAST, room)
        if room != self._room:
            self._room = room
            self._fit()

    def _fit(self) -> None:
        layout = self.holder.layout()
        if layout is None:
            return
        if layout.hasHeightForWidth():
            height = layout.heightForWidth(self.width())
        else:
            height = layout.sizeHint().height()
        if self._room is not None:
            height = min(height, self._room)
        self.setFixedHeight(max(1, height))

    def eventFilter(self, watched, event):
        # The rows changed (a new row counts once it is shown).
        if event.type() == QEvent.LayoutRequest:
            self._fit()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._fit()


class Page(ScrollArea):
    """Header (eyebrow, title, one line under it, buttons on the right) + body.

    ``refresh`` runs when the page is shown and then every ``interval`` ms
    while it stays visible; pages keep it cheap (labels change only when
    their text does).
    """

    interval = 2000

    def __init__(self, object_name: str, title: str, sub: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setProperty("shell", True)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view = QWidget()
        self.view.setObjectName("shellView")
        self.setWidget(self.view)
        self.column = QWidget(self.view)
        self.column.setMaximumWidth(PAGE_WIDTH)
        middle = hbox(self.view, PAGE_MARGINS, 0)
        middle.addStretch(1)
        middle.addWidget(self.column, 1000)
        middle.addStretch(1)
        self.body = vbox(self.column, (0, 0, 0, 0), PAGE_GAP)

        header = QWidget(self.view)
        row = hbox(header, (0, 0, 0, 2), 12)
        titles = vbox(None, (0, 0, 0, 0), 2)
        self.eyebrow = Text("", "eyebrow")
        self.eyebrow.hide()
        self.title = Text(title, "h1")
        self.sub = Text(sub, "sub", elide=True)
        self.sub.setVisible(bool(sub))
        titles.addWidget(self.eyebrow)
        titles.addWidget(self.title)
        titles.addWidget(self.sub)
        row.addLayout(titles, 1)
        self.header_actions = hbox(None, (0, 0, 0, 0), 8)
        row.addLayout(self.header_actions)
        row.setAlignment(self.header_actions, Qt.AlignVCenter)
        self.body.addWidget(header)
        self.header = header
        self.hero = None

        self._failed = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.interval)
        self._timer.timeout.connect(self._page_tick)
        self.apply_style()
        theme.on_theme_changed(self, self.apply_style)

    # ---------------------------------------------------------- header

    def set_hero(self, hero):
        """The banner takes the header's place: it carries the page's title."""
        self.hero = hero
        self.header.hide()
        self.body.insertWidget(1, hero)
        return hero

    def set_title(self, text: str) -> None:
        self.title.set_text(text)
        if hasattr(self.hero, "set_title"):
            self.hero.set_title(text)

    def set_sub(self, text: str) -> None:
        self.sub.set_text(text)
        self.sub.setVisible(bool(text))

    def put_sub_beside(self) -> None:
        """The line under the title stands to its right instead."""
        titles = self.title.parentWidget().layout().itemAt(0).layout()
        titles.removeWidget(self.title)
        titles.removeWidget(self.sub)
        row = hbox(None, (0, 0, 0, 0), 18)
        row.addWidget(self.title, 0, Qt.AlignVCenter)
        row.addWidget(self.sub, 1, Qt.AlignVCenter)
        titles.addLayout(row)

    def put_beside_title(self, widget: QWidget) -> None:
        """What the page is about (its tabs) right behind the title."""
        titles = self.title.parentWidget().layout().itemAt(0).layout()
        titles.removeWidget(self.title)
        row = hbox(None, (0, 0, 0, 0), 18)
        row.addWidget(self.title, 0, Qt.AlignVCenter)
        row.addWidget(widget, 0, Qt.AlignVCenter)
        row.addStretch(1)
        titles.insertLayout(1, row)

    def room_under(self, widget: QWidget, below: int = 0) -> int:
        """How tall ``widget`` may be for the page to end with the window;
        ``below`` is what still stands under it."""
        top = widget.mapTo(self.view, QPoint(0, 0)).y()
        return self.viewport().height() - top - below - PAGE_MARGINS[3]

    def set_eyebrow(self, text: str) -> None:
        self.eyebrow.set_text(text)
        self.eyebrow.setVisible(bool(text))

    def add_action(self, widget: QWidget) -> QWidget:
        self.header_actions.addWidget(widget)
        return widget

    # ---------------------------------------------------------- life cycle

    def apply_style(self) -> None:
        self.setStyleSheet(theme.style_sheet())

    def showEvent(self, event):
        super().showEvent(event)
        self._page_tick()
        self._timer.start()

    def _align(self) -> None:
        # Rows a refresh adds (report lines, the run view) are lined up too;
        # the walk only reruns when the page's widgets changed.
        count = len(self.view.findChildren(QWidget))
        if count != getattr(self, "_aligned_count", -1):
            self._aligned_count = count
            align_to_cards(self.body)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def warm(self) -> None:
        """Fill the page once before it is first shown.

        A page builds its rows on its first refresh; done when it is opened,
        the rows only show one turn of the event loop later and the switch
        waits for them (Leo 2026-12-16 「載入也鈍鈍的」: 任务设定 took about
        0.25 s to appear the first time).  Built while hidden, they show
        with the page.  Then it is drawn once off screen at the size it will
        show at, so its first switch does not draw its words and pieces for
        the first time (任务设定 still stalled ~0.17 s on 2K Windows).
        """
        if self.isVisible():
            return
        self._page_tick()
        stack = self.parentWidget()
        if stack is not None and stack.width() > 0 and stack.height() > 0:
            self.resize(stack.size())
            self.grab()

    def _page_tick(self) -> None:
        # An exception escaping a Qt event handler takes the whole app down
        # in this PySide build, so a page that fails to refresh only logs.
        try:
            self.refresh()
            self._align()
        except RuntimeError:
            self._timer.stop()
        except Exception as exc:
            if not self._failed:
                self._failed = True
                logger.error(f"{self.objectName()} refresh failed", exc)

    def refresh(self) -> None:
        """Bring the page up to date (override)."""

    def refresh_if_shown(self, *_signal_args) -> None:
        """For a signal that outlives the page: connected as this method (not
        a lambda), Qt drops it together with the page."""
        if self.isVisible():
            self.refresh()

    def let_go(self) -> None:
        """The page is about to be thrown away for a new one (another
        language): give back what is not its own (override)."""


def pill(text: str = "", tone: str | None = None) -> Text:
    label = Text(text, "pill")
    if tone:
        label.setProperty("tone", tone)
    label.setAlignment(Qt.AlignCenter)
    return label


def set_pill(label: Text, text: str, tone: str | None = None) -> None:
    label.set_text(text)
    set_prop(label, "tone", tone or "")
    label.setVisible(bool(text))


def section_title(text: str, parent=None) -> Text:
    return Text(text, "h2", parent)
