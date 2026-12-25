"""App fonts: the Windows UI fonts for Chinese, the bundled round font for the rest.

Chinese (简中 and 繁中) is drawn with Segoe UI, then 微软雅黑 / 微軟正黑 (Leo
2026-12-23 「檢中繁中都換回去」, after a day with the round font).

"YES-BD2 Round" (cut from Chiron GoRound TC by ``tools/build_round_font.py``)
came with the 2026-12-22 interface and stays for English, Japanese and Korean.
Its Regular, SemiBold (titles) and ExtraLight (big numbers) are real faces, so
Windows never thickens a stroke by itself.  A character it lacks falls through
to the Windows font of the app language, then to Noto.

The quest-style colour tokens that used to live here went with the old task
pages (2026-10-04); the new shell keeps its own in ``src/ui/shell/theme.py``.

Noto Sans replaced MiSans on 2026-10-05 (MiSans put some horizontal strokes
between two pixel rows).  Noto had the same kind of fault: it carries no
pixel-fitting (hinting) data, so at the window's small sizes Windows drew its
horizontal strokes two pixels thick and its vertical strokes one pixel, uneven
inside every character (Leo 2026-10-27, checked on the 2K PC at 125 %).  The
Windows UI fonts are fitted to the pixel grid, every stroke comes out the same
width; MaaEnd looks even for the same reason (Segoe UI, then 微软雅黑).

Noto stays at the end for a Windows without those fonts.
"""

from __future__ import annotations

from pathlib import Path

from src.ui import text_fit

_ROUND = "YES-BD2 Round"
# Qt keeps the fallback fonts of the first text drawn, by the FIRST family of
# the stack: after 简中 to 繁中 without reopening, 「Segoe UI」 still fell to
# 微软雅黑 (Leo 2026-12-26 「繁體也會」; 111 of 111 texts on 首頁 and 設定).
# Font names have no case, that memory does: each language spells its own.
_LATIN_SIMPLIFIED = "Segoe Ui"
_LATIN_TRADITIONAL = "Segoe uI"
_ROUND_JAPANESE = "YES-BD2 round"
_ROUND_KOREAN = "YES-BD2 rounD"
_NOTO = ("Noto Sans TC", "Noto Sans SC")

_TRADITIONAL_FAMILIES = (
    _LATIN_TRADITIONAL,
    "Microsoft JhengHei UI",
    "Microsoft YaHei UI",
    *_NOTO,
)
# English, and every language without its own stack below.
APP_FONT_FAMILIES = (_ROUND, "Segoe UI", *_TRADITIONAL_FAMILIES[1:])
_SIMPLIFIED_FAMILIES = (
    _LATIN_SIMPLIFIED,
    "Microsoft YaHei UI",
    "Microsoft JhengHei UI",
    "Noto Sans SC",
    "Noto Sans TC",
)
_JAPANESE_FAMILIES = (
    _ROUND_JAPANESE,
    "Segoe UI",
    "Yu Gothic UI",
    "Meiryo UI",
    "Microsoft JhengHei UI",
    *_NOTO,
)
_KOREAN_FAMILIES = (
    _ROUND_KOREAN,
    "Segoe UI",
    "Malgun Gothic",
    "Microsoft JhengHei UI",
    *_NOTO,
)
_FONT_FILES = (
    "YesBD2Round-Regular.ttf",
    "YesBD2Round-SemiBold.ttf",
    "YesBD2Round-ExtraLight.ttf",
    "NotoSansTC-VF.ttf",
    "NotoSansSC-VF.ttf",
)
_SIMPLIFIED_LOCALES = frozenset({"zh_CN", "zh_SG"})
_TRADITIONAL_LOCALES = frozenset({"zh_TW", "zh_HK", "zh_MO"})


def _app_locale_name() -> str:
    """The language the app shows (its own setting, else the system's)."""
    try:
        from ok.ui.qt.common.config import Language, cfg
        from PySide6.QtCore import QLocale

        language = cfg.get(cfg.language)
        locale = QLocale.system() if language == Language.AUTO else language.value
        return locale.name()
    except Exception:
        return ""


def chinese_script(locale_name: str | None = None) -> str:
    """Which Chinese ``locale_name`` is written in, "" for the round font's languages."""
    name = _app_locale_name() if locale_name is None else locale_name
    if name in _SIMPLIFIED_LOCALES:
        return text_fit.SIMPLIFIED
    return text_fit.TRADITIONAL if name in _TRADITIONAL_LOCALES else ""


def font_families(locale_name: str | None = None) -> tuple[str, ...]:
    """The font stack for ``locale_name`` (default: the app's language)."""
    name = _app_locale_name() if locale_name is None else locale_name
    if name in _SIMPLIFIED_LOCALES:
        return _SIMPLIFIED_FAMILIES
    if name in _TRADITIONAL_LOCALES:
        return _TRADITIONAL_FAMILIES
    if name.startswith("ja"):
        return _JAPANESE_FAMILIES
    if name.startswith("ko"):
        return _KOREAN_FAMILIES
    return APP_FONT_FAMILIES


# The stack in use, as QSS writes it; another language puts in its own.
_framework = {"families": ""}


def _install_framework_fonts(families_list: tuple[str, ...]) -> None:
    """Keep upstream QSS from overriding the application's UI font families."""
    from ok.ui.qt.common.style_sheet import StyleSheet
    from ok.ui.qt.start.LogWindow import LogWindow
    from ok.ui.qt.util import app as app_module

    _framework["families"] = ", ".join(f"'{family}'" for family in families_list)
    if getattr(StyleSheet, "_bd2_fonts_installed", False):
        return
    original_content = StyleSheet.content
    original_log_theme = LogWindow._apply_theme
    original_init = app_module.init_app_config

    def content(self, *args, **kwargs):
        families = _framework["families"]
        qss = original_content(self, *args, **kwargs)
        qss = qss.replace("'Segoe UI', 'Microsoft YaHei', 'PingFang SC'", families)
        qss = qss.replace(
            '"Segoe UI SemiBold", "Microsoft YaHei", \'PingFang SC\'',
            families,
        )
        return qss.replace("'Microsoft YaHei Light'", families + "; font-weight: 300")

    def log_theme(self):
        original_log_theme(self)
        self.status_label.setStyleSheet(f"font-family: {_framework['families']};")

    def init_app_config():
        result = original_init()
        apply_app_font()
        return result

    # StrongBodyLabel (the old cards' titles) is 14 px DemiBold: the bars
    # of dense characters run together, so plain weight (theme.strong).
    from qfluentwidgets import StrongBodyLabel, getFont

    StrongBodyLabel.getFont = lambda self: getFont(14)

    StyleSheet.content = content
    LogWindow._apply_theme = log_theme
    app_module.init_app_config = init_app_config
    StyleSheet._bd2_fonts_installed = True


def apply_app_font(locale_name: str | None = None) -> None:
    """Apply the project font stack before qfluentwidgets builds controls
    (``locale_name``: see :func:`font_families`)."""
    # Importing the app config first ensures its ui_config.json load cannot
    # overwrite the project stack after this call.
    from ok.ui.qt.common.config import cfg as _cfg  # noqa: F401
    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import setFontFamilies

    families = list(font_families(locale_name))
    text_fit.use(chinese_script(locale_name), text_fit.screen_scale())
    setFontFamilies(families, save=False)
    _install_framework_fonts(tuple(families))

    app = QApplication.instance()
    if app is None:
        return
    if not app.property("bd2_bundled_font_loaded"):
        from PySide6.QtGui import QFontDatabase

        folder = Path(__file__).resolve().parents[2] / "assets/fonts"
        font_ids = [QFontDatabase.addApplicationFont(str(folder / name)) for name in _FONT_FILES]
        app.setProperty("bd2_bundled_font_loaded", all(font_id >= 0 for font_id in font_ids))
    font = app.font()
    font.setFamilies(families)
    font.setHintingPreference(text_fit.hinting())
    app.setFont(font)
