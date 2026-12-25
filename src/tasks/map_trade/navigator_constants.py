from __future__ import annotations

import re

from dataclasses import dataclass

import numpy as np

from src.utils import player_fix
from src.tasks.map_trade.action_icons import (
    ABSORB_ICON,
    ACTION_SLOT_CENTER_RELATIVE_ROIS,
    ACTION_SLOT_CENTERS_REFERENCE,
    ACTION_SLOT_RELATIVE_ROIS,
    SANDBOX_ACTION_ICONS,
    SEARCH_ICON,
    SKILL_GROUP_CENTERS_REFERENCE,
    SUBDUE_ICON,
    SUMMON_ICON,
)
from src.tasks.map_trade.card_status import StoryCardCompletion
from src.tasks.map_trade.models import CardSpec, MapPageMode, MatchResult, TemplateSpec
from src.utils.calibration import FHD_1080, HD_720, reference_rect_to_relative_roi
from src.utils.cartridge_quick_switch import (
    CHARACTER_TAB_CENTER_X,
    CHARACTER_TAB_HIGHLIGHT_REGION,
    QUICK_BAR_CARD_SHIFT_Y,
    QUICK_SWITCH_PAGE_LABELS,
    QUICK_SWITCH_PAGE_MIN_NAMES,
    QUICK_SWITCH_SEARCH_REGIONS,
    STORY_TAB_CENTER_X,
    STORY_TAB_HIGHLIGHT_REGION,
    tab_point,
)
from src.utils.vision_models import FrameGeometry

QUICK_SWITCH_TEMPLATE = TemplateSpec(
    "快速切换按钮",
    "image/green/QuickSwitchPlayIco.png",
    0.88,
    relative_rois=QUICK_SWITCH_SEARCH_REGIONS,
    scale_ratios=(0.95, 0.975, 1.0, 1.025, 1.05),
    min_pixel_score=0.85,
    minimum_safe_threshold=0.88,
    # 与 SquareGoddessTask.QUICK_SWITCH_TEMPLATE 同一按钮：梦幻广场内暗色
    # 圆底样式在 1600x901 实机帧 zncc 最高 0.838（RPT-20260902-225925），
    # 0.85 门禁确定性误拒；同帧误检 zncc 最高 0.43，0.78 仍有足够余量。
    min_zncc_score=0.78,
    # 画面整体变亮（HDR、亮度、滤镜）时像素分会掉到门槛下：形状对了再按亮度对齐比一次
    # （真实画面模拟变亮：45 张亮场景余裕只有 0.002–0.013，9 张掉下去，Leo 2026-10-12 根治亮度）。
    brightness_tolerant=True,
)
Q_SP6_SHOP_PRIORITY_TIMEOUT = 3.0
# 折扣商店页专有页签 OCR 信号：在商店页整帧 OCR 中已验证稳定命中
# （“仓库”单独可能出现在 NPC 名“仓库管理石怪”里，必须与“严加管理”成对出现）。
SHOP_PAGE_OCR_KEYWORDS = ("仓库", "严加管理")
# 砍价确认后的购买页使用按钮文本确认。标题牌中的“严加管理”在不同
# 分辨率/窗口状态下容易漏读，而“一键购买全部收藏”是进入购买页后仍存在
# 的专用控件；弹窗专有词仍由 _wait_for_bargain_shop_confirmation 排除。
Q_SP6_SHOP_PAGE_KEYWORDS = ("购买全部收藏",)
Q_SP6_SHOP_PAGE_OCR_INTERVAL = 0.25
Q_SP6_BARGAIN_RECHECK_DELAY = 0.5
Q_SP6_BARGAIN_CLICK_DELAY = 1.5
Q_SP6_BARGAIN_OCR_TIMEOUT = 10.0
# Re-press the merchant prompt when his menu has not opened by then.
MERCHANT_MENU_RECHECK_SECONDS = 1.5
MERCHANT_MENU_REPRESSES = 3
# 共享分类的局部 OCR 区域（1920×1080 参考像素）。整帧 OCR 成本高，
# 这里只扫描各状态专有关键字所在的小区域；坐标来自实机截图标定。
CLASSIFY_LOADING_REFERENCE_ROI = (0, 0, 700, 150)
CLASSIFY_LOADING_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_LOADING_REFERENCE_ROI,
    FHD_1080,
)
# The other loading screen: all black, only 「NOW / LOADING」 in white in the
# bottom-right corner (4K PC clone 1080p 2026-11-05: words at x 1590-1728,
# y 929-1026; no BROWN DUST logo, so it read as unknown).  Over 272 saved
# frames 「loading」 was read here on that screen only.
CLASSIFY_NOW_LOADING_REFERENCE_ROI = (1400, 860, 520, 220)
CLASSIFY_NOW_LOADING_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_NOW_LOADING_REFERENCE_ROI,
    FHD_1080,
)
# 商店页签（购买/出售）位于左上，标题/仓库/严加管理位于中部标题牌。
CLASSIFY_SHOP_TABS_REFERENCE_ROI = (100, 120, 300, 220)
CLASSIFY_SHOP_TABS_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_SHOP_TABS_REFERENCE_ROI,
    FHD_1080,
)
CLASSIFY_SHOP_TITLE_REFERENCE_ROI = (840, 240, 300, 170)
CLASSIFY_SHOP_TITLE_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_SHOP_TITLE_REFERENCE_ROI,
    FHD_1080,
)
# 卡带页：顶部“游戏卡珍藏集”标题与底部类别页签/收藏页描述。
CLASSIFY_CARD_MENU_TITLE_REFERENCE_ROI = (0, 0, 700, 110)
CLASSIFY_CARD_MENU_TITLE_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_CARD_MENU_TITLE_REFERENCE_ROI,
    FHD_1080,
)
# The tab names sit at y 832 since 2026-12-03 (875 before), and the new
# 每周奖励 tab pushed 剧情游戏卡 right to x 684-792: a 700 px wide box cut it
# to 「剧」, so the bar over a dark scene (no field keycaps seen) was
# never the card menu (解放版 live 12-03: four 每周跑图 cards skipped).
CLASSIFY_CARD_MENU_CATEGORY_REFERENCE_ROI = (0, 795, 1020, 285)
CLASSIFY_CARD_MENU_CATEGORY_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_CARD_MENU_CATEGORY_REFERENCE_ROI,
    FHD_1080,
)
# 料理页：左侧标题与食谱/材料区域（配方模板搜索区同源）。
CLASSIFY_COOKING_TITLE_REFERENCE_ROI = (100, 0, 400, 110)
CLASSIFY_COOKING_TITLE_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_COOKING_TITLE_REFERENCE_ROI,
    FHD_1080,
)
CLASSIFY_COOKING_MATERIALS_REFERENCE_ROI = (250, 70, 500, 300)
CLASSIFY_COOKING_MATERIALS_RELATIVE_ROI = reference_rect_to_relative_roi(
    CLASSIFY_COOKING_MATERIALS_REFERENCE_ROI,
    FHD_1080,
)
QUICK_SWITCH_PAGE_KEYWORDS = QUICK_SWITCH_PAGE_LABELS
STORY_CATEGORY_POINT = tab_point(STORY_TAB_CENTER_X)
# The middle of the tab only, and lit = clearly brighter than every other
# tab (cartridge_quick_switch.lit_tab_ratio; player 2026-11-30).
STORY_CATEGORY_HIGHLIGHT_REGION = STORY_TAB_HIGHLIGHT_REGION
STORY_CATEGORY_HIGHLIGHT_MIN_RATIO = 0.05
# The 角色游戏卡 tab beside it.
CHARACTER_CATEGORY_POINT = tab_point(CHARACTER_TAB_CENTER_X)
CHARACTER_CATEGORY_HIGHLIGHT_REGION = CHARACTER_TAB_HIGHLIGHT_REGION
# 2026-12-03 the 活动游戏卡 tab went away and its cards joined the character
# tab (live 4K 繁中): E1 Summer Knight = 13, E2 Nightmare Winter = 14,
# E3 Beachside Angels = 15, E5 Memory Edge = 16, E7 Splash Queen = 17.
EVENT_CARD_CHARACTER_NUMBERS = {1: 13, 2: 14, 3: 15, 5: 16, 7: 17}
# Cards, number badges and ✦/💀 badges: 40 px higher since 2026-12-03
# (cartridge_quick_switch.QUICK_BAR_CARD_SHIFT_Y).
QUICK_SWITCH_CARTRIDGE_REGION = (0.0, (908 + QUICK_BAR_CARD_SHIFT_Y) / FHD_1080.height, 1.0, 1.0)
QUICK_SWITCH_SCROLL_FOCUS_POINT = (
    43 / FHD_1080.width,
    (974 + QUICK_BAR_CARD_SHIFT_Y) / FHD_1080.height,
)
# 「查看战场奖励」 switch at the quick bar's right end.  Off, the cards show no
# 吸取/压制 badges under them, so no card can be confirmed done (player
# v0.2.31 2560x1440 2026-11-05: switch off, 活动卡3/7 「未同时确认吸取与压制
# 完成」; every frame of Leo's and the other fixtures has it on).  Box around
# the switch (1080p: track 1730-1790, knob 1760 +- 15) and its middle.
# 2026-12-03 it left the tab row for the bar's bottom-right corner (renamed
# 查看场域奖励资讯; live 4K 12-03: yellow track x 1729-1790, y 1020-1052).
BATTLE_REWARDS_SWITCH_REGION = (
    1722 / FHD_1080.width,
    1015 / FHD_1080.height,
    1798 / FHD_1080.width,
    1057 / FHD_1080.height,
)
BATTLE_REWARDS_SWITCH_POINT = (1760 / FHD_1080.width, 1036 / FHD_1080.height)
# Yellow share of the region: 0.32-0.35 on (all fixtures), 0.00 off.
BATTLE_REWARDS_SWITCH_ON_YELLOW = 0.15
BATTLE_REWARDS_SWITCH_OFF_YELLOW = 0.05
BATTLE_REWARDS_SWITCH_PRESSES = 2
BATTLE_REWARDS_SWITCH_AFTER_SLEEP = 0.8
# Top-left back arrow of the quick bar / card collection page.
QUICK_SWITCH_BACK_RELATIVE_POINT = (172 / FHD_1080.width, 50 / FHD_1080.height)
QUICK_SWITCH_SCROLL_POINT = QUICK_SWITCH_SCROLL_FOCUS_POINT
QUICK_SWITCH_SCROLL_RESET_AMOUNT = -1
QUICK_SWITCH_SCROLL_RESET_COUNT = 24
QUICK_SWITCH_SCROLL_UP_AMOUNT = 1
QUICK_SWITCH_SCROLL_UP_COUNT = 2
QUICK_SWITCH_SCROLL_SCAN_STEPS = 16
QUICK_SWITCH_SCROLL_INTERVAL = 0.08
QUICK_SWITCH_SCROLL_SETTLE_SECONDS = 0.35
PROBE_QUICK_SWITCH_SCROLL_POINT = QUICK_SWITCH_SCROLL_FOCUS_POINT
PROBE_QUICK_SWITCH_SCROLL_AMOUNT = 1
PROBE_QUICK_SWITCH_SCROLL_COUNT = 5
PROBE_QUICK_SWITCH_SCROLL_STEPS = 30
PROBE_QUICK_SWITCH_SCROLL_INTERVAL_SECONDS = 0.1
PROBE_QUICK_SWITCH_SCROLL_SETTLE_SECONDS = 0.5
PROBE_STORY_BADGE_CONFIRM_SECONDS = 0.4
STORY_BADGE_TEMPLATE_SCORE = 0.95
STORY_BADGE_PIXEL_SCORE = 0.95
STORY_BADGE_MIN_MARGIN = 0.05
# Tutorial-video frames can preserve a strong badge structure while H.264
# chroma/block compression slightly lowers whole-pixel similarity and the
# separation from the next number.  Keep the original strict path, and allow
# this narrower recovery path only when all structural scores stay high.
STORY_BADGE_ENCODED_TEMPLATE_SCORE = 0.98
STORY_BADGE_ENCODED_PIXEL_SCORE = 0.94
STORY_BADGE_ENCODED_ZNCC_SCORE = 0.88
STORY_BADGE_ENCODED_MIN_MARGIN = 0.04
# Two-digit badges that share their first digit (10/19, 15/18) can sit just
# under that lead on a real 1920x1080 capture: Leo's clone run 2026-10-09
# read badge 10 at m=0.981/p=0.941/z=0.896 against 19 at z=0.866 (lead
# 0.030) on every frame, so the wheel search spun for a minute.  Below the
# raw lead, but above this floor, the digit OCR must read back the target
# number before the badge is accepted.
STORY_BADGE_ENCODED_OCR_MARGIN = 0.020
# A native badge may lose its own slot by a hair to a look-alike number
# (Leo's clone 2026-10-09: 16 behind 18 by 0.010 ZNCC on every frame).  Such a
# runner-up is promoted only this close behind, and only the digit OCR reading
# the target number accepts it.
STORY_BADGE_NATIVE_RUNNER_MAX_GAP = 0.050
STORY_BADGE_CANDIDATE_SCORE = 0.70
STORY_BADGE_CANDIDATE_PIXEL_SCORE = 0.70
STORY_BADGE_CANDIDATE_ZNCC_SCORE = 0.50
STORY_BADGE_OCR_MIN_CONFIDENCE = 0.75
STORY_BADGE_CENTER_REGION = (
    0.0,
    (919 + QUICK_BAR_CARD_SHIFT_Y) / FHD_1080.height,
    1.0,
    (953 + QUICK_BAR_CARD_SHIFT_Y) / FHD_1080.height,
)
STORY_BADGE_OCR_INNER_RADIUS_RATIO = 12.5 / 29
STORY_BADGE_OCR_BINARY_THRESHOLD = 140
STORY_BADGE_OCR_INNER_HEIGHT = 208
STORY_BADGE_OCR_VERTICAL_BORDER = 32
STORY_BADGE_OCR_HORIZONTAL_BORDER = 40
STORY_BADGE_CLUSTER_RADIUS = 12
# The quick-switch bar lays out cartridge slots on a stable 3/32-width lattice.
# Low-resolution clients can blur one badge enough to miss the strict identity
# gate, while the neighbouring candidate centers still preserve that lattice.
# Use those centers only as a location signal, then reclassify at the slightly
# tighter inner-badge scale; identity remains protected by independent score,
# pixel, ZNCC, and runner-up-margin gates below.
STORY_BADGE_GRID_SPACING_RATIO = 3 / 32
STORY_BADGE_GRID_MIN_ANCHORS = 5
STORY_BADGE_GRID_MIN_VISIBLE_FRACTION = 0.60
STORY_BADGE_GRID_ALIGNMENT_TOLERANCE_RATIO = 0.02
STORY_BADGE_GRID_LOCAL_TOLERANCE_RATIO = 0.03
STORY_BADGE_GRID_VERTICAL_TOLERANCE_RATIO = 0.006
STORY_BADGE_GRID_MIN_SPACING_RATIO = 0.04
STORY_BADGE_GRID_MAX_SPACING_RATIO = 0.25
STORY_BADGE_GRID_MAX_PAIR_GAP = 8
# A valid cartridge slot is several badge diameters wide.  This rejects the
# half-spacing harmonic produced by the upper/lower anti-aliased edge peaks.
STORY_BADGE_GRID_MIN_SPACING_BADGE_RATIO = 4.5
STORY_BADGE_GRID_ROW_TOLERANCE_RATIO = 0.28
STORY_BADGE_GRID_STRONG_COMBINED_SCORE = 0.72
STORY_BADGE_GRID_REFERENCE_SCALE = 27 / 29
STORY_BADGE_GRID_TEMPLATE_SCORE = 0.95
STORY_BADGE_GRID_PIXEL_SCORE = 0.90
STORY_BADGE_GRID_ZNCC_SCORE = 0.70
# The grid path has a fixed physical slot and four additional structural
# signals.  Calibration against the retained later-card hard negative leaves
# 0.035 as the lowest raw-ZNCC separation that remains safe for this family.
STORY_BADGE_GRID_MIN_MARGIN = 0.035
# Below the raw-margin floor the digit OCR becomes the discriminator: real
# 1280x720 captures leave badge 8 separated by only ~0.013 ZNCC while the
# prepared digit still reads cleanly.  The combined-margin floor keeps pure
# noise ties out of the OCR path.
STORY_BADGE_GRID_MIN_COMBINED_MARGIN = 0.004
STORY_BADGE_GRID_OCR_MARGIN = 0.005
# The trade runs at the merchant of story cartridge 1 血骑士 (user choice
# 2026-09-26; upstream used chapter 6).  His shop room is also where the
# character stands after trading, so the next run usually starts there.
TRADE_STORY_NUMBER = 1
STORY_BADGE_SPECS = tuple(
    (
        number,
        TemplateSpec(
            name=f"剧情游戏卡{number}角标",
            file_name=(f"quick_switch_cartridges/story_cartridge_badge_{number:02d}.png"),
            threshold=STORY_BADGE_TEMPLATE_SCORE,
            relative_roi=QUICK_SWITCH_CARTRIDGE_REGION,
            min_pixel_score=STORY_BADGE_CANDIDATE_PIXEL_SCORE,
            min_zncc_score=STORY_BADGE_CANDIDATE_ZNCC_SCORE,
            candidate_center_roi=STORY_BADGE_CENTER_REGION,
        ),
    )
    for number in range(1, 21)
)
# The 角色游戏卡 tab draws the same number circles on blue card frames: the
# story templates scored 0.43-0.76 there (live 2K 2026-09-30), so the tab has
# its own, cut at the badge centres of a 1080p frame of the tab.
# The badge of card n is looked for along the whole row (pinned cards come
# first and the row slides once it holds more than fit, YES-BD2 #41), and at
# that spot its template must beat the other nine.  Live 2K: the right one
# scored 0.92-0.96, the others <= 0.86 at the same spot (not the story tab's
# 0.95 floor).  The window is the half-width of that spot (1080p px).
CHARACTER_BADGE_WINDOW = 34
CHARACTER_BADGE_MIN_SCORE = 0.85
CHARACTER_BADGE_MIN_MARGIN = 0.08
CHARACTER_BADGE_SPECS = tuple(
    (
        number,
        TemplateSpec(
            name=f"角色游戏卡{number}角标",
            file_name=(f"quick_switch_cartridges/character_cartridge_badge_{number:02d}.png"),
            threshold=CHARACTER_BADGE_MIN_SCORE,
            relative_roi=QUICK_SWITCH_CARTRIDGE_REGION,
            scale_ratios=(0.97, 1.0, 1.03),
        ),
    )
    # 11 and 12 are never searched for; 13-17 are the old event cards.
    for number in (*range(1, 11), *range(13, 18))
)
BARGAIN_POINT = (191 / FHD_1080.width, 900 / FHD_1080.height)
BARGAIN_CONFIRM_POINT = (1047 / FHD_1080.width, 652 / FHD_1080.height)
# 砍价确认后必须等待商店页 OCR 稳定出现，不能依赖固定延时。砍价弹窗未关闭时
# 整帧 OCR 仍会读到“仓库/严加管理”，因此同时排除砍价弹窗专有文字。
BARGAIN_SHOP_CONFIRM_POPUP_KEYWORD = "砍价成功率"
BARGAIN_SHOP_CONFIRM_STABLE_HITS = 2
DISCOUNT_SHOP_CLOSE_DIALOG_REGION = (
    700 / FHD_1080.width,
    382 / FHD_1080.height,
    1220 / FHD_1080.width,
    694 / FHD_1080.height,
)
DISCOUNT_SHOP_CLOSE_KEYWORDS = (
    "折扣商店结束",
    "是否关闭折扣商店",
)
DISCOUNT_SHOP_CLOSE_POINT = (1045 / FHD_1080.width, 639 / FHD_1080.height)
CHAPTER_HOME_POINT = (1797 / FHD_1080.width, 63 / FHD_1080.height)
DISCOUNT_SHOP_CLOSE_TIMEOUT = 5.0
RETURN_HOME_TIMEOUT = 10.0
# One pass handles one screen and can leave the next (merchant menu, then the
# field, then home), so return_home repeats the pass.
RETURN_HOME_PASSES = 3
RETURN_HOME_STEP_TIMEOUT = 4.0
# Several posters can stack on home (Leo 2026-09-29).
RETURN_HOME_ANNOUNCEMENT_MAX_CLICKS = 5
RETURN_HOME_ANNOUNCEMENT_OCR_INTERVAL = 0.35
RETURN_HOME_ANNOUNCEMENT_OCR_REGION = (
    360 / FHD_1080.width,
    180 / FHD_1080.height,
    1560 / FHD_1080.width,
    900 / FHD_1080.height,
)
RETURN_HOME_ANNOUNCEMENT_KEYWORD_GROUPS = (
    ("更新", "抢先看"),
    ("7天内不再显示", "前往查看"),
)
SHOP_CLOSE_CLICK_RETRIES = 2
SHOP_CLOSE_CLICK_INTERVAL = 0.3
# 关闭按钮与主页按钮是稳定 UI 控件：优先用模板命中后点击识别中心，
# 模板未通过时才回退到已标定的相对坐标。
# ⚠ 参考系待实机核对（代码质量阶段 B-1）：下方点值原注释写"1920×1080 参考点"，
# 但唯一生产消费方 navigator_trade 经 vision.click_reference 按 MAP_TRADE_REFERENCE
# =HD_720（1280×720）归一；历史跑商定价死代码用同值同归一、运行时自洽，
# 更可能是注释把参考分辨率写错。若确为 1080p 标定，运行时落点将偏约 40%。
# 实机核对折扣商店关闭按钮回退落点前，按 1280×720 参考理解本值。
DISCOUNT_SHOP_CLOSE_CONTROL_REFERENCE_POINT = (82, 36)
DISCOUNT_SHOP_CLOSE_CONTROL_TEMPLATES = (
    # The current top-left back pill (live 4K 2026-10-14, same as the home
    # page's): the two older pictures never matched, every close went to
    # the fixed point.
    TemplateSpec(
        "折扣商店关闭按钮",
        "TopLeftBackPill.png",
        0.85,
        min_pixel_score=0.80,
        min_zncc_score=0.80,
        relative_roi=(0.0, 0.0, 0.2, 0.18),
    ),
    TemplateSpec(
        "折扣商店关闭按钮旧",
        "image/EquipMenuQuit.png",
        0.85,
        min_pixel_score=0.85,
        min_zncc_score=0.85,
        relative_roi=(0.0, 0.0, 0.2, 0.18),
    ),
    TemplateSpec(
        "折扣商店关闭小按钮",
        "image/equipclose.png",
        0.85,
        min_pixel_score=0.85,
        min_zncc_score=0.85,
        relative_roi=(0.0, 0.0, 0.2, 0.18),
    ),
)
# Relative template ROIs are always fractional left/top/right/bottom bounds.
CHAPTER_HOME_RELATIVE_ROI = (0.86, 0.0, 1.0, 0.18)
CHAPTER_HOME_TEMPLATES = (
    # The current button (live 4K 2026-10-14): the three older pictures no
    # longer match anywhere (best 0.45-0.57 at 4K and 1080p), so every press
    # went to the fixed point.  Only the house's lower part: a yellow "!"
    # sometimes sits on its roof.
    TemplateSpec(
        "箱庭主页按钮",
        "SandboxHomeHouse.png",
        0.85,
        min_pixel_score=0.80,
        min_zncc_score=0.80,
        relative_roi=CHAPTER_HOME_RELATIVE_ROI,
    ),
    TemplateSpec(
        "箱庭主页按钮旧",
        "image/MapUI_HomeBtum.png",
        0.85,
        min_pixel_score=0.85,
        min_zncc_score=0.85,
        relative_roi=CHAPTER_HOME_RELATIVE_ROI,
    ),
    TemplateSpec(
        "箱庭主页按钮E3",
        "image/UI_HomeButm_E3.png",
        0.85,
        min_pixel_score=0.85,
        min_zncc_score=0.85,
        relative_roi=CHAPTER_HOME_RELATIVE_ROI,
    ),
    TemplateSpec(
        "箱庭主页按钮GE",
        "image/UI_HomeButm_GE.png",
        0.85,
        min_pixel_score=0.85,
        min_zncc_score=0.85,
        relative_roi=CHAPTER_HOME_RELATIVE_ROI,
    ),
)
HOME_DIMMED_P95_THRESHOLD = 185.0
# A popup over a page dims the whole page, its white top bar too (back
# button, title, currency).  Screen library 2026-11-05, grey p99 of the top
# 6 % of the frame: shop / teleport map / field map / collection pages 215-255,
# the quick-switch bar 186-251; with a popup over them (price list, discount
# shop closed, auto-move, collection event) 43-132.
PAGE_COVERED_TOP_P99 = 170.0
PAGE_COVERED_TOP_BAR = (0.0, 0.0, 1.0, 0.06)
STORY_SANDBOX_STABLE_HITS = 2
STORY_SANDBOX_SWITCH_WINDOW = 5
STORY_SANDBOX_SWITCH_WINDOW_HITS = 3
SANDBOX_TEMPLATES = (
    TemplateSpec(
        "箱庭小地图缩放按钮",
        "image/UI_miniMap_B.png",
        0.90,
        min_pixel_score=0.90,
        minimum_safe_threshold=0.90,
        min_zncc_score=0.90,
    ),
    QUICK_SWITCH_TEMPLATE,
)
# Fallback field-HUD proof: the opaque C and H key caps at the top right.
# The two templates above are see-through and failed on snow at 1080p (ch13
# town teleport circle, live 2026-09-30: minimap button pixel 0.83, quick
# switch 0.69) - the tool stood in the field calling it UNKNOWN.  Over 250
# saved frames the caps passed only on field frames (4K: C 0.91/0.90, H
# 0.82/0.82; a dimmed dialog drops the pixel score to 0.35-0.42).  Both caps
# must pass.  Cut from a native 1080p frame (field/ = 1:1 at 1080p).
FIELD_KEYCAP_TEMPLATES = (
    TemplateSpec(
        "箱庭按键C",
        "field/field_keycap_C.png",
        0.85,
        relative_roi=(1545 / 1920, 70 / 1080, 1625 / 1920, 118 / 1080),
        min_pixel_score=0.80,
        minimum_safe_threshold=0.85,
    ),
    TemplateSpec(
        "箱庭按键H",
        "field/field_keycap_H.png",
        0.78,
        relative_roi=(1760 / 1920, 70 / 1080, 1840 / 1920, 118 / 1080),
        min_pixel_score=0.75,
        minimum_safe_threshold=0.78,
    ),
)
# The M cap under the minimap and the Q cap under the bottom discs, cut
# tight (white cap and letter only, no background; 1080p downscale of a 4K
# field frame).  On bright sand the C cap found nothing at all (Beachside
# Angels, live 4K 2026-10-09: C -1, H 0.83-0.90) and the field read as
# UNKNOWN for 60 s; M scored 0.96 and Q 0.98 on every field frame of the five
# event cards, and nothing on home, the quick bar, the area map, a loading
# screen or a dimmed dialog.  While the game walks the character, the caps
# but M hide, as before.
FIELD_EXTRA_KEYCAP_TEMPLATES = (
    TemplateSpec(
        "箱庭按键M",
        "field/field_keycap_M.png",
        0.80,
        relative_roi=(176 / 1920, 222 / 1080, 238 / 1920, 274 / 1080),
        min_pixel_score=0.75,
        minimum_safe_threshold=0.80,
    ),
    TemplateSpec(
        "箱庭按键Q",
        "field/field_keycap_Q.png",
        0.80,
        relative_roi=(1053 / 1920, 1022 / 1080, 1115 / 1920, 1074 / 1080),
        min_pixel_score=0.75,
        minimum_safe_threshold=0.80,
    ),
)
FIELD_ALL_KEYCAP_TEMPLATES = FIELD_KEYCAP_TEMPLATES + FIELD_EXTRA_KEYCAP_TEMPLATES
# An NPC talk (对话) over the field: top right 「F1 记录 / F2 跳过 / F3 自动」
# caps over the scene, every field key cap hidden.  Esc does not close it,
# F2 (跳过) does (2K 桌面分身 繁中 2026-12-08, diag/steal-ch5-1208 T3/T4b:
# Esc ×2 left it up, F2 went back to the NPC's panel, Esc to the field).
# The caps are opaque white boxes, cut 1:1 from that 1080p frame; the
# F1/F2 of 丝路商团商人's 对话/商店 balloons sit bottom right, outside the
# ROI.  Both F2 and F3 must pass.
TALK_DIALOG_CAP_TEMPLATES = (
    TemplateSpec(
        "对话跳过F2",
        "field/talk_dialog_F2.png",
        0.80,
        relative_roi=(1590 / 1920, 80 / 1080, 1690 / 1920, 132 / 1080),
        min_pixel_score=0.75,
        minimum_safe_threshold=0.80,
    ),
    TemplateSpec(
        "对话自动F3",
        "field/talk_dialog_F3.png",
        0.80,
        relative_roi=(1710 / 1920, 80 / 1080, 1810 / 1920, 132 / 1080),
        min_pixel_score=0.75,
        minimum_safe_threshold=0.80,
    ),
)
TALK_DIALOG_SKIP_KEY = "f2"
TALK_DIALOG_SKIP_PRESSES = 2
FIELD_KEYCAP_H_NAME = "箱庭按键H"
SANDBOX_MINIMAP_TEMPLATE_NAME = SANDBOX_TEMPLATES[0].name
# How many of the four caps prove the field (C and H both, as before, or
# any two once M / Q join).
FIELD_KEYCAP_MIN_PASSES = 2
SANDBOX_SKILL_GROUP_TEMPLATE_SCORE = 0.95
# Structural gates retain candidates in complex backgrounds; HSV semantics
# below decide whether a slot is selected or unselected.
SANDBOX_SKILL_GROUP_PIXEL_SCORE = 0.80
SANDBOX_SKILL_GROUP_ZNCC_SCORE = None
SANDBOX_SKILL_SELECTED_YELLOW_MIN_RATIO = 0.20
SANDBOX_SKILL_UNSELECTED_YELLOW_MAX_RATIO = 0.10
SANDBOX_SKILL_GROUP_SCALE_RATIOS = (0.90, 0.95, 1.0, 1.05, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35)
SANDBOX_SKILL_GROUP_SEARCH_ROI = (0.80, 0.85, 0.96, 1.0)
# The map confirmation path is restricted to these two map-only templates.
# It is intentionally separate from action-slot identity gates: WGC at a
# small viewport can lower raw template correlation while preserving edges.
SANDBOX_MAP_EVIDENCE_MIN_SCORE = 0.80
SANDBOX_MAP_EVIDENCE_MIN_PIXEL = 0.84
SANDBOX_MAP_EVIDENCE_MIN_ZNCC = 0.78
SANDBOX_MAP_EVIDENCE_MIN_GRADIENT = 0.50
SANDBOX_MAP_EVIDENCE_MIN_EDGE = 0.85
SANDBOX_MAP_EVIDENCE_MIN_COMPOSITE = 0.80
SANDBOX_SKILL_SLOT_1_REFERENCE_CENTER = SKILL_GROUP_CENTERS_REFERENCE[1]
SANDBOX_SKILL_SLOT_2_REFERENCE_CENTER = SKILL_GROUP_CENTERS_REFERENCE[2]
SANDBOX_SKILL_SLOT_1_RELATIVE_POINT = (
    SANDBOX_SKILL_SLOT_1_REFERENCE_CENTER[0] / FHD_1080.width,
    SANDBOX_SKILL_SLOT_1_REFERENCE_CENTER[1] / FHD_1080.height,
)
SANDBOX_SKILL_SLOT_1_CENTER_ROI = (
    1620 / FHD_1080.width,
    950 / FHD_1080.height,
    1710 / FHD_1080.width,
    1060 / FHD_1080.height,
)
SANDBOX_SKILL_SLOT_2_CENTER_ROI = (
    1710 / FHD_1080.width,
    950 / FHD_1080.height,
    1800 / FHD_1080.width,
    1060 / FHD_1080.height,
)


def _sandbox_skill_template(
    name: str,
    file_name: str,
    candidate_center_roi: tuple[float, float, float, float],
) -> TemplateSpec:
    return TemplateSpec(
        name,
        f"image/green/{file_name}",
        SANDBOX_SKILL_GROUP_TEMPLATE_SCORE,
        green_mask=True,
        relative_roi=SANDBOX_SKILL_GROUP_SEARCH_ROI,
        scale_ratios=SANDBOX_SKILL_GROUP_SCALE_RATIOS,
        candidate_center_roi=candidate_center_roi,
        min_pixel_score=SANDBOX_SKILL_GROUP_PIXEL_SCORE,
        minimum_safe_threshold=SANDBOX_SKILL_GROUP_TEMPLATE_SCORE,
        min_zncc_score=SANDBOX_SKILL_GROUP_ZNCC_SCORE,
    )


SANDBOX_SKILL_SLOT_1_SELECTED_TEMPLATE = _sandbox_skill_template(
    "技能组1号选中",
    "SandboxSkillSlot1AvailableGE.png",
    SANDBOX_SKILL_SLOT_1_CENTER_ROI,
)
SANDBOX_SKILL_SLOT_2_UNSELECTED_TEMPLATE = _sandbox_skill_template(
    "技能组2号未选中",
    "SandboxSkillSlot2UsedGE.png",
    SANDBOX_SKILL_SLOT_2_CENTER_ROI,
)
SANDBOX_SKILL_SLOT_2_SELECTED_TEMPLATE = _sandbox_skill_template(
    "技能组2号选中",
    "SandboxSkillSlot2AvailableGE.png",
    SANDBOX_SKILL_SLOT_2_CENTER_ROI,
)
SANDBOX_SKILL_SLOT_1_UNSELECTED_TEMPLATE = _sandbox_skill_template(
    "技能组1号未选中",
    "SandboxSkillSlot1UsedGE.png",
    SANDBOX_SKILL_SLOT_1_CENTER_ROI,
)
SANDBOX_SKILL_STATE_TEMPLATES = (
    SANDBOX_SKILL_SLOT_1_SELECTED_TEMPLATE,
    SANDBOX_SKILL_SLOT_2_UNSELECTED_TEMPLATE,
    SANDBOX_SKILL_SLOT_2_SELECTED_TEMPLATE,
    SANDBOX_SKILL_SLOT_1_UNSELECTED_TEMPLATE,
)
# The BROWN DUST logo of the loading screen comes in two sizes: the larger
# one is 1.2x as wide (258 vs 215 px at 1080p; 4K PC 1080p clone 2026-11-05,
# two of three live loading frames were not recognised before).
LOADING_TEMPLATE = TemplateSpec("加载页面", "image/UI_loading_black.png", 0.70, scale_ratios=(1.0, 1.2))
# 商人交互菜单：右侧对话/商店选项与左下天赋技能卡（1920×1080 参考像素，
# 实机截图标定）。
TRADE_MERCHANT_OPTIONS_REFERENCE_ROI = (860, 370, 210, 100)
TRADE_MERCHANT_OPTIONS_REGION = reference_rect_to_relative_roi(
    TRADE_MERCHANT_OPTIONS_REFERENCE_ROI,
    FHD_1080,
)
TRADE_MERCHANT_TALENTS_REFERENCE_ROI = (100, 670, 550, 370)
TRADE_MERCHANT_TALENTS_REGION = reference_rect_to_relative_roi(
    TRADE_MERCHANT_TALENTS_REFERENCE_ROI,
    FHD_1080,
)
# The menu's own keycaps F1 (对话) / F2 (商店) under its two round buttons at
# the bottom right.  An account with no talent character (no 席比雅) has no
# 天赋技能 cards at all (player v0.5.39 2560x1440 2026-12-12): the keycaps are
# the menu's second cue then (real OCR on that frame: 「F1 F2」, on the 4K
# 1080 menu 「FI F2」, scaled down 「FI Fa」).
TRADE_MERCHANT_KEYCAPS_REFERENCE_ROI = (1530, 860, 280, 90)
TRADE_MERCHANT_KEYCAPS_REGION = reference_rect_to_relative_roi(
    TRADE_MERCHANT_KEYCAPS_REFERENCE_ROI,
    FHD_1080,
)
# The merchant is found by the name on his interaction prompt ("F 无聊收集狂
# 大叔"), which only shows while the character stands next to him; its
# position moves with the camera (live: (1153,321), (1008,397) at 1080p).
# In 梦幻广场 the same 对话/商店 + 砍价 merchant is 「F 洛兹」 (live 4K
# 2026-10-20: with only 收集狂大叔, 17 of 21 square moves failed).
# The 繁中 client calls him 「無聊的收藏狂大叔」: OCR reads 无聊的收藏狂大叔, cut
# 「无聊的收藏狂」 or 「收藏狂人叔」 (2K clone 2026-11-18: the 收集-only pattern
# never saw him, cooking failed and the run fled to the square).
MERCHANT_PROMPT_PATTERN = r"收[集藏]狂[大人]?叔|无聊的?收[集藏]狂|洛[兹茲]"
MERCHANT_PROMPT_OCR_ROI = (380, 120, 640, 260)
MERCHANT_PROMPT_FAILURE_MESSAGE = "未识别到商人（洛兹／无聊收集狂大叔）的互动按钮"
# Navigation toast when the destination is the area the character is in,
# e.g. choosing 商店 while already inside the shop room.
MERCHANT_NAV_UNREACHABLE_KEYWORD = "无法移动"
# Any one of them; the 繁中 client writes 「現在無法移動的區域」.
MERCHANT_NAV_UNREACHABLE_KEYWORDS = (MERCHANT_NAV_UNREACHABLE_KEYWORD, "無法移動")
# The toast comes 1-4 s after the 立即前往 dialog's 确认 (4K clone 2026-12-07).
MERCHANT_NAV_TOAST_AFTER_CONFIRM_SECONDS = 4.0
# 梦幻广场: a step of 0.6 s or more out of 洛兹's shop area, then 立即前往,
# walked to him every time (4K clone 2026-12-07); 0.3 s stayed inside.  S
# first (his stall is the square's north-west corner), then D.
SQUARE_STEP_OUT_KEYS = ("s", "d")
SQUARE_STEP_OUT_SECONDS = 1.0
# His menu (砍价) after the talk key F: up within ~1-2 s when in reach.
SQUARE_TALK_MENU_SECONDS = 4.0
MERCHANT_NAV_TOAST_OCR_ROI = (430, 115, 420, 100)
# Titles of the optional travel confirmation ("不再显示" can hide it).
MERCHANT_TRAVEL_DIALOG_KEYWORDS = ("立即前往", "自动移动")
MERCHANT_TRAVEL_DIALOG_OCR_ROI = (400, 260, 480, 140)
MERCHANT_NAV_OUTCOME_TIMEOUT = 4.0
# After 确认: the dialog seen on this many looks in a row (~0.5 s apart; it
# fades in 0.8 s after_sleep) is a lost press, and 确认 is pressed again,
# up to TRAVEL_CONFIRM_PRESSES presses in all (player v0.5.39 2026-12-13).
TRAVEL_DIALOG_STILL_LOOKS = 2
TRAVEL_CONFIRM_PRESSES = 2
# Walks may take this long while the screen moves; a still screen ends the
# wait after STUCK_SECONDS (Leo 2026-10-14 「頂多等8秒到10秒」).
MERCHANT_ARRIVAL_TIMEOUT = 40.0
# A real 立即前往 teleports or walks within seconds; no prompt by then and
# still in the field means it did nothing (live: the prompt shows ~2 s after
# a working 立即前往; 8 s only left the screen still, 2026-09-27).
MERCHANT_QUICK_ARRIVAL_TIMEOUT = 4.0
# The merchant menu's 对话/商店 bubbles pop up after the talent cards.
PLAIN_SHOP_OPTION_TIMEOUT = 5.0
# A swallowed 砍价 / 确认 / 商店 press left the pre-click screen up and failed
# the phase (selling then waited a day); after this long with that screen
# still read on 2 frames, the same press is repeated once.
SHOP_ENTRY_RECLICK_AFTER = 3.0
SHOP_ENTRY_RECLICK_HITS = 2
# Consecutive field frames that confirm story card 1 has loaded.
TRADE_CARD_SANDBOX_HITS = 2
# Inside the shop area: open the area map from the minimap and click the
# merchant's money-bag icon; the game then walks the character to him.
MINIMAP_CENTER_REFERENCE = (205, 170)
MAP_MERCHANT_ICON_TEMPLATE = TemplateSpec(
    "地图商人图标",
    "TradeMapMerchantIcon.png",
    0.85,
    green_mask=False,
    # Cropped from the 1920x1080 area map of 卢戈商店 (root = 1080p).
    scale_ratios=(0.90, 0.95, 1.0, 1.05, 1.10),
    min_pixel_score=0.85,
    minimum_safe_threshold=0.85,
    min_zncc_score=0.80,
)
MAP_MERCHANT_ICON_TIMEOUT = 5.0
# The same money bag on 梦幻广场's map sits on a dimmer backdrop: the 卢戈商店
# crop scored 0.81 there (Leo's 2K frame 2026-10-20), so the square has its own.
SQUARE_MAP_MERCHANT_ICON_TEMPLATE = TemplateSpec(
    "广场地图商人图标",
    "SquareMapMerchantIcon.png",
    0.85,
    green_mask=False,
    scale_ratios=(0.90, 0.95, 1.0, 1.05, 1.10),
    min_pixel_score=0.85,
    minimum_safe_threshold=0.85,
    min_zncc_score=0.80,
)
# Last resort on the square's map when neither icon reads (1080p client).
SQUARE_MAP_MERCHANT_POINT = (456, 410)
# The area map's title (top left, 「安全 奇幻广场」) and footer (世界地图),
# 1920x1080 LTRB fractions; either one read proves the map is open.
AREA_MAP_TITLE_RELATIVE_ROI = (230 / 1920, 20 / 1080, 700 / 1920, 85 / 1080)
AREA_MAP_FOOTER_RELATIVE_ROI = (1350 / 1920, 970 / 1080, 1820 / 1920, 1040 / 1080)
AREA_MAP_FOOTER_KEYWORDS = ("世界地图", "探索")
AREA_MAP_OPEN_SECONDS = 3.0
# The game's own key for the area map (shown under the minimap).
AREA_MAP_KEY = "M"
# The game's interaction key: talks to the merchant when his prompt is unread.
MERCHANT_TALK_KEY = "F"
# The merchant menu's own key for 商店, shown under its bag icon bottom right
# (player frame 2026-10-28; Leo 「像這個就可以按f2」).
MERCHANT_SHOP_KEY = "F2"
# 箱庭内角色位置保持在上次离开处；不在商人旁时经小地图导航菜单的"商店"
# 目的地传送到商人面前（已在商店区域内则改点区域地图上的商人图标）。
MERCHANT_NAV_GUIDE_TEMPLATE = TemplateSpec(
    "小地图导航", "image/Nvi_SandGuideButt.png", 0.72, roi=(180, 45, 210, 110)
)
# Where that ≡ button sits (1080p (288, 112), in the 1280x720 reference).
# On bright sand the template found nothing at all (Beachside Angels, live
# 4K 2026-10-09); with a C/H key cap proving the field HUD this spot is
# pressed, and the menu's OCR that follows still has to list the entry.
MERCHANT_NAV_GUIDE_REFERENCE_POINT = (288 * 1280 / 1920, 112 * 720 / 1080)
# 以下两个 OCR 区域与上方模板 roi 同属 map_trade 模块的 1280×720（MAP_TRADE_REFERENCE）
# 参考系，由 vision.reference_roi / match 统一缩放（代码质量阶段 B-1 补注）。
MERCHANT_NAV_MENU_OCR_ROI = (220, 40, 360, 340)
MERCHANT_NAV_CONFIRM_OCR_ROI = (620, 350, 230, 240)
# 取消 sits left of 确认 (720p x ~540 vs ~700): the 确认 box above never held
# it, so a dialog to be cancelled stayed up (2K 桌面分身 2026-12-15, #810 T4).
# Both buttons and 「不再显示」 fit here; the 取消 pattern is exact.
MERCHANT_NAV_CANCEL_OCR_ROI = (440, 350, 440, 240)
MERCHANT_NAV_GUIDE_TIMEOUT = 3.0
MERCHANT_NAV_MENU_OCR_TIMEOUT = 6.0
MERCHANT_NAV_MENU_OCR_INTERVAL = 0.5
# ≡-menu entries of the safe restart: the hunting ground, else the town NPC
# 艾琳 (Leo 2026-09-30: "選單沒有狩獵場 就一律直接傳去艾琳"; chapters 14 and 15
# list her and no 狩猎场).
HUNTING_GROUND_NAV_ENTRY = "狩猎场"
TOWN_NPC_NAV_ENTRY = "艾琳"
# In a hunting ground the minimap has no ≡ button: the ground's own bar sits
# beside it all the time, 「守山人休息处 | 极难 更改 / 自动狩猎 / 离开」 (Leo's
# 第9章 picture, 2026-10-23), where the ≡ menu is read.  The player run read
# it as a menu without 狩猎场.  自动狩猎 alone, or 更改 with 离开.
HUNTING_GROUND_PANEL_WORD = "自动狩猎"
HUNTING_GROUND_PANEL_PAIR = ("更改", "离开")
# Hunting grounds the tool cannot walk to the circle in: the player must stand
# on it.  第10章 伯爵家宝库 (live 1080p clone 2026-10-23): circle and 官邸大殿
# exit icons overlap on its small area map, and beside the circle a click
# starts no walk.  Leo chose to skip the card with this note (only ch10).
HUNTING_GROUND_MUST_STAND_ON_CIRCLE = {
    "Q_sp10": player_fix.mark(
        "第10章：人在狩猎场（伯爵家宝库）但没站在传送阵上。这张图的传送阵和出口叠在一起，"
        "点地图走不过去。只有第10章需要这样：请先让角色站到传送阵上（看到手势），再重新跑图"
    ),
}
MERCHANT_NAV_LANDMARK_TIMEOUT = 10.0
SANDBOX_NAVIGATION_PIN_TEMPLATE = TemplateSpec(
    "箱庭小地图图钉",
    "image/pin.png",
    0.72,
    candidate_center_roi=(
        100 / HD_720.width,
        70 / HD_720.height,
        210 / HD_720.width,
        180 / HD_720.height,
    ),
)
SANDBOX_NAVIGATION_RUN_TEMPLATE = TemplateSpec(
    "箱庭小地图自动移动",
    "image/green/Run.png",
    0.72,
    green_mask=True,
    candidate_center_roi=(
        100 / HD_720.width,
        70 / HD_720.height,
        210 / HD_720.width,
        180 / HD_720.height,
    ),
)
SANDBOX_NAVIGATION_OPEN_TEMPLATES = (
    SANDBOX_NAVIGATION_PIN_TEMPLATE,
    SANDBOX_NAVIGATION_RUN_TEMPLATE,
)
# Each footer word with the 繁中 client's own word for the same button: 繁中
# 「在場域中查看 任務·0 世界地圖」 (2K clone 2026-11-03, the table turns 場域 into
# 战场) left the area map unconfirmed and 第14章 was skipped.
SANDBOX_NAVIGATION_PAGE_KEYWORDS = (("在战场中查看",), ("探索", "任务"), ("世界地图",))
# The area map's title starts with the map's kind: 「战斗 …」 or 「安全 …」.
AREA_MAP_HEADER_TAGS = ("战斗", "安全")
# A battle area's title ends 「出现暗属性怪物」 and the like.  An FPS overlay in
# the corner can hide the 战斗 tag itself (YES-BD2 #69's overlay laid over the
# 第9章 hunting ground read 「44º 起4 守山人休息处 出现暗属性怪物」).
AREA_MAP_HEADER_MONSTER_HINT = "属性怪物"


def area_map_header_named(normalized_header: str) -> bool:
    """The area map's 「战斗 …」/「安全 …」 title, or a battle area's
    「出现…属性怪物」 when its tag is hidden, in a normalized header read."""
    return AREA_MAP_HEADER_MONSTER_HINT in normalized_header or any(
        tag in normalized_header for tag in AREA_MAP_HEADER_TAGS
    )
SANDBOX_TELEPORT_SKILL_FAILURE_GROUPS = (
    ("无法在", "魔法阵附近"),
    ("无法在", "该地点"),
    ("魔法阵附近", "天赋技能"),
    ("该地点", "天赋技能"),
)
# The hand prompt shows only once the arrival animation ends (a 1.5 s probe
# missed it on the hunting ground at 2K, 2026-09-29).
SANDBOX_INTERACTION_PROBE_TIMEOUT = 3.0
SANDBOX_INTERACTION_PROBE_INTERVAL = 0.25
SANDBOX_NAVIGATION_OPEN_TIMEOUT = 5.0
SANDBOX_NAVIGATION_OPEN_SETTLE_SECONDS = 2.5
SANDBOX_NAVIGATION_MAP_TIMEOUT = 8.0
SANDBOX_NAVIGATION_TELEPORT_SETTLE_SECONDS = 3.0
SANDBOX_NAVIGATION_CONFIRM_TIMEOUT = 4.0
SANDBOX_NAVIGATION_WALK_TIMEOUT = 45.0  # only while the walk keeps moving
SANDBOX_NAVIGATION_OCR_INTERVAL = 0.25


@dataclass(frozen=True)
class StoryBadgeCandidate:
    number: int
    result: MatchResult

    @property
    def discrimination_score(self) -> float:
        if self.result.zncc_score > -1.0:
            return self.result.zncc_score
        return self.result.score

    @property
    def combined_score(self) -> float:
        """Rank identity with all finite structural evidence when available."""
        values = (
            (self.result.score, 0.25),
            (self.result.pixel_score, 0.20),
            (self.result.zncc_score, 0.30),
            (self.result.gradient_zncc_score, 0.15),
            (self.result.edge_score, 0.10),
        )
        available = tuple((value, weight) for value, weight in values if value > -1.0)
        if not available:
            return -1.0
        weight_sum = sum(weight for _value, weight in available)
        return sum(value * weight for value, weight in available) / weight_sum


@dataclass(frozen=True)
class StoryBadgeDetection:
    best: StoryBadgeCandidate
    runner_up: StoryBadgeCandidate | None
    ocr_text: str = ""
    ocr_number: int | None = None
    recovery_mode: str = ""

    @property
    def margin(self) -> float:
        if self.runner_up is None:
            return -1.0
        return self.best.discrimination_score - self.runner_up.discrimination_score

    @property
    def combined_margin(self) -> float:
        if self.runner_up is None:
            return -1.0
        return self.best.combined_score - self.runner_up.combined_score


@dataclass(frozen=True)
class StoryBadgeGrid:
    spacing: float
    phase: float
    center_y: float
    anchors: int


@dataclass(frozen=True)
class LocatedStoryCard:
    card: CardSpec
    frame: np.ndarray
    badge: StoryBadgeDetection


@dataclass(frozen=True)
class ProbedStoryCard:
    located: LocatedStoryCard
    completion: StoryCardCompletion


@dataclass(frozen=True)
class AreaMapContext:
    frame_shape: tuple[int, ...]
    raw_text: str
    normalized_text: str
    map_page_mode: MapPageMode
    candidate_target_keys: tuple[str, ...]
    resolved_target_key: str | None
    left_arrow: MatchResult | None
    right_arrow: MatchResult | None
    teleports: tuple[MatchResult, ...]
    overlap_arrow: MatchResult | None
    back_button: MatchResult | None
    confirmation_text: str = ""
    # Taken as the target without reading its name cleanly (the seek's last
    # resort): the arrival is then checked on the map, never by the page.
    guessed: bool = False

    @property
    def is_area_map(self) -> bool:
        return self.map_page_mode.is_teleport_map


@dataclass(frozen=True)
class MapPageDetection:
    mode: MapPageMode
    header_text: str = ""
    footer_text: str = ""
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class SandboxConfirmation:
    """One-frame evidence used to confirm a story-card sandbox."""

    map_signal_hits: int
    skill_state_hits: int
    action_hits: int
    skill_group: int | None
    geometry: FrameGeometry | None = None
    action_states: tuple[tuple[str, str], ...] = ()
    reason: str = ""

    @property
    def passed(self) -> bool:
        return (
            (self.geometry is None or self.geometry.accepted)
            and self.map_signal_hits >= 1
            and self.skill_state_hits >= 2
            and self.skill_group == 1
            and self.action_hits >= 3
        )


HAND_TEMPLATE = TemplateSpec(
    "传送阵交互按钮",
    "image/green/IcoHand.png",
    0.95,
    green_mask=True,
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.85,
    # 画面整体变暗或变亮时像素分会掉到门槛下：形状对了再按亮度对齐比一次。
    # 4K 简中桌面分身 2026-12-05：站在传送阵上 0.984/0.929/0.883，同一张画面
    # 暗 10% 或亮 10% 手势就认不到（繁中 Leo 帧暗 15%、亮 20% 认不到），每张图
    # 都在传送阵上等 45 秒、再经艾琳绕回来（玩家「每张图进去吸完第一面就在传送阵
    # 卡半天，一直艾琳→传送阵」）。10-12 的亮度根治只测了变亮，没测变暗。
    brightness_tolerant=True,
)
SANDBOX_TELEPORT_SKILL_TEMPLATE = TemplateSpec(
    "箱庭5号传送阵技能",
    "image/green/Skill3-4GE.png",
    0.95,
    green_mask=True,
    relative_roi=ACTION_SLOT_RELATIVE_ROIS["teleport"],
    candidate_center_roi=ACTION_SLOT_CENTER_RELATIVE_ROIS["teleport"],
    min_pixel_score=0.85,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.85,
)
# Keep the historical strict TemplateSpec above for compatibility.  The
# low-resolution sandbox path uses the independent ActionIconSpec set so its
# local evidence gates can evolve without changing generic callers.
SANDBOX_SKILL_ACTION_ICONS = SANDBOX_ACTION_ICONS


def _sandbox_empty_slot_template(slot_name: str) -> TemplateSpec:
    return TemplateSpec(
        f"{slot_name}空技能槽加号",
        "image/Skill-Nothing.png",
        0.78,
        relative_roi=ACTION_SLOT_RELATIVE_ROIS[slot_name],
        candidate_center_roi=ACTION_SLOT_CENTER_RELATIVE_ROIS[slot_name],
        scale_ratios=(0.55, 0.65, 0.75, 0.85, 0.95, 1.05, 1.15, 1.25),
        min_pixel_score=0.70,
        minimum_safe_threshold=0.78,
    )


SANDBOX_EMPTY_SLOT_TEMPLATES = tuple(
    (slot_name, _sandbox_empty_slot_template(slot_name))
    for slot_name in ACTION_SLOT_CENTERS_REFERENCE
)
SANDBOX_TELEPORT_SKILL_REFERENCE_CENTER = ACTION_SLOT_CENTERS_REFERENCE["teleport"]
SANDBOX_TELEPORT_SKILL_RELATIVE_POINT = (
    SANDBOX_TELEPORT_SKILL_REFERENCE_CENTER[0] / FHD_1080.width,
    SANDBOX_TELEPORT_SKILL_REFERENCE_CENTER[1] / FHD_1080.height,
)
SANDBOX_CONFIRM_ACTION_TEMPLATES = (
    ("吸收", ABSORB_ICON.template),
    ("探查", SEARCH_ICON.template),
    ("召集", SUMMON_ICON.template),
    ("压制", SUBDUE_ICON.template),
    ("传送阵技能", SANDBOX_TELEPORT_SKILL_TEMPLATE),
)
# Area-map teleport icon by pixel similarity.  Live 2K: the real icon 0.94
# (施塔因之塔, others <= 0.62) and 0.955 on 科库托斯研究设施, where the inn and NPC
# icons share its round frame and scored 0.856 / 0.838 (2026-09-30): a high
# floor and a smaller lead keep those out without missing the real one.
# Live 1080p 2026-10-20 (ch14 from the town): the circle 0.929 against 0.863,
# a lead of 0.066, and the map change failed twice at 0.07.  Live 1080p
# 2026-10-27 (第13章 华特波尔镇, snow): 0.915 against 0.868, a lead of 0.047,
# and the chapter failed on both runs at 0.06.
# The lead is gone: every map asked for a new margin.  These icons share one
# round frame, so the frame score only says "a round icon"; the glyph inside
# it says which.  The circle's glyph correlates 0.94-0.95 with the template's,
# other round icons and plain map 0.45 at most (snow, hunting ground and
# square fixtures).  A circle whose glyph the player marker covers still
# outscores every other round icon on its frame (never above 0.87 so far).
SANDBOX_MAP_TELEPORT_MIN_PIXEL = 0.90
SANDBOX_MAP_TELEPORT_GLYPH_RADIUS = 12.5 / 40  # of the icon width
SANDBOX_MAP_TELEPORT_MIN_GLYPH = 0.70
# The character one step beside the circle, outside its ring (no hand on the
# field): the own marker on the area map covers part of the icon and the whole
# glyph falls to 0.52-0.54 (2K clone 繁中 2026-12-08, diag/circle-menu-1208
# x1x2), so no circle was found and the run went to 狩猎场 (+30 s).  The half
# of the glyph the marker leaves still matches 0.83-0.90 (S top 0.90, W bottom
# 0.83, D left 0.83; other round icons 0.52 at most, and no icon on the 287
# 16:9 fixture frames reaches 0.60 on a half).  A press on that uncovered edge
# opened the 魔法阵 menu each time (S (513,596), W (513,630), D (497,613), icon
# centre (513,613)); a press on the marker opens nothing.  Covered past one
# half (right only 0.66, all 0.54) is still no circle.  The marker takes
# presses a little past its drawing: live 7bb2c80, 17 px off centre (0.34)
# opened the menu 1 time in 10 at S and never on the diagonal; 2 px further
# 2/2, the icon's rim (22 px, (513,591)) 3/3.  So the press goes to the rim.
SANDBOX_MAP_TELEPORT_MIN_HALF_GLYPH = 0.78
SANDBOX_MAP_TELEPORT_HALF_PRESS_SHIFT = 0.44  # of the icon width, off centre (its rim)
# A marker over a smaller part (live e5ae77b, one step S / diagonal SE): the
# whole glyph still passes (0.78, 0.73) and the centre press, 6 px from the
# marker, opened nothing twice → 狩猎场.  Its halves differ: S top 0.91 vs
# bottom 0.63, SE top/left 0.90 vs bottom/right 0.58.  An uncovered circle's
# halves differ by 0.03 at most (11 frames: fixtures + 2K clone), covered ones
# by 0.15 or more.  That axis then moves the press to the far rim.
SANDBOX_MAP_TELEPORT_MARKER_ASYMMETRY = 0.12
# The circle seen on the field itself (field_circle).  One click walks
# there when the player moves by clicking.  The screen not moving for this
# long after the click means keyboard movement (or, after it moved, that the
# walk ended); the circle's place moving this far on screen (1080p) is moving.
FIELD_CIRCLE_STILL_SECONDS = 1.5
FIELD_CIRCLE_MOVED_PIXELS = 12
# Key walk: where the circle's centre sits on screen (1080p) with the
# character on it.  The 镜中之战 stage's place (stage_walk.STAGE_TARGET), not
# yet measured on a story map; the hand decides the arrival, not this point.
FIELD_CIRCLE_TARGET = (925, 535)
FIELD_CIRCLE_KEY_STEPS = 16
FIELD_CIRCLE_NO_PROGRESS_STEPS = 4
FIELD_CIRCLE_HAND_LOOK_SECONDS = 0.5
FIELD_CIRCLE_STEP_SETTLE_SECONDS = 0.4
# How far from a map label (OCR centre) its icon may sit, as a share of the
# frame height: the 迪尔索特旅馆 label's centre is 18 px from its icon at 1080p.
SANDBOX_MAP_LABEL_ICON_REACH = 40 / 1080
# Where the area map draws its place labels: between the title row and the
# footer, left of the page arrow area's far side.
AREA_MAP_LABELS_RELATIVE_ROI = (0.03, 0.12, 0.8, 0.88)
# Share of strong red in an icon's box above which it is a battle exit (red
# crossed swords, ~25 %); other round icons 0 %, a red-haired portrait 9 %.
SANDBOX_MAP_BATTLE_EXIT_MIN_RED = 0.15
SANDBOX_MAP_TELEPORT_TEMPLATE = TemplateSpec(
    "箱庭地图传送阵模板",
    "image/green/SandboxNviTpCircleMapGE.png",
    0.72,
)
TELEPORT_MAP_HEADER_OCR_RELATIVE_ROI = (
    180 / FHD_1080.width,
    0.0,
    900 / FHD_1080.width,
    110 / FHD_1080.height,
)
SANDBOX_LARGE_MAP_FOOTER_OCR_RELATIVE_ROI = (
    100 / FHD_1080.width,
    900 / FHD_1080.height,
    1850 / FHD_1080.width,
    1070 / FHD_1080.height,
)
# How close the top-left read must be to 移动魔法阵 (0..1).  A player's FPS
# overlay (RivaTuner/Afterburner 「GPU / CPU / D3D11 120 FPS」 in the corner)
# put its orange 「24%」 over 移, the title read 「44 24动魔法阵 PS」 and every
# teleport map counted as an unknown page (YES-BD2 #69, v0.2.29 1080p).
# 4 of the 5 characters (0.89) pass; 生成魔法阵 (0.6) does not.  The header
# icon and the arrows or page label below still have to agree.
TELEPORT_MAP_HEADER_MIN_RATIO = 0.8


def teleport_map_header_read(normalized_header: str) -> bool:
    """The teleport map's 移动魔法阵 title in an already-normalized read,
    also when something drawn over the corner hides one character."""
    from src.tasks.map_trade.vision import normalize_text
    from src.utils.ocr_utils import fuzzy_substring_match

    return fuzzy_substring_match(
        normalized_header, normalize_text("移动魔法阵"), TELEPORT_MAP_HEADER_MIN_RATIO
    )


TELEPORT_MAP_DIRECT_HEADER_TEMPLATE = TemplateSpec(
    "交互直传页图标",
    "TeleportMapDirectHeader.png",
    0.95,
    relative_roi=(0.09, 0.01, 0.15, 0.10),
    scale_ratios=(0.95, 1.0, 1.05),
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.90,
    # 画面整体变亮（HDR、亮度、滤镜）时像素分会掉到门槛下：形状对了再按亮度对齐比一次
    # （真实画面模拟变亮：4 张全掉，Leo 2026-10-12 根治亮度）。
    brightness_tolerant=True,
)
TELEPORT_MAP_GENERATE_HEADER_TEMPLATE = TemplateSpec(
    "技能生成页图标",
    "image/Skill3-1.png",
    0.95,
    relative_roi=(0.09, 0.01, 0.15, 0.10),
    scale_ratios=(0.78, 0.79, 0.80, 0.81, 0.82),
    min_pixel_score=0.88,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.90,
)
SANDBOX_LARGE_MAP_LEFT_TEMPLATE = TemplateSpec(
    "箱庭大地图左箭头",
    "image/MapLeft.png",
    0.95,
    relative_roi=(0.07, 0.35, 0.20, 0.65),
    scale_ratios=(0.95, 0.975, 1.0, 1.025, 1.05),
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.90,
)
SANDBOX_LARGE_MAP_RIGHT_TEMPLATE = TemplateSpec(
    "箱庭大地图右箭头",
    "image/MapRight.png",
    0.95,
    relative_roi=(0.35, 0.35, 0.55, 0.65),
    scale_ratios=(0.95, 0.975, 1.0, 1.025, 1.05),
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.90,
)
# 0.93, not 0.95: the 1920x1080 桌面分身 page 「战斗Ⅰ 卡勒塔市」 showed its left
# arrow at 0.948 (pixel 0.87, zncc 0.97), so the seek turned the wrong way and
# 角色卡7 was skipped (2K 2026-10-16).  The pixel and zncc gates still apply.
TELEPORT_MAP_FORWARD_TEMPLATE = TemplateSpec(
    "传送阵地图向前",
    "image/green/TpMapLeft.png",
    0.93,
    min_pixel_score=0.85,
    minimum_safe_threshold=0.93,
    min_zncc_score=0.90,
)
TELEPORT_MAP_BACKWARD_TEMPLATE = TemplateSpec(
    "传送阵地图向后",
    "image/green/TpMapRight.png",
    0.93,
    min_pixel_score=0.85,
    minimum_safe_threshold=0.93,
    min_zncc_score=0.90,
)
# Two 1920×1080 enabled teleport-map samples bottomed out at
# 0.991/0.939/0.958 with the new inner-circle-only template. The template
# excludes the activated outer halo and is intentionally separate from the
# smaller Nvi marker used by the left-top navigation fallback.
TELEPORT_MAP_TELEPORT_CIRCLE_TEMPLATE = TemplateSpec(
    "传送阵地图传送阵",
    "image/green/TpCircleMapNewGE.png",
    0.95,
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.85,
)
TELEPORT_MAP_TELEPORT_CIRCLE_TEMPLATES = (TELEPORT_MAP_TELEPORT_CIRCLE_TEMPLATE,)
# An activated circle on the teleport page whose pixel score fell under the
# template's 0.90 still counts when its gold ring is seen (player via Leo
# 2026-12-05, 简中 1080p 桌面分身: 角色卡2 「废墟地道（前段）的传送页上没有可用
# 的传送阵」 though the player says every circle is open; his page picture
# shows the gold ring there, gold share 0.21, an unopened page 0.00).  Live
# 4K clone 12-05: that circle passed at pixel 0.916 only, and the same frame
# 10-15 % darker or brighter fell to 0.885-0.896 (shape scores unchanged).
# The pixel score is an absolute difference: a dimmer or brighter screen, or
# the blurred field behind the page, lowers it while the shape still matches.
# Grey unopened circles have no gold ring (0.00), so they stay refused.
TELEPORT_CIRCLE_GOLD_MIN_PIXEL = 0.80
# Gold ring: share of gold pixels (OpenCV HSV hue 12-35, saturation >= 70,
# value >= 110) on the ring 15-32 px from the centre at 1080p.  Activated
# circles on the fixtures 0.13-0.39 (a player's dark ch19 page the lowest);
# an unopened page's best spot 0.00.
TELEPORT_CIRCLE_GOLD_RING_RADII = (15, 32)
TELEPORT_CIRCLE_GOLD_HUE = (12, 35)
TELEPORT_CIRCLE_GOLD_MIN_SATURATION = 70
TELEPORT_CIRCLE_GOLD_MIN_VALUE = 110
TELEPORT_CIRCLE_GOLD_MIN_SHARE = 0.05
# 传送页第一张图没认到可用传送阵时，再隔一小段看几张才判「没有可用的传送阵」：
# 那个判断会让整张卡这周跳过（不回艾琳重来、最后补跑也跳过），只凭一张画面
# 太冒险，例如刚好截在传送页淡入的一瞬间（审查 2026-12-06）。
TELEPORT_CIRCLE_RECHECK_FRAMES = 2
TELEPORT_CIRCLE_RECHECK_GAP_SECONDS = 0.4
TELEPORT_MAP_SKILL_TEMPLATE = TemplateSpec(
    "传送阵地图传送技能",
    "image/green/TpSkillMapGE.png",
    0.95,
    min_pixel_score=0.90,
    minimum_safe_threshold=0.95,
    min_zncc_score=0.85,
)
OVERLAP_ARROW_TEMPLATE = TemplateSpec(
    "传送阵重叠箭头",
    "image/green/map_tcArrowGE.png",
    0.72,
)
AREA_MAP_BACK_TEMPLATE = TemplateSpec(
    "传送阵地图返回",
    "image/green/BackButGe.png",
    0.88,
    relative_roi=(0.03, 0.0, 0.13, 0.12),
    scale_ratios=(0.70, 0.75, 0.80),
    min_pixel_score=0.85,
    minimum_safe_threshold=0.88,
)
AREA_MAP_SCAN_LIMIT = 24
# Where the area map draws the floor and its exit labels (header and footer
# left out), and the exit icon's offsets under a label (1080p; live 2K
# 2026-09-30: label centre y 675, its green house icon y 694).
AREA_MAP_EXIT_LABEL_RELATIVE_ROI = (0.10, 0.10, 0.90, 0.86)
AREA_MAP_EXIT_ICON_OFFSETS = (18, 0, 30)
# Rows of the small list an area-map spot opens when several things stand
# there (event cards, live 4K 2026-10-09: 战斗区 / 旅馆 / 艾琳); the walk
# banner then reads "自动移动中：战斗区" / "自动移动中：安全区".
EXIT_PICKER_BATTLE = "战斗区"
EXIT_PICKER_SAFE = "安全区"
# A field battle's result buttons (as DoomBookTask): 离开 bottom right.
BATTLE_RESULT_BUTTONS_RELATIVE_ROI = (1420 / 1920, 980 / 1080, 1860 / 1920, 1040 / 1080)
BATTLE_RESULT_LEAVE_TEXT = "离开"
# One poll reads several OCR boxes; a slow PC got only 1-2 looks in 3 s
# and took a slow page turn for the end of the list.
AREA_MAP_CHANGE_TIMEOUT = 6.0
AREA_MAP_CHANGE_INTERVAL = 0.25
AREA_MAP_CLICK_SETTLE_SECONDS = 0.5
AREA_MAP_TELEPORT_CLUSTER_RADIUS = 24
SANDBOX_MAP_SETTLE_SECONDS = 0.5
SANDBOX_SKILL_GROUP_SWITCH_SETTLE_SECONDS = 0.5
SANDBOX_TELEPORT_SKILL_TIMEOUT = 5.0
SANDBOX_TELEPORT_SKILL_POLL_INTERVAL = 0.25
TELEPORT_INTERACTION_CLICK_DELAY = 0.5
# The hand was pressed once only: a press the game dropped cost the 10 s map
# wait and then the long way round via 狩猎场 (a player 2026-10-11: 「点不到那个
# 手，它就会找快速移动找狩猎场…跑一张图要3分钟左右」).  When the hand is still
# shown on every look for this long after a press, it is pressed once more.
TELEPORT_INTERACTION_RECLICK_AFTER = 1.5
TELEPORT_INTERACTION_PRESSES = 2
TELEPORT_MAP_OPEN_TIMEOUT = 10.0
MAP_PAGE_MODE_STABLE_HITS = 2
# The loading/field wait after it covers the rest (was a flat 4.5 s).
TELEPORT_MAP_TRAVEL_SETTLE_SECONDS = 1.5
# The teleport loading screen is black but for NOW LOADING (95th pct ~0-1).
TELEPORT_LOADING_DARK_P95 = 40
TELEPORT_GENERATION_OCR_TIMEOUT = 8.0
TELEPORT_GENERATION_OCR_INTERVAL = 0.25
TELEPORT_MAP_FIRST_PAGE_LIMIT = AREA_MAP_SCAN_LIMIT
# Pages flipped in one direction while looking for a map by name (chapter 18
# has 10 pages; a flip that changes nothing ends the direction early).
TELEPORT_MAP_SEEK_LIMIT = 12
# A teleport-map page read this close to a map's name (0..1, the name
# compared with the read minus its 安全/战斗 tag) counts as that map's page
# when no map is named cleanly: one wrong character in four is 0.75, the
# town's inn 拉勒凯旅馆 against 拉勒凯镇 is 0.67 (Leo 2026-10-31).
LOOSE_PAGE_NAME_MIN_RATIO = 0.75
# The area map's title row: 「安全 <name> 普通」 / 「战斗Ⅰ <name> 出现暗属性怪物」
# (2K logs 09-29..10-22); the tail after the name is cut before a close read.
AREA_MAP_HEADER_TAIL = re.compile(r"(普通|困难|良好|出现.{0,4}怪物).*$")
# Looks at the area map before a position counts as unknown: an unclear read
# closes the map and opens it once more (remedy 6, bug-prevention.md).
POSITION_MAP_LOOKS = 2
# The 安全/战斗 tag and its Ⅰ/Ⅱ numeral (read as 1-7 or I) before a map name.
MAP_NAME_TAG_PREFIX = re.compile(r"^(安全|战斗)?[ⅠⅡⅢⅣⅤⅥⅦⅰⅱⅲiIＩ1-7]*")
# Characters that tell one map from its neighbour of the same name: floors
# and numbers (学校1楼/3楼, 第一/第四记忆空间), sides (左侧/右侧回廊).  A loose
# read that differs from a map's name in these is another map (player
# v0.2.29 2026-11-04: 「安全 学校3楼」 taken for 学校1楼).
MAP_NAME_TELLING_CHARS = frozenset("0123456789〇零一二三四五六七八九十左右中前后上下东西南北内外")
# An unresolved page read this close to one of the card's maps (or empty)
# is read again bordered and enlarged at these scales before it counts as
# another page; a clean read of an unrelated page is not.
TELEPORT_MAP_TITLE_REREAD_MIN_RATIO = 0.4
TELEPORT_MAP_TITLE_REREAD_SCALES = (2.0, 3.0)
# Teleport-map page order (left to right) by target key, for cards whose
# pages do not follow ``card.targets`` (safe zone first).  Nightmare Winter's
# safe zone 雷瓦汀据点 is the LAST page, so from it the battle maps are to the
# left (Leo 2026-10-15 「活動卡帶第2的安全區是第三張地圖 要切換的時候螢幕不要再點
# 右邊箭頭了」; live 2K 2026-10-15 pressed right twice there for ~20 s).
TELEPORT_PAGE_ORDER: dict[str, tuple[str, ...]] = {
    "Q_ep2": ("battle_area_1", "battle_area_2", "main_area"),
}
# Same-page reads showing only the other arrow that make a blind press (the
# arrow was not seen, so its fixed place was pressed) the end of the list.
TELEPORT_PAGE_END_READS = 2
# The field minimap: ⊕ at its lower right when small, ⊖ when enlarged (user
# demo 2026-09-28).  Enlarged, the ✦/◎/💀 panel under it is hidden, so
# trade and collection switch it back to small first.
MINIMAP_SMALL_TEMPLATE = TemplateSpec(
    "小地图(缩小状态)加号",
    "minimap/minimap_plus.png",
    0.85,
    relative_roi=(230 / 1920, 180 / 1080, 350 / 1920, 280 / 1080),
    scale_ratios=(0.95, 1.0, 1.05),
)
MINIMAP_LARGE_TEMPLATE = TemplateSpec(
    "小地图(放大状态)减号",
    "minimap/minimap_minus.png",
    0.85,
    relative_roi=(390 / 1920, 340 / 1080, 510 / 1920, 445 / 1080),
    scale_ratios=(0.95, 1.0, 1.05),
)
MINIMAP_SHRINK_ATTEMPTS = 3
# Walking to a map without a teleport page (chapter 6's 第5层).
WALK_MAP_OPEN_TIMEOUT = 4.0
# After closing the area map: its header must be gone within this long.
FIELD_MAP_CLOSE_TIMEOUT = 3.0
# After clicking an exit spot: the area map closes at once when it reacts.
WALK_CLICK_SETTLE_SECONDS = 2.5
# The exit labels can be missing from the area map for ~2 s just after a
# teleport while its header already reads (ch14 左侧回廊, live 2K
# 2026-09-30: found on the 5th read, 2.2 s); read them again for this long.
WALK_LABEL_READ_TIMEOUT = 5.0
# Exits with a recorded label place (WALK_LABEL_EDGES) fall back to it sooner.
WALK_LABEL_KNOWN_READ_TIMEOUT = 2.5
WALK_LABEL_READ_INTERVAL = 0.4
# A walk that ends on the map it started from (a patrol expelled it, or it
# stopped short) clicks the exit again, once.
WALK_EXIT_ATTEMPTS = 2
# A field patrol caught the game's walk and sent the character back: ch14's
# 光明监视者 flashes "被发现了！！", says "凡入侵者，皆当驱除。", then
# "被光明监视者发现，已遭驱逐。" and the map reloads at its entrance, where the
# walk resumes (live 2K 2026-09-30).
WALK_CAUGHT_KEYWORDS = ("驱逐", "驱除", "被发现")
# The ✕ under "自动移动中" (1080p) stops the game's walk.  Without a walk
# the run button sits there, so it is pressed only in a frame with the banner.
AUTO_MOVE_CANCEL_REFERENCE_POINT = (960, 985)
AUTO_MOVE_CANCEL_ATTEMPTS = 3
# Polls without the banner before a walk counts as over (a frame between the
# banner and a patrol's speech bubble shows neither).
AUTO_MOVE_IDLE_READS = 2
AREA_MAP_REFERENCE_SIZE = FHD_1080.size
AREA_MAP_OPEN_REFERENCE_POINT = (289, 253)
AREA_MAP_OPEN_RELATIVE_POINT = (
    AREA_MAP_OPEN_REFERENCE_POINT[0] / AREA_MAP_REFERENCE_SIZE[0],
    AREA_MAP_OPEN_REFERENCE_POINT[1] / AREA_MAP_REFERENCE_SIZE[1],
)
TELEPORT_MAP_TITLE_OCR_REFERENCE_ROI = (654, 946, 1268, 1021)
TELEPORT_MAP_TITLE_OCR_RELATIVE_ROI = (
    TELEPORT_MAP_TITLE_OCR_REFERENCE_ROI[0] / AREA_MAP_REFERENCE_SIZE[0],
    TELEPORT_MAP_TITLE_OCR_REFERENCE_ROI[1] / AREA_MAP_REFERENCE_SIZE[1],
    TELEPORT_MAP_TITLE_OCR_REFERENCE_ROI[2] / AREA_MAP_REFERENCE_SIZE[0],
    TELEPORT_MAP_TITLE_OCR_REFERENCE_ROI[3] / AREA_MAP_REFERENCE_SIZE[1],
)
TELEPORT_MAP_RETURN_REFERENCE_POINT = (136, 52)
TELEPORT_MAP_RETURN_RELATIVE_POINT = (
    TELEPORT_MAP_RETURN_REFERENCE_POINT[0] / AREA_MAP_REFERENCE_SIZE[0],
    TELEPORT_MAP_RETURN_REFERENCE_POINT[1] / AREA_MAP_REFERENCE_SIZE[1],
)
SANDBOX_LARGE_MAP_RETURN_REFERENCE_POINT = (172, 50)
SANDBOX_LARGE_MAP_RETURN_RELATIVE_POINT = (
    SANDBOX_LARGE_MAP_RETURN_REFERENCE_POINT[0] / AREA_MAP_REFERENCE_SIZE[0],
    SANDBOX_LARGE_MAP_RETURN_REFERENCE_POINT[1] / AREA_MAP_REFERENCE_SIZE[1],
)
AREA_MAP_TELEPORT_BRIGHT_RADIUS_RATIO = 24 / 52
AREA_MAP_TELEPORT_BRIGHT_MINIMUM_GRAY = 200
AREA_MAP_TELEPORT_BRIGHT_MAXIMUM_SPREAD = 35
AREA_MAP_TELEPORT_BRIGHT_NEUTRAL_RATIO = 0.10
FIRST_CARD_INSERT_REGION = (413, 481, 440, 132)
FIRST_CARD_SKIP_TEMPLATE = TemplateSpec(
    "首次卡带跳过",
    "image/UI_Skip.png",
    0.72,
    roi=(915, 9, 265, 68),
)
FIRST_CARD_CONFIRM_REGION = (626, 368, 186, 293)
# A 确认 seen while waiting to enter a card is pressed only when the button
# reads exactly 确认 and the dialog around it names nothing that buys or uses
# something up; such a dialog stops the step instead (review #11).
FIRST_CARD_DIALOG_REGION = (240, 120, 800, 541)
FIRST_CARD_PAID_WORDS = ("购买", "钻石", "鸡尾酒", "消耗", "使用", "付费")
# The story's 「跳过对话」 box (1280x720), whole: its title and question.
STORY_SKIP_BOX_REGION = (333, 80, 614, 547)
FIRST_CARD_PAID_DIALOG_MESSAGE = "进入卡带时出现可能花费资源的确认框，没有按确认"
# The card menu itself never opened (主页 → 最近卡带 → 快速切换).  That is the
# tool's way in failing, not the account missing the card: a 镜中之战 恭喜晋级
# page over the recent cartridge read as 「第1章进不去，可能还没有这张卡带」 and
# the card was never run again (live 4K 2026-12-05, 每周跑图).
QUICK_SWITCH_OPEN_FAILED_MESSAGE = "无法从主页打开快速切换卡带页面"
# The same when 主页 itself could not be reached before it (the 12-05 run's
# second try: 「当前页面没有已确认的安全返回路径」 under that 恭喜晋级 page).
CARD_MENU_HOME_FAILED_PREFIX = "回不到主页，没打开卡带选择页"
