"""快速狩猎 on the 每日结算 page (game update 2026-12-03).

Leo 12-03: 「照理來說已經不用進餐廳 和 狩獵場畫面了吧」, 「先點三條線 看數字
然後選好下面一鍵進行」, 「難度要讓用戶選 預設都極難」.  The page's first four
rows are the hunts, each with its own ☰ settings window:

    狩猎场      9.守山人休息处·中游   ☰   0次  MIN -10 +10 MAX   狩猎
    哥布林遗迹  哥布林遗迹·极难       ☰   …                       (+100%)
    史莱姆王国  史莱姆王国·极难       ☰   …                       (+100%)
    圣石洞穴    火之洞穴·极难         ☰   …                       (+100%)

☰ opens 「XX 设置」 over the page: 难度 tabs 中游 / 困难 / 极难, then the
stage list (狩猎场) or the five caves (圣石洞穴, the five stone counts at the
top right), 取消 / 确认.  Today's doubled route (金币UP / 史莱姆UP) carries the
orange ↑ ribbon at its row's top left, the same mark the old 冒险航线 menu
had (Double.png).  The orange 「+100%」 pill above a 狩猎 button is NOT the
double: it is the 难度 bonus (the ☰ window shows it beside 难度, the old map
said 「难度加成+100%」 beside 极难), so every 极难 row has it (12-03 frame:
哥布林/史莱姆/圣石 at 极难 all show it, 狩猎场 at 中游 does not, and only
哥布林遗迹 has the ribbon).  MAX sets the row to all the rice (shared by the first three
rows: Leo's run 12-03 put all 180 on 狩猎场) or all the torches; the bottom
一键进行 then runs every row at once: free, no confirm dialog, about 20 s of
「正在进行每日结算。进行中（n/5）」, then 「REWARD 获得N种」 closed by a tap
(live 解放版 简中 4K, 12-03 06:15Z).  It also settles 餐馆 / 渔笼 / 任务奖励.

All points are 1920x1080 reference, read off the 解放版 简中 4K frames.  The
row positions come from the row titles read on screen, not fixed y values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from src.utils import game_day_login, player_fix
from src.tasks import daily_settle, problem_report, run_report
from src.tasks.quick_hunt import (
    QUICK_HUNT_DIFFICULTIES as DIFFICULTIES,
    QUICK_HUNT_DIFFICULTY_DEFAULT as DIFFICULTY_DEFAULT,
    QUICK_HUNT_DIFFICULTY_KEYS,
    QUICK_HUNT_TARGET_DEFAULTS,
    QUICK_HUNT_TARGET_KEYS,
    QUICK_HUNT_TARGETS,
)
from src.tasks.daily_settle import one_click_lit
from src.utils.list_end import ListEnd
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.stop_exc import reraise_if_stopping

REFERENCE_SIZE = (1920, 1080)


@dataclass(frozen=True)
class HuntRow:
    label: str
    titles: tuple[str, ...]
    difficulty_key: str
    # The rice target name of the 快速狩猎 settings (金币双倍时 → …); "" for 圣石洞穴.
    target: str = ""


HUNTING_GROUND = HuntRow("狩猎场", ("狩猎场",), "狩猎场难度", "狩猎场")
GOBLIN = HuntRow("哥布林遗迹", ("哥布林遗迹", "哥布林"), "哥布林遗迹难度", "金币")
SLIME = HuntRow("史莱姆王国", ("史莱姆王国", "史莱姆"), "史莱姆王国难度", "史莱姆")
CRYSTAL = HuntRow("圣石洞穴", ("圣石洞穴", "圣石洞"), "圣石洞穴难度")
HUNT_ROWS = (HUNTING_GROUND, GOBLIN, SLIME, CRYSTAL)
DIFFICULTY_KEYS = tuple(row.difficulty_key for row in HUNT_ROWS)
assert DIFFICULTY_KEYS == QUICK_HUNT_DIFFICULTY_KEYS

# Offsets from a row's title box top as OCR reads it (116 / 238 / 357 / 476
# at the top of the page; ☰ at y 177 / 297 / 417 / 537).
MENU_X, MENU_BELOW_TITLE = 692, 59
# The ☰ icon itself: three bright lines ~16 px tall (289-305 on 哥布林遗迹).
# Its centre is the row's anchor; the OCR title box top alone moved 11 px up
# on a player's 1280x720 window (v0.5.0, 12-03: the 「+100%」 row's badge read
# with the title), so the ☰ press landed above the icon twice.
MENU_ICON_LEFT, MENU_ICON_RIGHT = 672, 712
MENU_ICON_SEARCH = 30  # px above/below where the title says it is
MENU_ICON_LINE_RATIO = 0.45
MENU_ICON_CONTRAST = 45
MAX_X, MAX_BELOW_TITLE = 1611, 60
COUNT_LEFT, COUNT_WIDTH = 1040, 620  # 「0次」 at x≈1350, on the title's line
COUNT_ABOVE_TITLE, COUNT_HEIGHT = 14, 54
# Today's double: the orange ↑ ribbon at the row's top left (x 243-260,
# y 220-240 on 哥布林遗迹 whose title box top is 238; 12-03 4K and player
# 1280x720 frames).  Read as an orange patch of the ribbon's size with a
# brighter, paler ↑ inside it.  NOT the 「+100%」 pill (the 难度 bonus, on
# every 极难 row: a 史莱姆UP day read as 「都双倍」 and the rice went to
# 都双倍时's 金币, player via Leo 12-09).
UP_LEFT, UP_RIGHT = 228, 280
UP_ABOVE_TITLE, UP_BELOW_TITLE = 36, 14
UP_MIN_AREA = 110  # live ribbon ≈ 290 px at 1080p, the ↑ cut out of it
UP_SIZE = ((10, 30), (12, 34))  # (width, height) ranges, live 18 × 21
UP_ARROW_MIN = 8  # pale pixels inside the ribbon (live ≈ 40)
# No ribbon seen: looked at again on fresh frames (a page still fading in).
DOUBLE_LOOKS = 3
DOUBLE_LOOK_SECONDS = 0.5
# A row already hunted today (by hand, or an earlier run's 一键进行): its
# button reads 「完成」, the row is greyed (MAX words p95 ≈ 82, lit ≈ 206),
# its ☰ is dim, its 「+100%」 pill is gone and its ribbon dim (12-03 4K frame after 一键进行;
# player v0.5.6 12-04 cleared it by hand, then 一键日常 stopped at 「没认出
# +100%」 and 「按了☰，没看到「圣石洞穴 设置」」).  Either way of seeing it
# counts: the word, or the dim MAX with no lit ☰.
DONE_WORDS = ("完成",)
DONE_BUTTON_LEFT = 1690
DONE_ABOVE_TITLE, DONE_BELOW_TITLE = 20, 90
MAX_WORD_LEFT, MAX_WORD_RIGHT = 1588, 1636
MAX_WORD_BELOW_TITLE, MAX_WORD_HEIGHT = 48, 24
MAX_DIM_P95 = 140  # lit ≈ 206, done ≈ 82
# 「完成冒险航线游戏卡带所有主线任务后可解锁」 ~45 px under a locked row's title
# (new account, 繁中 原版, Leo's frames 12-03).
UNLOCK_WORDS = ("可解锁", "可解鎖", "后可解", "後可解")
UNLOCK_BELOW_TITLE = 90

# The 「XX 设置」 window, centred on the screen (y 540).  Its height follows
# what it holds: 狩猎场 (stages) and 圣石洞穴 (caves) are tall (edges y
# 204-875, title 252), 哥布林遗迹 / 史莱姆王国 hold only 难度 and are short
# (edges 409-670, title 454; player 1080p 简中, v0.5.0 12-03: the title was
# looked for only at y 238-302, so the open window read as 「没看到」).  So the
# title is looked for over both heights, and the tabs and buttons hang on
# the window's measured edges.
# Down to y 600: the short window's 难度 tabs (y 512-555) are read with the
# title, for settings_window_by_tabs.
SETTINGS_TITLE_ROI = (640, 180, 640, 420)
SETTINGS_WORDS = ("设置", "设定")
WINDOW_CENTRE_Y = 540
WINDOW_EDGE_LEFT, WINDOW_EDGE_RIGHT = 600, 620  # inside the window's left edge
WINDOW_EDGE_SEARCH = (150, 950)
WINDOW_INSIDE_MIN = 28  # window ≈ 41, the dimmed page around it ≈ 10
WINDOW_OUTSIDE_MAX = 20
WINDOW_MIN_HEIGHT = 200
WINDOW_TOP_OVER_TITLE = 64  # window top above the title box centre
# The window without its title read: its grey edges, centred on y 540, and
# two of the 难度 tabs' words inside it (the page behind has none in
# SETTINGS_TITLE_ROI).  Player v0.5.6 12-04: 「按了☰，没看到「圣石洞穴 设置」」.
TAB_WORDS = {"中游": 0, "困难": 1, "困難": 1, "极难": 2, "極難": 2}
TAB_WORDS_MIN = 2
TAB_BELOW_TOP = 124
BUTTON_ABOVE_BOTTOM = 54
TAB_XS = (875, 1055, 1235)
TALL_WINDOW = (204, 875)
TAB_POINTS = tuple((x, TALL_WINDOW[0] + TAB_BELOW_TOP) for x in TAB_XS)
TAB_HALF_WIDTH, TAB_HALF_HEIGHT = 60, 16
# Lit tab: blue (BGR ≈ 106, 80, 66); others dark grey (≈ 48, 42, 42).
TAB_LIT_MIN_BLUE = 80
TAB_LIT_MIN_BLUE_OVER_RED = 25
LIST_ROI = (590, 380, 740, 400)
LIST_SCROLL_POINT = (960 / 1920, 580 / 1080)
LIST_SCROLL_NOTCHES = 3
LIST_MAX_SCROLLS = 4
STAGE_MAX_SCROLLS = 12  # 10 stages, four on screen; the end stops it sooner
RADIO_X = 616
RADIO_HALF = 3
RADIO_LIT_MIN = 150  # chosen ≈ 215, empty ≈ 31
LOCK_WORDS = ("消灭该难度", "首领后", "即可进行")
# 结算 line for a 圣石洞穴 whose 难度 is still locked (Leo 12-15, YES-BD2 #125).
CAVE_LOCKED_NOTE = player_fix.mark("关卡未解锁，材料未消耗，请至设置页修改关卡")
# The same for a rice row whose chosen 难度 is not open: the game lights its
# tab but keeps 确认 grey (YES-BD2 #156, player 12-19: 哥布林遗迹 极难, the
# row still 普通; 确认 pressed twice, the whole 快速狩猎 tried three times).
RICE_LOCKED_NOTE = player_fix.mark("{row}{difficulty}关卡未解锁，米饭未消耗，请至设置页修改关卡")
# The hunt set to take the rice is locked itself: no other hunt takes it
# (Leo 12-30 「不要直接挑戰低難度的」「就跳過提醒」).
HUNT_LOCKED_NOTE = player_fix.mark("{row}没解锁，米饭未消耗。请在游戏里解锁，或至设置页把「{key}」改成能打的")
# 狩猎场: the chosen stage itself is locked in this 难度 (YES-BD2 #206).
STAGE_LOCKED_NOTE = player_fix.mark(
    "狩猎场{difficulty}选着的「{stage}」没解锁，米饭未消耗。请在游戏的每日结算点狩猎场的 ☰ 改选能打的关卡{can}，或至设置页修改难度"
)
STAGE_LOCKED, STAGE_OPEN = "锁着", "能打"
# 确认 grey: its middle well under 取消's (lit ≈ 190 both, grey ≈ 80).
CONFIRM_GREY_SHARE = 0.6
CONFIRM_GREY_CANCEL_MIN = 120
CONFIRM_HALF_WIDTH, CONFIRM_HALF_HEIGHT = 60, 8
CONFIRM_GREY_LOOKS = 2
CONFIRM_GREY_LOOK_SECONDS = 0.4
STAGE_PATTERN = re.compile(r"^\d{1,2}[.．。,]")
CONFIRM_X, CANCEL_X = 1071, 848
CONFIRM_POINT = (CONFIRM_X, TALL_WINDOW[1] - BUTTON_ABOVE_BOTTOM)
CANCEL_POINT = (CANCEL_X, TALL_WINDOW[1] - BUTTON_ABOVE_BOTTOM)

# The bottom bar and the 一键进行 run: src/tasks/daily_settle (the end-of-run
# look at 每日结算 presses it too).
ONE_CLICK_POINT = daily_settle.ONE_CLICK_POINT

RESULT_SKIPPED = "skipped"
RESULT_RAN = "ran"
RESULT_FAILED = "failed"


def reference_frame(frame):
    """``frame`` at 1920x1080, for pixel checks at reference points."""
    height, width = frame.shape[:2]
    if (width, height) == REFERENCE_SIZE:
        return frame
    return cv2.resize(frame, REFERENCE_SIZE, interpolation=cv2.INTER_AREA)


def menu_icon_y(frame, title_y: float) -> float | None:
    """Centre of the row's ☰ icon near ``title_y + MENU_BELOW_TITLE``."""
    ref = reference_frame(frame)
    gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY) if ref.ndim == 3 else ref
    expected = title_y + MENU_BELOW_TITLE
    top = max(0, round(expected - MENU_ICON_SEARCH))
    bottom = min(gray.shape[0], round(expected + MENU_ICON_SEARCH))
    band = gray[top:bottom, MENU_ICON_LEFT:MENU_ICON_RIGHT]
    if band.size == 0:
        return None
    bright = band > float(np.median(band)) + MENU_ICON_CONTRAST
    lines = []
    start = None
    for index, on in enumerate(list(bright.mean(axis=1) >= MENU_ICON_LINE_RATIO) + [False]):
        if on and start is None:
            start = index
        elif not on and start is not None:
            lines.append((start, index - 1))
            start = None
    if len(lines) < 3:
        return None
    return top + (lines[0][0] + lines[-1][1]) / 2


def anchored_titles(frame, titles: dict[str, float]) -> dict[str, float]:
    """``titles`` moved so each row's ☰ sits exactly MENU_BELOW_TITLE under it
    (the ☰, MAX, count and 「+100%」 offsets all hang on the title)."""
    anchored = dict(titles)
    for label, title_y in titles.items():
        icon = menu_icon_y(frame, title_y)
        if icon is not None:
            anchored[label] = icon - MENU_BELOW_TITLE
    return anchored


def difficulty_index(value: object) -> int:
    text = str(value or "")
    return DIFFICULTIES.index(text) if text in DIFFICULTIES else DIFFICULTIES.index(DIFFICULTY_DEFAULT)


def up_ribbon(frame, title_y: float) -> bool:
    """The row carries today's orange ↑ ribbon (金币UP / 史莱姆UP) at its top left."""
    ref = reference_frame(frame)
    top = max(0, round(title_y - UP_ABOVE_TITLE))
    patch = ref[top : max(top, round(title_y + UP_BELOW_TITLE)), UP_LEFT:UP_RIGHT]
    if patch.size == 0:
        return False
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    orange = ((hue >= 6) & (hue <= 30) & (sat >= 100) & (val >= 100)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(orange, connectivity=8)
    if count < 2:
        return False
    best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, area = (int(v) for v in stats[best])
    (w_low, w_high), (h_low, h_high) = UP_SIZE
    if area < UP_MIN_AREA or not (w_low <= w <= w_high and h_low <= h <= h_high):
        return False
    # The ↑: paler and brighter than the ribbon around it, inside its box.
    inside = labels[y : y + h, x : x + w] == best
    ribbon_sat = float(np.median(sat[y : y + h, x : x + w][inside]))
    ribbon_val = float(np.median(val[y : y + h, x : x + w][inside]))
    box_sat, box_val = sat[y : y + h, x : x + w], val[y : y + h, x : x + w]
    arrow = (~inside) & (box_sat <= ribbon_sat - 50) & (box_val >= min(250.0, ribbon_val + 20))
    return int(arrow.sum()) >= UP_ARROW_MIN


def rows_doubled(frame, titles: dict[str, float]) -> dict[str, bool]:
    """Each row's ↑ ribbon (today's double)."""
    return {label: frame is not None and up_ribbon(frame, title_y) for label, title_y in titles.items()}


@dataclass(frozen=True)
class SettingsWindow:
    """Where the open 「XX 设置」 window is (reference y of its edges)."""

    top: float
    bottom: float

    @property
    def tab_y(self) -> int:
        return round(self.top + TAB_BELOW_TOP)

    @property
    def button_y(self) -> int:
        return round(self.bottom - BUTTON_ABOVE_BOTTOM)

    def tab_point(self, index: int) -> tuple[int, int]:
        return TAB_XS[index], self.tab_y

    @property
    def confirm_point(self) -> tuple[int, int]:
        return CONFIRM_X, self.button_y

    @property
    def cancel_point(self) -> tuple[int, int]:
        return CANCEL_X, self.button_y


TALL = SettingsWindow(*TALL_WINDOW)


def window_edges(frame) -> tuple[int, int] | None:
    """Top and bottom of the centred window: the longest run of window-grey
    rows just inside its left edge, dark (dimmed page) above and below."""
    ref = reference_frame(frame)
    gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY) if ref.ndim == 3 else ref
    lo, hi = WINDOW_EDGE_SEARCH
    band = gray[lo:hi, WINDOW_EDGE_LEFT:WINDOW_EDGE_RIGHT].astype(float).mean(axis=1)
    best = None
    start = None
    for index, value in enumerate(list(band) + [0.0]):
        if value >= WINDOW_INSIDE_MIN and start is None:
            start = index
        elif value < WINDOW_INSIDE_MIN and start is not None:
            if best is None or index - start > best[1] - best[0]:
                best = (start, index)
            start = None
    if best is None or best[1] - best[0] < WINDOW_MIN_HEIGHT:
        return None
    top, bottom = best
    # Dark on both sides: on the bare page (no window) the band is grey all
    # the way, so the run touches the search edges.
    if top == 0 or bottom >= len(band):
        return None
    if band[max(0, top - 6) : top - 2].max(initial=0) > WINDOW_OUTSIDE_MAX:
        return None
    if band[bottom + 2 : bottom + 6].max(initial=0) > WINDOW_OUTSIDE_MAX:
        return None
    return lo + top, lo + bottom - 1


def settings_window(frame, title_centre_y: float | None = None) -> SettingsWindow:
    """The open window's place: its measured edges when they fit the title,
    else from the title alone (the window is centred on y 540), else the
    tall window."""
    edges = None
    try:
        edges = window_edges(frame) if frame is not None else None
    except Exception:  # a pixel problem keeps the title's estimate
        edges = None
    if title_centre_y is None:
        return SettingsWindow(*edges) if edges else TALL
    guess_top = title_centre_y - WINDOW_TOP_OVER_TITLE
    if edges and abs(edges[0] - guess_top) <= 30 and abs(sum(edges) / 2 - WINDOW_CENTRE_Y) <= 30:
        return SettingsWindow(*edges)
    return SettingsWindow(guess_top, 2 * WINDOW_CENTRE_Y - 1 - guess_top)


def settings_title(boxes: list, titles: tuple[str, ...] = ()):
    """The 「XX 设置」 title box among ``boxes``: 设置 with one of ``titles``
    (default: any hunt row's) on its line; OCR may split 「哥布林遗迹」 and
    「设置」 into two boxes.  A bare 「设置」 is not it: the battle pause menu
    has one in the same place."""
    titles = titles or tuple(word for row in HUNT_ROWS for word in row.titles)
    for box in boxes:
        text = normalize_ocr_text(getattr(box, "name", ""))
        if not any(word in text for word in SETTINGS_WORDS):
            continue
        y = float(getattr(box, "y", 0)) + float(getattr(box, "height", 0) or 0) / 2
        line = " ".join(
            normalize_ocr_text(getattr(other, "name", ""))
            for other in boxes
            if abs(float(getattr(other, "y", 0)) + float(getattr(other, "height", 0) or 0) / 2 - y) <= 15
        )
        if any(normalize_ocr_text(word) in line for word in titles):
            return box
    return None


def box_centre_y(box) -> float:
    return float(box.y) + float(getattr(box, "height", 0) or 0) / 2


def settings_window_by_tabs(frame, boxes: list) -> SettingsWindow | None:
    """The open window when its title was not read: grey edges centred on
    y 540 with two or more 难度 tab words between them."""
    if frame is None:
        return None
    try:
        edges = window_edges(frame)
    except Exception:  # a pixel problem: not seen this way
        return None
    if edges is None or abs(sum(edges) / 2 - WINDOW_CENTRE_Y) > 30:
        return None
    top, bottom = edges
    tabs = set()
    for box in boxes or ():
        text = normalize_ocr_text(getattr(box, "name", ""))
        raw = str(getattr(box, "name", ""))
        if top <= box_centre_y(box) <= bottom:
            tabs.update(index for word, index in TAB_WORDS.items() if word in text or word in raw)
    return SettingsWindow(top, bottom) if len(tabs) >= TAB_WORDS_MIN else None


def lit_tab(frame, window: SettingsWindow = TALL) -> int | None:
    """Which 难度 tab is lit in the open settings window (None: none reads lit)."""
    ref = reference_frame(frame)
    best, best_blue = None, -1.0
    tab_top, tab_bottom = window.tab_y - TAB_HALF_HEIGHT, window.tab_y + TAB_HALF_HEIGHT + 1
    for index, x in enumerate(TAB_XS):
        patch = ref[tab_top:tab_bottom, x - TAB_HALF_WIDTH : x + TAB_HALF_WIDTH].reshape(-1, 3)
        blue, _green, red = (float(v) for v in patch.mean(0))
        if blue >= TAB_LIT_MIN_BLUE and blue - red >= TAB_LIT_MIN_BLUE_OVER_RED and blue > best_blue:
            best, best_blue = index, blue
    return best


def confirm_grey(frame, window: SettingsWindow = TALL) -> bool:
    """The window's 确认 is greyed out while 取消 is lit (the 难度 picked is
    not open yet).  No frame: not known grey."""
    if frame is None:
        return False
    ref = reference_frame(frame)

    def middle(x: int) -> float:
        y = window.button_y
        patch = ref[
            max(0, y - CONFIRM_HALF_HEIGHT) : y + CONFIRM_HALF_HEIGHT + 1,
            max(0, x - CONFIRM_HALF_WIDTH) : x + CONFIRM_HALF_WIDTH + 1,
        ]
        return float(patch.mean()) if patch.size else 0.0

    cancel = middle(CANCEL_X)
    return cancel >= CONFIRM_GREY_CANCEL_MIN and middle(CONFIRM_X) < cancel * CONFIRM_GREY_SHARE


def radio_chosen(frame, y: float) -> bool:
    ref = reference_frame(frame)
    cy = round(y)
    patch = ref[cy - RADIO_HALF : cy + RADIO_HALF + 1, RADIO_X - RADIO_HALF : RADIO_X + RADIO_HALF + 1]
    return patch.size > 0 and float(patch.mean()) >= RADIO_LIT_MIN


def count_value(text: str) -> int | None:
    """「12次」 → 12 (the row's run count)."""
    # 「0次」 is now and then read 「O次」.
    cleaned = re.sub(r"[Oo](?=\s*次)", "0", str(text).replace(",", ""))
    matched = re.search(r"(\d{1,4})\s*次", cleaned)
    return int(matched.group(1)) if matched else None


def hunt_row_titles(boxes: list) -> dict[str, float]:
    """Each hunt row's title top (reference y) among the list's boxes.

    Anywhere on the list: a row not unlocked yet sits at the bottom (new
    account, Leo 12-03: 哥布林遗迹 / 史莱姆王国 under 任务奖励)."""
    found = {}
    for row in HUNT_ROWS:
        y = daily_settle.row_title_y(boxes, daily_settle.SettleRow(row.label, row.titles))
        if y is not None:
            found[row.label] = y
    return found


def row_done_read(boxes: list, title_y: float) -> bool:
    """「完成」 in the row's button band (right of x 1690, under its title)."""
    for box in boxes or ():
        text = normalize_ocr_text(getattr(box, "name", ""))
        if not any(word in text for word in DONE_WORDS):
            continue
        if float(getattr(box, "x", 0)) < DONE_BUTTON_LEFT:
            continue
        if title_y - DONE_ABOVE_TITLE <= float(getattr(box, "y", -1e9)) <= title_y + DONE_BELOW_TITLE:
            return True
    return False


def row_greyed(frame, title_y: float) -> bool:
    """The row is drawn grey: its MAX words dim and no lit ☰ on it."""
    if frame is None:
        return False
    ref = reference_frame(frame)
    gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY) if ref.ndim == 3 else ref
    top = max(0, round(title_y + MAX_WORD_BELOW_TITLE))
    patch = gray[top : top + MAX_WORD_HEIGHT, MAX_WORD_LEFT:MAX_WORD_RIGHT]
    if patch.size == 0:
        return False
    return float(np.percentile(patch, 95)) < MAX_DIM_P95 and menu_icon_y(frame, title_y) is None


def hunt_rows_done(frame, boxes: list, titles: dict[str, float]) -> set[str]:
    """Rows already hunted today: 「完成」 read on the button, or the row greyed."""
    done = set()
    for label, title_y in titles.items():
        if row_done_read(boxes, title_y):
            done.add(label)
            continue
        try:
            if row_greyed(frame, title_y):
                done.add(label)
        except Exception:  # a pixel problem: the word alone decides
            pass
    return done


def hunt_rows_locked(boxes: list, titles: dict[str, float]) -> set[str]:
    """Rows with 「…后可解锁」 under their title (not unlocked yet)."""
    locked = set()
    for label, title_y in titles.items():
        for box in boxes:
            text = normalize_ocr_text(getattr(box, "name", ""))
            y = float(getattr(box, "y", -1e9))
            if any(word in text for word in UNLOCK_WORDS) and title_y < y <= title_y + UNLOCK_BELOW_TITLE:
                locked.add(label)
    return locked


def usable_hunt_rows(titles: dict[str, float], locked: set[str]) -> list[str]:
    """Rows to set up: read, unlocked, with ☰ and MAX above the 一键进行 bar.
    Unlocked rows come first on the page, so one pushed below the bar is a
    locked one whose lock line was not read."""
    return [
        row.label
        for row in HUNT_ROWS
        if row.label in titles
        and row.label not in locked
        and titles[row.label] + MAX_BELOW_TITLE + 20 <= daily_settle.LIST_BOTTOM
    ]


def stage_list(boxes: list) -> list[tuple[str, float, bool]]:
    """(name, centre y, locked) of each stage in the 狩猎场 list, top to bottom."""
    stages = []
    locks = []
    for box in boxes:
        text = normalize_ocr_text(getattr(box, "name", ""))
        centre = float(box.y) + float(getattr(box, "height", 0) or 0) / 2
        if STAGE_PATTERN.match(text):
            stages.append((text, centre))
        elif any(word in text for word in LOCK_WORDS):
            locks.append(centre)
    stages.sort(key=lambda stage: stage[1])
    return [(name, y, any(abs(y - lock) < 40 for lock in locks)) for name, y in stages]


def stage_rows(boxes: list) -> list[tuple[float, bool]]:
    """(centre y, locked) of each stage in the 狩猎场 list, top to bottom."""
    return [(y, locked) for _name, y, locked in stage_list(boxes)]


# 「火之洞穴」 「水之洞穴」 「风之洞穴」 「光明洞穴」 「黑暗洞穴」 (繁中 「風之洞穴」
# comes in as 风 through the word table).  All five are open every day (Leo
# 12-05); the window shows four at a time.
CAVE_PATTERN = re.compile(r"([火水风光暗]).?之?.?洞穴")


def cave_boxes(boxes: list) -> dict:
    """Element → name box of each cave the ☰ list shows on screen now."""
    caves = {}
    for box in boxes:
        matched = CAVE_PATTERN.search(normalize_ocr_text(getattr(box, "name", "")))
        if matched and matched.group(1) not in caves:
            caves[matched.group(1)] = box
    return caves


def cave_locked(boxes: list, cave_box) -> bool:
    """The cave's row carries the lock line 「消灭该难度的首领后即可进行」.

    YES-BD2 #125 (player 12-14, v0.5.46 简中): 黑暗洞穴 at 极难 with its boss
    never beaten; its radio lit, a lock and that line beside it, 确认 grey.
    The tool pressed the grey 确认 twice per try and failed 「按了确认没关掉」.
    Same words and distance as a locked 狩猎场 stage (stage_rows)."""
    centre = float(cave_box.y) + float(getattr(cave_box, "height", 0) or 0) / 2
    for box in boxes or ():
        text = normalize_ocr_text(getattr(box, "name", ""))
        if not any(word in text for word in LOCK_WORDS):
            continue
        y = float(getattr(box, "y", -1e9)) + float(getattr(box, "height", 0) or 0) / 2
        if abs(y - centre) < 40:
            return True
    return False


def cave_rows(boxes: list) -> dict[str, float]:
    """Element → centre y of each cave the ☰ list shows on screen now."""
    return {
        element: float(box.y) + float(getattr(box, "height", 0) or 0) / 2
        for element, box in cave_boxes(boxes).items()
    }


def double_case(doubled: dict[str, bool]) -> str | None:
    """"金币" / "史莱姆" / "都" from the 哥布林 / 史莱姆 ribbons; None: neither read."""
    gold, slime = doubled.get(GOBLIN.label, False), doubled.get(SLIME.label, False)
    if gold and slime:
        return "都"
    if gold:
        return "金币"
    if slime:
        return "史莱姆"
    return None


class SettleQuickHuntMixin(daily_settle.DailySettleMixin):
    """快速狩猎 through 每日结算; host also has QuickHuntFeatureMixin (settings, stone counts)."""

    def run_quick_hunt(self) -> bool:
        # The old route (首页 快速狩猎 icon → 冒险航线/狩猎场 maps) is no longer
        # walked (Leo 12-03 「已經不用進餐廳 和 狩獵場畫面了吧」).
        return self.run_settle_quick_hunt()

    def run_settle_quick_hunt(self) -> bool:
        self._status_set("快速狩猎当前阶段", "打开每日结算")
        if not self._open_daily_settle():
            self._status_set("快速狩猎结果", "没打开每日结算")
            return False
        success = True
        try:
            success = self._settle_quick_hunt_on_page()
        finally:
            if not self._leave_to_home(daily_settle.LABEL, daily_settle.TITLE_KEYWORDS):
                success = False
        self._status_set("快速狩猎结果", "完成" if success else "失败")
        return success

    # -- the page ----------------------------------------------------------

    def _settle_hunt_titles(self) -> dict[str, float]:
        boxes = self._hunt_boxes = self._wait_boxes(
            daily_settle.LIST_ROI,
            "每日结算狩猎行",
            ready=lambda found: len(hunt_row_titles(found)) == len(HUNT_ROWS),
            timeout=daily_settle.LIST_READ_SECONDS + 2.0,
            reference=True,
        )
        titles = hunt_row_titles(boxes)
        try:
            anchored = anchored_titles(self.capture_frame(), titles)
        except Exception as exc:  # a read problem only keeps the OCR rows
            reraise_if_stopping()
            self.log_info(f"快速狩猎：找☰图示出错（{exc}），用标题位置。")
            return titles
        moved = {
            label: round(anchored[label] - y) for label, y in titles.items() if abs(anchored[label] - y) >= 3
        }
        if moved:
            self.log_info(f"快速狩猎：照☰图示修正行位置 {moved}。")
        return anchored

    def _settle_hunt_locked(self, titles: dict[str, float]) -> set[str]:
        return hunt_rows_locked(getattr(self, "_hunt_boxes", None) or [], titles)

    def _settle_quick_hunt_on_page(self) -> bool:
        """Set the hunts up (what can be), then 一键进行 whatever happened:
        it also does the 免费抽抽乐, 收菜, 任务奖励 and 游戏内容奖励 (Leo 12-03
        「點一鍵進行 也會抽抽樂」)."""
        ok, maxed = self._settle_hunts_set_up()
        return self._settle_one_click(maxed) and ok

    def _settle_hunts_set_up(self) -> tuple[bool, list[str]]:
        titles = self._settle_hunt_titles()
        locked = self._settle_hunt_locked(titles)
        usable = usable_hunt_rows(titles, locked)
        left_out = [row.label for row in HUNT_ROWS if row.label not in usable]
        if left_out:
            self._status_set("快速狩猎没解锁", "、".join(left_out))
            self.log_info(f"快速狩猎：{'、'.join(left_out)}没解锁（或不在页面上），不打。")
            problem_report.keep_skip_frame(f"快速狩猎：{'、'.join(left_out)}没解锁（或不在页面上）", own=True)
        if not usable:
            self._note_why("每日结算上没有能打的狩猎")
            self._save_flow_diagnostic("settle_quick_hunt_rows_missing")
            return False, []

        done = self._settle_hunt_done({label: titles[label] for label in usable})
        if done:
            names = "、".join(row.label for row in HUNT_ROWS if row.label in done)
            self._status_set("快速狩猎今天已打", names)
            self.log_info(f"快速狩猎：{names}今天已经打过了（按钮是「完成」），不再设置。")
            usable = [label for label in usable if label not in done]
        if not usable:
            self._status_set("快速狩猎米饭", "今天都打过了")
            self.log_info("快速狩猎：四个狩猎今天都打过了，一键进行只领其他几行。")
            return True, []

        rice_rows = {row.label for row in HUNT_ROWS if row is not CRYSTAL}
        if GOBLIN.label in done or SLIME.label in done:
            # The doubled one was hunted today: the rice went there already.
            target = None
            self.log_info("快速狩猎：哥布林遗迹/史莱姆王国今天已经打过，米饭不再打。")
            self._status_set("快速狩猎米饭目标", "今天已经打过双倍关卡")
            rice_rows = set()
        elif GOBLIN.label in usable or SLIME.label in usable:
            doubled = self._settle_doubled_now(
                {label: titles[label] for label in (GOBLIN.label, SLIME.label) if label in usable},
            )
            self._status_set(
                "快速狩猎双倍识别",
                "、".join(f"{label}={'双倍' if on else '-'}" for label, on in doubled.items()),
            )
            target = self._settle_rice_target(doubled)
        else:
            # Neither unlocked (Leo's new account 12-03): 狩猎场 is the only
            # hunt there is, no pick of the player's is passed over.
            target = HUNTING_GROUND.target if HUNTING_GROUND.label in usable else None
            if target:
                self.log_info("快速狩猎：哥布林遗迹和史莱姆王国都没解锁，米饭打狩猎场。")
                self._status_set("快速狩猎米饭目标", "没解锁双倍关卡：狩猎场")
        ok = target is not None or not (rice_rows & set(usable))
        chosen = next((row for row in HUNT_ROWS if row.target == target), None)
        if chosen is not None and chosen.label not in usable:
            note = HUNT_LOCKED_NOTE.format(row=chosen.label, key=self._settle_target_key)
            self.log_info(f"快速狩猎：米饭目标{chosen.label}没解锁，不换别的，米饭不打。")
            self._status_set("快速狩猎米饭", note)
            run_report.add_skip_note(note)
            target = None

        rows = [
            row for row in HUNT_ROWS
            if row.label in usable and (row is CRYSTAL or (target and row.target == target))
        ]
        for row in list(rows):
            if self._settle_hunt_setup(row, titles[row.label]):
                continue
            # This row is skipped with its reason noted; the others go on,
            # unless its window is still in front of the page.
            skip = str(
                getattr(self, "_settle_cave_skip" if row is CRYSTAL else "_settle_row_skip", "") or ""
            )
            if skip:
                self._status_set("快速狩猎火把" if row is CRYSTAL else "快速狩猎米饭", skip)
                run_report.add_skip_note(skip)
            else:
                ok = False
            rows.remove(row)
            if self._settle_any_window():
                return False, []
        maxed = []
        for row in rows:
            count = self._settle_hunt_max(row, titles[row.label])
            if count is None:
                ok = False
            elif count > 0:
                maxed.append(row.label)
        if not maxed:
            self._status_set("快速狩猎米饭", "米饭和火把都没有")
            self.log_info("快速狩猎：没有要打的次数，一键进行只领其他几行。")
        return ok, maxed

    def _settle_hunt_done(self, titles: dict[str, float]) -> set[str]:
        try:
            frame = self.capture_frame()
        except Exception:  # no frame: the words alone decide
            reraise_if_stopping()
            frame = None
        return hunt_rows_done(frame, getattr(self, "_hunt_boxes", None) or [], titles)

    @staticmethod
    def _settle_doubled(frame, titles: dict[str, float]) -> dict[str, bool]:
        return rows_doubled(frame, titles)

    def _settle_doubled_now(self, titles: dict[str, float]) -> dict[str, bool]:
        """The ↑ ribbon of ``titles``, looked at again on fresh frames while
        none is seen: a page still fading in."""
        doubled = {}
        for look in range(DOUBLE_LOOKS):
            if look:
                self.sleep(DOUBLE_LOOK_SECONDS)
            doubled = self._settle_doubled(self.capture_frame(), titles)
            if any(doubled.values()):
                break
            if look + 1 < DOUBLE_LOOKS:
                self.log_info("快速狩猎：这次没看到双倍的↑标记，再看一次。")
        return doubled

    def _settle_rice_target(self, doubled: dict[str, bool]) -> str | None:
        case = double_case(doubled)
        if case is None:
            # One of the two is always doubled (Leo 2026-10-12 「不會沒有雙倍」).
            self.log_info("快速狩猎：哥布林遗迹和史莱姆王国左上角都没认出双倍的↑标记，米饭先不打。")
            self._note_why("每日结算上没认出哥布林遗迹/史莱姆王国左上角双倍的↑标记")
            self._save_flow_diagnostic("settle_quick_hunt_no_double")
            return None
        key = self._settle_target_key = QUICK_HUNT_TARGET_KEYS[case]
        target = str(self.config.get(key, QUICK_HUNT_TARGET_DEFAULTS[key]) or "")
        if target not in QUICK_HUNT_TARGETS:
            target = QUICK_HUNT_TARGET_DEFAULTS[key]
        self.log_info(f"快速狩猎：{key}，米饭全部打{target}。")
        self._status_set("快速狩猎米饭目标", f"{key}：{target}")
        return target

    # -- one row's ☰ window ---------------------------------------------------

    def _settle_window_read(self, titles: tuple[str, ...], name: str) -> SettingsWindow | None:
        """The open 「XX 设置」 window (``titles``: one of them in its title), or None."""
        frame = self.capture_frame()
        boxes = self._reference_boxes(frame, SETTINGS_TITLE_ROI, name)
        box = settings_title(boxes, titles)
        if box is not None:
            return settings_window(frame, box_centre_y(box))
        # Title not read: the window's edges with its 难度 tabs inside.
        return settings_window_by_tabs(frame, boxes)

    def _settle_hunt_window(self, row: HuntRow) -> bool:
        window = self._settle_window_read(row.titles, f"{row.label}设置标题")
        if window is not None:
            self._settle_open_window = window
        return window is not None

    def _settle_any_window(self) -> bool:
        return self._settle_window_read((), "设置标题") is not None

    def _settle_window(self) -> SettingsWindow:
        return getattr(self, "_settle_open_window", None) or TALL

    def _settle_hunt_setup(self, row: HuntRow, title_y: float) -> bool:
        """Open the row's ☰, pick its 难度 (and cave / stage), 确认."""
        label = f"快速狩猎·{row.label}"
        want = difficulty_index(self.config.get(row.difficulty_key, DIFFICULTY_DEFAULT))
        self._status_set("快速狩猎当前阶段", f"{row.label}：选{DIFFICULTIES[want]}")
        menu = (MENU_X, round(title_y + MENU_BELOW_TITLE))
        self._settle_open_window = None
        self._settle_row_skip = ""
        opened = self.press_and_confirm(
            f"{label}：打开☰设置",
            lambda: self._click_reference(*menu, after_sleep=0.6),
            lambda: self._settle_hunt_window(row),
            eager=True,
            still_before=lambda: not self._settle_any_window(),
            timeout=3.0,
        )
        if not opened:
            self.log_info(f"{label}：按了☰，没看到「{row.label} 设置」。")
            self._note_why(f"按了{row.label}的☰，没看到设置窗口")
            self._save_flow_diagnostic("settle_quick_hunt_menu_not_opened")
            return False
        window = self._settle_window()
        self.log_info(f"{label}：设置窗口 y {window.top:.0f}–{window.bottom:.0f}。")

        if lit_tab(self.capture_frame(), window) != want:
            point = window.tab_point(want)
            picked = self.press_and_confirm(
                f"{label}：选{DIFFICULTIES[want]}",
                lambda: self._click_reference(*point, after_sleep=0.5),
                lambda: lit_tab(self.capture_frame(), window) == want,
                eager=True,
                still_before=lambda: lit_tab(self.capture_frame(), window) != want,
                timeout=2.0,
            )
            if not picked:
                return self._settle_hunt_give_up(label, f"{row.label}的难度「{DIFFICULTIES[want]}」没选上")

        if row is CRYSTAL:
            self._settle_cave_difficulty = DIFFICULTIES[want]
            self._settle_cave_skip = ""
            cave_problem = self._settle_pick_cave(label)
            if cave_problem and self._settle_cave_skip:
                self._settle_hunt_cancel(label)
                return False
            if cave_problem:
                return self._settle_hunt_give_up(label, cave_problem)
        kept = row is not HUNTING_GROUND or self._settle_keep_stage(label, DIFFICULTIES[want])
        if self._settle_row_skip:
            return self._settle_hunt_cancel(label)
        if not kept and not self._settle_confirm_grey(window):  # grey: skipped below
            return self._settle_hunt_give_up(label, "狩猎场这个难度没有能打的关卡")
        if row is not CRYSTAL and self._settle_confirm_grey(window):
            # Leo 12-15 for the cave (YES-BD2 #125) 「處理就是跳過 然後結算要說
            # 關卡未解鎖」: the same here, skipped and not failed.
            difficulty = DIFFICULTIES[want]
            self.log_info(
                f"{label}：{difficulty}的确认是灰的（这个难度还没解锁），跳过，米饭不用。"
            )
            self._settle_row_skip = RICE_LOCKED_NOTE.format(row=row.label, difficulty=difficulty)
            problem_report.keep_skip_frame(self._settle_row_skip, self.capture_frame())
            self._settle_hunt_cancel(label)
            return False

        closed = self.press_and_confirm(
            f"{label}：确认",
            lambda: self._click_reference(*window.confirm_point, after_sleep=0.6),
            lambda: not self._settle_any_window(),
            still_before=lambda: self._settle_hunt_window(row),
            timeout=3.0,
        )
        if not closed:
            return self._settle_hunt_give_up(label, f"{row.label}设置按了确认没关掉")
        self.log_info(f"{label}：难度{DIFFICULTIES[want]}，已确认。")
        return True

    def _settle_confirm_grey(self, window: SettingsWindow) -> bool:
        """确认 stays grey on every look (a tab just pressed may still fade)."""
        for look in range(CONFIRM_GREY_LOOKS):
            if look:
                self.sleep(CONFIRM_GREY_LOOK_SECONDS)
            if not confirm_grey(self.capture_frame(), window):
                return False
        return True

    def _settle_hunt_give_up(self, label: str, why: str) -> bool:
        self.log_info(f"{label}：{why}，按取消。")
        self._note_why(why)
        self._save_flow_diagnostic("settle_quick_hunt_setup_failed")
        return self._settle_hunt_cancel(label)

    def _settle_hunt_cancel(self, label: str) -> bool:
        """The open ☰ window's 取消; always False (the row is not set up)."""
        window = self._settle_window()
        self.press_and_confirm(
            f"{label}：取消",
            lambda: self._click_reference(*window.cancel_point, after_sleep=0.6),
            lambda: not self._settle_any_window(),
            eager=True,
            still_before=self._settle_any_window,
            timeout=3.0,
        )
        return False

    def _settle_list_boxes_now(self, name: str) -> list:
        return self._reference_boxes(self.capture_frame(), LIST_ROI, name)

    def _settle_pick_cave(self, label: str) -> str | None:
        """Choose the element's cave in the ☰ list; None when chosen, else why.

        All five caves are open every day (Leo 12-05), but the list can open
        scrolled down to the cave chosen last (issue #109 / #111: 光明 and
        黑暗 shown, 火 above out of sight), so it is searched up AND down."""
        element = self._quick_hunt_stone_element()  # the setting, or the least held
        if element is None:
            return "圣石数量没读到，不知道打哪个洞穴"
        self._settle_cave_list_boxes = []
        box, seen = self._settle_find_cave(element)
        if box is None:
            self.log_info(
                f"{label}：洞穴列表上下都找过，没找到{element}属性洞穴"
                f"（看到：{'、'.join(seen) or '没读到洞穴名'}）。"
            )
            return f"圣石洞穴列表里没找到{element}属性洞穴"
        if cave_locked(self._settle_cave_list_boxes, box):
            difficulty = str(getattr(self, "_settle_cave_difficulty", "") or "")
            # Its 确认 stays grey (YES-BD2 #125).  Leo 12-15 「處理就是跳過
            # 然後結算要說關卡未解鎖」: skipped, not failed; the other hunts
            # and 一键进行 still run.
            self.log_info(
                f"{label}：{element}属性洞穴{difficulty or '这个难度'}还没解锁"
                f"（要先打倒该难度首领），跳过，火把不用。"
            )
            # Leo's own words for the summary (12-15).
            self._settle_cave_skip = CAVE_LOCKED_NOTE
            problem_report.keep_skip_frame(CAVE_LOCKED_NOTE, self.capture_frame())
            return CAVE_LOCKED_NOTE
        y = float(box.y) + float(box.height) / 2
        if radio_chosen(self.capture_frame(), y):
            self.log_info(f"{label}：{element}属性洞穴已选上。")
            return None
        chosen = self.press_and_confirm(
            f"{label}：选{element}属性洞穴",
            lambda: self._click_reference_box(box, after_sleep=0.5),
            lambda: radio_chosen(self.capture_frame(), y),
            patient=False,
            second_at=0.0,
            still_before=lambda: not radio_chosen(self.capture_frame(), y),
            timeout=2.0,
        )
        return None if chosen else f"{element}属性洞穴按了没选上"

    def _settle_find_cave(self, element: str) -> tuple[object | None, list[str]]:
        """The element's name box once on screen: this page, then scrolling up
        until the list stops moving, then down; and every cave seen."""
        seen: list[str] = []

        def look() -> tuple[object | None, str]:
            boxes = self._settle_list_boxes_now(f"{element}之洞穴")
            self._settle_cave_list_boxes = boxes
            caves = cave_boxes(boxes)
            seen.extend(name for name in caves if name not in seen)
            return caves.get(element), self._boxes_text(boxes)

        box, text = look()
        if box is not None:
            return box, seen
        for notches in (LIST_SCROLL_NOTCHES, -LIST_SCROLL_NOTCHES):  # up, then down
            end = ListEnd(text)
            # One more scroll each way: a dropped wheel is tried again.
            for _ in range(LIST_MAX_SCROLLS + 1):
                self.scroll_client(LIST_SCROLL_POINT, notches, after_sleep=0.6)
                box, text = look()
                if box is not None:
                    return box, seen
                if end.reached(text):
                    break  # this end of the list
        return None, seen

    def _settle_keep_stage(self, label: str, difficulty: str = "") -> bool:
        """Keep the chosen 狩猎场 stage; locked in this 难度 → not hunted, and
        ``_settle_row_skip`` says which stage and what to do.  None chosen in
        this 难度 → the last open one.

        Each stage has its own lock in each 难度, and the radio stays on the
        stage chosen before when the 难度 changes, open there or not (seen
        on the caves, YES-BD2 #125).  YES-BD2 #206 (12-28 and 12-30): 确认
        was grey and the whole 难度 was said to be locked without a look at
        the stages.  No other stage or 难度 is taken instead (Leo 12-30
        「我建議不要直接挑戰低難度的」「直接停下來說明」)."""
        chosen, is_open = self._settle_chosen_stage()
        if is_open:
            return True
        if chosen:
            screen = self.capture_frame()  # the chosen stage in view, before the list moves
            listed = self._settle_stages_listed()
            self.log_info(
                f"{label}：选着的「{chosen}」没解锁，不换别的关卡，米饭不用。名单："
                f"{'、'.join(f'{name}（{state}）' for name, state in listed.items())}。"
            )
            # Its own lock line unread: the others' may be too, so none is named.
            sure = listed.get(chosen) == STAGE_LOCKED
            can = [name for name, state in listed.items() if state == STAGE_OPEN] if sure else []
            if can or not sure:
                self._settle_row_skip = STAGE_LOCKED_NOTE.format(
                    difficulty=difficulty, stage=chosen,
                    can=f"（能打的：{'、'.join(can)}）" if can else "",
                )
            else:
                self._settle_row_skip = RICE_LOCKED_NOTE.format(row=HUNTING_GROUND.label, difficulty=difficulty)
            problem_report.keep_skip_frame(self._settle_row_skip, screen)
            return False
        self.log_info(f"{label}：这个难度还没选关卡，选最后一个能打的。")
        for _page in self._settle_stage_pages(-LIST_SCROLL_NOTCHES):
            pass  # to the end of the list: the last open stage is wanted
        tried = set()
        for _frame, stages in self._settle_stage_pages(LIST_SCROLL_NOTCHES):
            for name, y, locked in reversed(stages):
                if locked or name in tried:
                    continue
                tried.add(name)
                if self._settle_press_stage(label, y):
                    self.log_info(f"{label}：选了「{name}」。")
                    return True
        return False

    def _settle_stages_listed(self) -> dict[str, str]:
        """Every stage of the list → locked or open, top to bottom."""
        for _page in self._settle_stage_pages(LIST_SCROLL_NOTCHES):
            pass  # to the top first
        listed = {}
        for _frame, stages in self._settle_stage_pages(-LIST_SCROLL_NOTCHES):
            for name, _y, locked in stages:
                listed.setdefault(name, STAGE_LOCKED if locked else STAGE_OPEN)
        return listed

    def _settle_stage_pages(self, notches: int):
        """(frame, stages) of the list now and after each scroll, to its end."""
        end = None
        for scroll in range(STAGE_MAX_SCROLLS + 1):
            if scroll:
                self.scroll_client(LIST_SCROLL_POINT, notches, after_sleep=0.6)
            frame = self.capture_frame()
            boxes = self._reference_boxes(frame, LIST_ROI, "狩猎场关卡")
            yield frame, stage_list(boxes)
            text = self._boxes_text(boxes)
            if end is None:
                end = ListEnd(text)
            elif end.reached(text):
                return

    def _settle_chosen_stage(self) -> tuple[str, bool]:
        """(name, open) of the stage whose radio is lit: this page, then down,
        then up; ("", False) when none is.  确认 grey says locked too: the
        lock line may go unread."""
        for notches in (-LIST_SCROLL_NOTCHES, LIST_SCROLL_NOTCHES):
            for frame, stages in self._settle_stage_pages(notches):
                for name, y, locked in stages:
                    if radio_chosen(frame, y):
                        return name, not locked and not self._settle_confirm_grey(self._settle_window())
        return "", False

    def _settle_press_stage(self, label: str, y: float) -> bool:
        """Press the stage at ``y``; True when it is chosen and 确认 is lit."""
        return bool(
            self.press_and_confirm(
                f"{label}：选关卡",
                lambda: self._click_reference(RADIO_X, round(y), after_sleep=0.5),
                lambda: radio_chosen(self.capture_frame(), y),
                patient=False,
                second_at=0.0,
                still_before=lambda: not radio_chosen(self.capture_frame(), y),
                timeout=2.0,
            )
        ) and not self._settle_confirm_grey(self._settle_window())

    # -- MAX and 一键进行 -------------------------------------------------------

    def _settle_row_count(self, title_y: float) -> int | None:
        roi = (COUNT_LEFT, max(0, round(title_y - COUNT_ABOVE_TITLE)), COUNT_WIDTH, COUNT_HEIGHT)
        boxes = self._reference_boxes(self.capture_frame(), roi, "狩猎次数")
        return count_value(self._boxes_text(boxes))

    def _settle_hunt_max(self, row: HuntRow, title_y: float) -> int | None:
        """Press the row's MAX; the run count after it (None: never read)."""
        label = f"快速狩猎·{row.label}"
        before = self._settle_row_count(title_y)
        point = (MAX_X, round(title_y + MAX_BELOW_TITLE))
        outcome = self.press_and_confirm(
            f"{label}：MAX",
            lambda: self._click_reference(*point, after_sleep=0.5),
            lambda: (self._settle_row_count(title_y) or 0) > 0,
            # 0 rice/torches: MAX leaves 0次; one look again is enough.
            patient=False,
            second_at=0.0,
            still_before=lambda: self._settle_row_count(title_y) == before,
            timeout=1.5,
        )
        count = self._settle_row_count(title_y)
        resource = "火把" if row is CRYSTAL else "米饭"
        if count is None:
            self.log_info(f"{label}：按了 MAX，没读到次数。")
            self._note_why(f"{row.label}按了 MAX 没读到次数")
            return None
        if not outcome or count == 0:
            self._status_set(f"快速狩猎{resource}", "0，跳过")
            self.log_info(f"{label}：MAX 后还是 0 次（{resource}用完了）。")
            if game_day_login.on_old_day():
                self._note_why(f"{resource}显示 0：{game_day_login.OLD_DAY_WHY}")
                return None
            return 0
        self._status_set(f"快速狩猎{resource}", f"{row.label} {count} 次")
        self.log_info(f"{label}：MAX = {count} 次。")
        return count


__all__ = [
    "CRYSTAL",
    "DIFFICULTIES",
    "DIFFICULTY_DEFAULT",
    "DIFFICULTY_KEYS",
    "GOBLIN",
    "HUNTING_GROUND",
    "HUNT_ROWS",
    "SLIME",
    "SettingsWindow",
    "SettleQuickHuntMixin",
    "cave_locked",
    "count_value",
    "difficulty_index",
    "double_case",
    "hunt_row_titles",
    "lit_tab",
    "one_click_lit",
    "radio_chosen",
    "settings_title",
    "settings_window",
    "stage_list",
    "stage_rows",
    "up_ribbon",
    "window_edges",
]
