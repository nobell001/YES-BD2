"""Find icons that do not sit on the middle of the words beside them, or not in
the middle of their own button or tile (offscreen Qt, no pictures compared).

Leo 2027-01-02: 「警告頁面 驚嘆號圖沒有對齊 明顯偏高」, then 「看還有沒有這種圖示
都會水平或垂直跑掉的」.  The window is painted onto a device that only writes
down what is drawn: every word with the baseline it really got, every icon with
the part of its square that has lines.  So it holds for any font, text size and
Windows scaling, and for words and icons a widget paints by itself.

What is compared is what the eye sees: the letters' own middle (tails of g, p,
y left out), not the line's box, which leaves Chinese about 1 px low.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest import mock

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QFont,
    QFontInfo,
    QFontMetricsF,
    QImage,
    QPaintDevice,
    QPaintEngine,
    QPainter,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from src.ui.shell import icons

# How far an icon may be off before anybody sees it (logical px); beside a block
# of two or more lines a little further, more for a tile of LARGE px there and
# for a picture from the game (a fish or a dish fills its square unevenly).
# At 100 % letters stand on whole px, which alone moves them up to half a px.
TOLERANCE = 1.0
BLOCK_TOLERANCE = 1.4
LARGE = 24
LARGE_TOLERANCE = 2.5
PICTURE = "(picture)"
# Words further away than this belong to something else.
NEAR = 34
# A picture bigger than this is no icon.
BIGGEST = 40
_TAILS = frozenset("gjpqyQ,;，、。()（）[]「」|/_…")


@dataclass
class Mark:
    """One thing drawn: ``box`` is where it has ink, in the window's px."""

    what: str
    box: QRectF
    size: float = 0.0  # a word's line height, an icon's square
    square: QRectF = field(default_factory=QRectF)
    baseline: float = 0.0

    @property
    def middle(self) -> QPointF:
        return self.box.center()


_ink_cache: dict = {}


def _ink(image: QImage) -> QRectF:
    """The part of ``image`` with ink, as fractions of its size."""
    image = image.convertToFormat(QImage.Format_Alpha8)
    wide, high = image.width(), image.height()
    data = bytes(image.constBits())
    line = image.bytesPerLine()
    rows = [y for y in range(high) if max(data[y * line : y * line + wide], default=0) > 60]
    columns = [x for x in range(wide) if any(data[y * line + x] > 60 for y in rows)]
    if not rows or not columns:
        return QRectF()
    left, top = columns[0] / wide, rows[0] / high
    return QRectF(left, top, (columns[-1] + 1) / wide - left, (rows[-1] + 1) / high - top)


def icon_ink(name: str) -> QRectF:
    """Where the icon called ``name`` has lines inside its square (0 to 1)."""
    if name not in _ink_cache:
        picture = QPixmap(192, 192)
        picture.setDevicePixelRatio(1)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        _REAL_PAINT(painter, QRectF(0, 0, 192, 192), name, "#000000")
        painter.end()
        _ink_cache[name] = _ink(picture.toImage())
    return _ink_cache[name]


_REAL_PAINT = icons.paint


def _part(square: QRectF, ink: QRectF) -> QRectF:
    return QRectF(
        square.x() + ink.x() * square.width(),
        square.y() + ink.y() * square.height(),
        ink.width() * square.width(),
        ink.height() * square.height(),
    )


def words_ink(text: str, font) -> QRectF:
    """Where ``text`` has ink around its baseline, tails left out."""
    body = "".join(c for c in text if c not in _TAILS and not c.isspace()) or text
    if body.isascii():
        body += "H"  # 「runs」 stands on the same baseline as 「Runs」
    metrics = QFontMetricsF(font)
    ink = metrics.tightBoundingRect(body)
    wide = metrics.tightBoundingRect(text.strip())
    # Small letters are measured in whole px: take the height from big ones.
    big = QFont(font)
    big.setPixelSize(1000)
    size = QFontInfo(font).pixelSize() / 1000
    tall = QFontMetricsF(big).tightBoundingRect(body)
    return QRectF(ink.x(), tall.y() * size, wide.width(), tall.height() * size)


class _Engine(QPaintEngine):
    def __init__(self):
        super().__init__(QPaintEngine.PaintEngineFeature.AllFeatures)
        self.place = QTransform()
        self.words: list[Mark] = []
        self.icons: list[Mark] = []
        # The icon being painted: its name, its square, the painter's own px.
        self.icon: tuple[str, QRectF] | None = None

    def begin(self, _device):
        return True

    def end(self):
        return True

    def type(self):
        return QPaintEngine.Type.User

    def updateState(self, state):
        if state.state() & QPaintEngine.DirtyFlag.DirtyTransform:
            self.place = QTransform(state.transform())

    def drawTextItem(self, at, item):
        text, font = item.text(), item.font()
        if not text.strip():
            return
        ink = words_ink(text, font).translated(at)
        height = QFontMetricsF(font).height()
        word = Mark(text, self.place.mapRect(ink), height, baseline=self.place.map(at).y())
        last = self.words[-1] if self.words else None
        # A line that needs a second font comes in pieces.
        if (
            last is not None
            and abs(last.baseline - word.baseline) < 0.5
            and -2 <= word.box.left() - last.box.right() <= height / 2
        ):
            last.what += text
            last.box = last.box.united(word.box)
            return
        self.words.append(word)

    def drawPixmap(self, rect, pixmap, _source):
        box = self.place.mapRect(QRectF(rect))
        if not 6 <= box.width() <= BIGGEST or abs(box.width() - box.height()) > 1:
            return
        key = pixmap.cacheKey()
        if key not in _ink_cache:
            _ink_cache[key] = _ink(pixmap.toImage())
        ink = _ink_cache[key]
        if not ink.isEmpty():
            self.icons.append(Mark(PICTURE, _part(box, ink), box.width(), box))

    def drawImage(self, *_):
        pass

    def drawPath(self, _):
        pass

    def drawPolygon(self, *_):
        pass

    def drawRects(self, *_):
        # Only the engine knows where a child widget really is; paint() below
        # draws each icon as one rectangle to ask it.
        if self.icon is None:
            return
        name, rect = self.icon
        self.icon = None
        square = self.place.mapRect(rect)
        ink = icon_ink(name)
        if not ink.isEmpty() and rect.width() <= BIGGEST:
            self.icons.append(Mark(name, _part(square, ink), rect.width(), square))

    def drawLines(self, *_):
        pass

    def drawEllipse(self, *_):
        pass


class _Notebook(QPaintDevice):
    def __init__(self, widget: QWidget):
        super().__init__()
        self.engine = _Engine()
        self._size = widget.size()
        self._ratio = widget.devicePixelRatioF()
        self._dpi = widget.logicalDpiX()

    def paintEngine(self):
        return self.engine

    def metric(self, which):
        kind = QPaintDevice.PaintDeviceMetric
        return {
            kind.PdmWidth: self._size.width(),
            kind.PdmHeight: self._size.height(),
            kind.PdmDevicePixelRatio: 1,
            kind.PdmDevicePixelRatioScaled: int(QPaintDevice.devicePixelRatioFScale()),
            kind.PdmDepth: 32,
            kind.PdmNumColors: 1 << 24,
        }.get(which, self._dpi)


def drawn(root: QWidget) -> tuple[list[Mark], list[Mark]]:
    """(words, icons) ``root`` paints right now, children included."""
    book = _Notebook(root)
    engine = book.engine

    def paint(painter, rect, name, colour, stroke=1.9):
        side = min(rect.width(), rect.height())
        engine.icon = (name, QRectF(rect.x(), rect.y(), side, side))
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(Qt.black)
        painter.drawRects([engine.icon[1]])
        painter.restore()
        engine.icon = None

    # A widget under an effect is drawn into a picture first, out of reach.
    effects = [w.graphicsEffect() for w in [root, *root.findChildren(QWidget)]]
    effects = [effect for effect in effects if effect is not None and effect.isEnabled()]
    for effect in effects:
        effect.setEnabled(False)
    try:
        with mock.patch.object(icons, "paint", paint):
            root.render(book, QPoint())
    finally:
        for effect in effects:
            effect.setEnabled(True)
    return engine.words, engine.icons


def _beside(icon: Mark, words: list[Mark]) -> list[Mark]:
    """The lines next to ``icon``, top to bottom: the nearest column of text
    on one side, with the lines over and under that go on from it."""
    level = []
    for word in words:
        reach = word.box.height() / 2 + icon.size * 0.4
        if abs(word.middle.y() - icon.middle.y()) > reach:
            continue
        gap = max(word.box.left() - icon.box.right(), icon.box.left() - word.box.right())
        if -2 <= gap <= NEAR:
            level.append((gap, word))
    if not level:
        return []
    nearest = min(level, key=lambda pair: pair[0])[1]

    def lined_up(word: Mark) -> bool:
        """Under or over ``nearest``: the same left edge, right edge or middle."""
        box, other = word.box, nearest.box
        return min(
            abs(box.left() - other.left()),
            abs(box.right() - other.right()),
            abs(box.center().x() - other.center().x()),
        ) <= 4

    column = sorted(filter(lined_up, words), key=lambda word: word.middle.y())
    place = column.index(nearest)
    first = last = place
    while first and _goes_on(column[first - 1], column[first]):
        first -= 1
    while last + 1 < len(column) and _goes_on(column[last], column[last + 1]):
        last += 1
    return column[first : last + 1]


def _goes_on(above: Mark, below: Mark) -> bool:
    """``below`` is the next line of the same block as ``above``."""
    return below.middle.y() - above.middle.y() <= 1.5 * max(above.size, below.size)


def _owner(root: QWidget, spot: QPointF) -> QWidget:
    return root.childAt(spot.toPoint()) or root


def _tile_size(icon: Mark, owner: QWidget) -> float:
    """An icon on its own tile counts as large as the tile."""
    tile = owner.width() if owner.width() == owner.height() <= 64 else 0
    return round(max(icon.size, tile), 1)


def offsets(root: QWidget) -> list[dict]:
    """Every icon of ``root`` with how far it is off: ``dy`` from the words
    beside it (below zero = too high), or ``dx`` / ``dy`` from the middle of
    its own small widget when it is all there is in it."""
    words, marks = drawn(root)
    owners = [_owner(root, icon.middle) for icon in marks]
    found = []
    for icon, owner in zip(marks, owners):
        parent = owner.parentWidget()
        row = {
            "icon": icon.what,
            "in": type(owner).__name__,
            "under": type(parent).__name__ if parent is not None else "",
            "size": _tile_size(icon, owner),
            "at": (round(icon.square.x(), 1), round(icon.square.y(), 1)),
        }
        # A drawing may lean inside its square (a play triangle, a plane):
        # the nearer of the square's middle and the lines' middle counts.
        middles = (icon.middle, icon.square.center())
        beside = _beside(icon, words)
        if beside:
            # Level with one of the lines, the title and the line under it, or
            # the whole block.
            levels = [word.middle.y() for word in beside]
            for last in (beside[-1], beside[min(1, len(beside) - 1)]):
                levels.append((beside[0].box.top() + last.box.bottom()) / 2)
            off = min((spot.y() - level for spot in middles for level in levels), key=abs)
            text = " / ".join(word.what for word in beside)[:40]
            found.append({**row, "text": text, "lines": len(beside), "dy": round(off, 2)})
            continue
        if owners.count(owner) > 1 or max(owner.width(), owner.height()) > 64:
            continue
        box = QRectF(QPointF(owner.mapTo(root, QPoint())), owner.size())
        if any(box.contains(word.middle) for word in words):
            continue
        dx = min((spot.x() - box.center().x() for spot in middles), key=abs)
        dy = min((spot.y() - box.center().y() for spot in middles), key=abs)
        found.append({**row, "dx": round(dx, 2), "dy": round(dy, 2)})
    return found


def problems(root: QWidget) -> list[str]:
    """One line per icon that is further off than anybody should see."""
    lines = []
    for row in offsets(root):
        dx, dy = row.get("dx", 0.0), row["dy"]
        several, large = row.get("lines", 1) > 1, row["size"] >= LARGE
        allowed = BLOCK_TOLERANCE if several else TOLERANCE
        if large and (several or row["icon"] == PICTURE):
            allowed = LARGE_TOLERANCE
        if max(abs(dx), abs(dy)) <= allowed:
            continue
        beside = f"beside {row['text']!r}" if "text" in row else "in its own widget"
        where = f"{row['in']} in {row['under']}, at {row['at'][0]:g},{row['at'][1]:g}"
        lines.append(f"{row['icon']} ({where}) {beside}: dx {dx:+}, dy {dy:+} px")
    return lines
