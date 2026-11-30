from __future__ import annotations

import numpy as np

from src.utils.calibration import FHD_1080
from src.utils.image_utils import relative_roi_frame

REFERENCE_WIDTH = FHD_1080.width
REFERENCE_HEIGHT = FHD_1080.height

# 快速切换入口位于底部按钮带或餐厅左上角；分别搜索，排除两者之间的场景内容。
QUICK_SWITCH_SEARCH_REGIONS = (
    (0.15, 0.85, 0.65, 1.0),
    (0.16, 0.08, 0.24, 0.19),
)

# Leo 10-11 「你一開始有認到四次為什麼不點」: two agreeing frames are enough
# to press the quick-switch button; waiting for a one-second window let a
# passing chef hide it and the search gave up (clone 一键日常, 格鲁菲餐厅).
QUICK_SWITCH_STABLE_FRAMES = 2

RECENT_CATEGORY_LABEL = "最近"
SHOPKEEPER_CATEGORY_LABEL = "店长游戏卡"
STORY_CATEGORY_LABEL = "剧情游戏卡"
CHARACTER_CATEGORY_LABEL = "角色游戏卡"
BATTLE_GAMEPLAY_CATEGORY_LABEL = "战斗玩法游戏卡带"
LIFE_GAMEPLAY_CATEGORY_LABEL = "生活玩法游戏卡带"
EVENT_CATEGORY_LABEL = "活动游戏卡"

QUICK_SWITCH_PAGE_LABELS = (
    RECENT_CATEGORY_LABEL,
    SHOPKEEPER_CATEGORY_LABEL,
    STORY_CATEGORY_LABEL,
    CHARACTER_CATEGORY_LABEL,
    BATTLE_GAMEPLAY_CATEGORY_LABEL,
    LIFE_GAMEPLAY_CATEGORY_LABEL,
    EVENT_CATEGORY_LABEL,
)

# Highlight of the lit tab: the white bracket box and white name (1080p).
# Only the middle of each tab is measured, above the 1..0 hotkey labels of
# the cards (y 905+): the old boxes were 200 px wide, reached y 915 and the
# story box overlapped the character tab by 40 px, so the character tab's
# bracket and the hotkey labels counted for 剧情游戏卡 (player 2026-11-30:
# 剧情 read 0.085 while 角色游戏卡 was lit, 30 cards taken as done).  On every
# real quick bar picture (720p..4K) the lit tab's middle reads 0.06..0.14 and
# every other tab's middle 0.000.
TAB_HIGHLIGHT_TOP = 845
TAB_HIGHLIGHT_BOTTOM = 900
TAB_HIGHLIGHT_HALF_WIDTH = 70
RECENT_TAB_CENTER_X = 118
SHOPKEEPER_TAB_CENTER_X = 319
STORY_TAB_CENTER_X = 519
CHARACTER_TAB_CENTER_X = 720
BATTLE_GAMEPLAY_TAB_CENTER_X = 937
LIFE_GAMEPLAY_TAB_CENTER_X = 1121
EVENT_TAB_CENTER_X = 1359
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
SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(SHOPKEEPER_TAB_CENTER_X)
STORY_TAB_HIGHLIGHT_REGION = _tab_highlight_region(STORY_TAB_CENTER_X)
CHARACTER_TAB_HIGHLIGHT_REGION = _tab_highlight_region(CHARACTER_TAB_CENTER_X)
EVENT_TAB_HIGHLIGHT_REGION = _tab_highlight_region(EVENT_TAB_CENTER_X)

# 2026-08-14 PC UI calibration. Points and regions are relative to the client,
# not the outer window, and therefore remain valid when the client is scaled.
BATTLE_GAMEPLAY_CATEGORY_POINT = (
    923 / REFERENCE_WIDTH,
    875 / REFERENCE_HEIGHT,
)
BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(BATTLE_GAMEPLAY_TAB_CENTER_X)
BATTLE_GAMEPLAY_CATEGORY_OCR_ROI = (826, 840, 199, 75)

LIFE_GAMEPLAY_CATEGORY_POINT = (
    1126 / REFERENCE_WIDTH,
    875 / REFERENCE_HEIGHT,
)
LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION = _tab_highlight_region(LIFE_GAMEPLAY_TAB_CENTER_X)
LIFE_GAMEPLAY_CATEGORY_OCR_ROI = (1025, 840, 204, 75)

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
        SHOPKEEPER_CATEGORY_HIGHLIGHT_REGION,
        STORY_TAB_HIGHLIGHT_REGION,
        CHARACTER_TAB_HIGHLIGHT_REGION,
        BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
        LIFE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
        EVENT_TAB_HIGHLIGHT_REGION,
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
