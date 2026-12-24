import re
import unicodedata
from difflib import SequenceMatcher


def normalize_ocr_text(value: object, *, alnum_only: bool = False) -> str:
    """Normalize OCR text while preserving the punctuation used by regex callers."""
    lowered = str(value).lower()
    if alnum_only:
        return "".join(character for character in lowered if character.isalnum())
    return "".join(lowered.split())


def plain_latin(text: object) -> str:
    """Accents off the Latin letters inside a word, the length unchanged: on
    the English client OCR reads a plain E as É now and then (a preset 「TESTA」
    as 「TÉSTA」, 「Recèntly Used」, 2K 2026-12-24).  A lone 「à」 (an icon) and
    every other script stay."""
    text = str(text or "")
    if text.isascii():
        return text
    chars = list(text)
    for index, char in enumerate(text):
        base = unicodedata.normalize("NFD", char)[0]
        beside = text[max(0, index - 1) : index] + text[index + 1 : index + 2]
        if base != char and base.isascii() and base.isalpha() and any(c.isascii() and c.isalpha() for c in beside):
            chars[index] = base
    return "".join(chars)


# OCR cuts the last character of a long label at the edge of its box: the quick
# bar's 「活动游戏卡」 read 「活动游戏」 on a 1080p window and the open page was
# never confirmed (问题摘要 2026-10-27, 每周跑图 Q_sp13).
CUT_LABEL_MIN_CHARS = 4


def keyword_read(keyword: str, normalized_text: str) -> bool:
    """``keyword`` in already-normalized OCR text, a long one also with its last character cut."""
    if keyword in normalized_text:
        return True
    return len(keyword) >= CUT_LABEL_MIN_CHARS and keyword[:-1] in normalized_text


# A word that is a screen's title or a key's label (DEFEAT, VICTORY, REWARD,
# SPACE, TAB) stands in a box of its own on every client.  The English client
# also has these words inside sentences: 「Use your Characters' skills to defeat
# your enemies!」 over a running battle was taken for a lost one (推剧情, 2K
# 2026-12-24).  This many other characters (an icon read as a letter, a count)
# may share the box, but no second word: the mission line 「Defeat Ran」 under
# VICTORY made a won battle a lost one (推剧情, 2K 2026-12-24).
TITLE_WORD_EXTRA = 4
_LATIN_WORD = re.compile(r"[a-z]{2,}")


def title_word_read(boxes, words) -> bool:
    """One of ``words`` is a box of its own, not a word of a longer line."""
    wanted = [normalize_ocr_text(word) for word in words]
    for box in boxes or ():
        name = rest = normalize_ocr_text(getattr(box, "name", ""))
        for word in wanted:
            rest = rest.replace(word, " ")
        left = rest.replace(" ", "")
        if rest != name and len(left) <= TITLE_WORD_EXTRA and not _LATIN_WORD.search(rest):
            return True
    return False


def word_centre_x(box, words, text: object = None) -> float | None:
    """x of one of ``words`` inside an OCR box, which may hold the labels of
    neighbouring icons too: the share of the text before the word, of the
    box's width.  ``text`` is the box's text as the caller reads it (繁→简
    keeps one character per character), else the box's own name.

    主页's icon rows put labels side by side and OCR joins them into one box
    (2K clone 「战术教材通行证快速狩猎」; 2K daily 2026-12-18 「公会联合战重复战斗」,
    whose centre is the gap between the two icons)."""
    text = str(getattr(box, "name", "") if text is None else text) or ""
    values = [getattr(box, key, None) for key in ("x", "width")]
    if not text or any(value is None for value in values):
        return None
    left, width = (float(value) for value in values)
    for word in words:
        start = text.find(word)
        if start >= 0:
            return left + width * (start + len(word) / 2) / len(text)
    return None


def fuzzy_substring_match(
    normalized_text: str,
    normalized_keyword: str,
    minimum_ratio: float,
) -> bool:
    """Match a normalized keyword against similarly sized windows of OCR text."""
    if not normalized_text or not normalized_keyword:
        return False
    if normalized_keyword in normalized_text:
        return True

    ratio = max(0.01, min(1.0, float(minimum_ratio)))
    keyword_length = len(normalized_keyword)
    minimum_window = max(1, round(keyword_length * ratio))
    maximum_window = max(minimum_window, round(keyword_length / ratio))
    maximum_window = min(maximum_window, len(normalized_text))

    for window_length in range(minimum_window, maximum_window + 1):
        for start in range(len(normalized_text) - window_length + 1):
            window = normalized_text[start : start + window_length]
            if SequenceMatcher(None, normalized_keyword, window).ratio() >= ratio:
                return True
    return False


def keyword_match_count(
    text: object,
    keywords: list[str] | tuple[str, ...],
    *,
    alnum_only: bool = False,
    fuzzy_ratio: float | None = None,
) -> int:
    """Count unique configured keywords present in OCR text.

    OCR 只识别简体中文（2026-08-29 用户决策，取消繁体识别）：关键字与 OCR 文本
    均按简体精确/模糊匹配，不再做繁转简归一。
    """
    normalized_text = normalize_ocr_text(text, alnum_only=alnum_only)
    matches = 0
    for keyword in keywords:
        normalized_keyword = normalize_ocr_text(keyword, alnum_only=alnum_only)
        if fuzzy_ratio is None:
            matched = bool(normalized_keyword and normalized_keyword in normalized_text)
        else:
            matched = fuzzy_substring_match(
                normalized_text,
                normalized_keyword,
                fuzzy_ratio,
            )
        matches += int(matched)
    return matches
