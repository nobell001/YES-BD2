"""What the fishing screens show: words, places and the bite 「!」.

All ROIs and points are 1920x1080 reference pixels (any window size is
scaled).  Every place and word here was read off the live 2K 桌面分身 in both
clients, 2026-12-09 (diag/fishing-1209, 繁中 and 简中 frames).  Words are
listed as the tool reads them: 繁中 text goes through OpenCC t2s (and the
word table) first, so 碼頭 → 码头, 點擊畫面關閉 → 点击画面关闭; where the two
clients use different words both are listed (出航 / 启航, 一鍵販售 / 一键出售).

The way in (12-03 update, live):
  主页 → 每日结算 → the 鱼笼 row's ↗ icon right of its title → 码头
  (or 主页 P → 生活游戏卡带 → FISHING VOYAGE);
  码头 → 开始钓鱼 (bottom right) → 选择钓鱼地区 (the first spot is picked)
  → 出航 / 启航 → ~5 s → the fishing scene, 「使用时间」 top left.

In the scene:
- idle: the coin pill (e.g. 「2,701,657」) top middle and the T/I/B/Q/H
  icons top right; they slide in after the scene opens and after a result
  card, and hide while the line is out;
- cast: hold Space (the hook button, bottom right) ~0.45 s and let go;
- bite: a cream 「!」 over the girl's head (x 952-966, y 321-369), shown
  ~1.2 s every ~6 s until pressed (the fish does not leave);
- the minigame (src/tasks/fishing/bar.py), a 34 s countdown at Lv.35;
- the result card 「<fish> x1 / 18.8cm」 with 「点击画面关闭」 at the bottom,
  2.3-3 s after the last hit; presses before it shows are lost, and so is a
  cast made while it fades out;
- I = the fishing bag: 一鍵販售/一键出售 → 全选 toggle → ✓ → 注意 dialog →
  确认 (its y moves with the number of lines) → back in the bag; locked fish
  are never selected;
- H (anchor) → 返回码头 dialog → 确认 → 码头; 码头's house icon → 主页.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from src.tasks.fishing.bar import crop
from src.utils.ocr_utils import normalize_ocr_text

# 「使用时间」 under the top-left spot name (269,151).
SCENE_WORDS_ROI = (150, 100, 360, 150)
SCENE_WORDS = ("使用时间",)

# Idle: the coin pill along the top.  It sits top middle (908,56) after a
# catch, but right after 出航 it stays top right over the T/I/B/Q/H icons
# (x 1540-1820) until the first catch (live 2K round 2); while the line is
# out the whole row hides.
IDLE_COINS_ROI = (800, 25, 1060, 65)
# After it shows, the HUD is still sliding: a cast that soon is lost (live:
# casts 0.33-0.42 s after the card went were lost ~20 % of the time).
IDLE_SETTLE_SECONDS = 0.8
COINS_PATTERN = re.compile(r"\d{1,3}(?:[,.]\d{3})+|\d{4,}")
# The silver coin icon at the pill's left, with the dark pill around it
# (live 2K 繁中 2026-12-09, 14_idle_before_T2b, x 838-872 y 42-72).  Player
# 12-20 (桌面分身): with under 1,000 silver the pill reads 「0」 or 「850」,
# not a coin-style number, and OCR finds no lone 「0」 at all: the run took the
# idle boat for a line already out, waited 40 s for a bite and went home.
# The icon is the same on both clients, day and night, and with any number:
# real frames 0.96-1.00 (top middle, top right after 出航, 码头/背包/商店);
# with the line out, a result card or the minigame at most 0.64.
COIN_ICON_FILE = Path(__file__).resolve().parents[3] / "assets" / "fishing" / "coin_pill.png"
COIN_ICON_MIN = 0.85

# The cast / reel / hit button, bottom right; its keycap SPACE at (1739,1022).
CAST_POINT = (1740, 894)

# The hook on that button: grey where a cast would be refused, white where it
# would be taken (at the boat's edge, FACING the water: turned away at the same
# place it goes grey).  Its float is one plain patch and the ring round the
# button is always white: 142 against 235 refused, 238 against 238 taken, by
# day and night.  Until 2027-01-02 the white pixels of the whole button were
# counted: foam passing behind it read as 「would be taken」 (YES-BD2 #223).
CAST_LIT_ROI = (1640, 790, 200, 210)
CAST_FLOAT = (120, 66, 12, 10)  # x, y, w, h in CAST_LIT_ROI
CAST_RING = (99.0, 102.5, 104.0)  # middle and radius there; its right part is cut off
CAST_LIT_SHARE = 0.82  # of the ring's white
CAST_RING_MIN = 90.0  # no button there at all

# The cast charge ring: a yellow-orange arc filling clockwise from the
# button's lower left, up and down over and over while Space is held.
# Live 2K 2026-12-09 (天空島, 亞特蘭蒂斯): the game sometimes misses a
# Space's key-up (the last minigame press as the minigame closes, or a
# card closed with Space) and stays charging with no HUD and no card; a
# short tap did not always let it go.  Box over the arc's lower left part,
# which shows at every charge level but the lowest few frames; 0 % on idle,
# line-out, bite and 132 minigame frames, 6-38 % while charging.
# Live 2K 2026-12-30, 深淵岔口 on the turtle: once the line is out the camera
# turns the boat behind the button, and by day its sunlit yellow-green shell
# is as warm as the arc: 14-44 % of the box with the arc gone.  The run took
# every cast for a stuck charge, reeled it in and went home (a player's
# 「抛竿失败就自己回码头」, YES-BD2 #202).  So the arc is looked for in its own
# slot: the slot's bottom warm (>= 95 % at any charge, <= 12 % without) and
# the thin line round the slot not (<= 8 %, windows 1152 to 3840 wide).  The
# box slid all over that turtle's frame: 0 of 136,000 places read as lit.
CHARGE_ROI = (1570, 790, 90, 190)
CHARGE_SLOT = (  # the slot's outline in the box
    (54, 0), (41, 20), (30, 40), (23, 60), (19, 80), (17, 100), (19, 120), (22, 140), (29, 160), (38, 168),
    (50, 168), (58, 160), (58, 140), (53, 120), (52, 100), (54, 80), (60, 60), (70, 40), (86, 20), (89, 0),
)
CHARGE_LOW_FROM = 135  # box rows from here down: lit at the lowest charge too
CHARGE_LOW_MIN = 0.8
CHARGE_RIM_MAX = 0.12

# Where the bite 「!」 shows (over the girl's head).
BITE_ROI = (800, 220, 320, 230)
# The 「!」's cream (H 25-65) told from what is behind it: least S, least V.
# The first is what every scene so far needed.  The 「!」's grey edge is only
# 2-3 px and see-through (V ~182 over a white cloud, 2K 深淵 by day
# 2026-12-24), so over something bright and warm the 「!」 and its backdrop can
# be one blob with no bar in it.  The 「!」 itself is V 250-255 and S 44-80,
# yellower than skin, cloud or sail.  YES-BD2 #179 (deduced, not seen): a
# costume's big lit figure stands right behind the 「!」, and by day at
# 深渊巨口 no bite was read for 40 s.
BITE_CREAMS = ((25, 200), (25, 235), (38, 235), (55, 235))

# The result card's 「点击画面关闭」 (960,998).
RESULT_ROI = (700, 965, 520, 65)
RESULT_WORDS = ("点击画面关闭",)
# A blank spot that also closes it (the card's own text says tap anywhere),
# clear of the bar (y 912-978) and every button.
RESULT_TAP_POINT = (960, 560)

# 「背包已满」: a toast, not a popup (the bag holds 300).
BAG_FULL_WORDS = ("背包已满", "背包已滿", "清理背包")
# Live 2K 12-10 (round4 L1_bagfull_toast): 「背包已滿，請清理背包。」 at y≈235,
# x 840-1080, for ~2 s after each cast press.
# The English 「Casting disabled at the current location. Please retry from the
# edge of the ship.」 runs from x 518 to 1400 (2K 2026-12-23).
BAG_FULL_ROI = (480, 180, 960, 110)
# The same toast row: 「当前位置无法抛竿。请移至船边重新尝试。」, x 750-1160,
# y 238 (a second one above it at 195), ~2 s after each press (YES-BD2 #174).
# 繁中 (live 2K 2026-12-23): 「目前位置無法拋竿，請到船邊再試一次。」.
# On a big boat (a turtle) every sail starts in its middle.
OFF_EDGE_WORDS = ("无法抛竿", "移至船边", "无法拋竿", "请到船边")

# The same row counts down to night or day, 「稍後將進入下一個時間段。3」 (繁中
# live 2K 2026-12-30; 简中 the same words by its own spelling, not seen).
TURN_WORDS = ("进入下一个时间段",)

# The fishing bag (I).
BAG_KEY = 0x49  # I
BAG_POINT = (1480, 58)
BAG_BACK_POINT = (170, 46)
TITLE_ROI = (100, 20, 600, 70)
BAG_TITLE_WORDS = ("钓鱼背包", "钓鱼包")
SELL_ROW_ROI = (1300, 975, 560, 60)
# 60 px high cut the English line in two (「Select I」 「Item」, 2K 2026-12-22).
SELL_ROW_ROI_EN = (1300, 960, 560, 90)
# On a small window OCR drops the thin 「一」: 「键锁定 键出售」 at 1302x732, 5 of
# 5 looks, and the full bag was never sold (YES-BD2 #184).  「出售」 stands on no
# other button of this row (its neighbour is 一键锁定), the press only opens the
# picking, and _selecting() must read 「请选择…出售」 after it.
SELL_ALL_WORDS = ("一键出售", "键出售", "出售")
# Its middle on every client (繁中 and 简中 OCR 1682-1683,1004), pressed when the
# row reads nothing usable; 一键锁定 is 240 px to the left.
SELL_ALL_POINT = (1683, 1004)
SELECT_ROI = (150, 965, 700, 80)
SELECT_WORDS = ("选择欲出售", "选择要出售")
SELECTED_COUNT_ROI = (380, 1003, 220, 36)
SELECT_ALL_POINT = (1600, 1005)
SELECT_CANCEL_POINT = (1685, 1005)
SELECT_OK_POINT = (1765, 1005)
DIALOG_ROI = (600, 340, 720, 380)
SELL_DIALOG_WORDS = ("出售", "贩售")
CONFIRM_WORDS = ("确认",)

# 筛选 in the bag (live 2K 繁中 round4/ui a02/a07): a drop-down 全体 / 一般 /
# 稀有 / 传说 (传说 only after a scroll) under the button.  It stays open until
# 筛选 is pressed again, and a 全选 while it is open does nothing.  The
# bag keeps the pick: after a sale under 一般 it shows an empty list.
FILTER_POINT = (1622, 110)
FILTER_LIST_ROI = (1430, 140, 440, 230)
# 简中 not seen yet: its likely words too (a wrong guess only means no sale).
FILTER_ALL_WORDS = ("全体", "全部")
FILTER_WORDS = {"normal": ("一般", "普通", "般"), "rare": ("稀有",), "legend": ("传说",)}
FILTER_KINDS = ("all", "normal", "rare", "legend")
FILTER_LINE_WORDS = {"all": FILTER_ALL_WORDS, **FILTER_WORDS}
FILTER_ANY_WORDS = tuple(w for ws in FILTER_LINE_WORDS.values() for w in ws)
# The lines (live 2K 繁中 a02/a03): three show at y 186 / 247 / 310, 61-62
# apart; 传说 is the fourth, shown by a drag up on the list (then 一般 186,
# 稀有 247, 传说 310).  繁中 OCR reads 「一般」 as 「般」 (live 3 of 3): that
# is taken too, and a line can be counted from one that reads well.
FILTER_ROW_X = 1648
FILTER_ROW_STEP = 62
FILTER_ROW_SPAN = (165, 335)
FILTER_SCROLL = ((1645, 320), (1645, 170))

# The bag's grid: 10 columns of 112 px cells 130 px apart, rows 120 apart
# from (454,158), 7 rows on screen (the last one cut).  The rarity shells sit
# in each cell's top-right corner: one green = 一般, two blue = 稀有, three
# rainbow = 传说 (Leo's 美人鱼 are 传说 and carry no 「人鱼」 in their names).
# The 全选 of 一键出售 takes every unlocked fish the 筛选 shows, 传说 and
# 稀有 too (a06: 193 of 201, a 482.4 cm 传说 among them), so a sale first
# picks the 筛选 and then checks every cell's shells.
GRID_ORIGIN = (454, 158)
GRID_PITCH = (130, 120)
GRID_SIZE = (10, 7)
SHELL_BOX = (70, 2, 42, 24)
# The game leaves the grid at one of two heights, 10 px apart (live 4K 简中
# 12-11): the shells are on cell rows 0-11 or 8-22.  In the higher one a
# fish picture can start at cell row 20, inside SHELL_BOX: the yellow stripes
# of one 一般 fish gave 20 other-hue pixels, the cell read "unknown" and the
# full bag was never sold.  Shells on the box's top rows = the higher grid,
# then only the rows above any fish picture are counted.
SHELL_HIGH_ROWS = 5  # box rows a low shell never reaches (cell rows 2-6)
SHELL_HIGH_MIN = 10  # lit pixels there = the higher grid
SHELL_HIGH_CUT = 14  # box rows kept for the higher grid (cell rows 2-15)
# Under the blue wash of 全选 every row is lit, so the height can't be told:
# green and blue stay on the whole box (their limits were measured on it)
# and only other hues are cut above the earliest fish picture (cell row 18).
SHELL_PICKED_OTHER_ROWS = 16


def _shell_counts(frame, x0: int, y0: int, picked: bool = False) -> tuple[int, int, int]:
    """Bright green, blue and other-hue pixels in one cell's shell corner
    (in the higher grid, only above where a fish picture can start)."""
    import cv2

    bx, by, bw, bh = SHELL_BOX
    part, _sx, _sy = crop(frame, (x0 + bx, y0 + by, bw, bh))
    if part.size == 0 or part.ndim != 3:
        return 0, 0, 0
    if part.shape[:2] != (bh, bw):
        part = cv2.resize(part, (bw, bh), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    h, s, v = (hsv[..., i].astype(int) for i in range(3))
    lit = (s > 90) & (v > 140)
    shell = lit.copy()
    if picked:
        shell[SHELL_PICKED_OTHER_ROWS:] = False
    elif int(lit[:SHELL_HIGH_ROWS].sum()) >= SHELL_HIGH_MIN:
        lit[SHELL_HIGH_CUT:] = False
        shell = lit
    green = int((lit & (h >= 35) & (h <= 85)).sum())
    blue = int((lit & (h >= 95) & (h <= 130)).sum())
    other = int((shell & ((h < 35) | (h > 130))).sum())
    return green, blue, other


def _cell_kind(green: int, blue: int, other: int, picked: bool) -> str:
    """One cell: "normal", "rare", "legend", "empty" (no cell, or a locked
    one greyed out in 一键出售) or "unknown".  Live 2K: 一般 120/0/0, 稀有
    0/315/0, 传说 10/14/60 (picked by 全选 under the blue wash: 一般
    35-52/90-140/0 (a JPEG of it 10+), 稀有 0/555-577/0, 传说 0/240/0)."""
    if green + blue + other < 15:
        return "empty"
    if not picked:
        if green >= 60 and blue < 20 and other < 20:
            return "normal"
        if blue >= 150 and green < 20 and other < 20:
            return "rare"
        if other >= 25:
            return "legend"
        return "unknown"
    if other >= 20:
        return "legend"
    if green < 10 and blue >= 400:
        return "rare"
    if green < 10 and blue >= 150:
        return "legend"
    if green >= 10:
        return "normal"
    return "unknown"


# Under 全选's wash the grid's height can't be told from the cell itself,
# and the picked limits (稀有 blue >= 400) were measured on the lower grid:
# on the higher one SHELL_BOX misses the shells' top (live 4K long1 12-12:
# 70 稀有 read 传说 57 / 稀有 13, blue 380-429; the same frame 10 px lower
# 70/70).  The height is read on the frame before 全选 (grid_high) and the
# picked cells are read that much higher.
GRID_HIGH_SHIFT = 10  # px the higher grid sits above the lower one


def grid_high(frame) -> bool | None:
    """The bag grid is at its higher place (None: no fish to tell by).  Read
    without 全选's wash: most fish cells with shells on SHELL_BOX's top rows."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    import cv2

    (ox, oy), (px, py), (cols, rows) = GRID_ORIGIN, GRID_PITCH, GRID_SIZE
    bx, by, bw, bh = SHELL_BOX
    high = low = 0
    for j in range(rows):
        for i in range(cols):
            part, _sx, _sy = crop(frame, (ox + px * i + bx, oy + py * j + by, bw, bh))
            if part.size == 0 or part.ndim != 3:
                continue
            if part.shape[:2] != (bh, bw):
                part = cv2.resize(part, (bw, bh), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
            lit = (hsv[..., 1] > 90) & (hsv[..., 2] > 140)
            if int(lit.sum()) < 15:
                continue  # empty or greyed (locked)
            if int(lit[:SHELL_HIGH_ROWS].sum()) >= SHELL_HIGH_MIN:
                high += 1
            else:
                low += 1
    if not high and not low:
        return None
    return high > low


def bag_cells(frame, picked: bool = False, high: bool | None = None) -> list[str]:
    """The kind of every cell on screen, row by row (see _cell_kind).
    ``high``: picked cells on the higher grid (grid_high before 全选)."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return []
    (ox, oy), (px, py), (cols, rows) = GRID_ORIGIN, GRID_PITCH, GRID_SIZE
    if picked and high:
        oy -= GRID_HIGH_SHIFT
    return [
        _cell_kind(*_shell_counts(frame, ox + px * i, oy + py * j, picked), picked)
        for j in range(rows)
        for i in range(cols)
    ]


# The same shells told by how many there are (1 = 一般, 2 = 稀有, 3 = 传说), for
# a picture whose colours are off: a driver filter, a washed-out or a dim one.
# _cell_kind's limits are fixed colours: the bag's real frames at 0.62 of the
# contrast read "unknown", with the colours paled every fish was "empty", and
# after 全选 even gamma 1.5 was refused, on every sale (replayed 2026-12-28).
# A shell is a disc of 16 px, 18 apart, that stands out from the cell's own
# plain grey right above it; how far it stands out is only compared inside the
# cell, never with a fixed colour.
SHELL_SLOT_X = (99, 81, 63)  # middles in a cell, from the right (always filled first)
SHELL_ROWS = (8, 22)
SHELL_PLAIN_ROWS = (4, 6)  # the plain grey above them
SHELL_SLOT_HALF = 8
SHELL_MAX_COVERS = 6  # the left columns of the third one the MAX badge lies over
SHELL_LIFTS = tuple(range(-12, 5, 2))  # where the grid's rows can sit, from GRID_ORIGIN
SHELL_SHAPE_MIN = 0.58  # match with a disc (real shells 0.62+ on a 1302x732 window, 0.86+ at 1080p)
SHELL_STANDS_OUT = 5.0  # Lab distance of a shell's middle (real ones 25-60, less under 全选's wash)
SHELL_FLAT_PART = 0.45  # a slot below this part of the first shell holds nothing


@lru_cache(maxsize=1)
def _shell_disc() -> np.ndarray:
    rows = np.arange(*SHELL_ROWS) - (SHELL_ROWS[0] + SHELL_ROWS[1] - 1) / 2
    cols = np.arange(2 * SHELL_SLOT_HALF) - SHELL_SLOT_HALF + 0.5
    away = np.hypot(rows[:, None], cols[None, :])
    disc = np.clip(8.0 - away, 0.0, 3.0)  # soft edge
    return disc - disc.mean()


def _counted_kind(cell: np.ndarray) -> str:
    """One cell by its number of shells.  ``cell``: Lab, from the plain rows
    down, 112 wide.  "unknown" when anything else is in the way."""
    top = SHELL_PLAIN_ROWS[0]
    x0, x1 = SHELL_SLOT_X[-1] - SHELL_SLOT_HALF, SHELL_SLOT_X[0] + SHELL_SLOT_HALF
    plain = np.median(cell[: SHELL_PLAIN_ROWS[1] - top + 1, x0:x1].reshape(-1, 3), axis=0)
    away = np.linalg.norm(cell[SHELL_ROWS[0] - top : SHELL_ROWS[1] - top] - plain, axis=2)
    disc = _shell_disc()
    found = []
    for x in SHELL_SLOT_X:
        cut = SHELL_MAX_COVERS if x == SHELL_SLOT_X[-1] else 0
        slot = away[:, x - SHELL_SLOT_HALF + cut : x + SHELL_SLOT_HALF]
        want = disc[:, cut:] - disc[:, cut:].mean()
        off = slot - slot.mean()
        shape = float((off * want).sum() / (np.linalg.norm(off) * np.linalg.norm(want) + 1e-6))
        found.append((shape, float(slot[3:-3, max(0, 4 - cut) : -4].mean()), float(slot.mean())))
    first = found[0][1]
    if first < SHELL_STANDS_OUT:
        return "empty"  # every fish has the first shell
    count = 0
    for shape, middle, _whole in found:
        if shape < SHELL_SHAPE_MIN or middle < first * SHELL_FLAT_PART:
            break
        count += 1
    if count == 0 or any(whole >= first * SHELL_FLAT_PART for _s, _m, whole in found[count:]):
        return "unknown"
    return FILTER_KINDS[count]


def bag_cells_counted(frame) -> list[str]:
    """bag_cells by the number of shells, whatever the picture's colours; the
    same before and after 全选.  Each row of the grid is read at the height
    where most of its cells hold shells (two heights 10 px apart, and up to 4
    px of rounding on a small window)."""
    if frame is None or getattr(frame, "size", 0) == 0 or getattr(frame, "ndim", 0) != 3:
        return []
    import cv2

    (ox, oy), (px, py), (cols, rows) = GRID_ORIGIN, GRID_PITCH, GRID_SIZE
    above, below = -SHELL_LIFTS[0], SHELL_LIFTS[-1]
    width, height = px * (cols - 1) + 112, above + py * (rows - 1) + SHELL_ROWS[1] + below
    part, _sx, _sy = crop(frame, (ox, oy - above, width, height))
    if part.size == 0:
        return []
    part = np.ascontiguousarray(part[..., :3])
    if part.shape[:2] != (height, width):
        shrink = part.shape[0] > height
        part = cv2.resize(part, (width, height), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
    lab = cv2.cvtColor(part.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    out: list[str] = []
    for j in range(rows):
        reads = []
        for lift in SHELL_LIFTS:
            top = above + lift + py * j
            line = lab[top + SHELL_PLAIN_ROWS[0] : top + SHELL_ROWS[1]]
            reads.append([_counted_kind(line[:, px * i : px * i + 112]) for i in range(cols)])
        out += max(reads, key=_fish_told)
    return out


def _fish_told(cells: list[str]) -> int:
    return sum(cell not in ("empty", "unknown") for cell in cells)


def others_picked(cells: list[str], kind: str) -> list[str]:
    """After 全选: the picked fish that are not ``kind`` (a JPEG-soft 一般
    under the wash can read "unknown"; that is let through, the 筛选 was
    already checked fish by fish before 全选)."""
    return [c for c in cells if c in ("normal", "rare", "legend") and c != kind]


def only_kind(cells: list[str], kind: str) -> bool:
    """Every fish on screen is ``kind`` and there is at least one."""
    fish = [c for c in cells if c != "empty"]
    return bool(fish) and all(c == kind for c in fish)


# Cells the count could not tell (a fin or a badge in the way), as a part of the
# told ones, that still let a sale go on.
COUNTED_UNKNOWN_PART = 0.1


def counted_only(frame, kind: str, colours: list[str]) -> bool:
    """The number of shells shows ``kind`` and no other: at least one fish,
    none of another kind, next to none it could not tell.  ``colours``: what
    bag_cells read in this frame; another kind it saw in a cell the count
    could not tell still refuses, unless it calls the counted ``kind`` that
    too (its colours are off)."""
    counted = bag_cells_counted(frame)
    told = _fish_told(counted)
    unknown = counted.count("unknown")
    if not told or told != counted.count(kind) or unknown > told * COUNTED_UNKNOWN_PART:
        return False
    pairs = list(zip(counted, colours))
    wrong = {colour for count, colour in pairs if count == kind}
    return not any(count == "unknown" and colour not in wrong | {kind, "unknown", "empty"} for count, colour in pairs)


# 面鱼饵 (live 2K round4/ui b02-b07): key 1 / the button at (1519,950)
# under F5.  With no bait effect on it asks 「注意 / 是否使用1个面鱼饵？…
# 效果将持续15分钟。」 取消 (849,726) 确认 (1069,726); while the effect is on
# the press does nothing (the button shows the seconds left).  The effect
# lasts 15 minutes, survives a spot change and ends back at the 码头.
BAIT_KEY = 0x31  # 1
BAIT_POINT = (1519, 950)
BAIT_DIALOG_ROI = (640, 290, 640, 480)
BAIT_DIALOG_WORDS = ("是否使用", "鱼饵")
BAIT_USE_WORDS = ("是否使用",)
BAIT_SECONDS = 15 * 60
CANCEL_WORDS = ("取消",)

# 面鱼饵 left: the pill right of the coins on the scene's top bar (live 2K
# 繁中 idle 「匯109」 at (1045,56), the coins 「● 2,701,657」 at (908,56);
# OCR over both glued them into 「3,062,189107」, so this ROI starts past
# the coins).  While the bait works the button bottom right shows seconds,
# so it is not read there.
BAIT_COUNT_ROI = (1005, 34, 105, 44)
# English writes the bare number on the same pill: from x 1005 the icon's edge
# eats the first digit (「114」 read 「14」 on two of four frames, 2K 2026-12-22).
BAIT_COUNT_ROI_EN = (1030, 34, 110, 44)
BAIT_COUNT_PATTERN = re.compile(r"\d+")
THOUSANDS_PATTERN = re.compile(r"\d{1,3}(?:[,，.]\d{3})+")

# Buying 面鱼饵 (Leo 12-11 「可以設定成自動買魚餌 最大量 最少量」; live 2K 繁中
# round 9f shop/): scene T (or the shop icon (1374,58)) → 商店 opens on
# 贩售 → 购买 tab (236,236) → the first cell 面鱼饵 (420,300), 300 silver
# each → the buy box: − (534,668) ＋ (954,668), MIN (573,722) -10 (686,722)
# +10 (800,722) MAX (914,722); 「N个 ◎ total」 at (690,632)/(790,632);
# 购买 (1254,734); ✕ (1420,325).  MIN goes to 0, +10 from 1 goes to 10,
# MAX is 100 (one purchase at most).  Back to the scene: top left (171,50).
# The 「10/10」 top right of the shop is not the bait count.
SHOP_KEY = 0x54  # T
SHOP_POINT = (1374, 58)
SHOP_TITLE = ("商店",)
SHOP_TAB_POINT = (236, 236)
SHOP_LIST_ROI = (370, 245, 1320, 445)
BAIT_NAME_WORDS = ("面鱼饵", "饵团")  # 简中 shop (live 4K round 10) calls it 饵团
BAIT_CELL_POINT = (420, 300)
BUY_BOX_ROI = (470, 295, 980, 490)
BUY_LINE_ROI = (600, 610, 300, 46)
BUY_WORDS = ("购买",)
# The shop's grid lies under the buy box and shows through BUY_BOX_ROI: an
# owned rod's cell there reads its name and 「购买成功」 with no box open
# (4K 简中 12-11: 高性能款 (480,472), 典藏款 (812,472)).  Only the 购买 button's
# own corner proves the box.
BUY_BUTTON_MIN_X, BUY_BUTTON_MIN_Y = 1080, 660
OWNED_CELL_WORDS = ("成功", "完成")
BUY_MINUS_POINT = (534, 668)
BUY_PLUS_POINT = (954, 668)
BUY_MIN_POINT = (573, 722)
BUY_PLUS10_POINT = (800, 722)
BUY_POINT = (1254, 734)
BUY_CLOSE_POINT = (1420, 325)
SHOP_BACK_POINT = (171, 50)
BAIT_PRICE = 300
BUY_MAX_ONCE = 100
BUY_LINE_PATTERN = re.compile(r"(\d+)\s*[个個]\D*?([\d][\d,，.]*)?$")


def idle_silver(boxes) -> int | None:
    """The coins of the idle top bar, never glued to the bait's number beside
    them (「1,056」 + 「1」, 「2,701,657109」); None when not read."""
    boxes = sorted(boxes, key=lambda box: float(box.x))
    for box in boxes:
        found = THOUSANDS_PATTERN.search(str(box.name).replace(" ", ""))
        if found:
            return int(re.sub(r"\D", "", found.group(0)))
    for box in boxes:
        # Under 1,000: a plain number, left of where the bait's one starts.
        digits = re.sub(r"[^\d]", "", str(box.name))
        if digits and float(box.x) + float(box.width) / 2 < BAIT_COUNT_ROI[0]:
            return int(digits)
    return None


def buy_button_shown(boxes) -> bool:
    """The buy box's 购买 (or 「可购买N个」 over it) at its bottom right."""
    for box in boxes:
        text = normalize_ocr_text(getattr(box, "name", ""))
        if not any(normalize_ocr_text(word) in text for word in BUY_WORDS):
            continue
        if any(word in text for word in OWNED_CELL_WORDS):
            continue
        middle_x = float(box.x) + float(box.width) / 2
        middle_y = float(box.y) + float(box.height) / 2
        if middle_x >= BUY_BUTTON_MIN_X and middle_y >= BUY_BUTTON_MIN_Y:
            return True
    return False


INNER_BOX_SLACK = 3  # reference px


def outer_boxes(boxes) -> list:
    """``boxes`` without the ones that repeat a part of another: OCR read the
    bait's 「123」 as 「123」 and once more its 「1」 inside it, 1231 baits (4K
    clone 2026-12-26, every look)."""

    def repeats(box, other) -> bool:
        name, whole = str(getattr(box, "name", "") or ""), str(getattr(other, "name", "") or "")
        if not name or len(name) >= len(whole) or name not in whole:
            return False
        middle = float(box.y) + float(box.height) / 2
        return (
            float(other.x) - INNER_BOX_SLACK <= float(box.x)
            and float(box.x) + float(box.width) <= float(other.x) + float(other.width) + INNER_BOX_SLACK
            and float(other.y) <= middle <= float(other.y) + float(other.height)
        )

    return [box for box in boxes if not any(repeats(box, other) for other in boxes if other is not box)]


def bait_count(text: str) -> int | None:
    """面鱼饵 left from the pill's words (「匯109」 → 109); None unless one
    plain number (a coin-style 「2,701,657」 is the coins, not this)."""
    text = (text or "").replace(" ", "")
    if not text or re.search(r"\d[,.]\d{3}", text):
        return None
    numbers = BAIT_COUNT_PATTERN.findall(text)
    if len(numbers) != 1 or len(numbers[0]) > 4:
        return None
    return int(numbers[0])


def buy_line(text: str) -> tuple[int, int | None] | None:
    """The buy box's 「10个 ◎ 3,000」 → (10, 3000); (n, None) when the
    total did not read; None when the count did not."""
    found = BUY_LINE_PATTERN.search((text or "").replace(" ", ""))
    if not found:
        return None
    total = found.group(2)
    digits = re.sub(r"\D", "", total) if total else ""
    return int(found.group(1)), (int(digits) if digits else None)


def buy_line_en(text: str, unit: int) -> tuple[int, int] | None:
    """The English box writes 「10 ◎ 3,000」, no 个.  The coin reads as a digit
    behind the count (「100 3,000」), as the count (「2 2,100」 for 7) or takes
    it along (「1,200」), while the total read right at every amount (2K
    2026-12-22): the count is the total over ``unit``.  A line glued to one
    number (「206,000」, 「1300」) is the one count whose own total ends it."""
    parts = re.findall(r"\d[\d,，.]*", text or "")
    if not parts:
        return None
    total = int(re.sub(r"\D", "", parts[-1]))
    whole = len(parts) > 1 or re.fullmatch(r"\d{1,3}([,，.]\d{3})+", parts[-1])
    if whole and total % unit == 0 and total <= BUY_MAX_ONCE * unit:
        return total // unit, total
    digits = re.sub(r"\D", "", text)
    found = [n for n in range(BUY_MAX_ONCE + 1) if re.fullmatch(rf"{n}\d?{n * unit}", digits)]
    return (found[0], found[0] * unit) if len(found) == 1 else None


# F5 = the game's own 自动钓鱼 (round4/ui e01-e06): 「自动钓鱼中」 bottom
# left and 「结束自动钓鱼 ESC」 bottom right; Esc ends it and shows
# 「自动钓鱼结果」 with an X.
GAME_AUTO_ROI = (1620, 965, 280, 70)
GAME_AUTO_WORDS = ("结束自动钓鱼",)
GAME_AUTO_RESULT_ROI = (700, 290, 520, 60)
GAME_AUTO_RESULT_WORDS = ("自动钓鱼结果",)
GAME_AUTO_RESULT_CLOSE = (1420, 314)

# Leaving: anchor H → 返回码头 → 确认; then the 码头 house icon → 主页.
# The H key first: with the coin pill still top right, a click on the
# anchor's place opens the bait panel (live 2K round 2).
ANCHOR_KEY = 0x48  # H
ANCHOR_POINT = (1797, 58)
RETURN_DOCK_WORDS = ("返回码头",)
DOCK_TITLE = ("码头",)
# The 码头's two buttons, bottom right on the white panel.  YES-BD2 #188
# (1302x732): the white title lies on snow and sails there and is not read at
# all, 8 trips in one day ended as 「没到码头」 on the 码头 itself.  Both are
# needed: 开始钓鱼 alone could be a line on another page.
DOCK_BUTTONS_ROI = (1400, 985, 500, 65)
DOCK_BUTTONS = ("多人游戏", "开始钓鱼")
DOCK_HOME_POINT = (1808, 50)

# Coming in.
START_FISHING_ROI = (1600, 985, 300, 65)
START_FISHING_WORDS = ("开始钓鱼",)
START_FISHING_POINT = (1757, 1018)
MAP_TITLE = ("选择钓鱼地区",)

# The six fishing spots: the name on 简中 first (the setting shows it), then
# 繁中's own name as tool text (濃霧湖 → 浓雾湖: the clients name four of them
# differently), and the pin with the map dragged to its bottom-right end
# (live 4K 2026-12-09, round3/mapdata/clamp.json: the same every drag, the
# picked spot's pin jitters ±5 px).  Recommended levels 1/7/12/19/22/31.
SPOTS = (
    ("烟波湖", ("烟波湖", "浓雾湖"), (1177, 823)),
    ("浅岸", ("浅岸", "浅海沿岸"), (1132, 598)),
    ("寒霜海峡", ("寒霜海峡", "冰霜海峡"), (952, 313)),
    ("深渊巨口", ("深渊巨口", "深渊岔口"), (412, 508)),
    ("亚特兰蒂斯", ("亚特兰蒂斯",), (607, 814)),
    ("天空岛", ("天空岛",), (202, 717)),
)
# From the 码头 the map opens at its top-left end (天空岛 off screen); from
# the scene it opens round the current spot.  A drag towards the bottom right
# (started left of the side panel, x < 1350: a drag on the panel does not
# move the map) twice reaches the end.  Once the pins sat 14-24 px higher just
# after the map opened (the opening still moving): wait first.
MAP_OPEN_SETTLE_SECONDS = 1.0
MAP_DRAG = ((300, 300), (1250, 800))
MAP_DRAGS = 2
# The side panel names the picked spot within 0.3 s of the click.
MAP_PANEL_ROI = (1380, 150, 520, 80)
# The panel's picture and the first tiles of 「出现鱼种」 under it.
MAP_PANEL_PICTURE = (1390, 112, 470, 330)
# Top left of the scene: the spot's name (244-300,105) and 更改/變更 (385,104).
# Wide enough for 5 characters (亞特蘭蒂斯 ends x≈380 on 2K 繁中; the old
# x150-360 cut it to 「亚特兰蒂」, so a run already there opened the map,
# picked the same spot and 移动 did nothing, live 2K round 5).  The 更改
# button after the name is harmless here.
SCENE_SPOT_ROI = (150, 80, 300, 50)
# 选择钓鱼地区's back arrow (top left): opened from the scene it goes back
# to the boat, the sail kept (2K 12-15: 「-」 read for the spot name, the
# map opened on the spot the boat was on, its 移动 is grey there).
MAP_BACK_POINT = (170, 50)
# English names are longer (「Shallow Coastal Waters」) and 「Change」 follows the
# name: 「Misty Lake」 222-402, 「Change」 389-483 (2K 2026-12-22).
SCENE_SPOT_ROI_EN = (150, 80, 620, 50)
CHANGE_SPOT_POINT_EN = (436, 104)
CHANGE_SPOT_ROI = (330, 80, 120, 50)
CHANGE_SPOT_WORDS = ("更改", "变更")
CHANGE_SPOT_POINT = (385, 104)


def spot_of(text: str) -> int | None:
    """Which of SPOTS ``text`` (tool text) names, by index."""
    text = re.sub(r"\s+", "", str(text or ""))
    for index, (_name, words, _pin) in enumerate(SPOTS):
        if any(word in text for word in words):
            return index
    # A name cut short or one character misread: its first three tell the
    # six apart (浓雾湖/烟波湖, 浅海沿/浅岸, 冰霜海/寒霜海, 深渊岔/深渊巨, 亚特兰, 天空岛).
    for index, (_name, words, _pin) in enumerate(SPOTS):
        if any(len(word) >= 3 and word[:3] in text for word in words):
            return index
    return None
# The sail's time left right of 「使用时间」 (6 h a sail): 「剩下5小時48分鐘」
# (繁中), 「还剩5小时59分钟」 (简中); OCR has dropped 剩/小 before
# (「下5小時59分」, 「还剩5时58分钟」).
TIME_LEFT_ROI = (360, 128, 260, 44)
_TIME_HM = re.compile(r"(\d{1,2})\s*小?[时時]\s*(\d{1,2})\s*分")
_TIME_M = re.compile(r"(?:剩|下)\s*(\d{1,2})\s*分")


def minutes_left(text: str) -> int | None:
    """Minutes of the sail left in ``text``, or None when not read."""
    text = str(text or "")
    found = _TIME_HM.search(text)
    if found:
        return int(found.group(1)) * 60 + int(found.group(2))
    found = _TIME_M.search(text)
    return int(found.group(1)) if found else None


SAIL_ROI = (1500, 985, 320, 65)
# 启航 to another spot (and from the 码头), 移动 on the current one (4K 简中).
SAIL_WORDS = ("出航", "启航", "移动")
SAIL_POINT = (1653, 1018)
# In its place on a spot not unlocked: 「购买进入许可证 20000」 (简中, a player's
# frame).  Never pressed.
PERMIT_WORDS = ("购买", "许可证")
# Its price (1,000 to 20,000) tells it in any language and when the words are
# misread: 启航 / 移动 never has a number.
_PRICE = re.compile(r"\d{4}")


def permit_button(texts) -> bool:
    """``texts``: what is read in SAIL_ROI.  True when a press there would buy
    the spot instead of sailing to it."""
    for text in texts:
        text = str(text or "")
        digits = re.sub(r"[\s,.，。]", "", text).replace("O", "0").replace("o", "0")
        if any(word in text for word in PERMIT_WORDS) or _PRICE.search(digits):
            return True
    return False


# Sailing to another spot from inside the scene asks first (live 2K round 2):
# 「移動到釣魚地點 / <spot> / 確定要前往已選擇的釣魚地點嗎？…」 確認 (960,646).
# 繁中 「移動到釣魚地點」 (live 2K); 简中 「前往钓鱼地区 / <spot> / 是否前往所选
# 钓鱼地区？移动时，当前使用的钓鱼消耗品将全部失效。」 one 确认 (958,645)
# (live 4K 2026-12-09; the old 简中 words were a guess and never matched).
MOVE_SPOT_WORDS = ("移动到钓鱼地点", "前往已选择的钓鱼地点", "钓鱼地点", "前往钓鱼地区", "所选钓鱼地区")
# 每日结算's 鱼笼 row: the ↗ icon sits right after the title text.
TRAP_LINK_GAP = 16  # live 繁中: title ends ~498, icon centre ~515


def coins_shown(text: str) -> bool:
    return bool(text) and bool(COINS_PATTERN.search(text.replace(" ", "")))


@lru_cache(maxsize=1)
def _coin_icon():
    import cv2

    try:
        # np.fromfile: an install path with Chinese in it (cv2.imread fails there).
        icon = cv2.imdecode(np.fromfile(str(COIN_ICON_FILE), np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None
    return icon


def coin_icon_shown(frame) -> bool:
    """The coin pill's silver coin icon along the top (the pill at any
    number, even 0).  False when it cannot be looked at (the OCR read of the
    number is the other way to see the pill)."""
    if frame is None or getattr(frame, "size", 0) == 0 or getattr(frame, "ndim", 0) != 3:
        return False
    icon = _coin_icon()
    if icon is None:
        return False
    part, sx, sy = crop(frame, IDLE_COINS_ROI)
    if part.size == 0:
        return False
    import cv2

    part = np.ascontiguousarray(part[..., :3])
    if abs(sx - 1.0) > 0.01 or abs(sy - 1.0) > 0.01:
        size = (max(1, int(round(part.shape[1] / sx))), max(1, int(round(part.shape[0] / sy))))
        part = cv2.resize(part, size, interpolation=cv2.INTER_AREA if sx > 1 else cv2.INTER_LINEAR)
    if part.shape[0] < icon.shape[0] or part.shape[1] < icon.shape[1]:
        return False
    from src.utils.image_utils import template_match_response

    return float(template_match_response(part, icon).max()) >= COIN_ICON_MIN


def nothing_selected(text: str) -> bool:
    """The picked count under 「请选择…」 reads 0 (「00」): nothing to sell.
    (「12 ▸ 975」 often reads as one 「12975」, so only a zero is trusted.)"""
    digits = re.sub(r"\D", "", text or "")
    return bool(digits) and set(digits) == {"0"}


def some_selected(text: str) -> bool:
    """That count reads more than 0 (「0 ▸ 0」 with nothing picked)."""
    return bool(re.search(r"[1-9]", text or ""))


# The 全选 toggle: grey when off, light blue when on (live 2K, both clients).
SELECT_ALL_TOGGLE_ROI = (1585, 995, 40, 20)


def select_all_on(frame) -> bool:
    if frame is None or getattr(frame, "size", 0) == 0:
        return False
    part, sx, sy = crop(frame, SELECT_ALL_TOGGLE_ROI)
    if part.size == 0 or part.ndim != 3:
        return False
    import cv2

    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    blue = (hsv[..., 0] > 95) & (hsv[..., 0] < 115) & (hsv[..., 1] > 60) & (hsv[..., 2] > 150)
    return blue.mean() >= 0.25


# The minigame's countdown ring left of the bar (green ring and number): on
# for the whole minigame, also while a fish skill hides the cursor (shell,
# ice, mouth), off before and after (live 2K: 0.06-0.28 of the box inside,
# 0 outside, also on the cast-effect frames that fake a bar).
TIMER_ROI = (600, 860, 150, 120)
TIMER_MIN_PART = 0.03


def _part(frame, roi):
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    part, _sx, _sy = crop(frame, roi)
    if part.size == 0 or part.ndim != 3:
        return None
    import cv2

    return cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)


def timer_shown(frame) -> bool:
    hsv = _part(frame, TIMER_ROI)
    if hsv is None:
        return False
    h = hsv[..., 0].astype(np.int16) * 2
    green = (h >= 130) & (h <= 175) & (hsv[..., 1] > 100) & (hsv[..., 2] > 140)
    return float(green.mean()) >= TIMER_MIN_PART


# 冰凍 (巴哈: 「需快速點擊3次才可解除」): a light-blue ice crystal with a red
# 「3」 holds the cursor where it was (live 4K 寒霜海峡 經典竿: at the left end
# once, a third of the way along once).  Not pressed, it stayed 11-14 s
# (FAIL after FAIL) and the fish got away, twice.  The crystal sticks out
# above and below the bar, where it is dark otherwise: in a 44 px wide
# window there, light-blue parts above 0.64-0.69 / below 0.50-0.54 on the
# ice frames; at most 0.45 / 0.34 on 193 other fishing frames.
ICE_SPAN = (762, 1240)  # reference x the window slides over
ICE_WIDTH = 44
ICE_ABOVE_Y = (910, 924)
ICE_BELOW_Y = (974, 986)
ICE_ABOVE_MIN = 0.3
ICE_BELOW_MIN = 0.45


def ice_at(frame) -> float | None:
    """Reference x of the middle of an ice crystal on the bar, or None."""
    x0, x1 = ICE_SPAN

    def light(y0, y1):
        hsv = _part(frame, (x0, y0, x1 - x0, y1 - y0))
        if hsv is None:
            return None
        h = hsv[..., 0].astype(np.int16) * 2
        on = ((h >= 180) & (h <= 230) & (hsv[..., 2] >= 170)).mean(axis=0)
        # Back to reference columns.
        return np.interp(np.arange(x1 - x0), np.linspace(0, x1 - x0 - 1, on.size), on)

    above, below = light(*ICE_ABOVE_Y), light(*ICE_BELOW_Y)
    if above is None or below is None:
        return None
    kernel = np.ones(ICE_WIDTH) / ICE_WIDTH
    up = np.convolve(above, kernel, mode="valid")
    down = np.convolve(below, kernel, mode="valid")
    hits = np.nonzero((up >= ICE_ABOVE_MIN) & (down >= ICE_BELOW_MIN))[0]
    if hits.size == 0:
        return None
    best = hits[np.argmax(up[hits] + down[hits])]
    return float(x0 + best + ICE_WIDTH / 2)


def ice_shown(frame) -> bool:
    return ice_at(frame) is not None


@lru_cache(maxsize=1)
def _cast_ring():
    """Where the white ring round the cast button runs in CAST_LIT_ROI:
    (rows, columns), one line an angle, a few radii each."""
    x, y, radius = CAST_RING
    turn = np.linspace(0.0, 2.0 * np.pi, 180, endpoint=False)[:, None]
    out = radius + np.arange(-2, 3)[None, :]
    columns = np.rint(x + out * np.cos(turn)).astype(int)
    rows = np.rint(y + out * np.sin(turn)).astype(int)
    _x, _y, width, height = CAST_LIT_ROI
    inside = ((columns >= 0) & (columns < width) & (rows >= 0) & (rows < height)).all(axis=1)
    return rows[inside], columns[inside]


def cast_lit(frame) -> bool:
    """The hook on the cast button is white: a cast here would be taken."""
    if frame is None or getattr(frame, "size", 0) == 0 or getattr(frame, "ndim", 0) != 3:
        return False
    part, _sx, _sy = crop(frame, CAST_LIT_ROI)
    if not part.size:
        return False
    import cv2

    _x, _y, width, height = CAST_LIT_ROI
    light = part[..., :3].max(axis=2)
    if light.shape != (height, width):
        light = cv2.resize(light, (width, height), interpolation=cv2.INTER_AREA)
    x, y, w, h = CAST_FLOAT
    rows, columns = _cast_ring()
    ring = float(np.median(light[rows, columns].max(axis=1)))
    # A dark screen has neither; 0.60 of the ring refused, 1.00 taken.
    return ring >= CAST_RING_MIN and float(np.median(light[y : y + h, x : x + w])) >= CAST_LIT_SHARE * ring


def black(frame) -> bool:
    """The whole screen is black (between night and day)."""
    if frame is None or getattr(frame, "size", 0) == 0 or getattr(frame, "ndim", 0) != 3:
        return False
    return float(frame[::16, ::16, :3].max(axis=2).mean()) < 4.0


@lru_cache(maxsize=1)
def _charge_masks():
    """(the slot's bottom, the thin line round it) in CHARGE_ROI."""
    import cv2

    slot = np.zeros((CHARGE_ROI[3], CHARGE_ROI[2]), np.uint8)
    cv2.fillPoly(slot, [np.array(CHARGE_SLOT, np.int32)], 1)

    def grown(px):
        return cv2.dilate(slot, np.ones((2 * px + 1, 2 * px + 1), np.uint8)) > 0

    low = cv2.erode(slot, np.ones((7, 7), np.uint8)) > 0
    rim = grown(4) & ~grown(1)
    low[:CHARGE_LOW_FROM] = False
    rim[:CHARGE_LOW_FROM - 35] = False
    return low, rim


def charge_ring(frame) -> bool:
    """The cast charge ring's arc is lit (Space held, or the game thinks so)."""
    hsv = _part(frame, CHARGE_ROI)
    if hsv is None:
        return False
    import cv2

    if hsv.shape[:2] != (CHARGE_ROI[3], CHARGE_ROI[2]):
        hsv = cv2.resize(hsv, (CHARGE_ROI[2], CHARGE_ROI[3]), interpolation=cv2.INTER_NEAREST)
    h = hsv[..., 0].astype(np.int16) * 2
    warm = (h >= 16) & (h <= 70) & (hsv[..., 1] >= 140) & (hsv[..., 2] >= 170)
    low, rim = _charge_masks()
    return float(warm[low].mean()) >= CHARGE_LOW_MIN and float(warm[rim].mean()) <= CHARGE_RIM_MAX


def bite_marks(frame, roi=BITE_ROI) -> list[tuple[int, int, int, int]]:
    """Every 「!」 in the box, as (x, y, w, h) in reference px: a tall thin
    bright cream bar WITH its dot under it.

    Live 2K 2026-12-09: x 952-966, y 321-369 (12-14 wide, 37-47 tall), seen
    within ~0.1 s of showing.  Real crops (bite_cn/tw_yes): bar 14x68, a
    gap of 14, dot 8x11 centred under it.  The dot is the part no bird,
    hair or lit scenery has (YES-BD2 #167: at 浅岸 something tall and cream
    sat in the box the whole wait, every cast pressed at 1.6 s).
    """
    if frame is None or getattr(frame, "size", 0) == 0:
        return []
    part, sx, sy = crop(frame, roi)
    if part.size == 0 or part.ndim != 3:
        return []
    import cv2

    hsv = cv2.cvtColor(np.ascontiguousarray(part[..., :3]), cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int16) * 2
    s = hsv[..., 1]
    v = hsv[..., 2]
    warm = (h >= 25) & (h <= 65) & (s <= 170)
    marks: list[tuple[int, int, int, int]] = []
    for least_s, least_v in BITE_CREAMS:
        mask = (warm & (s >= least_s) & (v >= least_v)).astype(np.uint8)
        for mark in _marks_in(mask, sx, sy, roi):
            if not any(same_mark(mark, seen) for seen in marks):
                marks.append(mark)
    return marks


def _marks_in(mask, sx, sy, roi) -> list[tuple[int, int, int, int]]:
    """The bars with their dot in one mask of the box."""
    import cv2

    count, _labels, stats, _centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = [
        (x / sx, y / sy, w / sx, hgt / sy, area / (w * hgt)) for x, y, w, hgt, area in stats[1:count] if w and hgt
    ]
    marks = []
    for x, y, w, hgt, fill in blobs:
        if not (6 <= w <= 40 and 30 <= hgt <= 110 and hgt >= 2.2 * w and fill >= 0.45):
            continue
        middle, bottom = x + w / 2, y + hgt
        if any(_is_dot_under(dot, middle, bottom, w, hgt) for dot in blobs):
            marks.append((round(roi[0] + x), round(roi[1] + y), round(w), round(hgt)))
    return marks


def _is_dot_under(dot, middle, bottom, bar_w, bar_h) -> bool:
    x, y, w, hgt, fill = dot
    return (
        2 <= w <= max(14.0, 1.3 * bar_w)
        and 2 <= hgt <= max(16.0, 0.4 * bar_h)
        and fill >= 0.35
        and bottom - 1 <= y <= bottom + 0.5 * bar_h
        and abs(x + w / 2 - middle) <= 0.6 * bar_w + 2
    )


def same_mark(a, b) -> bool:
    """Two 「!」 boxes at about the same place (the scenery one again)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return abs((ax + aw / 2) - (bx + bw / 2)) <= max(aw, bw, 12) and abs((ay + ah / 2) - (by + bh / 2)) <= max(ah, bh) / 2


# The 「!」 always hangs over the girl, who stands in the middle on every boat
# (its middle at x 957-961 on four boats).
BITE_MIDDLE = (944, 976)
# What came in since an earlier look: this much in one colour channel.
BITE_NEW_STEP = 28


def bite_box(frame, roi=BITE_ROI):
    """A copy of the box at reference size, for new_bar."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    part, _sx, _sy = crop(frame, roi)
    if part.size == 0 or part.ndim != 3:
        return None
    import cv2

    return cv2.resize(np.ascontiguousarray(part[..., :3]), (roi[2], roi[3]), interpolation=cv2.INTER_AREA)


def new_warm(box, earlier):
    """The pixels of a bite_box that turned bright cream since ``earlier``,
    in the strip the 「!」 hangs in."""
    import cv2

    left = BITE_MIDDLE[0] - BITE_ROI[0] - 20
    strip = slice(left, left + BITE_MIDDLE[1] - BITE_MIDDLE[0] + 40)
    now, was = box[:, strip], earlier[:, strip]
    hsv = cv2.cvtColor(np.ascontiguousarray(now), cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int16) * 2
    changed = np.abs(now.astype(np.int16) - was.astype(np.int16)).max(axis=2) >= BITE_NEW_STEP
    return changed & (h >= 25) & (h <= 65) & (hsv[..., 1] >= 25) & (hsv[..., 1] <= 170) & (hsv[..., 2] >= 235)


def new_bar(box, earlier) -> bool:
    """A 「!」's bar came in over the girl since ``earlier``, whatever is
    behind it and whether or not its dot can be told.  Looser than
    bite_mark: only for a wait already longer than any bite."""
    if box is None or earlier is None or box.shape != earlier.shape:
        return False
    import cv2

    mask = new_warm(box, earlier).astype(np.uint8)
    count, _labels, stats, _centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
    left = BITE_MIDDLE[0] - 20
    return any(
        8 <= w <= 30 and 36 <= hgt <= 90 and hgt >= 2.2 * w and area >= 0.55 * w * hgt
        and BITE_MIDDLE[0] <= left + x + w / 2 <= BITE_MIDDLE[1]
        for x, _y, w, hgt, area in stats[1:count]
    )


def bite_mark(frame, roi=BITE_ROI, scenery=()) -> bool:
    """A 「!」 that is not one of the scenery ones (seen before a fish could bite)."""
    return any(not any(same_mark(mark, old) for old in scenery) for mark in bite_marks(frame, roi))
