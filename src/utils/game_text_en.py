"""Turn what OCR reads on the English game client into the 简中 client's words.

Leo 2026-12-22 asked for the tool to work with the game set to English.  The
tasks keep their 简中 keywords, as on the 繁中 client (game_text): every OCR
result passes through here first.  The table is assets/game_text/en.json:

- ``ui``: words read off the English client itself (tools/i18n/en_client_ui.json;
  only wordings seen in a real frame go in, never a translation);
- ``patterns``: the same, for lines with numbers in them (「Battle {a} of {b}」);
- ``names``: maps, cartridges, items, dishes, characters, costumes and skills,
  from souseha BD2DB (tools/i18n/build_en_game_text.py);
- ``home_labels``: 主页's own labels, which tell that the game is in English.

English needs more care than 繁中:

- OCR glues or splits words (「QuickHunt」), and mixes up I/l/1 and O/0, so
  words are compared without spaces, marks and case, with those pairs folded.
- A match must start and end at a word's edge: 「Rice」 is not in 「Price」.
- A one-word entry (「Rice」, 「Skip」) is only taken when nothing else in the
  line is left unread but a lone letter (an icon or its key cap); inside a
  sentence it would rewrite part of the sentence.  The first word of a line is
  also taken when a known longer name follows it (「Battle Wild Boar Cave」).
- A label too long for its place is drawn on two lines and read as two boxes;
  they become one box again when together they are a known word (join_lines).
- One English word can stand for two 简中 ones (「Normal」 is 中游 on a hunt's
  difficulty tabs, 普通 on an event).  ``context`` names a word that must be in
  the same read for the special meaning.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.utils.ocr_utils import plain_latin

TABLE_PATH = Path(__file__).resolve().parents[2] / "assets" / "game_text" / "en.json"

_FOLD = str.maketrans({"i": "l", "1": "l", "|": "l", "0": "o"})
_CJK = r"\u3000-\u303f\u4e00-\u9fff\uff00-\uffef"
# 不是次数：只去掉中文旁边的空格
_CJK_GAP = re.compile(rf"(?<=[{_CJK}]) +(?=[{_CJK}0-9+\-/×%])|(?<=[0-9+\-/×%]) +(?=[{_CJK}])")
_PLACE = re.compile(r"\{(\w+)\}")
# The end of a word, also before a capital glued to it (「40 timesBattle Start」).
_WORD_END = r"(?-i:(?<=[a-z])(?=[A-Z])|(?![A-Za-z0-9]))"
# A name the game cut: 「Night of Jealo…」, its dots read as one of these.
_CUT_END = re.compile(r"(.*?)[ ]*([.…·•-]*)", re.DOTALL)
CUT_NAME_MIN = 6
CUT_NAME_MIN_NO_DOTS = 9
# The round 「?」 icon right after a label is read as one of these.
_ICON_READ = ("0", "O", "o", "Q")
# A lone letter beside a label is an icon or its key cap (「F Elin」, 「z Inn」).
# A button's word with the price behind its icon: 「Battle 🗝 1」 reads
# 「Battle1」 (救赎之塔's 快速战斗 dialog, 2K 2026-12-22); so does a title with its
# count: 「Fishing Bag63/300」, and no fish was sold (2K 2026-12-29).
# 不是次数：只把黏住的标题和数字分开，不读数
_WORD_THEN_NUMBER = re.compile(r"([A-Za-z][A-Za-z' ]*[A-Za-z])(\d[\d,.]*(?:/\d[\d,.]*)?)")
_NUMBER = re.compile(r"\d[\d,.]*")
_SENTENCE_END = (".", "!", "?")
_ENDS_IN_NUMBER = re.compile(r"(.*[A-Za-z]) ?\d{1,3}")
# The battle's 「TURN.1 BATTLE」 button and the result's 「MISSION COMPLETE」 are
# English on every client, and the tasks look for them as they are
# (field_battle); only a page's 「Battle」 is 战斗.
_SAME_ON_EVERY_CLIENT = ("BATTLE", "COMPLETE")
# A gear's grade letter glued to its name: 「NMercenary Gloves」.
_GRADE_GLUED = re.compile(r"(N|R|SR|UR)([A-Z][a-z].*)")
_LONGER_WORD = re.compile(r"[A-Za-z]{2}|[A-Za-z]'[A-Za-z]")

# The banner over the top of the screen when a mission is done covers the end
# of a long page title for some 10 s (「Event Mission … Completed!」).
_MISSION_BANNER = re.compile(r"(?:Event|Daily|Weekly) ?Mission")
TITLE_SPOILED_MAX = 4

# Two boxes are one label on two lines (1080p: line pitch about 1.2 heights)
# when the lower one starts within this many line heights under the upper one
# and their middles or left edges line up within the same distance.
LINE_GAP_MAX = 0.8
LINE_SHIFT_MAX = 1.0
TIGHT_LINE_GAP_MAX = 0.2
# Words of one label read as separate boxes are at most this many heights apart.
WORD_GAP_MAX = 0.6
# The read boxes are wider than the words and overlap: 「Go to」 and 「battle」
# by 12 px at 23 px high.
WORD_OVERLAP_MAX = 0.9


def _is_word_char(char: str) -> bool:
    return char == "|" or (char.isascii() and char.isalnum())


def fold(text: object) -> str:
    """The text as it is compared: ASCII letters and digits only, one case,
    look-alikes (I l 1 |, O 0) as one."""
    lowered = str(text or "").lower()
    return "".join(char for char in lowered if _is_word_char(char)).translate(_FOLD)


@dataclass(frozen=True)
class Table:
    words: dict  # fold(English) -> 简中
    single: frozenset  # folds of one-word entries
    ui: frozenset  # folds of the client's own words (not names)
    names: tuple  # folds of the names, sorted
    patterns: tuple  # (compiled, 简中 template)
    home_labels: frozenset
    longest: int
    context: tuple  # (fold of the word, fold of what must be read with it, 简中)


def _pattern(template: str) -> re.Pattern:
    """「Battle {a} of {b}」 -> a pattern tolerant of OCR's spaces and case."""
    parts = []
    at = 0
    for place in _PLACE.finditer(template):
        parts.append(_literal(template[at : place.start()]))
        parts.append(rf"(?P<{place.group(1)}>\d[\d,.]*)")
        at = place.end()
    last = template[at:]
    if last[-1:] in _SENTENCE_END and last[-2:-1].isalpha():
        # OCR drops the thin mark at the end of a line (「… for 240 seconds」,
        # 第10章's 探查 on the 2K 2026-12-29); nothing else may follow then.
        parts.append(_literal(last[:-1]))
        parts.append(rf"(?:{re.escape(last[-1])}|(?=\s*$))")
    else:
        parts.append(_literal(last))
    return re.compile(r"(?<![A-Za-z0-9])" + r"\s*".join(p for p in parts if p) + _WORD_END, re.IGNORECASE)


def _literal(text: str) -> str:
    return r"\s*".join(re.escape(char) for char in text if not char.isspace())


@lru_cache(maxsize=1)
def table() -> Table:
    try:
        data = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    words: dict[str, str] = {}
    single = set()
    for section in ("ui", "names"):  # what the client itself shows wins
        for english, cn_word in (data.get(section) or {}).items():
            key = fold(english)
            value = str(cn_word).strip()
            if len(key) < 2 or not value or key in words:
                continue
            words[key] = value
            if len(re.findall(r"[A-Za-z0-9']+", english)) == 1:
                single.add(key)
    patterns = tuple(
        (_pattern(english), str(cn_word))
        for english, cn_word in sorted((data.get("patterns") or {}).items(), key=lambda item: -len(item[0]))
    )
    return Table(
        words=words,
        single=frozenset(single),
        ui=frozenset(fold(word) for word in data.get("ui") or {}),
        names=tuple(sorted({fold(name) for name in data.get("names") or {}} & set(words))),
        patterns=patterns,
        home_labels=frozenset(fold(label) for label in data.get("home_labels") or ()),
        longest=max(map(len, words), default=0),
        context=tuple(
            (fold(rule["word"]), fold(rule["with"]), str(rule["cn"])) for rule in data.get("context") or ()
        ),
    )


def home_label_hits(text: object) -> int:
    """How many of 主页's own English labels one OCR read holds."""
    folded = fold(text)
    return sum(1 for label in table().home_labels if label and label in folded)


def _starts_word(text: str, index: int) -> bool:
    """OCR drops the space and the dot between two labels (「CaveVery Hard」):
    a capital after a small letter starts a word too."""
    if not index or not _is_word_char(text[index - 1]):
        return True
    return text[index].isupper() and text[index - 1].islower()


def _spans(text: str) -> list[tuple[int, int, str]]:
    """Table words in the text: (start, end, fold), longest first at each word."""
    words, longest = table().words, table().longest
    chars = [(i, fold(char)) for i, char in enumerate(text) if _is_word_char(char)]
    found = []
    n = 0
    while n < len(chars):
        start = chars[n][0]
        if not _starts_word(text, start):
            n += 1
            continue
        hit = 0
        joined = ""
        for size in range(1, min(longest, len(chars) - n) + 1):
            joined += chars[n + size - 1][1]
            end = chars[n + size - 1][0] + 1
            if (end == len(text) or not _is_word_char(text[end]) or _starts_word(text, end)) and joined in words:
                hit, hit_end, hit_key = size, end, joined
        if hit:
            found.append((start, hit_end, hit_key))
            n += hit
        else:
            n += 1
    return found


def _letters(text: str) -> bool:
    return any(char.isascii() and char.isalpha() for char in text)


def _cut_name(text: str) -> str | None:
    """The 简中 name of a name the game cut short (「Beauty Impos…」), when
    only one name starts like this.  Without its dots it must be two words."""
    match = _CUT_END.fullmatch(text)
    stem = fold(match.group(1))
    if len(stem) < (CUT_NAME_MIN if match.group(2) else CUT_NAME_MIN_NO_DOTS):
        return None
    if not match.group(2) and " " not in match.group(1).strip():
        return None
    known = table()
    found = set()
    for index in range(bisect_left(known.names, stem), len(known.names)):
        if not known.names[index].startswith(stem):
            break
        found.add(known.words[known.names[index]])
    return found.pop() if len(found) == 1 else None


def meanings(boxes) -> dict[str, str]:
    """The words of this read that mean something else than usual here."""
    read = [fold(getattr(box, "name", "")) for box in boxes]
    return {word: cn for word, beside, cn in table().context if any(beside in line for line in read)}


def _is_tag(text: str, spans: list, index: int) -> bool:
    """The first word of a line with a known name right after it: the kind of
    a map before its name (「Battle Wild Boar Cave …」), not a sentence."""
    start, end, _key = spans[index]
    if index or _letters(text[:start]) or len(spans) < 2:
        return False
    following = spans[1]
    return following[2] not in table().single and not text[end : following[0]].strip()


def to_cn(text: object, here: dict[str, str] | None = None) -> str:
    """One English OCR line as the 简中 client would show it; what the table
    does not know stays as it was read.  ``here``: see meanings()."""
    raw = str(text or "")
    if not _letters(raw) or raw.strip() in _SAME_ON_EVERY_CLIENT:
        return raw
    if here and fold(raw) in here:
        return here[fold(raw)]  # a word known only beside another (「All」 over 「Rare」)
    known = table()
    if raw[-1:] in _ICON_READ and raw[-2:-1].isalpha() and fold(raw[:-1]) in known.words:
        raw = f"{raw[:-1]} {raw[-1]}"
    glued = _WORD_THEN_NUMBER.fullmatch(raw)
    if glued and fold(raw) not in known.words and fold(glued.group(1)) in known.words:
        raw = f"{glued.group(1)} {glued.group(2)}"
    graded = _GRADE_GLUED.fullmatch(raw)
    if graded and _spans(graded.group(2))[:1] and _spans(graded.group(2))[0][0] == 0:
        raw = f"{graded.group(1)} {graded.group(2)}"
    if fold(raw) not in known.words:
        name = _cut_name(raw)
        if name is not None:
            return name
    for pattern, cn_word in known.patterns:
        raw = pattern.sub(lambda match, word=cn_word: _PLACE.sub(lambda p: match.group(p.group(1)), word), raw)
    spans = _spans(raw)
    rest, at = [], 0
    for start, end, _key in spans:
        rest.append(raw[at:start])
        at = end
    rest.append(raw[at:])
    whole = not _LONGER_WORD.search(" ".join(rest))
    out, at = [], 0
    for index, (start, end, key) in enumerate(spans):
        if key in known.single and not whole and not _is_tag(raw, spans, index):
            continue
        out.append(raw[at:start])
        out.append((here or {}).get(key) or known.words[key])
        at = end
    out.append(raw[at:])
    return _CJK_GAP.sub("", "".join(out)).strip()


def _title_under_banner(text: str) -> str | None:
    """The 简中 word of a page title whose end lies under a mission banner
    (「Pack Collectid rEvent Mission」, 2K 2026-12-25): the start of only one
    known title, up to the few letters the banner's edge spoils."""
    head = _MISSION_BANNER.split(text)[0].strip()
    stem = fold(head)
    if " " not in head or len(stem) < CUT_NAME_MIN_NO_DOTS:
        return None
    known = table()
    for spoiled in range(TITLE_SPOILED_MAX + 1):
        start = stem[: len(stem) - spoiled]
        if len(start) < CUT_NAME_MIN_NO_DOTS:
            return None
        found = {known.words[key] for key in known.ui if key not in known.single and key.startswith(start)}
        if found:
            return found.pop() if len(found) == 1 else None
    return None


def fix_known_lines(boxes) -> None:
    """Before the language is known: only lines of two or more words that the
    client's own words (not the names) cover from end to end."""
    known = table()
    for box in boxes:
        name = str(getattr(box, "name", "") or "")
        key = fold(name)
        if key in known.ui and key not in known.single:
            box.name = known.words[key]


def _one_label(upper, lower, gap_max: float = LINE_GAP_MAX) -> bool:
    height = max(1, min(int(upper.height), int(lower.height)))
    gap = lower.y - (upper.y + upper.height)
    if not -0.5 * height <= gap <= gap_max * height:
        return False
    if max(upper.height, lower.height) > 1.6 * height:
        return False
    middles = abs((upper.x + upper.width / 2) - (lower.x + lower.width / 2))
    return min(middles, abs(upper.x - lower.x)) <= LINE_SHIFT_MAX * height


def _merge(boxes, parts, text: str) -> int:
    """Make ``parts`` one box (the first of them) in place; its new index."""
    first = parts[0]
    right = max(part.x + part.width for part in parts)
    bottom = max(part.y + part.height for part in parts)
    first.x = min(part.x for part in parts)
    first.y = min(part.y for part in parts)
    first.width, first.height = right - first.x, bottom - first.y
    first.confidence = min(getattr(part, "confidence", 1.0) for part in parts)
    first.name = text
    gone = {id(part) for part in parts[1:]}
    boxes[:] = [box for box in boxes if id(box) not in gone]
    return next(i for i, box in enumerate(boxes) if box is first)


def _next_word(left, right) -> bool:
    """``right`` follows ``left`` in one line.  A lone digit's box is lower
    than a word's: 15 px beside 29 (「1」 「Battle Rewards」)."""
    number = bool(_NUMBER.fullmatch(str(left.name).strip()))
    height = max(1, max(left.height, right.height) if number else min(int(left.height), int(right.height)))
    gap = right.x - (left.x + left.width)
    if not -WORD_OVERLAP_MAX * height <= gap <= WORD_GAP_MAX * height:
        return False
    if max(left.height, right.height) > (2.2 if number else 1.6) * min(left.height, right.height):
        return False
    return abs((left.y + left.height / 2) - (right.y + right.height / 2)) <= 0.4 * height


def _side_by_side(text: str, left, right) -> str:
    """The two reads as one line.  Overlapping boxes can both hold the letter
    between them (「Select I」 「Item」, 2K 2026-12-22): it counts once, also
    when its half reads as another (「Challenge E」 「Battle 15」, 12-23)."""
    head, _, cut = text.rpartition(" ")
    if head and fold(cut) and right.x < left.x + left.width:
        if len(fold(cut)) == 1 or fold(right.name).startswith(fold(cut)):
            text = head
    return f"{text} {right.name}"


def _title_with_number(text: str, last, words) -> bool:
    """「Challenge」 「Battle 15」 (活动's stage panel, 2K 2026-12-23): together a
    table word and a number, the last read holding a part of the word."""
    found = _ENDS_IN_NUMBER.fullmatch(text)
    return bool(found and _letters(str(last.name)) and fold(found.group(1)) in words)


def join_words(boxes) -> None:
    """Make a title read word by word (「Daily」 「Collection」) one box again,
    in place: only words a space apart that together are one table word, or
    a line that begins with a number and the words a pattern has after it
    (「1」 「Battle Rewards」, 「39,435 in」 「bag」); after a number
    read alone the sentence may go on (「5」 「pieces of gear will be upgraded in the order…」)."""
    words = table().words
    index = 0
    while index < len(boxes):
        parts = [boxes[index]]
        text = str(getattr(parts[0], "name", "") or "")
        joined = None
        number = text.strip()[:1].isdigit()
        alone = bool(_NUMBER.fullmatch(text.strip()))
        while (number or _letters(text)) and len(parts) < 4:
            beside = [
                box
                for box in boxes
                if all(box is not part for part in parts)
                and _letters(str(getattr(box, "name", "") or ""))
                and _next_word(parts[-1], box)
            ]
            if len(beside) != 1:
                break
            parts.append(beside[0])
            text = _side_by_side(text, parts[-2], beside[0])
            if (
                fold(text) in words
                or _title_with_number(text, beside[0], words)
                or number and any(
                    pattern.match(text) if alone else pattern.fullmatch(text) for pattern, _cn_word in table().patterns
                )
            ):
                joined = (text, list(parts))
        if joined:
            index = _merge(boxes, joined[1], joined[0])
        index += 1


def join_lines(boxes) -> None:
    """Make a label drawn on two or three lines one box again, in place.

    Only when the lines together are exactly one table word.  An upper line
    that is a table word itself (「Upgrade」 over 「Setting」) needs the lower
    one right under it: two buttons under each other never join."""
    words = table().words
    index = 0
    while index < len(boxes):
        lines = [boxes[index]]
        text = str(getattr(lines[0], "name", "") or "")
        joined = None
        if _letters(text):
            gap_max = TIGHT_LINE_GAP_MAX if fold(text) in words else LINE_GAP_MAX
            while len(lines) < 3:
                below = [
                    box
                    for box in boxes
                    if all(box is not line for line in lines)
                    and _letters(str(getattr(box, "name", "") or ""))
                    and _one_label(lines[-1], box, gap_max)
                ]
                below = [box for box in below if any(key.startswith(fold(text + box.name)) for key in words)]
                if len(below) != 1:
                    break
                lines.append(below[0])
                text = f"{text} {below[0].name}"
                if fold(text) in words:
                    joined = (text, list(lines))
        if joined:
            index = _merge(boxes, joined[1], joined[0])
        index += 1


def _paid_confirm(box, boxes) -> bool:
    """无限抽抽乐's result page has a gold 「Confirm」 that pays (「Purchase
    ¥2,290」 on its lower half, 「Draw again」 left of it): 确定结果 on the 简中
    client, so no step that closes a dialog by its 确认 may take it for one."""
    if fold(getattr(box, "game_raw", "")) != fold("Confirm"):
        return False
    for other in boxes:
        read = fold(getattr(other, "game_raw", ""))
        beside = abs((box.y + box.height / 2) - (other.y + other.height / 2))
        if read.startswith(fold("Purchase")) and beside <= 2 * box.height:
            if other.x < box.x + box.width and box.x < other.x + other.width:
                return True
        if read == fold("Draw again") and beside <= box.height:
            return True
    return False


def fix_boxes(boxes) -> None:
    """Rewrite one OCR read in place.  ``game_raw`` keeps what was read, for
    whoever compares whole English sentences (亲密度谈心's answers)."""
    for box in boxes:
        name = str(getattr(box, "name", "") or "")
        if not name.isascii():
            box.name = plain_latin(name)
    if isinstance(boxes, list):
        join_words(boxes)
        join_lines(boxes)
    here = meanings(boxes)
    banner = any(_MISSION_BANNER.search(str(getattr(box, "name", "") or "")) for box in boxes)
    for box in boxes:
        name = str(getattr(box, "name", "") or "")
        if not name:
            continue
        try:
            box.game_raw = name
        except AttributeError:
            pass
        box.name = (banner and _title_under_banner(name)) or to_cn(name, here)
    for box in boxes:
        if box.name == "确认" and _paid_confirm(box, boxes):
            box.name = "确定结果"
