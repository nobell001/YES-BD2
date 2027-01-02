import re
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
from ok.task.exceptions import FinishedException, TaskDisabledException
from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.utils import player_fix
from src.tasks.BaseBD2Task import (
    FIEND_HUNT_REWARD_DISMISS_TEXT,
    FIEND_HUNT_REWARD_TITLE,
    RECENT_CARTRIDGE_SPECIAL_PAGE_MAX_ACTIONS,
    DISMISS_REPRESS_SECONDS,
    BaseBD2Task,
)
from src.tasks.map_trade.models import MatchResult, TemplateSpec
from src.tasks import run_report
from src.utils import game_language, known_popups, relogin_guard, task_vision
from src.utils.calibration import FHD_1080, HD_720, QHD_1440
from src.utils.chinese import to_simplified
from src.utils.cartridge_collection import (
    BATTLE_ROW_PATTERNS,
    COLLECTION_KEY,
    COLLECTION_SCROLL_NOTCHES,
    COLLECTION_SCROLL_POINT,
    COLLECTION_SCROLLS_DOWN,
    COLLECTION_SCROLLS_UP,
    COLLECTION_TITLE_PATTERNS,
    COLLECTION_TITLE_ROI,
    HOME_CARTRIDGE_MACHINE_ATTEMPTS,
    HOME_CARTRIDGE_MACHINE_POINT,
    HOME_KEYCAP_P_ROI,
    HOME_KEYCAP_READS,
    HOME_KEYCAP_STEADY_FRAMES,
    RowHeader,
    find_row_header,
    headers_agree,
    row_card_point,
)
from src.utils.cartridge_quick_switch import (
    BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
    BATTLE_GAMEPLAY_CATEGORY_LABEL,
    BATTLE_GAMEPLAY_CATEGORY_OCR_ROI,
    GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO,
    QUICK_SWITCH_SEARCH_REGIONS,
    QUICK_SWITCH_STABLE_FRAMES,
    RECENT_CATEGORY_LABEL,
    STORY_CATEGORY_LABEL,
    lit_tab_ratio,
    complete_tab_names,
    page_names_read,
)
from src.utils.colour_rules import switch_knob_side, switch_yellow_ratio
from src.utils.free_switch import ensure_free_switch_on
from src.utils.home_confirmation import (
    HOME_DIMMED_P95_THRESHOLD_DEFAULT,
    HOME_GACHA_OCR_REFERENCE_ROI,
    HOME_LEFT_COLUMN_OCR_REFERENCE_ROI,
    HOME_LEFT_COLUMN_REQUIRED_HITS,
    home_confirmation_passes,
    home_gacha_ocr_with_fallback,
    home_left_column_brightness,
    home_left_column_hits,
)
from src.utils.image_utils import (
    reference_roi_frame,
    stabilize_template_match,
)
from src.utils.ocr_utils import keyword_read, normalize_ocr_text
from src.utils.pvp_repeat import (
    HOME_RECENT_LOGO_ROI,
    INTERRUPT_QUESTION,
    MODE_ARENA,
    MODE_PVP,
    RUNNING,
    RepeatState,
    background_row_read,
    has_repeat_word,
    home_state,
    icon_mode,
    icon_press_point,
    interrupt_cancel_box,
    interrupt_mode,
    interrupt_read,
    started_toast_read,
    wait_icon_turn,
)
from src.utils.pvp_dialog import (
    MULTIPLIER_RANGE,
    adjust_step,
    multiplier_plan,
    multiplier_presses,
    step_moves,
    parse_battle_count,
    free_cocktails_problem,
    parse_free_cocktails,
    parse_multiplier,
    parse_start_cost,
)
from src.utils.stage_walk import (
    NUDGE_SEQUENCE,
    OPPOSITE_KEYS,
    STAGE_HIDDEN_NEAR,
    STAGE_JUMP_LIMIT,
    STAGE_NO_PROGRESS_STEPS,
    STAGE_PROGRESS_PIXELS,
    STAGE_RESETS_PER_WALK,
    STAGE_TARGET,
    VIEW_MOVED_PIXELS,
    WalkStep,
    beside_the_floor,
    describe_stages,
    find_stages,
    pick_stage,
    plan_move,
    plan_step,
    predict_after_move,
    predict_after_step,
    MARKER_MATCH_PIXELS,
    STAGE_MARKER_TARGET,
    find_stage_marker,
    floor_direction,
    scene_offset,
    search_point,
    stage_from_marker,
    sure_stage,
    view_shift,
)
from src.utils.wait_limits import (
    LOADING_MAX_SECONDS,
    STUCK_SECONDS,
    ProgressWait,
    StillTimer,
    capped,
    is_loading_dark,
    load_wait,
    scene,
    scene_at_press,
    only_flickers,
    scene_moved,
)
from src.utils import ocr_size
from src.utils.frozen_screen import FrozenScreen, watch_over_again
from src.utils.stop_exc import reraise_if_stopping

REFERENCE_WIDTH = FHD_1080.width
REFERENCE_HEIGHT = FHD_1080.height
HD720_REFERENCE_WIDTH = HD_720.width
HD720_REFERENCE_HEIGHT = HD_720.height
ENTRY_REFERENCE_WIDTH = QHD_1440.width
ENTRY_REFERENCE_HEIGHT = QHD_1440.height
# 参考系约定：*_SCREEN_* 常量与 *_CLICK_REFERENCE 由 _click_screen_reference /
# _screen_reference_* 按 2560×1440（QHD_1440）归一；带 OCR_REFERENCE_ROI 且经
# _mf_roi 消费的常量是 1280×720（HD_720）参考；其余 *_REFERENCE_* 为 1920×1080。
# 2026-12-05 game update (背景模式): the dialog grew; 「仅使用免费鲜血鸡尾酒」
# moved up to the title row (top right) and its old place (y 557) is now the
# 战斗自动跳过 switch, with the new 背景模式 row under it.  Measured on Leo's
# 4K 繁中 screenshot (3840×2160) of 2026-12-05, here in 2560×1440.
FREE_AP_SWITCH_SCREEN_ROI = (1680, 335, 120, 55)  # 2560×1440 参考
# The 背景模式 switch, same column, its own row.
PVP_BACKGROUND_SWITCH_SCREEN_ROI = (1680, 652, 120, 55)  # 2560×1440 参考
PVP_BACKGROUND_SWITCH_SCREEN_POINT = (1736, 680)  # 2560×1440 参考
# The row's label 「背景模式」 and its 说明 (1920×1080 参考): the switch is
# only pressed when this row is read here, never blind.
PVP_BACKGROUND_ROW_REFERENCE_ROI = (580, 475, 680, 100)
PVP_RESULT_SCREEN_ROI = (932, 368, 699, 704)  # 2560×1440 参考
PVP_RESULT_CLOSE_SCREEN_POINT = (1585, 410)  # 2560×1440 参考
PVP_FAILURE_LEAVE_REFERENCE_ROI = (696, 952, 535, 87)  # 1920×1080 参考
PVP_SUCCESS_LEAVE_REFERENCE_ROI = (1594, 987, 240, 66)  # 1920×1080 参考
# The PVP hub uses the same top-right sandbox home entry as the validated
# chapter-sandbox calibration.  The old (100, 54) point hovered the applied-
# effects status icon instead of leaving the hub.
PVP_BACK_HOME_REFERENCE_POINT = (1797, 63)  # 1920×1080 参考
# Top-left back arrow of the pre-battle stage screen (same as every page's).
PVP_STAGE_BACK_REFERENCE_POINT = (150, 50)
# Card 1 of the quick bar (40 px higher since 2026-12-03).
PVP_CARTRIDGE_SLOT_POINT = (152 / REFERENCE_WIDTH, 930 / REFERENCE_HEIGHT)
PVP_AUTO_BATTLE_SCREEN_ROI = (1470, 910, 170, 150)
# 「Repeat Battle」 is wider than 自动战斗 (x 1451..1588; 「Rotate」 ends 1433).
PVP_AUTO_BATTLE_SCREEN_ROI_EN = (1438, 910, 202, 150)
# Reference ROI for the multiplier value in the main auto-battle popup. The value
# sits directly left of the settings gear (reference x ≈ 868 at 1280x720); the ROI
# must exclude the gear, otherwise the OCR det box merges it into the value and the
# anchored ^N$ match fails on artifacts such as "1倍a".
PVP_MULTIPLIER_OCR_REFERENCE_ROI = (800, 213, 65, 33)  # 1280×720 参考
# When that box reads no N倍, it is read once more with room around it (a
# player's PC, v0.1.21 2026-10-11: 「-」 while 40倍 showed).  It grows left,
# up and down only, so the gear stays out (left, top, right, bottom).
PVP_MULTIPLIER_WIDER_GROW = (40, 20, 0, 20)  # 1920×1080 参考
# The same second look for the setting dialog's 「🍷N倍」 (a player's PC,
# v0.2.12 2026-10-25: 1倍 showed, three reads missed it, 未能开始战斗).
# Sideways and down only: the MIN / -5 / +5 / MAX row sits right above, and
# a 「+5」 read without its sign would pass for 5.
PVP_SETTING_VALUE_WIDER_GROW = (60, 0, 60, 15)  # 1920×1080 参考
PVP_AUTO_BATTLE_CLICK_REFERENCE = (2026, 1291)  # 2560×1440 参考
PVP_STAGE_CLICK_REFERENCE_OFFSET = (0, -75)  # 1920×1080 参考位移
PVP_BATTLE_START_SCREEN_POINT = (1389, 1097)  # 2560×1440 参考（2026-12-05 新版）
PVP_FREE_AP_SWITCH_SCREEN_POINT = (1736, 362)  # 2560×1440 参考（2026-12-05 新版）
PVP_FREE_AP_SWITCH_ON_RATIO = 0.05
PVP_FREE_AP_SWITCH_SETTLE_SECONDS = 2.0
# The switch's middle (2560×1440 参考, Leo's 1080p dialog: knob off at x 1721,
# on at 1750; same column in the 2026-12-05 dialog).  The 背景模式 switch sits
# in the same column.
PVP_FREE_AP_SWITCH_MIDDLE_X = 1735
PVP_MULTIPLIER_BUTTON_SCREEN_POINT = (1719, 465)  # 2560×1440 参考
PVP_MULTIPLIER_40_OPTION_SCREEN_POINT = (1584, 715)  # 2560×1440 参考
PVP_MULTIPLIER_1_OPTION_SCREEN_POINT = (980, 712)  # 2560×1440 参考
PVP_MULTIPLIER_CONFIRM_SCREEN_POINT = (1383, 1007)  # 2560×1440 参考
# The setting dialog's own 确认, read around the fixed point (1037, 755 at
# 1080p); the main popup underneath has 取消 and 战斗开始 there, no 确认.
PVP_SETTING_CONFIRM_REFERENCE_ROI = (700, 700, 600, 100)  # 1920×1080 参考
PVP_SETTING_CONFIRM_PATTERNS = [r"^确[认定]$"]
PVP_AUTO_BATTLE_MENU_OCR_REFERENCE_ROI = (327, 165, 417, 156)  # 1280×720 参考
# 「Use Free Blood Cocktail Only」 runs up to its switch.
PVP_AUTO_BATTLE_MENU_OCR_REFERENCE_ROI_EN = (327, 165, 520, 156)  # 1280×720 参考
PVP_BATTLE_ONGOING_OCR_REFERENCE_ROI = (50, 576, 203, 69)  # 1280×720 参考
PVP_MULTIPLIER_SETTING_OCR_REFERENCE_ROI = (451, 101, 379, 184)  # 1280×720 参考
PVP_MULTIPLIER_SETTING_VALUE_OCR_REFERENCE_ROI = (596, 372, 105, 50)  # 1280×720 参考
# The English setting dialog (4K 2026-12-26): its title is wider than the 简中
# one, and its text two lines longer, so MIN/MAX, the value, −/+ and 确认 all
# sit lower.
PVP_MULTIPLIER_SETTING_OCR_REFERENCE_ROI_EN = (400, 160, 480, 50)  # 1280×720 参考
PVP_SETTING_SHIFT_Y_EN = 54  # 1920×1080 参考
PVP_RESULT_BASE_MINUTES = 20.0
# 背景模式 on 主页 (1920×1080 参考, Leo's 4K 繁中 screenshots 2026-12-05): the
# 重复战斗 icon joins the left icon grid (its 「0/3」 sits right at the top of
# the home check's box, so this box starts higher) and the PVP card at the
# bottom right reads 「重复战斗中 0/3」 / 「重复战斗完成 3/3」.
PVP_REPEAT_ICON_REFERENCE_ROI = (110, 135, 450, 190)
PVP_REPEAT_CARD_REFERENCE_ROI = (1630, 935, 200, 60)
# The 一键日常 report row says how far the background battles got (Leo
# 2026-12-05 「報表出來時還沒打完 報表要寫進度」「鏡中之戰 17/20 類似這樣」).
PVP_REPORT_ROW = "自动PVP"
PVP_REPORT_PREFIX = "后台战斗"
# Looking for 主页 with the icon after 开始战斗 (the PVP exit loading only
# stretches it, as for every load).
PVP_BACKGROUND_HOME_SECONDS = STUCK_SECONDS
# Looks at a notice over 主页 (a tap a second) while the 重复战斗 icon is
# waited for after the start.
PVP_START_NOTICE_CLEARS = 8
# Looks for the icon at 主页 (a frame still drawing can miss it), this far apart.
PVP_REPEAT_LOOKS = 2
PVP_REPEAT_LOOK_EVERY = 1.0
# The one icon shows two modes in turns of about 3 s: looks to catch 镜中之战's.
PVP_REPEAT_TURN_LOOKS = 8
PVP_REPEAT_TURN_EVERY = 0.5
PVP_REPEAT_RESULT_SECONDS = 5.0
# The base covers 40 battles (30 s each), scaled by the count actually set;
# one battle used to get only 30 s and a slow one stopped 一键日常 (audit
# 2026-10-09).  That is only the longest a running chain may take: while
# 正在进行 is read or the battle keeps the screen moving it is running, not
# stuck, and the wait goes on until neither is seen for
# PVP_BATTLE_STUCK_SECONDS, up to CAP_FACTOR times the base (Leo 2026-10-14
# 「頂多等8秒到10秒」: a result that does not come was waited for 90 s and
# more, and 正在进行 had to be gone 15 s).
PVP_RESULT_MIN_WAIT_SECONDS = 90.0
PVP_BATTLE_STUCK_SECONDS = STUCK_SECONDS
# A server notice (「当前并非赛季。，error:100019」) freezes the battle screen:
# once the screen has stood still this long, look for one every this often
# instead of waiting out the stuck limit (player report 2026-11-01 23:00).
PVP_SERVER_ERROR_STILL_SECONDS = 2.0
# Season settlement before a battle (繁中 4K, Leo 2026-11-08 Sunday): a press
# on the pre-battle screen opens nothing; the game floats 「賽季結算時無法確認。」
# at the top middle for a moment, and the season box at the top left reads
# 「結束」.  Either one, seen only when the press opened nothing, means the
# season is settling: 镜中之战 is skipped, not failed.  Reference 1920×1080.
PVP_SEASON_SETTLING_TOAST_ROI = (480, 100, 960, 300)
# Leo 2026-12-21 「畫面會寫結算中」: 「结算中」 counts as well as 「赛季结算」.
PVP_SEASON_SETTLING_TOAST_WORDS = ("赛季结算", "结算中")
# The whole season line at the top left of the pre-battle screen.  A running
# season reads 「第168赛季 › 还剩1天」 (简中) / 「賽季169 › 剩下6日」 (繁中);
# while settling the time is gone (#164: 「第168赛季 ›」 alone) or 「结束」.
# (225,20,200,45) cut the line: real OCR read only 「第168」 on #164's frame.
PVP_SEASON_ENDED_ROI = (200, 10, 360, 50)
# First look after 战斗开始 (s).  It was 2 s, and a toast shorter than that
# was never seen (#164: four presses, no cue in any later frame).
PVP_BATTLE_START_FIRST_LOOK = 0.3
PVP_SEASON_ENDED_WORDS = ("结束",)
PVP_SEASON_SETTLING_NOTE = "镜中之战赛季结算中，无法进行镜中之战"
# A press of 战斗开始 that starts nothing while the dialog, its cost and the
# free count stay the same spent nothing: 镜中之战 is skipped, not failed
# (YES-BD2 #164, v0.5.63 4K, Monday 02:18 UTC+8: four presses, no cue; Leo
# 2026-12-21 「無法進行的時候跳過就好 不要算失敗」).
PVP_NOT_STARTED_NOTE = "镜中之战按了「战斗开始」没开打，鸡尾酒没花，先跳过（赛季结算时会这样）"
PVP_SERVER_ERROR_LOOK_EVERY = 2.0
PVP_RESULT_WAIT_CAP_FACTOR = 2.0
# After a timed-out wait, this many result labels read mean the result popup
# is up but misread: its ✕ is pressed before looking for 离开.
PVP_RESULT_PARTIAL_MATCHES = 2
PVP_RESULT_CLOSE_AFTER_SECONDS = 1.5
# 繁中 writes 目前於1次之中進行1次 (no 正在): 2K clone 2026-11-03 the start
# went unseen and waited out the fallback.
PVP_BATTLE_ONGOING_PATTERN = r"正在进行|之中进行"
# Only the cocktail/AP shortage counts; a stray 不足 anywhere on screen
# while the battle starts must not end the run (review 2026-09-26).
PVP_AP_SHORTAGE_PATTERN = r"鸡尾酒.{0,8}不足|AP.{0,4}不足"
# The shortage popup's other button (补充/购买) spends paid resources: only a
# read 取消/关闭 is ever pressed there, never a fixed point.
PVP_AP_SHORTAGE_CLOSE_PATTERNS = [r"^取消$", r"^关闭$"]
PVP_AP_SHORTAGE_CLOSE_ATTEMPTS = 3
PVP_AP_SHORTAGE_VERIFY_SECONDS = 1.0
# After leaving the result, 确认 is pressed only on these rank pages (same
# frame pairing as BaseBD2Task._pvp_special_page_action); any other 确认
# dialog (e.g. a purchase prompt) is left alone.
PVP_RANK_PAGE_TITLES = ("恭喜晋级", "段位下滑")
PVP_SEASON_REWARD_AFTER_CLICK_SECONDS = 3.0
# How long the shelf may stay up after the 镜中之战 card press before the
# press counts as swallowed and is made once more.
PVP_CARD_REPRESS_SECONDS = 2.5
# 竞技场 drops presses more often (player via Leo 2026-10-17 「切换卡带的时候
# 可以点两下」): the card is pressed again up to this many times.
PVP_CARD_REPRESSES = 2
# After a battle the 赛季奖励 page can cover the hub (first hub visit after the
# Monday reset, player report 2026-10-12, v0.1.24): it is tapped away there.
# When its 点击画面即可返回 line is not read, the tap goes to the blank spot
# that line sits on (Leo 「不會點掉就點空白處」).
PVP_REWARD_PAGE_BLANK_REFERENCE_POINT = (1271, 837)
PVP_REWARD_PAGE_MAX_TAPS = 3
# A frame with any of these is a dialog, never a reward page to tap away.
PVP_REWARD_PAGE_BLOCKING_WORDS = ("确认", "确定", "购买", "补充", "取消")
PVP_RANK_PAGE_AFTER_CLICK_SECONDS = 2.0
PVP_AUTO_BATTLE_MENU_VERIFY_SECONDS = 3.5
# BUG-20260906-01：网络波动会整枪吞掉点击，可验证的单发点击统一按该次数
# 做"点击→确认→失败重试"兜底，BUG-20260908-04 起舞台点击同样适用
# （使者不在台上时首击会被当作移动指令）；确认窗口见各调用点。
PVP_CLICK_VERIFY_ATTEMPTS = 3
# 舞台移动方式：鼠标点击舞台（游戏开启点击移动）或 WASD 走到舞台正中（关闭
# 点击移动的玩家，2026-09-26 实测：踩到红色舞台正中即进入战前画面）。
STAGE_MOVE_CLICK = "鼠标点击舞台"
STAGE_MOVE_WASD = "键盘WASD走到舞台"
STAGE_MOVE_OPTIONS = [STAGE_MOVE_CLICK, STAGE_MOVE_WASD]
# Leo 2026-11-06 「點了畫面沒動代表用戶設定錯誤 程式可以自動執行另外一種移動方式
# 且在結算報表提醒」: the chosen way left the screen as it was, the other way got
# there.  Said in the report (镜中之战、末日之书、救赎之塔).
# Only this way round: a game set to click-to-move still takes WASD (Leo
# 2026-11-06 「反過來不用 因為遊戲設定成點擊地板的話 其實是吃的到WASD的」).
MOVE_MODE_NOTES = {
    STAGE_MOVE_WASD: player_fix.mark(
        "点了画面没动，改用 WASD 才走到。移动方式可能设错了，请到「设置 → 移动方式」改成 WASD"
    ),
}


def clicks_moved_nothing(task) -> bool:
    """The screen now is the one seen right before the last click: that click
    did not move the character at all (the game moves by WASD)."""
    before = scene_at_press(task)
    if before is None:
        return False
    try:
        now = scene(task.capture_frame())
        return not scene_moved(before, now) or only_flickers(before, now)
    except Exception:
        reraise_if_stopping()
        return False


def move_mode_note(task, used: str, first_still: bool) -> None:
    """Tell the report the setting looks wrong: the first way did not move the
    screen at all and the other way (``used``) got there."""
    note = MOVE_MODE_NOTES.get(used)
    if not (first_still and note):
        return
    task.log_info(f"{getattr(task, 'name', '') or '任务'}：{note}。")
    try:
        run_report.add_current_note(note)
    except Exception:
        pass


# A stage click that works walks the character: the view moves within the 3 s
# slept after it.  Still the same view this much later: the click did nothing.
# Two such clicks (one may be swallowed) and the keyboard takes over, instead of
# three clicks with 10 s each and a new search between them (YES-BD2 #190: the
# player's game does not walk by clicks, and they stopped it before that).
STAGE_CLICK_STILL_SECONDS = 1.0
STAGE_STILL_CLICKS = 2

STAGE_WALK_MAX_STEPS = 24
# A red patch after which the view stood still this many steps in a row is
# out of reach (2K clone 11-18: the bar's carpet behind the counter).
STAGE_BLOCKED_STEPS = 2
# A red patch left out of the walk is known again within this distance.
STAGE_IGNORE_RADIUS = 90.0
STAGE_WALK_HISTORY = 8
# 定位修正 watched (see _watch_stage_reset): the result words.
STAGE_RESET_BATTLE = "已按，进了战前画面"
STAGE_RESET_MOVED = "已按，角色走了"
STAGE_RESET_STILL = "已按，角色没有动"
STAGE_RESET_SETTLE_SECONDS = 1.5
STAGE_RESET_NO_MOVE_SECONDS = 4.0
# 自动战斗弹窗（1920×1080 参考，2026-09-26 实测）。
PVP_MULTIPLIER_STEP_POINTS = {
    "big_plus": (1034, 534),
    "big_minus": (885, 534),
    "plus": (1242, 637),
    "minus": (677, 637),
}
# 2026-12-05 dialog: the count row moved 12 px down.
PVP_COUNT_MIN_POINT = (694, 648)
PVP_COUNT_STEP_POINTS = {
    "big_plus": (1054, 648),
    "big_minus": (874, 648),
    "plus": (1304, 750),
    "minus": (625, 750),
}
PVP_COUNT_ROI = (700, 665, 530, 55)
# How long a 场数 press may take to change the number before it is pressed again.
PVP_COUNT_CONFIRM_SECONDS = 1.0
PVP_START_BUTTON_ROI = (880, 780, 340, 65)
START_COST_SCALES = (1.0, 2.0, 3.0)  # the start button, read until a cost shows
PVP_FREE_COCKTAIL_ROI = (1560, 30, 330, 60)
PVP_DIALOG_CANCEL_POINT = (803, 823)
# A real promotion flow shows the confirm text while the page is still fading
# in. Waiting for a fresh frame avoids clicking a stale/transient OCR result.
PVP_RANK_CONFIRM_SETTLE_SECONDS = 1.5
# 战斗场数: MAX uses up the day's free cocktails (user, 2026-09-27); a number
# fixes the battle count.  The round cap only guards against a loop.
BATTLE_COUNT_MAX = "MAX"
BATTLE_COUNT_OPTIONS = [BATTLE_COUNT_MAX, *(str(count) for count in range(1, 41))]
PVP_MAX_ROUNDS = 12
# Free Blood Cocktails a day: 倍数 x 场数 never asks for more (Leo 2026-10-05:
# 預設40倍 1場，兩個值相乘不可以超出40，不可以花到付費雞尾酒).
FREE_COCKTAILS_PER_DAY = 40


def capped_battle_count(multiplier: int, count: int) -> int:
    """The set count lowered so 倍数 x 场数 <= 40 (0 = MAX stays MAX)."""
    if count <= 0:
        return count
    return max(1, min(count, FREE_COCKTAILS_PER_DAY // max(1, multiplier)))


def battle_count_setting(value) -> int:
    """0 for MAX, else the chosen count."""
    text = str(value).strip().upper()
    if text in ("", BATTLE_COUNT_MAX, "0"):
        return 0
    try:
        return max(0, int(text))
    except ValueError:
        return 0
PVP_HUB_SPECIAL_PAGE_GRACE_SECONDS = 2.0
# The black loading screen (_wait_out_black_loading): rounds of
# LOADING_MAX_SECONDS, how often one wait sits through one, and how long the
# page gets to show once it is gone.
# One round of 100 s (Leo 2026-12-30; it was two of 45 s).
PVP_BLACK_LOAD_ROUNDS = 1
PVP_BLACK_LOADS_PER_WAIT = 2
PVP_AFTER_LOAD_SECONDS = 3.0
QUICK_SWITCH_PAGE_PATTERNS = (
    RECENT_CATEGORY_LABEL,
    STORY_CATEGORY_LABEL,
    BATTLE_GAMEPLAY_CATEGORY_LABEL,
)
HOME_GACHA_OCR_ROI = HOME_GACHA_OCR_REFERENCE_ROI
PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = PROJECT_ROOT / "recognition-assets" / "template-assets"


def _distance(a, b) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def _keys_text(steps) -> str:
    return "+".join(f"{step.key.upper()}{step.seconds:.2f}" for step in steps)


# A two-key step should move the stage along both axes; one that moved it
# less than this share of the expected way on an axis did not walk diagonally
# (a game that normalises diagonal speed still gives about 0.7).
DIAGONAL_MIN_SHARE = 0.3
# An axis expected to move less than this is not checked: a short press
# barely gets going (2K clone 11-18: S 0.15 s in A0.35+S0.15 moved 9 px of
# 58, and the walk went back to one key although W+A did walk diagonally).
DIAGONAL_CHECK_PIXELS = 70


def _moved_both_ways(before, after, steps) -> bool:
    predicted = predict_after_move(before, steps)
    for axis in (0, 1):
        want = predicted[axis] - before[axis]
        if abs(want) < DIAGONAL_CHECK_PIXELS:
            continue
        got = after[axis] - before[axis]
        if got * want <= 0 or abs(got) < DIAGONAL_MIN_SHARE * abs(want):
            return False
    return True



def season_time_gone(text: str) -> bool:
    """The season line is read but its 「还剩…」/「剩下…」 time is not."""
    return "赛季" in text and "剩" not in text


class PVPTask(BaseBD2Task):
    recover_home_on_failure = True
    start_from_home = True
    frozen_retry = True
    status_keys = [
        "状态",
        "当前阶段",
        "目标倍率",
        "主页抽抽乐 OCR 尝试",
        "主页亮度p95",
        "主页抽抽乐 OCR",
        "快速切换按钮",
        "卡带选择页 OCR",
        "卡带选择页 OCR 命中",
        "战斗玩法游戏卡带 OCR",
        "战斗玩法类别高亮",
        "PVP 箱庭",
        "PVP 入场特殊页面模式",
        "PVP 入场特殊页面 OCR",
        "跟随角色按钮",
        "PVP 舞台",
        "PVP 自动战斗 OCR",
        "PVP 自动战斗点击",
        "PVP 免费AP",
        "PVP 倍率 OCR",
        "PVP 开始战斗 OCR",
        "PVP 战斗中 OCR",
        "PVP 结算 OCR",
        "PVP 结算命中",
        "PVP 离开 OCR",
        "PVP 离开点击",
        "PVP 升降级确认 OCR",
        "PVP 升降级确认",
        "PVP 升降级确认稳定",
        "PVP 返回主页",
        "PVP AP不足 OCR",
        "PVP 服务器提示",
        "匹配错误",
        "Log",
        "Warning",
        "Error",
    ]

    status_key_labels = {
        "快速切换按钮": "快速切换按钮模板",
        "PVP 箱庭": "PVP 箱庭模板",
        "PVP 舞台": "PVP 舞台模板",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "镜中之战"
        self.description = "进行pvp自动战斗。"
        self.icon = FluentIcon.GAME
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True
        self._templates: dict[str, tuple[np.ndarray, np.ndarray | None]] = {}
        self._missing_template_names: set[str] = set()
        self._match_error_names: set[str] = set()
        self._match_pause_until = 0.0
        self.default_config.update(
            {
                "竞技场战斗倍数": 40,
                "加载页面阈值": 0.72,
                "主页压暗阈值": HOME_DIMMED_P95_THRESHOLD_DEFAULT,
                "PVP OCR 阈值": 0.2,
                "主页确认等待秒数": 10.0,
                "快速卡带等待秒数": 10.0,
                "卡带选择页确认等待秒数": 10.0,
                "玩法类别高亮确认秒数": 3.0,
                "玩法类别高亮像素比例": GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO,
                "PVP 入场等待秒数": LOADING_MAX_SECONDS,
                "PVP 菜单等待秒数": STUCK_SECONDS,
                "PVP 战斗开始等待秒数": STUCK_SECONDS,
                "PVP 结算基准等待分钟": PVP_RESULT_BASE_MINUTES,
                "PVP 离开等待秒数": LOADING_MAX_SECONDS,
                "PVP 返回箱庭等待秒数": 10.0,
                "PVP 返回主页等待秒数": STUCK_SECONDS,
                "快速切换按钮阈值": 0.88,
                "PVP 箱庭阈值": 0.78,
                "PVP 舞台阈值": 0.72,
                "舞台移动方式": STAGE_MOVE_CLICK,
                "战斗场数": "1",
                "PVP 定位修正阈值": 0.76,
                "loading 出现等待秒数": 6.0,
                "loading 消失等待秒数": LOADING_MAX_SECONDS,
            }
        )
        self.config_type.update(
            {
                "舞台移动方式": {"type": "drop_down", "options": STAGE_MOVE_OPTIONS},
                "战斗场数": {"type": "drop_down", "options": BATTLE_COUNT_OPTIONS},
            }
        )
        self.config_description.update(
            {
                "竞技场战斗倍数": (
                    "每场战斗消耗的免费鲜血鸡尾酒倍数，1~40（默认 40）。每天有 40 杯免费鸡尾酒，"
                    "倍数 × 场数不会超过 40，例如 10 倍最多 4 场。AP 不足时会临时降到 1。"
                ),
                "战斗场数": (
                    "自动战斗的场数（默认 1）；MAX 用完当天的免费鸡尾酒。倍数 × 场数超过 40 时自动减少场数。开打前会核对"
                    "「战斗开始」上的消耗 = 倍数 × 场数，且不超过顶部免费鸡尾酒数，"
                    "并确认「仅使用免费鲜血鸡尾酒」已开启，否则取消不打。"
                ),
                "舞台移动方式": (
                    "游戏设置为点击移动时选「鼠标点击舞台」；用 WASD 移动的玩家选"
                    "「键盘WASD走到舞台」，脚本会用键盘把角色走到红色舞台正中。"
                ),
                "PVP OCR 阈值": "镜中之战流程 OCR 使用的最低可信度。",
                "PVP 结算基准等待分钟": (
                    "打 40 场的结算等待时间，实际按场数折算（至少 90 秒）；"
                    "读到「正在进行」时继续等。"
                ),
                "PVP 返回箱庭等待秒数": "离开结算后等待回到 PVP 箱庭的最长时间。",
                "PVP 返回主页等待秒数": "从 PVP 箱庭返回主页后的主页确认最长时间。",
                "主页压暗阈值": "主页左列灰度 p99 低于该值视为被公告压暗（0-255）。",
                "快速切换按钮阈值": "识别 QuickSwitchPlayIco.png 快速切换按钮的模板匹配阈值。",
                "卡带选择页确认等待秒数": (
                    "点击快速切换按钮后，等待 OCR 同时识别最近、剧情游戏卡和"
                    "战斗玩法游戏卡带的时限。"
                ),
                "玩法类别高亮像素比例": (
                    "战斗玩法游戏卡带标签确认为高亮状态所需的最低亮色像素占比。"
                ),
            }
        )

    def run(self):
        target_multiplier = self._target_multiplier()
        self.info_set("状态", "镜中之战启动。")
        self.info_set("目标倍率", target_multiplier)
        self.log_info(f"镜中之战：目标倍率 {target_multiplier}。")
        # Battles this tool started and has not seen finished yet: known as
        # 镜中之战 even when 主页's recent card shows something else by now.
        self._own_battles = (
            getattr(self, "_background_battles", None) if getattr(self, "background_pending", False) else None
        )
        self.background_pending = False
        self._background_on = False
        self._repeat_seen = None
        self._repeat_total_seen = None
        self._clicks_dont_walk = False
        self._other_repeat = None
        self._repeat_dialog_mode = None

        if self._repeat_before_start():
            return True

        if not self._ensure_pvp_hub():
            if self._repeat_dialog_mode is not None:
                return self._stopped_by_repeat_dialog()
            self.info_set("状态", "镜中之战失败：未能进入 PVP 箱庭。")
            return False

        current_multiplier = target_multiplier
        self._battle_count_override = None
        self._server_error_note = ""
        max_rounds = PVP_MAX_ROUNDS
        for round_index in range(1, max_rounds + 1):
            self.info_set("当前阶段", f"第 {round_index} 轮")
            start_state = self._start_auto_battle(current_multiplier)
            if start_state == "free_short" and current_multiplier != 1:
                # Leo 2026-09-29: cocktails short of the multiplier -> fight
                # one battle at 1x with what is left.
                self.log_info(
                    f"镜中之战：免费鸡尾酒不够 {current_multiplier} 倍，改用 1 倍打 1 场。"
                )
                current_multiplier = 1
                self._battle_count_override = 1
                self.info_set("目标倍率", current_multiplier)
                continue
            if start_state in ("free_short", "free_empty"):
                self.info_set("状态", "免费鸡尾酒已用完。")
                self.log_completion("镜中之战：今日免费鸡尾酒已用完，流程结束。")
                # Cancelling leaves the pre-battle stage screen: its back
                # arrow returns to the hub (live 2026-09-29).
                self._click_reference(*PVP_STAGE_BACK_REFERENCE_POINT, after_sleep=1.0)  # 不用确认：下面等箱庭，没回到箱庭就按 H 回主页
                # Leo 2026-10-05: going back can bring up the rank-down page
                # (段位下滑) here too; it sat on it until he moved the mouse.
                # Confirm it the same way as after a battle.
                self._ensure_pvp_hub_after_leave()
                return self._return_home_from_pvp_hub()
            if start_state == "season_settling":
                return self._leave_season_settling()
            if start_state == "not_started":
                return self._leave_season_settling(PVP_NOT_STARTED_NOTE)
            if start_state in ("ap_depleted", "ap_shortage"):
                # Close the popup before any further stage click or return.
                if not self._close_ap_shortage_popup():
                    self.info_set("状态", "镜中之战失败：AP 不足弹窗未能关闭。")
                    return False
                self._close_auto_battle_dialogs()
            if start_state == "ap_depleted":
                self.info_set("状态", "免费 AP 已耗尽。")
                self.log_completion("镜中之战：免费 AP 已耗尽，流程结束。")
                return True
            if start_state == "ap_shortage":
                if current_multiplier != 1:
                    self.log_info("镜中之战：当前倍率 AP 不足，降到 1 倍打 1 场。")
                    current_multiplier = 1
                    self._battle_count_override = 1
                    self.info_set("目标倍率", current_multiplier)
                    continue
                self.info_set("状态", "1 倍仍 AP 不足。")
                self.log_completion("镜中之战：1 倍 AP 仍不足，流程结束。")
                return True
            if start_state == "started" and self._background_on:
                # The press was confirmed some other way (the dialog gone):
                # 背景模式 goes back to 主页, a battle in front shows 正在进行.
                if self._background_home_seen():
                    start_state = "background"
            if start_state == "background":
                return self._background_started(current_multiplier)
            if start_state == "repeat_dialog":
                return self._stopped_by_repeat_dialog()
            if start_state != "started":
                if self._close_server_error() is not None:
                    return self._leave_after_server_error()
                self.info_set("状态", "镜中之战失败：未能开始战斗。")
                return False

            if not self._wait_result_and_leave(current_multiplier):
                if getattr(self, "_server_error_note", ""):
                    return self._leave_after_server_error()
                self.info_set("状态", "战斗结算或离开失败。")
                return False

            self.info_set("状态", "镜中之战完成并返回主页。")
            self.log_completion("镜中之战：自动战斗完成并返回主页。")
            return True

        self.info_set("状态", "达到最多战斗轮次。")
        self.log_completion(f"镜中之战：达到最多战斗轮次 {max_rounds}，停止。")
        return True

    def _ensure_pvp_hub(self) -> bool:
        self.info_set("当前阶段", "确认镜中之战")
        # 主页 looks nothing like the hub: once 主页 is read, go in through
        # 游戏卡珍藏集 and never ask the medal (player 2026-10-12: a bright
        # 主页 skin passed as the medal, and the stage was searched on 主页).
        if self._home_confirmation_signals(self.capture_frame())[0]:
            return self._enter_pvp_from_home()
        if self._wait_for_template(
            PVP_MEDALS_TEMPLATE,
            timeout=2.0,
            name="PVP 箱庭",
        ):
            self._clear_pvp_hub_notice_if_present()
            return True

        return self._enter_pvp_from_home()

    def _enter_pvp_from_home(self) -> bool:
        """主页 → cartridge machine (P) → 游戏卡珍藏集 → 战斗玩法's first card.

        Never through 返回战场; see ``src/utils/cartridge_collection.py``.
        """
        if not self._open_cartridge_collection():
            self.log_info("镜中之战：未能从主页打开游戏卡珍藏集。")
            return False

        self.info_set("当前阶段", "找战斗玩法游戏卡带")
        point = self._find_collection_row_card(BATTLE_ROW_PATTERNS)
        if point is None:
            self.log_info(
                "镜中之战：游戏卡珍藏集里没认出「战斗玩法游戏卡带」那一排，没有点卡带。"
            )
            self._save_flow_diagnostic("pvp_collection_row_missing")
            return False

        self.info_set("当前阶段", "点击镜中之战卡带")
        self._click_reference(*point, after_sleep=0.0)  # 不用确认：下面还停在珍藏集就再点
        # A press the game swallowed leaves the shelf up (player 2026-10-13,
        # v0.1.30: 30 s on 游戏卡珍藏集 after one press): press again.
        for _repress in range(PVP_CARD_REPRESSES):
            if not self._collection_still_shows(PVP_CARD_REPRESS_SECONDS):
                break
            self.log_info("镜中之战：点了镜中之战卡带还停在游戏卡珍藏集，再点一次。")
            self._click_reference(*point, after_sleep=0.0)  # 不用确认：下面还停在珍藏集就再点
        if self._wait_for_pvp_hub_after_cart(
            timeout=self._load_seconds("PVP 入场等待秒数"),
        ):
            self._clear_pvp_hub_notice_if_present()
            return True

        return False

    def _open_cartridge_collection(self) -> bool:
        """Press 主页's cartridge machine by its place and confirm 游戏卡珍藏集.

        A press the game swallowed is tried once more, only after 主页 is
        confirmed again; when both clicks were swallowed the game's own P
        key is the last try (Leo 2026-10-13 「p如果還沒按到 也可以點快捷鍵」).
        Anything else on screen stops here.
        """
        for attempt in range(1, HOME_CARTRIDGE_MACHINE_ATTEMPTS + 1):
            if not self._wait_for_cartridge_home():
                break
            self._sleep_after_recognition()
            if self._home_machine_keycaps_steady():
                self.info_set("当前阶段", "点击主页卡带机（P）")
            else:
                # Leo: 「如果識別不穩時 也可以按畫面上固定位置右下角那一大塊」.
                self.info_set("当前阶段", "卡带机按键没认稳，按右下角固定位置")
                self.log_info("镜中之战：主页卡带机的 P 按键没连续认到，改按右下角卡带机的固定位置。")
            self._click_reference(*HOME_CARTRIDGE_MACHINE_POINT, after_sleep=0.0)  # 不用确认：循环两次，没反应改按 P
            if self._wait_for_collection_page():
                return True
            self.log_info(f"镜中之战：第{attempt}次点击主页卡带机（P）后没看到游戏卡珍藏集。")
        else:
            if self._wait_for_cartridge_home():
                self.info_set("当前阶段", "点了卡带机没反应，按快捷键 P")
                self.log_info("镜中之战：点了两次主页卡带机都没反应，改按快捷键 P。")
                if self.tap_key(COLLECTION_KEY) and self._wait_for_collection_page():
                    return True
                self.log_info("镜中之战：按了快捷键 P 也没看到游戏卡珍藏集。")
        self._save_flow_diagnostic("cartridge_collection_failed")
        return False

    def _home_machine_keycaps_steady(self) -> bool:
        """主页's P key cap under the cartridge machine on two frames in a row.

        Only the key cap is read, never the card art inside the machine,
        which follows the recent card.  F (返回战场) is not a cue: Leo 10-11
        「認p就好 f上面是直接返回卡帶」.
        """
        steady = 0
        for _read in range(HOME_KEYCAP_READS):
            p_cap = self._match(self.capture_frame(), HOME_KEYCAP_P_TEMPLATE)
            self.info_set("主页卡带机按键", f"P {p_cap.score:.2f}")
            steady = steady + 1 if self._passes(p_cap, HOME_KEYCAP_P_TEMPLATE) else 0
            if steady >= HOME_KEYCAP_STEADY_FRAMES:
                return True
            self.sleep(0.2)
        return False

    def _collection_still_shows(self, seconds: float, interval: float = 0.5) -> bool:
        """游戏卡珍藏集's title on every read for ``seconds``; False at the
        first read without it (the card is loading)."""
        end_at = monotonic() + max(0.0, seconds)
        while True:
            text = self._ocr_text(
                self.capture_frame(), name="游戏卡珍藏集", roi=COLLECTION_TITLE_ROI
            )
            if not self._matches_any(text, list(COLLECTION_TITLE_PATTERNS)):
                return False
            if monotonic() >= end_at:
                return True
            self.sleep(interval)

    def _wait_for_collection_page(self, interval: float = 0.5) -> bool:
        """Two reads in a row of the 游戏卡珍藏集 title."""
        self.info_set("当前阶段", "确认游戏卡珍藏集")
        end_at = monotonic() + float(self.config.get("卡带选择页确认等待秒数", 10.0))
        hits = 0
        last_text = ""
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            text = self._ocr_text(
                self.capture_frame(), name="游戏卡珍藏集", roi=COLLECTION_TITLE_ROI
            )
            last_text = text or last_text
            self.info_set("游戏卡珍藏集 OCR", text or "-")
            hits = hits + 1 if self._matches_any(text, list(COLLECTION_TITLE_PATTERNS)) else 0
            if hits >= 2:
                return True
            self.sleep(interval)
        self.log_info(f"镜中之战：没确认游戏卡珍藏集，OCR={last_text or '-'}。")
        return False

    def _find_collection_row_card(self, patterns) -> tuple[int, int] | None:
        """The first card of the row headed by ``patterns`` (1080p reference).

        The shelf may open scrolled to the recent card, so it is scrolled up,
        then down, until the header reads the same twice and its cards show.
        """
        steps = [None]
        steps += [COLLECTION_SCROLL_NOTCHES] * COLLECTION_SCROLLS_UP
        steps += [-COLLECTION_SCROLL_NOTCHES] * COLLECTION_SCROLLS_DOWN
        for step in steps:
            if step is not None:
                self.info_set("当前阶段", "滚动游戏卡珍藏集")
                self.scroll_client(COLLECTION_SCROLL_POINT, step, after_sleep=0.6)
            header = self._read_row_header(patterns)
            if header is None:
                continue
            point = row_card_point(header)
            if point is None:
                # The header sits at the bottom edge: bring its cards up.
                self.scroll_client(
                    COLLECTION_SCROLL_POINT, -COLLECTION_SCROLL_NOTCHES, after_sleep=0.6
                )
                header = self._read_row_header(patterns)
                point = row_card_point(header) if header is not None else None
            if point is not None:
                self.info_set("战斗玩法卡带位置", f"({point[0]},{point[1]})")
                return point
        return None

    def _read_row_header(self, patterns) -> RowHeader | None:
        """A row header seen at the same place on two frames (a slow PC gets
        one more second for the first read)."""
        first = None
        for wait in (0.0, 1.0):
            self.sleep(wait)
            first = self._row_header_in_frame(patterns)
            if first is not None:
                break
        if first is None:
            return None
        self.sleep(0.3)
        second = self._row_header_in_frame(patterns)
        if second is None or not headers_agree(first, second):
            return None
        return second

    def _row_header_in_frame(self, patterns) -> RowHeader | None:
        frame = self.capture_frame()
        boxes = self._ocr_boxes(frame, name="游戏卡珍藏集")
        height, width = frame.shape[:2]
        return find_row_header(boxes, patterns, (width, height))

    def _wait_for_battle_gameplay_category(self, interval: float = 0.5) -> bool:
        end_at = monotonic() + float(self.config.get("玩法类别高亮确认秒数", 3.0))
        last_text = ""
        last_highlight_ratio = 0.0
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            text = self._ocr_text(
                frame,
                name="战斗玩法游戏卡带",
                roi=BATTLE_GAMEPLAY_CATEGORY_OCR_ROI,
            )
            last_text = text or last_text
            last_highlight_ratio = lit_tab_ratio(
                frame,
                BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION,
            )
            self.info_set("战斗玩法游戏卡带 OCR", text or "-")
            self.info_set("战斗玩法类别高亮", f"{last_highlight_ratio:.3f}")
            if (
                self._matches_any(text, [BATTLE_GAMEPLAY_CATEGORY_LABEL])
                and last_highlight_ratio
                >= float(
                    self.config.get(
                        "玩法类别高亮像素比例",
                        GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO,
                    )
                )
            ):
                return True
            self.sleep(interval)

        self.log_info(
            "镜中之战：未确认战斗玩法游戏卡带类别高亮，"
            f"highlight={last_highlight_ratio:.3f}, OCR={last_text or '-'}。"
        )
        return False

    def _quick_switch_still_shows(self, highlighted: bool, seconds: float) -> bool:
        """Re-click guard: every frame for ``seconds`` (two at least) must still
        show the battle category label with the given highlight state."""
        end_at = monotonic() + max(0.0, seconds)
        reads = 0
        threshold = float(
            self.config.get("玩法类别高亮像素比例", GAMEPLAY_CATEGORY_HIGHLIGHT_MIN_RATIO)
        )
        while True:
            frame = self.capture_frame()
            text = self._ocr_text(
                frame, name="战斗玩法游戏卡带", roi=BATTLE_GAMEPLAY_CATEGORY_OCR_ROI
            )
            ratio = lit_tab_ratio(frame, BATTLE_GAMEPLAY_CATEGORY_HIGHLIGHT_REGION)
            if not self._matches_any(text, [BATTLE_GAMEPLAY_CATEGORY_LABEL]):
                return False
            if (ratio >= threshold) != highlighted:
                return False
            reads += 1
            if reads >= 2 and monotonic() >= end_at:
                return True
            self.sleep(0.5)

    def _wait_for_quick_switch_page(self, interval: float = 0.5) -> bool:
        self.info_set("当前阶段", "确认卡带选择页")
        end_at = monotonic() + float(self.config.get("卡带选择页确认等待秒数", 10.0))
        last_text = ""
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            text = self._ocr_text(frame, name="卡带选择页")
            last_text = text or last_text
            normalized = self._normalize_text(text)
            match_count = sum(
                keyword_read(self._normalize_text(pattern), normalized)
                for pattern in QUICK_SWITCH_PAGE_PATTERNS
            )
            self.info_set("卡带选择页 OCR", text or "-")
            self.info_set(
                "卡带选择页 OCR 命中",
                f"{match_count}/{len(QUICK_SWITCH_PAGE_PATTERNS)}",
            )
            if match_count == len(QUICK_SWITCH_PAGE_PATTERNS) or page_names_read(normalized):
                return True
            self.sleep(interval)

        self.info_set("卡带选择页 OCR", last_text or "-")
        self.log_info(
            "镜中之战：点击快速切换按钮后未确认卡带选择页，"
            f"OCR={last_text or '-'}。"
        )
        return False

    def _wait_for_cartridge_home(self, interval: float = 0.35) -> bool:
        self.info_set("当前阶段", "确认主页")
        # Home may still be loading (back from PVP or a field): a load wait
        # (Leo 2026-10-15 「你單純等載入怎麼可以改成只等10秒」).
        wait = load_wait(
            monotonic(), float(self.config.get("主页确认等待秒数", 10.0)), before=scene_at_press(self)
        )
        last_left_hits = 0
        last_p95 = 0.0
        last_gacha_text = ""
        while True:
            frame = self.capture_frame()
            if is_loading_dark(frame):
                if wait.over(frame, monotonic(), loading=True):
                    break
                self.sleep(interval)
                continue
            home_ok, last_left_hits, last_p95, gacha_text = (
                self._home_confirmation_signals(frame)
            )
            last_gacha_text = gacha_text or last_gacha_text
            self.info_set(
                "主页左列关键词",
                f"{last_left_hits}/{HOME_LEFT_COLUMN_REQUIRED_HITS}",
            )
            self.info_set(
                "主页亮度p95",
                f"{last_p95:.0f}/{self._home_p95_threshold():.0f}",
            )
            self.info_set("主页抽抽乐 OCR", gacha_text or "-")
            if home_ok:
                return True
            self.clear_temporary_home_announcement_if_needed(
                left_hits=last_left_hits,
                required_left_hits=HOME_LEFT_COLUMN_REQUIRED_HITS,
                brightness=last_p95,
                brightness_threshold=self._home_p95_threshold(),
                gacha_ocr_text=gacha_text,
                context="镜中之战确认主页",
            )
            if wait.over(frame, monotonic()):
                break
            self.sleep(interval)

        self.log_info(
            "镜中之战：未联合确认左列关键词、亮度和抽抽乐文字，"
            f"left={last_left_hits}/{HOME_LEFT_COLUMN_REQUIRED_HITS}, "
            f"p95={last_p95:.0f}, ocr={last_gacha_text or '-'}。"
        )
        return False

    def _wait_for_pvp_hub_after_cart(
        self,
        timeout: float,
        interval: float = 0.5,
    ) -> bool:
        """Handle every PVP entry special page before accepting the PVP hub.

        The PVP field comes after a loading screen: a load wait (Leo
        2026-10-15 「你單純等載入怎麼可以改成只等10秒」), see load_wait."""
        wait = load_wait(monotonic(), timeout, before=scene_at_press(self))
        handled: set[str] = set()
        # Each page is pressed twice at most: the second is the remedy for a
        # press the game dropped (Leo 2026-11-02 「說了10次以上」).
        presses: dict[str, int] = {}
        pressed_at: dict[str, float] = {}
        action_count = 0
        last_text = ""
        last_hub_score = -1.0
        hub_candidate_at: float | None = None
        # The season reward page blocks the hub on whatever day a player first
        # enters PVP after the reset, so its strict pair is dismissed any day.
        allow_season_reward = True
        self.info_set("PVP 入场特殊页面模式", "赛季奖励、魔兽奖励及升降级")

        while True:
            now = monotonic()
            frame = self.capture_frame()
            if wait.over(frame, now, loading=is_loading_dark(frame)):
                break
            boxes = self._pvp_special_page_ocr_boxes(
                frame,
                name="PVP 入场特殊页面",
            )
            if self._cancel_repeat_dialog(frame, boxes):
                return False
            text, action_name, target_box = self._pvp_special_page_action(
                boxes,
                allow_season_reward=allow_season_reward,
            )
            last_text = text or last_text
            self.info_set("PVP 入场特殊页面 OCR", text or "-")
            if action_name:
                hub_candidate_at = None
                if (
                    (
                        action_name not in presses
                        or (
                            presses[action_name] < 2
                            and now - pressed_at[action_name] >= DISMISS_REPRESS_SECONDS
                        )
                    )
                    and target_box is not None
                    and action_count < RECENT_CARTRIDGE_SPECIAL_PAGE_MAX_ACTIONS
                ):
                    point = self._ocr_box_center(target_box)
                    if point is not None:
                        frame_height, frame_width = frame.shape[:2]
                        self.info_set("当前阶段", f"处理 PVP 入场{action_name}")
                        after_sleep = (
                            PVP_SEASON_REWARD_AFTER_CLICK_SECONDS
                            if action_name in ("赛季奖励", FIEND_HUNT_REWARD_TITLE)
                            else PVP_RANK_PAGE_AFTER_CLICK_SECONDS
                        )
                        if presses.get(action_name):
                            # press_dismiss waits out the page's fade first.
                            self.info_set("PVP 入场特殊页面", f"{action_name}点了还在，再点一次")
                        if self.press_dismiss(  # 不用确认：页面还在会再点一次（最多两次）
                            max(0.0, min(1.0, point[0] / max(1, frame_width))),
                            max(0.0, min(1.0, point[1] / max(1, frame_height))),
                            after_sleep,
                            action_name,
                        ):
                            handled.add(action_name)
                            presses[action_name] = presses.get(action_name, 0) + 1
                            pressed_at[action_name] = now
                            action_count += 1
                        continue
                # The hub artwork can remain visible behind these overlays. Never
                # accept its template from a frame that contains a special page.
                self.sleep(interval)
                continue

            self.info_set("当前阶段", "确认 PVP 箱庭")
            hub = self._match(frame, PVP_MEDALS_TEMPLATE)
            last_hub_score = hub.score
            self.info_set("PVP 箱庭", f"{hub.score:.3f}")
            if self._passes(hub, PVP_MEDALS_TEMPLATE):
                if hub_candidate_at is None:
                    hub_candidate_at = now
                stable_seconds = now - hub_candidate_at
                self.info_set(
                    "当前阶段",
                    (
                        "确认 PVP 箱庭并观察特殊页面 "
                        f"{stable_seconds:.1f}/{PVP_HUB_SPECIAL_PAGE_GRACE_SECONDS:.1f}秒"
                    ),
                )
                if stable_seconds >= PVP_HUB_SPECIAL_PAGE_GRACE_SECONDS:
                    return True
            else:
                hub_candidate_at = None

            self.sleep(interval)

        self.info_set("PVP 入场特殊页面 OCR", last_text or "-")
        self.info_set("PVP 箱庭", f"{last_hub_score:.3f}")
        self.log_info(
            "镜中之战：点击 PVP 卡带后未确认进入 PVP 箱庭，"
            f"hub={last_hub_score:.3f}, special_page_ocr={last_text or '-'}, "
            f"handled={','.join(sorted(handled)) or '-'}。"
        )
        self._save_flow_diagnostic("pvp_hub_entry_failed")
        return False

    def _clear_pvp_hub_notice_if_present(self) -> None:
        # The hub "!" is the field F button: it shows while the 派遣
        # characters that follow the player after login are around, and they
        # stand on the stage until it is pressed (Leo, 2026-10-03).  Since the
        # 2026-12-03 game update 派遣 is handed out by 每日结算 and the hub
        # no longer has to wait for them (Leo 12-04 「現在鏡中之戰已經不用等
        # 小精靈了」): the old 5 s stand and the blind F + 1 s are gone.  Only
        # what is seen at once is sent away (the F "!", else a crowd of head
        # balloons gets F once), so an old crowd still cannot block the stage.
        self.clear_followers_in_way()

    def _click_pvp_stage_once(self, timeout: float, by_colour: bool = False) -> bool:
        # Standing on the stage hides it under the line-up, so the template
        # cannot match there (player v0.2.3 1080p 2026-10-20: BATTLE and
        # 阵形设置 already on screen, then 「未找到 PVP 舞台物件」).  Being at
        # the pre-battle screen is the goal of the click, so it counts.
        if self._pre_battle_visible():
            self.info_set("PVP 舞台", "已在战前画面")
            return True
        if self._click_template_until(  # 不用确认：helper 本身，调用处检查
            PVP_STAGE_TEMPLATE,
            timeout=timeout,
            name="PVP 舞台",
            target_reference_offset=PVP_STAGE_CLICK_REFERENCE_OFFSET,
            after_sleep=3.0,
            other_look=self._sure_stage_point,
        ):
            return True
        # The red shape only after the game's 「定位修正」 (by_colour): far
        # from the stage, a cut-off piece of the bar carpet has its shape.
        return by_colour and self._click_stage_by_colour()  # 不用确认：调用处等自动战斗菜单，没出再重点或键盘走上去

    def _sure_stage_point(self, frame) -> tuple[int, int] | None:
        """The stage by two cues (stage_walk.sure_stage), anywhere on screen,
        in ``frame``'s own pixels (the picture's search area ends at x 1090)."""
        stage = sure_stage(self._to_1080(frame))
        if stage is None:
            return None
        self.info_set("PVP 舞台", f"图片没认到，按舞台的颜色和位置点 {stage}")
        self.log_info(f"镜中之战：舞台图片没认到，按舞台的颜色和位置点 {stage}。")
        height, width = frame.shape[:2]
        return round(stage[0] * width / FHD_1080.width), round(stage[1] * height / FHD_1080.height)

    def _away_from_stage(self) -> bool:
        """At the side of the hub with no stage in view (two looks): the
        minimap shows floor on one side only.  What is red here is the bar's
        carpet; a click on it goes nowhere."""
        for look in range(2):
            if look:
                self.sleep(0.4)
            frame = self._stage_frame()
            if is_loading_dark(frame) or not beside_the_floor(frame) or sure_stage(frame) is not None:
                return False
        return True

    def _stage_click_watch(self):
        """``stop_when`` for the wait after a stage click: true once the view is
        still the one clicked in.  A view that moved, or a loading screen, was
        the click working: the wait then runs its full time."""
        before = getattr(self, "_clicked_frame", None)
        since = monotonic()
        seen = {"moved": before is None, "still": False}

        def still(frame) -> bool:
            if seen["moved"]:
                return False
            if is_loading_dark(frame) or view_shift(self._to_1080(before), self._to_1080(frame)) >= VIEW_MOVED_PIXELS:
                seen["moved"] = True
                return False
            seen["still"] = monotonic() - since >= STAGE_CLICK_STILL_SECONDS
            return seen["still"]

        return still, seen

    def _click_stage_by_colour(self) -> bool:
        """Second way to find the stage for players who move by mouse: its
        red top's shape (stage_walk.find_stage), when the stage picture is
        not matched (BUG-20260908-04: the template's thin strip missed).
        Leo 2026-11-05 「記得滑鼠移動的也要做好」."""
        if self._pre_battle_visible():
            self.info_set("PVP 舞台", "已在战前画面")
            return True
        if self._away_from_stage():
            self.info_set("PVP 舞台", "人在场边，红色的是吧台地毯，不点")
            return False
        stage = self._stage_in_view()
        if stage is None:
            self.info_set("PVP 舞台", "图片和红色形状都没找到舞台")
            return False
        self.info_set("PVP 舞台", f"图片没认到，按红色舞台形状点 {stage}")
        self.log_info(f"镜中之战：舞台图片没认到，改按红色舞台的位置点击 {stage}。")
        self._clicked_frame = getattr(self, "_stage_view", None)
        self.operate_click(  # 不用确认：调用处等自动战斗菜单，没出再重点或键盘走上去
            stage[0] / FHD_1080.width,
            stage[1] / FHD_1080.height,
            after_sleep=3.0,
        )
        return True

    def _stage_move_mode(self) -> str:
        mode = str(self.config.get("舞台移动方式", STAGE_MOVE_CLICK))
        return mode if mode in STAGE_MOVE_OPTIONS else STAGE_MOVE_CLICK

    @staticmethod
    def _auto_battle_label_roi() -> tuple[int, int, int, int]:
        """Where the pre-battle screen writes 自动战斗, in the client's language."""
        if game_language.client_is_english():
            return PVP_AUTO_BATTLE_SCREEN_ROI_EN
        return PVP_AUTO_BATTLE_SCREEN_ROI

    def _auto_battle_menu_roi(self) -> tuple[int, int, int, int]:
        """The top of the 自动战斗 dialog, with 仅使用免费鲜血鸡尾酒 in it."""
        if game_language.client_is_english():
            return self._mf_roi(*PVP_AUTO_BATTLE_MENU_OCR_REFERENCE_ROI_EN)
        return self._mf_roi(*PVP_AUTO_BATTLE_MENU_OCR_REFERENCE_ROI)

    # ---- The 倍率 setting dialog's places, in the client's language ----

    @staticmethod
    def _setting_shift() -> int:
        """How much lower (1080p) the dialog's controls sit than in Chinese."""
        return PVP_SETTING_SHIFT_Y_EN if game_language.client_is_english() else 0

    def _setting_title_roi(self) -> tuple[int, int, int, int]:
        if game_language.client_is_english():
            return self._mf_roi(*PVP_MULTIPLIER_SETTING_OCR_REFERENCE_ROI_EN)
        return self._mf_roi(*PVP_MULTIPLIER_SETTING_OCR_REFERENCE_ROI)

    def _setting_value_roi(self) -> tuple[int, int, int, int]:
        x, y, width, height = self._mf_roi(*PVP_MULTIPLIER_SETTING_VALUE_OCR_REFERENCE_ROI)
        return x, y + self._setting_shift(), width, height

    def _setting_confirm_roi(self) -> tuple[int, int, int, int]:
        x, y, width, height = PVP_SETTING_CONFIRM_REFERENCE_ROI
        return x, y + self._setting_shift(), width, height

    def _click_setting_point(self, point: tuple[int, int], after_sleep: float) -> None:
        """A 2560×1440 reference point inside the dialog."""
        x, y = point
        shift = self._setting_shift() * ENTRY_REFERENCE_HEIGHT // REFERENCE_HEIGHT
        self._click_screen_reference(x, y + shift, after_sleep=after_sleep)  # 不用确认：helper 本身，调用处检查

    def _click_setting_step(self, step: str) -> None:
        x, y = PVP_MULTIPLIER_STEP_POINTS[step]
        self._click_reference(x, y + self._setting_shift(), after_sleep=0.4)  # 不用确认：helper 本身，调用处回读

    def _pre_battle_visible(self) -> bool:
        found, _text = self._wait_for_ocr_patterns(
            [r"自动战斗", r"自动"],
            timeout=0.6,
            name="PVP 战前画面",
            roi=self._auto_battle_label_roi(),
        )
        return found

    def _stage_frame(self):
        return self._to_1080(self.capture_frame())

    @staticmethod
    def _to_1080(frame):
        return cv2.resize(
            frame[:, :, :3],
            (FHD_1080.width, FHD_1080.height),
            interpolation=cv2.INTER_AREA,
        )

    def _stage_in_view(
        self, near: tuple[int, int] | None = None, ignore=()
    ) -> tuple[int, int] | None:
        reference = self._stage_frame()
        candidates = [
            patch
            for patch in find_stages(reference)
            if not any(_distance(patch.centre, spot) <= STAGE_IGNORE_RADIUS for spot in ignore)
        ]
        stage = pick_stage(candidates, near)
        # Kept for the walk: did the last step move the view (scene_offset)?
        self._stage_view = reference
        self._stage_candidates = candidates
        self.info_set("PVP 红色区块", describe_stages(candidates, stage))
        return stage

    def _note_walk(self, text: str) -> None:
        """Step-by-step record of the walk for the problem summary (Leo
        11-18: say whether it took the wrong red, was covered or blocked)."""
        history = getattr(self, "_walk_history", None)
        if history is None:
            history = self._walk_history = []
        history.append(text)
        del history[:-STAGE_WALK_HISTORY]
        self.info_set("PVP 走位记录", " | ".join(history))

    def _walk_onto_stage(self) -> bool:
        """WASD the character onto the red stage centre (closed loop).

        The camera keeps the character centred, so the stage's screen offset is
        the distance still to walk; each step is re-planned from a new frame.
        Both keys toward the stage are held together (W+D walks the straight
        line, Leo 11-18 「根據人物和舞台位置去調整方向鍵」); when two-key
        steps are seen to move the view along one axis only, the walk goes
        back to one key at a time.

        Where to walk, first found wins:
        1. the red ✕ over the stage (find_stage_marker), walked to
           STAGE_MARKER_TARGET.  2K clone 11-18: after walking off, the stage
           was off screen and a cut piece of the bar's red carpet had its
           shape; the walk pushed into the bar for 60-100 s.  Next to the
           stage the party covers its red top and the red centre reads 60-70
           px off; the ✕ is never covered;
        2. no ✕ and the minimap shows the character at the side of the hub
           (floor_direction): toward the floor, red patches there are the
           bar's carpet;
        3. a stage-shaped red patch, the one nearest where the last step put
           it (by the measured scene shift; player 11-18: the red curtain
           under the top-right HUD was larger than the stage).  A red patch
           the character is seen not to get onto (the view stood still for
           STAGE_BLOCKED_STEPS steps, or STAGE_NO_PROGRESS_STEPS steps without
           coming nearer, or stood on it and nothing opened) is left out for
           the rest of the walk;
        4. nothing red: toward the open floor on the minimap.
        Without the ✕ and the minimap (another client's look) it is the red
        patch walk as before.

        The game's own 「定位修正」 is pressed first: on click-to-move it walks
        the character onto the stage by itself (4K PC clone 11-05).  Its
        effect is watched (_recover_stage_position); a press that moved
        nothing, or no button, is not tried again.  A step after which the
        view did not move is written down (blocked, or the key was not taken).
        """
        self.info_set("当前阶段", "键盘走到 PVP 舞台")
        self._walk_history = []
        self._stage_view = None
        self._stage_candidates = []
        if self._pre_battle_visible():
            self.info_set("PVP 舞台走位", "已在战前画面")
            return True
        # 「定位修正」 is a click too: no use where clicks do not walk.
        resets_left = 0 if getattr(self, "_clicks_dont_walk", False) else STAGE_RESETS_PER_WALK
        resets_left = self._reset_before_walk(resets_left, "开始走之前")
        missing = 0
        expected = None  # where the stage should be on screen now (a red patch)
        last_step = None  # the keys of the last step (tuple of WalkStep)
        last_seen = None  # the red patch walked at by the last step
        last_view = None
        diagonal, diagonal_misses = True, 0
        blocked_said = False
        blocked = 0  # steps in a row after which the view stood still
        ignore: list[tuple[float, float]] = []  # red patches not walked onto
        best = None  # the nearest a red patch has come to the target
        since_best = 0
        for step_index in range(1, STAGE_WALK_MAX_STEPS + 1):
            if self._pre_battle_visible():
                self.info_set("PVP 舞台走位", f"第{step_index}步前已进入战前画面")
                return True
            stage = self._stage_in_view(expected, ignore)
            view = getattr(self, "_stage_view", None)
            if view is not None and is_loading_dark(view):
                # On the stage already: the pre-battle page is loading.  The
                # look at the top of the loop waits for it (YES-BD2 #189: the
                # walk stepped back twice and gave up after 6 s).
                self._note_walk(f"{step_index} 载入画面，等战前画面")
                continue
            if last_step is not None and last_view is not None and view is not None:
                offset = scene_offset(last_view, view)
                moved = (offset[0] ** 2 + offset[1] ** 2) ** 0.5
                ignore = [(x + offset[0], y + offset[1]) for x, y in ignore]
                if last_seen is not None:
                    # Where the patch is now by how far the scene really
                    # moved (a blocked step moves nothing), not by the keys.
                    expected = (round(last_seen[0] + offset[0]), round(last_seen[1] + offset[1]))
                    stage = pick_stage(getattr(self, "_stage_candidates", []), expected)
                if moved < VIEW_MOVED_PIXELS:
                    blocked += 1
                    self._note_walk(f"{step_index} {_keys_text(last_step)}后画面没动")
                    if not blocked_said:
                        blocked_said = True
                        self.log_info(
                            f"镜中之战：按 {_keys_text(last_step)} 后画面没动（被挡住或按键没收到）。"
                        )
                else:
                    blocked = 0
                    self._note_walk(f"{step_index} 画面移动({offset[0]:.0f},{offset[1]:.0f})")
                    if diagonal and len(last_step) > 1 and not _moved_both_ways((0, 0), offset, last_step):
                        diagonal_misses += 1
                        if diagonal_misses >= 2:
                            diagonal = False
                            self.log_info("镜中之战：同时按两个方向键没有斜着走，改回一次按一个方向键。")
                            self._note_walk(f"{step_index} 改回单键")
            last_view = view
            self.info_set("PVP 舞台位置", str(stage))
            source, target = "红色", STAGE_TARGET
            marker = find_stage_marker(view) if view is not None else None
            if marker is not None:
                # The ✕ decides: never covered, unlike the red top next to
                # the party, and never on the bar's carpet.
                if stage is not None and _distance(stage, stage_from_marker(marker)) > MARKER_MATCH_PIXELS:
                    self._note_walk(f"{step_index} 红色{stage}不在✕{marker}下面，不当成舞台")
                stage, source, target = marker, "✕", STAGE_MARKER_TARGET
            elif stage is not None and view is not None and floor_direction(view) is not None:
                # No ✕, and the minimap shows the character at the side of
                # the hub (floor on one side only): a red patch here is the
                # bar's carpet, the stage lies toward the floor (2K clone
                # 11-18, behind the pillar right of the bar: 64 s after
                # carpet pieces).  At the stage the floor is all around.
                self._note_walk(f"{step_index} 红色{stage}没有✕，人在场边，照小地图走")
                stage, expected = None, None
            elif stage is not None and expected is not None and _distance(stage, expected) > STAGE_JUMP_LIMIT:
                self.info_set(
                    "PVP 舞台走位",
                    f"红色区块 {stage} 离预估位置 {expected} 太远，不当成舞台（多半是吧台红地毯）",
                )
                stage = None
            if (
                stage is not None
                and source == "红色"
                and blocked >= STAGE_BLOCKED_STEPS
                and _distance(stage, STAGE_TARGET) > STAGE_HIDDEN_NEAR
            ):
                self.log_info(f"镜中之战：红色区块 {stage} 走不过去（画面没动），不当成舞台，改找别处。")
                self._note_walk(f"{step_index} 红色{stage}走不过去，不算舞台")
                ignore.append(stage)
                stage, expected, best, since_best, blocked = None, None, None, 0, 0
                last_step = None  # nothing to walk back: it never got nearer
            if stage is None:
                if expected is not None and _distance(expected, STAGE_TARGET) <= STAGE_HIDDEN_NEAR:
                    # The last step should have put the character on it.
                    if self._nudge_until_pre_battle():
                        return True
                    expected, last_step = None, None
                    continue
                direction = floor_direction(view) if view is not None else None
                if direction is not None:
                    stage, source = search_point(direction), "小地图"
            if stage is None:
                missing += 1
                if resets_left > 0 and (last_step is None or missing >= 2):
                    resets_left = self._reset_before_walk(resets_left, "画面里找不到舞台")
                    expected, last_step, missing, best, since_best = None, None, 0, None, 0
                    last_view = None
                    continue
                if missing >= 3:
                    self.log_info("镜中之战：画面中找不到红色舞台。")
                    return False
                if last_step is None:
                    self.sleep(0.5)
                    continue
                back = tuple(WalkStep(OPPOSITE_KEYS[step.key], step.seconds) for step in last_step)
                self.log_info("镜中之战：上一步把舞台走出画面，往回走一步再找。")
                self._note_walk(f"{step_index} 舞台不见，往回 {_keys_text(back)}")
                if not self.hold_keys(back, after_sleep=0.5):
                    return False
                expected = predict_after_move(expected, back) if expected is not None else None
                last_step, last_seen = back, None
                continue
            missing = 0
            if source == "红色":
                distance = _distance(stage, STAGE_TARGET)
                if best is None or distance < best - STAGE_PROGRESS_PIXELS:
                    best, since_best = distance, 0
                elif distance > STAGE_HIDDEN_NEAR:
                    since_best += 1
                if since_best >= STAGE_NO_PROGRESS_STEPS:
                    if resets_left > 0:
                        resets_left = self._reset_before_walk(
                            resets_left, f"走了 {since_best} 步红色区块都没有靠近"
                        )
                        expected, last_step, missing, best, since_best = None, None, 0, None, 0
                        last_view = None
                        continue
                    self.log_info(
                        f"镜中之战：走了 {since_best} 步红色区块 {stage} 都没有靠近，"
                        "多半不是舞台（吧台红地毯），改找别处。"
                    )
                    self._note_walk(f"{step_index} 红色{stage}走不近，不算舞台")
                    ignore.append(stage)
                    expected, last_step, best, since_best = None, None, None, 0
                    continue
            if diagonal:
                steps = plan_move(stage, target)
            else:
                single = plan_step(stage, target)
                steps = None if single is None else (single,)
            if steps is None:
                if self._nudge_until_pre_battle():
                    return True
                last_view = None
                if source != "红色":
                    expected, last_step = None, None
                    continue
                # Stood on the red patch and nothing opened: not the stage.
                if resets_left > 0:
                    resets_left = self._reset_before_walk(resets_left, f"走到红色区块 {stage} 上没进战前画面")
                self._note_walk(f"{step_index} 站上红色{stage}没进战前画面")
                ignore.append(stage)
                expected, last_step, missing, best, since_best = None, None, 0, None, 0
                continue
            if blocked and len(steps) > 1:
                # Stuck on something: one key at a time, the other one next.
                steps = (steps[blocked % len(steps)],)
            self._note_walk(f"{step_index} {source}{stage} 按{_keys_text(steps)}")
            if not self.hold_keys(steps, after_sleep=0.5):
                return False
            last_step = steps
            last_seen = stage if source == "红色" else None
            # Only a red patch is followed to where it should be next; the
            # ✕ and the minimap are looked at again.
            expected = predict_after_move(stage, steps) if source == "红色" else None
        return self._nudge_until_pre_battle()

    def _reset_before_walk(self, resets_left: int, why: str) -> int:
        """Press 定位修正 for the walk; what is left of the presses after it.
        A press that moved nothing is not repeated (Leo 11-18: the player's
        two presses did not bring the character to the stage), and no button
        found is not looked for again (2K clone 11-18: each look took 8 s,
        five looks in one walk)."""
        if resets_left <= 0:
            return 0
        if not self._press_stage_reset(why):
            return 0
        if getattr(self, "_stage_reset_result", "") == STAGE_RESET_STILL:
            self.log_info("镜中之战：按了「定位修正」角色没有动，不再按它，改用键盘自己走。")
            return 0
        return resets_left - 1

    def _press_stage_reset(self, why: str) -> bool:
        """The game's 「定位修正」, which walks the character onto the stage."""
        self.log_info(f"镜中之战：{why}，按游戏的「定位修正」让角色走回舞台。")
        self._stage_reset_result = ""
        pressed = self._recover_stage_position()
        result = getattr(self, "_stage_reset_result", "") or ("已按" if pressed else "没找到按钮")
        self.info_set("PVP 定位修正", f"{why}：{result}")
        self._note_walk(f"定位修正：{result}")
        return pressed

    def _nudge_until_pre_battle(self) -> bool:
        """Short taps around the centre; the stage centroid is biased when occluded."""
        for step in NUDGE_SEQUENCE:
            if self._pre_battle_visible():
                return True
            if not self.hold_key(step.key, step.seconds, after_sleep=0.6):
                return False
        return self._pre_battle_visible()

    def _walk_from_the_side(self) -> bool:
        """The stage is out of view: nothing to click, and the keyboard walks
        in both movement settings.  4K clone 12-27, from the bar: 110 s of
        looking for it and clicking the carpet before the walk began."""
        self.log_info("镜中之战：人在场边，画面里没有舞台，用键盘走过去。")
        return self._walk_onto_stage()

    def _start_auto_battle(self, multiplier: int) -> str:
        self.info_set("当前阶段", "寻找 PVP 舞台")
        # Clicks seen to do nothing earlier in this run: straight to the keyboard.
        walking = self._stage_move_mode() == STAGE_MOVE_WASD or getattr(self, "_clicks_dont_walk", False)
        first_still = False
        still_clicks = 0
        switched = False
        if walking:
            if not self._walk_onto_stage():
                self._save_flow_diagnostic("pvp_stage_walk_failed")
                self._clicks_dont_walk = False  # both ways again next time
                self.log_info("镜中之战：键盘移动未能走到舞台正中。")
                return "failed"
        elif self._away_from_stage() and self._walk_from_the_side():
            switched = True  # nothing was clicked: no word about the setting
        elif not self._click_pvp_stage_once(STUCK_SECONDS):  # 不用确认：没出自动战斗菜单会定位修正、重点舞台、再走到台上
            self._recover_stage_position()
            search = 8.0
            if getattr(self, "_stage_reset_result", "") == STAGE_RESET_STILL:
                # Clicked and stood still: the view is the one searched above.
                still_clicks, search = 1, 0.0
            if not self._click_pvp_stage_once(search, by_colour=True):  # 不用确认：同上，外层循环重点舞台
                # BUG-20260908-04：舞台纹理小条失配时无图可查，落帧留存用户
                # 箱庭实景以定位根因（对照 pvp_hub_entry_failed 等埋点）。
                self._save_flow_diagnostic("pvp_stage_not_found")
                # Last way before giving up: walk there by keyboard, which
                # also walks back when the stage is out of view.
                self.log_info("镜中之战：点不到舞台，改用键盘走到舞台正中。")
                first_still = clicks_moved_nothing(self)
                if not self._walk_onto_stage():
                    self.log_info("镜中之战：未找到 PVP 舞台物件（图片、红色形状、键盘走位都没找到）。")
                    return "failed"
                switched = True

        self.info_set("当前阶段", "打开自动战斗")
        self._season_settling_seen = False
        menu_timeout = capped(self.config.get("PVP 菜单等待秒数", STUCK_SECONDS))
        found_auto = False
        text = ""
        for attempt in range(1, PVP_CLICK_VERIFY_ATTEMPTS + 1):
            still, seen = (None, {"still": False}) if walking or switched else self._stage_click_watch()
            found_auto, text = self._wait_for_ocr_patterns(
                [r"自动战斗", r"自动"],
                timeout=menu_timeout,
                name="PVP 自动战斗",
                roi=self._auto_battle_label_roi(),
                stop_when=still,
            )
            self.info_set("PVP 自动战斗 OCR", text or "-")
            if found_auto:
                break
            still_clicks = still_clicks + 1 if seen["still"] else 0
            if still_clicks >= STAGE_STILL_CLICKS:
                self.log_info("镜中之战：点了舞台，画面都没有动（游戏不是点地板走路），直接改用键盘。")
                self._clicks_dont_walk = True
                break
            if attempt >= PVP_CLICK_VERIFY_ATTEMPTS:
                break
            # BUG-20260908-04：箱庭是可行走场景，使者不在台上时点台会被当作
            # 移动指令（RPT-20260908-183941 实证：模板与落点全对、台上无人、
            # 菜单不出）。等使者走位/游开后补击，模板再丢时仍走定位修正兜底。
            self.log_info(
                f"镜中之战：第{attempt}/{PVP_CLICK_VERIFY_ATTEMPTS}次点击舞台"
                "后未确认自动战斗菜单，重试。"
            )
            if walking:
                if not self._walk_onto_stage():
                    self._save_flow_diagnostic("pvp_stage_walk_failed")
                    self.log_info("镜中之战：重试时键盘移动未能走到舞台正中。")
                    return "failed"
            elif not self._click_pvp_stage_once(8.0):  # 不用确认：外层循环重点舞台，最后走到台上
                self._recover_stage_position()
                if not self._click_pvp_stage_once(8.0, by_colour=True):  # 不用确认：外层循环重点舞台，最后走到台上
                    self._save_flow_diagnostic("pvp_stage_not_found")
                    # The keyboard walk just below is the last way.
                    self.log_info("镜中之战：重试时点不到舞台，改用键盘走上去。")
                    break
        if not found_auto and not walking:
            # A stage click can leave the character beside the stage (player
            # 2026-10-12: three clicks, the game's move marker behind the
            # stage, no menu).  Standing on its centre opens the pre-battle
            # screen, as for players who walk with WASD.
            self.log_info("镜中之战：点了舞台没出自动战斗菜单，改用键盘走到舞台正中。")
            first_still = getattr(self, "_clicks_dont_walk", False) or clicks_moved_nothing(self)
            found_auto = self._walk_onto_stage()
            if not found_auto:
                self._clicks_dont_walk = False  # not shown to be the clicks: both ways again next time
            switched = True
        if not found_auto:
            self.log_info("镜中之战：多次点击舞台后自动战斗菜单仍未出现。")
            self._save_flow_diagnostic("pvp_auto_battle_failed")
            return "failed"
        if switched:
            move_mode_note(self, STAGE_MOVE_WASD, first_still)

        menu_roi = self._auto_battle_menu_roi()
        # 2026-09 客户端改版把按钮热区收到图标/背板上（RPT-20260905-201103），
        # OCR 标签中心点击不再打开弹窗；先点校准图标位，未验证到弹窗再兜底
        # 标签中心。BUG-20260906-01：网络波动会整枪吞掉点击，两级各一枪仍
        # 可能全被吞，按 PVP_CLICK_VERIFY_ATTEMPTS 轮流用两种落点重试。
        auto_battle_clicks = (
            (
                "图标校准点",
                lambda: self._click_screen_reference(  # 不用确认：循环里轮流两种落点重点
                    *PVP_AUTO_BATTLE_CLICK_REFERENCE,
                    after_sleep=1.0,
                ),
            ),
            (
                "OCR标签中心",
                lambda: self._click_ocr_pattern_center(  # 不用确认：循环里轮流两种落点重点
                    [r"自动战斗", r"自动"],
                    name="PVP 自动战斗",
                    roi=self._auto_battle_label_roi(),
                    after_sleep=1.0,
                ),
            ),
        )
        found_menu = False
        menu_text = ""
        for attempt in range(1, PVP_CLICK_VERIFY_ATTEMPTS + 1):
            click_label, click = auto_battle_clicks[
                (attempt - 1) % len(auto_battle_clicks)
            ]
            clicked = click()  # 不用确认：循环里没见自动战斗菜单就换一种再点
            self.info_set(
                "PVP 自动战斗点击",
                (
                    f"第{attempt}次{click_label}"
                    if clicked
                    else f"第{attempt}次{click_label}（不可用）"
                ),
            )
            found_menu, menu_text = self._wait_for_ocr_patterns(
                [r"鲜血鸡尾酒"],
                timeout=PVP_AUTO_BATTLE_MENU_VERIFY_SECONDS,
                name="PVP 自动战斗菜单",
                roi=menu_roi,
                stop_when=self._season_settling_toast,
            )
            if found_menu:
                break
            if getattr(self, "_season_settling_seen", False):
                return "season_settling"
            if attempt < PVP_CLICK_VERIFY_ATTEMPTS:
                self.log_info(
                    f"镜中之战：第{attempt}/{PVP_CLICK_VERIFY_ATTEMPTS}次点击"
                    "自动战斗后未确认菜单，重试。"
                )
        self.info_set("PVP 自动战斗 OCR", menu_text or "-")
        if not found_menu and self._season_ended_shown():
            return "season_settling"
        if not found_menu:
            self.log_info("镜中之战：多次点击后自动战斗菜单仍未出现。")
            self._save_flow_diagnostic("pvp_auto_battle_failed")
            return "failed"

        self._free_cocktails_short = False
        if not self._ensure_free_ap_enabled():
            self._close_auto_battle_dialogs()
            # No free cocktail at all: a 1x retry cannot help either.
            return "free_empty" if self._free_cocktails_short else "failed"
        if not self._ensure_multiplier(multiplier):
            self._close_auto_battle_dialogs()
            return "failed"
        if not self._select_battle_count(multiplier):
            self.info_set("当前阶段", "免费鸡尾酒核对失败，取消")
            self._click_reference(*PVP_DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：下面读到取消还在就再按
            if self._free_cocktails_short:
                # Today's free cocktails are spent at this multiplier: done,
                # not a failure (live 2026-09-29: 4 left at 18x).
                self._close_auto_battle_dialogs()
                return "free_short"
            self._save_flow_diagnostic("pvp_cost_check_failed")
            return "failed"

        self._background_on = self._ensure_background_mode()
        self.info_set("当前阶段", "点击战斗开始")
        self.info_set("PVP 开始战斗 OCR", "跳过前置 OCR，按固定比例点击")
        return self._press_battle_start(multiplier)

    def _close_auto_battle_dialogs(self) -> None:
        """Press a read 取消 on up to two layers (倍率 setting, auto battle).

        Nothing is clicked blind: an unread button is left for recovery,
        which also only presses 取消/关闭.
        """
        menu_roi = self._auto_battle_menu_roi()
        for _layer in range(2):
            open_, _text = self._wait_for_ocr_patterns(
                [r"鲜血鸡尾酒"], timeout=1.0, name="PVP 自动战斗菜单", roi=menu_roi
            )
            if not open_:
                return
            if not self._click_ocr_pattern_center(  # 不用确认：循环两层，取消没关掉下一轮再按
                [r"^取消$"], name="PVP 取消", roi=None, after_sleep=1.0
            ):
                self.log_info("镜中之战：失败后未读到「取消」，弹窗留给回到主页处理。")
                return

    def _close_ap_shortage_popup(self) -> bool:
        """Close the 鸡尾酒/AP 不足 popup by a read 取消/关闭 only.

        Its other button (补充/购买) spends paid resources, so nothing else is
        pressed and nothing is clicked blind. True once the shortage text is
        gone for a whole verify window; False when it cannot be closed, and the
        caller must then stop without any further click.
        """
        self.info_set("当前阶段", "关闭 AP 不足弹窗（仅取消）")
        for attempt in range(1, PVP_AP_SHORTAGE_CLOSE_ATTEMPTS + 1):
            clicked = self._click_ocr_pattern_center(  # 不用确认：循环里不足弹窗还在就再按取消
                PVP_AP_SHORTAGE_CLOSE_PATTERNS,
                name="PVP AP不足取消",
                roi=None,
                after_sleep=1.0,
            )
            still_open, text = self._wait_for_ocr_patterns(
                [PVP_AP_SHORTAGE_PATTERN],
                timeout=PVP_AP_SHORTAGE_VERIFY_SECONDS,
                name="PVP AP不足弹窗",
            )
            if not still_open:
                self.info_set("PVP AP不足弹窗", "已关闭")
                return True
            self.info_set(
                "PVP AP不足弹窗",
                f"第{attempt}次{'点击取消后仍在' if clicked else '未读到取消/关闭'}：{text}",
            )
            if not clicked:
                self.sleep(0.5)

        self.log_warning(
            "镜中之战：AP 不足弹窗未能用「取消/关闭」关闭，停止，不点击其他按钮。"
        )
        self._save_flow_diagnostic("pvp_ap_shortage_close_failed")
        return False

    def _press_battle_start(self, multiplier: int) -> str:
        """Press 战斗开始 (spends cocktails) and confirm the battle began.

        A swallowed press used to count as started and then wait out the
        whole result time.  It is pressed again only while the dialog still
        shows the same button and free count (nothing spent yet).  With
        neither 正在进行 nor a shortage read, the dialog must be gone on two
        looks (loading or battle screen) to count as started.
        """
        seen = {"state": None}

        def started():
            seen["state"] = self._battle_start_state(multiplier)
            return seen["state"]

        self._season_settling_seen = False
        outcome = self.press_and_confirm(
            "镜中之战「战斗开始」",
            lambda: self._click_screen_reference(
                # Looked at right away: the settlement toast floats only
                # for a moment, and a 2 s sleep here never saw it (#164).
                *PVP_BATTLE_START_SCREEN_POINT, after_sleep=PVP_BATTLE_START_FIRST_LOOK
            ),
            started,
            patient=False,
            still_before=lambda: self._start_dialog_unchanged(multiplier),
            timeout=capped(self.config.get("PVP 战斗开始等待秒数", STUCK_SECONDS)),
            poll=0.5,
        )
        if outcome:
            return seen["state"]
        if getattr(self, "_season_settling_seen", False) or self._season_ended_shown():
            return "season_settling"
        if self._start_dialog_gone():
            self.log_warning(
                "镜中之战：点击开始后未识别到战斗开始或 AP 不足信号，"
                "开战前画面已关闭，按结算等待继续。"
            )
            return "started"
        if self._start_dialog_unchanged(multiplier):
            # Same dialog, same cost, same free count: nothing was spent.
            return "not_started"
        self.log_warning(
            "镜中之战：按了「战斗开始」后仍停在开战前画面（或认不准），没有开打，不再按，停止。",
            notify=True,
        )
        self._save_flow_diagnostic("pvp_battle_start_unconfirmed")
        self._close_auto_battle_dialogs()
        return "failed"

    def _battle_start_state(self, multiplier: int) -> str | None:
        """One look after 战斗开始: started / ap_shortage / ap_depleted, else None."""
        frame = self.capture_frame()
        if frame is None:
            return None
        battle_text = self._ocr_text(
            frame,
            name="PVP 战斗中",
            roi=self._mf_roi(*PVP_BATTLE_ONGOING_OCR_REFERENCE_ROI),
        )
        if self._matches_any(battle_text, [PVP_BATTLE_ONGOING_PATTERN]):
            self.info_set("PVP 战斗中 OCR", battle_text)
            return "started"
        # The short-lived settlement toast (one small box) before the slower
        # whole-screen read lets it fade.
        if self._season_settling_toast(frame):
            return "season_settling"

        ap_text = self._ocr_text(frame, name="PVP AP不足")
        if getattr(self, "_background_on", False) and started_toast_read(ap_text):  # 有备案：没读到提示就看主页的自动战斗图标
            self.info_set("PVP 背景开打提示", ap_text)
            return "background"
        if INTERRUPT_QUESTION.search(ap_text) and self._cancel_repeat_dialog(
            frame, self._ocr_boxes(frame, name="PVP 重复战斗中断")
        ):
            return "repeat_dialog"
        if self._matches_any(ap_text, [PVP_AP_SHORTAGE_PATTERN]):
            self.info_set("PVP AP不足 OCR", ap_text)
            if multiplier > 1:
                return "ap_shortage"
            return "ap_depleted"
        if self._settling_words_in(ap_text, "PVP 赛季结算提示（整个画面）"):
            # 「结算中」 written anywhere else on the screen.
            return "season_settling"
        if getattr(self, "_background_on", False):
            repeat = self._repeat_state_on(frame)
            if self._repeat_is_ours(repeat):
                self._repeat_seen = repeat
                return "background"
        return None

    def _start_dialog_unchanged(self, multiplier: int) -> bool:
        """Two looks still show the dialog, 战斗开始 at this cost and the free
        count read before the press: nothing was spent, a re-press is safe."""
        free_before = getattr(self, "_verified_free", None)
        if free_before is None:
            return False
        menu_roi = self._auto_battle_menu_roi()
        for look in range(2):
            if look:
                self.sleep(0.5)
            frame = self.capture_frame()
            if frame is None:
                return False
            menu = self._ocr_text(frame, name="PVP 自动战斗菜单", roi=menu_roi)
            free = parse_free_cocktails(
                self._ocr_text(frame, name="PVP 免费鸡尾酒", roi=PVP_FREE_COCKTAIL_ROI)
            )
            if (
                not self._matches_any(menu, [r"鲜血鸡尾酒"])
                or self._start_cost_on(frame) != multiplier
                or free != free_before
            ):
                return False
        return True

    def _start_dialog_gone(self) -> bool:
        """Neither the dialog's 鲜血鸡尾酒 nor 战斗开始 is read on two looks."""
        menu_roi = self._auto_battle_menu_roi()
        for look in range(2):
            if look:
                self.sleep(0.5)
            frame = self.capture_frame()
            if frame is None:
                return False
            menu = self._ocr_text(frame, name="PVP 自动战斗菜单", roi=menu_roi)
            button = self._ocr_text(frame, name="PVP 战斗开始", roi=PVP_START_BUTTON_ROI)
            if self._matches_any(menu, [r"鲜血鸡尾酒"]) or self._matches_any(
                button, [r"战斗开始"]
            ):
                return False
        return True

    def _ensure_free_ap_enabled(self) -> bool:
        self.info_set("当前阶段", "确认仅用免费鸡尾酒")
        # One press at most (review #28): a switch whose yellow is not
        # recognised reads as off, and pressing again would turn it off.  A
        # swallowed press (BUG-20260906-01) now stops this run instead.
        if ensure_free_switch_on(
            "镜中之战：免费AP开关",
            self._free_ap_switch_ratio,
            lambda: self._click_screen_reference(  # 不用确认：开关只按一次，多按会关掉（review #28）
                *PVP_FREE_AP_SWITCH_SCREEN_POINT,
                after_sleep=1.0,
            ),
            on_above=PVP_FREE_AP_SWITCH_ON_RATIO,
            settle=PVP_FREE_AP_SWITCH_SETTLE_SECONDS,
            sleep=self.sleep,
            log=self.log_info,
            knob_side=self._free_ap_switch_knob_side,
        ):
            self.info_set("PVP 免费AP", "已开启")
            return True

        # With no free cocktail left the game refuses the switch ("当前未拥有
        # 任何免费鲜血鸡尾酒", live 4K 2026-09-30, 0/40): the day is done.
        # A dropped digit (10/40 read as 0/40) must not end the day: only two
        # agreeing reads count; a disagreement stays "未确认" (no fight either way).
        def free_pool():
            return parse_free_cocktails(
                self._ocr_text(
                    self.capture_frame(), name="PVP 免费鸡尾酒", roi=PVP_FREE_COCKTAIL_ROI
                )
            )

        free = free_pool()
        if free == 0:
            free = self._confirm_read(free, free_pool)
        if free == 0:
            self._free_cocktails_short = True
            self.info_set("PVP 免费AP", "免费鸡尾酒 0")
            self.log_info("镜中之战：今天的免费鸡尾酒已用完，开关无法开启。")
            return False

        self.info_set("PVP 免费AP", "未确认")
        self.log_info("镜中之战：未能确认仅用免费鸡尾酒开关。")
        return False

    def _free_ap_switch_on(self) -> bool:
        return self._free_ap_switch_ratio() > PVP_FREE_AP_SWITCH_ON_RATIO

    def _free_ap_switch_knob_side(self) -> str | None:
        return self._switch_knob_side(FREE_AP_SWITCH_SCREEN_ROI, "PVP 免费AP 圆点")

    def _free_ap_switch_ratio(self) -> float:
        return self._switch_ratio(FREE_AP_SWITCH_SCREEN_ROI, "PVP 免费AP", "免费AP开关")

    def _switch_knob_side(self, roi, info_key: str) -> str | None:
        frame = self.capture_frame()
        crop = self._crop_screen_reference(frame, roi)
        if crop.size == 0:
            return None
        x, _y, w, _h = roi
        middle = (PVP_FREE_AP_SWITCH_MIDDLE_X - x) / w * crop.shape[1]
        side = switch_knob_side(crop, middle)
        self.info_set(info_key, side or "认不准")
        return side

    def _switch_ratio(self, roi, info_key: str, label: str) -> float:
        frame = self.capture_frame()
        crop = self._crop_screen_reference(frame, roi)
        if crop.size == 0:
            return 0.0
        # Capture backends produce 3-channel (BGR) or 4-channel (BGRA) frames;
        # only the first three channels carry the switch colour, and any other
        # shape must fail closed instead of raising.
        if crop.ndim != 3 or crop.shape[2] < 3:
            self.log_info(f"镜中之战：{label}区域帧形状异常 {crop.shape}。")
            return 0.0
        yellow_ratio = switch_yellow_ratio(crop)
        self.info_set(info_key, f"开关黄色占比 {yellow_ratio:.3f}")
        return yellow_ratio

    def _ensure_background_mode(self) -> bool:
        """Turn 背景模式 on before 开始战斗 (Leo 2026-12-05 「現在鏡中之戰要用
        這個背景模式」).  True once it reads on.

        The switch is pressed only where its row (「背景模式」 or its 说明) is
        read, at most once (same rule as 仅使用免费): an already-on switch is
        left alone.  False means the battle runs in front as before, which
        still works; it never stops the run.
        """
        self.info_set("当前阶段", "确认背景模式")
        frame = self.capture_frame()
        row_text = (
            self._ocr_text(frame, name="PVP 背景模式", roi=PVP_BACKGROUND_ROW_REFERENCE_ROI)
            if frame is not None
            else ""
        )
        self.info_set("PVP 背景模式 OCR", row_text or "-")
        if not background_row_read(row_text):  # 有备案：没读到这一行就不按，照旧在前台打完等结算
            self.log_info(
                f"镜中之战：开关位置没读到「背景模式」（读到：{row_text or '无'}），"
                "不去按它，照旧在战斗画面等结算。"
            )
            return False
        on = ensure_free_switch_on(
            "镜中之战：背景模式开关",
            lambda: self._switch_ratio(
                PVP_BACKGROUND_SWITCH_SCREEN_ROI, "PVP 背景模式开关", "背景模式开关"
            ),
            lambda: self._click_screen_reference(  # 不用确认：开关只按一次，多按会关掉（同免费开关）
                *PVP_BACKGROUND_SWITCH_SCREEN_POINT,
                after_sleep=1.0,
            ),
            on_above=PVP_FREE_AP_SWITCH_ON_RATIO,
            settle=PVP_FREE_AP_SWITCH_SETTLE_SECONDS,
            sleep=self.sleep,
            log=self.log_info,
            knob_side=lambda: self._switch_knob_side(
                PVP_BACKGROUND_SWITCH_SCREEN_ROI, "PVP 背景模式圆点"
            ),
        )
        self.info_set("PVP 背景模式", "已开启" if on else "未开启")
        if not on:
            self.log_info("镜中之战：背景模式没能确认打开，照旧在战斗画面等结算。")
        return on

    def _ensure_multiplier(self, multiplier: int) -> bool:
        self.info_set("当前阶段", "确认战斗倍率")
        if self._multiplier_matches(multiplier):
            return True
        # A value already set can stay unread (a player's PC, v0.1.21
        # 2026-10-11: 40倍 showing, read 「-」); 战斗开始 shows the same
        # number as the cost of one battle.
        if self._start_cost_is(multiplier):
            self.log_info(
                f"镜中之战：倍率处没读到 {multiplier}，"
                f"战斗开始上每场消耗是 {multiplier}，倍率已经是 {multiplier}。"
            )
            return True

        if not self._open_multiplier_setting():
            return False
        if not self._select_setting_multiplier(multiplier):
            return False
        if self._confirm_setting_multiplier(multiplier, last_round=False):
            return True

        # A second round, judged by two places that read well: the main
        # popup's N倍 and the cost on 战斗开始 (a player v0.2.31 2026-11-05:
        # 10 wanted, both showed 9 while the setting dialog's small value was
        # misread, so the missing +1 was never pressed).  Only when both agree
        # on the value now set is the setting reopened to step from there.
        current = self._set_multiplier_seen()
        if current is None or current == multiplier:
            return self._multiplier_round_failed(multiplier)
        self.log_info(
            f"镜中之战：主弹窗倍率和战斗开始的消耗都是 {current}，"
            f"要的是 {multiplier}，重开倍率设置再调一次。"
        )
        if not self._open_multiplier_setting():
            return self._multiplier_round_failed(multiplier)
        start = current if self._setting_multiplier_matches(current) else None
        if not self._select_setting_multiplier(multiplier, start=start):
            return self._multiplier_round_failed(multiplier)
        return self._confirm_setting_multiplier(multiplier)

    def _set_multiplier_seen(self) -> int | None:
        """The multiplier now set, when the main popup's N倍 and the cost on
        战斗开始 agree on two looks (None: unread or they disagree)."""
        values = []
        for look in range(2):
            if look:
                self.sleep(0.4)
            frame = self.capture_frame()
            if frame is None:
                return None
            shown = parse_multiplier(
                self._normalize_text(
                    self._ocr_text(
                        frame,
                        name="PVP 倍率",
                        roi=self._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI),
                    )
                )
            )
            if shown is None or self._start_cost_on(frame) != shown:
                return None
            values.append(shown)
        return values[0] if values[0] == values[1] else None

    def _multiplier_round_failed(self, multiplier: int) -> bool:
        self.info_set("PVP 倍率 OCR", "未确认")
        self.log_info(f"镜中之战：倍率没能设成 {multiplier}，{self._multiplier_seen()}")
        self._save_flow_diagnostic("pvp_multiplier_confirm_failed")
        return False

    def _setting_title_seen(self, timeout: float) -> bool:
        found, _text = self._wait_for_ocr_patterns(
            [r"设置.*鲜血鸡尾酒.*消耗量|鲜血鸡尾酒.*消耗量"],
            timeout=timeout,
            name="PVP 倍率设置",
            roi=self._setting_title_roi(),
        )
        return found

    def _setting_confirm_point_is_safe(self) -> bool:
        """The unread 确认 may be pressed at its fixed point.

        In English the dialog's 确认 sits right over the main popup's 战斗开始
        (4K 2026-12-26): with the dialog already closed that press would start
        the battle, so its title has to be read first.  Elsewhere 确认 is
        higher and the point hits no button of the main popup.
        """
        if not self._setting_shift() or self._setting_title_seen(timeout=1.0):
            return True
        self.log_info("镜中之战：没读到倍率设置的「确认」，也没看到设置弹窗，不按固定位置。")
        return False

    def _open_multiplier_setting(self) -> bool:
        # BUG-20260906-01：倍率按钮点击被网络吞掉时设置弹窗不会出现，重试点击。
        for attempt in range(1, PVP_CLICK_VERIFY_ATTEMPTS + 1):
            self._click_screen_reference(  # 不用确认：循环里没见设置弹窗就重点
                *PVP_MULTIPLIER_BUTTON_SCREEN_POINT,
                after_sleep=0.8,
            )
            if self._setting_title_seen(timeout=8.0):
                return True
            self.log_info(
                f"镜中之战：第{attempt}/{PVP_CLICK_VERIFY_ATTEMPTS}次点击倍率"
                "按钮后未打开设置弹窗"
                + ("，重试。" if attempt < PVP_CLICK_VERIFY_ATTEMPTS else "。")
            )
        self.log_info("镜中之战：未能打开倍率设置。")
        return False

    def _select_setting_multiplier(self, multiplier: int, start: int | None = None) -> bool:
        # BUG-20260906-01：选项点击被吞时设置值不变，先重试点击同一选项直到
        # 回读匹配（重复点击同一选项无副作用），再按原逻辑用加号步进到目标。
        # ``start``: the value the dialog was read to show already (a second
        # round after 确认 set the wrong value); the presses go on from it.
        if start is not None and start != multiplier:
            presses = multiplier_presses(start, multiplier)
            self.log_info(
                f"镜中之战：倍率设置里现在是 {start}，照按法"
                f"「{self._press_names(presses)}」调到 {multiplier}。"
            )
            return self._step_setting_multiplier(multiplier, start, presses)
        option_value, presses = multiplier_plan(multiplier)
        option_point = (
            PVP_MULTIPLIER_40_OPTION_SCREEN_POINT
            if option_value == 40
            else PVP_MULTIPLIER_1_OPTION_SCREEN_POINT
        )
        for attempt in range(1, PVP_CLICK_VERIFY_ATTEMPTS + 1):
            self._click_setting_point(option_point, after_sleep=0.5)  # 不用确认：循环里没读到倍率就重点
            if self._setting_multiplier_matches(option_value):
                break
            seen = str(getattr(self, "_multiplier_last_text", "") or "").strip()
            self.log_info(
                f"镜中之战：按了{'MAX' if option_value == 40 else 'MIN'}后，"
                f"倍率设置里没读到 {option_value}（读到「{seen or '没有字'}」），"
                f"第{attempt}/{PVP_CLICK_VERIFY_ATTEMPTS}次"
                + ("，重试。" if attempt < PVP_CLICK_VERIFY_ATTEMPTS else "。")
            )
        else:
            # MIN / MAX only set the dialog's own value, so stepping on from
            # it is harmless; 确认 is judged by the main popup's multiplier
            # and the cost on 战斗开始, which must both agree (player v0.2.12
            # 2026-10-25: 1倍 showed but was not read, the run stopped here).
            self.info_set("PVP 倍率 OCR", "未确认")
            self.log_info(
                f"镜中之战：倍率设置里一直读不准数字，照 {option_value} 倍继续调到"
                f" {multiplier} 倍，确认后再用主弹窗和战斗开始的消耗核对。"
            )

        return self._step_setting_multiplier(multiplier, option_value, presses)

    @staticmethod
    def _press_names(presses: list[str]) -> str:
        names = {"big_plus": "+5", "big_minus": "-5", "plus": "+1", "minus": "-1"}
        return " ".join(names[step] for step in presses) or "不用按"

    def _step_setting_multiplier(
        self, multiplier: int, start: int, presses: list[str]
    ) -> bool:
        # From ``start`` the presses that reach the target are known from the
        # buttons' real rules (src/utils/pvp_dialog.py multiplier_after): press
        # them, then read.  A read that is off only steps on toward the
        # target (a swallowed press); one on the far side of the target is a
        # misread and stepping stops (a player 2026-10-21: 「镜中之战一直点
        # 右边+1 和-5死循环了」, the value read back wrong after each press).
        for step in presses:
            self._click_setting_step(step)  # 不用确认：按完都回读，没到就再按，确认后再看主弹窗
        upward = multiplier > start
        for _ in range(24):
            if self._setting_multiplier_matches(multiplier):
                return True
            # A dropped digit is retried instead of ending the stepping.
            current = self._read_until(self._setting_multiplier_value)
            if current is None or current == multiplier or (current < multiplier) != upward:
                break
            step = multiplier_presses(current, multiplier)[0]
            self._click_setting_step(step)  # 不用确认：每按一次都回读，没到就再按

        for look in range(3):
            if look:
                self.sleep(0.4)
            if self._setting_multiplier_matches(multiplier):
                return True
        # Not read as the target here: 确认 is judged by the main popup's
        # multiplier and the cost on 战斗开始, which must both agree.
        self.info_set("PVP 倍率 OCR", "未确认")
        self.log_info(
            f"镜中之战：倍率设置里没读到 {multiplier}，按确认后看主弹窗和战斗开始的消耗。"
        )
        return True

    def _confirm_setting_multiplier(self, multiplier: int, last_round: bool = True) -> bool:
        # BUG-20260906-01：确认点击被吞时设置弹窗不关、主弹窗回读不变；仅在
        # 设置弹窗仍开着时重试确认，弹窗已关则不盲重试（避免误点主弹窗）。
        # A player's run (v0.1.17, 1920×1080 windowed, 2026-10-10) pressed
        # three times and stopped twice with the dialog "still open".  The old
        # check read 鲜血鸡尾酒…消耗量, and the main popup's 鲜血鸡尾酒 row
        # sits in the same area (no frame of it yet, so inferred).  Now the
        # read 确认 is pressed (the fixed point when unread), the dialog counts
        # as open only by its own 确认 / value, and a closed dialog whose
        # main value is not read is confirmed by the cost on 战斗开始
        # (checked again before the start in any case).
        for attempt in range(1, PVP_CLICK_VERIFY_ATTEMPTS + 1):
            if not self._click_ocr_pattern_center(  # 不用确认：循环里倍率没对上就重点
                PVP_SETTING_CONFIRM_PATTERNS,
                name="PVP 倍率确认",
                roi=self._setting_confirm_roi(),
                after_sleep=1.0,
            ) and self._setting_confirm_point_is_safe():
                self._click_setting_point(  # 不用确认：循环里倍率没对上就重点
                    PVP_MULTIPLIER_CONFIRM_SCREEN_POINT,
                    after_sleep=1.0,
                )
            if self._multiplier_matches(multiplier, timeout=4.0):
                return True
            if not self._setting_dialog_open(multiplier):
                if self._start_cost_is(multiplier):
                    self.log_info(
                        f"镜中之战：倍率处没读到 {multiplier}，"
                        f"战斗开始上每场消耗是 {multiplier}，倍率已设好。"
                    )
                    return True
                break
            if attempt >= PVP_CLICK_VERIFY_ATTEMPTS:
                break
            self.log_info(f"镜中之战：倍率确认第{attempt}次点击未生效，重试。")

        if not last_round:
            return False
        return self._multiplier_round_failed(multiplier)

    def _setting_dialog_open(self, multiplier: int) -> bool:
        """The 倍率 setting dialog is still up: its own 确认 or its value.

        Not by 设置: the main popup's 「设置鲜血鸡尾酒消耗量」 row and its
        「…设置为1~40倍」 line sit in the same area (a player's frame,
        v0.1.21 2026-10-11), so the closed dialog looked open and 确认 was
        pressed again on the main popup's battle-count bar.
        """
        # Read text is joined: the anchored pattern is for one box only.
        found, _text = self._wait_for_ocr_patterns(
            [r"确[认定]"],
            timeout=1.0,
            name="PVP 倍率确认",
            roi=self._setting_confirm_roi(),
        )
        return found or self._setting_multiplier_matches(multiplier)

    def _start_cost_is(self, multiplier: int) -> bool:
        """Two looks at 战斗开始 agree that one battle costs ``multiplier``."""

        def cost():
            return self._start_cost_on(self.capture_frame())

        first = self._read_until(cost)
        if first != multiplier:
            return False
        self.sleep(0.4)
        return self._read_until(cost) == multiplier

    def _multiplier_seen(self) -> str:
        """What the screen showed where the multiplier is set, for the log."""
        frame = self.capture_frame()
        value = self._ocr_text(
            frame, name="PVP 倍率", roi=self._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI)
        )
        title = self._ocr_text(
            frame,
            name="PVP 倍率设置",
            roi=self._setting_title_roi(),
        )
        button = self._ocr_text(
            frame, name="PVP 倍率确认", roi=self._setting_confirm_roi()
        )
        return (
            f"当时倍率处读到「{value or '-'}」，标题处「{title[:20] or '-'}」，"
            f"确认处「{button[:12] or '-'}」。"
        )

    def _setting_multiplier_value(self) -> int | None:
        frame = self.capture_frame()
        text = self._ocr_text(
            frame,
            name="PVP 倍率设置值",
            roi=self._setting_value_roi(),
        )
        return parse_multiplier(text)

    def _battle_count_value(self) -> int | None:
        text = self._ocr_text(self.capture_frame(), name="PVP 战斗次数", roi=PVP_COUNT_ROI)
        self.info_set("PVP 战斗次数 OCR", text or "-")
        self._battle_count_text = text
        return parse_battle_count(text)

    def _set_battle_count(self, count: int) -> int | None:
        """Step the count toward ``count``; return where it ended (None: unread).

        With only free cocktails the game caps the count at what the free
        pool covers.  A press that leaves the count unchanged means that cap:
        stop there (live 2026-09-28: 30 presses against a cap of 2 froze the
        screen for 15 s and the run was cancelled).  A swallowed press leaves
        it unchanged too, so the cap is taken only after one more press.
        """
        self.info_set("当前阶段", f"设置战斗次数 {count}")
        self._click_reference(*PVP_COUNT_MIN_POINT, after_sleep=0.6)  # 不用确认：下面读到比目标多就再按一次 MIN
        min_again = True
        for _ in range(30):
            current = self._read_until(self._battle_count_value)
            if current is None:
                return None
            step = adjust_step(current, count, 10)
            if step is None:
                return current
            if step_moves(step, 10) < 0:
                if min_again:
                    # Above the target right after MIN: the press was not
                    # taken (MIN never leaves more than any count asked).
                    # Pressing MIN again is harmless.
                    min_again = False
                    self.log_info(
                        f"镜中之战：按了 MIN 后战斗次数读到 {current}，比要的 {count} 多，再按一次 MIN。"
                    )
                    self._click_reference(*PVP_COUNT_MIN_POINT, after_sleep=0.6)  # 不用确认：这就是 MIN 的补点，下一轮再读
                    continue
                # Counted up from MIN: a step back down is a misread, and
                # stepping on would go round in a loop (see the multiplier).
                return current
            min_again = False  # only the read right after MIN can show a MIN not taken
            if self.press_and_confirm(
                "镜中之战「战斗次数」",
                lambda: self._click_reference(*PVP_COUNT_STEP_POINTS[step], after_sleep=0.4),
                lambda: self._battle_count_value() not in (None, current),
                patient=False,
                still_before=lambda: self._battle_count_value() == current,
                timeout=PVP_COUNT_CONFIRM_SECONDS,
            ):
                continue
            after = self._read_until(self._battle_count_value)
            if after is None or after == current:
                # Unchanged after the second press too: the free cocktails' cap.
                return after
        return self._battle_count_value()

    def _select_battle_count(self, multiplier: int) -> bool:
        config = getattr(self, "config", None) or {}
        count = battle_count_setting(config.get("战斗场数", BATTLE_COUNT_MAX))
        override = getattr(self, "_battle_count_override", None)
        if override:
            count = override
        capped = capped_battle_count(multiplier, count)
        if capped != count:
            self.log_info(
                f"镜中之战：{multiplier} 倍 × {count} 场超过每天 {FREE_COCKTAILS_PER_DAY} 杯免费鸡尾酒，"
                f"改为 {capped} 场。"
            )
            count = capped
        if count <= 0:
            reached = self._select_max_battle_count(multiplier)
            if reached is None:
                return False
            count = reached
        else:
            reached = self._set_battle_count(count)
            if not reached or reached > count:
                self.log_info(f"镜中之战：未能把战斗次数设为 {count}。")
                return False
            if reached < count:
                self.log_info(f"镜中之战：免费鸡尾酒只够 {reached} 场（设置 {count} 场）。")
            count = reached
        return self._verify_free_cost(multiplier, count)

    def _read_until(self, reader, attempts: int = 3):
        """OCR drops digits now and then: retry a reader before giving up."""
        for attempt in range(attempts):
            value = reader()
            if value is not None:
                return value
            if attempt + 1 < attempts:
                self.sleep(0.4)
        return None

    def _confirm_read(self, first, reader):
        """A read that would stop the day is taken again: a dropped digit
        (40 -> 4) on one frame ended PVP early. Any disagreement is None,
        i.e. do not fight (and do not call the day done either)."""
        self.sleep(0.4)
        second = self._read_until(reader)
        if second != first:
            self.log_info(f"镜中之战：免费鸡尾酒两次读数不一致（{first} / {second}），不开打。")
            return None
        return first

    def _verify_free_cost(self, multiplier: int, count: int) -> bool:
        """Only start when every battle is paid from free cocktails.

        The start button shows the per-battle cost ("10倍战斗开始 🍹10"), so it
        must equal the multiplier; the whole run costs multiplier x the count
        shown in the dialog, which must not exceed the free pool (a/40).
        """

        def per_battle():
            return self._start_cost_on(self.capture_frame())

        free_text = ""

        def free_pool():
            nonlocal free_text
            free_text = self._ocr_text(
                self.capture_frame(), name="PVP 免费鸡尾酒", roi=PVP_FREE_COCKTAIL_ROI
            )
            return parse_free_cocktails(free_text)

        cost = self._read_until(per_battle)
        free = self._read_until(free_pool)
        battles = self._read_until(self._battle_count_value)
        if free is not None and battles is not None and multiplier * battles > free:
            free = self._confirm_read(free, free_pool)
        switch_on = self._free_ap_switch_on()
        total = multiplier * battles if battles is not None else None
        self.info_set(
            "PVP 消耗核对",
            f"每场 {cost} / 场数 {battles} / 合计 {total} / 免费 {free} / "
            f"免费开关 {'开' if switch_on else '关'}",
        )
        problems = []
        if not switch_on:
            problems.append("仅使用免费鲜血鸡尾酒未开启")
        # Which number and what was read go into the message (player v0.2.11
        # 2026-10-24: 「读不到每场消耗、场数或免费鸡尾酒数」 could not say which).
        # The reason, not just 「读不到」 (Leo 2026-10-24 「錯誤要寫原因」).
        unread = []
        if cost is None:
            start_text = " | ".join(t for t in getattr(self, "_start_cost_texts", ()) or () if t)
            unread.append(
                f"「战斗开始」按钮上没认出每场花几杯（读到：{start_text or '没有字'}）"
            )
        if battles is None:
            count_text = getattr(self, "_battle_count_text", "") or ""
            unread.append(f"没认出「自动战斗N次」的场数（读到：{count_text or '没有字'}）")
        if free is None:
            unread.append(free_cocktails_problem(free_text))
        if unread:
            problems.extend(unread)
        else:
            if cost != multiplier:
                problems.append(f"每场消耗 {cost} 不等于倍数 {multiplier}")
            if count > 0 and battles != count:
                problems.append(f"场数 {battles} 不是设置的 {count}")
            if total > free:
                problems.append(f"合计 {total} 超过免费鸡尾酒 {free}")
                if len(problems) == 1 and free < multiplier:
                    # Not even one battle is free: the day is simply done.
                    self._free_cocktails_short = True
                    self.log_info(
                        f"镜中之战：免费鸡尾酒只剩 {free}，不够 {multiplier} 倍打一场。"
                    )
                    return False
        if problems:
            self.log_warning(f"镜中之战：{'；'.join(problems)}，取消本次战斗。", notify=True)
            return False
        self._verified_battles = battles
        # 战斗开始 is pressed again only while this count is still shown.
        self._verified_free = free
        return True

    def _start_cost_on(self, frame) -> int | None:
        """The per-battle cost on 战斗开始 (None: unread)."""
        # A lone thin "1" after the cocktail icon is lost at 2K (live
        # 2026-09-29, 1x fallback): read the button enlarged as well.
        # YES-BD2 #148 (v0.5.55, 1080p 1倍): 「战斗开始 🍹 1」 read as only
        # 「战斗开始」 at 1x and 2x; 3x reads the 1 (player's frame).
        texts = []
        self._start_cost_texts = texts
        for scale in START_COST_SCALES:
            text = self._ocr_text(
                frame, name="PVP 战斗开始", roi=PVP_START_BUTTON_ROI, ocr_scale=scale
            )
            texts.append(text)
            cost = parse_start_cost(text)
            if cost is not None:
                return cost
        self.info_set("PVP 战斗开始 OCR", " | ".join(t or "-" for t in texts))
        return None

    def _select_max_battle_count(self, multiplier: int) -> int | None:
        """MAX: as many battles as the free cocktails on screen pay for, at
        most 40 cocktails (Leo 2026-10-05), set and read back like a chosen
        count.  The count reached, or None (nothing is started).

        YES-BD2 #63 (2026-10-28): 1倍 with MAX fought one battle.  The game's
        MAX was pressed once at its place and never read back, and the check
        after it only asked that the cocktails cover the count shown, so the
        dialog's 「自动战斗1次」 passed.  (Inferred: the press was swallowed;
        the player sent no log.)  With more than 40 free cocktails the game's
        MAX would also have gone past 40.
        """
        self.info_set("当前阶段", "选择最大战斗次数")
        free_text = ""

        def free_pool():
            nonlocal free_text
            free_text = self._ocr_text(
                self.capture_frame(), name="PVP 免费鸡尾酒", roi=PVP_FREE_COCKTAIL_ROI
            )
            return parse_free_cocktails(free_text)

        free = self._read_until(free_pool)
        if free is None:
            problem = free_cocktails_problem(free_text)
            self.log_warning(
                f"镜中之战：场数选了 MAX，要先看免费鸡尾酒有几杯，{problem}，取消本次战斗。",
                notify=True,
            )
            return None
        # The battles are set from this number and the day is done after
        # them: one frame's dropped digit (40 -> 4) fights 4 instead of 40,
        # or at 10倍 ends the day at once.  It counts once a second read
        # agrees; a third look outvotes a glitch in either of the first two.
        reads = [free]
        agreed = None
        for _ in range(2):
            self.sleep(0.4)
            again = self._read_until(free_pool)
            if again is not None and again in reads:
                agreed = again
                break
            reads.append(again)
        seen = " / ".join("没读出" if value is None else str(value) for value in reads)
        if agreed is None:
            self.log_warning(
                f"镜中之战：场数选了 MAX，要先看免费鸡尾酒有几杯，读了 {len(reads)} 次"
                f"没有两次一样（{seen}），不知道该设几场，取消本次战斗。",
                notify=True,
            )
            return None
        free = agreed
        if len(reads) > 1:
            self.log_info(
                f"镜中之战：免费鸡尾酒读了 {len(reads) + 1} 次（{seen} / {free}），按 {free} 杯算。"
            )
        target = min(free, FREE_COCKTAILS_PER_DAY) // max(1, int(multiplier))
        if target < 1:
            self._free_cocktails_short = True
            self.log_info(f"镜中之战：免费鸡尾酒只剩 {free}，不够 {multiplier} 倍打一场。")
            return None
        self.log_info(
            f"镜中之战：场数 MAX，免费鸡尾酒 {free} 杯、{multiplier} 倍，设为 {target} 场。"
        )
        reached = self._set_battle_count(target)
        if not reached or reached > target:
            self.log_info(f"镜中之战：未能把战斗次数设为 {target}（MAX）。")
            return None
        if reached < target:
            self.log_info(f"镜中之战：免费鸡尾酒只够 {reached} 场（MAX 算出 {target} 场）。")
        return reached

    def _multiplier_matches(self, multiplier: int, timeout: float = 2.0) -> bool:
        return self._multiplier_reads(
            multiplier,
            self._mf_roi(*PVP_MULTIPLIER_OCR_REFERENCE_ROI),
            PVP_MULTIPLIER_WIDER_GROW,
            "PVP 倍率",
            timeout,
        )

    def _multiplier_reads(
        self,
        multiplier: int,
        roi: tuple[int, int, int, int],
        grow: tuple[int, int, int, int],
        name: str,
        timeout: float,
    ) -> bool:
        """``multiplier`` read in ``roi``, else once more with room around it."""
        patterns = [rf"^{multiplier}$", rf"^{multiplier}倍$"]
        found, text = self._wait_for_ocr_patterns(
            patterns,
            timeout=timeout,
            name=name,
            roi=roi,
            normalize_multiplier=True,
        )
        if not found:
            labels = [
                label
                for label, _confidence in self._ocr_entries(
                    self.capture_frame(),
                    f"{name}（放宽范围）",
                    self._grown_roi(roi, grow),
                )
            ]
            # One box at a time, as in the small box: a neighbour is its own box.
            found = any(
                self._matches_any(self._normalize_multiplier_text(label), patterns)
                for label in labels
            )
            if found or not text:
                text = " ".join(labels)
        self._multiplier_last_text = text
        self.info_set("PVP 倍率 OCR", text or "-")
        return found

    @staticmethod
    def _grown_roi(
        roi: tuple[int, int, int, int], grow: tuple[int, int, int, int]
    ) -> tuple[int, int, int, int]:
        x, y, width, height = roi
        left, top, right, bottom = grow
        new_x, new_y = max(0, x - left), max(0, y - top)
        return new_x, new_y, x + width + right - new_x, y + height + bottom - new_y

    def _setting_multiplier_matches(self, multiplier: int) -> bool:
        return self._multiplier_reads(
            multiplier,
            self._setting_value_roi(),
            PVP_SETTING_VALUE_WIDER_GROW,
            "PVP 倍率设置值",
            0.8,
        )

    def _wait_result_and_leave(self, multiplier: int) -> bool:
        self.info_set("当前阶段", "等待战斗结算")
        # The count read in the dialog before 战斗开始; else the most the
        # multiplier allows.
        battles = getattr(self, "_verified_battles", None) or max(
            1, FREE_COCKTAILS_PER_DAY // max(1, int(multiplier))
        )
        result_timeout = self._result_wait_timeout(battles)
        patterns = self._pvp_result_patterns(battles)
        result_roi = self._screen_reference_roi_to_reference_roi(PVP_RESULT_SCREEN_ROI)
        result_found, result_text = self._wait_for_ocr_pattern_majority(
            patterns,
            min_matches=4,
            timeout=PVP_BATTLE_STUCK_SECONDS,
            name="PVP 结算",
            roi=result_roi,
            extra_wait_patterns=[
                (
                    PVP_BATTLE_ONGOING_PATTERN,
                    self._mf_roi(*PVP_BATTLE_ONGOING_OCR_REFERENCE_ROI),
                    "PVP 战斗中 OCR",
                )
            ],
            max_timeout=result_timeout * PVP_RESULT_WAIT_CAP_FACTOR,
            server_error_check=True,
        )
        self.info_set("PVP 结算 OCR", result_text or "-")
        if not result_found and (
            getattr(self, "_server_error_note", "") or self._close_server_error()
        ):
            # Closed with its 确认; run() leaves 镜中之战 and says why.
            return False
        if not result_found:
            self.log_warning("镜中之战：等待战斗结算超时，尝试离开结算画面。")
            self._leave_result_after_timeout(patterns, result_roi)
            return False

        self._close_result_page()
        if not self._click_leave_button():  # 不用确认：没看到离开，按结算字样再关一次再找离开
            # The ✕ was dropped: the result stays up and 离开 never shows.
            self.log_info("镜中之战：关了结算后没看到「离开」，结算还在就再关一次。")
            return self._leave_result_after_timeout(patterns, result_roi)
        if not self._ensure_pvp_hub_after_leave():
            return False
        return self._return_home_from_pvp_hub()

    # ---- 背景模式 / 重复战斗 on 主页 (game update 2026-12-05) ----

    def _repeat_state_on(self, frame) -> RepeatState | None:
        """The 重复战斗 icon (left grid) and the PVP card (bottom right) on one
        frame: running, finished, or None when neither shows it."""
        if frame is None:
            return None
        icon = self._ocr_text(frame, name="PVP 重复战斗图标", roi=PVP_REPEAT_ICON_REFERENCE_ROI)
        card = self._ocr_text(frame, name="PVP 重复战斗卡带", roi=PVP_REPEAT_CARD_REFERENCE_ROI)
        state = home_state(
            icon,
            card,
            lambda: self._ocr_text(frame, name="PVP 最近卡带标志", roi=HOME_RECENT_LOGO_ROI),
            lambda: icon_mode(frame),
        )
        if state is not None:
            self.info_set(
                "PVP 重复战斗",
                f"{state.mode or '分不出是哪个玩法'} {state.words()}"
                f"（图标：{icon or '-'}；卡带：{card or '-'}）",
            )
        return state

    def _repeat_is_ours(self, repeat: RepeatState | None) -> bool:
        """After 开始战斗: this 重复战斗 on 主页 is the one just started.  With
        another mode's battles there before the start, only 镜中之战's own
        card or icon picture says so (the words are the same for both)."""
        if repeat is None:
            return False
        if repeat.of(MODE_PVP) is not None:
            return True
        return repeat.mode is None and getattr(self, "_other_repeat", None) is None

    def _repeat_of_pvp(self, repeat: RepeatState | None) -> RepeatState | None:
        """With 黄金竞技场 there too, the one icon shows both modes in turns:
        keep looking for one round and answer with 镜中之战's own state, else
        with what was seen first."""
        first = repeat
        for look in range(PVP_REPEAT_TURN_LOOKS):
            if repeat is not None:
                own = repeat.of(MODE_PVP)
                if own is not None:
                    if first is not None and first.mode == MODE_ARENA and own.other is None:
                        own = replace(own, other=replace(first, other=None))
                    return own
            if first is None or first.mode != MODE_ARENA or look == PVP_REPEAT_TURN_LOOKS - 1:
                break
            self.sleep(PVP_REPEAT_TURN_EVERY)
            repeat = self._repeat_now()
        return first

    def _cancel_repeat_dialog(self, frame, boxes) -> bool:
        """The game asks whether to stop the battles in the background: 取消
        (确认 would stop them), and remember whose they are."""
        cancel = interrupt_cancel_box(boxes)
        point = self._ocr_box_center(cancel) if cancel is not None else None
        if point is None:
            return False
        self._repeat_dialog_mode = interrupt_mode(boxes) or ""
        self.log_info(
            f"镜中之战：游戏问要不要停止{self._repeat_dialog_mode or '后台'}的自动战斗，按「取消」，不停它。"
        )
        height, width = frame.shape[:2]
        self.operate_click(  # 不用确认：没按到也会由回主页流程再按取消
            point[0] / width, point[1] / height, after_sleep=1.0
        )
        return True

    def _stopped_by_repeat_dialog(self) -> bool:
        """镜中之战 already fights in the background: nothing left to do.
        Another mode does: 镜中之战 was NOT fought, and the report says so."""
        if self._repeat_dialog_mode == MODE_PVP:
            note = "游戏里的镜中之战重复战斗还在后台进行"
            self.info_set("状态", f"{note}。")
            self.log_info(f"镜中之战：{note}，这次不再开打。")
            self.done_already(note)
            return self.home_after_done("镜中之战")
        other = self._repeat_dialog_mode or "别的玩法"
        note = f"{other}还在后台打，要先停掉它才能打镜中之战，没有停它；等它打完再跑一次镜中之战"
        self.info_set("状态", f"镜中之战失败：{note}。")
        self.log_warning(f"镜中之战：{note}。")
        run_report.add_skip_note(note)
        return False

    def _repeat_now(self) -> RepeatState | None:
        return self._repeat_state_on(self.capture_frame())

    def _background_home_seen(self) -> bool:
        """After 开始战斗 with 背景模式: 主页 with the 重复战斗 icon (True) or
        the battle screen in front (False).  Loading only stretches the wait."""
        self.info_set("当前阶段", "确认背景开打（回到主页）")
        self._start_notice_clears = 0
        wait = ProgressWait(
            monotonic(),
            stuck=PVP_BACKGROUND_HOME_SECONDS,
            cap=max(PVP_BACKGROUND_HOME_SECONDS, LOADING_MAX_SECONDS),
        )
        while True:
            frame = self.capture_frame()
            loading = is_loading_dark(frame)
            if not loading:
                repeat = self._repeat_state_on(frame)
                if self._repeat_is_ours(repeat):
                    self._repeat_seen = repeat.of(MODE_PVP) or repeat
                    return True
                if started_toast_read(self._ocr_text(frame, name="PVP 背景开打提示")):
                    return True
                battle = self._ocr_text(
                    frame,
                    name="PVP 战斗中",
                    roi=self._mf_roi(*PVP_BATTLE_ONGOING_OCR_REFERENCE_ROI),
                )
                if self._matches_any(battle, [PVP_BATTLE_ONGOING_PATTERN]):
                    self.log_info("镜中之战：开了背景模式，游戏却在前台开打，照旧等结算。")
                    return False
                if self._clear_notice_over_home(frame):
                    self.sleep(0.5)
                    continue
            if wait.over(None, monotonic(), loading=loading):
                self.log_info(
                    "镜中之战：开了背景模式，按开始后没看到主页的「重复战斗」，照旧等结算。"
                )
                return False
            self.sleep(0.5)

    def _clear_notice_over_home(self, frame) -> bool:
        """The game shows a picture notice on its way back to 主页 (2K
        2026-12-25, 「MERRY CHRISTMAS」): 主页 is dimmed under it, the 重复战斗
        icon can't be read and the fight was reported as failed.  Tapped
        away the way the login does; True while one is up."""
        clears = getattr(self, "_start_notice_clears", 0)
        if clears >= PVP_START_NOTICE_CLEARS:
            return False
        _confirmed, left_hits, brightness, gacha_text = self._home_confirmation_signals(frame)
        if not self.clear_temporary_home_announcement_if_needed(
            left_hits=left_hits,
            required_left_hits=HOME_LEFT_COLUMN_REQUIRED_HITS,
            brightness=brightness,
            brightness_threshold=self._home_p95_threshold(),
            gacha_ocr_text=gacha_text,
            context="镜中之战背景开打后回到主页",
        ):
            return False
        self._start_notice_clears = clears + 1
        return True

    def _background_started(self, multiplier: int) -> bool:
        """Leo 2026-12-05 「按下背景模式然後戰鬥後就可以放著不管進行下個動作了」:
        the battles go on at 主页, so 镜中之战 is done here; the result is
        opened later (finish_background_battle)."""
        battles = getattr(self, "_verified_battles", None)
        repeat = getattr(self, "_repeat_seen", None)
        if repeat is not None and repeat.total:
            battles = repeat.total
        self.background_pending = True
        self._background_battles = battles
        self._background_started_at = monotonic()
        count = f" {battles} 场" if battles else ""
        if repeat is None and battles:
            repeat = RepeatState(RUNNING, 0, battles)
        self._report_progress(repeat)
        self.info_set("状态", f"已用背景模式开打{count}，游戏在后台继续打。")
        self.log_completion(
            f"镜中之战：已用背景模式开打{count}（{multiplier} 倍），"
            "游戏在主页后台继续打，不等结算，接着做下一项。"
        )
        return True

    def _report_progress(self, repeat: RepeatState | None) -> None:
        """「后台战斗 17/20」 on the report row; the latest look replaces the last."""
        if repeat is None:
            return
        count = repeat.count_words()
        if repeat.total:
            self._repeat_total_seen = repeat.total
        if repeat.done and not count:
            # The finished icon reads only 「完成 自动战斗」, no N/M (Leo's 4K
            # 简中 daily 2026-12-05: report showed 「后台战斗已打完」 without
            # 28/28): fall back to the total seen earlier or the battles set
            # at start, so the row still says how many were played.
            total = getattr(self, "_repeat_total_seen", None) or getattr(
                self, "_background_battles", None
            )
            if total:
                count = f"{total}/{total}"
        if repeat.done:
            note = f"{PVP_REPORT_PREFIX}已打完" + (f" {count}" if count else "")
        else:
            note = f"{PVP_REPORT_PREFIX} {count}" if count else f"{PVP_REPORT_PREFIX}进行中"
        try:
            if not run_report.replace_note(PVP_REPORT_ROW, PVP_REPORT_PREFIX, note):
                run_report.add_current_note(note)
        except Exception:
            pass

    def _repeat_before_start(self) -> bool:
        """At 主页 before going in: a 镜中之战 重复战斗 still running means
        today's battles were started already (True = done, nothing else
        pressed); a finished one is opened and closed first so it never stays
        behind.  黄金竞技场 shows the same icon and words (player via Leo
        2026-12-27): only 镜中之战's card or icon picture counts as ours, anything else
        goes on into 镜中之战."""
        repeat = self._repeat_now()
        if repeat is None:
            return False
        if repeat.running and repeat.mode is None:
            self.sleep(PVP_REPEAT_LOOK_EVERY)  # 标志没认出来：再看一次
            repeat = self._repeat_now() or repeat
        repeat = self._repeat_of_pvp(repeat)
        self._other_repeat = repeat.other
        own = getattr(self, "_own_battles", None)
        if repeat.running and repeat.mode is None and own and repeat.total == own:
            repeat = replace(repeat, mode=MODE_PVP)
        if repeat.running and repeat.mode != MODE_PVP:
            self._other_repeat = repeat
            self.log_info(
                f"镜中之战：主页有{repeat.words()}，"
                + (f"是{repeat.mode}的" if repeat.mode else "看不出是哪个玩法的")
                + "，不当成镜中之战，照常进去打。"
            )
            return False
        if repeat.running:
            note = "游戏里的镜中之战重复战斗还在后台进行"
            self.info_set("状态", f"{note}。")
            self.log_info(f"镜中之战：{note}（{repeat.words()}），这次不再开打。")
            self.done_already(note)
            return True
        if not self._open_repeat_result(repeat):
            # Its icon stays on 主页: after 开始战斗 it is not the new one.
            self._other_repeat = repeat
        return False

    def _repeat_result_patterns(self) -> list[str]:
        # 简中 (live 2026-12-05): 反复战斗结果 胜利分2667 已完成3次的战斗。
        # 攻击战绩 积分变化 斗魂奖牌总获得量; 繁中: 重複戰鬥結果 積分2610 …
        # 攻擊戰績 積分變化 鬥志的獎牌總獲得量.
        return [
            r"反复战斗结果",
            r"胜利分",
            r"已完成.*次.*战斗",
            r"攻击(成绩|战绩)",
            r"积分变化",
            r"(斗魂|斗志的?)奖牌.*获得量",
        ]

    def _repeat_popup_text(self) -> str:
        roi = self._screen_reference_roi_to_reference_roi(PVP_RESULT_SCREEN_ROI)
        return self._ocr_text(self.capture_frame(), name="PVP 后台战斗结果", roi=roi)

    def _repeat_popup_up(self) -> bool:
        """The result, or the question whether to stop battles still going."""
        text = self._repeat_popup_text()
        return interrupt_read(text) or self._repeat_result_up(text)

    def _repeat_result_up(self, text: str | None = None) -> bool:
        if text is None:
            text = self._repeat_popup_text()
        hits = self._ocr_pattern_match_count(text, self._repeat_result_patterns())
        if hits:
            self.info_set("PVP 后台战斗结果 OCR", text)
        return hits >= PVP_RESULT_PARTIAL_MATCHES

    def _open_repeat_result(self, repeat: RepeatState) -> bool:
        """Press the finished 重复战斗 icon, then the result's ✕ (Leo
        2026-12-05 「打完後會顯示完成」「點下後會顯示結果」).

        With both modes there the icon takes turns (live 2026-12-28): the
        press waits for ``repeat``'s own turn; should the other one be hit
        all the same, its question is answered with 取消 (its result with ✕)
        and the press made once more."""
        mode = repeat.mode
        turning = repeat.other is not None or getattr(self, "_other_repeat", None) is not None
        self.info_set("当前阶段", "打开后台战斗结果")
        self.log_info(f"镜中之战：主页显示{mode or ''}{repeat.words()}，点开看结果再关掉。")
        for last in (False, True):
            opened = self.press_and_confirm(
                "镜中之战「重复战斗完成」图标",
                lambda: self._click_repeat_icon(after_sleep=1.0, mode=mode, turning=turning),
                self._repeat_popup_up,
                still_before=lambda: self._repeat_now() is not None and not self._repeat_popup_up(),
                timeout=PVP_REPEAT_RESULT_SECONDS,
                poll=0.5,
            )
            if not opened:
                self.log_info("镜中之战：点了「重复战斗」图标没看到结果，留给玩家自己点开。")
                self._back_home_after_repeat_press()
                return False
            if self._cancel_repeat_question():
                turning = True
                if last:
                    self.log_info("镜中之战：图标两次都点到还在打的玩法，结果留给玩家自己点开。")
                    return False
                continue
            closed = self.press_and_confirm(
                "镜中之战「后台战斗结果」✕",
                lambda: self._click_screen_reference(  # 不用确认：外层 press_and_confirm 看结果是否关掉
                    *PVP_RESULT_CLOSE_SCREEN_POINT,
                    after_sleep=1.0,
                ),
                lambda: not self._repeat_result_up(),
                eager=True,
                still_before=self._repeat_result_up,
                timeout=PVP_REPEAT_RESULT_SECONDS,
                poll=0.5,
            )
            if not closed:
                self.log_warning("镜中之战：后台战斗结果按 ✕ 没关掉。")
                return False
            if not self._repeat_result_left(mode):
                break
            turning = True
            if last:
                self.log_info(f"镜中之战：{mode}的结果还在主页，留给玩家自己点开。")
                return False
            self.log_info(f"镜中之战：刚才关掉的是另一个玩法的结果，{mode}的还在，再点一次。")
        self.log_info("镜中之战：后台战斗结果已看过并关掉。")
        if mode != MODE_ARENA:
            self.background_pending = False
        return True

    def _cancel_repeat_question(self) -> bool:
        """The icon was pressed while it showed a mode still fighting: 取消."""
        if not interrupt_read(self._repeat_popup_text()):
            return False
        frame = self.capture_frame()
        boxes = self._ocr_boxes(frame, name="PVP 中断询问") if frame is not None else []
        before = getattr(self, "_repeat_dialog_mode", None)
        pressed = self._cancel_repeat_dialog(frame, boxes)
        # Only 主页's icon asked: nothing kept 镜中之战 from starting.
        self._repeat_dialog_mode = before
        if not pressed:
            self.close_known_popup("镜中之战「重复战斗中断」", info_only=True)
        return True

    def _repeat_result_left(self, mode: str | None) -> bool:
        """After a result was closed: ``mode``'s finished one is still there
        (seen twice, 主页 can lag a frame behind).  No icon at all, seen
        twice, means nothing is left."""
        seen = gone = 0
        for look in range(PVP_REPEAT_TURN_LOOKS):
            if look:
                self.sleep(PVP_REPEAT_TURN_EVERY)
            repeat = self._repeat_now()
            if repeat is None or mode is None:
                gone += 1
                if gone >= 2:
                    return False
                continue
            left = repeat.of(mode)
            seen += left is not None and left.done
            if seen >= 2:
                return True
            if repeat.mode == MODE_ARENA:
                self._other_repeat = repeat  # 开打后还会轮到它，不当成刚开的
        return False

    def _click_repeat_icon(
        self, after_sleep: float = 1.0, *, mode: str | None = None, turning: bool = False
    ) -> bool:
        """Press the 重复战斗 icon at its word's own place in the OCR box,
        not the box's centre: 「公会联合战重复战斗」 came as one box on the 2K
        daily 2026-12-18 and its centre (405,196) opened the 亲密度 page."""
        frame = self.capture_frame()
        if frame is None:
            return False
        roi = PVP_REPEAT_ICON_REFERENCE_ROI
        boxes = self._ocr_boxes(frame, name="PVP 重复战斗图标", roi=roi)
        left, top, _ = self._roi_frame(frame, roi)
        frame_height, frame_width = frame.shape[:2]
        for box in boxes:
            text = to_simplified(str(getattr(box, "name", "")))
            if not has_repeat_word(text):
                continue
            local_point = icon_press_point(box, text)
            if local_point is None:
                continue
            point = (left + local_point[0], top + local_point[1])
            if not wait_icon_turn(self.capture_frame, mode, turning=turning, sleep=self.sleep):  # 有备案：已经等了约 9 秒、两轮；press_and_confirm 会再点一次
                self.log_info(f"镜中之战：「重复战斗」图标一直没轮到{mode}，这次不点。")
                return False
            self.info_set("PVP 重复战斗图标点击", f"({point[0]:.0f},{point[1]:.0f}) 字：{text}")
            self._click_client(  # 不用确认：调用处 press_and_confirm 等结果弹窗
                int(round(point[0])),
                int(round(point[1])),
                frame_width,
                frame_height,
                after_sleep=after_sleep,
            )
            return True
        return False

    def _back_home_after_repeat_press(self) -> None:
        """The press may have opened another page (2K 2026-12-18: 亲密度);
        the next item starts from 主页, so go back now."""
        try:
            if self._repeat_now() is not None:
                return  # 有备案：图标还读得到 = 还在主页
            from src.tasks.recovery import recover_to_home

            self.log_info("镜中之战：按完「重复战斗」图标画面已经不是主页，先回主页。")
            recover_to_home(self)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_info(f"镜中之战：按完「重复战斗」图标回主页时出错：{exc!r}")

    def finish_background_battle(self, why: str = "") -> bool:
        """一键日常 calls this before 领取任务奖励 and at its end: one look at
        主页, and the result is opened only when the icon says 完成 (Leo
        2026-12-05 「要看到完成才點開 不然都不用管」).  Nothing is waited for.
        True when nothing is left."""
        if not getattr(self, "background_pending", False):
            return True
        self.info_set("当前阶段", "看后台重复战斗完成没有")
        try:
            from src.tasks.recovery import recover_to_home

            recover_to_home(self)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_info(f"镜中之战：回主页出错：{exc!r}")
        repeat = None
        for look in range(PVP_REPEAT_LOOKS):
            if look:
                self.sleep(PVP_REPEAT_LOOK_EVERY)
            repeat = self._repeat_now()
            if repeat is not None:
                break
        repeat = self._repeat_of_pvp(repeat)
        if repeat is None:
            self.log_info(f"镜中之战：{why or '收尾'}，主页没有「重复战斗」，不用管。")
            self.background_pending = False
            return True
        if not self._repeat_is_ours(repeat):
            self.log_info(
                f"镜中之战：{why or '收尾'}，主页的{repeat.words()}不能确定是镜中之战的，不动它。"
            )
            return False
        self._report_progress(repeat)
        if repeat.done:
            return self._open_repeat_result(repeat)
        self.log_info(f"镜中之战：{why or '收尾'}，{repeat.words()}，还没完成，不用管。")
        return False

    def _season_settling_toast(self, frame) -> bool:
        """「賽季結算時無法確認。」 floating at the top middle (one look)."""
        if frame is None:
            return False
        text = self._ocr_text(
            frame, name="PVP 赛季结算提示", roi=PVP_SEASON_SETTLING_TOAST_ROI
        )
        return self._settling_words_in(text, "PVP 赛季结算提示 OCR")

    def _settling_words_in(self, text: str, info_key: str) -> bool:
        """「赛季结算」/「结算中」 in ``text`` marks the season as settling."""
        if not self._matches_any(text, list(PVP_SEASON_SETTLING_TOAST_WORDS)):  # 有备案：没读到就看整个画面和左上角赛季行，都没有就看框没变（没花）才跳过
            return False
        self.info_set(info_key, text)
        self._season_settling_seen = True
        return True

    def _season_ended_shown(self) -> bool:
        """The press opened nothing: the toast may have faded, so look for
        it once more, then for 「結束」 in the season box at the top left."""
        frame = self.capture_frame()
        if frame is None:
            return False
        if self._season_settling_toast(frame):
            return True
        text = self._ocr_text(frame, name="PVP 赛季状态", roi=PVP_SEASON_ENDED_ROI)
        if not (
            self._matches_any(text, list(PVP_SEASON_ENDED_WORDS))
            or self._matches_any(text, list(PVP_SEASON_SETTLING_TOAST_WORDS))
            or season_time_gone(text)
        ):
            return False
        self.info_set("PVP 赛季状态 OCR", text)
        return True

    def _leave_season_settling(self, note: str = PVP_SEASON_SETTLING_NOTE) -> bool:
        """Season settling, or a 战斗开始 that started nothing: nothing was
        spent.  Close any dialog, step back to the hub and go home; 一键日常
        lists 镜中之战 as 跳过."""
        self.info_set("状态", f"{note}。")
        self.log_info(f"镜中之战：{note}，跳过，回主页。")
        run_report.add_skip_note(note)
        self.done_already(note)
        self._close_auto_battle_dialogs()
        self._click_reference(*PVP_STAGE_BACK_REFERENCE_POINT, after_sleep=1.0)  # 不用确认：下面等箱庭，没回到箱庭就按 H 回主页
        self._ensure_pvp_hub_after_leave()
        if self._return_home_from_pvp_hub():
            return True
        return self.home_after_done("镜中之战")

    def _close_server_error(self, frame=None):
        """Close a server notice (「当前并非赛季。，error:100019」) with its
        确认, the only button on it.  Returns the notice, or None when none is
        on screen.  Leo 2026-11-02: 「看到這種 就確認 然後退出 且要和用戶說賽季
        結算無法進行鏡中之戰」."""
        frame = self.capture_frame() if frame is None else frame
        if frame is None:
            return None
        error = known_popups.server_error(self._ocr_boxes(frame, "PVP 服务器提示"))
        if error is None:
            return None
        relogin_guard.note(error)
        note = known_popups.server_error_note(error)
        self._server_error_note = note
        self.info_set("PVP 服务器提示", f"{error.message} error:{error.code}" if error.code else error.message)
        self.log_warning(f"镜中之战：{note}，按「确认」关掉，退出镜中之战。", notify=True)
        run_report.add_skip_note(note)
        point = self._ocr_box_center(error.confirm)
        if point is not None:
            self._click_frame_point(frame, point, after_sleep=1.0)  # 不用确认：调用处循环两次，弹窗还在再按确认
        return error

    def _leave_after_server_error(self) -> bool:
        """After a server notice: leave the battle and go home.  The rest of
        一键日常 goes on from 主页; anything this cannot leave is left to the
        batch's way home (which closes such notices too)."""
        note = getattr(self, "_server_error_note", "") or "游戏弹出服务器提示"
        self.info_set("当前阶段", "服务器提示后退出")
        # What the game shows after this 确认 has not been seen yet
        # (不确定): a result page, the hub, or the title screen.  Each is
        # left the usual way; a second notice is closed the same way.
        for _ in range(2):
            if self._close_server_error() is None:
                break
        battles = getattr(self, "_verified_battles", None) or 1
        patterns = self._pvp_result_patterns(battles)
        roi = self._screen_reference_roi_to_reference_roi(PVP_RESULT_SCREEN_ROI)
        if self._leave_result_after_timeout(patterns, roi):
            self.info_set("状态", f"{note}，已回到主页。")
            self.log_completion(f"镜中之战：{note}，已退出并回到主页。")
            return True
        self.info_set("状态", f"{note}。")
        return False

    def _close_result_page(self) -> None:
        self.info_set("当前阶段", "关闭战斗结算")
        self.sleep(1.0)
        self._click_screen_reference(  # 不用确认：调用处没看到离开会按结算字样再关一次
            *PVP_RESULT_CLOSE_SCREEN_POINT,
            after_sleep=PVP_RESULT_CLOSE_AFTER_SECONDS,
        )

    def _leave_result_after_timeout(self, patterns: list[str], roi) -> bool:
        """Leave a result screen the wait did not confirm, the normal way.

        Recovery cannot press the result's ✕ or 离开, so a late or misread
        result used to stop 一键日常.  ✕ only when result labels are read
        now, 离开 only where it is read.
        """
        self.info_set("当前阶段", "结算超时，尝试离开")
        frame = self.capture_frame()
        text = self._ocr_text(frame, name="PVP 结算", roi=roi) if frame is not None else ""
        if self._ocr_pattern_match_count(text, patterns) >= PVP_RESULT_PARTIAL_MATCHES:
            self._close_result_page()
        if self._click_leave_button() and self._ensure_pvp_hub_after_leave():  # 不用确认：本身就是结算超时的补救
            return bool(self._return_home_from_pvp_hub())
        return False

    def _result_wait_timeout(self, battles: int) -> float:
        base_minutes = float(
            self.config.get("PVP 结算基准等待分钟", PVP_RESULT_BASE_MINUTES)
        )
        per_battle = base_minutes * 60.0 / FREE_COCKTAILS_PER_DAY
        return max(PVP_RESULT_MIN_WAIT_SECONDS, per_battle * max(1, int(battles)))

    def _pvp_result_patterns(self, battles: int) -> list[str]:
        completed_count = max(1, int(battles))
        return [
            r"反复战斗结果",
            r"胜利分",
            rf"已完成.*{completed_count}.*次.*战斗",
            r"攻击成绩",
            r"积分变化",
            r"斗魂奖牌.*获得量",
        ]

    def _click_leave_button(self) -> bool:
        # The result page comes after the battle ends: a load wait (Leo
        # 2026-10-15 「你單純等載入怎麼可以改成只等10秒」).
        # The result is itself an overlay this step reads: no popup closing.
        wait = load_wait(
            monotonic(), self._load_seconds("PVP 离开等待秒数"), before=scene_at_press(self), popups=False
        )
        last_text = ""
        while True:
            frame = self.capture_frame()
            combined_text, matched_point = self._leave_button_ocr(frame)
            last_text = combined_text or last_text
            self.info_set("PVP 离开 OCR", combined_text or "-")
            if matched_point is not None:
                self.info_set(
                    "PVP 离开点击",
                    f"OCR中心=({matched_point[0]:.0f},{matched_point[1]:.0f})",
                )
                self._click_frame_point(frame, matched_point, after_sleep=2.0)  # 不用确认：调用处 _ensure_pvp_hub_after_leave 没离开会重点离开
                return True

            if wait.over(frame, monotonic(), loading=is_loading_dark(frame)):
                break
            self.sleep(0.5)

        self.info_set("PVP 离开 OCR", last_text or "-")
        return False

    def _leave_button_ocr(
        self,
        frame,
    ) -> tuple[str, tuple[float, float] | None]:
        targets = (
            (
                "失败页",
                "pvp_leave_failure",
                PVP_FAILURE_LEAVE_REFERENCE_ROI,
            ),
            (
                "成功页",
                "pvp_leave_success",
                PVP_SUCCESS_LEAVE_REFERENCE_ROI,
            ),
        )
        ocr_results = []
        matched_point: tuple[float, float] | None = None
        for page_name, ocr_name, roi in targets:
            boxes = self._ocr_boxes(frame, ocr_name, roi=roi)
            text = " ".join(
                str(getattr(box, "name", ""))
                for box in boxes
                if getattr(box, "name", "")
            )
            ocr_results.append((page_name, text))
            leave_box = self._find_ocr_box(boxes, "离开")
            if matched_point is None and leave_box is not None:
                local_point = self._ocr_box_center(leave_box)
                if local_point is not None:
                    roi_left, roi_top, _roi_frame = self._roi_frame(frame, roi)
                    matched_point = (
                        roi_left + local_point[0],
                        roi_top + local_point[1],
                    )

        combined_text = " | ".join(
            f"{page_name}:{text or '-'}" for page_name, text in ocr_results
        )
        return combined_text, matched_point

    def _ensure_pvp_hub_after_leave(self) -> bool:
        self.info_set("当前阶段", "确认离开结果")
        timeout = float(self.config.get("PVP 返回箱庭等待秒数", 10.0))
        end_at = monotonic() + max(0.0, timeout)
        leave_retried = False
        confirm_retried = False
        passes = 0
        while True:
            passes += 1
            remaining = max(0.0, end_at - monotonic())
            if passes > 1 and remaining <= 0:
                # A flickering 确认 read used to loop here past the deadline.
                self.info_set("PVP 返回主页", "离开结算超时")
                return False
            state, text, point = self._wait_for_pvp_hub_or_confirm(
                timeout=remaining,
                return_on_leave=not leave_retried,
            )
            if state == "hub":
                return True

            if state == "leave" and point is not None and not leave_retried:
                frame = self.capture_frame()
                retry_text, retry_point = self._leave_button_ocr(frame)
                self.info_set("PVP 离开 OCR", retry_text or "-")
                leave_retried = True
                if retry_point is None:
                    self.info_set("PVP 离开点击", "重试前新帧未识别到离开，继续等待")
                    continue
                self.info_set(
                    "PVP 离开点击",
                    f"首次点击未生效，重试OCR中心=({retry_point[0]:.0f},"
                    f"{retry_point[1]:.0f})",
                )
                self._click_frame_point(frame, retry_point, after_sleep=2.0)  # 不用确认：这就是离开的补点
                continue

            if state == "leave":
                self.info_set("PVP 返回主页", "离开重试后仍停留在结算页")
                return False

            if state == "confirm":
                self.sleep(PVP_RANK_CONFIRM_SETTLE_SECONDS)
                frame = self.capture_frame()
                settled_text, settled_point = self._confirm_button_ocr(frame)
                text = settled_text or text
                self.info_set(
                    "PVP 升降级确认稳定",
                    (
                        f"{PVP_RANK_CONFIRM_SETTLE_SECONDS:.1f}秒后新帧"
                        + ("识别到确认"
                           if settled_point is not None
                           else "未再识别到确认")
                    ),
                )
                if settled_point is None:
                    self.info_set("PVP 升降级确认", "确认可能是动画瞬态，继续等待")
                    continue
                point = settled_point

                self.info_set(
                    "PVP 升降级确认",
                    f"稳定新帧OCR中心=({point[0]:.0f},{point[1]:.0f})",
                )
                self._click_frame_point(frame, point, after_sleep=1.0)  # 不用确认：没回箱庭会再看一次，确认还在就再按
                if self._wait_for_template(
                    PVP_MEDALS_TEMPLATE,
                    timeout=timeout,
                    name="PVP 箱庭",
                ):
                    return True
                if confirm_retried:
                    return False
                confirm_retried = True
                self.log_info("镜中之战：按了升降级确认没回箱庭，再看一次，确认还在就再按。")
                end_at = monotonic() + max(1.0, timeout)  # 自己等：同一个等待再给一轮
                continue

            break

        # hub/leave/confirm 三种状态都在循环内返回，能到达这里只会是等待超时。
        self.info_set("PVP 升降级确认 OCR", text or "-")
        self.info_set("PVP 返回主页", "未检测到 PVP 箱庭或升降级确认按钮")
        return False

    def _wait_for_pvp_hub_or_confirm(
        self,
        timeout: float,
        interval: float = 0.5,
        return_on_leave: bool = True,
    ) -> tuple[str, str, tuple[float, float] | None]:
        end_at = monotonic() + max(0.0, timeout)
        last_text = ""
        last_hub_score = -1.0
        last_leave_text = ""
        last_leave_point: tuple[float, float] | None = None
        reward_taps = 0
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()

            hub = self._match(frame, PVP_MEDALS_TEMPLATE)
            last_hub_score = hub.score
            self.info_set("PVP 箱庭", f"{hub.score:.3f}")
            if self._passes(hub, PVP_MEDALS_TEMPLATE):
                self.info_set("PVP 返回主页", "已回到 PVP 箱庭")
                return "hub", last_text, None

            text, kind, point = self._settlement_page_ocr(frame)
            last_text = text or last_text
            if kind == "confirm":
                return "confirm", text, point
            if kind == "reward" and reward_taps < PVP_REWARD_PAGE_MAX_TAPS:
                reward_taps += 1
                self.info_set("PVP 结算后奖励页", f"第{reward_taps}次点掉")
                self.log_info("镜中之战：打完回来出现赛季奖励页面，点画面关掉。")
                self._click_frame_point(  # 不用确认：循环里奖励页还在就再点，最多 PVP_REWARD_PAGE_MAX_TAPS 次
                    frame, point, after_sleep=PVP_SEASON_REWARD_AFTER_CLICK_SECONDS
                )
                # The tap and its wait must not use up the hub wait.
                end_at = max(end_at, monotonic() + max(1.0, timeout))
                continue

            leave_text, leave_point = self._leave_button_ocr(frame)
            if leave_point is not None:
                self.info_set("PVP 离开 OCR", leave_text)
                last_text = leave_text or last_text
                last_leave_text = leave_text
                last_leave_point = leave_point
                if return_on_leave:
                    return "leave", leave_text, leave_point
            else:
                last_leave_text = ""
                last_leave_point = None

            self.sleep(interval)

        self.info_set("PVP 箱庭", f"{last_hub_score:.3f}")
        if last_leave_point is not None:
            return "leave", last_leave_text, last_leave_point
        return "timeout", last_text, None

    def _confirm_button_ocr(
        self,
        frame,
    ) -> tuple[str, tuple[float, float] | None]:
        text, kind, point = self._settlement_page_ocr(frame)
        return text, point if kind == "confirm" else None

    def _settlement_page_ocr(
        self,
        frame,
    ) -> tuple[str, str, tuple[float, float] | None]:
        """What covers the hub after a battle: ``confirm`` (a rank page's
        确认), ``reward`` (a reward page to tap away) or ``""``."""
        boxes = self._ocr_boxes(frame, "PVP 升降级确认")
        text = " ".join(
            str(getattr(box, "name", ""))
            for box in boxes
            if getattr(box, "name", "")
        )
        self.info_set("PVP 升降级确认 OCR", text or "-")
        # Only a rank page (恭喜晋级/段位下滑 + 确认 in the same frame) is
        # confirmed; any other 确认/确定 dialog could be a purchase.
        _text, action_name, confirm_box = self._pvp_special_page_action(
            boxes,
            allow_season_reward=False,
        )
        if action_name in PVP_RANK_PAGE_TITLES and confirm_box is not None:
            return text, "confirm", self._ocr_box_center(confirm_box)
        if self._find_first_ocr_box(boxes, ("确认", "确定")) is not None:
            self.info_set("PVP 升降级确认", "确认弹窗不是升降级页面，不点击")
        reward_point = self._reward_page_point(frame, boxes, text)
        if reward_point is not None:
            return text, "reward", reward_point
        return text, "", None

    def _reward_page_point(self, frame, boxes: list, text: str):
        """Where to tap a reward page away: its 点击画面即可返回 line, or the
        blank spot that line sits on when only the 赛季奖励 title is read."""
        normalized = normalize_ocr_text(text)
        if any(word in normalized for word in PVP_REWARD_PAGE_BLOCKING_WORDS):
            return None
        for dismiss in ("点击画面即可返回", FIEND_HUNT_REWARD_DISMISS_TEXT):
            box = self._find_ocr_box(boxes, dismiss)
            if box is not None:
                return self._ocr_box_center(box)
        if "赛季奖励" not in normalized:
            return None
        frame_height, frame_width = frame.shape[:2]
        x, y = PVP_REWARD_PAGE_BLANK_REFERENCE_POINT
        return (x * frame_width / REFERENCE_WIDTH, y * frame_height / REFERENCE_HEIGHT)

    def _return_home_from_pvp_hub(self) -> bool:
        self.info_set("当前阶段", "返回主页")
        in_pvp_hub = self._wait_for_template(
            PVP_MEDALS_TEMPLATE,
            timeout=float(self.config.get("PVP 返回箱庭等待秒数", 10.0)),
            name="PVP 箱庭",
        )
        if not in_pvp_hub:
            self.info_set("PVP 返回主页", "未确认 PVP 箱庭")
            if self._wait_for_home(
                timeout=capped(self.config.get("PVP 返回主页等待秒数", STUCK_SECONDS))
            ):
                return True
            return self.home_by_key(
                lambda seconds: self._wait_for_home(timeout=seconds), "镜中之战返回主页"
            )

        self.info_set("PVP 返回主页", "已确认 PVP 箱庭")
        home_timeout = max(
            0.0,
            capped(self.config.get("PVP 返回主页等待秒数", STUCK_SECONDS)),
        )
        # The home wait below polls straight through any loading screen.  The
        # old "wait for loading to appear" step never matched (score -1 all
        # day, 2026-09-27) and froze the screen 6 s on every run.
        self._click_reference(*PVP_BACK_HOME_REFERENCE_POINT, after_sleep=1.0)  # 不用确认：还在箱庭就再点，再不行按 H
        home_deadline = monotonic() + home_timeout
        home_ok = self._wait_for_home(timeout=home_timeout / 2.0)
        if not home_ok:
            remaining = home_deadline - monotonic()
            if remaining > 0.0:
                second_home_timeout = min(
                    remaining,
                    max(0.0, home_timeout - home_timeout / 2.0),
                )
                frame = self.capture_frame()
                hub = self._match(frame, PVP_MEDALS_TEMPLATE)
                self.info_set("PVP 箱庭", f"{hub.score:.3f}")
                if self._passes(hub, PVP_MEDALS_TEMPLATE):
                    self.info_set("PVP 返回主页", "首次点击后仍在PVP箱庭，重试一次")
                    self._click_reference(  # 不用确认：第二次就是补点，再不行按 H
                        *PVP_BACK_HOME_REFERENCE_POINT,
                        after_sleep=1.0,
                    )
                    second_home_timeout = min(
                        second_home_timeout,
                        home_deadline - monotonic(),
                    )
                    home_ok = self._wait_for_home(timeout=second_home_timeout)
                else:
                    self.info_set("PVP 返回主页", "未确认主页且未确认仍处PVP箱庭")
                    home_ok = self._wait_for_home(timeout=second_home_timeout)

        if not home_ok:
            home_ok = self.home_by_key(
                lambda seconds: self._wait_for_home(timeout=seconds), "镜中之战返回主页"
            )
        self.info_set("PVP 返回主页", "通过" if home_ok else "失败")
        return home_ok

    def _load_seconds(self, key: str) -> float:
        """A load wait's saved seconds, never under LOADING_MAX_SECONDS."""
        try:
            seconds = float(self.config.get(key, LOADING_MAX_SECONDS))
        except (TypeError, ValueError):
            seconds = LOADING_MAX_SECONDS
        return max(seconds, LOADING_MAX_SECONDS)

    def _wait_for_home(self, timeout: float, interval: float = 0.5) -> bool:
        # The PVP exit loading does not count towards ``timeout``, up to
        # LOADING_MAX_SECONDS (Leo 2026-10-15 「你單純等載入怎麼可以改成只等
        # 10秒」).  Only the loading screen stretches it: the PVP field keeps
        # moving, and a swallowed back press is retried after half the time.
        wait = ProgressWait(monotonic(), stuck=max(0.0, timeout), cap=max(timeout, LOADING_MAX_SECONDS))
        while True:
            frame = self.capture_frame()
            if is_loading_dark(frame):
                if wait.over(None, monotonic(), loading=True):
                    return False
                self.sleep(interval)
                continue
            home_ok, left_hits, p95_brightness, gacha_text = (
                self._home_confirmation_signals(frame)
            )
            self.info_set(
                "主页左列关键词",
                f"{left_hits}/{HOME_LEFT_COLUMN_REQUIRED_HITS}",
            )
            self.info_set(
                "主页亮度p95",
                f"{p95_brightness:.0f}/{self._home_p95_threshold():.0f}",
            )
            self.info_set("主页抽抽乐 OCR", gacha_text or "-")
            if home_ok:
                return True
            self.clear_temporary_home_announcement_if_needed(
                left_hits=left_hits,
                required_left_hits=HOME_LEFT_COLUMN_REQUIRED_HITS,
                brightness=p95_brightness,
                brightness_threshold=self._home_p95_threshold(),
                gacha_ocr_text=gacha_text,
                context="PVP 返回主页",
            )
            # No picture: only the loading screen above resets the count.
            if wait.over(None, monotonic()):
                return False
            self.sleep(interval)

    def _home_confirmation_signals(self, frame) -> tuple[bool, int, float, str]:
        left_text = self._ocr_text(
            frame,
            name="主页左列",
            roi=HOME_LEFT_COLUMN_OCR_REFERENCE_ROI,
        )
        left_hits = home_left_column_hits(left_text)
        p95_brightness = home_left_column_brightness(frame)
        gacha_result = home_gacha_ocr_with_fallback(
            lambda scale: self._ocr_text(
                frame,
                name=f"主页抽抽乐 x{scale:g}",
                roi=HOME_GACHA_OCR_REFERENCE_ROI,
                ocr_scale=scale,
            )
        )
        gacha_text = gacha_result.text
        self.info_set("主页抽抽乐 OCR 尝试", gacha_result.trace)
        confirmed = home_confirmation_passes(
            left_hits=left_hits,
            required_left_hits=HOME_LEFT_COLUMN_REQUIRED_HITS,
            brightness=p95_brightness,
            brightness_threshold=self._home_p95_threshold(),
            gacha_ocr_text=gacha_text,
        )
        return confirmed, left_hits, p95_brightness, gacha_text

    def _recover_stage_position(self) -> bool:
        """Press 「定位修正」 (or the stage-search button) and watch what it
        does instead of a fixed 6 s wait: the result goes to
        ``_stage_reset_result`` (STAGE_RESET_*)."""
        self._stage_reset_result = ""
        for look in range(2):
            if self._click_template_until(  # 不用确认：本身就是补救（定位修正），按后看画面
                PVP_LOC_RESET_TEMPLATE,
                timeout=2.0,
                name="PVP 定位修正",
                target_offset=(0, 100),
                after_sleep=0.3,
            ):
                self._stage_reset_result = self._watch_stage_reset()
                return True
            # The red ✕ hidden: a 派遣 crowd that came after the entry look
            # stands in front of it (player via Leo 2026-11-27).  Send it
            # away and look once more.
            if look or not self.clear_followers_in_way():
                break
            self.log_info("镜中之战：舞台上方的红色交叉剑没看到，先领掉挡着的派遣再找一次。")
        # No clicks on hub people any more: the old fallback clicked the
        # seated man right of the bar (1080p ~(1295, 385), up-right of the
        # spawn, far from the stage) whenever the ✕ was hidden, and the
        # character ran to the top right (player via Leo 2026-11-27 「进去后
        # 会自动往右上角跑」; Leo 「舞台的位置進卡帶時幾乎都是固定的」).
        self.info_set("PVP 定位修正", "没看到舞台上方的红色交叉剑")
        return False

    def _watch_stage_reset(self) -> str:
        """After 定位修正 the character walks by itself: wait while the view
        moves, at most STUCK_SECONDS.  It is done when the pre-battle screen
        opens, when the view has stood still for STAGE_RESET_SETTLE_SECONDS
        after moving, or when it has not moved at all for
        STAGE_RESET_NO_MOVE_SECONDS."""
        try:
            last = self._stage_frame()
        except Exception:
            self.sleep(6.0)  # no frame to compare: the old fixed wait
            return STAGE_RESET_MOVED
        started = monotonic()
        quiet_since = started
        moved_any = False
        while monotonic() - started < STUCK_SECONDS:
            if self._pre_battle_visible():
                return STAGE_RESET_BATTLE
            self.sleep(0.4)
            frame = self._stage_frame()
            if view_shift(last, frame) >= VIEW_MOVED_PIXELS:
                moved_any, quiet_since = True, monotonic()
            last = frame
            quiet = monotonic() - quiet_since
            if moved_any and quiet >= STAGE_RESET_SETTLE_SECONDS:
                break
            if not moved_any and quiet >= STAGE_RESET_NO_MOVE_SECONDS:
                break
        if self._pre_battle_visible():
            return STAGE_RESET_BATTLE
        return STAGE_RESET_MOVED if moved_any else STAGE_RESET_STILL

    def _click_template_until(
        self,
        spec: TemplateSpec,
        timeout: float,
        name: str,
        target: tuple[int, int] | None = None,
        target_offset: tuple[int, int] = (0, 0),
        target_reference_offset: tuple[int, int] = (0, 0),
        after_sleep: float = 0.0,
        interval: float = 0.35,
        stabilize: bool = False,
        other_look=None,
    ) -> bool:
        """``other_look(frame)``: a second way to find the target in a frame the
        picture is not matched in; the point it gives is clicked."""
        end_at = monotonic() + max(0.0, timeout)
        last_score = -1.0
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            frame_height, frame_width = frame.shape[:2]
            result = self._match(frame, spec)
            last_score = result.score
            self.info_set(name, f"{result.score:.3f}/{result.pixel_score:.3f}")
            if self._passes(result, spec):
                stable_center = None
                if stabilize:

                    def sample_match():
                        sampled_frame = self.capture_frame()
                        return self._match(sampled_frame, spec), sampled_frame.shape

                    stabilized = stabilize_template_match(
                        result,
                        frame.shape,
                        window_samples=QUICK_SWITCH_STABLE_FRAMES,
                        minimum_hits=QUICK_SWITCH_STABLE_FRAMES,
                        sample_match=sample_match,
                        passes=lambda candidate: self._passes(candidate, spec),
                        sleep=self.sleep,
                        on_sample=lambda candidate: self.info_set(
                            name,
                            f"{candidate.score:.3f}/{candidate.pixel_score:.3f}",
                        ),
                    )
                    if stabilized is None:
                        # A see-through button over moving scenery (the
                        # restaurant's chefs walk behind 立刻前往游戏卡, clone
                        # 10-11) can miss one window: look again until timeout.
                        self.info_set(f"{name}稳定识别", "未形成稳定位置")
                        continue
                    consensus, frame_shape = stabilized
                    frame_height, frame_width = frame_shape[:2]
                    stable_center = consensus.center
                    self.info_set(
                        f"{name}稳定识别",
                        (
                            f"center=({stable_center[0]},{stable_center[1]}), "
                            f"hits={consensus.hit_count}/{consensus.sample_count}, "
                            f"match={consensus.average_score:.3f}, "
                            f"pixel={consensus.average_pixel_score:.3f}, "
                            f"spread={consensus.center_spread:.1f}"
                        ),
                    )
                if target is not None:
                    self._click_reference(target[0], target[1], after_sleep=after_sleep)
                else:
                    reference_offset_x = round(
                        target_reference_offset[0] * frame_width / REFERENCE_WIDTH
                    )
                    reference_offset_y = round(
                        target_reference_offset[1] * frame_height / REFERENCE_HEIGHT
                    )
                    center_x, center_y = (
                        stable_center
                        if stable_center is not None
                        else (
                            result.position[0] + result.size[0] // 2,
                            result.position[1] + result.size[1] // 2,
                        )
                    )
                    x = (
                        center_x
                        + target_offset[0]
                        + reference_offset_x
                    )
                    y = (
                        center_y
                        + target_offset[1]
                        + reference_offset_y
                    )
                    self._clicked_frame = frame
                    self._click_client(x, y, frame_width, frame_height, after_sleep=after_sleep)  # 不用确认：helper 本身，调用处检查
                return True
            point = other_look(frame) if other_look is not None else None
            if point is not None:
                self._clicked_frame = frame
                self._click_client(*point, frame_width, frame_height, after_sleep=after_sleep)  # 不用确认：helper 本身，调用处检查
                return True
            self.sleep(interval)

        self.info_set(name, f"{last_score:.3f}")
        return False

    def _wait_for_template(
        self,
        spec: TemplateSpec,
        timeout: float,
        name: str,
        interval: float = 0.35,
    ) -> bool:
        end_at = monotonic() + max(0.0, timeout)
        last_score = -1.0
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            result = self._match(frame, spec)
            last_score = result.score
            self.info_set(name, f"{result.score:.3f}")
            if self._passes(result, spec):
                return True
            self.sleep(interval)

        self.info_set(name, f"{last_score:.3f}")
        return False

    def _wait_for_ocr_patterns(
        self,
        patterns: list[str],
        timeout: float,
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        interval: float = 0.5,
        normalize_multiplier: bool = False,
        extra_wait_patterns: list[tuple[str, tuple[int, int, int, int], str]] | None = None,
        stop_when=None,
    ) -> tuple[bool, str]:
        """``stop_when(frame)`` true ends the wait early, not found.

        A black loading screen met on the way does not use up ``timeout``:
        it is waited out first (_wait_out_black_loading)."""
        loads_left = PVP_BLACK_LOADS_PER_WAIT
        end_at = monotonic() + max(0.0, timeout)
        last_text = ""
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            text = self._ocr_text(frame, name=name, roi=roi)
            if normalize_multiplier:
                text = self._normalize_multiplier_text(text)
            last_text = text or last_text
            self.info_set(f"{name} OCR", text or "-")
            if self._matches_any(text, patterns):
                return True, text
            if stop_when is not None and frame is not None and stop_when(frame):
                return False, last_text
            if loads_left > 0 and is_loading_dark(frame):
                loads_left -= 1
                self._wait_out_black_loading()
                end_at = monotonic() + max(timeout, PVP_AFTER_LOAD_SECONDS)  # 自己等：载入画面不算在 timeout 里
                continue

            for pattern, extra_roi, info_key in extra_wait_patterns or []:
                extra_text = self._ocr_text(frame, name=info_key, roi=extra_roi)
                if self._matches_any(extra_text, [pattern]):
                    self.info_set(info_key, extra_text)
                    break
            self.sleep(interval)

        return False, last_text

    def _wait_out_black_loading(self, interval: float = 0.5) -> None:
        """Wait while the black 「BROWN DUST II」 loading screen shows.

        Once LOADING_MAX_SECONDS are over it is waited for once more on the
        spot instead of going home for a new try: nothing can be pressed on a
        loading screen, so the way home would only wait there too, and then
        have to load this page again (YES-BD2 #189: 24-70 s for the
        pre-battle page).  Still loading after that raises FrozenScreen."""
        self.info_set("当前阶段", "等游戏载入")
        self.log_info("镜中之战：游戏在载入（黑色画面），等它载入完。")
        started = monotonic()
        for _round in range(PVP_BLACK_LOAD_ROUNDS):
            wait = ProgressWait(monotonic(), cap=LOADING_MAX_SECONDS)
            while True:
                watch_over_again(self)  # this wait has its own end
                frame = self.capture_frame()
                if not is_loading_dark(frame):
                    self.log_info(f"镜中之战：载入完了，等了 {monotonic() - started:.0f} 秒。")
                    return
                if wait.over(frame, monotonic(), loading=True):
                    break
                self.sleep(interval)
        raise FrozenScreen(
            f"黑色加载画面 {monotonic() - started:.0f} 秒没有结束（可能网络或电脑比较慢）"
        )

    def _wait_for_ocr_pattern_majority(
        self,
        patterns: list[str],
        min_matches: int,
        timeout: float,
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        interval: float = 0.5,
        extra_wait_patterns: list[tuple[str, tuple[int, int, int, int], str]] | None = None,
        max_timeout: float | None = None,
        server_error_check: bool = False,
    ) -> tuple[bool, str]:
        started = monotonic()
        next_look = 0.0
        end_at = started + max(0.0, timeout)
        # A read extra pattern, or a battle that keeps the screen moving, is
        # progress: it moves the end on (up to max_timeout) until neither is
        # seen for PVP_BATTLE_STUCK_SECONDS.
        cap_at = started + max(timeout, max_timeout or 0.0)
        still = StillTimer() if extra_wait_patterns else None
        last_text = ""
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            still_for = still.still_for(frame, monotonic()) if still is not None else 0.0
            if still is not None and still_for < 1.0:
                end_at = min(cap_at, max(end_at, monotonic() + PVP_BATTLE_STUCK_SECONDS))
            if (
                server_error_check
                and still_for >= PVP_SERVER_ERROR_STILL_SECONDS
                and monotonic() >= next_look
            ):
                # A server notice stops the battle and freezes the screen.
                next_look = monotonic() + PVP_SERVER_ERROR_LOOK_EVERY  # 自己等：隔一会再看
                if self._close_server_error(frame) is not None:
                    return False, last_text
            text = self._ocr_text(frame, name=name, roi=roi)
            last_text = text or last_text
            self.info_set(f"{name} OCR", text or "-")
            match_count = self._ocr_pattern_match_count(text, patterns)
            self.info_set("PVP 结算命中", f"{match_count}/{len(patterns)}")
            if match_count >= min_matches:
                return True, text

            for pattern, extra_roi, info_key in extra_wait_patterns or []:
                extra_text = self._ocr_text(frame, name=info_key, roi=extra_roi)
                if self._matches_any(extra_text, [pattern]):
                    self.info_set(info_key, extra_text)
                    end_at = min(cap_at, max(end_at, monotonic() + PVP_BATTLE_STUCK_SECONDS))
                    break
            self.sleep(interval)

        return False, last_text

    def _wait_loading_if_present(self, name: str, interval: float = 0.5) -> None:
        found_loading = self._wait_for_template(
            LOADING_TEMPLATE,
            timeout=float(self.config.get("loading 出现等待秒数", 6.0)),
            name=f"{name}_loading_appear",
            interval=interval,
        )
        if not found_loading:
            return

        # Only the loading screen is waited for here (Leo 2026-10-15).
        end_at = monotonic() + self._load_seconds("loading 消失等待秒数")
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            result = self._match(frame, LOADING_TEMPLATE)
            self.info_set(f"{name}_loading_gone", f"{result.score:.3f}")
            if not self._passes(result, LOADING_TEMPLATE):
                return
            self.sleep(interval)

    def _match(self, frame, spec: TemplateSpec) -> MatchResult:
        empty = MatchResult(-1.0, (0, 0), (0, 0))
        if monotonic() < self._match_pause_until:
            return empty

        try:
            return task_vision.match_template(
                frame,
                spec,
                self.config,
                TEMPLATE_DIR,
                cache=self._templates,
                min_size=5,
                loader=lambda _template_dir, spec: self._load_template(spec),
            )
        except RuntimeError as exc:
            if spec.name not in self._missing_template_names:
                self._missing_template_names.add(spec.name)
                self.log_warning(str(exc), notify=True)
            return empty
        except (cv2.error, MemoryError) as exc:
            self._match_pause_until = monotonic() + 2.0
            message = f"图像匹配内存不足，暂停识别2秒：{spec.name}"
            self.info_set("匹配错误", message)
            if spec.name not in self._match_error_names:
                self._match_error_names.add(spec.name)
                self.log_warning(f"{message}；{exc}", notify=True)
            return empty

    def _load_template(self, spec: TemplateSpec) -> tuple[np.ndarray, np.ndarray | None]:
        return task_vision.load_template(TEMPLATE_DIR, spec, cache=self._templates)

    def _passes(self, result: MatchResult, spec: TemplateSpec) -> bool:
        return task_vision.passes_match(result, spec, self.config)

    def _ocr_text(
        self,
        frame,
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        ocr_scale: float = 1.0,
    ) -> str:
        def read(area) -> str:
            return " ".join(
                label
                for label, _confidence in self._ocr_entries(
                    frame,
                    name,
                    area,
                    ocr_scale=ocr_scale,
                )
            )

        return complete_tab_names(read(roi), roi, read)

    def _ocr_entries(
        self,
        frame,
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        ocr_scale: float = 1.0,
    ) -> list[tuple[str, float]]:
        boxes = self._ocr_boxes(
            frame,
            name=name,
            roi=roi,
            ocr_scale=ocr_scale,
        )
        entries = []
        for box in boxes:
            label = getattr(box, "name", "")
            if not label:
                continue
            confidence = float(getattr(box, "confidence", 1.0))
            if confidence > 1.0:
                confidence /= 100.0
            entries.append((label, confidence))
        return entries

    def _ocr_boxes(
        self,
        frame,
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        ocr_scale: float = 1.0,
    ):
        ocr_frame = self._crop_reference(frame, roi) if roi is not None else frame
        try:
            if ocr_scale <= 0:
                raise ValueError("ocr_scale must be positive")
            if ocr_scale != 1.0:
                ocr_frame = cv2.resize(
                    ocr_frame,
                    None,
                    fx=ocr_scale,
                    fy=ocr_scale,
                    interpolation=cv2.INTER_CUBIC,
                )
            return self.ocr(
                frame=ocr_frame,
                threshold=float(self.config.get("PVP OCR 阈值", 0.2)),
                target_height=ocr_size.READ_HEIGHT,
                log=False,
                name=name,
                reread=ocr_scale == 1.0,
            )
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.info_set(f"{name} OCR 错误", str(exc))
            return []

    def _click_ocr_pattern_center(
        self,
        patterns: list[str],
        name: str,
        roi: tuple[int, int, int, int] | None = None,
        after_sleep: float = 0.0,
    ) -> bool:
        """Click the center of a matching OCR box in the current frame."""
        frame = self.capture_frame()
        boxes = self._ocr_boxes(frame, name=name, roi=roi)
        left, top, _ = self._roi_frame(frame, roi)
        frame_height, frame_width = frame.shape[:2]
        for box in boxes:
            label = str(getattr(box, "name", ""))
            if not self._matches_any(label, patterns):
                continue
            local_point = self._ocr_box_center(box)
            if local_point is None:
                continue
            point = (left + local_point[0], top + local_point[1])
            self.info_set(
                "PVP 自动战斗点击",
                f"OCR中心=({point[0]:.0f},{point[1]:.0f})",
            )
            self._click_client(  # 不用确认：helper 本身，调用处检查
                int(round(point[0])),
                int(round(point[1])),
                frame_width,
                frame_height,
                after_sleep=after_sleep,
            )
            return True
        return False

    def _click_reference(self, x: int, y: int, after_sleep: float = 0.0):
        self.operate_click(  # 不用确认：helper 本身，调用处检查
            max(0.0, min(1.0, x / REFERENCE_WIDTH)),
            max(0.0, min(1.0, y / REFERENCE_HEIGHT)),
            after_sleep=after_sleep,
        )

    def _click_frame_point(
        self,
        frame: np.ndarray,
        point: tuple[float, float],
        after_sleep: float = 0.0,
    ) -> None:
        frame_height, frame_width = frame.shape[:2]
        self.operate_click(  # 不用确认：helper 本身，调用处检查
            max(0.0, min(1.0, point[0] / max(1, frame_width))),
            max(0.0, min(1.0, point[1] / max(1, frame_height))),
            after_sleep=after_sleep,
        )

    @classmethod
    def _find_first_ocr_box(cls, boxes: list, keywords: tuple[str, ...]):
        for keyword in keywords:
            box = cls._find_ocr_box(boxes, keyword)
            if box is not None:
                return box
        return None

    @staticmethod
    def _mf_point(x: int, y: int) -> tuple[int, int]:
        return (
            round(x * REFERENCE_WIDTH / HD720_REFERENCE_WIDTH),
            round(y * REFERENCE_HEIGHT / HD720_REFERENCE_HEIGHT),
        )

    @staticmethod
    def _mf_roi(x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
        left, top = PVPTask._mf_point(x, y)
        right, bottom = PVPTask._mf_point(x + width, y + height)
        return left, top, max(1, right - left), max(1, bottom - top)

    def _click_screen_reference(self, x: int, y: int, after_sleep: float = 0.0):
        self.operate_click(  # 不用确认：helper 本身，调用处检查
            max(0.0, min(1.0, x / ENTRY_REFERENCE_WIDTH)),
            max(0.0, min(1.0, y / ENTRY_REFERENCE_HEIGHT)),
            after_sleep=after_sleep,
        )

    @staticmethod
    def _screen_roi_frame(
        frame: np.ndarray,
        roi: tuple[int, int, int, int] | None,
    ) -> tuple[int, int, np.ndarray]:
        if roi is None:
            return 0, 0, frame
        height, width = frame.shape[:2]
        x, y, w, h = roi
        scale_x = width / ENTRY_REFERENCE_WIDTH
        scale_y = height / ENTRY_REFERENCE_HEIGHT
        left = max(0, round(x * scale_x))
        top = max(0, round(y * scale_y))
        right = min(width, round((x + w) * scale_x))
        bottom = min(height, round((y + h) * scale_y))
        return left, top, frame[top:bottom, left:right]

    @staticmethod
    def _crop_screen_reference(frame, roi: tuple[int, int, int, int] | None):
        if roi is None:
            return frame
        _, _, crop = PVPTask._screen_roi_frame(frame, roi)
        return crop

    def _click_client(
        self,
        x: int,
        y: int,
        frame_width: int,
        frame_height: int,
        after_sleep: float = 0.0,
    ):
        self.operate_click(  # 不用确认：helper 本身，调用处检查
            max(0.0, min(1.0, x / max(1, frame_width))),
            max(0.0, min(1.0, y / max(1, frame_height))),
            after_sleep=after_sleep,
        )

    def _home_p95_threshold(self) -> float:
        return float(self.config.get("主页压暗阈值", HOME_DIMMED_P95_THRESHOLD_DEFAULT))

    @staticmethod
    def _matches_any(text: str, patterns: list[str]) -> bool:
        normalized = PVPTask._normalize_text(text)
        for pattern in patterns:
            normalized_pattern = PVPTask._normalize_text(pattern)
            if re.search(normalized_pattern, normalized, flags=re.IGNORECASE):
                return True
        return False

    @staticmethod
    def _ocr_pattern_match_count(text: str, patterns: list[str]) -> int:
        return sum(1 for pattern in patterns if PVPTask._matches_any(text, [pattern]))

    _normalize_text = staticmethod(normalize_ocr_text)

    @staticmethod
    def _normalize_multiplier_text(text: str) -> str:
        normalized = PVPTask._normalize_text(text)
        return normalized.replace("倍", "").replace("o", "0")

    def _target_multiplier(self) -> int:
        raw = str(self.config.get("竞技场战斗倍数", 1)).replace("倍", "")
        try:
            multiplier = int(raw)
        except ValueError:
            multiplier = 1
        low, high = MULTIPLIER_RANGE
        return multiplier if low <= multiplier <= high else 1

    @staticmethod
    def _roi_frame(
        frame: np.ndarray,
        roi: tuple[int, int, int, int] | None,
    ) -> tuple[int, int, np.ndarray]:
        return reference_roi_frame(frame, roi, (REFERENCE_WIDTH, REFERENCE_HEIGHT))

    @staticmethod
    def _crop_reference(frame, roi: tuple[int, int, int, int] | None):
        return reference_roi_frame(frame, roi, (REFERENCE_WIDTH, REFERENCE_HEIGHT))[2]

    @staticmethod
    def _screen_reference_roi_to_reference_roi(
        roi: tuple[int, int, int, int],
    ) -> tuple[int, int, int, int]:
        x, y, width, height = roi
        left = round(x * REFERENCE_WIDTH / ENTRY_REFERENCE_WIDTH)
        top = round(y * REFERENCE_HEIGHT / ENTRY_REFERENCE_HEIGHT)
        right = round((x + width) * REFERENCE_WIDTH / ENTRY_REFERENCE_WIDTH)
        bottom = round((y + height) * REFERENCE_HEIGHT / ENTRY_REFERENCE_HEIGHT)
        return left, top, max(1, right - left), max(1, bottom - top)

LOADING_TEMPLATE = TemplateSpec(
    name="loading",
    file_name="image/UI_loading_black.png",
    threshold_key="加载页面阈值",
    default_threshold=0.72,
)

QUICK_PACK_TEMPLATE = TemplateSpec(
    name="quick_pack",
    file_name="image/green/QuickSwitchPlayIco.png",
    threshold_key="快速切换按钮阈值",
    default_threshold=0.88,
    relative_rois=QUICK_SWITCH_SEARCH_REGIONS,
    green_mask=True,
    scale_ratios=(0.95, 0.975, 1.0, 1.025, 1.05),
    min_pixel_score=0.85,
    minimum_safe_threshold=0.88,
    # 与 SquareGoddessTask.QUICK_SWITCH_TEMPLATE 同一按钮：梦幻广场内暗色
    # 圆底样式在 1600x901 实机帧 zncc 最高 0.838（RPT-20260902-225925），
    # 0.85 门禁确定性误拒；同帧误检 zncc 最高 0.43，0.78 仍有足够余量。
    min_zncc_score=0.78,
)

HOME_KEYCAP_P_TEMPLATE = TemplateSpec(
    name="home_keycap_p",
    file_name="home/home_keycap_P.png",
    threshold_key="主页卡带机按键阈值",
    default_threshold=0.8,
    roi=HOME_KEYCAP_P_ROI,
    scale_ratios=(0.95, 1.0, 1.05),
    min_pixel_score=0.75,
)

PVP_MEDALS_TEMPLATE = TemplateSpec(
    name="pvp_medals",
    file_name="image/pvp-medals.png",
    threshold_key="PVP 箱庭阈值",
    default_threshold=0.78,
    # RPT-20260905-195025：实机箱庭顶栏比校准位置整体上移约 4px，旧 ROI
    # 上边界正卡在图标顶缘（零余量）致峰值 0.726<0.78 确认超时；上下各放
    # 10px 余量后同帧 0.962/pixel 0.936 通过。
    roi=(793, 29, 340, 55),
    scale_ratios=(0.944, 0.96, 0.976, 1.0, 1.04),
    min_pixel_score=0.88,
    # YES-BD2 #16 (HDR on): the medal matched 0.95+ but the whole frame was
    # brighter, so the plain pixel score stayed under 0.88 (hub=-1.000).
    brightness_tolerant=True,
)

PVP_STAGE_TEMPLATE = TemplateSpec(
    name="pvp_stage",
    file_name="image/pvp-stage.png",
    threshold_key="PVP 舞台阈值",
    default_threshold=0.72,
    roi=(190, 238, 900, 620),
)

PVP_LOC_RESET_TEMPLATE = TemplateSpec(
    name="pvp_loc_reset",
    file_name="image/pvp-loc-reset.png",
    threshold_key="PVP 定位修正阈值",
    default_threshold=0.76,
)

