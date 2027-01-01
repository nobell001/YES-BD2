"""Daily event battles (活动每日战斗) for the rotating story events.

Every event exposes 普通战斗 and 挑战战斗 with 15 stages each and a daily
event-AP pool shown as "a/5" (plus a bonus "+b").  While a mode still has
uncleared stages its stage page shows an 自动战斗 toggle that opens a count
dialog; the game then clears consecutive stages on its own.  Once both modes
are cleared the toggle is gone and the remaining AP goes to 快速战斗 on
challenge stage 15.

Calibrated on the 简体 client, 2026-09-25 (Chained Soldier 2 event).  All
buttons are found by their text so a new event with the same template works.
Safety rules:
- the 活动AP不足 popup is always cancelled - its other button (补充) refills
  AP with paid resources and is never pressed;
- with 仅使用免费活动AP enabled, the dialog's switch must read yellow (on) and
  the battle cost must not exceed the free AP read from the top bar,
  otherwise the dialog is cancelled.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from ok import Config
from ok.util.file import get_relative_path
from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import run_report
from src.tasks.claim_page import BACK_BUTTON_POINT
from src.tasks.event_battle_preset import PRESET_DEFAULTS, PRESET_ON_KEY, EventPresetMixin
from src.tasks.event_story import STORY_ON_KEY, STORY_ON_TEXT, EventStoryMixin
from src.tasks.recovery import recover_to_home
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.tasks.task_vision_mixin import REFERENCE_HEIGHT, REFERENCE_WIDTH
from src.utils import field_battle, image_io
from src.utils.colour_rules import switch_yellow_ratio
from src.utils.free_switch import ensure_free_switch_on
from src.utils.frozen_screen import FrozenScreen
from src.utils.image_utils import template_match_response
from src.utils.ocr_utils import keyword_match_count, normalize_ocr_text, title_word_read
from src.utils.press_confirm import SECOND_PRESS_SECONDS, SLOW_PC_GRACE_SECONDS, wait_for
from src.utils.wait_limits import (
    LOADING_MAX_SECONDS,
    MOVING_MAX_SECONDS,
    ProgressWait,
    StillTimer,
    is_loading_dark,
)
from src.utils.stop_exc import reraise_if_stopping

# 1920x1080 reference coordinates / ROIs.
HOME_BANNER_ROI = (1400, 480, 520, 420)
HUB_BUTTON_ROI = (300, 900, 1320, 110)
PANEL_TITLE_ROI = (880, 110, 560, 70)
AP_ROI = (1560, 20, 360, 70)
AUTO_TOGGLE_ROI = (1620, 940, 300, 120)
AUTO_TOGGLE_POINT = (1700, 984)
BOTTOM_BUTTONS_ROI = (760, 950, 900, 90)
DIALOG_ROI = (600, 240, 720, 640)
DIALOG_START_ROI = (880, 790, 330, 70)
DIALOG_MAX_POINT = (1169, 461)
DIALOG_MIN_POINT = (750, 461)
DIALOG_PLUS_POINT = (1222, 527)
DIALOG_CANCEL_POINT = (804, 824)
FREE_AP_SWITCH_POINT = (1245, 366)
FREE_AP_SWITCH_ROI = (1205, 346, 80, 42)
# The 快速战斗 dialog (challenge 15 once both modes are cleared) is taller
# than the auto dialog: it adds a reward row.  Measured live 2026-09-28.
QUICK_DIALOG_ROI = (620, 250, 680, 610)
QUICK_DIALOG_KEYWORDS = ("快速战斗", "仅使用免费活动AP", "MAX")
QUICK_DIALOG_START_ROI = (880, 780, 330, 62)
QUICK_DIALOG_MAX_POINT = (1168, 592)
QUICK_DIALOG_MIN_POINT = (750, 592)
QUICK_DIALOG_PLUS_POINT = (1222, 660)
QUICK_DIALOG_CANCEL_POINT = (804, 811)
QUICK_FREE_AP_SWITCH_POINT = (1245, 378)
QUICK_FREE_AP_SWITCH_ROI = (1205, 357, 80, 42)
# Quick battles finish at once behind a REWARD overlay ("点击画面即可返回").
QUICK_RESULT_KEYWORDS = ("REWARD", "点击画面即可返回", "获得")
QUICK_RESULT_ROI = (560, 300, 800, 740)
QUICK_RESULT_DISMISS_POINT = (960, 900)
QUICK_RESULT_TIMEOUT = 10.0
# A lost battle (B站 players 界限突破神孙策 and 岩盐咸, 2026-10-14: a 挑战战斗 stage
# too hard for their team, e.g. 15, left the run on the defeat screen).  The
# chain was only ever followed to the win screen's bottom-right 返回; the
# defeat screen (Leo's 2560x1440 frame, 2026-10-14) has a red DEFEAT band in
# the middle and 返回 / 重新挑战 at the bottom centre (1080p x 850-1100, y 978),
# outside that box, so the watch waited 单场战斗超时秒数 x battles.  It is read
# wide; either DEFEAT or 重新挑战 tells it.  返回 leaves it; 重新挑战 (another
# battle) is never pressed.
DEFEAT_ROI = (160, 60, 1600, 1000)
DEFEAT_TITLE = ("DEFEAT",)  # a box of its own: an English mission line may say 「Defeat …」
DEFEAT_KEYWORDS = ("重新挑战", "失败", "战败", "败北")
DEFEAT_RETRY_TEXT = "重新挑战"
DEFEAT_WORDS = tuple(word for word in DEFEAT_KEYWORDS if word != DEFEAT_RETRY_TEXT)
DEFEAT_LEAVE_TEXTS = ("返回", "确认", "确定", "关闭")
# Leo 2026-10-14 「不會導致戰鬥到一半被終止吧」: nothing that could end a battle
# (a pause menu's 放弃/退出/撤退) or start one is ever pressed here.
DEFEAT_NEVER_PRESS = ("重新", "再次", "重试", "再战", "补充", "放弃", "退出", "撤退", "离开", "RETRY")
DEFEAT_LEAVE_ATTEMPTS = 3
DEFEAT_BLANK_POINT = (960, 140)
# Out of battle, with neither result screen read, this long: a screen the
# watch does not know (the chain normally moves on within a few seconds).
# Leo 2026-10-14 「認不出畫面要等30秒太久 8秒就可以了」.  Only one blank-area
# tap is tried there, never Esc or a button: a skill animation that hides the
# battle text must not get a pause menu, and the battle is never ended.  The
# battle text coming back counts as still fighting.
UNKNOWN_END_SECONDS = 8.0
# Between two battles of the game's own chain (第3次 of 共5次 done) there is
# no battle text: the camera pans, VICTORY shows, the screen fades and the
# next battle loads.  A player's 1080p HDR PC (v0.2.31, 2026-11-05) took
# longer than 8 s plus the blank tap there, and the run failed while the game
# was already fighting 第4次／共5次.  That gap is the game working (Leo
# 2026-10-15: loading does not count, at most LOADING_MAX_SECONDS): once a
# battle of the chain was seen, VICTORY, the black loading screen or a picture
# that keeps moving count as busy, never longer than LOADING_MAX_SECONDS
# after the last battle frame.  That includes the end of the last battle (Leo
# 2026-11-05 「如果他是第五場的victory呢」): the same pan and MVP screen come
# before 返回 there, and replaying the real 5-run chain 8x slower failed on
# them with the 8 s rule.  A still, unknown screen is still caught after
# UNKNOWN_END_SECONDS.
VICTORY_TEXT = "VICTORY"
# Leo 2026-10-14 「如果要等待不要再有20幾30秒這種這麼長的時間頂多等8秒10秒」: every
# wait for a page or a cue is 10 s at most (battles themselves are not waits).
MAX_WAIT_SECONDS = 10.0
AFTER_BATTLE_PAGE_SECONDS = MAX_WAIT_SECONDS
FREE_AP_SWITCH_YELLOW_RATIO = 0.05
FREE_AP_SWITCH_SETTLE_SECONDS = 2.5
AP_SHORT_CANCEL_READS = 3
# After a failure: longest wait for a running chain to reach its result.
FAIL_SETTLE_SECONDS = 300.0
BANNER_CLICK_ATTEMPTS = 3
BANNER_POSITION_TOLERANCE = 24
HUB_RETRY_SECONDS = SECOND_PRESS_SECONDS  # the event page may come this late
# The way home after the battles looks for the stage page / hub this long.
ROUTE_LOOK_SECONDS = 1.0
MODE_CLICK_ATTEMPTS = 3
# A mode press the game did not take leaves the hub as it was; a taken one
# turns the screen dark within ~1.5 s (Leo's 2K clone run 2026-12-04
# 11:48:55: first 「普通战斗」 press dropped, the hub stayed and the run waited
# 9 s before pressing again).  This many looks in a row (~1.2 s apart, the
# first 1.5 s after the press) still on the untouched hub = press again now;
# 3 looks re-pressed 4.9 s after the press in the clone (13:53-13:55), while a
# taken press was already dark at the first look.
DROPPED_PRESS_HUB_LOOKS = 2
# The first mode press comes at least this long after the hub was first seen
# from the banner: in the clone all 4 first presses ~0.6 s after it were not
# taken (2026-12-04), the morning run on the main desktop pressed ~1.8 s
# after the hub began to show and was taken.
HUB_FIRST_PRESS_SETTLE_SECONDS = 2.0
# The hub check reads the row's boxes as one text, so OCR cutting a button in
# two (「挑战」「战斗」) passes it while a one-box lookup finds nothing.  A
# player's 2560x1440 run stopped 「活动页里没找到「挑战战斗」」 right after the
# hub check passed (2026-10-11): a cut button or a next frame without it, not
# proven which, so the lookup joins pieces and looks again for 2 s.  Pieces on
# one line closer than this many text heights are one button.
MODE_BUTTON_JOIN_GAP = 1.5
# OCR may drop or change one character of a mode's name (a 4K hub frame
# scaled to 1080 read 「挑战战」, 2026-10-11): the first two characters, which
# tell the modes apart, plus two of the other three are enough.
MODE_NAME_MIN_TAIL = 1
# The two modes' icons are the same white crossed swords: the left pair is
# 普通战斗, the right one 挑战战斗 (Leo 2026-10-11 「左邊都是普通戰鬥 右邊是挑戰戰鬥」
# 「白色部分」).  Matched on white pixels only, so the ornate frame and the
# event art behind it do not count.
SWORD_ICON_TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "recognition-assets" / "template-assets" / "event" / "event_battle_swords_white.png"
)
SWORD_ICON_ROI = (300, 760, 1320, 200)
SWORD_ICON_SCORE = 0.7
# White = at least this share of the band's brightest value, little colour.
SWORD_WHITE_SHARE = 0.8
SWORD_WHITE_FLOOR = 90
SWORD_WHITE_MAX_SATURATION = 60
SWORD_ICON_LABEL_OFFSET = 150  # icon centre to its name label, 1080p pixels (847 -> 997)
# Last resort, where the labels sit on the Loyal Maid hub (4K, 2026-10-11).
MODE_USUAL_POINTS = {"普通战斗": (678, 997), "挑战战斗": (865, 997)}
START_CLICK_ATTEMPTS = 3
START_CONFIRM_SECONDS = MAX_WAIT_SECONDS
RESULT_BACK_ATTEMPTS = 3
RESULT_BUTTONS_ROI = (1300, 960, 620, 100)
PROGRESS_ROI = (0, 880, 760, 190)
# The stage list on the left: its numbers (Leo's 普通战斗10/11 frames,
# 2026-10-10, numbers at x 250-310, rows about 99 apart).
STAGE_LIST_ROI = (220, 120, 140, 960)
# Read numbers off the line through the others by more than this: a misread.
STAGE_LIST_ROW_TOLERANCE = 24
# The list as measured live (4K main desktop, 1920x1080 window, 简中,
# 2026-12-11): 10 rows show, 99 px apart, the top one's centre at y 147; one
# wheel notch moves it one row (positive = up, the smaller stages), the
# rows snap.  The wheel only takes on a row (within ~25 px of its centre):
# the old point y 600 sat between two rows and worked now and then.  More
# notches than the list can move left it ignoring the wheel until dragged.
STAGE_LIST_PITCH = 99.0
STAGE_LIST_FIRST_ROW_Y = 147.0
STAGE_LIST_VISIBLE_ROWS = 10
STAGE_LIST_SCROLL_POINT = (290 / 1920, (STAGE_LIST_FIRST_ROW_Y + 5 * STAGE_LIST_PITCH) / 1080)
STAGE_LIST_SCROLL_INTERVAL = 0.25
STAGE_LIST_MAX_NOTCHES = 15 - STAGE_LIST_VISIBLE_ROWS
STAGE_LIST_SCROLLS = 2
# A wheel the list ignored: drag it instead (reference points along the
# numbers; measured live: one drag moves the list to its end, 5 rows, and
# selects nothing; down shows the stages above).
STAGE_LIST_DRAG_TOP = (290, 260)
STAGE_LIST_DRAG_BOTTOM = (290, 900)
STAGE_LIST_DRAG_SECONDS = 0.8
# The page can draw its title and stage before the top bar's AP (a player's
# 1080p run, 2026-10-10): the AP is read for up to this long.
AP_READ_SECONDS = 5.0
STATE_KEYS = ("stage", "free_ap", "auto", "quick")
# Stuck on the event page (a player's v0.1.30 run after clearing 挑战15 by
# hand stayed there until stopped; Leo 2026-10-13 「把保護機制加上就好」「3 分鐘
# 太久了 卡住卡個10秒就很怪了」).  The event art moves, so the frozen-screen
# watch (frozen_screen.py) cannot see it: this long without a press or a new
# page, stage or battle goes home and tries once more, then 一键日常 goes on.
# Paused while battles run.  10 s (Leo 2026-10-14 「頂多等8秒10秒」): the
# loading after the banner and mode presses is about 8 s at 2K, and the
# carousel wait on 主页 starts the count over.  The black loading screen
# does not count, up to LOADING_MAX_SECONDS of it (Leo 2026-10-15 「我說的10秒
# 是卡死 或者辨識不到」「你單純等載入怎麼可以改成只等10秒」).
PAGE_STUCK_SECONDS = MAX_WAIT_SECONDS
# A step's own wait ends first and says why; the guard only after it.
GUARD_MARGIN_SECONDS = 2.0
# Each look of look_again holds the guard this long (+ the margin): one slow
# read, and the popup check after the last look.
LOOK_GUARD_HOLD_SECONDS = 4.0

NORMAL_MODE = "普通战斗"
CHALLENGE_MODE = "挑战战斗"
MODES = (NORMAL_MODE, CHALLENGE_MODE)
HUB_KEYWORDS = MODES
# Leo 2026-10-01: once 魔兽 opens the banner reads 魔兽追踪者解锁 instead of
# 普通战斗解锁; both open the event.  Fixed in the code, not a setting (Leo
# 2026-10-04).  追踪者 alone (Leo 2026-10-27 「只要認到追蹤者就可以了」): the
# 繁中 banner 魔獸追蹤者解鎖 simplifies to it.
# 「般战斗」: the 繁中 banner 「一般戰鬥開始」 with its 「一」 dropped by OCR,
# read so 9 times out of 9 in Leo's 2K clone (2026-12-04 13:41-13:42); the
# run took it for 「没有活动」 and skipped the event battles.
BANNER_KEYWORDS = ("战斗解锁", "普通战斗", "挑战战斗", "追踪者", "般战斗")
AUTO_TOGGLE_TEXT = "自动战斗"
QUICK_BATTLE_TEXT = "快速战斗"
DIALOG_KEYWORDS = ("将按照指定次数", "自动进行战斗", "MAX")
IN_BATTLE_TEXT = "自动战斗进行中"
STOP_AUTO_TEXT = "结束自动战斗"
RESULT_BACK_TEXT = "返回"
AP_SHORT_TEXT = "AP不足"
CANCEL_TEXT = "取消"
LAST_STAGE = 15
# Settings asked for by the same players (2026-10-14).
NORMAL_ONLY_KEY = "只刷普通难度"
CHALLENGE_CAP_KEY = "挑战战斗最高关卡"
# Set once by load_config for players who had the settings before (Leo
# 2026-10-14: 只刷普通难度 back off, then the one-time walk-through in
# src/ui/shell/new_setting_notice.py, like 快速狩猎's).
EVENT_NOTICE_KEY = "_活动战斗新设定提示"
# Quick battle only exists on stages 5, 10 and 15 of both modes (Leo
# 2026-10-14 「快速戰鬥只能選 5 10 15 普通挑戰都是」), so the cap is one of them.
CAP_STAGES = (5, 10, 15)
CAP_OPTIONS = [str(stage) for stage in CAP_STAGES]

# The pool may sit right after the event currency ("8,500 0/5"); refuse a
# match that starts inside another number so "8,5000/5" is not read as 5000.
# OCR often glues the two (live 2026-10-09: "5,9005/5" for 5,900 and 5/5), so
# the currency's three digits after its comma are split off first.  The comma
# can read as a dot (a player's 1080p frame, 2026-10-10: "5.650").
CURRENCY_GLUED_PATTERN = re.compile(r"(?<![\d,.])(\d{1,3}(?:[,.]\d{3})+)(?=\d)")
AP_PATTERN = re.compile(r"(?<![\d,.])(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
BONUS_PATTERN = re.compile(r"\+\s*(\d+)")
# The bonus beside the pool is a few AP; more digits than this is a misread.
AP_BONUS_MAX = 99
COST_PATTERN = re.compile(r"(\d+)\s*$")
PROGRESS_PATTERN = re.compile(r"第(\d+)次[/／]共(\d+)次")
# The 繁中 client words the chain's line 「目前於5次之中進行3次」 (total first,
# as 镜中之战's 「目前於1次之中進行1次」, 2K clone 2026-11-03); the word table
# makes it 「5次之中正在进行3次」.  PROGRESS_PATTERN never matched it, so on
# 繁中 no battle of the chain counted as seen, and the gap after a battle
# (pan, MVP, VICTORY, fade) fell back to 8 s + one tap + 8 s: player summary
# v0.5.7 2026-12-05 (繁中, 1920x1080) stopped 「打完后停在认不出的画面」 on the
# chain's VICTORY.
PROGRESS_PATTERN_TW = re.compile(r"(\d+)次之中(?:正在)?进行(?:第)?(\d+)次")


def parse_progress(text: str) -> tuple[int, int] | None:
    """(battle, of battles) from the chain's line, 简中 or 繁中, or None."""
    normalized = normalize_ocr_text(text)
    match = PROGRESS_PATTERN.search(normalized)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = PROGRESS_PATTERN_TW.search(normalized)
    if match:
        return int(match.group(2)), int(match.group(1))
    return None


def parse_ap(text: str) -> tuple[int | None, int]:
    """Return (free AP, bonus AP) from the top-bar OCR text, e.g. '0/5 +3'."""
    normalized = str(text).replace("／", "/").replace("|", " ")
    normalized = CURRENCY_GLUED_PATTERN.sub(r"\1 ", normalized)
    free_match = AP_PATTERN.search(normalized)
    if free_match and int(free_match.group(2)) <= 0:
        free_match = None
    # A pool above its top ("25/5": the AP icon read as a 2, Leo's frame at
    # 1080p, 2026-10-10) is not stripped to a guess: any AP above 0 opens the
    # dialog, whose MAX with 仅使用免费活动AP on decides the count (Leo 08:58Z
    # 「超過上限 一樣點開來打 不要去前面字 大於0 就是點開來打就對了」).  It counts
    # as the top itself, never more (Leo 2026-10-14: every value in a sane
    # range), so the free-AP cost check still holds.
    free = None
    if free_match:
        free = min(int(free_match.group(1)), int(free_match.group(2)))
    tail = normalized[free_match.end():] if free_match else normalized
    bonus_match = BONUS_PATTERN.search(tail)
    bonus = int(bonus_match.group(1)) if bonus_match else 0
    return free, bonus if bonus <= AP_BONUS_MAX else 0


def parse_battle_cost(text: str) -> int | None:
    """Return N from the dialog start button text '战斗 N' (OCR may add noise)."""
    cleaned = re.sub(r"[^\d战斗]", " ", str(text))
    if "战斗" not in cleaned:
        return None
    match = COST_PATTERN.search(cleaned.strip())
    return int(match.group(1)) if match else None


def mode_name_in(text: str, mode: str) -> bool:
    """``mode`` in ``text``, allowing one dropped or changed later character."""
    normalized = normalize_ocr_text(text)
    if mode in normalized:
        return True
    head, tail = mode[:2], mode[2:]
    for start in (m.start() for m in re.finditer(re.escape(head), normalized)):
        after = normalized[start + 2 : start + 2 + len(tail)]
        same = sum(a == b for a, b in zip(after, tail))
        if same >= len(tail) - 1 and same >= MODE_NAME_MIN_TAIL:
            return True
    return False


def parse_stage_number(text: str, mode: str) -> int | None:
    match = re.search(re.escape(mode) + r"\s*(\d{1,2})", normalize_ocr_text(text))
    return int(match.group(1)) if match else None


class EventBattleTask(EventPresetMixin, EventStoryMixin, _ClaimTaskBase):
    claim_log_name = "event_battle"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "活动每日战斗"
        self.description = (
            "进入当期活动：普通战斗→挑战战斗用自动战斗推进未通关关卡；"
            "两种都通关后对挑战战斗15快速战斗。绝不点击补充AP。"
        )
        self.icon = FluentIcon.PLAY
        self.default_config.update(
            {
                "仅使用免费活动AP": True,
                "每次最多战斗场数": 5,
                STORY_ON_KEY: True,
                NORMAL_ONLY_KEY: False,
                CHALLENGE_CAP_KEY: str(LAST_STAGE),
                **PRESET_DEFAULTS,
                "横幅轮播等待秒数": MAX_WAIT_SECONDS,
                "单场战斗超时秒数": 240.0,
                EVENT_NOTICE_KEY: False,
            }
        )
        self.config_description.update(
            {
                "仅使用免费活动AP": "只用每日免费活动AP（顶部 a/5），不动用额外的 +AP。",
                "每次最多战斗场数": "一次运行最多进行的战斗场数（0 表示用完可用AP）。",
                STORY_ON_KEY: STORY_ON_TEXT,
                NORMAL_ONLY_KEY: "完全不打挑战战斗；普通战斗通关后，剩下的AP用快速战斗刷普通战斗15。",
                CHALLENGE_CAP_KEY: "挑战战斗只推到这一关（快速战斗只有第5、10、15关）；到了之后剩下的AP用快速战斗刷这一关。",
                PRESET_ON_KEY: (
                    "还有关卡没通关时，开打前先到关卡页的「角色」，按「预设」换成你选的队伍"
                    "（装备跟着换），再照常连战。快速战斗不用队伍，不会换。"
                ),
                "横幅轮播等待秒数": "横幅轮播到别的活动时，最多等待多久让它转回来。",
                "单场战斗超时秒数": "自动战斗每一场允许的最长时间，超时视为失败。",
            }
        )
        # Leo 2026-10-14: the remaining AP always goes to quick battle (no
        # setting to turn it off), and the cap row hides while only normal
        # is fought.
        self.config_type.update(
            {
                CHALLENGE_CAP_KEY: {"type": "drop_down", "options": CAP_OPTIONS},
                NORMAL_ONLY_KEY: {"sub_configs": {False: [CHALLENGE_CAP_KEY]}},
            }
        )
        self._battles_done = 0
        self._why = ""
        self._page_deadline = None
        self._hub_unsure = False
        self._mode_unopened = False

    def load_config(self):
        # Saved settings from before this update: 只刷普通难度 goes back off
        # and the cap back to 15 (Leo 2026-10-14 「把它改成不打勾」「預設要不勾而且
        # 挑戰關15」), and the tool shows the settings once.  A new install has no file and starts unticked anyway.
        path = Path(get_relative_path(Config.config_folder, f"{self.__class__.__name__}.json"))
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            saved = {}
        super().load_config()
        if isinstance(saved, dict) and saved and EVENT_NOTICE_KEY not in saved:
            self.config[NORMAL_ONLY_KEY] = False
            self.config[CHALLENGE_CAP_KEY] = str(LAST_STAGE)
            self.config[EVENT_NOTICE_KEY] = True

    # -- stuck-page guard ---------------------------------------------------

    def capture_frame(self, screenshot_name: str | None = None):
        deadline = getattr(self, "_page_deadline", None)
        if deadline is not None and monotonic() > deadline:
            # Raised again on every later frame until run_claim ends: a look
            # that swallows errors (the shared popup check) or a press after
            # it cannot turn the guard off.
            self._page_stuck = True
        if getattr(self, "_page_stuck", False):
            step = str((getattr(self, "info", None) or {}).get("当前阶段") or "").strip()
            where = f"在活动页（{step}）" if step else "在活动页"
            raise _StuckOnEventPage(
                f"{where} {PAGE_STUCK_SECONDS:.0f} 秒没走到下一步（点了没反应或认不出画面）"
            )
        frame = super().capture_frame(screenshot_name)
        if deadline is not None:
            self._loading_pushes_guard(frame)
        return frame

    def _loading_pushes_guard(self, frame) -> None:
        """A black loading frame pushes the guard back, up to
        LOADING_MAX_SECONDS from when the loading started."""
        now = monotonic()
        if not is_loading_dark(frame):
            self._loading_since = None
            return
        since = getattr(self, "_loading_since", None)
        if since is None:
            since = self._loading_since = now
        pushed = min(since + LOADING_MAX_SECONDS, now + PAGE_STUCK_SECONDS)
        self._page_deadline = max(self._page_deadline, pushed)

    def _page_wait(self, timeout: float) -> ProgressWait:
        """``timeout``, stretched only by the black loading screen (up to
        LOADING_MAX_SECONDS): the event art keeps moving, so movement does
        not count here (see ``_page_wait_over``).

        The page guard waits for it: a step that may wait longer than the
        guard (banner click: 6 + 2 + 10 s) used to be cut off by the guard's
        「10 秒没走到下一步」, which hid the step's own reason and remedy
        (player v0.3.5 2026-11-09, Leo 「報告要寫出真正卡在哪」)."""
        self._hold_guard(timeout)
        return ProgressWait(monotonic(), stuck=max(0.0, timeout), cap=max(timeout, LOADING_MAX_SECONDS))

    @staticmethod
    def _page_wait_over(wait: ProgressWait, frame) -> bool:
        # No picture to the still timer: only the loading screen resets it.
        return wait.over(None, monotonic(), loading=is_loading_dark(frame))

    def operate(self, func, block: bool = True, restore_cursor: bool = True, cursor: bool = True):
        self._progressed()  # a press is a step too
        return super().operate(func, block=block, restore_cursor=restore_cursor, cursor=cursor)

    def _progressed(self) -> None:
        """A page, stage or battle was reached: the guard starts over."""
        if getattr(self, "_page_deadline", None) is not None:
            self._page_deadline = monotonic() + PAGE_STUCK_SECONDS

    def _recognised(self) -> None:
        """What a step waited for was read (a page, a dialog, a count): both
        10 s watches start over, the page guard and the still-screen watch.

        A player's v0.3.23 run (1920x1080 at 125%, 2026-11-17) pressed
        快速战斗, saw the dialog open, and was stopped 「10 秒没走到下一步」
        while looking at its 仅使用免费活动AP switch: reading the big dialog
        area (the 活动AP不足 check, then the dialog check) took that PC about
        9 s, and the dialog showing never counted, so the 10 s ran from the
        press (replayed in tests/test_event_quick_dialog_slow_pc.py).  Leo 2026-10-15 「我說的10秒是卡死 或者辨識
        不到」: a page that is being read is not stuck.  Not called on a press
        (operate): the still-screen watch's 「点了几次都没变化」 count must keep
        going there.
        """
        self._progressed()
        note = getattr(self, "note_progress", None)
        if callable(note):
            note()

    def look_again(self, look, label: str = "", grace: float = SLOW_PC_GRACE_SECONDS, popups: bool = True):
        """BaseBD2Task.look_again with the page guard held while it looks.

        Its ``grace`` counts only the sleeps between looks (0.25 s each), not
        the OCR of each look, so a 5 s look that finds nothing makes 21 reads
        and runs well past the guard's 10 s: the guard ended it 「10 秒没走到
        下一步」 before it could say what was missing or try its remedy (player
        v0.5.39 2026-12-11, the stage list never scrolled).  A look that is
        running is the step's own wait (as ``_page_wait``); it stays bounded
        by its grace, and the guard starts again after it.
        """

        def held():
            self._hold_guard(LOOK_GUARD_HOLD_SECONDS)
            return look()

        return super().look_again(held, label, grace, popups)

    def _hold_guard(self, seconds: float) -> None:
        """A step's own wait of ``seconds`` is running: the guard does not end it."""
        deadline = getattr(self, "_page_deadline", None)
        if deadline is not None:
            self._page_deadline = max(deadline, monotonic() + max(0.0, seconds) + GUARD_MARGIN_SECONDS)

    def _unguarded(self, step):
        """``step`` has its own limits (going home, a load): no page guard meanwhile."""
        self._pause_guard()
        try:
            return step()
        finally:
            self._resume_guard()

    def _pause_guard(self) -> None:
        self._page_deadline = None
        self._page_stuck = False

    def _resume_guard(self) -> None:
        self._page_deadline = monotonic() + PAGE_STUCK_SECONDS

    # -- task entry ---------------------------------------------------------

    def run_claim(self) -> bool:
        self._battles_done = 0
        self._why = ""
        self._reset_preset()
        self._reset_story()
        self._resume_guard()
        try:
            # _StuckOnEventPage goes on up: the run goes home and tries again
            # once (BaseBD2Task._run_watched).
            return self._run_claim()
        finally:
            self._pause_guard()

    def _run_claim(self) -> bool:
        self._defeated = False
        self._lost_stage = None
        modes = self._modes()
        farm = None  # (mode, stage) for the AP left once nothing more can be pushed
        stuck: list[str] = []
        unopened: list[str] = []
        done_text = "完成"
        for at, mode in enumerate(modes):
            if self._battle_budget() <= 0:
                break
            self._mode_unopened = False
            result = self._run_mode(mode)
            if result == "no_event":
                return self._no_event()
            if result == "failed" and self._mode_unopened and at + 1 < len(modes):
                # Leo 2026-11-09: once on the event page, 普通 or 挑战 must be
                # tried; one that would not open does not end the run.
                unopened.append(f"{mode}：{self._why}")
                self.log_warning(f"活动每日战斗：{mode}没打开（{self._why}），改试下一个。")
                self._why = ""
                continue
            if result == "failed":
                if unopened:
                    self._why = "；".join(unopened + [f"{mode}：{self._why}"])
                return self._event_fail(mode)
            if result == "no_ap":
                return self._finish(self._no_ap_text())
            if result == "defeated":
                return self._finish_defeated(mode)
            if result == "stuck":
                # The next stage may simply not be open yet (events unlock
                # stages over days): the next mode still gets its turn, but
                # nothing is quick-battled today.
                where = getattr(self, "_stuck_stage", None)
                where = f"第{where}关" if where else "已通关的关卡"
                stuck.append(f"{mode}停在{where}，下一关没认出来")
                continue
            if result == "capped":
                farm = (mode, self._stage_cap(mode))
                done_text = f"{mode}已推到设置的第{farm[1]}关"
                break
            if result != "cleared":
                return self._finish(f"{mode}已推进")
        else:
            farm = None if stuck else (modes[-1], self._stage_cap(modes[-1]))
        if stuck and farm is None:
            note = "；".join(stuck) + "。活动AP留着没用（不会拿去快速战斗还没推到的关卡）"
            self.log_warning(f"活动每日战斗：{note}", notify=True)
            run_report.add_skip_note(note)
            return self._finish("没推到设置的关卡，没有快速战斗")
        if farm and self._battle_budget() > 0:
            mode, stage = farm
            label = f"{mode}{stage}快速战斗"
            result = self._run_quick_battle(mode, stage)
            if result == "done" and getattr(self, "_quick_short", False) and self._battle_budget() > 0:
                # Fewer battles than wanted: the window may have held fewer
                # than the AP allowed (player 2026-12-07 「每次
                # 只打一次」).  The second try reads the AP first and stops at
                # 0 (no_ap) before opening anything; MAX still decides.
                self.log_info(
                    f"活动每日战斗：快速战斗后还能打 {self._battle_budget()} 场，再看一次活动AP。"
                )
                again = self._run_quick_battle(mode, stage)
                if again in ("failed", "no_event"):
                    result = again
            if result == "no_event":
                return self._no_event()
            if result == "failed":
                return self._event_fail(label)
            if result == "skipped":
                note = (
                    f"{done_text}，但快速战斗没执行：{mode}左边列表里没选到第{stage}关，"
                    "今天剩下的活动AP没用掉"
                )
                self.log_warning(f"活动每日战斗：{note}。", notify=True)
                run_report.add_skip_note(note)
                return self._finish("快速战斗未执行")
            if result == "no_ap":
                return self._finish(f"{done_text}，{self._no_ap_text()}")
            return self._finish(f"{done_text}，已用快速战斗刷{mode}{stage}")
        return self._finish(done_text)

    def _finish_defeated(self, mode: str) -> bool:
        """A lost battle ends today's event battles (Leo 2026-10-14 「挑戰失敗的話
        就直接回主畫面每日五場就不打了且要在報表跟玩家說明」)."""
        where = f"{mode}第{self._lost_stage}关" if self._lost_stage else mode
        unused = "" if self._battles_done else "，活动AP没有用掉"
        note = (
            f"{where}打输了{unused}，今天的活动战斗不再继续，已回主页。"
            "可以把「挑战战斗最高关卡」设成打得过的关卡，或打开「只刷普通难度」"
        )
        run_report.add_skip_note(note)
        return self._finish(f"{where}打输了{unused}，今天不再打")

    def _modes(self) -> tuple[str, ...]:
        if bool(self.config.get(NORMAL_ONLY_KEY, False)):
            return (NORMAL_MODE,)
        return MODES

    def _stage_cap(self, mode: str) -> int:
        """The last stage auto battle may push ``mode`` to (挑战战斗最高关卡)."""
        if mode != CHALLENGE_MODE:
            return LAST_STAGE
        try:
            cap = int(str(self.config.get(CHALLENGE_CAP_KEY, LAST_STAGE)).strip())
        except (TypeError, ValueError):
            cap = LAST_STAGE
        # A stage without quick battle is rounded down to one that has it.
        return max([stage for stage in CAP_STAGES if stage <= cap] or [CAP_STAGES[0]])

    def _no_ap_text(self) -> str:
        if bool(self.config.get("仅使用免费活动AP", True)):
            return "今天的免费活动AP已用完"
        return "今天的活动AP已用完"

    def _no_event(self) -> bool:
        # Between events there is simply nothing to fight: not a failure.
        self.log_warning(
            "活动每日战斗：主页右侧未发现活动横幅（关键词未命中），视为当前没有活动。",
            notify=True,
        )
        return self._finish("未发现进行中的活动")

    def _finish(self, message: str) -> bool:
        self._pause_guard()
        seen = getattr(self, "_stories_seen", 0)
        if seen:
            message = f"看了活动剧情 {seen} 集，{message}"
        self.info_set("活动战斗结果", f"{message}，本次战斗 {self._battles_done} 场")
        self.log_info(f"活动每日战斗：{message}，本次战斗 {self._battles_done} 场。")
        if not (self._back_home_by_route() or recover_to_home(self)):
            return self._claim_fail("返回主页")
        return True

    def _back_home_by_route(self) -> bool:
        """关卡页 → 活动页 → 主页 with the back arrow, each step confirmed.

        The way out of the event is always the same; the general recovery
        worked out each page first (~4 s a look) and read for notices, 22 s
        from the stage page to 主页 (Leo's 2K run 2026-12-04 08:31:15-37).
        False (nothing more pressed) as soon as a page is not the expected
        one: the general recovery takes over from there.
        """
        if self._wait_for_home_confirmation("活动结束主页确认", timeout=0.0):
            return True
        where = self._where_in_event(grace=ROUTE_LOOK_SECONDS)
        if not where:
            return False
        self.info_set("当前阶段", "活动：按返回回主页")
        if where != "hub":
            self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下一行等活动首页，没等到交给一般恢复
            if not self._wait_for_hub(timeout=HUB_RETRY_SECONDS):  # 有备案：一般恢复（recover_to_home）接手
                return False
        self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下一行等主页（含加载），没等到交给一般恢复
        return self._wait_for_home_confirmation("活动返回主页")

    def _failed(self, why: str) -> str:
        """Keep why this step failed for the 问题摘要; returns "failed"."""
        self._why = why
        return "failed"

    def _event_fail(self, stage: str) -> bool:
        self._pause_guard()
        self._save_flow_diagnostic(f"{self.claim_log_name}_{stage}_failed")
        self._settle_before_recovery()
        recover_to_home(self)
        # A player's summary said only 「普通战斗失败」 (2026-10-10): _claim_fail
        # writes the reason _failed kept.
        return self._claim_fail(stage)

    def _settle_before_recovery(self) -> None:
        """Let a running chain end and leave its result screen first.

        Recovery only knows back arrows and 取消: it would click the battle UI
        and cannot press the result screen's 返回 (review 2026-09-26).
        """
        end_at = monotonic() + FAIL_SETTLE_SECONDS
        calm = 0
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            if self._in_battle(frame) or self._auto_battle_shown(frame):
                calm = 0
                self.info_set("当前阶段", "失败后等待战斗结束")
                self.sleep(2.0)
                continue
            buttons = self._roi_boxes(frame, RESULT_BUTTONS_ROI, "战斗结果")
            if self._box_with(buttons, (RESULT_BACK_TEXT,)) is None:
                if self._defeat_shown(frame):
                    self._leave_defeat_screen()
                return
            # Two calm frames: the result screen, not a transition flash.
            calm += 1
            if calm >= 2:
                self._leave_result_screen()
                return
            self.sleep(1.0)

    def _battle_budget(self) -> int:
        cap = int(self.config.get("每次最多战斗场数", 5))
        return 999 if cap <= 0 else cap - self._battles_done

    # -- navigation ---------------------------------------------------------

    def _find_stable_banner(self, keywords: tuple[str, ...]):
        """Return the banner caption box once two reads agree on its position.

        The banners rotate; clicking a position read before the carousel
        moved could open a different banner.
        """
        self._progressed()  # the carousel wait has its own limit
        wait = float(self.config.get("横幅轮播等待秒数", MAX_WAIT_SECONDS))
        end_at = monotonic() + min(max(wait, 0.0), MAX_WAIT_SECONDS)
        self._hold_guard(min(max(wait, 0.0), MAX_WAIT_SECONDS))
        tolerance = BANNER_POSITION_TOLERANCE / REFERENCE_WIDTH * max(1, int(self.width))
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            boxes = self._roi_boxes(self.capture_frame(), HOME_BANNER_ROI, "活动横幅")
            self.info_set("活动横幅 OCR", self._boxes_text(boxes) or "-")
            first = self._box_with(boxes, keywords)
            if first is None:
                self.sleep(1.0)
                continue
            self.sleep(0.6)
            again = self._box_with(
                self._roi_boxes(self.capture_frame(), HOME_BANNER_ROI, "活动横幅"),
                keywords,
            )
            if again is None:
                continue
            a = self._ocr_box_center(first)
            b = self._ocr_box_center(again)
            if a and b and abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance:
                return again
        return None

    def _enter_hub(self) -> str:
        """Open the event hub: ok / no_event / failed.

        After one mode the game is still inside the event: back out of its
        stage page to the hub instead of going home and through the banner
        again (user, 2026-09-27).
        """
        self.info_set("当前阶段", "进活动页")
        # Already on 主页 (一键日常 comes from the task before): straight to
        # the banner.  Looking for the event page first, with its grace,
        # cost ~6 s there (Leo's 2K run 2026-12-04 08:28:14-08:28:20).
        if not self._wait_for_home_confirmation("活动入口前主页确认", timeout=0.0):
            where = self._where_in_event()
            if where == "hub":
                return "ok"
            if where:
                self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下面等活动首页，没等到就回主页
                if self._wait_for_hub(timeout=HUB_RETRY_SECONDS):
                    return "ok"
            self.info_set("当前阶段", "回主页去点活动横幅")
            if not self._unguarded(lambda: recover_to_home(self)):
                return self._failed("回不到主页，没能去点活动横幅")
            if not self._unguarded(lambda: self._wait_for_home_confirmation("活动入口前主页确认")):
                return self._failed("没认出主页，没去点活动横幅")
        keywords = BANNER_KEYWORDS
        for attempt in range(1, BANNER_CLICK_ATTEMPTS + 1):
            self.info_set("当前阶段", "主页找活动横幅")
            banner = self._find_stable_banner(keywords)
            if banner is None:
                # Home confirmed yet no caption during a whole carousel cycle.
                if attempt == 1:
                    return "no_event"
                return self._failed("点了活动横幅没进去，之后横幅也找不到了")
            self._sleep_after_recognition()
            self._click_box(banner, after_sleep=1.0)  # 不用确认：循环里还在主页就再点横幅
            self.info_set("当前阶段", "点了活动横幅，等活动页")
            if self._wait_for_hub(timeout=HUB_RETRY_SECONDS):
                self._hub_since = monotonic()
                return "ok"
            self._hold_guard(2.0)
            if self._wait_for_home_confirmation("活动横幅重试前主页确认", timeout=2.0):
                # Swallowed click: still on home, look for the banner again.
                self.log_info(f"活动每日战斗：第{attempt}次点击横幅未生效，重试。")
                continue
            # Left home (loading): give the hub its full time.
            if self._wait_for_hub(timeout=MAX_WAIT_SECONDS):
                self._hub_since = monotonic()
                return "ok"
            # Leo 2026-11-09 「我都打開活動頁了，那程式一定得去普通戰鬥或挑戰戰鬥」:
            # home is gone after the banner, so this is most likely the event
            # page the checks did not recognise.  The mode buttons are looked
            # for anyway (text, swords, usual spot); the stage page decides.
            self.log_info(
                "活动每日战斗：点了活动横幅后没认出活动页，但已经离开主页，照样去找普通／挑战战斗。"
            )
            self._hub_unsure = True
            return "ok"
        return self._failed(f"活动横幅点了 {BANNER_CLICK_ATTEMPTS} 次都没进活动页")

    def _where_in_event(self, grace: float = SLOW_PC_GRACE_SECONDS) -> str:
        """"hub", a mode whose stage page shows, or "" (not inside the event).

        Looked at again for ``grace``: one look of each used to decide, and a
        player's run on the 挑战战斗 page (v0.3.5 2026-11-09, both modes just
        cleared, about to quick-battle 挑战15) missed it once and went home
        from there instead; the trip home then ran into the page guard.
        """
        self._hold_guard(grace)

        def look():
            if self._wait_for_hub(timeout=0.0):
                return "hub"
            return next(
                (mode for mode in MODES if self._wait_for_stage_page(mode, timeout=0.0, quiet=True)),
                None,
            )

        return wait_for(look, max(0.0, grace), sleep=self.sleep, poll=0.5) or ""

    def _wait_for_hub(self, timeout: float = MAX_WAIT_SECONDS) -> bool:
        wait = self._page_wait(timeout)
        while True:
            frame = self.capture_frame()
            if not is_loading_dark(frame):
                boxes = self._roi_boxes(frame, HUB_BUTTON_ROI, "活动页")
                text = self._boxes_text(boxes)
                self.info_set("活动页 OCR", text or "-")
                if self._hub_shown(frame, text):
                    self._recognised()
                    return True
            if self._page_wait_over(wait, frame):
                return False
            self.sleep(0.8)

    @staticmethod
    def _hub_shown(frame, text: str) -> bool:
        """Both modes' names, or one name and the two crossed-swords icons."""
        named = sum(mode_name_in(text, mode) for mode in HUB_KEYWORDS)
        return named == len(HUB_KEYWORDS) or (named >= 1 and len(sword_icon_points(frame)) == 2)

    def _open_mode(self, mode: str) -> str:
        """Open one mode's stage page from home: ok / no_event / failed."""
        self._hub_unsure = False
        self._hub_since = None
        entered = self._enter_hub()
        if entered != "ok":
            return entered
        if not self._hub_unsure and not self._watch_event_stories():
            entered = self._enter_hub()
            if entered != "ok":
                return entered
        opened = self._open_mode_from_hub(mode)
        if opened == "failed" and self._hub_unsure:
            self._why = f"点了活动横幅后没认出活动页，照样试了：{self._why}"
        return opened

    def _open_mode_from_hub(self, mode: str) -> str:
        for attempt in range(1, MODE_CLICK_ATTEMPTS + 1):
            self._hub_read = ""
            self.info_set("当前阶段", f"活动页找「{mode}」")
            self._hold_guard(SLOW_PC_GRACE_SECONDS)
            button = wait_for(
                lambda: self._mode_button(mode), SLOW_PC_GRACE_SECONDS, sleep=self.sleep, poll=0.5
            )
            missed = f"活动页里没找到「{mode}」（下方读到：{self._hub_read[:40] or '-'}）"
            usual = button is None
            if usual:
                # Pressed once only: the hub was seen, a wrong spot opens nothing paid.
                button = self._usual_mode_button(self.capture_frame(), mode)
            if button is None:
                return self._failed(missed)
            self._sleep_after_recognition()
            self._let_new_hub_settle()
            self._click_box(button, after_sleep=1.5)  # 不用确认：循环里还在活动页就再点
            self.info_set("当前阶段", f"点了「{mode}」，等关卡页")
            seen = self._after_mode_press(mode)
            if seen == "stage":
                return "ok"
            if seen == "left" and self._wait_for_stage_page(mode, timeout=HUB_RETRY_SECONDS, quiet=True):
                return "ok"
            if usual:
                return self._failed(f"{missed}，照平常位置点了一下也没进关卡页")
            if seen == "dropped" or self._wait_for_hub(timeout=2.0):
                self.log_info(f"活动每日战斗：第{attempt}次点击{mode}未生效，重试。")
                continue
            if self._wait_for_stage_page(mode):
                return "ok"
            return self._failed(f"点了「{mode}」后关卡页一直没出来")
        return self._failed(f"「{mode}」点了 {MODE_CLICK_ATTEMPTS} 次都没进关卡页")

    def _let_new_hub_settle(self) -> None:
        """Before the first press on a hub just opened from the banner, wait
        until HUB_FIRST_PRESS_SETTLE_SECONDS have passed since it showed."""
        since, self._hub_since = getattr(self, "_hub_since", None), None
        if since is None:
            return
        rest = HUB_FIRST_PRESS_SETTLE_SECONDS - (monotonic() - since)
        if rest > 0:
            self._hold_guard(rest)
            self.sleep(rest)

    def _after_mode_press(self, mode: str) -> str:
        """Right after a mode press: "stage" (its page shows), "dropped" (the
        hub stayed for DROPPED_PRESS_HUB_LOOKS looks: the game did not take
        the press) or "left" (the hub went away, the page is not there yet:
        the usual wait through the loading screen follows)."""
        hub_looks = 0

        def look():
            nonlocal hub_looks
            if self._wait_for_stage_page(mode, timeout=0.0, quiet=True):
                return "stage"
            if not self._wait_for_hub(timeout=0.0):
                return "left"
            hub_looks += 1
            if hub_looks >= DROPPED_PRESS_HUB_LOOKS:
                self.log_info(f"活动每日战斗：点了「{mode}」后活动页一直没变，马上再点。")
                return "dropped"
            return None

        self._hold_guard(HUB_RETRY_SECONDS)
        return wait_for(look, HUB_RETRY_SECONDS, sleep=self.sleep, poll=0.8) or "left"

    def _mode_button(self, mode: str):
        """The hub's ``mode`` button on a fresh frame, also when OCR cut it in two."""
        frame = self.capture_frame()
        boxes = self._roi_boxes(frame, HUB_BUTTON_ROI, "活动页")
        self._hub_read = self._boxes_text(boxes)
        whole = next((b for b in boxes if mode_name_in(getattr(b, "name", ""), mode)), None)
        return whole or self._joined_box(boxes, mode) or self._sword_button(frame, mode)

    def _sword_button(self, frame, mode: str):
        """The mode's label under its crossed-swords icon, when exactly two show."""
        points = sword_icon_points(frame)
        if len(points) != 2:
            return None
        x, y = points[0] if mode == NORMAL_MODE else points[1]
        scale = frame.shape[0] / REFERENCE_HEIGHT
        self.log_info(f"活动每日战斗：没读到「{mode}」的字，按双剑图示认出它的位置。")
        return SimpleNamespace(name=mode, x=x - 1, y=y + SWORD_ICON_LABEL_OFFSET * scale - 1,
                               width=2, height=2)

    def _usual_mode_button(self, frame, mode: str):
        """Last resort: where the mode's label usually sits (Leo 2026-10-11)."""
        point = MODE_USUAL_POINTS.get(mode)
        if point is None:
            return None
        sx = frame.shape[1] / REFERENCE_WIDTH
        sy = frame.shape[0] / REFERENCE_HEIGHT
        self.log_info(f"活动每日战斗：字和图示都没认出「{mode}」，照它平常的位置点一下。")
        return SimpleNamespace(name=mode, x=point[0] * sx - 1, y=point[1] * sy - 1,
                               width=2, height=2)

    @classmethod
    def _joined_box(cls, boxes: list, word: str):
        """Two or three neighbouring boxes on one line that only together read ``word``."""
        wanted = normalize_ocr_text(word)
        placed = []
        for box in boxes:
            values = tuple(getattr(box, key, None) for key in ("x", "y", "width", "height"))
            if wanted and None not in values:
                placed.append((tuple(float(v) for v in values), normalize_ocr_text(box.name)))
        for first in placed:
            line = sorted(
                (p for p in placed if p[0][0] >= first[0][0] and cls._same_line(first[0], p[0])),
                key=lambda p: p[0][0],
            )
            for count in (2, 3):
                parts = line[:count]
                if len(parts) < count or not cls._close_together(parts):
                    break
                texts = [text for _box, text in parts]
                joined = "".join(texts)
                at = joined.find(wanted)
                # The word must start in the first piece and end in the last.
                last_starts = len(joined) - len(texts[-1])
                if at < 0 or at >= len(texts[0]) or at + len(wanted) <= last_starts:
                    continue
                left = min(b[0] for b, _t in parts)
                top = min(b[1] for b, _t in parts)
                right = max(b[0] + b[2] for b, _t in parts)
                bottom = max(b[1] + b[3] for b, _t in parts)
                return SimpleNamespace(
                    name=joined, x=left, y=top, width=right - left, height=bottom - top
                )
        return None

    @staticmethod
    def _same_line(a: tuple, b: tuple) -> bool:
        height = max(a[3], b[3], 1.0)
        return abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) <= height / 2

    @staticmethod
    def _close_together(parts: list) -> bool:
        """Left to right with gaps of at most MODE_BUTTON_JOIN_GAP text heights."""
        for (a, _ta), (b, _tb) in zip(parts, parts[1:]):
            height = max(a[3], b[3], 1.0)
            if b[0] - (a[0] + a[2]) > MODE_BUTTON_JOIN_GAP * height:
                return False
        return True

    def _wait_for_stage_page(
        self,
        mode: str,
        timeout: float = MAX_WAIT_SECONDS,
        quiet: bool = False,
    ) -> bool:
        wait = self._page_wait(timeout)
        while True:
            frame = self.capture_frame()
            if not is_loading_dark(frame) and self._title_visible(frame, (mode,), mode):
                panel = self._boxes_text(self._roi_boxes(frame, PANEL_TITLE_ROI, f"{mode}关卡"))
                # The stage number, else the page's own buttons: a number the
                # art makes unreadable must not keep the run off a page it is
                # on (Leo 2026-11-09 「一定得去普通戰鬥或挑戰戰鬥嘗試」).
                if parse_stage_number(panel, mode) is not None or self._stage_buttons_shown(frame):
                    self._recognised()
                    return True
            if self._page_wait_over(wait, frame):
                break
            self.sleep(0.8)
        if not quiet:
            self.log_info(f"活动每日战斗：未确认{mode}关卡页。")
        return False

    def _stage_buttons_shown(self, frame) -> bool:
        """自动战斗 or 快速战斗 at the stage page's bottom right."""
        toggle = self._boxes_text(self._roi_boxes(frame, AUTO_TOGGLE_ROI, "自动战斗开关"))
        buttons = self._boxes_text(self._roi_boxes(frame, BOTTOM_BUTTONS_ROI, "关卡按钮"))
        return (
            keyword_match_count(toggle, (AUTO_TOGGLE_TEXT,)) >= 1
            or keyword_match_count(buttons, (QUICK_BATTLE_TEXT,)) >= 1
        )

    # -- stage page state ---------------------------------------------------

    def _stable_stage_state(self, mode: str) -> dict:
        """Read the stage page until two reads agree and the page is drawn.

        The page can show its title and stage before the top bar's AP: a
        player's 1080p run (2026-10-10) read the AP empty twice right after
        the loading screen and stopped with 「活动AP没读到」, while its frame a
        moment later showed 5/5.  Drawn means the AP and 自动战斗 or 快速战斗
        read (Leo 09:00Z: they are on the same page, one late means both
        late).  Up to AP_READ_SECONDS; then the last read.
        """
        self._hold_guard(AP_READ_SECONDS)
        reads = [self._stage_state(mode)]

        def agreed():
            self.sleep(0.8)
            current = self._stage_state(mode)
            previous = reads[-1]
            reads.append(current)
            same = all(current[key] == previous[key] for key in STATE_KEYS)
            drawn = current["free_ap"] is not None and (current["auto"] or current["quick"])
            return current if same and drawn else None

        return wait_for(agreed, AP_READ_SECONDS, sleep=self.sleep, poll=0.0) or reads[-1]

    def _panel_stage(self, mode: str) -> int | None:
        panel = self._boxes_text(
            self._roi_boxes(self.capture_frame(), PANEL_TITLE_ROI, f"{mode}关卡")
        )
        return parse_stage_number(panel, mode)

    def _stage_list_rows(self) -> dict[int, tuple[float, float]]:
        """The stage numbers read in the left list: {number: centre} in
        reference coordinates.

        A number read twice on one row keeps its longest reading: 「10」 was
        also read as 「1」 at the same height (4K live 2026-12-11), which put
        the read numbers off one line."""
        boxes = self._reference_boxes(self.capture_frame(), STAGE_LIST_ROI, "关卡列表")
        found_numbers = []
        for found in boxes:
            match = re.match(r"\s*(\d{1,2})", normalize_ocr_text(getattr(found, "name", "")))
            if match and 1 <= int(match.group(1)) <= LAST_STAGE:
                text = match.group(1)
                centre = (found.x + found.width / 2, found.y + found.height / 2)
                found_numbers.append((len(text), int(text), centre))
        rows: dict[int, tuple[float, float]] = {}
        for _digits, number, centre in sorted(found_numbers, key=lambda item: -item[0]):
            same_row = any(abs(centre[1] - kept[1]) <= STAGE_LIST_ROW_TOLERANCE for kept in rows.values())
            if number not in rows and not same_row:
                rows[number] = centre
        self.info_set("关卡列表", " ".join(str(number) for number in sorted(rows)) or "-")
        self._list_rows = rows
        if self._list_pitch(rows) is not None:
            # The stage list is being read: the page is not stuck (player
            # v0.5.39 2026-12-11, see _select_stage_scrolling).
            self._recognised()
        return rows

    @staticmethod
    def _list_pitch(rows: dict) -> float | None:
        """Row spacing of the read numbers; None when they do not lie on one
        line (a misread) or too little was read.

        One number alone places the others only when it has two digits
        (10-15): the thin one-digit numbers on the moving art read seldom
        and wrongly (4K live 2026-12-11: with 1-10 shown only 「10」 read),
        and the rows are a fixed 99 px apart."""
        if len(rows) == 1:
            return STAGE_LIST_PITCH if next(iter(rows)) >= 10 else None
        if len(rows) < 2:
            return None
        numbers = sorted(rows)
        first, last = numbers[0], numbers[-1]
        pitch = (rows[last][1] - rows[first][1]) / (last - first)
        if pitch <= 0:
            return None
        for number in numbers:
            expected = rows[first][1] + (number - first) * pitch
            if abs(rows[number][1] - expected) > STAGE_LIST_ROW_TOLERANCE:
                return None
        return pitch

    def _rows_to_show(self, target: int, side: str, rows: dict) -> int:
        """Wheel notches (one row each) that bring ``target`` into the list,
        at most what the list can move (more left it stuck, live 12-11)."""
        pitch = self._list_pitch(rows)
        if pitch is None:
            return STAGE_LIST_MAX_NOTCHES
        last = max(rows)
        y = rows[last][1] + (target - last) * pitch
        first_y = STAGE_LIST_FIRST_ROW_Y
        last_y = first_y + (STAGE_LIST_VISIBLE_ROWS - 1) * STAGE_LIST_PITCH
        away = (first_y - y) if side == "above" else (y - last_y)
        return max(1, min(STAGE_LIST_MAX_NOTCHES, round(away / pitch)))

    def _find_stage_in_list(self, target: int):
        """("at", (x, y)) where stage ``target`` sits in the left list,
        ("above", None) / ("below", None) when the read numbers place it
        outside the list (scrolled away), None when the list did not read."""
        rows = self._stage_list_rows()
        if target in rows:
            x, y = rows[target]
            return "at", (round(x), round(y))
        pitch = self._list_pitch(rows)
        if pitch is None:
            return None
        numbers = sorted(rows)
        last = numbers[-1]
        y = rows[last][1] + (target - last) * pitch
        top, height = STAGE_LIST_ROI[1], STAGE_LIST_ROI[3]
        if y < top:
            return "above", None
        if y > top + height:
            return "below", None
        x = sum(rows[number][0] for number in numbers) / len(numbers)
        return "at", (round(x), round(y))

    def _stage_list_point(self, target: int) -> tuple[int, int] | None:
        """Where stage ``target`` sits in the left list (reference coordinates).

        The numbers' art reads about half the time (Leo's frames: 5, 6, 8, 10
        and 11 read, 2-4, 7 and 9 not), so a number not read is placed on the
        line through the read ones; rows are evenly spaced.  None when fewer
        than two read, the read ones do not lie on one line (a misread), or
        the stage is scrolled out of the list.
        """
        found = self._find_stage_in_list(target)
        return found[1] if found and found[0] == "at" else None

    def _select_unfinished_stage(self, mode: str, state: dict) -> dict:
        """With a cleared stage selected, select the next one until 自动战斗 shows.

        A cleared stage shows 快速战斗 and 战斗 but no 自动战斗 (Leo's frames
        of 普通战斗10 and 11, 2026-10-10), which used to read as "all
        cleared".  Up to stage 15; a next stage not found or not selected (a
        locked one) leaves it as before.
        """
        limit = self._stage_cap(mode)
        while state["stage"] is not None and state["stage"] < limit and not state["auto"]:
            current, target = state["stage"], state["stage"] + 1
            if not self._select_stage_scrolling(mode, current, target):
                return state
            state = self._stable_stage_state(mode)
        return state

    def _select_stage(
        self, mode: str, current: int, target: int, grace: float = SLOW_PC_GRACE_SECONDS
    ) -> bool:
        """Select stage ``target`` in the left list; True once the panel shows it.

        A list that reads but places ``target`` outside it (scrolled away)
        returns at once, without the slow-PC grace: looking longer cannot
        show it (``_stage_off_list`` says which way it is).
        """
        self._stage_off_list = None
        found = self.look_again(
            lambda: self._find_stage_in_list(target),
            f"活动每日战斗：{mode}左边列表找第{target}关",
            grace=grace,
        )
        if found and found[0] != "at":
            self._stage_off_list = found[0]
            side = "上面" if found[0] == "above" else "下面"
            self.log_info(
                f"活动每日战斗：{mode}左边列表读到第{self._list_numbers()}关，"
                f"第{target}关在列表{side}，要滚动列表。"
            )
            return False
        if not found:
            self.log_info(
                f"活动每日战斗：{mode}选在第{current}关，左边列表里没认出第{target}关。"
            )
            return False
        point = found[1]
        self.info_set("当前阶段", f"{mode}：从第{current}关改选第{target}关")
        self._sleep_after_recognition()
        outcome = self.press_and_confirm(
            f"{mode}选第{target}关",
            lambda: self._click_reference(*point, after_sleep=0.8),
            lambda: self._panel_stage(mode) == target,
            eager=True,
            still_before=lambda: self._panel_stage(mode) == current,
        )
        if not outcome:
            self.log_info(f"活动每日战斗：{mode}点了第{target}关，右边没换成第{target}关。")
            self._stage_off_list = "pressed"  # on the list: scrolling cannot help
            return False
        self._progressed()
        return True

    def _stage_state(self, mode: str) -> dict:
        frame = self.capture_frame()
        panel = self._boxes_text(self._roi_boxes(frame, PANEL_TITLE_ROI, f"{mode}关卡"))
        ap_text = self._boxes_text(self._roi_boxes(frame, AP_ROI, "活动AP"))
        toggle = self._boxes_text(self._roi_boxes(frame, AUTO_TOGGLE_ROI, "自动战斗开关"))
        buttons = self._boxes_text(self._roi_boxes(frame, BOTTOM_BUTTONS_ROI, "关卡按钮"))
        free, bonus = parse_ap(ap_text)
        state = {
            "stage": parse_stage_number(panel, mode),
            "free_ap": free,
            "bonus_ap": bonus,
            "auto": keyword_match_count(toggle, (AUTO_TOGGLE_TEXT,)) >= 1,
            "quick": keyword_match_count(buttons, (QUICK_BATTLE_TEXT,)) >= 1,
        }
        self.info_set(f"{mode}状态", str(state))
        if state["stage"] is not None or state["auto"] or state["quick"]:
            self._recognised()  # the stage page was read: not stuck
        return state

    def _usable_ap(self, state: dict) -> int:
        free = state["free_ap"] or 0
        if bool(self.config.get("仅使用免费活动AP", True)):
            return free
        return free + state["bonus_ap"]

    # -- auto battle ----------------------------------------------------------

    def _run_mode(self, mode: str) -> str:
        """Return cleared / capped / defeated / no_ap / progressed / no_event /
        failed for one mode.

        capped: every stage up to 挑战战斗最高关卡 is cleared.  defeated: a
        battle was lost; ``_lost_stage`` is the stage it stopped on.
        """
        opened = self._open_mode(mode)
        if opened != "ok":
            self._mode_unopened = opened == "failed"
            return opened
        cap = self._stage_cap(mode)
        for _round in range(3):
            self.info_set("当前阶段", f"读{mode}关卡页")
            state = self._stable_stage_state(mode)
            if not state["auto"] and not state["quick"]:
                # Leo 2026-11-09 「一定得去嘗試點戰鬥或快速戰鬥」: neither read,
                # so 自动战斗 is pressed where it always is.  Opening its dialog
                # spends nothing; the dialog's own checks (free AP switch, MAX,
                # count) decide whether anything is fought.
                if state["free_ap"] == 0:
                    return "no_ap"
                self.log_info(
                    f"活动每日战斗：{mode}关卡页右下 {AP_READ_SECONDS:g} 秒都没看到「自动战斗」或"
                    "「快速战斗」，照平常位置按自动战斗试试。"
                )
                state = dict(state, auto=True, unread=True)
            if not state["auto"]:
                state = self._select_unfinished_stage(mode, state)
            if cap < LAST_STAGE and state["stage"] is not None and (
                state["stage"] > cap or (state["stage"] == cap and not state["auto"])
            ):
                self.log_info(f"活动每日战斗：{mode}已推到设置的第{cap}关，不再往后打。")
                return "capped"
            if not state["auto"] and state["stage"] != LAST_STAGE:
                # A cleared stage before the last whose next one could not be
                # selected is not "all cleared": no quick battle may spend the
                # AP before the set stage is reached (Leo 2026-10-14 「千萬不要
                # 他還沒有打到第15關就在第10關把體力拿去快速戰鬥了」).
                self._stuck_stage = state["stage"]
                return "stuck"
            if not state["auto"]:
                self.log_info(f"活动每日战斗：{mode}已全部通关。")
                return "cleared"
            if state["free_ap"] is None:
                # Double check (Leo 2026-10-10 「應該雙重保險 還是可以點開自動戰鬥看看的」):
                # the dialog's 仅使用免费活动AP switch and its MAX count decide.
                self.log_info(
                    f"活动每日战斗：{mode}关卡页上方的活动AP {AP_READ_SECONDS:g} 秒都没读到，"
                    "改看自动战斗窗口的场数。"
                )
                wanted = self._battle_budget()
            else:
                wanted = min(self._usable_ap(state), self._battle_budget())
            if cap < LAST_STAGE and state["stage"] is None:
                # 挑战战斗最高关卡 is set: an unknown stage could chain past it
                # (Leo 2026-11-09 「設定頁也有相關設定 不要出錯」).  Read once more.
                again = self._stable_stage_state(mode)
                if again["stage"] is None:
                    return self._failed(
                        f"设置只打到第{cap}关，但读不到{mode}现在是第几关，"
                        "为了不超过设置没开打"
                    )
                state = dict(state, stage=again["stage"])
                if state["stage"] > cap or (state["stage"] == cap and not again["auto"]):
                    self.log_info(f"活动每日战斗：{mode}已推到设置的第{cap}关，不再往后打。")
                    return "capped"
            if cap < LAST_STAGE and state["stage"] is not None:
                # The chain moves on a stage per win: stop it at the cap.
                wanted = min(wanted, cap - state["stage"] + 1)
            if wanted <= 0:
                return "no_ap"
            self._defeated = False
            if self._preset_due(state) and not self._put_preset_in(mode):
                return "failed"
            fought = self._auto_battle(mode, wanted, state)
            if fought is None and state.get("unread"):
                # Not the 自动战斗 page after all (a cleared stage shows only
                # 快速战斗): read the page once more and go on from what shows.
                again = self._stable_stage_state(mode)
                if again["auto"] or again["quick"]:
                    self._why = ""
                    continue
                return self._failed(
                    f"{mode}关卡页右下没看到「自动战斗」或「快速战斗」，"
                    "照平常位置按了自动战斗也没出选场数的窗口"
                )
            if fought is None:
                return "failed"
            if fought == 0:
                return "no_ap"
            if not self._wait_for_stage_page(mode, timeout=AFTER_BATTLE_PAGE_SECONDS):
                self._battles_done += fought
                return self._failed(f"打完后 {AFTER_BATTLE_PAGE_SECONDS:g} 秒没回到{mode}的关卡页")
            after = self._stable_stage_state(mode)
            lost = getattr(self, "_defeated", False) or (
                after["auto"] and after["stage"] is not None and after["stage"] == state["stage"]
            )
            # Counted from the dialog (fought >= its 战斗 N), never from the top
            # bar alone: Windows read Leo's 5/5 as "8,400 25/5" (the AP icon as
            # a 2, 4K PC 2026-10-10), and 25 - 0 counted 25 battles.
            fought = self._battles_really_fought(fought, state, after, lost)
            self._battles_done += fought
            if lost:
                self._lost_stage = after["stage"] if after["stage"] is not None else state["stage"]
                self.log_warning(
                    f"活动每日战斗：{mode}第{self._lost_stage or '?'}关打输了，"
                    "今天的活动战斗不再继续，回主页。",
                    notify=True,
                )
                return "defeated"
            if self._battle_budget() <= 0:
                return "progressed"
        return "progressed"

    def _battles_really_fought(self, counted: int, before: dict, after: dict, lost: bool = False) -> int:
        """Fewer battles than counted when the chain stopped early.

        The watch counts at least the planned battles (see
        _watch_auto_battle), so a chain the game ended after 1 battle was
        booked as 5 and the run stopped with 4 AP left (player 2026-12-07
        「每次只打一次」).  Each battle costs 1 活动AP (Leo's 4K 2026-12-06:
        5/5 → 0/5 after 5).  The AP spent counts instead only when it agrees
        with what was seen: at least every battle read on screen and below
        the count.  A misread top bar (25/5, 20/5) never gives more battles
        to fight than the old count, because MAX decides the next round.
        """
        if lost:
            return self._battles_won_before_loss(counted, before, after)
        if before.get("free_ap") is None or after.get("free_ap") is None:
            return counted
        spent = self._usable_ap(before) - self._usable_ap(after)
        seen = int(getattr(self, "_chain_seen", 0) or 0)
        if spent >= counted or spent < max(seen, 1):
            return counted
        self.log_info(
            f"活动每日战斗：连战只打了 {spent} 场就停了（活动AP {self._usable_ap(before)}"
            f"→{self._usable_ap(after)}），按 {spent} 场记，还有AP就接着打。"
        )
        return spent

    def _battles_won_before_loss(self, counted: int, before: dict, after: dict) -> int:
        """A chain that ended on DEFEAT: only the battles won count.

        YES-BD2 #118 (2K live 2026-12-10, Honest Clause 挑战13): the chain of
        3 lost its first battle, the 活动AP stayed 5/5 and the stage stayed
        13, yet the run said 「本次战斗 3 场」 and the card showed done: the
        player saw 「显示打了活动但是实际上并没有打」.  A lost battle costs no
        AP and clears no stage, so the AP spent (or, unread, the stages
        cleared) is what was won; with neither read, nothing is claimed.
        """
        if before.get("free_ap") is not None and after.get("free_ap") is not None:
            won = self._usable_ap(before) - self._usable_ap(after)
        elif before.get("stage") is not None and after.get("stage") is not None:
            won = after["stage"] - before["stage"]
        else:
            won = 0
        won = max(0, min(counted, won))
        if won != counted:
            self.log_info(
                f"活动每日战斗：连战打输了，打赢 {won} 场（活动AP {before.get('free_ap')}→{after.get('free_ap')}，"
                f"关卡 {before.get('stage')}→{after.get('stage')}），按 {won} 场记。"
            )
        return won

    def _auto_battle(self, mode: str, wanted: int, state: dict) -> int | None:
        """Open the auto dialog, start ``wanted`` battles, return how many ran."""
        self._sleep_after_recognition()
        opened = False
        for _attempt in range(2):
            self._click_reference(*AUTO_TOGGLE_POINT, after_sleep=1.2)  # 不用确认：循环两次，窗口没出来再按
            if self._dismiss_ap_shortage():
                return 0
            if self._wait_for_dialog():
                opened = True
                break
            if self._dismiss_ap_shortage():
                return 0
            # A swallowed click leaves the stage page untouched; try once more.
            if not self.look_again(lambda: self._stage_state(mode)["auto"]):
                break
        if not opened:
            self._failed("按了自动战斗，选场数的窗口没出来")
            return None
        cost = self._set_dialog_count(wanted, state)
        if cost is None:
            self._click_reference(*DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：失败了，回主页会再确认
            return None
        if cost == 0:
            self.log_info(
                f"活动每日战斗：{mode}自动战斗窗口按 MAX 后是 0 场，"
                f"{self._no_ap_text()}，关掉窗口。"
            )
            self._click_reference(
                *DIALOG_CANCEL_POINT, after_sleep=1.0  # 不用确认：回主页会再确认
            )
            return 0
        self.info_set("当前阶段", f"{mode}：自动战斗 {cost} 场")
        self.log_info(f"活动每日战斗：{mode}第{state['stage']}关起自动战斗 {cost} 场。")
        # Battles take their own time (单场战斗超时秒数): no page guard meanwhile.
        self._pause_guard()
        try:
            started = self._start_auto_battle()
            if started == "no_ap":
                return 0
            if started != "started":
                self._failed("按了「战斗」后没开始打")
                return None
            return self._watch_auto_battle(cost, mode)
        finally:
            self._resume_guard()

    def _start_auto_battle(self) -> str:
        """Press 战斗 N and prove a battle began: started / no_ap / failed."""
        for attempt in range(1, START_CLICK_ATTEMPTS + 1):
            boxes = self._roi_boxes(self.capture_frame(), DIALOG_START_ROI, "自动战斗开始")
            start = self._box_with(boxes, ("战斗",))
            if start is None:
                break
            self._click_box(start, after_sleep=1.5)  # 不用确认：循环里没开打、窗口还在就再点
            end_at = monotonic() + START_CONFIRM_SECONDS
            looked = False  # 至少看一次：时间已到也先看一眼再说没看到
            while not looked or monotonic() <= end_at:
                looked = True
                if self._dismiss_ap_shortage():
                    return "no_ap"
                if self._in_battle(self.capture_frame()):
                    return "started"
                self.sleep(1.0)
            if not self._dialog_open():
                # The dialog closed but no battle text yet: a long transition.
                return "started" if self._wait_in_battle(START_CONFIRM_SECONDS) else "failed"
            self.log_info(f"活动每日战斗：第{attempt}次点击战斗后未开始，重试。")
        if self._dialog_open():
            self._click_reference(*DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：失败了，回主页会再确认
        self.log_info("活动每日战斗：自动战斗未能开始。")
        return "failed"

    def _dialog_open(self) -> bool:
        boxes = self._roi_boxes(self.capture_frame(), DIALOG_ROI, "自动战斗窗口")
        if keyword_match_count(self._boxes_text(boxes), DIALOG_KEYWORDS) >= 2:
            self._recognised()
            return True
        return False

    def _in_battle(self, frame) -> bool:
        progress = self._boxes_text(self._roi_boxes(frame, PROGRESS_ROI, "自动战斗进度"))
        buttons = self._boxes_text(self._roi_boxes(frame, RESULT_BUTTONS_ROI, "战斗结果"))
        return (
            keyword_match_count(progress, (IN_BATTLE_TEXT,)) >= 1
            or keyword_match_count(buttons, (STOP_AUTO_TEXT,)) >= 1
        )

    def _auto_battle_shown(self, frame) -> bool:
        """The game's own auto-battle line anywhere on screen (「自动战斗中」,
        「结束自动战斗」): still fighting, even when the chain's own text is
        not where the watch reads it (player 2026-10-23, v0.2.9: 「8 秒不在
        战斗中」 while recovery's whole-screen read found the battle).
        Nothing is pressed."""
        return field_battle.auto_on(self._roi_boxes(frame, None, "活动战斗画面"))

    def _between_battles(self, frame, boxes, battle_seen: bool, still, since_battle: float) -> bool:
        """The game is moving on by itself to the chain's next battle or its
        result screen (see VICTORY_TEXT's note): VICTORY read, or a battle
        seen and the screen loading or moving.  Never past MOVING_MAX_SECONDS
        (LOADING_MAX_SECONDS on a black loading screen) after the last battle
        frame.  Nothing is pressed."""
        if since_battle > (LOADING_MAX_SECONDS if is_loading_dark(frame) else MOVING_MAX_SECONDS):
            return False
        if title_word_read(boxes, (VICTORY_TEXT,)):
            return True
        if not battle_seen:
            return False
        return is_loading_dark(frame) or still.still_for(frame, monotonic()) < UNKNOWN_END_SECONDS

    def _wait_in_battle(self, timeout: float) -> bool:
        end_at = monotonic() + timeout
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            if self._in_battle(self.capture_frame()):
                return True
            self.sleep(1.0)
        return False

    def _wait_for_dialog(self, timeout: float = 6.0) -> bool:
        end_at = monotonic() + timeout
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            if self._dialog_open():
                return True
            self.sleep(0.5)
        self.log_info("活动每日战斗：未出现自动战斗次数窗口。")
        return False

    def _button_cost(self, roi, name: str) -> tuple[int | None, str]:
        """The start button's count and the text read; 3x when the digit was lost."""
        frame = self.capture_frame()
        text = self._boxes_text(self._roi_boxes(frame, roi, name))
        cost = parse_battle_cost(text)
        if cost is None:
            text = self._boxes_text(self._roi_boxes(frame, roi, name, enlarge=3.0)) or text
            cost = parse_battle_cost(text)
        return cost, text

    def _dialog_cost(self) -> int | None:
        cost, text = self._button_cost(DIALOG_START_ROI, "自动战斗开始")
        self.info_set("自动战斗场数", cost if cost is not None else f"- (OCR {text or '-'})")
        if cost is not None:
            self._recognised()
        return cost

    def _count_by_presses(self, cost, wanted: int, free, min_point, plus_point, read):
        """A count not read or not as expected never stops the battles.

        Only called with the 仅使用免费活动AP switch seen on (Leo 2026-11-07
        「都按得下 MAX 也按得下僅免費了，一樣要按」).  Set by MIN and +, at most
        the top bar's free AP, so a switch read wrongly still spends no more
        than that.  The read is only logged.
        """
        target = wanted if free is None else min(wanted, free)
        if target <= 0 or (cost is not None and cost <= target):
            return cost
        read_after = self._count_from_min(min_point, plus_point, target, read)
        if read_after != target:
            self.log_info(f"活动每日战斗：场数读到 {read_after}，免费AP开关开着，按 {target} 场打。")
        return target

    def _settled_cost(self, read, timeout: float = 3.0) -> int | None:
        """The start button's count once two reads agree.

        It updates a moment after MAX/MIN/+1; one read could be blank (the
        task failed) or the count before the last click.
        """
        previous = None
        end_at = monotonic() + timeout
        while True:
            cost = read()
            if (cost is not None and cost == previous) or monotonic() >= end_at:
                return cost
            previous = cost
            self.sleep(0.35)

    def _set_dialog_count(self, wanted: int, state: dict) -> int | None:
        """Select ``wanted`` battles and prove the cost respects the AP policy.

        With the top bar's AP not read, the switch read on and MAX within
        ``wanted`` are the checks left (the game caps MAX at the free AP).
        0: MAX stayed 0, nothing left to fight today.
        """
        free_only = bool(self.config.get("仅使用免费活动AP", True))
        free = state["free_ap"]
        if free_only and not self._ensure_free_ap_switch_on():
            self._failed("没能确认「仅使用免费活动AP」开着，所以没开打")
            return None
        cost = self._max_count(DIALOG_MAX_POINT, self._dialog_cost)
        if cost == 0:
            return 0
        if cost is not None and cost > wanted:
            cost = self._count_from_min(DIALOG_MIN_POINT, DIALOG_PLUS_POINT, wanted, self._dialog_cost)
        cost = self._fill_short_count(
            cost, wanted, free is not None,
            DIALOG_MAX_POINT, DIALOG_MIN_POINT, DIALOG_PLUS_POINT, self._dialog_cost,
        )
        if free_only:
            cost = self._count_by_presses(
                cost, wanted, free, DIALOG_MIN_POINT, DIALOG_PLUS_POINT, self._dialog_cost
            )
        # Second guard independent of the switch colour: never exceed the free
        # AP read from the top bar when only free AP may be used.
        over_free = free_only and free is not None and cost is not None and cost > free
        if cost is None or cost <= 0 or cost > wanted or over_free:
            shown = free if free is not None else "没读到"
            self.log_info(f"活动每日战斗：场数校验失败（{cost}/{wanted}，免费AP {shown}）。")
            self._save_flow_diagnostic(f"{self.claim_log_name}_dialog_count_failed")
            self._failed(f"场数对不上（读到 {cost}，要打 {wanted}，免费AP {shown}），所以没开打")
            return None
        if free is None:
            self.log_info(f"活动每日战斗：免费AP开关开着，窗口场数 {cost}，按这个打。")
        return cost

    def _fill_short_count(
        self, cost, wanted: int, ap_read: bool, max_point, min_point, plus_point, read
    ) -> int | None:
        """MAX left fewer battles than today's AP allows: the press was not taken.

        Player 2026-12-07 (v0.5.29, 每次最多战斗场数 5): 「每次只打一次，另外四次要
        自己手动打」.  The window starts at 1 battle; a MAX press the game did
        not take (window still opening, slow PC) left it at 1, and 1 was
        accepted because it is within the budget.  Quick battle starts once,
        so the run ended after 1 battle with 4 AP left.  Pressing MAX again
        and +1 only change the window's count (no AP is spent); the game caps
        the count itself, so the count read afterwards is what is played.
        With the top bar's AP not read, MAX is the only limit known: it is
        pressed once more and its read believed.
        """
        if cost is None or cost <= 0 or cost >= wanted:
            return cost
        self.log_info(
            f"活动每日战斗：按 MAX 后窗口只有 {cost} 场，"
            f"{'比今天能打的 ' + str(wanted) + ' 场少' if ap_read else '可能 MAX 没按到'}，再按一次 MAX。"
        )
        self.sleep(0.5)
        again = self._max_count(max_point, read)
        if again is not None and again > wanted:
            again = self._count_from_min(min_point, plus_point, wanted, read)
        if again is not None and again > cost:
            cost = again
        if not ap_read or cost is None or cost >= wanted:
            return cost
        after = self._count_from_min(min_point, plus_point, wanted, read)
        if after is not None and after > cost:
            cost = after
        if cost < wanted:
            self.log_info(
                f"活动每日战斗：窗口场数设到 {wanted} 后读到 {cost}，照游戏给的 {cost} 场打。"
            )
        return cost

    def _count_from_min(self, min_point, plus_point, wanted: int, read) -> int | None:
        """MIN, then +1 up to ``wanted``; the count read.

        These presses only change the window's count (no AP is spent).  A
        count above ``wanted`` after them means a press was not taken: set
        it once more (Leo 2026-11-05 「所有地方都要有補救方案」).  The caller
        still refuses any count above ``wanted``.
        """
        cost = None
        for attempt in range(2):
            self._click_reference(*min_point, after_sleep=0.6)  # 不用确认：下面读场数，比要的多再设一次
            for _ in range(wanted - 1):
                self._click_reference(*plus_point, after_sleep=0.3)  # 不用确认：下面读场数
            cost = self._settled_cost(read)
            if cost is None or cost <= wanted or attempt:
                return cost
            self.log_info(f"活动每日战斗：场数设成 {wanted} 后读到 {cost}，比要的多，再设一次。")
        return cost

    def _max_count(self, max_point, read) -> int | None:
        """Press MAX and read the count; a 0 gets one more look.

        MAX 0 means no free AP left today (Windows can read the top bar's 0/5
        as 20/5, so the dialog opens anyway).  A slow window may not have
        counted yet, so 0 is only believed on the second look.
        """
        self._click_reference(*max_point, after_sleep=0.8)  # 不用确认：下一行读场数，0 场再按一次
        cost = self._settled_cost(read)
        if cost == 0:
            self.sleep(1.0)
            self._click_reference(*max_point, after_sleep=0.8)  # 不用确认：下一行读场数
            cost = self._settled_cost(read)
        return cost

    def _free_ap_switch_ratio(self, roi=FREE_AP_SWITCH_ROI) -> float:
        """The 仅使用免费活动AP switch turns yellow when on (same widget as PVP)."""
        frame = self.capture_frame()
        height, width = frame.shape[:2]
        x, y, w, h = roi
        crop = frame[
            round(y / REFERENCE_HEIGHT * height) : round((y + h) / REFERENCE_HEIGHT * height),
            round(x / REFERENCE_WIDTH * width) : round((x + w) / REFERENCE_WIDTH * width),
        ]
        if crop.size == 0 or crop.ndim != 3 or crop.shape[2] < 3:
            return 0.0
        ratio = switch_yellow_ratio(crop)
        self.info_set("免费AP开关", f"黄色占比 {ratio:.3f}")
        if ratio > FREE_AP_SWITCH_YELLOW_RATIO:
            self._recognised()
        return ratio

    def _ensure_free_ap_switch_on(
        self, point=FREE_AP_SWITCH_POINT, roi=FREE_AP_SWITCH_ROI
    ) -> bool:
        # One press at most: a second one would turn off a switch that was
        # on but not recognised as on (review #28).
        if ensure_free_switch_on(
            "活动每日战斗：仅用免费活动AP",
            lambda: self._free_ap_switch_ratio(roi),
            lambda: self._click_reference(*point, after_sleep=0.5),  # 不用确认：只按一次，再按会把认不出亮色的开关关掉（review #28）
            on_above=FREE_AP_SWITCH_YELLOW_RATIO,
            settle=FREE_AP_SWITCH_SETTLE_SECONDS,
            sleep=self.sleep,
            log=self.log_info,
        ):
            return True
        self.log_info("活动每日战斗：无法确认仅用免费活动AP已开启，取消。")
        return False

    def _watch_auto_battle(self, planned: int, mode: str | None = None) -> int | None:
        """Follow the chain until its result screen; return battles counted.

        The count never goes below ``planned``: counting too many only means
        fewer battles later, counting too few could exceed the per-run cap.
        """
        per_battle = float(self.config.get("单场战斗超时秒数", 240.0))
        end_at = monotonic() + per_battle * planned + 60.0
        seen = 0
        self._chain_seen = 0  # battles of the chain read on screen (n of 「第n次」)
        calm = 0
        defeat_calm = 0
        busy_at = monotonic()  # last frame in battle or on a known screen
        battle_at = busy_at  # last frame in battle
        still = StillTimer()
        tapped = False
        # A battle of the chain was on screen (its line, its stop button or
        # the game's auto line), whatever the client's wording of the count.
        fought = False
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            frame = self.capture_frame()
            progress_text = normalize_ocr_text(
                self._boxes_text(self._roi_boxes(frame, PROGRESS_ROI, "自动战斗进度"))
            )
            buttons = self._roi_boxes(frame, RESULT_BUTTONS_ROI, "战斗结果")
            progress = parse_progress(progress_text)
            if progress:
                seen = max(seen, progress[0])
                self._chain_seen = seen
                self.info_set("自动战斗进度", f"{progress[0]}/{progress[1]}")
            in_battle = (
                progress is not None
                or keyword_match_count(progress_text, (IN_BATTLE_TEXT,)) >= 1
                or keyword_match_count(self._boxes_text(buttons), (STOP_AUTO_TEXT,)) >= 1
            )
            back = self._box_with(buttons, (RESULT_BACK_TEXT,))
            if in_battle:
                fought = True
                calm = 0
                defeat_calm = 0
                busy_at = battle_at = monotonic()
                still.reset()
                tapped = False
            elif self._defeat_shown(frame):
                # Two calm frames, as for the win screen.
                calm = 0
                defeat_calm += 1
                busy_at = monotonic()
                if defeat_calm >= 2:
                    return self._after_defeat(seen, planned)
            elif back is not None:
                # Two calm frames: the result screen, not a transition flash.
                calm += 1
                if calm >= 2:
                    if not self._leave_result_screen():
                        self._failed("战斗结果页按「返回」一直离不开")
                        return None
                    return max(seen, planned)
            else:
                calm = 0
                defeat_calm = 0
                if self._dismiss_ap_shortage():
                    return max(seen, 1)
                screen = self._roi_boxes(frame, None, "活动战斗画面")
                if field_battle.auto_on(screen):
                    fought = True
                    busy_at = battle_at = monotonic()
                    tapped = False
                elif self._between_battles(
                    frame, screen, seen > 0 or fought, still, monotonic() - battle_at
                ):
                    busy_at = monotonic()
                    self.info_set("当前阶段", "连战之间：等下一场开打")
                elif monotonic() - busy_at > UNKNOWN_END_SECONDS:
                    # Neither battle nor a result screen it knows.
                    if mode and self._wait_for_stage_page(mode, timeout=0.0, quiet=True):
                        return max(seen, planned)  # the chain came back by itself
                    if tapped:
                        self._save_flow_diagnostic(f"{self.claim_log_name}_unknown_end")
                        self._failed(
                            f"打完后停在认不出的画面，等了 {UNKNOWN_END_SECONDS:g} 秒、"
                            "点空白处也没离开"
                        )
                        return None
                    self.log_info(
                        f"活动每日战斗：{UNKNOWN_END_SECONDS:g} 秒不在战斗中也没认出结果画面，点空白处。"
                    )
                    self._click_reference(  # 不用确认：接着照常看画面
                        *DEFEAT_BLANK_POINT, after_sleep=1.0
                    )
                    tapped = True
                    busy_at = monotonic()
            self.sleep(1.5)
        self.log_info("活动每日战斗：自动战斗超时。")
        self._failed("自动战斗超过时间还没打完")
        return None

    def _leave_result_screen(self) -> bool:
        """Press 返回 until the result buttons are gone (click-verify-retry)."""
        for attempt in range(1, RESULT_BACK_ATTEMPTS + 1):
            buttons = self._roi_boxes(self.capture_frame(), RESULT_BUTTONS_ROI, "战斗结果")
            back = self._box_with(buttons, (RESULT_BACK_TEXT,))
            if back is None:
                return True
            if attempt > 1:
                self.log_info(f"活动每日战斗：第{attempt}次点击返回。")
            self._click_box(back, after_sleep=2.5)  # 不用确认：循环里返回还在就再点
        buttons = self._roi_boxes(self.capture_frame(), RESULT_BUTTONS_ROI, "战斗结果")
        if self._box_with(buttons, (RESULT_BACK_TEXT,)) is None:
            return True
        self.log_info("活动每日战斗：结果页多次点击返回仍未离开。")
        return False

    # -- defeat ---------------------------------------------------------------

    def _defeat_boxes(self, frame=None) -> list:
        return self._roi_boxes(
            self.capture_frame() if frame is None else frame, DEFEAT_ROI, "战斗失败"
        )

    def _defeat_shown(self, frame=None) -> bool:
        frame = self.capture_frame() if frame is None else frame
        boxes = self._defeat_boxes(frame)
        text = self._boxes_text(boxes)
        titled = title_word_read(boxes, DEFEAT_TITLE) and not title_word_read(boxes, (VICTORY_TEXT,))
        if titled or keyword_match_count(text, DEFEAT_WORDS) >= 1:
            return True
        # 重新挑战 alone: the defeat screen's sits at the bottom centre; the
        # win screen has one too, at the bottom right beside 返回 (player
        # summary v0.5.7 2026-12-05), which is no defeat.
        width = max(1, int(frame.shape[1])) if hasattr(frame, "shape") else REFERENCE_WIDTH
        right_edge = RESULT_BUTTONS_ROI[0] / REFERENCE_WIDTH * width
        for found in boxes:
            if keyword_match_count(str(getattr(found, "name", "")), (DEFEAT_RETRY_TEXT,)) < 1:
                continue
            x = getattr(found, "x", None)
            box_width = getattr(found, "width", 0) or 0
            if x is None or float(x) + float(box_width) / 2 < right_edge:
                return True
        return False

    @staticmethod
    def _defeat_leave_box(boxes: list):
        """A leave button on the defeat screen; never a retry (another battle)."""
        for found in boxes:
            name = normalize_ocr_text(getattr(found, "name", "")).upper()
            if any(word in name for word in DEFEAT_NEVER_PRESS):
                continue
            if len(name) <= 6 and any(word in name for word in DEFEAT_LEAVE_TEXTS):
                return found
        return None

    def _after_defeat(self, seen: int, planned: int) -> int | None:
        """The chain lost a battle: leave its defeat screen, return battles counted."""
        self._defeated = True
        self.info_set("当前阶段", "战斗失败，离开失败画面")
        self.log_info("活动每日战斗：认出战斗失败画面，离开它。")
        self._save_flow_diagnostic(f"{self.claim_log_name}_defeat")
        if not self._leave_defeat_screen():
            self._failed("战斗打输了，失败画面点「返回」、空白处和 Esc 都离不开")
            return None
        # The chain stops at the lost battle: count it, never more than planned.
        return min(seen, planned) if seen else planned

    def _leave_defeat_screen(self) -> bool:
        """Leave a defeat (or unknown end) screen: a read leave button, else a
        blank-area tap, else Esc (Leo 2026-10-12 「不會點掉就點空白處」「關不掉 就
        按ESC做備案」).  True once neither it nor the win screen's 返回 shows."""

        def gone() -> bool:
            frame = self.capture_frame()
            if self._defeat_shown(frame):
                return False
            buttons = self._roi_boxes(frame, RESULT_BUTTONS_ROI, "战斗结果")
            return self._box_with(buttons, (RESULT_BACK_TEXT,)) is None

        for attempt in range(1, DEFEAT_LEAVE_ATTEMPTS + 1):
            leave = self._defeat_leave_box(self._defeat_boxes())
            if leave is None:
                buttons = self._roi_boxes(self.capture_frame(), RESULT_BUTTONS_ROI, "战斗结果")
                leave = self._box_with(buttons, (RESULT_BACK_TEXT,))
            if leave is not None:
                self.log_info(f"活动每日战斗：失败画面按「{leave.name}」。")
                self._click_box(leave, after_sleep=2.0)  # 不用确认：循环里没离开就点空白、按 Esc
            elif attempt == 1:
                self.log_info("活动每日战斗：失败画面没读到离开的按钮，点空白处。")
                self._click_reference(  # 不用确认：下面 wait_for 看画面有没有离开
                    *DEFEAT_BLANK_POINT, after_sleep=2.0
                )
            else:
                self.log_info("活动每日战斗：失败画面点空白处没离开，按 Esc。")
                tap = getattr(self, "tap_escape", None)
                if not callable(tap) or not tap(after_sleep=2.0):
                    self.sleep(2.0)
            if wait_for(gone, SLOW_PC_GRACE_SECONDS, sleep=self.sleep, poll=1.0):
                self._progressed()
                return True
        self.log_info("活动每日战斗：失败画面多次尝试仍未离开。")
        return False

    def _dismiss_ap_shortage(self, boxes=None) -> bool:
        """Cancel the 活动AP不足 popup; its other button (补充) spends paid resources.

        ``boxes``: a read of DIALOG_ROI just made (one OCR for two checks)."""
        if boxes is None:
            boxes = self._roi_boxes(self.capture_frame(), DIALOG_ROI, "AP不足")
        if keyword_match_count(self._boxes_text(boxes), (AP_SHORT_TEXT,)) < 1:
            return False
        self.log_info("活动每日战斗：活动AP不足，取消（不补充）。")
        # Only a read 取消 box is clicked: a fixed point would sit next to
        # 补充, which spends paid resources.
        for _read in range(AP_SHORT_CANCEL_READS):
            cancel = self._box_with(boxes, (CANCEL_TEXT,))
            if cancel is not None:
                self._click_box(cancel, after_sleep=1.0)  # 不用确认：调用处循环，弹窗还在下一轮再按读到的取消；旁边是补充，不点固定位置
                return True
            self.sleep(0.5)
            boxes = self._roi_boxes(self.capture_frame(), DIALOG_ROI, "AP不足")
        self.log_warning("活动每日战斗：AP不足弹窗读不到「取消」，不点击，留给回到主页处理。")
        return True

    # -- quick battle -------------------------------------------------------

    def _run_quick_battle(self, mode: str = CHALLENGE_MODE, stage: int = LAST_STAGE) -> str:
        """Quick-battle a cleared stage with the AP left (done / no_ap /
        skipped / no_event / failed).

        Challenge 15 once both modes are cleared; the set 挑战战斗最高关卡;
        normal 15 with 只刷普通难度; the stage before a lost one.
        Calibrated live at 1080p, 2026-09-28 (challenge 15): 快速战斗 opens a
        dialog with the 仅使用免费活动AP switch, MIN/-10/+10/MAX and 战斗 N;
        the battles finish at once behind a REWARD overlay.  The same free-AP
        guards as auto battle apply: the switch must read on and N may not
        exceed the free AP read from the top bar.  Other stages and 普通战斗
        are assumed to use the same dialog (not seen live yet).
        """
        self._quick_short = False
        # Both modes were just read cleared on their stage page: quick battle
        # starts from there when it is that mode's page (no trip out and in).
        self.info_set("当前阶段", f"{mode}{stage}：准备快速战斗")
        if self._where_in_event() == mode:
            opened = "ok"
        else:
            opened = self._open_mode(mode)
        if opened != "ok":
            return opened
        state = self._stable_stage_state(mode)
        if state["free_ap"] is not None and min(self._usable_ap(state), self._battle_budget()) <= 0:
            return "no_ap"
        picked = self._pick_quick_stage(mode, state, stage)
        if picked is None:
            return "skipped"
        state, stage = picked
        if state["free_ap"] is None:
            # A player's v0.1.32 run (1921x1080 window, 150%, 2026-10-14)
            # stopped 「挑战战斗关卡页上方的活动AP没读到」 with both modes
            # cleared.  As for auto battle (Leo 2026-10-10 「應該雙重保險」),
            # the dialog decides: its 仅使用免费活动AP switch on and MAX.
            self.log_info(
                f"活动每日战斗：{mode}关卡页上方的活动AP没读到，改看快速战斗窗口的场数。"
            )
            wanted = self._battle_budget()
        else:
            wanted = min(self._usable_ap(state), self._battle_budget())
        if wanted <= 0:
            return "no_ap"
        if not self._open_quick_dialog():
            return self._failed("按了「快速战斗」，窗口没打开")
        cost = self._set_quick_count(wanted, state)
        if cost is None:
            self._click_reference(*QUICK_DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：失败了，回主页会再确认
            return "failed"
        if cost == 0:
            self.log_info(
                f"活动每日战斗：快速战斗窗口按 MAX 后是 0 场，{self._no_ap_text()}，关掉窗口。"
            )
            self._click_reference(
                *QUICK_DIALOG_CANCEL_POINT, after_sleep=1.0  # 不用确认：回主页会再确认
            )
            return "no_ap"
        self.info_set("当前阶段", f"{mode}{stage}：快速战斗 {cost} 场")
        self.log_info(f"活动每日战斗：{mode}第{stage}关快速战斗 {cost} 场。")
        start = self.look_again(
            lambda: self._box_with(
                self._roi_boxes(self.capture_frame(), QUICK_DIALOG_START_ROI, "快速战斗开始"),
                ("战斗",),
            ),
            "活动每日战斗：快速战斗窗口找「战斗」",
        )
        if start is None:
            self._click_reference(*QUICK_DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：失败了，回主页会再确认
            return self._failed("快速战斗窗口里没找到「战斗」")
        self._pause_guard()
        try:
            self._click_box(start, after_sleep=1.0)  # 不用确认：开始快速战斗会花活动 AP，不重按
            result = self._wait_quick_result()
        finally:
            self._resume_guard()
        if result == "no_ap":
            return "no_ap"
        if result != "done":
            return self._failed("快速战斗后没看到奖励画面")
        self._battles_done += cost
        self._quick_short = cost < wanted
        return "done"

    def _quick_ready(self, state: dict, stage: int) -> bool:
        return state["stage"] == stage and state["quick"] and not state["auto"]

    def _pick_quick_stage(self, mode: str, state: dict, stage: int):
        """Select ``stage`` for quick battle: (state, stage), or None.

        A player's run had both modes cleared and pressed no 快速战斗
        (2026-10-14, version unknown).  Up to v0.1.32 quick battle ran only
        when the page opened on stage 15; the game keeps the last stage
        picked, so any other stage skipped it (inferred).  Only the target
        stage is ever quick-battled (Leo 2026-10-14 「不能去改打第10第5」);
        the backup is looking again after scrolling the list.
        """
        if self._quick_ready(state, stage):
            return state, stage
        if self._select_stage_scrolling(mode, state["stage"], stage):
            state = self._stable_stage_state(mode)
            if self._quick_ready(state, stage):
                return state, stage
        self.log_info(f"活动每日战斗：{mode}选中第{state['stage']}关，没能改选第{stage}关。")
        return None

    def _list_numbers(self) -> str:
        rows = getattr(self, "_list_rows", None) or {}
        return "、".join(str(number) for number in sorted(rows)) or "-"

    def _select_stage_scrolling(self, mode: str, current, target: int) -> bool:
        """``_select_stage``; when the list does not show ``target``, scroll it
        toward that end (harmless mouse wheel; a drag when the wheel did not
        move it) and look again.

        Player v0.5.39 2026-12-11 (1920x1080 window, 125%, 挑战战斗最高关卡 5):
        挑战战斗6 was selected and the game had scrolled the list to show
        6-15, so 5 was above it.  The list read 「12 13 15」, which placed 5
        above the list, yet the run looked for it 5 s more (grace, counted
        without the OCR time) and then for popups, never pressing anything;
        the page guard ended it 「10 秒没走到下一步」 before the first scroll,
        went home and the second try stopped the same way (Leo 「设置在第五
        关，不会往上拖无限循环了」).  Now the read list says where the stage
        is, the list is scrolled at once, and reading it counts as progress.
        """
        if self._select_stage(mode, current, target):
            return True
        side = getattr(self, "_stage_off_list", None)
        if side == "pressed":
            return False  # shown and pressed, the panel did not change (locked)
        if side is None:
            side = "below" if current is None or target > current else "above"
        for _ in range(STAGE_LIST_SCROLLS):
            self.info_set("当前阶段", f"{mode}：滚动左边列表找第{target}关")
            before = dict(getattr(self, "_list_rows", None) or {})
            if not self._scroll_stage_list(side, before, target):
                return False
            if self._select_stage(mode, current, target, grace=2.0):
                return True
            side = getattr(self, "_stage_off_list", None) or side
            if side == "pressed":
                return False
        self.log_info(
            f"活动每日战斗：{mode}滚动左边列表 {STAGE_LIST_SCROLLS} 次后，"
            f"列表读到第{self._list_numbers()}关，还是没选到第{target}关。"
        )
        return False

    @staticmethod
    def _list_moved(before: dict, after: dict) -> bool:
        """Whether the list moved between two reads: a number read in both
        moved by more than a misread's slack, or none read in both.  Not
        known (a read empty) counts as moved: the next look decides."""
        if not before or not after:
            return True
        common = set(before) & set(after)
        if not common:
            return True
        return any(
            abs(after[number][1] - before[number][1]) > STAGE_LIST_ROW_TOLERANCE
            for number in common
        )

    def _scroll_stage_list(self, side: str, before: dict, target: int | None = None) -> bool:
        """Wheel the list toward ``side`` by as many rows as ``target`` needs
        (one notch a row, on a row); when the numbers read the same after it
        (the wheel did nothing), drag it instead.  False when neither could
        be made."""
        down = side == "below"
        notches = (
            self._rows_to_show(target, side, before) if target is not None else STAGE_LIST_MAX_NOTCHES
        )
        try:
            self.scroll_client(
                STAGE_LIST_SCROLL_POINT,
                -1 if down else 1,  # notches: the input multiplies by 120
                count=notches,
                interval=STAGE_LIST_SCROLL_INTERVAL,
                after_sleep=0.8,
            )
        except Exception as exc:  # no wheel on this input: the drag is tried
            reraise_if_stopping()
            if isinstance(exc, _StuckOnEventPage):
                raise
            self.log_info(f"活动每日战斗：滚轮滚动关卡列表失败（{exc}），改用拖动。")
        else:
            self._progressed()
            if not before or self._list_moved(before, self._stage_list_rows()):
                return True  # nothing read before: the next look decides
            self.log_info("活动每日战斗：滚轮后关卡列表没动，改用拖动。")
        start, end = (
            (STAGE_LIST_DRAG_BOTTOM, STAGE_LIST_DRAG_TOP)
            if down
            else (STAGE_LIST_DRAG_TOP, STAGE_LIST_DRAG_BOTTOM)
        )
        try:
            frame = self.capture_frame()
            height, width = frame.shape[:2]

            def client(point):
                return (
                    round(point[0] / REFERENCE_WIDTH * width),
                    round(point[1] / REFERENCE_HEIGHT * height),
                )

            dragged = self.drag_client(  # 不用确认：下一次读列表就是确认
                client(start), client(end), duration=STAGE_LIST_DRAG_SECONDS, after_sleep=0.8
            )
            why = "" if dragged else (getattr(self, "drag_refused_why", "") or "拖动没能执行")
        except Exception as exc:  # no drag on this input either
            reraise_if_stopping()
            if isinstance(exc, _StuckOnEventPage):
                raise
            why = str(exc)
        if why:
            self.log_info(f"活动每日战斗：拖动关卡列表失败（{why}）。")
            return False
        self._progressed()
        return True

    def _quick_dialog_open(self, boxes=None) -> bool:
        if boxes is None:
            boxes = self._roi_boxes(self.capture_frame(), QUICK_DIALOG_ROI, "快速战斗窗口")
        if keyword_match_count(self._boxes_text(boxes), QUICK_DIALOG_KEYWORDS) >= 2:
            self._recognised()
            return True
        return False

    def _open_quick_dialog(self) -> bool:
        for attempt in range(1, START_CLICK_ATTEMPTS + 1):
            boxes = self._roi_boxes(self.capture_frame(), BOTTOM_BUTTONS_ROI, "关卡按钮")
            button = self._box_with(boxes, (QUICK_BATTLE_TEXT,))
            if button is None:
                return False
            self._sleep_after_recognition()
            self._click_box(button, after_sleep=1.0)  # 不用确认：循环里窗口没开就再点
            end_at = monotonic() + 4.0
            looked = False  # 至少看一次：时间已到也先看一眼再说没看到
            while not looked or monotonic() <= end_at:
                looked = True
                # One OCR per look: the quick dialog lies inside DIALOG_ROI,
                # where the 活动AP不足 popup is read.  Two reads of that big,
                # text-full area took about 9 s on a player's PC (2026-11-17).
                boxes = self._roi_boxes(self.capture_frame(), DIALOG_ROI, "快速战斗窗口")
                if self._dismiss_ap_shortage(boxes):
                    return False
                if self._quick_dialog_open(boxes):
                    return True
                self.sleep(0.4)
            self.log_info(f"活动每日战斗：第{attempt}次点击快速战斗未打开窗口。")
        return False

    def _quick_cost(self) -> int | None:
        cost, text = self._button_cost(QUICK_DIALOG_START_ROI, "快速战斗开始")
        self.info_set("快速战斗场数", cost if cost is not None else f"- (OCR {text or '-'})")
        if cost is not None:
            self._recognised()
        return cost

    def _set_quick_count(self, wanted: int, state: dict) -> int | None:
        free_only = bool(self.config.get("仅使用免费活动AP", True))
        free = state["free_ap"]
        if free is None and not free_only:
            # Without the top bar's AP only the free-AP switch bounds MAX.
            self._failed("关卡页上方的活动AP没读到，又没开「仅使用免费活动AP」，所以没开打")
            return None
        if (free_only or free is None) and not self._ensure_free_ap_switch_on(
            QUICK_FREE_AP_SWITCH_POINT, QUICK_FREE_AP_SWITCH_ROI
        ):
            self._failed("没能确认「仅使用免费活动AP」开着，所以没开打")
            return None
        cost = self._max_count(QUICK_DIALOG_MAX_POINT, self._quick_cost)
        if cost == 0:
            return 0
        if cost is not None and cost > wanted:
            cost = self._count_from_min(
                QUICK_DIALOG_MIN_POINT, QUICK_DIALOG_PLUS_POINT, wanted, self._quick_cost
            )
        cost = self._fill_short_count(
            cost, wanted, free is not None,
            QUICK_DIALOG_MAX_POINT, QUICK_DIALOG_MIN_POINT, QUICK_DIALOG_PLUS_POINT, self._quick_cost,
        )
        if free_only:
            cost = self._count_by_presses(
                cost, wanted, free, QUICK_DIALOG_MIN_POINT, QUICK_DIALOG_PLUS_POINT, self._quick_cost
            )
        over_free = free_only and free is not None and cost is not None and cost > free
        if cost is None or cost <= 0 or cost > wanted or over_free:
            shown = free if free is not None else "没读到"
            self.log_info(
                f"活动每日战斗：快速战斗场数校验失败（{cost}/{wanted}，免费AP {shown}）。"
            )
            self._failed(f"场数对不上（读到 {cost}，要打 {wanted}，免费AP {shown}），所以没开打")
            return None
        if free is None:
            self.log_info(f"活动每日战斗：免费AP开关开着，快速战斗窗口场数 {cost}，按这个打。")
        return cost

    def _quick_result_still_shown(self) -> bool:
        text = self._boxes_text(
            self._roi_boxes(self.capture_frame(), QUICK_RESULT_ROI, "快速战斗结果")
        )
        return keyword_match_count(text, QUICK_RESULT_KEYWORDS) >= 2

    def _wait_quick_result(self) -> str:
        """done once the REWARD overlay showed and was closed; no_ap / failed."""
        end_at = monotonic() + QUICK_RESULT_TIMEOUT
        looked = False  # 至少看一次：时间已到也先看一眼再说没看到
        while not looked or monotonic() <= end_at:
            looked = True
            if self._dismiss_ap_shortage():
                return "no_ap"
            text = self._boxes_text(
                self._roi_boxes(self.capture_frame(), QUICK_RESULT_ROI, "快速战斗结果")
            )
            if keyword_match_count(text, QUICK_RESULT_KEYWORDS) >= 2:
                self.info_set("快速战斗结果", text)
                self._click_reference(*QUICK_RESULT_DISMISS_POINT, after_sleep=1.0)  # 不用确认：下面看奖励画面还在就再点
                if self._quick_result_still_shown():
                    self.log_info("活动每日战斗：点了奖励画面还在，再点一次。")
                    self._click_reference(*QUICK_RESULT_DISMISS_POINT, after_sleep=1.0)  # 不用确认：这就是补点，下一步会再确认画面
                return "done"
            self.sleep(0.5)
        if self._quick_dialog_open():
            self._click_reference(*QUICK_DIALOG_CANCEL_POINT, after_sleep=1.0)  # 不用确认：失败了，回主页会再确认
        self.log_info("活动每日战斗：快速战斗后没有看到奖励画面。")
        return "failed"


class _StuckOnEventPage(FrozenScreen):
    """PAGE_STUCK_SECONDS passed without a press or a new page or battle."""


_SWORD_TEMPLATE = None


def _white(image):
    """Near-white pixels, relative to the band's brightest (HDR, filters)."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    top = float(np.percentile(hsv[..., 2], 99.5))
    low = max(SWORD_WHITE_FLOOR, SWORD_WHITE_SHARE * top)
    return cv2.inRange(hsv, (0, 0, int(low)), (180, SWORD_WHITE_MAX_SATURATION, 255))


def sword_icon_points(frame) -> list[tuple[float, float]]:
    """Client centres of the hub's white crossed-swords icons, left to right."""
    global _SWORD_TEMPLATE
    if _SWORD_TEMPLATE is None:
        _SWORD_TEMPLATE = image_io.read(SWORD_ICON_TEMPLATE, cv2.IMREAD_GRAYSCALE)
    template = _SWORD_TEMPLATE
    if template is None or frame is None or getattr(frame, "ndim", 0) != 3:
        return []
    height, width = frame.shape[:2]
    scale = height / REFERENCE_HEIGHT
    x, y, w, h = SWORD_ICON_ROI
    left, top = int(x * width / REFERENCE_WIDTH), int(y * scale)
    crop = frame[top : top + int(h * scale), left : left + int(w * width / REFERENCE_WIDTH)]
    if crop.size == 0:
        return []
    if scale != 1:
        crop = cv2.resize(crop, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_AREA)
    mask = _white(crop)
    if mask.shape[0] < template.shape[0] or mask.shape[1] < template.shape[1]:
        return []
    scores = template_match_response(mask, template)
    points = []
    th, tw = template.shape[:2]
    while True:
        _low, best, _at, (bx, by) = cv2.minMaxLoc(scores)
        if best < SWORD_ICON_SCORE:
            break
        points.append((left + (bx + tw / 2) * scale, top + (by + th / 2) * scale))
        scores[max(0, by - th) : by + th, max(0, bx - tw) : bx + tw] = -1.0
        if len(points) > 4:
            break
    return sorted(points)
