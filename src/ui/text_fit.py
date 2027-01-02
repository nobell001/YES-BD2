"""Even strokes: which text sizes and which font fitting suit this screen.

微软雅黑 and 微軟正黑 snap every horizontal stroke to whole pixels.  Small text
gets 1 px strokes, large text 2 px; in between one character mixes both, and
the text looks uneven (Leo 2026-12-26 「好像字體筆劃粗細不一」: 「每日结算」 at
15 px on a 150 % screen, two strokes of 每 1 px and two 2 px).

Measured on Leo's 4K PC (real screen pixels = text size x screen scale):

- 微软雅黑: even up to 21, mixed from 22 to 27, even again from 28 to 36 with
  full fitting;
- 微軟正黑: even up to 27, mixed from 28 on.

So a mixed size moves to a clean one beside it, and where the common sizes are
all mixed (175 % and up) the fonts are drawn smooth instead of snapped.  The
round font of the other languages is fitted by hand and stays as it is.
"""

from __future__ import annotations

SIMPLIFIED = "simplified"
TRADITIONAL = "traditional"

# The largest size (screen pixels) whose strokes are all 1 px.
_CLEAN = {SIMPLIFIED: 21.0, TRADITIONAL: 27.0}
# Where the mixed sizes go: 15 px is the text of rows and buttons.  From 17 px
# on Windows draws smooth by itself.
_SMALLER_FIRST = {15: 14, 16: 17}

_now = {"script": "", "scale": 1.0}


def use(script: str, scale: float) -> None:
    """The Chinese script on screen ("" = none) and the screen's scale (1.5 = 150 %)."""
    _now["script"] = script
    _now["scale"] = scale


def screen_scale() -> float:
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen() if QGuiApplication.instance() else None
    return float(screen.devicePixelRatio()) if screen is not None else 1.0


def text_px(px: int) -> int:
    """``px``, or the clean size beside it when this screen would mix strokes."""
    clean = _CLEAN.get(_now["script"])
    scale = _now["scale"]
    # Past the point where 14 px is mixed too, hinting() does the work.
    if clean is None or px * scale <= clean or 14 * scale > clean:
        return px
    return _SMALLER_FIRST.get(px, px)


def hinting():
    """How the fonts are fitted to the pixels on this screen."""
    from PySide6.QtGui import QFont

    clean = _CLEAN.get(_now["script"])
    scale = _now["scale"]
    if clean is None or 14 * scale <= clean:
        return QFont.HintingPreference.PreferDefaultHinting
    if _now["script"] == SIMPLIFIED and scale >= 2:
        return QFont.HintingPreference.PreferFullHinting
    return QFont.HintingPreference.PreferNoHinting


# Where letters stand in their line.  Centring the line's box leaves them low,
# and an icon beside them looks too high (Leo 2027-01-02 「警告頁面 驚嘆號圖沒有
# 對齊 明顯偏高」).  Measured on Leo's PC at 14 px: 微软雅黑 1.3 px low, 微軟正黑
# 0.5 px, Segoe UI's own letters and digits 0.9 px, the round font 0.1 px.
_SAMPLES = ("国", "H")
_low_by: dict[tuple, float] = {}


def lift(font) -> float:
    """How many px to raise a line of ``font`` so that its letters' own middle
    is where the line's middle was.  One number for Chinese, letters and
    digits alike: words side by side stay on one baseline."""
    from PySide6.QtGui import QFont, QFontInfo, QFontMetricsF

    key = (tuple(font.families()) or font.family(), int(font.weight()))
    share = _low_by.get(key)
    if share is None:
        big = QFont(font)
        big.setPixelSize(1000)
        metrics = QFontMetricsF(big)
        middle = (metrics.descent() - metrics.ascent()) / 2
        inks = [metrics.tightBoundingRect(sample).center().y() for sample in _SAMPLES]
        share = _low_by[key] = (sum(inks) / len(inks) - middle) / 1000
    size = font.pixelSize()
    return share * (size if size > 0 else QFontInfo(font).pixelSize())


def ink_middle(font, text: str) -> float:
    """The middle of the letters of ``text`` itself, from their baseline (above
    it = negative), for a name that stands alone beside a logo.  Tails below
    the line (g, p) do not count."""
    from PySide6.QtGui import QFont, QFontInfo, QFontMetricsF

    body = "".join(c for c in text if c.isalnum() and c not in "gjpqy") or text
    # Small letters are measured in whole px: take the number from big ones.
    big = QFont(font)
    big.setPixelSize(1000)
    size = font.pixelSize() if font.pixelSize() > 0 else QFontInfo(font).pixelSize()
    return QFontMetricsF(big).tightBoundingRect(body).center().y() * size / 1000


def lifted(rect, font):
    """``rect`` for drawing one line of ``font`` centred in it from top to
    bottom, by its letters instead of its line box."""
    from PySide6.QtCore import QRectF

    return QRectF(rect).translated(0, -lift(font))


def draw(painter, rect, flags, text: str) -> None:
    """``painter.drawText`` with the letters in the middle of ``rect``."""
    painter.drawText(lifted(rect, painter.font()), flags, text)
