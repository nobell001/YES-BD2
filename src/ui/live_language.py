"""The app's language changed while it is open (Leo 2026-12-23 「有沒有辦法讓
切語言不要重開」).

ok-script loads the language once, as the app starts: Qt's own words
(``QTranslator``), the project's catalog (``app.po_translation``) and the
fonts.  :func:`load` puts another language in all of them.  Text already on
screen does not follow by itself; the main window makes its pages again
(``Shell.change_language``).
"""

from __future__ import annotations

import re

from ok import Logger
from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

logger = Logger.get_logger(__name__)


def saved_locale() -> QLocale:
    """The language the player picked (设置 → 语言)."""
    from ok.ui.qt.common.config import cfg

    return cfg.get(cfg.language).value


def load(app, locale: QLocale) -> None:
    """Every text made from now on is in ``locale``; ``app`` is ok's App.

    The catalog is read first: when that fails nothing has changed yet.
    """
    from ok import og
    from ok.core.translation import get_translations

    from src.ui.quest_theme import apply_app_font

    try:
        catalog = get_translations(locale.name())
        catalog.install()
    except OSError:
        catalog = "Failed"  # ok's own mark for a language without a catalog
    _load_qt_words(locale)
    app.po_translation = catalog
    app.locale = locale
    executor = getattr(og, "executor", None)
    if executor is not None:
        executor.locale = locale
    _forget_kept_words()
    apply_app_font(locale.name())
    logger.info(f"language is now {locale.name()}")


def _load_qt_words(locale: QLocale) -> None:
    """ok's own words (its ``:/i18n`` files), as its init_app_config does."""
    app = QCoreApplication.instance()
    if app is None:
        return
    old = [child for child in app.children() if isinstance(child, QTranslator)]
    new = QTranslator(app)
    if new.load(locale.name(), ":/i18n"):
        app.installTranslator(new)
    else:
        new.deleteLater()
    for translator in old:
        app.removeTranslator(translator)
        translator.deleteLater()


def _forget_kept_words() -> None:
    """Words put together once and kept, in the language of that moment."""
    from src.ui.shell import costume_picker

    costume_picker.entries.cache_clear()


# ------------------------------------------------------------ ok's update card

# What ok's update card (kept inside 设置) can show; it is not made again: it
# holds the version list and maybe a check going on.
CARD_WORDS = (
    "Check Test Version",
    "Check for updates",
    "Update",
    "Downgrade",
    "Current version",
    "Download",
    "Version",
    "Click to check for updates",
    "Checking for updates…",
    "No versions are available.",
    "No updates available.",
    "Update checking is not supported by this PyAppify version.",
    "Updating is not supported by this PyAppify version.",
    "Update-note calculation is not supported.",
    "Update request accepted. The app will restart to apply it.",
    "Starting change to {version}…",
    "Failed to check for updates: {error}",
    "Failed to change version: {error}",
    "Failed to calculate update notes: {error}",
)
CARD_PARTS = (
    "test_version_checkbox",
    "check_button",
    "update_button",
    "download_button",
    "version_label",
    "status_label",
)


def card_words(card) -> dict[str, str]:
    """source -> how the card says it now; read before the language changes."""
    return {source: card.tr(source) for source in CARD_WORDS}


def retranslate_card(card, before: dict[str, str]) -> None:
    """Say again, in the language loaded now, what the card says."""
    from src.ui.quest_theme import font_families

    families = list(font_families(_locale_name()))
    for name in CARD_PARTS:
        part = getattr(card, name, None)
        if part is None:
            continue
        part.setText(_again(card, part.text(), before))
        _refont(part, families)
    combo = getattr(card, "version_combo", None)
    if combo is not None:
        _refont(combo, families)


def _again(card, shown: str, before: dict[str, str]) -> str:
    for source, words in before.items():
        if "{" not in source:
            if words == shown:
                return card.tr(source)
            continue
        blank = re.search(r"\{([a-z]+)\}", source).group(1)
        head, found, tail = words.partition("{" + blank + "}")
        if found and shown.startswith(head) and shown.endswith(tail):
            filled = shown[len(head) : len(shown) - len(tail)]
            return card.tr(source).replace("{" + blank + "}", filled)
    return shown


def _refont(widget, families: list[str]) -> None:
    font = widget.font()
    font.setFamilies(families)
    widget.setFont(font)


def _locale_name() -> str | None:
    from ok import og

    from src.ui.traditional import _locale_name as name

    return name(getattr(og, "app", None)) or None
