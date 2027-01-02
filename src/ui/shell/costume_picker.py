"""Costumes to pick from, on the 无限抽抽乐 page itself (Leo 2026-12-22 design).

Every portrait of the built-in list with a search box and the element
filters (Leo 2026-12-22 「抽抽樂原本的選屬性沒了」「要改回來」); a click adds a
costume or takes it out and is kept at once.  The same panel serves both ways
to stop: the five wanted ones, and the 范围 (player 2026-12-06, Leo 「做」) with
no cap, where 「全选这些」 adds every costume the filters show.  Both offer 5★
costumes only (Leo 2026-12-06 「大家要抽的都只有5星 ，3 4星都是垃圾」).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QWidget

from src.ui import text_fit
from src.ui.shell import icons, motion, theme
from src.ui.shell.widgets import (
    Button,
    Card,
    Heading,
    Text,
    attach_hint,
    grid_container,
    hbox,
    set_prop,
    t,
    tf,
    vbox,
)

ELEMENTS = (
    ("fire", "flame", "火"),
    ("water", "droplet", "水"),
    ("wind", "wind", "风"),
    ("light", "sun", "光"),
    ("dark", "moon", "暗"),
)
MAX_CHOSEN = 5  # Leo 2026-12-04 「想要服裝最多5套」 (infinite_gacha.MAX_WANTED)
POOL_STAR = 5  # the picker offers 5★ only (Leo 2026-12-06 「3 4星都是垃圾」)


class Entry:
    """One costume of the list, with its character."""

    def __init__(self, costume, character):
        self.id = costume.id
        self.costume = costume
        self.character = character
        self.star = character.star if character else 0
        self.element = character.element if character else ""
        who = (character.names.get("zh_cn") if character else "") or costume.character
        self.who = who
        self.label = f"{t(who)} {t(costume.name)}"
        names = [costume.id, costume.name, costume.character, *costume.names.values()]
        if character is not None:
            names += list(character.names.values())
        self.words = " ".join(str(n or "") for n in names).lower()


@lru_cache(maxsize=1)
def entries() -> tuple[Entry, ...]:
    from src.tasks import infinite_gacha
    from src.tasks.fiend_hunt import costumes

    book = costumes.book()
    rows = []
    for character in book.characters:
        for costume in book.costumes(character.name):
            if infinite_gacha.in_pool(costume):  # 纯白圣诞 isn't in the 抽抽乐
                rows.append(Entry(costume, character))
    return tuple(rows)


def by_id() -> dict[str, Entry]:
    return {entry.id: entry for entry in entries()}


_portraits: dict[str, QPixmap] = {}


def portrait(costume_id: str) -> QPixmap:
    from src.tasks.fiend_hunt import character_files

    pixmap = _portraits.get(costume_id)
    if pixmap is None:
        pixmap = QPixmap(str(character_files.portrait_file(costume_id)))
        _portraits[costume_id] = pixmap
    return pixmap


def warm_up(done: Callable[[], None] | None = None, batch: int = 12) -> None:
    """Read the portraits a few at a time while the page is idle (~190 files;
    Leo 2026-12-04 「彈出很卡」); ``done`` after each few, to show them."""
    from PySide6.QtCore import QTimer

    ids = [entry.id for entry in entries()]

    def step(start: int = 0) -> None:
        for costume_id in ids[start : start + batch]:
            portrait(costume_id)
        if done is not None:
            try:
                done()
            except RuntimeError:
                return  # the page is gone (another language); its new one reads the rest
        if start + batch < len(ids):
            QTimer.singleShot(15, lambda: step(start + batch))

    QTimer.singleShot(0, step)


def element_colour(element: str) -> QColor | None:
    if element not in {key for key, _icon, _word in ELEMENTS}:
        return None
    return theme.color(f"el_{element}")


def _back(element: str) -> QColor:
    """A soft wash of the element behind the see-through portrait."""
    colour = element_colour(element)
    if colour is None:
        return theme.color("ink", 0.08)
    colour.setAlphaF(0.28)
    return colour


_scaled: dict[tuple, QPixmap] = {}
_faces: dict[tuple, QPixmap] = {}


def _face(painter: QPainter, rect: QRectF, pixmap: QPixmap, radius: float, dim: bool, back: QColor) -> None:
    """The portrait on its wash in a rounded square, made once per look.

    Leo 2026-12-04 「選服裝視窗彈出滑動都很卡」: every tile clipped, filled and
    drew its portrait on each scroll frame (~0.6 ms a tile, ~50 tiles a frame
    at 2x).  Now the finished square is kept and a paint is one drawPixmap."""
    device = painter.device()
    ratio = device.devicePixelRatioF() if device is not None else 1.0
    key = (pixmap.cacheKey(), round(rect.width(), 2), round(rect.height(), 2), round(radius, 2), ratio, dim, back.rgba())
    face = _faces.get(key)
    if face is None:
        face = _make_face(rect.size(), ratio, pixmap, radius, dim, back)
        _faces[key] = face
    painter.drawPixmap(rect.topLeft(), face)


def _make_face(size: QSizeF, ratio: float, pixmap: QPixmap, radius: float, dim: bool, back: QColor) -> QPixmap:
    face = QPixmap((size * ratio).toSize())
    face.setDevicePixelRatio(ratio)
    face.fill(Qt.transparent)
    painter = QPainter(face)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    rect = QRectF(0, 0, size.width(), size.height())
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.setClipPath(path)
    painter.fillRect(rect, back)
    if not pixmap.isNull():
        target = (rect.size() * ratio).toSize()
        key = (pixmap.cacheKey(), target.width(), target.height())
        scaled = _scaled.get(key)
        if scaled is None:
            # Scaled once per size (Leo 2026-10-06: the editor lagged when
            # every paint scaled every portrait).
            scaled = pixmap.scaled(target, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            _scaled[key] = scaled
        offset = (QSizeF(scaled.size()) / ratio - rect.size()) / 2
        painter.drawPixmap(QPointF(-offset.width(), -offset.height()), scaled)
    if dim:
        painter.fillRect(rect, QColor(0, 0, 0, 150))
    painter.end()
    return face


def _centred(painter: QPainter, rect: QRectF, mark: QPixmap) -> None:
    ratio = mark.devicePixelRatio() or 1
    painter.drawPixmap(
        round(rect.center().x() - mark.width() / ratio / 2),
        round(rect.center().y() - mark.height() / ratio / 2),
        mark,
    )


class Slot(QAbstractButton):
    """One of the five places: a wanted costume with its name (a click takes
    it out), or a dashed square with a plus."""

    def __init__(self, on_remove: Callable[[str], None], on_add: Callable[[], None], parent=None):
        super().__init__(parent)
        self.entry: Entry | None = None
        self._hover = motion.HoverFade(self, self.update)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(lambda: on_remove(self.entry.id) if self.entry else on_add())
        self.set_entry(None)

    def set_entry(self, entry: Entry | None) -> None:
        self.entry = entry
        attach_hint(self, tf("把 {name} 移出", name=entry.label) if entry else t("选择服装"))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        hover = float(self._hover.value) if self.isEnabled() else 0.0
        corner = float(theme.shape("button"))
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.entry is None:
            colour = theme.color("tag_ink") if hover > 0.5 else theme.color("ink3")
            edge = colour if hover > 0.5 else theme.color("ink", 0.2)
            painter.setPen(QPen(edge, 1.4, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, corner, corner)
            _centred(painter, rect, icons.pixmap("plus", colour, 20))
            return
        _face(painter, rect, portrait(self.entry.id), corner, False, _back(self.entry.element))
        path = QPainterPath()
        path.addRoundedRect(rect, corner, corner)
        painter.setClipPath(path)
        strip = QRectF(rect.left(), rect.bottom() - 24, rect.width(), 24)
        painter.fillRect(strip, QColor(0, 0, 0, 120))
        font = theme.body_font(self.font())
        font.setPixelSize(theme.size("text_sm"))
        painter.setFont(font)
        painter.setPen(theme.color("on_primary"))
        words = strip.adjusted(6, 0, -6, 0)
        name = painter.fontMetrics().elidedText(
            t(self.entry.costume.name), Qt.ElideRight, int(words.width())
        )
        text_fit.draw(painter, words, Qt.AlignCenter, name)
        if hover > 0:
            painter.setOpacity(hover)
            cross = QRectF(rect.right() - 25, rect.top() + 5, 20, 20)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("bad"))
            painter.drawEllipse(cross)
            _centred(painter, cross, icons.pixmap("x", theme.color("on_primary"), 14, 2.4))


class CostumeTile(QAbstractButton):
    """A costume to add: its portrait, ringed and with a corner while chosen."""

    MARGIN = 4  # room for the ring

    def __init__(self, entry: Entry, on_click: Callable[[str], None]):
        super().__init__()
        self.entry = entry
        self.chosen = False
        self._hover = motion.HoverFade(self, self.update)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        attach_hint(self, entry.label)
        self.clicked.connect(lambda: on_click(entry.id))

    def set_chosen(self, chosen: bool) -> None:
        if chosen != self.chosen:
            self.chosen = chosen
            self.update()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return width

    def sizeHint(self) -> QSize:
        return QSize(70, 70)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        room = self.MARGIN
        rect = QRectF(self.rect()).adjusted(room, room, -room, -room)
        corner = float(theme.shape("button"))
        # Read after the page's entrance (warm_up): only the wash until then.
        face = _portraits.get(self.entry.id) or QPixmap()
        _face(painter, rect, face, corner, False, _back(self.entry.element))
        hover = float(self._hover.value) if self.isEnabled() else 0.0
        if self.chosen or hover > 0:
            painter.setPen(QPen(theme.color("primary", 1.0 if self.chosen else hover), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), corner + 3, corner + 3)
        if self.chosen:
            path = QPainterPath()
            path.addRoundedRect(rect, corner, corner)
            painter.setClipPath(path)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary"))
            top = rect.topRight()
            painter.drawPolygon(QPolygonF([top - QPointF(22, 0), top, top + QPointF(0, 22)]))


class ElementChip(QAbstractButton):
    """An element filter: its icon in its colour, on a soft disc when on."""

    def __init__(self, key: str, icon_name: str, word: str, on_toggle: Callable[[], None]):
        super().__init__()
        self.key = key
        self._icon = icon_name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(34, 34)
        self.setFocusPolicy(Qt.NoFocus)
        attach_hint(self, t(word))
        self.toggled.connect(lambda _on: on_toggle())

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(1, 1, 32, 32)
        colour = element_colour(self.key) or theme.color("ink2")
        if self.isChecked():
            soft = QColor(colour)
            soft.setAlphaF(0.2)
            painter.setPen(QPen(colour, 1.4))
            painter.setBrush(soft)
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("ink", 0.05))
        painter.drawEllipse(rect)
        _centred(painter, rect, icons.pixmap(self._icon, colour, 18))


class ChosenRow(QWidget):
    """The five places, equal squares across the panel."""

    GAP = 10
    WIDEST = 104

    def __init__(self, on_remove: Callable[[str], None], on_add: Callable[[], None], parent=None):
        super().__init__(parent)
        self.slots = [Slot(on_remove, on_add, self) for _ in range(MAX_CHOSEN)]
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def show_chosen(self, chosen: list[str]) -> None:
        known = by_id()
        shown = [known[c] for c in chosen if c in known]
        for index, slot in enumerate(self.slots):
            slot.set_entry(shown[index] if index < len(shown) else None)

    def _side(self, width: int) -> int:
        count = len(self.slots)
        return max(40, min(self.WIDEST, (width - self.GAP * (count - 1)) // count))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._side(width)

    def sizeHint(self) -> QSize:
        width = MAX_CHOSEN * 92 + self.GAP * (MAX_CHOSEN - 1)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(MAX_CHOSEN * 40 + self.GAP * (MAX_CHOSEN - 1), 40)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        side = self._side(self.width())
        for index, slot in enumerate(self.slots):
            slot.setGeometry(index * (side + self.GAP), 0, side, side)


class MiniFaces(QAbstractButton):
    """The 范围: many chosen costumes as small faces in rows; a click takes one
    out.  Past ``rows`` rows the last face is 「+N」."""

    SIZE = 40
    GAP = 6

    def __init__(self, on_remove: Callable[[str], None], rows: int = 3, parent=None):
        super().__init__(parent)
        self._on_remove = on_remove
        self.ids: list[str] = []
        self.rows = rows
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def _shown(self) -> list[str]:
        room = self._per_row(self.width()) * self._shown_rows(self.width())
        return self.ids if len(self.ids) <= room else self.ids[: max(0, room - 1)]

    def id_at(self, x: float, y: float) -> str | None:
        """The costume whose face lies there (None: a gap or 「+N」)."""
        step = self.SIZE + self.GAP
        column, row = int(x // step), int(y // step)
        if x % step >= self.SIZE or y % step >= self.SIZE or column >= self._per_row(self.width()):
            return None
        index = row * self._per_row(self.width()) + column
        shown = self._shown()
        return shown[index] if 0 <= index < len(shown) else None

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        costume_id = self.id_at(event.position().x(), event.position().y())
        if event.button() == Qt.LeftButton and costume_id is not None:
            self._on_remove(costume_id)

    def show_ids(self, ids: list[str]) -> None:
        known = by_id()
        self.ids = [c for c in ids if c in known]
        names = "、".join(known[c].label for c in self.ids[:40])
        attach_hint(self, names + (" …" if len(self.ids) > 40 else ""))
        self.updateGeometry()
        self.update()

    def _per_row(self, width: int) -> int:
        return max(1, (width + self.GAP) // (self.SIZE + self.GAP))

    def _shown_rows(self, width: int) -> int:
        per = self._per_row(width)
        return min(self.rows, max(1, -(-len(self.ids) // per))) if self.ids else 0

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        rows = self._shown_rows(width)
        return rows * self.SIZE + max(0, rows - 1) * self.GAP

    def sizeHint(self) -> QSize:
        return QSize(8 * (self.SIZE + self.GAP), self.heightForWidth(8 * (self.SIZE + self.GAP)))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        per = self._per_row(self.width())
        known = by_id()
        shown = self._shown()
        for index, costume_id in enumerate(shown):
            x, y = (index % per) * (self.SIZE + self.GAP), (index // per) * (self.SIZE + self.GAP)
            entry = known[costume_id]
            _face(painter, QRectF(x, y, self.SIZE, self.SIZE), portrait(costume_id), 8, False, _back(entry.element))
        if len(shown) < len(self.ids):
            index = len(shown)
            x, y = (index % per) * (self.SIZE + self.GAP), (index // per) * (self.SIZE + self.GAP)
            rect = QRectF(x, y, self.SIZE, self.SIZE)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary", 0.14))
            painter.drawRoundedRect(rect, 8, 8)
            font = QFont(painter.font())
            font.setPixelSize(13)
            painter.setFont(theme.strong(font, digits=True))  # 「+N」: digits only
            painter.setPen(theme.color("primary"))
            text_fit.draw(painter, rect, Qt.AlignCenter, f"+{len(self.ids) - len(shown)}")


class CostumePicker(Card):
    """「选服装」: ``chosen`` holds the costumes as picked, ``changed`` tells each
    change.  ``limit``: at most this many (Leo's five); None = as many as the
    player likes (the 范围)."""

    changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.limit: int | None = MAX_CHOSEN
        self.saved: list[str] = []
        self.chosen: list[str] = []
        self.full_hint = False
        column = vbox(self, (18, 12, 18, 14), 10)
        self.head = Heading("list-checks", "选服装")
        self.all_button = Button("全选这些", "ghost", size="sm", on_click=self.add_shown)
        self.clear_button = Button("清空", "ghost", size="sm", on_click=self.clear)
        self.reset_button = Button("还原", "ghost", size="sm", on_click=self.reset)
        for button in (self.all_button, self.clear_button, self.reset_button):
            self.head.add(button)
        column.addWidget(self.head)
        self.note = Text("", "muted", wrap=True)
        set_prop(self.note, "tone", "bad")
        self.note.hide()
        column.addWidget(self.note)

        filters = hbox(None, (0, 0, 0, 0), 8)
        self.elements = [ElementChip(key, icon, word, self._filter) for key, icon, word in ELEMENTS]
        for chip in self.elements:
            filters.addWidget(chip)
        from qfluentwidgets import SearchLineEdit

        self.search = SearchLineEdit()
        self.search.setAlignment(Qt.AlignCenter)
        self.search.setPlaceholderText(t("角色或服装名"))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(230)
        self.search.textChanged.connect(lambda _text: self._filter())
        filters.addWidget(self.search, 1)
        filters.setAlignment(self.search, Qt.AlignRight)
        column.addLayout(filters)

        from qfluentwidgets import ScrollArea

        self.scroll = ScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(ScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.enableTransparentBackground()
        self.scroll.setMinimumHeight(200)
        holder = QWidget()
        holder.setObjectName("costumeHolder")
        holder.setStyleSheet("QWidget#costumeHolder { background: transparent; }")
        inner = vbox(holder, (0, 0, 8, 0), 0)
        container, grid = grid_container(66, spacing=0)
        self.tiles: list[CostumeTile] = []
        for entry in entries():
            if entry.star == POOL_STAR:
                tile = CostumeTile(entry, self.toggle)
                grid.addWidget(tile)
                self.tiles.append(tile)
        inner.addWidget(container)
        self.none = Text("没有符合的服装", "muted")
        self.none.hide()
        inner.addWidget(self.none)
        inner.addStretch(1)
        self.scroll.setWidget(holder)
        column.addWidget(self.scroll, 1)

    def open(self, chosen: list[str], limit: int | None = MAX_CHOSEN) -> None:
        """Pick for one of the two ways; 还原 comes back to ``chosen``.

        A 3★/4★ one picked before stays among the five until it is taken out
        by hand; the 范围 keeps 5★ only."""
        self.limit = limit
        self.saved = list(chosen)
        self.chosen = self._cut([c for c in chosen if self._keeps(c)])
        self.full_hint = False
        self.all_button.setVisible(limit is None)
        self._show()

    def _keeps(self, costume_id: str) -> bool:
        entry = by_id().get(costume_id)
        return entry is not None and (self.limit is not None or entry.star == POOL_STAR)

    def _cut(self, ids: list[str]) -> list[str]:
        return ids if self.limit is None else ids[: self.limit]

    def add_shown(self) -> None:
        """「全选这些」: every costume the search and filters show now."""
        chosen = list(self.chosen)
        for tile in self.tiles:
            if tile.entry.id not in chosen and self._matches(tile.entry):
                chosen.append(tile.entry.id)
        self._change(self._cut(chosen))

    def toggle(self, costume_id: str) -> None:
        if costume_id in self.chosen:
            self._change([c for c in self.chosen if c != costume_id])
        elif self.limit is not None and len(self.chosen) >= self.limit:
            self.full_hint = True  # Leo 2026-12-04 「想要服裝最多5套」
            self._show()
        else:
            self._change([*self.chosen, costume_id])

    def clear(self) -> None:
        self._change([])

    def reset(self) -> None:
        self._change(self._cut([c for c in self.saved if self._keeps(c)]))

    def _change(self, chosen: list[str]) -> None:
        self.full_hint = False
        moved = chosen != self.chosen
        self.chosen = chosen
        self._show()
        if moved:
            self.changed.emit(list(chosen))

    def _show(self) -> None:
        self.note.setVisible(self.full_hint)
        if self.full_hint:
            self.note.set_text(tf("最多选 {max} 套，先移出一套再加新的", max=MAX_CHOSEN))
        chosen = set(self.chosen)
        for tile in self.tiles:
            tile.set_chosen(tile.entry.id in chosen)
        self.clear_button.setEnabled(bool(self.chosen))
        self.reset_button.setEnabled(self.chosen != self.saved)

    def _matches(self, entry: Entry) -> bool:
        text = self.search.text().strip().lower()
        elements = {chip.key for chip in self.elements if chip.isChecked()}
        if elements and entry.element not in elements:
            return False
        return all(part in entry.words for part in text.split())

    def _filter(self) -> None:
        found = False
        for tile in self.tiles:
            match = self._matches(tile.entry)
            found |= match
            if tile.isHidden() == match:
                tile.setHidden(not match)
        self.none.setHidden(found)
