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

import re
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
    # s2twp cuts these in the wrong place: 点一下游戏 -> 一下游戲 (下游),
    # 干扰 -> 幹擾, 没采到 -> 沒采到 (2027-01-02).
    ("游戲", "遊戲"),
    ("幹擾", "干擾"),
    ("沒采", "沒採"),
    ("采集", "採集"),
    # Office words nobody in Taiwan says in a game tool.
    ("窗口", "視窗"),
    ("超時", "逾時"),
    ("當前", "目前"),
    ("引數", "參數"),
    ("迴圈", "循環"),
    ("畫素", "像素"),
    ("型別", "類型"),
    ("區域性", "局部"),
    ("檢測", "偵測"),
    ("身份", "身分"),
    ("鎖屏", "鎖定"),
    ("溢位", "溢出"),
    ("點贊", "按讚"),
    ("郵箱", "信箱"),  # the 繁中 game's own word
)
# 周 as "week": 周常, 周{weekday}, 周進度.  周圍, 四周, 周年 stay.
WEEK = re.compile("(?<!四)周(?![圍年遭邊到全密])")
# An error number is a 代碼; s2twp says 程式碼 (program text).
ERROR_CODE = re.compile(r"程式碼(?=\s*(?:0x|\d|\{))")
# s2twp picks an office word for these; kept as the tool says them (下次刷新,
# 跑過的項目, 點擊隨機偏移).  Only where the source has the word itself.
KEPT_WORDS = (("刷新", "重新整理", "刷新"), ("项目", "專案", "項目"), ("点击", "點選", "點擊"), ("查看", "檢視", "查看"))
# The game's own 繁中 words: 設定 → 圖像 (2K 2026-12-31), 高級契約書, 死魂之盤.
GAME_WORDS = (("图像", "影像", "圖像"), ("高级", "高階", "高級"))
SOUL_WAGER = re.compile("(?<!死)魂之盤")


@lru_cache(maxsize=4096)
def to_traditional(text: str) -> str:
    converter = _converter()
    if converter is None:
        return text
    converted = converter.convert(text)
    for wrong, right in TAIWAN_FIXES:
        converted = converted.replace(wrong, right)
    for source, wrong, right in KEPT_WORDS + GAME_WORDS:
        if source in text:
            converted = converted.replace(wrong, right)
    converted = SOUL_WAGER.sub("死魂之盤", converted)
    return ERROR_CODE.sub("代碼", WEEK.sub("週", converted))


# Taiwan words typed into the Simplified source, as the mainland says them.
# The source keeps them: a stored setting or a catalog entry is found by its
# text.  回报, 搓粉 and the game's own 预设阵形 stay.
MAINLAND_FIXES = (
    ("视窗", "窗口"),
    ("选单", "菜单"),
    ("讯息", "消息"),
    ("滑鼠", "鼠标"),
    ("图示", "图标"),
    ("当掉", "崩溃"),
    ("当机", "崩溃"),
    ("防毒软件", "杀毒软件"),
    ("资料夹", "文件夹"),
    ("帐号", "账号"),
    ("帐户", "账户"),
)


def mainland_words(text: str) -> str:
    for wrong, right in MAINLAND_FIXES:
        text = text.replace(wrong, right)
    return text


@lru_cache(maxsize=4096)
def to_simplified(text: str) -> str:
    converter = _converter("t2s")
    return text if converter is None else mainland_words(converter.convert(text))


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
