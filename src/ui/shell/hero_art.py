"""The thin line drawing behind each page's banner (Leo 2026-12-22 design).

Drawn on a 640 x 172 sheet pinned to the banner's top right; the start
buttons cover its right 230 px, so each drawing's subject sits near x = 276.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QTransform

from src.ui.shell import theme

SHEET = (640.0, 172.0)
STROKE = 1.25
# How strong a line is: the main shape, its helpers, the faint background.
STRONG, SOFT, FAINT = 0.62, 0.34, 0.18
CENTRE_X = 276.0


class Line:
    """One path; ``filled`` paths hide what lies behind them (coins, cards)."""

    def __init__(self, path: QPainterPath, strength: float, filled: bool = False):
        self.path, self.strength, self.filled = path, strength, filled


class Dot:
    def __init__(self, x: float, y: float, radius: float = 3.0):
        self.x, self.y, self.radius = x, y, radius


def _at(x: float, y: float, radius: float, degrees: float) -> tuple[float, float]:
    angle = math.radians(degrees)
    return x + radius * math.sin(angle), y - radius * math.cos(angle)


def _ring(x: float, y: float, radius: float, strength: float) -> Line:
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), radius, radius)
    return Line(path, strength)


def _poly(points, strength: float) -> Line:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    return Line(path, strength)


def _today() -> list:
    """A 24-hour dial with its hand on 21:00."""
    x, y = CENTRE_X, 176.0
    parts = [_ring(x, y, 96, SOFT), _ring(x, y, 142, STRONG)]
    parts += [_ring(x, y, 178, FAINT), _ring(x, y, 250, FAINT)]
    for mark in range(48):
        whole = mark % 4 == 0
        inner = _at(x, y, 124 if whole else 134, mark * 7.5)
        parts.append(_poly([inner, _at(x, y, 142, mark * 7.5)], STRONG if whole else SOFT))
    parts.append(_poly([(x, y), _at(x, y, 112, -45)], STRONG))
    end = _at(x, y, 142, -45)
    return [*parts, Dot(*end, 5), _ring(*end, 11, SOFT)]


def _trade() -> list:
    """Stacks of coins, each higher than the last."""
    parts: list = []
    for x, coins in ((104, 2), (182, 4), (260, 8), (338, 6), (416, 10), (494, 12), (572, 11)):
        for index in range(coins):
            base = 168 - index * 13
            path = QPainterPath(QPointF(x - 32, base))
            path.arcTo(QRectF(x - 32, base - 11, 64, 22), 180, 180)
            path.lineTo(x + 32, base - 9)
            path.arcTo(QRectF(x - 32, base - 20, 64, 22), 0, -180)
            path.closeSubpath()
            parts.append(Line(path, 0.7 if index == coins - 1 else 0.4, filled=True))
        top = 159 - (coins - 1) * 13
        for wide, high, strength in ((32, 11, STRONG), (20, 6.5, FAINT)):
            path = QPainterPath()
            path.addEllipse(QPointF(x, top), wide, high)
            parts.append(Line(path, strength))
    return parts


def _map() -> list:
    """Contour lines of two hills."""
    parts: list = []
    for x, y, a, b, width in ((262, 92, 0.6, 1.1, 15), (540, 60, 2.2, 0.2, 17)):
        for ring in range(1, 8):
            points = []
            for degrees in range(0, 361, 6):
                angle = math.radians(degrees)
                wave = 0.16 * math.sin(2 * angle + a) + 0.09 * math.sin(3 * angle + b + ring * 0.12)
                radius = ring * width * (1 + wave)
                points.append((x + radius * 1.45 * math.cos(angle), y + radius * math.sin(angle)))
            strength = FAINT if ring == 7 else STRONG if ring % 3 == 1 else SOFT
            parts.append(_poly(points, strength))
    return [*parts, Dot(112, 150, 5), Dot(268, 88, 5), Dot(404, 50, 5)]


def _story() -> list:
    """Arrows that keep going forward."""
    parts = [_ring(CENTRE_X, 86, 66, SOFT), _ring(CENTRE_X, 86, 122, FAINT)]
    parts.append(_ring(CENTRE_X, 86, 190, FAINT))
    for index in range(9):
        x = 62 + index * 46
        strength = STRONG if index in (4, 5) else FAINT if index > 6 or index < 1 else SOFT
        parts.append(_poly([(x, 26), (x + 60, 86), (x, 146)], strength))
    return parts


def _talos() -> list:
    """Nine stages, a nine-pointed star."""
    x, y = CENTRE_X, 96.0
    parts: list = [_ring(x, y, 132, FAINT), _ring(x, y, 118, SOFT), _ring(x, y, 40, SOFT)]
    nine = [_at(x, y, 118, index * 40) for index in range(9)]
    for index in range(9):
        parts.append(_poly([nine[index], nine[(index + 4) % 9]], STRONG))
        parts.append(_poly([nine[index], nine[(index + 2) % 9]], FAINT))
        parts.append(Dot(*nine[index], 3.5))
    return [*parts, _ring(x, y, 200, FAINT), _ring(x, y, 290, FAINT)]


def _gacha() -> list:
    """Ten cards at once, one of them drawn."""
    x = CENTRE_X
    parts: list = [_ring(x, 300, 292, FAINT), _ring(x, 300, 120, FAINT)]
    for index in range(10):
        hit = index == 5
        turn = QTransform().translate(x, 300).rotate((index - 4.5) * 9.5).translate(-x, -300)
        if hit:
            turn = turn.translate(0, -20)
        card = QPainterPath()
        card.addRoundedRect(QRectF(x - 29, 52, 58, 92), 8, 8)
        parts.append(Line(turn.map(card), 0.95 if hit else 0.42, filled=True))
        gem = QPainterPath(QPointF(x, 80))
        for px, py in ((x + 11, 98), (x, 116), (x - 11, 98)):
            gem.lineTo(px, py)
        gem.closeSubpath()
        parts.append(Line(turn.map(gem), STRONG if hit else FAINT))
        if hit:
            centre = turn.map(QPointF(x, 98))
            parts.append(Dot(centre.x(), centre.y(), 4))
    return parts


def _powder() -> list:
    """A heap of powder, and grains that glitter over it."""
    parts: list = []
    for size, strength in ((1.0, STRONG), (0.8, SOFT), (0.6, SOFT), (0.4, FAINT), (1.25, FAINT)):
        points = []
        for x in range(-300, 301, 6):
            height = 138 * size * math.exp(-((x / (105 * size)) ** 2) / 1.6)
            points.append((CENTRE_X + x, 176 - height))
        parts.append(_poly(points, strength))
    for x, y, size, strength in (
        (128, 74, 13, STRONG), (84, 122, 7, SOFT), (170, 30, 8, SOFT), (388, 40, 12, STRONG),
        (432, 92, 7, SOFT), (478, 34, 6, FAINT), (36, 60, 6, FAINT), (548, 78, 10, SOFT),
    ):
        star = QPainterPath(QPointF(x, y - size))
        for px, py in ((x + size, y), (x, y + size), (x - size, y), (x, y - size)):
            star.quadTo(QPointF(x, y), QPointF(px, py))
        parts.append(Line(star, strength))
    return [*parts, Dot(106, 98, 3), Dot(410, 68, 3), Dot(154, 52, 2.5), Dot(456, 62, 2.5)]


def _settings() -> list:
    """A gear wheel, its hub and spokes."""
    x, y = 300.0, 96.0
    parts: list = [_ring(x, y, 52, STRONG), _ring(x, y, 92, SOFT), _ring(x, y, 138, STRONG)]
    parts += [_ring(x, y, 196, FAINT), _ring(x, y, 262, FAINT)]
    teeth = []
    for tooth in range(24):
        radius = 138 if tooth % 2 else 158
        teeth += [_at(x, y, radius, tooth * 15 - 5), _at(x, y, radius, tooth * 15 + 5)]
    parts.append(_poly([*teeth, teeth[0]], STRONG))
    for spoke in range(6):
        parts.append(_poly([_at(x, y, 52, spoke * 60), _at(x, y, 92, spoke * 60)], SOFT))
    return parts


def _soul() -> list:
    """The 7 x 7 board seen from above its corner, a few cells taken."""
    x, y, cell = CENTRE_X, 96.0, 30.0

    def at(column: float, row: float) -> tuple[float, float]:
        return x + (column - row) * cell, y + (column + row - 7) * cell * 0.5

    parts = [_poly([at(0, 0), at(7, 0), at(7, 7), at(0, 7), at(0, 0)], STRONG)]
    for line in range(1, 7):
        parts.append(_poly([at(line, 0), at(line, 7)], FAINT if line % 2 else SOFT))
        parts.append(_poly([at(0, line), at(7, line)], FAINT if line % 2 else SOFT))
    for column, row in ((1, 2), (5, 1), (2, 5), (6, 4)):
        corners = [
            at(column, row),
            at(column + 1, row),
            at(column + 1, row + 1),
            at(column, row + 1),
        ]
        parts.append(_poly([*corners, corners[0]], STRONG))
        parts.append(Dot(*at(column + 0.5, row + 0.5), 2.5))
    return parts


_DRAWINGS = {
    "today": _today,
    "trade": _trade,
    "map": _map,
    "story": _story,
    "talos": _talos,
    "gacha": _gacha,
    "powder": _powder,
    "settings": _settings,
    "soul": _soul,
    "soul_tw": _soul,
    "soul_en": _soul,
    "soul_ja": _soul,
    "soul_ko": _soul,
}


@lru_cache(maxsize=None)
def drawing(name: str) -> tuple:
    make = _DRAWINGS.get(name)
    return tuple(make()) if make else ()


def paint(painter: QPainter, area: QRectF, name: str) -> None:
    """Draw ``name`` into ``area`` (the banner), pinned to its top right."""
    parts = drawing(name)
    if not parts:
        return
    width, height = SHEET
    scale = max(640.0 / width, area.height() / height)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(
        area.right() - width * scale, area.top() + (area.height() - height * scale) / 2
    )
    painter.scale(scale, scale)
    ground = theme.color("hero")
    for part in parts:
        if isinstance(part, Dot):
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary"))
            painter.drawEllipse(QPointF(part.x, part.y), part.radius, part.radius)
            continue
        pen = QPen(theme.color("primary", part.strength), STROKE)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(ground if part.filled else Qt.NoBrush)
        painter.drawPath(part.path)
    painter.restore()
