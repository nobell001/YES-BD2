"""Traditional Chinese display for the whole tool.

The project's texts (task names, settings, descriptions, the custom cards
and buttons) are written in Simplified Chinese and there is no zh_TW
catalog.  With the app set to Traditional Chinese, any text the catalogs
do not translate is converted with OpenCC's Taiwan profile (s2twp: 设置 ->
設定, 鼠标 -> 滑鼠).  Stored settings keep their Simplified keys; only the
display changes (user, 2026-09-27).

With the app set to Simplified Chinese, untranslated text goes through
OpenCC's t2s the same way, so a Traditional character typed into a source
text (爛装) never reaches a Simplified screen (YES-BD2 #57, 2026-10-27).
"""

from __future__ import annotations

from functools import lru_cache

TRADITIONAL_LOCALES = frozenset({"zh_TW", "zh_HK", "zh_MO"})
SIMPLIFIED_LOCALES = frozenset({"zh_CN", "zh_SG"})


def is_traditional(locale_name: str) -> bool:
    return str(locale_name).replace("-", "_") in TRADITIONAL_LOCALES


def is_simplified(locale_name: str) -> bool:
    return str(locale_name).replace("-", "_") in SIMPLIFIED_LOCALES


@lru_cache(maxsize=2)
def _converter(profile: str = "s2twp"):
    try:
        import opencc
    except ImportError:  # pragma: no cover - opencc is a project dependency
        return None
    return opencc.OpenCC(profile)


# Taiwan words OpenCC's s2twp gets wrong (GitHub issue #4's 账号 came out as
# 賬號, live 2026-10-09).
# 全屏 stays 全屏 in s2twp; Taiwan says 全螢幕 (2K live check 2026-11-13).
TAIWAN_FIXES = (
    ("賬號", "帳號"),
    ("賬戶", "帳戶"),
    ("全屏", "全螢幕"),
    # The accepted 2026-12-22 design's words: 這台桌面, 這週, 打開就跑.
    ("臺", "台"),
    ("這周", "這週"),
    ("本周", "本週"),
    ("開啟就跑", "打開就跑"),
    # Leo and the players say 家具幣 (2026-12-28 「介面也要說用家具幣補充次數」);
    # the 繁中 game itself writes 裝飾幣.
    # A text converted twice comes back as 傢俱幣.
    ("裝飾幣", "家具幣"),
    ("傢俱幣", "家具幣"),
)
# s2twp picks an office word for these; kept as the tool says them (下次刷新,
# 跑過的項目, 點擊隨機偏移).  Only where the source has the word itself.
KEPT_WORDS = (("刷新", "重新整理", "刷新"), ("项目", "專案", "項目"), ("点击", "點選", "點擊"))


@lru_cache(maxsize=4096)
def to_traditional(text: str) -> str:
    converter = _converter()
    if converter is None:
        return text
    converted = converter.convert(text)
    for wrong, right in TAIWAN_FIXES:
        converted = converted.replace(wrong, right)
    for source, wrong, right in KEPT_WORDS:
        if source in text:
            converted = converted.replace(wrong, right)
    return converted


@lru_cache(maxsize=4096)
def to_simplified(text: str) -> str:
    converter = _converter("t2s")
    return text if converter is None else converter.convert(text)


def _locale_name(app) -> str:
    locale = getattr(app, "locale", None)
    name = getattr(locale, "name", None)
    try:
        return str(name() if callable(name) else locale or "")
    except Exception:
        return ""


def wrap_tr(original):
    """A ``tr`` that converts untranslated text on a Chinese locale."""

    def tr(self, key, *args, **kwargs):
        result = original(self, key, *args, **kwargs)
        if isinstance(key, str) and key and result == key:
            locale_name = _locale_name(self)
            if is_traditional(locale_name):
                return to_traditional(key)
            if is_simplified(locale_name):
                return to_simplified(key)
        return result

    tr._bd2_traditional = True
    return tr


def install_traditional_fallback() -> bool:
    """Patch ok's App/HeadlessApp ``tr`` once; returns whether it patched."""

    import ok

    patched = False
    for name in ("App", "HeadlessApp"):
        cls = getattr(ok, name, None)
        original = getattr(cls, "tr", None)
        if original is None or getattr(original, "_bd2_traditional", False):
            continue
        cls.tr = wrap_tr(original)
        patched = True
    return patched


def ui_text(text: str) -> str:
    """Translate a label of the project's own widgets (identity without an app)."""

    try:
        from ok import og

        app = getattr(og, "app", None)
    except Exception:
        app = None
    translate = getattr(app, "tr", None)
    if translate is None:
        return text
    try:
        return translate(text)
    except Exception:
        return text
