"""选服装: the 魔兽 team editor's look, for costumes (Leo 2026-12-04
「選希望角色的介面UI就用我之前魔獸的那個」).

The 魔兽追踪者 「编辑队伍」 dialog (removed 2026-11-08, mockup
/mnt/project-files/ui-redesign/2026-10-06-魔獸戰/淡紫_19_編輯隊伍.png): the
chosen ones on top as portraits with a ×, then a search box, star and
element filters and every portrait of the built-in list, by star.  Here a
tile is one costume (each with its own picture, as the result page shows
it), a click adds or takes it out; nothing changes until 确定.

The same dialog picks the 范围 (player 2026-12-06, Leo 「做」): no five cap
there (dozens are the point), no slots on top, ticks in the list, and
「全选这些」 adds every costume the filters show (e.g. all fire ones).  Both
pickers offer 5★ costumes only (Leo 2026-12-06 「大家要抽的都只有5星 ，3 4星都
是垃圾」), so the star filter is left out.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QWidget

from src.ui.shell import icons, theme
from src.ui.shell.widgets import (
    Button,
    Segmented,
    Text,
    clear_layout,
    grid_container,
    hbox,
    set_prop,
    shell_buttons,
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
STARS = {"all": "全部", "5": "5★", "4": "4★", "3": "3★"}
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


@lru_cache(maxsize=512)
def portrait(costume_id: str) -> QPixmap:
    from src.tasks.fiend_hunt import character_files

    return QPixmap(str(character_files.portrait_file(costume_id)))


def warm_up(batch: int = 12) -> None:
    """Read the portraits a few at a time while the page is idle, so the
    picker opens without reading ~190 files first (Leo 2026-12-04 「彈出很卡」)."""
    from PySide6.QtCore import QTimer

    ids = [entry.id for entry in entries()]

    def step(start: int = 0) -> None:
        for costume_id in ids[start : start + batch]:
            portrait(costume_id)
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


class ChosenSlot(QAbstractButton):
    """A chosen costume: portrait, its name and a × (a click takes it out)."""

    SIZE = 80

    def __init__(self, entry: Entry, on_remove: Callable[[str], None]):
        super().__init__()
        self.entry = entry
        self._hover = False
        self.setFixedSize(self.SIZE, self.SIZE + 22)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tf("把 {name} 移出", name=entry.label))
        self.clicked.connect(lambda: on_remove(entry.id))

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(1, 1, self.SIZE - 2, self.SIZE - 2)
        _face(painter, rect, portrait(self.entry.id), 10, False, _back(self.entry.element))
        painter.setPen(QPen(theme.color("primary"), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 10, 10)
        cross = QRectF(self.SIZE - 24, 4, 20, 20)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("bad") if self._hover else theme.color("shot", 0.47))
        painter.drawEllipse(cross)
        _centred(painter, cross, icons.pixmap("x", theme.color("on_primary"), 14, 2.4))
        font = QFont(painter.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(theme.color("ink"))
        painter.drawText(
            QRectF(-6, self.SIZE + 2, self.SIZE + 12, 18),
            Qt.AlignCenter,
            painter.fontMetrics().elidedText(t(self.entry.costume.name), Qt.ElideRight, self.SIZE + 12),
        )


class EmptySlot(QAbstractButton):
    """A free place; a click opens the picker where the page has one."""

    SIZE = ChosenSlot.SIZE

    def __init__(self, on_click: Callable[[], None] | None = None):
        super().__init__()
        self.setFixedSize(self.SIZE, self.SIZE + 22)
        if on_click is not None:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(t("选择服装"))
            self.clicked.connect(on_click)
        else:
            self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(1, 1, self.SIZE - 2, self.SIZE - 2)
        painter.setPen(QPen(theme.color("ink", 0.18), 1.2, Qt.DashLine))
        painter.setBrush(theme.color("ink", 0.03))
        painter.drawRoundedRect(rect, 10, 10)
        _centred(painter, rect, icons.pixmap("plus", theme.color("ink3"), 20))


class CostumeTile(QAbstractButton):
    """A costume to add: portrait, costume name and an element dot; chosen ones ticked."""

    SIZE = 76

    def __init__(self, entry: Entry, on_click: Callable[[str], None]):
        super().__init__()
        self.entry = entry
        self.chosen = False
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.SIZE, self.SIZE + 20)
        self.setToolTip(entry.label)
        self.clicked.connect(lambda: on_click(entry.id))

    def set_chosen(self, chosen: bool) -> None:
        if chosen != self.chosen:
            self.chosen = chosen
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(2, 2, self.SIZE - 4, self.SIZE - 4)
        _face(painter, rect, portrait(self.entry.id), 8, self.chosen, _back(self.entry.element))
        if self.chosen or self._hover:
            painter.setPen(QPen(theme.color("primary"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 8, 8)
        if self.chosen:
            _centred(painter, rect, icons.pixmap("check", theme.color("on_primary"), 26, 2.6))
        colour = element_colour(self.entry.element)
        if colour is not None:
            painter.setPen(QPen(theme.color("card"), 1.5))
            painter.setBrush(colour)
            painter.drawEllipse(QRectF(rect.left() + 4, rect.top() + 4, 10, 10))
        font = QFont(painter.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(theme.color("ink2") if self.chosen else theme.color("ink"))
        painter.drawText(
            QRectF(-4, self.SIZE, self.SIZE + 8, 18),
            Qt.AlignCenter,
            painter.fontMetrics().elidedText(t(self.entry.costume.name), Qt.ElideRight, self.SIZE + 8),
        )


class ElementChip(QAbstractButton):
    """An element filter: its icon in its colour, on a soft disc when on."""

    def __init__(self, key: str, icon_name: str, word: str, on_toggle: Callable[[], None]):
        super().__init__()
        self.key = key
        self._icon = icon_name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(34, 34)
        self.setToolTip(t(word))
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
    """The chosen costumes as slots (the page shows these too)."""

    def __init__(
        self,
        on_remove: Callable[[str], None],
        empty_slots: int = 0,
        parent=None,
        on_add: Callable[[], None] | None = None,
    ):
        super().__init__(parent)
        self._on_remove = on_remove
        self._empty = empty_slots  # places in all (Leo 2026-12-04: at most 5)
        self._on_add = on_add
        self.box, self.grid = grid_container(ChosenSlot.SIZE, 12)
        column = vbox(self, (0, 0, 0, 0), 0)
        column.addWidget(self.box)

    def show_chosen(self, chosen: list[str]) -> None:
        clear_layout(self.grid)
        known = by_id()
        shown = 0
        for costume_id in chosen:
            entry = known.get(costume_id)
            if entry is not None:
                self.grid.addWidget(ChosenSlot(entry, self._on_remove))
                shown += 1
        # "+" for every free place up to the limit; none once it is full.
        for _ in range(max(0, self._empty - shown)):
            self.grid.addWidget(EmptySlot(self._on_add))
        self.grid.invalidate()


class MiniFaces(QAbstractButton):
    """Many chosen costumes as small faces in rows (the 范围 on the page); a
    click opens the picker.  Past ``rows`` rows the last face is 「+N」."""

    SIZE = 40
    GAP = 6

    def __init__(self, on_click: Callable[[], None] | None = None, rows: int = 2, parent=None):
        super().__init__(parent)
        self.ids: list[str] = []
        self.rows = rows
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        if on_click is not None:
            self.setCursor(Qt.PointingHandCursor)
            self.clicked.connect(on_click)

    def show_ids(self, ids: list[str]) -> None:
        known = by_id()
        self.ids = [c for c in ids if c in known]
        self.setToolTip("、".join(known[c].label for c in self.ids[:40]) + (" …" if len(self.ids) > 40 else ""))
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

    def sizeHint(self):
        from PySide6.QtCore import QSize

        return QSize(8 * (self.SIZE + self.GAP), self.heightForWidth(8 * (self.SIZE + self.GAP)))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        per = self._per_row(self.width())
        room = per * self._shown_rows(self.width())
        known = by_id()
        shown = self.ids if len(self.ids) <= room else self.ids[: max(0, room - 1)]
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
            painter.drawText(rect, Qt.AlignCenter, f"+{len(self.ids) - len(shown)}")


class CostumePicker(QWidget):
    """The dialog's body; ``chosen`` holds the costumes as edited.

    ``limit``: at most this many (the 「全部都要有」 list, Leo's five);
    None = as many as the player likes (the 范围)."""

    def __init__(self, chosen: list[str], parent=None, limit: int | None = MAX_CHOSEN):
        super().__init__(parent)
        self.limit = limit
        # Only 5★ are listed (Leo 2026-12-06 「大家要抽的都只有5星」).  A 3★/4★
        # one picked before stays among the five until taken out by hand; the
        # 范围 keeps 5★ only.
        self.only_star = POOL_STAR
        self.saved = list(chosen)
        self.chosen = self._cut([c for c in chosen if self._keeps(c)])
        self.full_hint = False
        self.setMinimumWidth(820)
        column = vbox(self, (0, 0, 0, 0), 14)

        top = hbox(None, (0, 0, 0, 0), 12)
        top.addWidget(Text("选择想要的服装" if limit is not None else "选择范围", "h2"))
        top.addStretch(1)
        column.addLayout(top)

        self.slots_box = QWidget()
        self.slots_box.setObjectName("costumeSlots")
        soft = theme.color("ink", 0.04)
        self.slots_box.setStyleSheet(
            "QWidget#costumeSlots { background: rgba(%d, %d, %d, %d); border-radius: 12px; }"
            % (soft.red(), soft.green(), soft.blue(), soft.alpha())
        )
        slots_column = vbox(self.slots_box, (16, 12, 16, 12), 8)
        line = hbox(None, (0, 0, 0, 0), 8)
        self.count = Text("", "muted")
        line.addWidget(self.count, 1)
        if limit is None:
            line.addWidget(Button("全选这些", "ghost", "list-checks", size="sm", on_click=self.add_shown))
        line.addWidget(Button("清空", "ghost", "trash-2", size="sm", on_click=self.clear))
        line.addWidget(Button("还原", "ghost", "rotate-ccw", size="sm", on_click=self._reset))
        slots_column.addLayout(line)
        self.row = ChosenRow(self.toggle, empty_slots=limit or 0)
        slots_column.addWidget(self.row)
        # The 范围 holds dozens: they are ticked in the list, not shown twice.
        self.row.setVisible(limit is not None)
        column.addWidget(self.slots_box)

        filters = hbox(None, (0, 0, 0, 0), 10)
        from qfluentwidgets import SearchLineEdit

        self.search = SearchLineEdit()
        self.search.setPlaceholderText(t("输入角色或服装名（中文或英文）"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(lambda _text: self._filter())
        filters.addWidget(self.search)
        filters.addStretch(1)
        self.stars = Segmented(list(STARS), "all", labels=STARS)
        self.stars.changed.connect(lambda _value: self._filter())
        filters.addWidget(self.stars)
        self.stars.setVisible(self.only_star is None)
        self.elements = [ElementChip(key, icon, word, self._filter) for key, icon, word in ELEMENTS]
        for chip in self.elements:
            filters.addWidget(chip)
        column.addLayout(filters)

        from qfluentwidgets import ScrollArea

        self.scroll = ScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(ScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.scroll.setMinimumHeight(330)
        self.grid_holder = QWidget()
        self.grid_holder.setStyleSheet("background: transparent;")
        self.grid_column = vbox(self.grid_holder, (0, 0, 8, 0), 0)
        self.tiles: list[CostumeTile] = []
        self.groups: dict[int, QWidget] = {}
        self._build_grid()
        self.scroll.setWidget(self.grid_holder)
        column.addWidget(self.scroll, 1)
        self._show()

    def _offered(self, costume_id: str) -> bool:
        entry = by_id().get(costume_id)
        return entry is not None and (self.only_star is None or entry.star == self.only_star)

    def _keeps(self, costume_id: str) -> bool:
        return self._offered(costume_id) if self.limit is None else costume_id in by_id()

    def _cut(self, ids: list[str]) -> list[str]:
        return ids if self.limit is None else ids[: self.limit]

    def add_shown(self) -> None:
        """「全选这些」: every costume the search and filters show now."""
        for tile in self.tiles:
            if tile.entry.id not in self.chosen and self._matches(tile.entry):
                if self.limit is not None and len(self.chosen) >= self.limit:
                    break
                self.chosen.append(tile.entry.id)
        self._show()

    def toggle(self, costume_id: str) -> None:
        if costume_id in self.chosen:
            self.chosen.remove(costume_id)
            self.full_hint = False
        elif self.limit is not None and len(self.chosen) >= self.limit:
            self.full_hint = True  # Leo 2026-12-04 「想要服裝最多5套」
        else:
            self.chosen.append(costume_id)
            self.full_hint = False
        self._show()

    def clear(self) -> None:
        self.chosen = []
        self.full_hint = False
        self._show()

    def _reset(self) -> None:
        self.chosen = self._cut([c for c in self.saved if self._keeps(c)])
        self.full_hint = False
        self._show()

    def _show(self) -> None:
        self.row.show_chosen(self.chosen)
        if self.limit is None:
            self.count.set_text(tf("已选 {n} 套 · 点服装加入或移出；结果里有够多张是范围里的就停", n=len(self.chosen)))
            set_prop(self.count, "tone", "")
        elif getattr(self, "full_hint", False):
            self.count.set_text(tf("最多选 {max} 套：先点上面的头像移出一套，再加新的", max=MAX_CHOSEN))
            set_prop(self.count, "tone", "bad")
        else:
            self.count.set_text(
                tf("已选 {n}/{max} 套 · 点头像移出，点下面的服装加入；结果里全部都有才停", n=len(self.chosen), max=MAX_CHOSEN)
            )
            set_prop(self.count, "tone", "")
        chosen = set(self.chosen)
        for tile in self.tiles:
            tile.set_chosen(tile.entry.id in chosen)

    def _matches(self, entry: Entry) -> bool:
        text = self.search.text().strip().lower()
        star = self.stars.value() or "all"
        elements = {chip.key for chip in self.elements if chip.isChecked()}
        if star != "all" and entry.star != int(star):
            return False
        if elements and entry.element not in elements:
            return False
        return all(part in entry.words for part in text.split())

    def _build_grid(self) -> None:
        """Every costume of the list, once, by star."""
        rows = tuple(e for e in entries() if self.only_star is None or e.star == self.only_star)
        for star in sorted({e.star for e in rows}, reverse=True):
            group = QWidget()
            group_column = vbox(group, (0, 0, 0, 0), 0)
            head = hbox(None, (2, 8, 0, 6), 8)
            head.addWidget(Text(f"{star}★", "h3"))
            head.addStretch(1)
            group_column.addLayout(head)
            container, grid = grid_container(CostumeTile.SIZE, spacing=10)
            for entry in (e for e in rows if e.star == star):
                tile = CostumeTile(entry, self.toggle)
                grid.addWidget(tile)
                self.tiles.append(tile)
            group_column.addWidget(container)
            self.grid_column.addWidget(group)
            self.groups[star] = group
        self.none = Text("没有符合的服装", "muted")
        self.none.hide()
        self.grid_column.addWidget(self.none)
        self.grid_column.addStretch(1)

    def _filter(self) -> None:
        shown = {star: False for star in self.groups}
        wanted = {}
        for tile in self.tiles:
            wanted[tile] = self._matches(tile.entry)
            shown[tile.entry.star] |= wanted[tile]
        for group in self.groups.values():
            group.hide()
        for tile, match in wanted.items():
            if tile.isHidden() == match:
                tile.setHidden(not match)
        for star, group in self.groups.items():
            group.setHidden(not shown[star])
        self.none.setHidden(any(shown.values()))


def pick_costumes(chosen: list[str], parent, limit: int | None = MAX_CHOSEN) -> list[str] | None:
    """Show the picker; the chosen costumes, or None if cancelled."""
    from qfluentwidgets import MessageBoxBase

    box = MessageBoxBase(parent)
    # The dialog's blurred drop shadow re-rendered the whole dialog on every
    # scroll frame (about twice the cost of the tiles themselves, 2x screens).
    box.widget.setGraphicsEffect(None)
    picker = CostumePicker(chosen, box, limit=limit)
    # Inside Fluent's dialog the tool's style sheet doesn't reach: the 清空/
    # 还原 buttons and the star chips drew black on Windows (Leo's test copy
    # 2026-12-04).  Give the picker the tool's sheet itself.
    picker.setStyleSheet(theme.style_sheet())
    box.viewLayout.addWidget(picker)
    box.yesButton.setText(t("确定"))
    box.cancelButton.setText(t("取消"))
    shell_buttons(box)
    if not box.exec():
        return None
    return list(picker.chosen)
