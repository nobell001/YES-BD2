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
