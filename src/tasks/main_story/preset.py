"""推剧情: put the player's preset team back at the start of each battle.

Player via Leo 2026-12-16: the current battle team keeps turning into the
first five characters of the C panel's default order (other costumes of the
same character skipped, even level-1 ones), the saved presets unchanged;
found only when 推剧情 loses a battle.  YES-BD2 never opens the C panel or the
formation, so the game resets it; what sets it off was not hunted.  Leo
「與其找出原因，不如直接給解決方法」「預設隊伍最好讓用戶在 YES-BD2 的界面就可以先設定好」:
the player names a preset on the 推剧情 page (options.battle_preset) and each
battle, on TURN 1 before anything else, gets it from the battle's own
「預設」 button.

The game (2K 桌面分身 繁中, 2026-12-16, 1920x1080 reference points):
- TURN 1 waits for the player; the bottom-left row is 更換 · 順序交換 ·
  查看使用順序 · 預設 · 推薦配置, 「預設」 at (424,975), its word at (424,1002);
- 「預設」 opens 「預設陣形」 (title (959,277), X (1549,250)), two rows in
  view (names at y 348 / 565), each with 刪除 · 編輯 · 使用 · 覆蓋 (x 1103 /
  1229 / 1355 / 1481, y name + ~102; 2026-12 had no 編輯); 「全部刪除」 top
  left; tabs 預設 / 近期使用陣形 below (the second one's rows say 使用 · 複製);
- no row says which preset is in use;
- 使用 → 「使用預設」: 「是否要使用{name}預設？使用預設時，裝備也將一併更換。」
  取消 (1178,812), 確認 (1388,812).
Only 使用 and 確認 are ever pressed here (never 刪除 / 覆蓋 / 全部刪除 / the
pencil), and nothing that could be one of them: a 使用 is pressed only where
its word was read, and 確認 only on a dialog that names the chosen preset.
Esc is never pressed (it opens the battle's pause menu with 逃跑).

No preset marks itself in use, so the team on the board is compared instead
(Leo 「發現角色變了，那就去檢查一下」): the left column (the five team slots)
right after a preset was put in is remembered; a later battle whose column
looks the same is left as it is.  Anything unsure applies the preset again
(same team, same gear: nothing changes but a few seconds).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import cv2
import numpy as np

from src.tasks.main_story import preset_icons
from src.utils import game_language
from src.utils.chinese import to_simplified
from src.utils.ocr_utils import normalize_ocr_text, plain_latin
from src.utils.press_confirm import wait_for

# -- where things are (1920x1080) ------------------------------------------
PRESET_BUTTON_POINT = (424, 975)
PRESET_BUTTON_ROI = (350, 975, 150, 55)  # the word 「預設」 under the icon
PRESET_WORDS = ("预设",)
LIST_TITLE_ROI = (700, 245, 520, 65)
# 简中 writes it the other way round: 「阵形预设」 (YES-BD2 #222, 2027-01-02:
# the list stood open and 「预设阵形」 was waited for).
LIST_TITLE_WORDS = ("预设阵形", "预设阵型", "预设阵", "阵形预设", "阵型预设")
# A row's other buttons: with its 使用 they show the list whatever its title says.
ROW_BUTTON_WORDS = ("覆盖", "复制")
LIST_CLOSE_POINT = (1549, 250)
LIST_ROWS_ROI = (370, 320, 1190, 470)  # y 320-790: names, powers, row buttons
LIST_TABS_ROI = (500, 785, 920, 55)
PRESET_TAB_POINT = (659, 813)
COPY_WORDS = ("复制",)  # 近期使用阵形's rows: that tab is open
USE_WORD = "使用"
EMPTY_SLOT_WORDS = ("未设定", "未设置", "notset", "???", "？？？")  # as ``simple`` leaves them (English: 「Not set」)
USE_X = (1290, 1420)  # 編輯 is at 1229, 覆蓋 at 1481
NAME_X = (380, 1060)
ROW_NAME_ABOVE_USE = (55, 150)  # px from a row's name up to its 使用 (live ~102)
ROW_NAME_USE_LIVE = 102
SLOT_BUTTON_WORDS = ("删除", "编辑", "使用", "覆盖", "保存", "储存", "复制")
NAME_LINE_ABOVE_BUTTONS = (90, 145)  # 102 in 2026-12, 128 since; the badges stand ~76 above
SAME_HEIGHT = 5  # px: a row that did not move
LIST_SCROLL_POINT = (960 / 1920, 560 / 1080)
LIST_SCROLLS = 30  # 2 rows per -2 notches; stops early at the end (Leo's 2K: 13 rows took 10)
DIALOG_TITLE_ROI = (320, 245, 300, 60)
DIALOG_TITLE_WORDS = ("使用预设",)
DIALOG_TEXT_ROI = (960, 600, 680, 200)
DIALOG_ASK_WORDS = ("是否要使用", "是否使用")
# The English client (2K 2026-12-22): 「Would you like to use the {name}
# preset?」, read before game_text would turn a name in it into 简中.
DIALOG_ASK_WORDS_EN = ("would you like to use the",)
DIALOG_BUTTONS_ROI = (1060, 785, 440, 55)
CONFIRM_WORDS = ("确认", "确定")
CONFIRM_POINT = (1388, 812)
CANCEL_POINT = (1178, 812)
# The five team slots down the left (2K live 12-16): panels x 92-220, tops
# 118 + 88·n; each holds its number badge top left, the HP figure bottom left,
# the HP bar under it and a round icon top right.  Only the face between them
# is compared (HP stays low between field battles; it must not read as
# another team).
TEAM_FACES = tuple((138, 128 + 88 * slot, 44, 40) for slot in range(5))
TEAM_FACE_SIZE = (22, 20)
TEAM_SAME_DIFF = 9.0  # mean grey difference: same team (same faces read 0.01-1.5 live)
TEAM_MIN_DETAIL = 12.0  # grey spread: faces this flat are no team read
# 「BATTLE READY」 shows other portraits in the column first: 2K live 12-17
# read 31.6-38.1 against the real team 0.05-0.86 s after TURN 1, 0.0 from 1.1 s.
TEAM_SETTLE = 1.2
TEAM_SETTLE_MAX = 2.5  # then two looks in a row must agree
TEAM_LOOK_EVERY = 0.3
# In auto: stop it only for a team that is plainly another one (live: same
# team 0-1.5, another 43-65); anything between, or no settled read, leaves
# the battle alone.
TEAM_OTHER_DIFF = 25.0


def slot_differences(before: np.ndarray | None, now: np.ndarray | None) -> list[float] | None:
    """Each of the five slots' mean grey difference (one member swapped moves
    only its own slot: over five slots it averaged under the line)."""
    if before is None or now is None or before.shape != now.shape:
        return None
    height = TEAM_FACE_SIZE[1]
    diff = np.abs(before - now)
    return [float(diff[n * height : (n + 1) * height].mean()) for n in range(len(TEAM_FACES))]


def plainly_other_team(before: np.ndarray | None, now: np.ndarray | None) -> bool:
    """In auto: some slot plainly holds another member."""
    slots = slot_differences(before, now)
    return slots is not None and max(slots) >= TEAM_OTHER_DIFF


WAIT_LIST = 3.0
WAIT_DIALOG = 3.0
WAIT_BACK = 5.0
LOOK_EVERY = 0.35


class Port(Protocol):
    """What the switcher needs from the task (MainStoryTask, or a test)."""

    def look(self, roi, name: str) -> tuple[np.ndarray, list]: ...  # 1080p frame, reference boxes

    def click(self, x: int, y: int) -> None: ...

    def scroll(self, notches: int) -> None: ...

    def sleep(self, seconds: float) -> None: ...

    def log(self, message: str) -> None: ...


@dataclass
class Outcome:
    done: bool
    why: str


# -- reading ---------------------------------------------------------------
def simple(text: object) -> str:
    return normalize_ocr_text(to_simplified(plain_latin(text)))


def _name(box) -> str:
    return simple(getattr(box, "name", ""))


def _own_name(box) -> str:
    """The text as the player sees it: on the English client a preset called
    「Story」 stays that, not 剧情."""
    if game_language.client_is_english():
        return simple(getattr(box, "game_raw", "") or getattr(box, "name", ""))
    return _name(box)


def _centre(box) -> tuple[int, int]:
    return round(float(box.x) + float(box.width) / 2), round(float(box.y) + float(box.height) / 2)


def _has(boxes, words) -> bool:
    text = "".join(_name(box) for box in boxes or ())
    return any(simple(word) in text for word in words)


def _find(boxes, words):
    wanted = [simple(word) for word in words]
    for box in boxes or ():
        if any(word in _name(box) for word in wanted):
            return box
    return None


def _digits_only(text: str) -> bool:
    stripped = re.sub("^" + POWER_MARK, "", text.replace(",", "").replace(".", "")).strip("()（）")
    return bool(stripped) and stripped.isdigit()


def _in_roi(box, roi) -> bool:
    x, y, w, h = roi
    cx, cy = _centre(box)
    return x <= cx <= x + w and y <= cy <= y + h


# A name box often carries its power: 「预设62519」, 「测试备份(53949)」 (2K 12-16),
# and the crossed swords in front of the power read as 「×」/「X」 (2K live 12-17:
# 「預設×55471」 gave the name 「预设×」, so 「預設」 matched no row).
POWER_MARK = r"[×xX✕✗乂]"
NAME_POWER = re.compile(r"^(.*?)\s*" + POWER_MARK + r"?\s*[(（]?(\d{4,})[)）]?$")


@dataclass
class Row:
    name: str
    power: str
    use_point: tuple[int, int]
    name_y: int = 0  # the name bar's centre (the picture in front sits on it)
    icon: tuple[int, str] | None = None  # (picture, colour) when read

    @property
    def key(self) -> tuple[str, str]:
        return self.name, self.power

    @property
    def saved(self) -> bool:
        """A preset, not an empty slot (「未設定 ×？？？」) or a row whose name
        is scrolled out of view: 2K live 2026-12-23 both had a 使用 read, so
        「第 4 组」 was the third saved one."""
        if self.power:
            return True
        return bool(self.name) and not any(word in self.name for word in EMPTY_SLOT_WORDS)


def _split_power(text: str) -> tuple[str, str]:
    found = NAME_POWER.match(text)
    return (found.group(1), found.group(2)) if found and found.group(1) else (text, "")


def preset_rows(boxes) -> list[Row]:
    """The saved preset rows in view, top first: each 「使用」 read in its
    column (an empty slot has 「儲存」 instead), with the name and power read
    left of it on the row's name line above."""
    uses = []
    for box in boxes or ():
        x, y = _centre(box)
        if _name(box) == simple(USE_WORD) and USE_X[0] <= x <= USE_X[1]:
            uses.append((x, y))
    rows = []
    for x, y in sorted(uses, key=lambda point: point[1]):
        names, powers = [], []
        for box in boxes or ():
            bx, by = _centre(box)
            text = _name(box)
            if not text or text == simple(USE_WORD):
                continue
            if not (
                NAME_X[0] <= bx <= NAME_X[1]
                and ROW_NAME_ABOVE_USE[0] <= y - by <= ROW_NAME_ABOVE_USE[1]
            ):
                continue
            if bx <= preset_icons.ROW_ICON_X[1]:
                # The picture in front of the name, read as a character: the
                # 02 red face came back 「西」 and was taken for the name (2K
                # live 12-17: 「預設」 02 红 not found, its 确认框 cancelled).
                continue
            if _digits_only(text):
                digits = re.sub(r"\D", "", text)
                if len(digits) >= 4:  # a power; 1-3 digits = the slot's position badge
                    powers.append((bx, digits, by))
            else:
                names.append((bx, _own_name(box), by))
        name, power = _split_power(min(names)[1]) if names else ("", "")
        if not power and powers:
            power = min(powers)[1]
        line = min(names or powers)[2] if (names or powers) else y - ROW_NAME_USE_LIVE
        rows.append(Row(name, power, (x, y), int(line)))
    return rows


def read_icons(frame_1080, rows: list[Row]) -> list[Row]:
    """Each row's picture in front of its name (preset_icons)."""
    for row in rows:
        row.icon = preset_icons.read_row_icon(frame_1080, row.name_y)
    return rows


def wanted_number(wanted: str) -> int | None:
    """「3」: the third saved preset from the top (several share a name: four
    were called 預設 on Leo's 2K, 2026-12-16)."""
    text = simple(wanted)
    return int(text) if text.isdigit() and 1 <= len(text) <= 2 and int(text) >= 1 else None


def same_name(read: str, wanted: str) -> bool:
    """The row's name as read against the player's: OCR may drop a
    character at the box's edge."""
    read, wanted = simple(read), simple(wanted)
    if not read or not wanted:
        return False
    if read == wanted:
        return True
    shorter, longer = sorted((read, wanted), key=len)
    return len(longer) >= 4 and len(longer) - len(shorter) == 1 and shorter in longer


def pick_row(rows: list[Row], wanted: str, icon: int = 0, color: str = "") -> Row | None:
    """The named row in view (an exact name before a near one); the first
    one when no name is set.  A picture chosen on the 推剧情 page must be the
    row's too (same name on several rows: the picture tells them apart).
    A number is counted in use_preset."""
    rows = [row for row in rows if preset_icons.same_icon(row.icon, icon, color)]
    if not wanted.strip():
        return rows[0] if rows else None
    exact = [row for row in rows if simple(row.name) == simple(wanted)]
    if exact:
        return exact[0]
    return next((row for row in rows if same_name(row.name, wanted)), None)


# 简中 names it after the words (2K live 2027-01-02): 「是否使用预设方案：{name}？
# 使用预设时，装备也将一同更换。」, 繁中 and English between them.
ASK_NAMES = (
    re.compile(r"是否要?使用预设方案[:：]?(.+?)[?？]"),
    re.compile(r"(?:是否要?使用(.+?)预设|wouldyouliketousethe(.+?)preset)[?？]"),
)


def dialog_up(boxes) -> bool:
    """「使用預設」 is open: its question, or its title where the title sits.
    One box each: the battle's own bottom row reads 「查看使用」「預設」 side by
    side, which joined text took for the title (2K live 12-16)."""
    for box in boxes or ():
        text = _name(box)
        if any(simple(word) in text for word in DIALOG_ASK_WORDS):
            return True
        if any(simple(word) in _own_name(box) for word in DIALOG_ASK_WORDS_EN):
            return True
        if text in {simple(word) for word in DIALOG_TITLE_WORDS} and _in_roi(box, DIALOG_TITLE_ROI):
            return True
    return False


def list_up(boxes) -> bool:
    return any(
        _in_roi(box, LIST_TITLE_ROI)
        and any(simple(word) in _name(box) for word in LIST_TITLE_WORDS)
        for box in boxes or ()
    )


def rows_up(boxes) -> bool:
    """The list by its rows: a 使用 with 覆盖 / 复制 right of it on the same
    line (no other page here has the pair)."""
    words = {simple(word) for word in ROW_BUTTON_WORDS}
    sides = [_centre(box) for box in boxes or () if _name(box) in words]
    return any(
        x > row.use_point[0] and abs(y - row.use_point[1]) <= 20
        for row in preset_rows(boxes)
        for x, y in sides
    )


def dialog_names(boxes, row_name: str) -> bool:
    """「是否要使用{name}預設？」 names the row pressed (any name when it was
    not read).  The name is cut out of the question: a preset called 「預設」
    must not match the word 預設 the question always has."""
    asked = [box for box in boxes or () if _in_roi(box, DIALOG_TEXT_ROI)]
    text = "".join(
        _own_name(box) for box in sorted(asked, key=lambda b: (round(float(b.y) / 20), float(b.x)))
    )
    if not any(simple(word) in text for word in DIALOG_ASK_WORDS + DIALOG_ASK_WORDS_EN):
        return False
    if not row_name.strip():
        return True
    asked_for = [name for ask in ASK_NAMES for found in ask.findall(text) for name in _names(found)]
    return any(same_name(name, row_name) for name in asked_for)


def _names(found) -> list[str]:
    """findall gives a text for one group, a tuple for two."""
    return [name for name in ((found,) if isinstance(found, str) else found) if name]


# -- the team on the board ---------------------------------------------------
def team_signature(frame_1080: np.ndarray) -> np.ndarray | None:
    """The five faces of the team column, small and grey (None: not read)."""
    faces = []
    for x, y, w, h in TEAM_FACES:
        part = frame_1080[y : y + h, x : x + w]
        if part.shape[:2] != (h, w):
            return None
        grey = cv2.cvtColor(part[:, :, :3], cv2.COLOR_BGR2GRAY) if part.ndim == 3 else part
        faces.append(cv2.resize(grey, TEAM_FACE_SIZE, interpolation=cv2.INTER_AREA))
    stacked = np.vstack(faces).astype(np.int16)
    if float(stacked.std()) < TEAM_MIN_DETAIL:
        return None
    return stacked


def settled_team(grab: Callable[[], np.ndarray | None], sleep, clock=time.monotonic):
    """The team column once the battle's opening is over (TEAM_SETTLE): the
    first of two looks in a row that agree; None when it never settles."""
    sleep(TEAM_SETTLE)
    last = [grab()]

    def check():
        now = grab()
        agreed = same_team(last[0], now)
        last[0] = now
        return (now,) if agreed else None  # boxed: an array has no truth value

    found = wait_for(check, TEAM_SETTLE_MAX, sleep=sleep, poll=TEAM_LOOK_EVERY, clock=clock)
    return found[0] if found else None


def team_difference(before: np.ndarray | None, now: np.ndarray | None) -> str:
    """The slots' differences for the log: 「0.1/0.0/38.2/0.3/0.1」 ("-" when not read)."""
    slots = slot_differences(before, now)
    return "-" if slots is None else "/".join(f"{value:.1f}" for value in slots)


def same_team(before: np.ndarray | None, now: np.ndarray | None) -> bool:
    """True only when both were read and look alike; anything else: not sure."""
    slots = slot_differences(before, now)
    return slots is not None and max(slots) < TEAM_SAME_DIFF


# -- pressing ----------------------------------------------------------------
def _wait(port: Port, roi, name: str, ready: Callable[[list], bool], timeout: float):
    """Look until ``ready(boxes)``, at least once; the last look either way."""
    last: list = [None]

    def check() -> bool:
        last[0] = port.look(roi, name)
        return bool(ready(last[0][1]))

    wait_for(
        check,
        timeout,
        sleep=port.sleep,
        poll=LOOK_EVERY,
        clock=getattr(port, "now", time.monotonic),
    )
    return last[0]


def _recent_tab(boxes) -> bool:
    """近期使用阵形 is open: its rows have 复制, or in a field battle only a
    使用 where 预设's rows have 覆盖 (English 2K 2026-12-22)."""
    return _has(boxes, COPY_WORDS) or any(
        _name(box) == simple(USE_WORD) and _centre(box)[0] > USE_X[1] for box in boxes or ()
    )


def _close_list(port: Port) -> None:
    """X on 「預設陣形」, never Esc (the battle's pause menu)."""
    port.click(*LIST_CLOSE_POINT)  # 不用确认：下面等标题消失
    _wait(port, LIST_TITLE_ROI, "预设阵形", lambda boxes: not list_up(boxes), WAIT_LIST)


def _seen(row: Row) -> str:
    """A row for the 没找到 log: name(power) and its picture when one is chosen."""
    text = (row.name or "?") + (f"({row.power})" if row.power else "")
    if row.icon is not None:
        text += f"[{preset_icons.describe(*row.icon)}]"
    return text


def _name_lines(boxes) -> list[tuple[str, int]]:
    """What each slot's name line says and where (empty 「未設定」 ones too), by
    any of the row's buttons.  Not the faces' 「Lv.100」 and badges under it:
    they are read now and then only, and the list's end took 27 scrolls for
    11 (2K 2027-01-02)."""
    words = {simple(word) for word in SLOT_BUTTON_WORDS}
    buttons = [
        _centre(box)[1]
        for box in boxes or ()
        if _centre(box)[0] > NAME_X[1] - 40 and _name(box) in words
    ]
    low, high = NAME_LINE_ABOVE_BUTTONS
    return [
        (_name(box), _centre(box)[1])
        for box in sorted(boxes or (), key=lambda b: (round(float(b.y) / 20), float(b.x)))
        if NAME_X[0] <= _centre(box)[0] <= NAME_X[1]
        and any(low <= y - _centre(box)[1] <= high for y in buttons)
    ]


def _same_view(before, now) -> bool:
    """The scroll moved nothing: the same name lines at the same heights.  Empty
    slots all read alike, but a scroll is some 15 px short of a row (2K live
    2027-01-02), so theirs stand elsewhere until the list ends."""
    return (
        before is not None
        and len(before) == len(now)
        and all(a[0] == b[0] and abs(a[1] - b[1]) <= SAME_HEIGHT for a, b in zip(before, now))
    )


def _find_row(
    port: Port, wanted: str, icon: int = 0, color: str = ""
) -> tuple[Row | None, list[str]]:
    """Look down the list for the wanted row (by name and picture, by
    number, or the first); the rows seen on the way, for the log."""
    number = wanted_number(wanted)
    keys: list[tuple[str, str]] = []
    seen: list[str] = []
    last_view = None
    for scroll in range(LIST_SCROLLS + 1):
        frame, boxes = _wait(
            port, LIST_ROWS_ROI, "预设列表", lambda found: bool(preset_rows(found)), 1.5
        )
        if scroll == 0 and _recent_tab(boxes):
            port.click(*PRESET_TAB_POINT)  # 不用确认：近期使用阵形开着，接着读列表的「使用」
            port.sleep(0.6)
            frame, boxes = _wait(
                port, LIST_ROWS_ROI, "预设列表", lambda found: bool(preset_rows(found)), 1.5
            )
        rows = [row for row in preset_rows(boxes) if row.saved]
        if icon and number is None:
            read_icons(frame, rows)
        new = [row for row in rows if row.key not in keys]
        seen.extend(_seen(row) for row in new)
        view = _name_lines(boxes)
        if number is not None:
            for row in rows:
                if row.key not in keys:
                    keys.append(row.key)
                if keys.index(row.key) + 1 == number:
                    return row, seen
        else:
            keys.extend(row.key for row in new)
            row = pick_row(rows, wanted, icon, color)
            if row is not None:
                return row, seen
        if scroll and _same_view(last_view, view):
            break  # the list's end: the scroll moved nothing
        last_view = view
        port.scroll(-2)
        port.sleep(0.5)
    return None, seen


def use_preset(
    port: Port,
    wanted: str,
    icon: int = 0,
    color: str = "",
    *,
    button_point: tuple[int, int] = PRESET_BUTTON_POINT,
    button_roi: tuple[int, int, int, int] = PRESET_BUTTON_ROI,
) -> Outcome:
    """On a battle's TURN 1: 預設 → the row → 使用 → 確認, back to the board.
    Another page with the same button (「更換角色」) gives where it is.

    Every step is read before the next press; whatever does not read leaves
    by 取消 / X and the battle goes on with the team it has."""
    number = wanted_number(wanted)
    icon = 0 if number else preset_icons.valid_icon(icon)
    color = preset_icons.valid_color(color) if icon else ""
    label = f"第{number}组" if number else (f"「{wanted}」" if wanted.strip() else "第一组")
    if icon:
        picture = preset_icons.describe(icon, color)
        label = f"{label}（{picture}）" if wanted.strip() else f"{picture}的那组"
    _frame, boxes = _wait(
        port, button_roi, "战斗预设按钮", lambda found: _has(found, PRESET_WORDS), 2.0
    )
    if not _has(boxes, PRESET_WORDS):
        return Outcome(False, "左下没有「预设」按钮（这场可能是固定/临时队伍），不换")
    port.click(*button_point)  # 不用确认：下一步等「预设阵形」标题，没出现就不换
    _frame, boxes = _wait(port, LIST_TITLE_ROI, "预设阵形", list_up, WAIT_LIST)
    if not list_up(boxes) and not rows_up(port.look(LIST_ROWS_ROI, "预设列表")[1]):
        return Outcome(False, "按了「预设」没看到「预设阵形」，不换")

    row, seen = _find_row(port, wanted, icon, color)
    if row is None:
        _close_list(port)
        names = "、".join(seen) or "没读到"
        return Outcome(False, f"预设阵形里没找到{label}（看到：{names}），不换")
    if row.name:
        label = f"{label}「{row.name}」" if number else label

    port.click(*row.use_point)  # 不用确认：下一步等「使用预设」确认框，没写这组就取消
    _frame, boxes = _wait(port, None, "使用预设确认", dialog_up, WAIT_DIALOG)
    if not dialog_names(boxes, row.name or ("" if number or not wanted.strip() else wanted)):
        if dialog_up(boxes):
            port.click(*CANCEL_POINT)  # 不用确认：之后关列表并读标题
            port.sleep(0.8)
        _close_list(port)
        return Outcome(False, f"按了{label}的「使用」，确认框没写这个预设，按取消不换")
    confirm = _find([b for b in boxes if _in_roi(b, DIALOG_BUTTONS_ROI)], CONFIRM_WORDS)
    port.click(
        *(_centre(confirm) if confirm is not None else CONFIRM_POINT)
    )  # 不用确认：下一步等确认框消失，没消失就取消
    _frame, boxes = _wait(port, None, "使用预设之后", lambda found: not dialog_up(found), WAIT_BACK)
    if dialog_up(boxes):
        port.click(*CANCEL_POINT)  # 不用确认：之后关列表并读标题
        port.sleep(0.8)
        _close_list(port)
        return Outcome(False, f"按了确认，「使用预设」确认框没关，按取消（{label}可能没换上）")
    if list_up(boxes):
        _close_list(port)  # live 12-16: the list closes by itself after 确认 (「已套用選定的陣形」)
    return Outcome(True, f"换上预设{label}（装备跟着预设）")
