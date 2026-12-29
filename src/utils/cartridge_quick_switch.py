from __future__ import annotations

import numpy as np

from src.utils.calibration import FHD_1080
from src.utils import game_language
from src.utils.image_utils import relative_roi_frame
from src.utils.ocr_utils import keyword_read, normalize_ocr_text

REFERENCE_WIDTH = FHD_1080.width
REFERENCE_HEIGHT = FHD_1080.height

# 快速切换入口位于底部按钮带或餐厅左上角；分别搜索，排除两者之间的场景内容。
# 魂之盘大厅把它放在最左下角 (144, 997)：打过魂之盘后主页的最近卡带就是它（玩家 2026-12-29）。
QUICK_SWITCH_SEARCH_REGIONS = (
    (0.15, 0.85, 0.65, 1.0),
    (0.16, 0.08, 0.24, 0.19),
    (0.03, 0.85, 0.15, 1.0),
)

# Leo 10-11 「你一開始有認到四次為什麼不點」: two agreeing frames are enough
# to press the quick-switch button; waiting for a one-second window let a
# passing chef hide it and the search gave up (clone 一键日常, 格鲁菲餐厅).
QUICK_SWITCH_STABLE_FRAMES = 2

RECENT_CATEGORY_LABEL = "最近"
# Game update 2026-12-03: a 每周奖励 tab between 最近 and 店长, and the
# 活动游戏卡 tab gone (its cards became 角色游戏卡带 ones).
WEEKLY_REWARD_CATEGORY_LABEL = "每周奖励"
SHOPKEEPER_CATEGORY_LABEL = "店长游戏卡"
STORY_CATEGORY_LABEL = "剧情游戏卡"
CHARACTER_CATEGORY_LABEL = "角色游戏卡"
BATTLE_GAMEPLAY_CATEGORY_LABEL = "战斗玩法游戏卡带"
LIFE_GAMEPLAY_CATEGORY_LABEL = "生活玩法游戏卡带"

# The page counts with one of them unread (QUICK_SWITCH_PAGE_MIN_NAMES).
# 每周奖励 (new 12-03, left of 店长) is left out until the 简中 client's
# wording is seen: the six older tabs are still there in both clients.
QUICK_SWITCH_PAGE_LABELS = (
    RECENT_CATEGORY_LABEL,
    SHOPKEEPER_CATEGORY_LABEL,
    STORY_CATEGORY_LABEL,
    CHARACTER_CATEGORY_LABEL,
    BATTLE_GAMEPLAY_CATEGORY_LABEL,
    LIFE_GAMEPLAY_CATEGORY_LABEL,
)
# One name may go unread: the open page read all but 「最近」 14 looks in a row
# and the run went home and started over, 45 s (2K 繁中 2026-12-24).  No other
# page shows more than two of the names (every picture of pages.json).
QUICK_SWITCH_PAGE_MIN_NAMES = len(QUICK_SWITCH_PAGE_LABELS) - 1

# Game update 2026-12-03 moved the whole quick bar up (live 4K 繁中 12-03,
# 11 bar pictures, every tab): the tab names from y 875 to 832, the cards,
# their number badges and the ✦/💀 badges under them 40 px up (number badge
# top 907 -> 867, card bottom line 1015 -> 975).  The 查看场域奖励资讯 switch
# (was 查看战场奖励) left the tab row for the bottom-right corner.
QUICK_BAR_CARD_SHIFT_Y = -40
TAB_LABEL_Y = 832

# Highlight of the lit tab: the white bracket box and white name (1080p).
# Only the middle of each tab is measured, above the 1..0 hotkey labels of
# the cards (y 905+): the old boxes were 200 px wide, reached y 915 and the
# story box overlapped the character tab by 40 px, so the character tab's
# bracket and the hotkey labels counted for 剧情游戏卡 (player 2026-11-30:
# 剧情 read 0.085 while 角色游戏卡 was lit, 30 cards taken as done).  On every
# real quick bar picture (720p..4K) the lit tab's middle reads 0.06..0.14 and
# every other tab's middle 0.000.
# 12-03: the band follows the names up (845-900 around y 875 before) and
# stays above the cards' number badges (top 864).
TAB_HIGHLIGHT_TOP = 802
TAB_HIGHLIGHT_BOTTOM = 857
TAB_HIGHLIGHT_HALF_WIDTH = 70
# Seven tabs 207 px apart; name centres read on the 12-03 bar.
RECENT_TAB_CENTER_X = 117
WEEKLY_REWARD_TAB_CENTER_X = 324
SHOPKEEPER_TAB_CENTER_X = 531
STORY_TAB_CENTER_X = 740
CHARACTER_TAB_CENTER_X = 945
BATTLE_GAMEPLAY_TAB_CENTER_X = 1151
LIFE_GAMEPLAY_TAB_CENTER_X = 1359
# A tab counts as lit only when it is this many times brighter than every
# other tab (two tabs both reading bright = a picture in between, not lit).
TAB_LIT_MARGIN = 2.0


def _tab_highlight_region(center_x: int) -> tuple[float, float, float, float]:
    return (
        (center_x - TAB_HIGHLIGHT_HALF_WIDTH) / REFERENCE_WIDTH,
        TAB_HIGHLIGHT_TOP / REFERENCE_HEIGHT,
        (center_x + TAB_HIGHLIGHT_HALF_WIDTH) / REFERENCE_WIDTH,
        TAB_HIGHLIGHT_BOTTOM / REFERENCE_HEIGHT,
    )


RECENT_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(RECENT_TAB_CENTER_X)
WEEKLY_REWARD_HIGHLIGHT_REGION = _tab_highlight_region(WEEKLY_REWARD_TAB_CENTER_X)
SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(SHOPKEEPER_TAB_CENTER_X)
STORY_TAB_HIGHLIGHT_REGION = _tab_highlight_region(STORY_TAB_CENTER_X)
CHARACTER_TAB_HIGHLIGHT_REGION = _tab_highlight_region(CHARACTER_TAB_CENTER_X)


# 2026-08-14 PC UI calibration. Points and regions are relative to the client,
# not the outer window, and therefore remain valid when the client is scaled.
def tab_point(center_x: int) -> tuple[float, float]:
    """Client ratios of a tab's name (where it is clicked)."""
    return (center_x / REFERENCE_WIDTH, TAB_LABEL_Y / REFERENCE_HEIGHT)


def _tab_ocr_roi(center_x: int) -> tuple[int, int, int, int]:
    return (center_x - 100, TAB_LABEL_Y - 35, 200, 75)


BATTLE_GAMEPLAY_CATEGORY_POINT = tab_point(BATTLE_GAMEPLAY_TAB_CENTER_X)
BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(BATTLE_GAMEPLAY_TAB_CENTER_X)
BATTLE_GAMEPLAY_CATEGORY_OCR_ROI = _tab_ocr_roi(BATTLE_GAMEPLAY_TAB_CENTER_X)

LIFE_GAMEPLAY_CATEGORY_POINT = tab_point(LIFE_GAMEPLAY_TAB_CENTER_X)
LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(LIFE_GAMEPLAY_TAB_CENTER_X)
LIFE_GAMEPLAY_CATEGORY_OCR_ROI = _tab_ocr_roi(LIFE_GAMEPLAY_TAB_CENTER_X)

# The whole row of tab names, read on its own (see complete_tab_names).
TAB_ROW_OCR_ROI = (0, 790, 1460, 85)
# This many tab names in a whole-page read say the bar is up.
TAB_ROW_MIN_NAMES = 3


def relative_row(row: tuple[int, int, int, int]) -> tuple[float, float, float, float]:
    """``row`` (x, y, width, height at 1920x1080) as client ratios
    (left, top, right, bottom)."""
    x, y, width, height = row
    return (
        x / REFERENCE_WIDTH,
        y / REFERENCE_HEIGHT,
        (x + width) / REFERENCE_WIDTH,
        (y + height) / REFERENCE_HEIGHT,
    )


def complete_tab_names(text: str, roi, read_row) -> str:
    """The English client writes 「Combat Content Pack」 and 「Life Sim Content
    Pack」 in small dim letters: a whole-page read drops one of them (2K
    2026-12-22, the page check timed out and went home), and the life tab's
    own small crop reads nothing.  The tab row read on its own has all seven
    names, so a missing name is looked for there: ``read_row(roi)`` reads it.
    ``text`` is returned as it is on the other clients, on a page without the
    bar and when nothing is missing."""
    if not game_language.client_is_english():
        return text
    read = normalize_ocr_text(text)
    wanted = {
        BATTLE_GAMEPLAY_CATEGORY_OCR_ROI: (BATTLE_GAMEPLAY_CATEGORY_LABEL,),
        LIFE_GAMEPLAY_CATEGORY_OCR_ROI: (LIFE_GAMEPLAY_CATEGORY_LABEL,),
    }.get(tuple(roi) if roi is not None else None)
    if wanted is None:
        if roi is not None:
            return text
        found = sum(keyword_read(label, read) for label in QUICK_SWITCH_PAGE_LABELS)
        if not TAB_ROW_MIN_NAMES <= found < len(QUICK_SWITCH_PAGE_LABELS):
            return text
        wanted = QUICK_SWITCH_PAGE_LABELS
    missing = [label for label in wanted if not keyword_read(label, read)]
    if not missing:
        return text
    row = normalize_ocr_text(read_row(TAB_ROW_OCR_ROI))
    return " ".join([text, *(label for label in missing if label in row)]).strip()


def page_names_read(read: str) -> bool:
    """The normalized whole-page text ``read`` is the open selection page."""
    names = sum(keyword_read(normalize_ocr_text(label), read) for label in QUICK_SWITCH_PAGE_LABELS)
    return names >= QUICK_SWITCH_PAGE_MIN_NAMES


GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO = 0.05
# Only fixed slot selections wait here; recognition-derived center clicks do not.
FIXED_CARTRIDGE_SLOT_PRE_CLICK_DELAY_SECONDS = 0.8


def category_highlight_ratio(
    frame: np.ndarray,
    relative_roi: tuple[float, float, float, float],
    minimum_gray: int = 170,
    maximum_channel_spread: int = 35,
) -> float:
    """Measure the neutral-white selected state of one quick-switch category."""

    _left, _top, region = relative_roi_frame(frame, relative_roi)
    if region.size == 0:
        return 0.0
    if region.ndim == 2:
        return float(np.mean(region >= minimum_gray))
    color = region[..., :3].astype(np.int16)
    channel_min = np.min(color, axis=2)
    channel_spread = np.max(color, axis=2) - channel_min
    highlighted = (channel_min >= minimum_gray) & (
        channel_spread <= maximum_channel_spread
    )
    return float(np.mean(highlighted))


def quick_switch_tab_regions() -> tuple[tuple[float, float, float, float], ...]:
    """Every tab's highlight region, left to right."""
    return (
        RECENT_CATEGORY_HIGHLIGHT_REGION,
        WEEKLY_REWARD_HIGHLIGHT_REGION,
        SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION,
        STORY_TAB_HIGHLIGHT_REGION,
        CHARACTER_TAB_HIGHLIGHT_REGION,
        BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
        LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
    )


def lit_tab_ratio(frame: np.ndarray, region, ratio=category_highlight_ratio) -> float:
    """``region``'s highlight when that tab is the lit one, else 0.0.

    One region over a threshold is not enough: the tab must also be clearly
    brighter than every other tab (TAB_LIT_MARGIN), so another lit tab, a
    picture in between two tabs, or anything bright under the bar is never
    taken for this tab.  ``ratio`` measures one region (the Vision method in
    跑图, so tests can feed numbers)."""

    own = float(ratio(frame, region))
    others = [
        float(ratio(frame, other)) for other in quick_switch_tab_regions() if other != region
    ]
    if others and own < TAB_LIT_MARGIN * max(others):
        return 0.0
    return own
