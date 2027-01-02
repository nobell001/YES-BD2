import contextlib
import json
import re
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from ok import BaseTask, Box, Config, Logger
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.util.file import get_relative_path
from PIL import Image

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.scene.BD2Scene import BD2Scene
from src.scene.ScreenPosition import ScreenPosition
from src.tasks import failure_reason, hang_watch, problem_report
from src.tasks.task_notifications import log_task_completion
from src.compat import ocr_speed
from src.utils import (
    field_battle,
    frame_recorder,
    game_day_login,
    game_language,
    game_size,
    game_text,
    image_io,
    keep_awake,
    known_popups,
    ocr_reread,
    picture_check,
    relogin_guard,
    server_notice,
    server_wait,
    wait_tally,
)
from src.utils.frozen_screen import (
    FROZEN_SCREEN_SECONDS,
    INEFFECTIVE_PRESSES,
    ConnectionLost,
    FrozenScreen,
    FrozenWatch,
    ItemClock,
    PictureOff,
    loading_sign,
    ring_crop,
    ring_percent,
    resting,
)
from src.utils import click_jitter
from src.utils.game_day import DAILY_REFRESH_HOUR
from src.utils.home_confirmation import (
    HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT,
    PAGE_TITLE_BRIGHT_MIN,
    PAGE_TITLE_RELATIVE_ROI,
    home_temporary_announcement_detected,
    page_title_brightness,
    page_title_over_home,
    page_title_shown,
)
from src.utils.image_utils import (
    best_pixel_valid_match,
    green_mask_from_template,
    masked_zncc,
    pixel_similarity,
    resize_mask,
    resize_template,
    template_match_response,
    to_gray,
)
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.press_confirm import POLL_SECONDS as LOOK_AGAIN_POLL_SECONDS
from src.utils.press_confirm import (
    PATIENCE_SECONDS,
    SERVER_WAIT,
    SLOW_PC_GRACE_SECONDS,
    PressOutcome,
    keep_looking,
    wait_for,
)
from src.utils.press_confirm import press_and_confirm as _press_and_confirm
from src.utils.template_resolution import offline_template_scale
from src.utils.wait_limits import (
    LOADING_MAX_SECONDS,
    STUCK_SECONDS,
    StillTimer,
    scene,
    set_loading_reader,
    set_popup_closer,
)
from src.utils import ocr_size
from src.utils.stop_exc import reraise_if_stopping

logger = Logger.get_logger(__name__)
PROBE_OUTPUT_DIR = Path("probe_outputs")
GREEN_MASK_TOLERANCE = 0
CARTRIDGE_RECENT_ENTRY_POINT = (0.7875, 0.9111111111111111)
RECENT_CARTRIDGE_SPECIAL_PAGE_SECONDS = 3.0
# The game scrolls whatever it last saw under the pointer.  One wheel sent the
# moment the cursor arrived, with the cursor put back 25 ms later, could land
# before the game saw the pointer there: a player's 活动 list never went down
# while the six-wheel scroll up did (YES-BD2 #11, 2026-10-10).  The cursor
# now stays on the point this long before the first wheel and after the last.
SCROLL_POINTER_SETTLE_SECONDS = 0.15
RECENT_CARTRIDGE_SPECIAL_PAGE_MAX_ACTIONS = 3
# A field battle's 逃跑 / its confirm still there this long: pressed once more.
FLEE_REPRESS_SECONDS = 3.0
# A popup's 确认 pressed once is still read on the next frames while the page
# fades out; pressed again, the press lands on whatever sits under it (live 4K
# clone 2026-10-23: 恭喜晋级's 确认 pressed twice, the second press opened the
# PVP field's 战场角色设置).  The same spot is pressed again only after this
# long, when the page is still there on a frame taken after it.
DISMISS_REPRESS_SECONDS = 3.0
DISMISS_SAME_SPOT = 0.04  # share of the window width/height
# A popup press (its own button) that did not close it: the next look taps
# the blank spot beside the popup instead.  Player reports 2026-11-23
# (v0.4.12): 自动登录 sat on 「清理公告」 for good, pressing Esc for the notice
# list on every look and never the blank spot beside it.
POPUP_PRESS_UNANSWERED_SECONDS = 30.0
# The notice list is closed by the blank spot beside it (Leo 2026-11-23 「你可
# 以不要一直esc嗎」「應該也要有點旁邊的操作吧」「你可以都點」「交叉來回也可以」):
# a tap first; still open, one Esc, then a tap again, back and forth.
NOTICE_LIST_TAPS_BEFORE_ESC = 1
# Windows may refuse to raise the game while the user works elsewhere.
FOREGROUND_ATTEMPTS = 3
FOREGROUND_WAY_WORDS = {
    "alt": "按住 Alt 再换",
    "switch": "用切换窗口的方法",
    "caption": "点一下游戏窗口的标题栏",
}
# A locked PC takes no key: wait this long for the player to unlock it.
LOCKED_WAIT_SECONDS = 30 * 60
LOCKED_LOOK_SECONDS = 2.0
# Windows calls that move or read the real cursor.  They fail while the
# input desktop is not the tool's (locked PC, UAC or Ctrl+Alt+Del screen,
# screen saver): pywin32 raises error(code, name, words) and the press, and
# with it the whole item, ended (player v0.5.46 2026-12-14 23:17 每周跑图:
# 「(232, 'SetCursorPos', '管道正在被关闭。')」 on 主页, then the cursor's
# way back failed the same way).
CURSOR_CALLS = ("SetCursorPos", "GetCursorPos", "SendInput", "mouse_event", "ClipCursor")
CURSOR_REFUSED_PAUSE_SECONDS = 2.0
# A key whose press lost the front half way is pressed once more.
KEY_FRONT_ROUNDS = 2
# A key pressed from behind the player's window: the front goes back to that
# window only this long after the key-up.  The game reads its keys once a
# picture and only while it has the front; given back at once, it never saw
# the key come up and took it as held for good (player 2027-01-02 自动钓鱼:
# 「一直卡在蓄力条…只要切后台就会出现这个情况」).  2K 2027-01-02, casts held for
# good, of 8 each: at once 8, after 0.03 s 1, 0.05 s 0, 0.1 s 1, 0.2 s 0.
KEY_UP_TAKEN_SECONDS = 0.2
# How a key press (WASD walk, shortcut tap) runs: it never moves the cursor,
# so the player's mouse is not held (BlockInput / mouse_guard) and the cursor
# not put back.  Player 2026-12-08 (v0.5.31 每周偷窃, walks of 0.3 s steps):
# 「人物在移动的时候 我的鼠标会卡住 没办法正常操控」.  Leo 2026-11-07
# 「那最少滑鼠要可以」 (main_story/borrow.py, which never held it).
KEY_PRESS_OPERATE = {"block": False, "restore_cursor": False, "cursor": False}
# One look for a picture (ok-script's next_frame) counts at least and at most
# this long towards the wait for a game that draws nothing (_next_picture).
NO_PICTURE_LOOK_MIN = 1.0
NO_PICTURE_LOOK_MAX = 10.0
# Waited to the end once without a picture: going home and the next items do
# not each wait that long again until one comes.
_no_picture = {"gave_up": False}
# How often a press looks whether the player's mouse stood still (Leo 2026-12-04).
MOUSE_LOOK_SECONDS = 0.1
# A wait this long goes to the log (shorter ones only show on the task card).
MOUSE_WAIT_LOG_SECONDS = 3.0
# Leo 2026-12-12 (優化 2): the wait for the player's mouse had no end.  A
# button Windows still reports held while the cursor has not moved this long
# is no player's press (a remote-control tool or a tablet left it down): it
# no longer holds the run.
MOUSE_HELD_STILL_IGNORE_SECONDS = 20.0
# A wait this long is told to the player once (log + notification), so a run
# that stands still says why.
MOUSE_WAIT_NOTICE_SECONDS = 60.0
# A run 定时启动 started (nobody meant to sit at the PC) stops waiting after
# this long and presses: a jittery mouse must not hold a night run for ever.
MOUSE_WAIT_SCHEDULED_MAX_SECONDS = 300.0
# A front change shows within this long when Windows allowed it.
FOREGROUND_SHOW_SECONDS = 0.15
# A shortcut tap: long enough for the PC client to read it (WASD holds work live).
KEY_TAP_SECONDS = 0.08
# W A S D, then ← ↑ → ↓ (virtual-key codes).
MOVE_KEY_CODES = (0x57, 0x41, 0x53, 0x44, 0x25, 0x26, 0x27, 0x28)
# The game's own shortcuts, shown under its buttons: H 主页 in every field
# (广场、餐厅、箱庭、镜中之战...); F on 主页 goes back to the recent
# cartridge (Leo 「f上面是直接返回卡帶」); P in a field opens the quick switch.
# P on 主页 opens the 游戏卡珍藏集 instead, which H cannot leave (live 4K
# 2026-10-11), so P is never sent while 主页 shows.
HOME_KEY = "H"
RECENT_CARTRIDGE_KEY = "F"
# _recent_cartridge_guard: a 镜中之战 重复战斗 runs; the recent card is not pressed.
RECENT_CARTRIDGE_BUSY = "running"


def _recent_card_busy(task, label: str) -> bool:
    """A 镜中之战 重复战斗 runs on 主页: the recent card (and F) is not pressed."""
    guard = getattr(task, "_recent_cartridge_guard", None)
    return callable(guard) and guard(label) == RECENT_CARTRIDGE_BUSY


# The field F button that sends the "!" followers away.  Since the
# 2026-12-03 game update 派遣 is handed out by 每日结算 (一键进行), so no field
# waits for the crowd any more (Leo 12-04 「現在都不需要派遣了 已經包含在一鍵
# 裡面」): only a quick look, two frames, and a press when one is seen.
FIELD_FOLLOWERS_KEY = "F"
FIELD_FOLLOWERS_SETTLE_SECONDS = 1.5
FIELD_FOLLOWERS_QUICK_LOOK_SECONDS = 0.5
QUICK_SWITCH_KEY = "P"
# 广场 and 竞技场 are busy scenes where the game drops the quick-switch press
# (player via Leo 2026-10-17 「切换卡带的时候可以点两下」): with no 卡带选择页
# this long after the press, it is pressed once more while the button shows.
QUICK_SWITCH_REPRESS_AFTER_SECONDS = 1.5
# How long the button may take to read for that second press: on the open
# 卡带选择页 it is gone, so nothing is pressed.
QUICK_SWITCH_REPRESS_LOOK_SECONDS = 1.0
# Before the P key: a short look whether 主页 is still up (the long home wait
# also waits out loading and cost 10-30 s in a busy field).
QUICK_SWITCH_HOME_LOOK_SECONDS = 3.0
HOME_KEY_WAIT_SECONDS = 10.0
ESCAPE_KEY_CODE = 0x1B  # VK_ESCAPE
# The field's quick-switch (P) button, 1080p reference.
FIELD_QUICK_SWITCH_POINT = (851, 997)
FIEND_HUNT_REWARD_TITLE = "魔兽追踪者赛季奖励"
FIEND_HUNT_REWARD_DISMISS_TEXT = "奖励已发放至背包"
# The English page is titled 「Season Reward」 alone (live 2K 2026-12-31).
SEASON_REWARD_TITLE = "赛季奖励"
GOLDEN_ARENA_REWARD_TITLE = "黄金竞技场体验赛季"
GOLDEN_ARENA_REWARD_DISMISS_TEXT = "奖励已通过邮件发放"
BEIJING_TIMEZONE = timezone(timedelta(hours=8))
RECENT_PVP_CARTRIDGE_TEMPLATE_FILE = "cartridge-image2-left-lower-cutout.png"
RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD = 0.95
RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD = 0.95
RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD = 0.85
PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = PROJECT_ROOT / "recognition-assets" / "template-assets"
# Shared lock for task instances whose ``__init__`` never ran (object.__new__);
# see ``BaseBD2Task._task_info_lock``.
_INFO_FALLBACK_LOCK = threading.RLock()
# The pause after a cue is recognised and before the press.  Leo 2026-10-10
# 「不要有已經判斷到 又空等的情況」, 2026-10-13 「感覺每個按鍵都要等個2秒」: 1 s
# became 0.3 s (enough for a button still sliding in); presses that matter
# are confirmed and re-pressed (press_confirm.py).  The setting got a new name
# so the change applies once: a saved old value other than the old 1.0 default
# moves over, the old default becomes 0.3 (load_config).
RECOGNITION_SETTLE_SECONDS = 0.3
RECOGNITION_SETTLE_KEY = "识别后等待秒数"
OLD_RECOGNITION_SETTLE_KEY = "识别成功后等待秒数"
OLD_RECOGNITION_SETTLE_SECONDS = 1.0


def recognition_settle_from_old(saved: dict):
    """The new setting's value carried over from an old saved config, or
    None (nothing saved, the new key already saved, or the old default)."""
    if not isinstance(saved, dict) or RECOGNITION_SETTLE_KEY in saved:
        return None
    try:
        old = float(saved[OLD_RECOGNITION_SETTLE_KEY])
    except (KeyError, TypeError, ValueError):
        return None
    return None if old == OLD_RECOGNITION_SETTLE_SECONDS else old


class PlayerSteppedIn(TaskDisabledException):
    """继续 after the player used the paused game (src/tasks/takeover.py):
    where the run stood is unknown.  A kind of Stop, so the many handlers
    that pass Stop on pass it on too; the task's run takes it and starts
    again from home (decision 8 of the 10-10 plan, its default)."""


def _run_again_after_step_in(task, run, args, kwargs, stepped_in=False):
    """``run``, once more from home each time the player used the game while
    it was paused: its next press may no longer fit the screen."""
    while True:
        try:
            if stepped_in and not _home_after_step_in(task):
                return False
            return run(task, *args, **kwargs)
        except PlayerSteppedIn:
            stepped_in = True


def _run_watched(task, run, args, kwargs, stepped_in=False, watched=False):
    """``run`` with the stuck-screen watch on (frozen_screen.py).

    A run whose screen froze goes home; a task that is safe to run again
    (``frozen_retry``) runs once more from there, else it ends as failed and
    一键日常 goes on with the next item (Leo 2026-10-13 「可以的話就重試沒辦法
    就下一步」).  A run that returned False does the same (``failure_retry``,
    by default ``frozen_retry``); the reason then names both tries.
    """
    if not watched:
        return _run_again_after_step_in(task, run, args, kwargs, stepped_in)
    limit = float(getattr(task, "_item_limit_seconds", 0) or 0)
    task._item_clock = ItemClock(limit, getattr(task, "name", "")) if limit > 0 else None
    hang_watch.start(task)
    try:
        return _run_watched_tries(task, run, args, kwargs, stepped_in)
    finally:
        task._item_clock = None
        hang_watch.stop(task)


def _item_ran_too_long(task) -> bool:
    clock = getattr(task, "_item_clock", None)
    if clock is None or not clock.fired:
        return False
    clock.off = True  # going home afterwards must not fire it again
    return True


def _ring_stuck_lately(task) -> bool:
    """The game's server-wait ring outlasted its wait a moment ago."""
    at = getattr(task, "_ring_stuck_at", None)
    return at is not None and monotonic() - at <= server_wait.STUCK_RECENT_SECONDS


def _ring_watch(task) -> server_wait.RingWatch:
    """The task's one count of how long the server-wait ring has turned."""
    watch = getattr(task, "_server_ring_watch", None)
    if not isinstance(watch, server_wait.RingWatch):
        watch = task._server_ring_watch = server_wait.RingWatch()
    return watch


def _give_ring_time_back(task, now: float) -> None:
    """The ring's time is no step's time (mouse_guard.clock); the time limit
    of an 一键日常 item still counts it (``_ring_given``)."""
    from src.utils import mouse_guard

    seconds = _ring_watch(task).credit(now)
    if seconds > 0:
        mouse_guard.add_waited(seconds)
        task._ring_given = getattr(task, "_ring_given", 0.0) + seconds


def _ring_wait_limit(task) -> float:
    """How long a wait for the ring may take: seen turning until its watch is
    ``over``, a still one (maybe the page's own picture) or one already waited
    for to the end less."""
    watch = _ring_watch(task)
    return float("inf") if watch.up and not watch.over else server_wait.UNPROVEN_WAIT_SECONDS


def _stop_on_stuck_ring(task, note: str) -> None:
    """The ring turned to its end: this try is over like any stuck screen (Esc,
    主页, once more), with the network as the reason.  Not on the way home,
    nor where no watch runs: the step's own limits go on there."""
    watch = getattr(task, "_frozen_watch", None)
    if watch is None or watch.paused:
        return
    watch.fired, watch.why = True, note
    raise FrozenScreen(note)


def _run_watched_tries(task, run, args, kwargs, stepped_in):
    from src.tasks.recovery import recover_to_home

    name = getattr(task, "name", "")
    safe_again = bool(getattr(type(task), "frozen_retry", False))
    redo_failed = getattr(type(task), "failure_retry", None)
    redo_failed = safe_again if redo_failed is None else bool(redo_failed)
    first_why = ""
    # A try that ended because the game's server did not answer is no fault
    # of the step: it does not use up the one redo (YES-BD2 #171: the second
    # pass's slow answer took it, the fifth pass then failed for good).
    tries, attempt = 2, 0
    task._ring_stuck_at = None
    while attempt < tries:
        attempt += 1
        task._frozen_watch = FrozenWatch()
        task._no_redo_why = ""
        try:
            result = _run_again_after_step_in(task, run, args, kwargs, stepped_in)
            no_redo = str(getattr(task, "_no_redo_why", "") or "")
            if result is False and attempt == 1 and redo_failed and no_redo:
                # The run said doing it again from 主页 would meet the same
                # thing (player v0.3.20 2026-11-17: a window kept in front of
                # the game, 每日跑商 round and round for 23 minutes).
                task.log_warning(f"{name}：{no_redo}，回主页重做也一样，不再重做。")
                return result
            if result is False and _item_ran_too_long(task):
                # It caught the time limit itself and gave up: no second try.
                clock = task._item_clock
                if clock.why() not in str(getattr(task, "_why", "") or ""):
                    task._why = clock.why()
                task.log_warning(f"{name}：{clock.why()}，不再重做，换下一项。")
                return result
            if result is False and redo_failed and tries == 2 and _ring_stuck_lately(task):
                tries = 3
            if result is not False or attempt == tries or not redo_failed:
                if result is False and attempt > 1 and first_why:
                    _keep_first_why(task, first_why)
                return result
            # A step that could not be confirmed, even after its own
            # remedies, ends the run: once more from 主页 before it counts as
            # failed (Leo 2026-11-05 「你不要一個地方沒辨識到就出錯 明明有很多方法」).
            why = _failure_text(task)
            first_why = first_why or why
            task.log_warning(
                f"{name}：第{'一二'[attempt - 1]}次没成功" + (f"（{why}）" if why else "")
                + "，回主页再做一次。"
            )
            stepped_in = False
            if not recover_to_home(task):
                return result
            task._why = ""
            task.log_info(f"{name}：已回主页，再做一次。")
            problem_report.forget_skip_frames()
            continue
        except ConnectionLost as exc:
            # No Esc and no second try here: the game goes back to its title,
            # and the run goes on after the new login (guarded_run, 一键日常).
            _leave_lost_connection(task, exc)
            return False
        except PictureOff as exc:
            # Nothing more is pressed: it would land beside its place.
            task._why = str(exc)
            return False
        except FrozenScreen as exc:
            # Leo 2026-10-14 「那就按esc 而且要跟用戶說明是哪裡卡住觸發了這個」:
            # the step it stuck on goes in front of the reason, Esc goes first.
            why = stuck_reason(task, exc)
        finally:
            task._frozen_watch = None
        stepped_in = False
        again = attempt == 1 and safe_again and not _item_ran_too_long(task)
        if _escape_when_stuck(task):
            why += "，已按 Esc"
        if attempt > 1 and first_why and first_why != why:
            why = f"{why}（第一次：{first_why}）"
        task._why = why
        task.log_warning(f"{name}：{why}，" + ("回主页再试一次。" if again else "回主页。"))
        if not again or not recover_to_home(task):
            return False
        first_why = why[:80]
        task.log_info(f"{name}：已回主页，再试一次。")
        problem_report.forget_skip_frames()
    return False


def _leave_lost_connection(task, exc) -> None:
    """The game's notice that the connection is gone is up: say so with the
    step it came on, press its 确认 and hand the title screen to the login."""
    where = stuck_step(task)
    why = f"做到「{where}」时，{exc}" if where else str(exc)
    try:
        problem_report.note_stuck(task, where)
    except Exception:
        pass  # the record must never break the run
    task._why = why
    task.log_warning(f"{getattr(task, 'name', '')}：{why}。")
    try:
        task._way_home()
    except (TaskDisabledException, FinishedException):
        raise
    except Exception as home_exc:
        task.log_info(f"断线后回标题画面时出错：{home_exc!r}")


def _failure_text(task) -> str:
    """Why a run just failed, short: its noted reason, else its 状态 line."""
    why = str(getattr(task, "_why", "") or "").strip()
    if not why:
        status = str(task_info_snapshot(task).get("状态") or "").strip()
        name = str(getattr(task, "name", "") or "")
        if name and status.startswith(name):
            status = status[len(name):].lstrip("：: ")
        why = status if "失败" in status else ""
    return why.rstrip("。.")[:80]


def _keep_first_why(task, first_why: str) -> None:
    """The second try failed too: the reason says both, the first is often the cause."""
    second = _failure_text(task)
    if second == first_why:
        task._why = f"{second}（回主页再做一次还是一样）"
    else:
        task._why = f"{second}（第一次：{first_why}）" if second else f"第一次：{first_why}"


def _run_tallied(task, run, args, kwargs, stepped_in, watched):
    """``_run_watched``; a daily task's run then logs how long it slept a
    fixed time and where (wait_tally, Leo 2026-12-12 優化 4: measured before
    any wait changes)."""
    if not watched:
        return _run_watched(task, run, args, kwargs, stepped_in, watched)
    wait_tally.begin()
    reads_before, known_before = hang_watch.ocr_reads(), ocr_speed.known_reads()
    seconds_before = hang_watch.ocr_seconds()
    try:
        return _run_watched(task, run, args, kwargs, stepped_in, watched)
    finally:
        tally = wait_tally.end()
        try:
            # The module log, not log_info: never the run's last step.  How
            # many OCR reads it took too (Leo 2026-12-14 「讀字不要那麼頻繁」).
            reads = hang_watch.ocr_reads() - reads_before
            known = ocr_speed.known_reads() - known_before
            seconds = hang_watch.ocr_seconds() - seconds_before
            logger.info(
                f"{getattr(task, 'name', '')}：{wait_tally.summary(tally)}"
                f"读字 {reads} 次共 {seconds:.1f} 秒（{known} 次画面没变，不用再读）。"
            )
        except Exception:
            pass  # a measurement must never change how the run ends


# How much of what the last check read goes into a stuck reason, and how
# recent that check must be (an older one is not what it stuck on).
STUCK_READ_CHARS = 30
STUCK_CHECK_SECONDS = 30.0


def stuck_step(task) -> str:
    """The step a run is on, in the player's words: its 当前阶段, else the
    check it was making (「认活动页」), else the last thing it logged (a
    short line, for the 问题摘要).

    Not the task's 状态 「启动…」: that only says the task started (player
    v0.3.5 2026-11-09 「卡在「启动活动每日战斗」」, Leo 「報告要寫出真正卡在哪」).
    """
    info = task_info_snapshot(task)
    stage = str(info.get("当前阶段") or "").strip()
    name = str(getattr(task, "name", "") or "")
    if stage and stage != "-":
        if name and stage.startswith(name):
            stage = stage[len(name):].lstrip("：: ")
        return problem_report.plain(stage).rstrip("。.")[:60]
    check = _last_check(task)
    if check is not None:
        return f"认{problem_report.check_place(check[0])}"
    try:
        stage = problem_report._stage(task)
    except Exception:
        stage = ""
    if stage and not _only_started(stage, name):
        return stage
    last = str(getattr(task, "_last_step", "") or "").strip()
    if name and last.startswith(name):
        last = last[len(name):].lstrip("：: ")
    last = last.rstrip("。.")[:60]
    return last or stage


def stuck_reason(task, exc) -> str:
    """Why a stuck watch fired, naming where: 「卡在「step」：reason（最后在认…）」.

    Every place that catches FrozenScreen says it this way (Leo 2026-11-09
    「報告要寫出真正卡在哪」「同類型不要再出錯」), and this moment's frame,
    reads and step go to the 问题摘要 before an Esc or a trip home change
    them.
    """
    why = str(exc) or (
        f"画面 {FROZEN_SCREEN_SECONDS:.0f} 秒没有变化（点了没反应或认不出画面）"
    )
    where = stuck_step(task)
    detail = stuck_detail(task)
    try:
        problem_report.note_stuck(task, where)
    except Exception:
        pass  # the record must never break the run
    if where and where not in why:
        why = f"卡在「{where}」：{why}"
    if detail and detail not in why:
        why += f"（{detail}）"
    return why


def _only_started(text: str, name: str) -> bool:
    """「启动活动每日战斗」: the task's start line, not a step."""
    text = text.strip().rstrip("。.")
    if name and text.endswith(name):
        text = text[: -len(name)]
    return text.strip("：: ") in {"", "启动", "开始", "运行中"}


def _last_check(task):
    try:
        return problem_report.last_check(task, within=STUCK_CHECK_SECONDS)
    except Exception:
        return None


def stuck_detail(task) -> str:
    """「最后在认「活动页」，读到「挑战战斗 …」」: what the run was looking at
    when it stuck, so the reason names the real screen (Leo 2026-11-09)."""
    check = _last_check(task)
    if check is None:
        return ""
    key, text = check
    text = " ".join(str(text or "").split())
    if len(text) > STUCK_READ_CHARS:
        text = text[:STUCK_READ_CHARS] + "…"
    return f"最后在认「{problem_report.check_place(key)}」，读到「{text}」"


def _escape_when_stuck(task) -> bool:
    """One Esc for a stuck screen (Leo 2026-10-14 「一直沒有識別到那就按esc」):
    Esc only ever steps back or closes a dialog in BD2, never confirms.  Not
    on 主页, where it opens the quit dialog."""
    tap = getattr(task, "tap_escape", None)
    if not callable(tap):
        return False
    try:
        from src.tasks.recovery import home_now

        if home_now(task):
            return False
        task.log_info("卡住了：按一次 Esc 退一步。")
        return bool(tap(after_sleep=0.5))
    except (TaskDisabledException, FinishedException):
        raise
    except Exception:
        return False  # the way home after it still runs


def _home_after_step_in(task) -> bool:
    name = getattr(task, "name", "")
    cls = type(task)
    leave = getattr(task, "leave_after_step_in", None)
    if callable(leave):
        # The task's own way out of where it stood (塔洛斯: a fight, left by
        # ‖ → 离开 → 确认), where back, H and Esc do nothing.
        try:
            leave()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as error:
            task.log_info(f"{name}：退出原来的画面时出错（{error}），直接回主页。")
    home_task = getattr(cls, "start_from_home", False) or getattr(
        cls, "recover_home_on_failure", False
    )
    if not home_task:
        reason = "暂停时你动了游戏，不知道跑到哪一步了，这次先停下"
    else:
        from src.tasks.recovery import recover_to_home

        if recover_to_home(task):
            task.log_info(f"{name}：暂停时你动了游戏，已回到主页，这一项从头再跑。")
            return True
        reason = "暂停时你动了游戏，回不到主页，这一项先停下"
    task.info_set("状态", f"{name}失败：{reason}。")
    task.log_warning(f"{name}：{reason}。")
    return False


class CartridgeSpecialPageResult(Enum):
    ABSENT = "absent"
    HANDLED = "handled"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class RecentPvpCartridgeMatch:
    score: float = -1.0
    pixel_score: float = -1.0
    zncc_score: float = -1.0
    position: tuple[int, int] = (0, 0)
    size: tuple[int, int] = (0, 0)

    @property
    def passed(self) -> bool:
        return (
            self.score >= RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD
            and self.pixel_score >= RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD
            and self.zncc_score >= RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD
        )


def _what_is_in_front() -> str:
    """What holds the front instead of the game, in player words, for the
    log: the program's file name and window kind, never its title (a title
    can carry the player's own names or documents)."""
    try:
        import win32gui
        import win32process

        if not _input_desktop_open():
            return "电脑锁屏了，Windows 不让按键和鼠标送到游戏"
        foreground = win32gui.GetForegroundWindow()
        if not foreground:
            return "没有任何窗口在最前面（电脑可能开着屏保或熄屏了），Windows 不让按键送到游戏"
        _thread, pid = win32process.GetWindowThreadProcessId(foreground)
        program = ""
        try:
            import psutil

            program = psutil.Process(pid).name()
        except Exception:
            pass
        kind = win32gui.GetClassName(foreground) or "?"
        return f"最前面是 {program or '另一个程序'}（{kind}），Windows 拒绝把游戏换到前面"
    except Exception as exc:
        return f"看不出最前面是什么：{exc!r}"


def _window_at_words(point) -> str:
    """The window over a screen point, in player words: its program's file
    name and window kind, never its title (as :func:`_what_is_in_front`)."""
    try:
        import win32gui
        import win32process

        from src.utils import game_status_bar

        hwnd = game_status_bar.window_at(tuple(int(value) for value in point))
        if not hwnd:
            return "屏幕外或看不到的地方（游戏窗口可能有一部分在屏幕外）"
        root = win32gui.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT
        _thread, pid = win32process.GetWindowThreadProcessId(root)
        program = ""
        try:
            import psutil

            program = psutil.Process(pid).name()
        except Exception:
            pass
        kind = win32gui.GetClassName(root) or "?"
        return f" {program or '另一个程序'}（{kind}）的窗口"
    except Exception as exc:
        return f"别的窗口（看不出是什么：{exc!r}）"


def _game_hung(handles) -> bool | None:
    """True when Windows marks a game window 「没有响应」 (it has not taken
    its messages for 5 s); None when that cannot be asked."""
    try:
        import ctypes

        is_hung = ctypes.windll.user32.IsHungAppWindow
        return any(bool(is_hung(int(handle))) for handle in handles)
    except Exception:
        return None


# Keys and mouse buttons a remote session (串流, 远程桌面) can leave held
# down when it ends mid-press: Windows then keeps them down for every
# program, and a game that sees Alt or a mouse button still held takes no
# posted click (player v0.4.26 2026-12-02: after the player ended a remote
# stream, 跑商's shop back, 补按 and Esc all did nothing; his own runs
# without streaming were fine).  (virtual key, player word, mouse up flag)
STUCK_INPUTS = (
    (0x10, "Shift", 0),
    (0x11, "Ctrl", 0),
    (0x12, "Alt", 0),
    (0x5B, "Win", 0),
    (0x5C, "Win", 0),
    (0x01, "鼠标左键", 0x0004),  # MOUSEEVENTF_LEFTUP
    (0x02, "鼠标右键", 0x0010),  # MOUSEEVENTF_RIGHTUP
    (0x04, "鼠标中键", 0x0040),  # MOUSEEVENTF_MIDDLEUP
)
# Tapped before an Alt or Win key-up: a lone Alt release opens the window's
# menu mode and a lone Win release the Start menu.  0xE8 is unassigned.
QUIET_KEY_CODE = 0xE8
REAL_CLICK_DOWN_SECONDS = 0.05


def _held_inputs(state=None) -> list[tuple[int, str, int]]:
    """The keys and buttons Windows reports held right now."""
    if state is None:
        try:
            import ctypes

            state = ctypes.windll.user32.GetAsyncKeyState
        except Exception:
            return []
    held = []
    for code, word, mouse_up in STUCK_INPUTS:
        try:
            if int(state(code)) & 0x8000:
                held.append((code, word, mouse_up))
        except Exception:
            pass
    return held


def _held_words(held) -> str:
    return "、".join(dict.fromkeys(word for _code, word, _up in held))


def _release_held_inputs(held=None, keybd_event=None, mouse_event=None) -> list[tuple[int, str, int]]:
    """Let go of every key and button Windows still reports held (a no-op
    when nothing is): an up for something not down does nothing anywhere.
    Returns what was let go."""
    if held is None:
        held = _held_inputs()
    if not held:
        return []
    if keybd_event is None or mouse_event is None:
        import win32api

        keybd_event = keybd_event or win32api.keybd_event
        mouse_event = mouse_event or win32api.mouse_event
    if any(code in (0x12, 0x5B, 0x5C) for code, _word, _up in held):
        keybd_event(QUIET_KEY_CODE, 0, 0, 0)
        keybd_event(QUIET_KEY_CODE, 0, 0x0002, 0)  # KEYEVENTF_KEYUP
    for code, _word, mouse_up in held:
        if mouse_up:
            mouse_event(mouse_up, 0, 0, 0, 0)
        else:
            keybd_event(code, 0, 0x0002, 0)  # KEYEVENTF_KEYUP
    return list(held)


def _game_input_facts(task, relative_point=None) -> list[str]:
    """What Windows says about the game taking input, in player words."""
    try:
        import win32gui  # noqa: F401  (Windows only)
    except Exception:
        return []
    facts: list[str] = []
    try:
        handles = task._game_window_handles()
    except Exception:
        handles = set()
    if not handles:
        return ["找不到游戏窗口"]
    hung = _game_hung(handles)
    if hung is True:
        facts.append("游戏窗口「没有响应」（游戏卡住了，不是工具没按）")
    elif hung is False:
        facts.append("游戏有响应")
    held = _held_inputs()
    if held:
        facts.append(f"Windows 认为 {_held_words(held)} 还按着（串流或远程断开时可能没放开）")
    try:
        in_front = task._game_in_foreground()
    except Exception:
        in_front = None
    if in_front is True:
        facts.append("游戏在最前面")
    elif in_front is False:
        facts.append(f"游戏不在最前面（{_what_is_in_front()}）")
    if relative_point is not None:
        try:
            interaction = getattr(task.executor, "interaction", None)
            capture = getattr(interaction, "capture", None)
            x = round(float(relative_point[0]) * int(task.width))
            y = round(float(relative_point[1]) * int(task.height))
            point = capture.get_abs_cords(x, y)
        except Exception:
            point = None
        if point is not None:
            try:
                on_game = task._point_on_game(point)
            except Exception:
                on_game = None
            if on_game is True:
                facts.append(f"按的位置（屏幕 {point[0]},{point[1]}）上面就是游戏")
            elif on_game is False:
                facts.append(f"按的位置（屏幕 {point[0]},{point[1]}）是{_window_at_words(point)}")
    return facts


def cursor_call_refused(exc: BaseException) -> str:
    """The Windows cursor call ``exc`` says failed, or ""."""
    args = getattr(exc, "args", ())
    if len(args) >= 2 and isinstance(args[1], str) and args[1] in CURSOR_CALLS:
        return args[1]
    return ""


def cursor_refused_words(call: str, exc: BaseException) -> str:
    """Why the press failed, in player words (the item's 停在 line)."""
    code = exc.args[0] if getattr(exc, "args", ()) else "?"
    if not _input_desktop_open():
        return f"电脑锁屏了，等了 {LOCKED_WAIT_SECONDS // 60} 分钟没解锁，Windows 不让工具移动鼠标（{call} 出错 {code}）"
    return (
        f"Windows 不让工具移动鼠标（{call} 出错 {code}），等了一下再按还是一样；"
        "可能电脑刚锁屏、开着屏保，或弹出了管理员权限（UAC）窗口"
    )


def _clone_reconnecting() -> bool:
    """This tool runs in the 桌面分身 and its connection is down right now, or
    was a few seconds ago."""
    try:
        from src.utils import clone_desktop, clone_frozen_game

        return clone_desktop.in_clone() and clone_frozen_game.just_dropped()
    except Exception:
        return False


def _input_desktop_open() -> bool:
    """False while the PC is locked (or on the sign-in / UAC screen): no
    program gets the front then and no key reaches any game.  The same check
    a scheduled start makes before it runs (SwitchDesktop too: an elevated
    tool may open the input desktop even while it is locked)."""
    from src.utils.scheduled_start import screen_locked

    return not screen_locked()


def _front_is(target: int, wait: float = FOREGROUND_SHOW_SECONDS) -> bool:
    import win32gui

    end_at = time.monotonic() + wait  # 自己等：Windows 换前景只看 0.15 秒，不是等画面
    while True:
        if win32gui.GetForegroundWindow() == target:
            return True
        if time.monotonic() >= end_at:
            return False
        time.sleep(0.02)


def _front_given_back(task, action: Callable, pin: bool) -> Callable:
    """``action`` that needs the game in front, and the window the player
    had in front gets it back afterwards (Leo 2026-12-04 「只改遊戲外」:
    before, a key press left the game in front, and the player's next click
    or key landed on the game and stopped the run).  ``pin`` keeps the
    player's window on top meanwhile, so the game never shows (keys only: a
    real mouse press would land on the pinned window), and for keys the
    front stays ``task.key_up_taken`` s after the key-up, or the game misses
    it.  The player's keys meanwhile are kept off the game (takeover.py)."""

    def run():
        import win32gui

        from src.tasks.main_story import borrow
        from src.utils import mouse_guard

        try:
            before = win32gui.GetForegroundWindow()
            handles = task._game_window_handles()
        except Exception:
            before, handles = 0, set()
        if not before or not handles or before in handles:
            return action()
        unpin = borrow.pin_on_top(before) if pin else (lambda: None)
        mouse_guard.borrow_start()
        try:
            return action()
        finally:
            if pin:
                time.sleep(getattr(task, "key_up_taken", KEY_UP_TAKEN_SECONDS))
            try:
                # Only while the tool's press holds the front: a window the
                # player switched to meanwhile stays.
                if win32gui.GetForegroundWindow() in handles and not borrow.hand_back(
                    before, win32gui.GetForegroundWindow, _set_foreground_attached, time.sleep
                ):
                    logger.info("按完没能把原来的窗口换回前面")
            except Exception as exc:
                logger.warning(f"按完把原来的窗口换回前面出错：{exc!r}")
            finally:
                mouse_guard.borrow_stop()
                unpin()

    return run


def _set_foreground_attached(target: int) -> str:
    """Bring ``target`` to the front, each way stronger than the last, until
    one holds.

    1. SetForegroundWindow while attached to the foreground window's input
       queue.  Windows' foreground lock can refuse a plain call from a
       background process (live 4K 2026-09-30: PVP's WASD walk stopped with
       the Claude window in front, a second run a minute later passed);
       sharing the foreground thread's input state lifts the lock.
    2. Alt held while asking: Windows lifts the foreground lock whenever Alt
       is pressed (documented under LockSetForegroundWindow).  This is what
       a program started by a schedule needs: nobody has touched the PC, so
       way 1 alone was refused for two minutes on end (player v0.3.2
       2026-11-08, 定时启动, H never sent).  The Alt release lands on the game
       once it is in front.
    3. SwitchToThisWindow, the call Alt+Tab itself uses.
    4. A real mouse press on the game's own title bar (windowed game only,
       and only where nothing covers it): a pressed window always gets the
       front.

    A minimized game is restored first: the front alone does not show it.
    Returns the way that held ("" none), for the log.
    """
    import ctypes

    import win32api
    import win32con
    import win32gui
    import win32process

    try:
        if win32gui.IsIconic(target):
            win32gui.ShowWindow(target, win32con.SW_RESTORE)
    except Exception:
        pass
    foreground = win32gui.GetForegroundWindow()
    their_thread, _pid = win32process.GetWindowThreadProcessId(foreground)
    our_thread = win32api.GetCurrentThreadId()
    attached = bool(
        their_thread
        and their_thread != our_thread
        and ctypes.windll.user32.AttachThreadInput(our_thread, their_thread, True)
    )
    try:
        try:
            win32gui.BringWindowToTop(target)
            win32gui.SetForegroundWindow(target)
        except Exception:
            pass
        if _front_is(target):
            return "attach"
        alt_scan = win32api.MapVirtualKey(win32con.VK_MENU, 0)
        win32api.keybd_event(win32con.VK_MENU, alt_scan, 0, 0)
        try:
            try:
                win32gui.SetForegroundWindow(target)
            except Exception:
                pass
        finally:
            win32api.keybd_event(win32con.VK_MENU, alt_scan, win32con.KEYEVENTF_KEYUP, 0)
        if _front_is(target):
            return "alt"
        try:
            ctypes.windll.user32.SwitchToThisWindow(target, True)
        except Exception:
            pass
        if _front_is(target):
            return "switch"
    finally:
        if attached:
            ctypes.windll.user32.AttachThreadInput(our_thread, their_thread, False)
    return "caption" if _click_caption(target) and _front_is(target, 0.4) else ""


def _caption_point(target: int):
    """The middle of the game window's own title bar, in screen pixels, or
    None (borderless / fullscreen: no title bar, nothing harmless to click)."""
    import win32gui

    left, top, right, _bottom = win32gui.GetWindowRect(target)
    _x, client_top = win32gui.ClientToScreen(target, (0, 0))
    if client_top - top < 12 or right - left < 200:
        return None
    return (left + (right - left) * 2 // 5, (top + client_top) // 2)


def _click_caption(target: int) -> bool:
    """A real click on the game's title bar: Windows always gives the front
    to the window the mouse presses, and a title bar press does nothing in
    the game.  Only when that spot shows the game itself (not a window over
    it); the cursor goes back where it was."""
    import ctypes

    import win32api
    import win32con
    import win32gui

    try:
        point = _caption_point(target)
        if point is None:
            return False
        under = win32gui.WindowFromPoint(point)
        if not under or ctypes.windll.user32.GetAncestor(under, 2) != target:  # GA_ROOT
            return False
        before = win32api.GetCursorPos()
        win32api.SetCursorPos(point)
        try:
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.03)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        finally:
            win32api.SetCursorPos(before)
        return True
    except Exception:
        reraise_if_stopping()
        return False


LOGIN_WAITS_MAX = 3  # title screens a run started by the player waits out
# The game that was just opened closes itself and comes back 14 to 24 s later
# (every start in the 2K live logs of 2026-12-31); a slow PC gets longer.
GAME_BACK_SECONDS = 60.0


class BaseBD2Task(BaseTask):
    DEFAULT_MOVE = False
    # Daily/weekly tasks set this: a run that returns False then brings the
    # game back home, so a failed task never leaves it on some other page
    # (live 2026-09-28: goddess stopped in the square, junk gear in the bag).
    # Not for trigger tasks, whose False only means "nothing to do".
    recover_home_on_failure = False
    # Tasks that begin on the home page: a run started on another page (a
    # task clicked while the bag or the square was open) goes home first.
    start_from_home = False
    # A run that failed, or was stopped by a frozen screen (frozen_screen.py),
    # runs once more from home.  Only for tasks whose second run cannot spend
    # or dismantle twice.
    frozen_retry = False
    # Dropped connection in the middle of a run the player started: once the
    # login is home it is started again.  None: as frozen_retry (a run that is
    # safe to do again from 主页).
    goes_on_after_login: bool | None = None
    # A run that returned False runs once more from home too; None: as
    # ``frozen_retry``.  False for a task that already redoes its own parts.
    failure_retry: bool | None = None
    # This run ended on the title screen and the auto-login starts it again.
    _start_after_login = False
    _login_waits = 0
    # s the game keeps the front after a key pressed from behind a window.
    key_up_taken = KEY_UP_TAKEN_SECONDS
    _key_down_at = None  # monotonic() of the last key's down and up
    _key_up_at = None
    # The next key is a matter of 0.1 s (自动钓鱼's bar): never pressed again.
    _timed_press = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        run = cls.__dict__.get("run")
        if run is None or getattr(run, "_bd2_home_guard", False):
            return

        def guarded_run(self, *args, **run_kwargs):
            # Only fully constructed tasks (the executor's); bare test doubles
            # made with object.__new__ have no screen to recover.
            constructed = "_action_interval_lock" in getattr(self, "__dict__", {})
            wanted = getattr(type(self), "recover_home_on_failure", False)
            # A run started by the player keeps a 问题摘要 record; a problem
            # is noted before going home, while the game still shows it.
            keep = constructed and not problem_report.is_trigger(self)
            # A failure after the home checks read 繁中 text says to switch the
            # game to 简体中文 (Leo 2026-10-09: warn now, support 繁中 later).
            started = time.monotonic()
            # Where this run's log lines begin and its 状态 before it, for the
            # reason a failure is given (failure_reason).
            begun = time.time()
            status_before = task_info_snapshot(self).get("状态") if keep else None
            if keep:
                self._why = ""
            # The run the executor started (not a child of 一键日常): ok-script's
            # display request is given back however it ends (a Stop left it on).
            top = keep and getattr(getattr(self, "executor", None), "current_task", None) is self
            if top:
                self.player_stepped_in = False  # left by a run stopped while paused
                if self._waits_the_common_way():
                    self._start_after_login = False
            with (
                problem_report.run_scope(self, keep) as scope,
                keep_awake.released_after(top),
                contextlib.ExitStack() as size_scope,
            ):
                # An unreadable account list: whose records these are is unknown.
                if keep and self._accounts_stop():
                    scope.ended = problem_report.SETUP
                    return False
                if top and constructed:
                    with contextlib.suppress(PlayerSteppedIn):  # nothing pressed yet
                        self._wait_game_back()
                # Daily and weekly tasks first set a game size the tool was not
                # tested on to 1920x1080, or say they could not (Leo 2026-10-09),
                # and give the window back as it was when the run ends
                # (player 2026-11-27: the game was left covering the screen).
                fixes_size = wanted or getattr(type(self), "start_from_home", False)
                if constructed and fixes_size:
                    size_scope.enter_context(game_size.fixed_for_run(self))
                # 一键日常 has no size of its own set here: it looks after its
                # fixed_for_run.
                if top and constructed and not getattr(self, "child_tasks", None):
                    picture_check.before_run(self)
                if constructed and fixes_size:
                    # A task the player started itself looks at the game's
                    # settings first, as 一键日常 does (差異化點子 5): a reminder.
                    if keep and self._setup_stops():
                        scope.ended = problem_report.SETUP
                        return False
                    # One item on its own does not open the game again as
                    # 一键日常 does: only say what to do.
                    if top and game_day_login.on_old_day():
                        self.log_warning(f"{self.name}：{game_day_login.OLD_DAY_WHY}。", notify=True)
                stepped_in = False
                if constructed and getattr(type(self), "start_from_home", False):
                    try:
                        self._go_home_before_run()
                        if self.wait_for_login():
                            scope.ended = problem_report.SETUP
                            return True  # not a failure: it goes on by itself
                    except PlayerSteppedIn:
                        stepped_in = True  # on its way home: look again first
                # Daily and weekly tasks are watched for a frozen screen.
                watched = constructed and (wanted or getattr(type(self), "start_from_home", False))
                if keep and constructed:
                    self._notice_look = server_notice.NoticeLook()
                try:
                    result = _run_tallied(self, run, args, run_kwargs, stepped_in, watched)
                except ConnectionLost as exc:  # a run without the stuck watch
                    _leave_lost_connection(self, exc)
                    result = False
                except PictureOff as exc:
                    self._why = str(exc)
                    result = False
                except TaskDisabledException:
                    problem_report.note_problem(self, "stop")
                    raise
                except FinishedException:
                    raise
                except Exception as exc:
                    hint = game_language.warn_after_failure(self, started) if keep else ""
                    problem_report.note_problem(self, "error", hint or str(exc))
                    # A task that throws (a bug, a full disk) is a failure too:
                    # go home first, then let the error reach the log as before.
                    if wanted and constructed:
                        try:
                            self._leave_home_after_failed_run()
                        except (TaskDisabledException, FinishedException):
                            raise
                        except Exception as home_exc:
                            logger.warning(f"{self.name}：失败后回主页也出错：{home_exc!r}")
                    raise
                finally:
                    self._notice_look = None
                if result is False and top and self._goes_on_after_lost_login():
                    scope.ended = problem_report.SETUP
                    return True  # not a failure: it goes on by itself
                if result is False:
                    reason = ""
                    if keep and not getattr(self, "child_tasks", None):
                        reason = failure_reason.ensure(self, begun, status_before)
                    hint = game_language.warn_after_failure(self, started) if keep else ""
                    # The reason goes with the problem: its 停在 shows the step
                    # kept when the task gave up (or stuck), noted before the
                    # reason was written (player v0.3.23 2026-11-17: the
                    # summary named the step but not 「10 秒没走到下一步」).
                    problem_report.note_problem(self, "fail", hint or reason)
                    if wanted and constructed:
                        self._leave_home_after_failed_run()
                elif self._start_after_login and self._waits_the_common_way():
                    scope.ended = problem_report.SETUP  # 回到主页 waits for the login
                scope.result = result
                return result

        guarded_run._bd2_home_guard = True
        guarded_run.__name__ = run.__name__
        guarded_run.__qualname__ = run.__qualname__
        guarded_run.__doc__ = run.__doc__
        cls.run = guarded_run

    def sleep(self, timeout):
        wait_tally.note(timeout, sys._getframe(1))
        super().sleep(timeout)
        # A pause holds the run inside a sleep: after 继续, nothing more is
        # pressed when the player used the game meanwhile (takeover.py).
        runner = getattr(getattr(self, "executor", None), "current_task", None)
        stepped_in = getattr(runner, "player_stepped_in", False) is True
        if stepped_in and not getattr(runner, "paused", False):
            runner.player_stepped_in = False
            raise PlayerSteppedIn()
        return True

    def _accounts_stop(self) -> bool:
        from src.tasks import setup_check

        return bool(setup_check.accounts_stop(self))
    def fix_texts(self, detected_boxes):
        """Every OCR result as the 简中 client's words, also on the 繁中 client
        (Leo 2026-10-09); ok-script matches ``match=`` only after this."""
        # The raw text says which client it is; ok-script's own fix may
        # already simplify it (a 繁中 tool interface).
        game_text.note_boxes(detected_boxes)
        super().fix_texts(detected_boxes)
        game_text.fix_boxes(detected_boxes)

    def _setup_stops(self) -> bool:
        from src.tasks import setup_check

        if not setup_check.started_alone(self):
            return False  # 一键日常 looked before its first item
        return bool(setup_check.look(self))

    def _game_window_gone(self) -> bool:
        manager = getattr(getattr(self, "executor", None), "device_manager", None)
        window = getattr(manager, "hwnd_window", None)
        return window is not None and not getattr(window, "exists", True)

    def _wait_game_back(self) -> bool:
        """The game window went away: wait until it is there again (True).

        A game that was just opened closes itself once and comes back.  A run
        that began in that gap got no picture, its way home gave up without
        seeing the title screen, and the task ran there instead of waiting
        for the login (2K live 2026-12-31, 1 of 3 starts)."""
        if not self._game_window_gone():
            return False
        self.log_info(f"游戏窗口不见了（刚打开的游戏会自己重开一次），等它回来，最多 {GAME_BACK_SECONDS:.0f} 秒。")
        started = time.monotonic()
        while time.monotonic() - started < GAME_BACK_SECONDS:
            self.sleep(0.5)
            if not self._game_window_gone():
                self.log_info(f"游戏窗口回来了，等了 {time.monotonic() - started:.0f} 秒。")
                return True
        self.log_info("游戏窗口没有回来。")
        return False

    def _way_home(self) -> bool:
        """``recover_to_home``, once more when the game window went away
        meanwhile and came back."""
        from src.tasks.recovery import recover_to_home

        try:
            return recover_to_home(self)  # returns at once when already home
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            # An item of 一键日常 leaves it to the batch, which opens the game again.
            alone = getattr(self.executor, "current_task", None) is self
            if not (alone and self._wait_game_back()):
                raise
            return recover_to_home(self)

    def _go_home_before_run(self) -> None:
        try:
            self._way_home()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            pass  # the task's own home check still decides
        # The screen the player started on is not a step of this run.
        problem_report.forget_give_up()

    # -- started on the title screen: wait for the login, then run ---------

    @classmethod
    def _waits_the_common_way(cls) -> bool:
        """False for 自动钓鱼 and 魂之盘, which wait their own way."""
        return cls.release_after_login.__func__ is BaseBD2Task.release_after_login.__func__

    def wait_for_login(self) -> bool:
        """The way home met the title screen and handed it to the auto-login:
        end this run and let the login start it again on 主页 (True).

        The login cannot go on while a run does.  A player on 2026-12-19
        (YES-BD2 #157, v0.5.59) pressed 开始 of 塔洛斯战术教材 with the game
        closed: the tool opened it, the task met the title screen four times
        in 12 s and failed, the login was home 14 s later and nothing ran
        until the player pressed 开始 again.
        """
        if not getattr(self, "_recovery_saw_title", False) or not self._waits_the_common_way():
            return False
        if getattr(self.executor, "current_task", None) is not self:
            return False  # an item of 一键日常: that run waits
        from src.tasks.run_history import NOT_STARTED_KEY
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        login = self.executor.get_task_by_class(AutoLoginTask)
        if (
            login is None
            or not getattr(login, "_enabled", False)
            or getattr(login, "_finished", False)
        ):
            return False  # 自动登录 is off: nobody would start it again
        if self._login_waits >= LOGIN_WAITS_MAX:
            self.log_warning(
                f"{self.name}：游戏又回到标题画面（登录后已接着跑 {self._login_waits} 次），不再等登录。"
            )
            return False
        self._login_waits += 1
        self._start_after_login = True
        message = "游戏在标题画面，等自动登录进到主页后自动开始。"
        self.info_set(NOT_STARTED_KEY, "等自动登录")  # never counted as done today
        self.info_set("当前阶段", "等自动登录")
        self.info_set("状态", message)
        self.log_info(f"{self.name}：{message}")
        return True

    def _goes_on_after_lost_login(self) -> bool:
        """The run ended on the title screen (the connection dropped, Leo
        2027-01-02 「這個要能處理」「按下後會回到登入畫面」): let the login start
        it again, as 一键日常 already did for its own items."""
        cls = type(self)
        goes_on = cls.frozen_retry if cls.goes_on_after_login is None else cls.goes_on_after_login
        if not goes_on or not getattr(self, "_recovery_saw_title", False):
            return False
        return bool(self._wait_login_to_go_on())

    def _wait_login_to_go_on(self) -> bool:
        return self.wait_for_login()

    @classmethod
    def release_after_login(cls, executor, task=None) -> bool:
        """The auto-login is home: start the run that waited for it."""
        task = task if task is not None else executor.get_task_by_class(cls)
        if task is None or not getattr(task, "_start_after_login", False):
            return False
        task._start_after_login = False
        task._going_on = True  # what the run before it counted still counts
        task.info_clear()  # as a start by the player does
        task._enabled = True
        if not executor.enqueue_onetime_task(task):
            return False
        task.log_info(f"{task.name}：自动登录已完成，开始执行。")
        return True

    def cancel_resume(self) -> None:
        """A start by the player, or 停止 while it waits."""
        self._start_after_login = self._going_on = False
        self._login_waits = 0

    def _leave_home_after_failed_run(self) -> None:
        from src.tasks.recovery import recover_to_home

        if picture_check.stopped():
            return  # every press would land beside its place
        message = None
        try:
            if not recover_to_home(self):
                message = "失败后未能回到主页。"
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            message = f"失败后返回主页出错：{exc}"
        warn = getattr(self, "log_warning", None)
        if message and callable(warn):
            warn(f"{getattr(self, 'name', '')}：{message}")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        frame_recorder.install()  # developer-only, off unless BD2_RECORD_FRAMES is set
        self.visible = False
        self.scene: BD2Scene | None = None
        self.default_box = ScreenPosition(self)
        self._last_interval_action_time = {}
        self._action_interval_lock = threading.Lock()
        # ``task.info`` is a plain dict shared between the TaskExecutor worker
        # thread (info_set/info_clear/log_* and DailyBatchTask child resets)
        # and UI/diagnostics readers.  All mutations go through the mutators
        # below, which serialize on this lock so readers can take a consistent
        # copy via ``info_snapshot``/``task_info_snapshot``.  ``run_task_by_class``
        # rebinds ``task.info`` as a raw attribute, so every locked section must
        # re-read the attribute instead of caching the dict.
        self._info_lock = threading.RLock()
        self._last_home_announcement_clear_at = 0.0
        self._recent_pvp_cartridge_template_cache: (
            tuple[np.ndarray, np.ndarray] | None
        ) = None
        self.default_config.update(
            {
                RECOGNITION_SETTLE_KEY: RECOGNITION_SETTLE_SECONDS,
            }
        )
        self.config_description.update(
            {
                RECOGNITION_SETTLE_KEY: "认出按钮后，点下去之前等多久（秒）。",
            }
        )

    def load_config(self):
        try:
            path = Path(get_relative_path(Config.config_folder, f"{self.__class__.__name__}.json"))
            saved = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
        carried = recognition_settle_from_old(saved)
        super().load_config()
        if carried is not None:
            self.config[RECOGNITION_SETTLE_KEY] = carried

    def log_completion(self, message: str) -> None:
        """Publish a completion popup unless this task is running as a batch child."""

        log_task_completion(self, message)

    def done_already(self, note: str) -> None:
        """The screen showed this chore was already done today (by hand, on
        another PC or in another tool): 一键日常 lists it as 跳过 with ``note``
        instead of 完成 (Leo 2026-10-28 「應該判定已跳過 已完成就好」), and so
        does 今日报表 for a run started on its own (run_history)."""
        self.done_already_note = note
        self.done_already_at = time.time()

    def home_after_done(self, name: str) -> bool:
        """The task's work is done but its way home did not show home: home
        is reached through the recovery flow and the run still counts as
        done (a step is judged on its own work; player 2026-10-31: 白嫖抽抽乐
        drew both pools, then a swallowed back press reported it 失败).
        True once home is confirmed."""
        from src.tasks.recovery import recover_to_home

        self.log_info(f"{name}：已完成，但回主页时没认出主页，走回主页流程。")
        if recover_to_home(self):
            return True
        self.log_info(f"{name}：已完成，但没能回到主页。")
        return False

    def _task_info_lock(self) -> threading.RLock:
        """The per-instance info lock, or a shared fallback for odd instances.

        Tests routinely build tasks via ``object.__new__`` without running
        ``__init__``; those instances have no ``_info_lock`` yet still go through
        these overrides, so they fall back to one process-wide lock instead of
        raising ``AttributeError``.
        """
        lock = self.__dict__.get("_info_lock")
        return _INFO_FALLBACK_LOCK if lock is None else lock

    def info_clear(self) -> None:
        with self._task_info_lock():
            super().info_clear()

    def info_incr(self, key, inc=1):
        with self._task_info_lock():
            return super().info_incr(key, inc)

    def info_add_to_list(self, key, item):
        with self._task_info_lock():
            return super().info_add_to_list(key, item)

    def log_info(self, message, *args, **kwargs):
        # The last step logged, for where a stuck run stopped (stuck_step).
        self._last_step = str(message)
        return super().log_info(message, *args, **kwargs)

    def info_set(self, key, value):
        if key == "当前阶段":
            problem_report.note_stage(self, value)
        else:
            # What a check read, for the 问题摘要 (Leo 2026-11-05).
            problem_report.note_read(self, key, value)
        with self._task_info_lock():
            return super().info_set(key, value)

    def info_add(self, key, count=1):
        with self._task_info_lock():
            return super().info_add(key, count)

    def info_snapshot(self) -> dict:
        """A consistent point-in-time copy of ``self.info``.

        The copy is taken under the same lock as every mutator, so it can never
        observe a half-applied update or hit "dictionary changed size during
        iteration".  ``self.info`` is re-read inside the lock because
        ``run_task_by_class`` rebinds the attribute as a whole.
        """
        with self._task_info_lock():
            return dict(getattr(self, "info", None) or {})

    @property
    def main_viewport(self) -> Box:
        return self.box_of_screen(0.05, 0.05, 0.95, 0.95, name="main_viewport")

    @property
    def capture_method_name(self) -> str:
        capture_method = getattr(self.executor.device_manager, "capture_method", None)
        return str(capture_method) if capture_method is not None else "<none>"

    def _no_frame_error(self) -> RuntimeError:
        """No picture from the game: say so, and say when its window is gone
        (4K 12-19: the game closed mid-fishing ended ~2 min later with only
        「未能从 BD2 截取画面」)."""
        try:
            window = getattr(getattr(self.executor, "interaction", None), "hwnd_window", None)
            gone = window is not None and getattr(window, "exists", True) is False
            if not gone:
                # 4K 12-19 retest: after Alt+F4 the window object still said
                # it existed; the process list is what tells.
                from src.utils import game_process

                gone = game_process.game_running() is False
        except Exception:
            gone = False
        if gone:
            return RuntimeError("未能从 BD2 截取画面：游戏窗口不见了，游戏可能被关掉了。")
        return RuntimeError("未能从 BD2 截取画面。")

    def _picture_can_come(self) -> bool:
        """No picture came: is it worth waiting for one?"""
        if problem_report.is_trigger(self):
            return False  # looks again on its next turn; must not hold a run up
        manager = getattr(getattr(self, "executor", None), "device_manager", None)
        window = getattr(manager, "hwnd_window", None)
        if window is None or not getattr(window, "exists", False):
            return False
        from src.utils import game_process

        return game_process.game_running() is not False

    def _next_picture(self):
        """The next picture; a game that draws nothing for a while is waited for.

        While it loads on a slow PC the game stops drawing, and Windows hands
        over a picture only when something is drawn: YES-BD2 #176 (12-22 and
        12-23, 每周跑图 ×3, 镜中之战 ×1) got none for ok-script's 6 s right
        after a press that loads a page, the whole item failed, and the
        picture was back seconds later.  So it is waited for as long as a
        loading screen, while the game is open; that time is not step time
        (mouse_guard.clock), or the page wait around it would be over before
        its first look."""
        from src.utils import mouse_guard

        started = time.monotonic()
        frame = self.next_frame()
        if frame is not None:
            _no_picture["gave_up"] = False
            return frame
        looked = 0.0
        told = False
        look_from = started
        try:
            while frame is None:
                now = time.monotonic()
                # A look the player paused in lasts as long as the pause.
                looked += min(max(now - look_from, NO_PICTURE_LOOK_MIN), NO_PICTURE_LOOK_MAX)
                look_from = now
                if looked >= LOADING_MAX_SECONDS:
                    _no_picture["gave_up"] = True
                if _no_picture["gave_up"] or not self._picture_can_come():
                    raise self._no_frame_error()
                if not told:
                    told = True
                    self.log_info(
                        "游戏暂时没有新画面（可能在加载，或电脑比较卡），"
                        f"继续等，最多 {LOADING_MAX_SECONDS:.0f} 秒。"
                    )
                # A window that shrank below what can be captured gives no
                # picture at all until it is set back (YES-BD2 #143).
                game_size.keep_fixed(self)
                self._start_closed_capture()
                frame = self.next_frame()
        finally:
            mouse_guard.add_waited(time.monotonic() - started)
        _no_picture["gave_up"] = False
        self.log_info(f"等了 {time.monotonic() - started:.1f} 秒，画面回来了，接着做（这段时间不算卡住）。")
        return frame

    def _start_closed_capture(self) -> None:
        """A capture that closed itself (a window too small, no frame for
        10 s) is not asked again by ok-script: started here."""
        manager = getattr(getattr(self, "executor", None), "device_manager", None)
        capture = getattr(manager, "capture_method", None)
        if capture is None or getattr(capture, "frame_pool", True) is not None:
            return
        from src.compat.windows_graphics import start_again

        try:
            start_again(capture)
        except Exception as exc:
            self.log_info(f"重新接游戏画面时出错：{exc!r}")

    def capture_frame(self, screenshot_name: str | None = None):
        frame = self._next_picture()
        # A run's window that the game set back to another size is set to
        # 1920x1080 again, and looked at anew (player 2026-12-07: 塔洛斯 ran
        # at 1980x1113 and read no turn).
        if game_size.keep_fixed(self):
            frame = self._next_picture()
        # Not for the picture of a failure: that one is wanted as it is.
        if not getattr(self, "_notice_looks_off", 0) and picture_check.look(self):
            frame = self._next_picture()

        self._note_server_ring(frame)
        self._raise_if_connection_lost(frame)

        # Every wait asks the task looking at the game whether a still screen
        # shows the loading ring or a loading word before calling it stuck.
        set_loading_reader(self._loading_words_on)
        # ...and closes a popup that covers the page it waits for.
        set_popup_closer(self._close_popup_in_wait)
        watch = getattr(self, "_frozen_watch", None)
        if watch is not None:
            try:
                watch.look(frame)
            except FrozenScreen as exc:
                # A still loading/connecting screen that is not black (slow
                # PC or network) is waited for like the black one.
                word = "" if watch.loading_hold else self._loading_words_on(frame)
                if not word:
                    raise
                watch.hold_for_loading(word)
                self.log_info(f"画面停着但写着「{word}」，当成加载继续等。")
        item_clock = getattr(self, "_item_clock", None)
        if item_clock is not None:
            # 一键日常 item past its time limit: ItemTooLong.  Time spent on the
            # server's ring counts here, or a loop of slow answers never ends.
            item_clock.look(monotonic() + getattr(self, "_ring_given", 0.0))
        self._last_scene = scene(frame)
        height, width = frame.shape[:2]
        self.info_set("截图方式", self.capture_method_name)
        self.info_set("游戏分辨率", f"{width}x{height}")
        if screenshot_name:
            self.save_frame(screenshot_name, frame)
        return frame

    def _raise_if_connection_lost(self, frame) -> None:
        """ConnectionLost once the game's notice (「(-6)」) is on ``frame``: no
        page a step waits for comes any more.  By the box's picture first, so
        a frame without one costs next to nothing (server_notice.py)."""
        look = getattr(self, "_notice_look", None)
        if look is None or getattr(self, "_notice_looks_off", 0):
            return
        error = look.look(frame, self._read_notice_box, time.monotonic())
        if error is not None:
            relogin_guard.note(error)
            raise ConnectionLost(known_popups.server_error_note(error))

    def _read_notice_box(self, frame) -> list:
        height, width = frame.shape[:2]
        left, top, right, bottom = server_notice.BOX_RELATIVE_ROI
        box = frame[int(top * height) : int(bottom * height), int(left * width) : int(right * width)]
        try:
            return list(self.ocr(frame=box, name="断线提示", reread=False) or [])
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_info(f"看断线提示时出错：{exc!r}")
            return []

    def diagnostic_frame(self):
        """The game picture for a failure screenshot.

        Taken with the stuck-screen watch resting: once the watch has fired,
        every later look raises FrozenScreen again, so the picture of the
        very moment it fired was lost too (player v0.2.27 2026-11-02: 「诊断截图
        保存失败」 with no reason, right after 「画面 10 秒没有变化」).
        """
        watch = getattr(self, "_frozen_watch", None)
        looks_off = getattr(self, "_notice_looks_off", 0)
        self._notice_looks_off = looks_off + 1
        if watch is not None:
            watch.paused += 1
        try:
            return self.capture_frame()
        finally:
            self._notice_looks_off = looks_off
            if watch is not None:
                watch.paused -= 1

    def save_frame(self, name: str, frame) -> Path:
        PROBE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output_path = PROBE_OUTPUT_DIR / f"{name}.png"
        if frame.ndim == 2:
            image = Image.fromarray(frame)
        elif frame.ndim == 3 and frame.shape[2] == 4:
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGRA2RGBA))
        elif frame.ndim == 3 and frame.shape[2] == 3:
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        else:
            raise ValueError(f"Unsupported screenshot frame shape: {frame.shape}")
        image.save(output_path)
        self.info_set("截图文件", str(output_path))
        return output_path

    def ocr(self, *args, reread: bool = True, **kwargs):
        """ok-script's OCR; a small box that read nothing is read again.

        See ``src/utils/ocr_reread.py``: bordered, then enlarged 2× and 3×,
        stopping at the first read that finds text.  A read of only stray
        marks counts as nothing (the v6 recognizer on a fixed-size input read
        the player's 跑商 title as 「4」 at 0.77, where v5 read nothing and the
        bordered read found 购买).  Callers that already enlarge the box
        themselves pass ``reread=False``.

        Never shrunk first, whatever a caller asks (``src/utils/ocr_size.py``):
        a frame shrunk to 720 high read 戰鬥 as 戰門.
        """
        kwargs["target_height"] = ocr_size.READ_HEIGHT
        with hang_watch.ocr_call():
            boxes = super().ocr(*args, **kwargs)
        if not reread or args or ocr_reread.trusted(boxes):
            return boxes
        frame = kwargs.get("frame")
        if frame is None or kwargs.get("box") is not None or not ocr_reread.qualifies(frame):
            return boxes
        name = kwargs.get("name") or ""
        cooldown = self.__dict__.setdefault("_ocr_reread_last_empty", {})
        now = monotonic()
        if now - cooldown.get(name, -1e9) < ocr_reread.REREAD_COOLDOWN_SECONDS:
            return boxes
        height, width = frame.shape[:2]
        shorter = None  # a sure read shorter than the first one: last resort
        for attempt in ocr_reread.reread_images(frame):
            retry = dict(kwargs, frame=attempt.image, target_height=0, screenshot=False)
            with hang_watch.ocr_call():
                found = ocr_reread.trusted(super().ocr(**retry))
            if found and not ocr_reread.keeps_first_read(boxes, found):
                shorter = shorter or (found, attempt)
            elif found:
                cooldown.pop(name, None)
                logger.info(f"OCR {name}：第一次没读到，加边放大 {attempt.scale:g} 倍后读到")
                return ocr_reread.map_back(found, attempt, width, height)
        if shorter is not None:
            cooldown.pop(name, None)
            found, attempt = shorter
            logger.info(f"OCR {name}：加边放大 {attempt.scale:g} 倍读到了，但比第一次读到的少")
            return ocr_reread.map_back(found, attempt, width, height)
        cooldown[name] = now
        return boxes

    def ocr_frame(self, frame=None, threshold: float = 0.2, screenshot: bool = False):
        frame = frame if frame is not None else self.capture_frame()
        boxes = self.ocr(frame=frame, threshold=threshold, log=True, screenshot=screenshot)
        texts = [box.name for box in boxes if getattr(box, "name", "")]
        self.info_set("OCR 文本数量", len(texts))
        self.info_set("OCR 文本", ", ".join(texts[:30]))
        return boxes

    def write_probe_text(
        self,
        name: str,
        lines: list[str],
        info_label: str = "OCR 文本文件",
    ) -> Path:
        PROBE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output_path = PROBE_OUTPUT_DIR / name
        output_path.write_text("\n".join(lines), encoding="utf-8")
        self.info_set(info_label, str(output_path))
        return output_path

    @staticmethod
    def green_mask(template: np.ndarray, tolerance: int = GREEN_MASK_TOLERANCE) -> np.ndarray:
        return green_mask_from_template(template, tolerance=tolerance)

    def click(
        self,
        x: int | float | Box | list[Box] = -1,
        y=-1,
        move_back=None,
        name=None,
        interval=-1,
        move=None,
        down_time=0.02,
        after_sleep=0,
        key="left",
        hcenter=False,
        vcenter=False,
        action_name=None,
    ) -> Any:
        if action_name is not None:
            if not self._check_action_interval(action_name, interval):
                return False
            interval = -1

        if move is None:
            move = self.DEFAULT_MOVE
        if move_back is None:
            move_back = move

        if not getattr(self, "_click_jitter_inside", False):
            x, y, after_sleep = self._jitter_click(x, y, after_sleep)
        self._click_jitter_inside = True
        try:
            return super().click(
                x,
                y,
                move_back=move_back,
                name=name,
                interval=interval,
                move=move,
                down_time=down_time,
                after_sleep=after_sleep,
                key=key,
                hcenter=hcenter,
                vcenter=vcenter,
            )
        finally:
            self._click_jitter_inside = False

    def _jitter_click(self, x, y, after_sleep):
        """点击随机偏移和延迟（设置里玩家自己开，src/utils/click_jitter.py）：
        the point moved 3~5 pixels inside the known button area (else the
        original point), 10~30 ms more before the press, the wait after it
        ± 10~30 ms.  Off, ``click_jitter.exact`` or a 补按 of the same point:
        the press goes where it was going."""
        try:
            if not click_jitter.enabled() or getattr(self, click_jitter.EXACT_ATTR, False):
                return x, y, after_sleep
            width = float(self.width or 0)
            height = float(self.height or 0)
            if width <= 0 or height <= 0:
                return x, y, after_sleep
            area = getattr(self, click_jitter.AREA_ATTR, None)
            if isinstance(x, list):
                x = x[0] if x else None
                if x is None:
                    return [], y, after_sleep
            if isinstance(x, Box):
                area = click_jitter.relative_box(x, width, height)
                if area is None:
                    return x, y, after_sleep
                x = area[0] + area[2] / 2
                y = area[1] + area[3] / 2
                relative = True
            elif isinstance(x, (int, float)) and isinstance(y, (int, float)):
                if x < 0 and y < 0:
                    return x, y, after_sleep  # the picture's centre (ok's -1)
                relative = 0 < x < 1 or 0 < y < 1
            else:
                return x, y, after_sleep
            # The pixel ok really presses: it cuts a relative point down to
            # a whole pixel (click_relative's int()).
            if relative:
                px, py = float(int(width * float(x))), float(int(height * float(y)))
            else:
                px, py = float(round(float(x))), float(round(float(y)))
            pixel_area = None
            if area is not None:
                ax, ay, aw, ah = area
                pixel_area = (ax * width, ay * height, aw * width, ah * height)  # area is relative
            memory = getattr(self, "_click_jitter_memory", None)
            if memory is None:
                memory = self._click_jitter_memory = click_jitter.PressMemory()
            moved = None
            if memory.offset_allowed(px, py):
                moved = click_jitter.offset_point(px, py, width, height, pixel_area)
            memory.remember(px, py, moved is not None)
            time.sleep(click_jitter.delay_before())
            after_sleep = click_jitter.vary_after(after_sleep)
            if moved is None:
                self._click_jitter_note = "原位"
                logger.debug(f"点击偏移：原位 {px:.0f},{py:.0f}")
                return x, y, after_sleep
            self._click_jitter_note = f"偏移{moved[0] - px:+.0f},{moved[1] - py:+.0f}"
            logger.debug(f"点击偏移：{px:.0f},{py:.0f} {self._click_jitter_note}")
            if not getattr(self, "_click_jitter_logged", False):
                # Once per task: the log shows the setting was on.
                self._click_jitter_logged = True
                logger.info(
                    f"点击随机偏移和延迟已开启：{getattr(self, 'name', '')} 第一下"
                    f"{self._click_jitter_note}（{px:.0f},{py:.0f}）"
                )
            if relative:
                # The pixel's middle, so ok's int() lands on that pixel.
                return (moved[0] + 0.5) / width, (moved[1] + 0.5) / height, after_sleep
            return int(moved[0]), int(moved[1]), after_sleep
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            # Never let the offset stop a press: the original point it is.
            logger.debug(f"click jitter skipped: {exc!r}")
            return x, y, after_sleep

    def note_progress(self) -> None:
        """A wait recognised its target: the stuck-screen watch counts again
        from the next look (FrozenWatch.progress)."""
        watch = getattr(self, "_frozen_watch", None)
        if watch is not None:
            watch.progress()

    def _mouse_button_held(self) -> bool:
        try:
            import win32api

            return any(int(win32api.GetAsyncKeyState(button)) & 0x8000 for button in (0x01, 0x02, 0x04))
        except Exception:
            return False

    def _mouse_button_held_by_player(self) -> bool:
        """A mouse button the player holds.  One Windows still reports held
        while the cursor has not moved for MOUSE_HELD_STILL_IGNORE_SECONDS
        is not counted (logged once): nobody holds a button that long without
        moving."""
        from src.utils import mouse_guard

        if not self._mouse_button_held():
            self._mouse_held_ignored = False
            return False
        if mouse_guard.player_still_for() < MOUSE_HELD_STILL_IGNORE_SECONDS:
            return True
        if not getattr(self, "_mouse_held_ignored", False):
            self._mouse_held_ignored = True
            self.log_info(
                f"鼠标按键一直显示按着，但鼠标 {MOUSE_HELD_STILL_IGNORE_SECONDS:.0f} 秒没动过："
                "当成按键卡住（远控软件、手写板常这样），不再等它放开。"
            )
        return False

    @staticmethod
    def _scheduled_run_now() -> bool:
        """This run was started by 定时启动 (the 一键日常 report says so)."""
        from src.tasks import run_report

        try:
            return bool((run_report.active() or {}).get("scheduled"))
        except Exception:
            return False

    def _wait_player_mouse(self) -> float:
        """Leo 2026-12-04 「只改遊戲外」: a press never moves the cursor or takes
        the front while the player uses the mouse; it waits until the mouse
        stood still mouse_guard.QUIET_SECONDS with no button held (推剧情's
        rule, main_story/borrow.py).  The wait is not step time
        (mouse_guard.clock).  Returns how long it waited."""
        from src.utils import mouse_guard

        if getattr(self, "player_plays_along", False):
            return 0.0  # the player plays along (推剧情 waits in its own way)
        if mouse_guard.mouse_quiet(self._mouse_button_held_by_player()):
            return 0.0
        started = time.monotonic()
        self.info_set("鼠标", "等鼠标停下再按")
        told = False
        try:
            while not mouse_guard.mouse_quiet(self._mouse_button_held_by_player()):
                waited = time.monotonic() - started
                if not told and waited >= MOUSE_WAIT_NOTICE_SECONDS:
                    told = True
                    self.log_info(
                        f"已经等鼠标停下 {waited:.0f} 秒：鼠标一直在动或有按键按着，"
                        f"工具要等鼠标停 {mouse_guard.QUIET_SECONDS:g} 秒才会按下一步。"
                        "不用电脑时请放开鼠标；鼠标会自己漂移的话，请换个位置放或关掉多余的鼠标/手柄软件。",
                        notify=True,
                    )
                if waited >= MOUSE_WAIT_SCHEDULED_MAX_SECONDS and self._scheduled_run_now():
                    self.log_info(
                        f"定时启动的这次运行已经等鼠标停下 {waited:.0f} 秒，"
                        "不再等，直接按下一步（鼠标一直在动或有按键按着）。"
                    )
                    break
                self.sleep(MOUSE_LOOK_SECONDS)
        finally:
            waited = time.monotonic() - started
            mouse_guard.add_waited(waited)
            self.info_set("鼠标", f"等了 {waited:.1f} 秒")
        if waited >= MOUSE_WAIT_LOG_SECONDS:
            self.log_info(f"你在用鼠标，等鼠标停下 {waited:.1f} 秒才按（这段时间不算卡住）。")
        return waited

    def wait_until(
        self,
        condition,
        time_out=0,
        pre_action=None,
        post_action=None,
        settle_time=-1,
        raise_if_not_found=False,
    ):
        """ok's wait, with the time its presses spent waiting for the
        player's mouse given back (Leo 2026-12-04: not stuck time)."""
        from ok.task.exceptions import WaitFailedException

        from src.utils import mouse_guard

        before = mouse_guard.waited_total()
        result = super().wait_until(
            condition, time_out, pre_action, post_action, settle_time=settle_time, raise_if_not_found=False
        )
        extra = mouse_guard.waited_total() - before
        while not result and extra >= MOUSE_LOOK_SECONDS:
            before = mouse_guard.waited_total()
            result = super().wait_until(
                condition, extra, pre_action, post_action, settle_time=settle_time, raise_if_not_found=False
            )
            extra = mouse_guard.waited_total() - before
        if not result and raise_if_not_found:
            raise WaitFailedException()
        return result

    def operate(self, func: Callable, block: bool = True, restore_cursor: bool = True, cursor: bool = True):
        """``cursor``: the press moves the real cursor (a click, drag, wheel).
        A key press does not (cursor=False): the player's mouse moves on
        meanwhile and counts as theirs (mouse_guard.note_player_mouse)."""
        self._wait_player_mouse()
        # What the screen was before this press: a load wait tells a press
        # that changed it (loading) from one that did nothing (wait_limits).
        self._scene_at_press = getattr(self, "_last_scene", None)
        watch = getattr(self, "_frozen_watch", None)
        if watch is not None:
            point, self._press_point = getattr(self, "_press_point", None), None
            watch.pressed(point)
            if watch.ineffective >= INEFFECTIVE_PRESSES and not getattr(self, "_closing_popup", False):
                # The same spot pressed on and on with nothing changing:
                # something sits on top that wants its own button (晋级/奖励
                # pages).  Only a 确认 on an info-only page or a tap-to-return
                # line is pressed here, never 关闭/取消 (Leo 2026-10-14: no
                # change may misjudge a page the task opened itself).
                watch.ineffective = 0
                self._closing_popup = True
                try:
                    if self.close_known_popup(
                        f"同一位置连续{INEFFECTIVE_PRESSES}次点了画面没变", info_only=True
                    ):
                        self.log_warning(
                            f"连续{INEFFECTIVE_PRESSES}次点击画面都没有变化，"
                            "发现弹窗挡住，已先关闭弹窗。"
                        )
                finally:
                    self._closing_popup = False
        from src.utils import mouse_guard

        interaction = getattr(self.executor, "interaction", None)
        for attempt in (1, 2):
            if cursor:
                mouse_guard.tool_pressing(True)
            try:
                if interaction is not None and hasattr(interaction, "operate"):
                    return interaction.operate(func, block=block, restore_cursor=restore_cursor)
                return func()
            except Exception as exc:
                call = cursor_call_refused(exc)
                if not call:
                    raise
                if attempt == 2 or not self._wait_cursor_back(call, exc):
                    raise RuntimeError(cursor_refused_words(call, exc)) from exc
            finally:
                if cursor:
                    mouse_guard.tool_pressing(False)

    def _cursor_position(self) -> tuple[int, int] | None:
        """Where the real cursor is, for looking whether the mouse moves.

        Refused by Windows (locked PC, UAC screen) it waits as a press does
        (_wait_cursor_back) and looks again; YES-BD2 #191: 推剧情 read it
        outside ``operate`` and ended with 「(5, 'GetCursorPos', 'Access is
        denied.')」.  None: still refused though the PC is not locked; the
        press that follows has its own second try and says why."""
        import win32api

        for attempt in (1, 2):
            try:
                return tuple(win32api.GetCursorPos())
            except Exception as exc:
                call = cursor_call_refused(exc)
                if not call:
                    raise
                if attempt == 1 and not self._wait_cursor_back(call, exc):
                    raise RuntimeError(cursor_refused_words(call, exc)) from exc
        return None

    def _wait_cursor_back(self, call: str, exc: BaseException) -> bool:
        """Windows refused the cursor (``call``): on a locked PC (or the UAC /
        Ctrl+Alt+Del screen) wait for it to come back like a key press does,
        else pause a moment.  True: press once more."""
        if not _input_desktop_open():
            return bool(self._wait_unlocked(what="鼠标点击"))
        self.log_warning(
            f"Windows 这一下不让工具移动鼠标（{call} 出错 {exc.args[0]}），"
            f"等 {CURSOR_REFUSED_PAUSE_SECONDS:.0f} 秒再按一次。"
        )
        self.sleep(CURSOR_REFUSED_PAUSE_SECONDS)
        return True

    def operate_click(
        self,
        x: int | float | Box | list[Box] = -1,
        y=-1,
        restore_cursor=True,
        name=None,
        interval=-1,
        down_time=0.02,
        after_sleep=0,
        key="left",
        hcenter=False,
        vcenter=False,
        action_name=None,
    ) -> Any:
        action_name = action_name or "operate_click"
        spot = None
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            spot = (float(x), float(y))
            self._press_point = (round(spot[0], 3), round(spot[1], 3))
        if not self._check_action_interval(action_name, interval):
            return False
        self._wait_server_ring(str(name or action_name), again=self._pressed_here_before(spot))
        try:
            click_log = self._click_log_message(
                x,
                y,
                int(self.width),
                int(self.height),
                str(name or action_name),
            )
        except Exception:
            click_log = f"{name or action_name}: target={x!r},{y!r}"
        interaction = getattr(self.executor, "interaction", None)
        background_click = bool(
            interaction is not None
            and hasattr(interaction, "background_click_enabled")
            and interaction.background_click_enabled()
        )
        result = self.operate(
            lambda: self.click(
                x,
                y,
                name=name,
                interval=-1,
                move=True,
                down_time=down_time,
                after_sleep=0,
                key=key,
                hcenter=hcenter,
                vcenter=vcenter,
            ),
            block=not background_click,
            restore_cursor=restore_cursor and not background_click,
        )
        note, self._click_jitter_note = getattr(self, "_click_jitter_note", ""), ""
        self.info_set("鼠标点击", f"{click_log} {note}" if note else click_log)
        self._last_press = (spot, monotonic()) if spot is not None else None
        if note and not getattr(self, click_jitter.EXACT_ATTR, False):
            after_sleep = click_jitter.vary_after(after_sleep)
        self.sleep(after_sleep)
        return result

    def _ring_frame(self):
        """A new picture for the ring check without touching the task's own
        frame (ok's next_frame resets the scene), or None."""
        method = getattr(getattr(self, "executor", None), "method", None)
        get_frame = getattr(method, "get_frame", None)
        if not callable(get_frame):
            return None
        try:
            return get_frame()
        except Exception:
            reraise_if_stopping()
            return None

    def _pressed_here_before(self, spot) -> bool:
        """The press before this one was on the same spot a moment ago: the
        game most likely did not take it (server_wait.REPEAT_PRESS_SECONDS)."""
        last = getattr(self, "_last_press", None)
        if spot is None or last is None:
            return False
        soonest, latest = server_wait.REPEAT_PRESS_SECONDS
        return soonest <= monotonic() - last[1] <= latest and server_wait.same_spot(spot, last[0])

    def _wait_server_ring(self, label: str, again: bool = False) -> bool:
        """Before a click: while the game's server-wait ring shows, the game
        takes no click (YES-BD2 #138, src/utils/server_wait.py), so wait for
        it to go, WAIT_MAX_SECONDS at most (Leo 2026-12-19 「但也不能無限等
        下去吧」), then click anyway: the step's own checks and fallbacks
        decide what follows, and the log says why.  Esc is not pressed here:
        it closes the window on top but the ring stays (player log
        15:32:49, live 4K 2026-12-19).  True when the ring was still up."""
        frame = self._ring_frame()
        # Over a light card only its turning shows (YES-BD2 #171): looked for
        # after a wait that ran out and before pressing the same spot again
        # (``again``, #175), not before every click (0.5-0.75 s).
        faint = _ring_stuck_lately(self) or again
        if frame is None or not (server_wait.ring_shown(frame) or (faint and self._server_ring_up(quick=True))):
            return False
        # Real time: what it waits is given back to the steps (RingWatch).
        started, watch = time.monotonic(), _ring_watch(self)
        already_over = watch.over
        watch.look(frame, started)
        self.info_set("游戏转圈等服务器", f"{label}：等转圈消失再点")
        while True:
            self.sleep(server_wait.LOOK_EVERY_SECONDS)
            now = time.monotonic()
            waited = now - started
            frame = self._ring_frame()
            if frame is not None and watch.look(frame, now):
                _give_ring_time_back(self, now)
            if frame is None or not (server_wait.ring_shown(frame) or (faint and self._server_ring_up())):
                self.info_set("游戏转圈等服务器", f"{label}：转圈 {waited:.1f} 秒后消失")
                if waited >= 1.0:
                    self.log_info(f"{label}：游戏在转圈等服务器，等了 {waited:.1f} 秒才点。")
                return False
            over = watch.over and not already_over
            if over or waited >= _ring_wait_limit(self):
                note = server_wait.GIVE_UP_NOTE.format(seconds=max(waited, watch.total if over else 0.0))
                self._ring_stuck_at = monotonic()
                self.info_set("游戏转圈等服务器", f"{label}：{note}")
                if over:
                    _stop_on_stuck_ring(self, note)
                self.log_warning(f"{label}：{note}，照样点一下（转圈时游戏不理点击）。")
                return True

    def _note_server_ring(self, frame) -> None:
        """The server-wait ring on a picture the task took anyway: while it
        turns no step's time runs (Leo 2026-12-30 「10秒是有點太短」, a page
        wait gave up 10 s into it).  Nothing is waited for here.  Turned for
        WAIT_MAX_SECONDS over a page that stands still: stuck, with the
        network as the reason."""
        if problem_report.is_trigger(self):
            return  # looks beside a run: must not touch the run's clock
        now, watch = time.monotonic(), _ring_watch(self)
        was_up, was_over, turned = watch.up, watch.over, watch.total
        turning = watch.look(frame, now)
        if not turning:
            if was_up and not watch.up and turned >= 1.0 and not was_over:
                self.log_info(f"游戏刚才在转圈等服务器，等了 {turned:.0f} 秒（这段时间不算卡住）。")
            return
        if was_over:
            return
        _give_ring_time_back(self, now)
        if not was_up:
            self._ring_scene = StillTimer()
            self.info_set("游戏转圈等服务器", "正在等游戏的服务器，这段时间不算卡住")
        still = self._ring_scene.still_for(frame, now)
        if not watch.over or getattr(self, "_ring_waited_by_press", 0):
            return
        note = server_wait.GIVE_UP_NOTE.format(seconds=watch.total)
        self._ring_stuck_at = monotonic()
        self.info_set("游戏转圈等服务器", note)
        self.log_warning(f"{note}，不再等了。")
        if still >= STUCK_SECONDS:
            _stop_on_stuck_ring(self, note)

    def _server_ring_up(self, quick: bool = False) -> bool:
        """The server-wait ring is up, also over a light page where only its
        turning shows (up to 0.75 s of looking when it is not plain;
        ``quick``: 0.5 s when nothing there turns)."""
        patches = []
        for look in range(server_wait.TURN_LOOKS):
            if look:
                self.sleep(server_wait.LOOK_EVERY_SECONDS)
            frame = self._ring_frame()
            if frame is None:
                return False
            now = time.monotonic()
            if _ring_watch(self).look(frame, now):
                _give_ring_time_back(self, now)
            if server_wait.ring_shown(frame):
                return True
            patches.append(server_wait.ring_patch(frame))
            if quick and len(patches) == server_wait.QUICK_LOOKS and server_wait.nothing_turned(patches):
                return False
        return server_wait.turning(patches)

    def _wait_ring_after_press(self, label: str, confirmed: Callable[[], object]) -> str:
        """After a press that showed nothing yet: the game may be waiting for
        its server.  Then the result comes when the ring goes and a second
        press would be ignored (YES-BD2 #171: 通行证 全部获得 ×2, the ring up
        for 40 s): wait, WAIT_MAX_SECONDS at most, ending on ``confirmed``.
        "none" / "done" / "gone" / "stuck", see press_confirm."""
        if not self._server_ring_up():
            return "none"
        started, watch = time.monotonic(), _ring_watch(self)
        already_over = watch.over
        self.log_info(f"{label}：按了之后游戏在转圈等服务器，等它的结果，先不补按。")

        def answered() -> bool:
            self._ring_waited_by_press = getattr(self, "_ring_waited_by_press", 0) + 1
            try:
                return bool(confirmed())
            finally:
                self._ring_waited_by_press -= 1

        while True:
            if answered():
                return "done"
            waited = time.monotonic() - started
            if (watch.over and not already_over) or waited >= _ring_wait_limit(self):
                note = server_wait.GIVE_UP_NOTE.format(seconds=waited)
                self._ring_stuck_at = monotonic()
                self.info_set("游戏转圈等服务器", f"{label}：{note}")
                self.log_warning(f"{label}：{note}，转圈时游戏不理点击，不再按。")
                return "stuck"
            self.sleep(server_wait.LOOK_EVERY_SECONDS)
            if not self._server_ring_up():
                self.log_info(f"{label}：转圈 {time.monotonic() - started:.1f} 秒后消失。")
                return "gone"

    def press_and_confirm(
        self,
        label: str,
        press: Callable[[], object],
        confirmed: Callable[[], object],
        patient: bool = True,
        **options,
    ) -> PressOutcome:
        """Press and count it only once the screen shows it worked.

        See ``src.utils.press_confirm``: one more press after 1.5 s while the
        screen from before is still shown (``still_before``), never for
        presses that can spend something (``retries=0``).

        Not confirmed: a known popup that swallowed the press (the 公告 list,
        a season reward overlay) is closed and the press made once more,
        only while the screen from before is still shown.

        The game still waiting for its server: waited out first
        (``_wait_ring_after_press``); reason SERVER_WAIT when it never ends.

        Still no answer and the screen as it was: looked at for PATIENCE_SECONDS
        in all (``keep_looking``; ``eager=True`` presses again on the way, see
        press_confirm).  ``patient=False`` where waiting on is no use: the
        caller has another way out (Esc), or "nothing changed" is an answer
        (MAX already at its most, a locked row).
        """
        since = monotonic()
        ring = getattr(self, "_wait_ring_after_press", None)
        if callable(ring):
            options.setdefault("waiting", lambda done: ring(label, done))
        outcome = _press_and_confirm(
            label,
            press,
            confirmed,
            sleep=self.sleep,
            log=self.log_info,
            **options,
        )
        still_before = options.get("still_before")
        if outcome or still_before is None or options.get("retries", 1) <= 0:
            return outcome
        if outcome.reason == SERVER_WAIT:
            return outcome
        if not self.close_known_popup(label, info_only=True):
            if not patient or outcome.reason != "not-confirmed":
                return outcome
            hold = getattr(self, "_hold_guard", None)
            if callable(hold):
                hold(PATIENCE_SECONDS)
            more = {key: options[key] for key in ("poll", "waiting", "eager") if key in options}
            with resting(self):
                return keep_looking(
                    label,
                    press,
                    confirmed,
                    still_before,
                    outcome,
                    since=since,
                    sleep=self.sleep,
                    log=self.log_info,
                    **more,
                )
        if confirmed():
            return PressOutcome(True, outcome.presses, "late")
        if not still_before():
            return outcome
        self.log_info(f"{label}：关掉挡住的弹窗后再按一次。")
        again = _press_and_confirm(
            label,
            press,
            confirmed,
            sleep=self.sleep,
            log=self.log_info,
            **{**options, "retries": 0},
        )
        reason = "confirmed-after-retry" if again else again.reason
        return PressOutcome(again.confirmed, outcome.presses + again.presses, reason)

    def look_again(
        self,
        look: Callable[[], object],
        label: str = "",
        grace: float = SLOW_PC_GRACE_SECONDS,
        popups: bool = True,
    ):
        """``look()`` on fresh frames until it finds something, for ``grace`` s.

        Slow PCs draw late (Leo 2026-10-10 「都可以適當加個1~2秒等看看」「但不要
        有已經判斷到 又空等的情況」): a read that finds nothing is looked at
        again before it counts as absent, and a read that finds something
        returns at once.  ``look`` must take its own new frame each call.
        Still nothing: a known popup covering the page is closed
        (``close_known_popup``) and the page looked at once more.
        Returns the first truthy result, else the last (falsy) one.
        """
        from src.utils import mouse_guard

        given = mouse_guard.waited_total()
        result = look()
        waited = 0.0
        while not result and waited < grace:
            step = min(LOOK_AGAIN_POLL_SECONDS, grace - waited)
            self.sleep(step)
            waited += step
            result = look()
            now_given = mouse_guard.waited_total()
            if now_given > given:  # the game waited for its server meanwhile: no look counted
                given, waited = now_given, waited - step
        if result:
            return result
        if label:
            self.log_info(f"{label}：多看了 {grace:g} 秒仍没看到")
        if popups and self.close_known_popup(label or "多看一次"):
            # A popup covered the page (赛季奖励, 获得道具...): closed, look again.
            result = self.look_again(look, label, grace, popups=False)
        return result

    def _loading_words_on(self, frame) -> str:
        """The loading ring's percent or loading/connecting word the frame
        shows, "" when none (one OCR)."""
        try:
            boxes = list(self.ocr(frame=frame, name="卡住前看载入字样", reread=False) or [])
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            return ""
        error = known_popups.server_error(boxes)
        if error is not None:
            # A notice over a loading screen waits for a press, whatever the
            # ring beside it says (Leo's 4K 2027-01-02: 「0%」 for 95 s).
            if error.disconnected and getattr(self, "_notice_look", None) and not getattr(self, "_notice_looks_off", 0):
                relogin_guard.note(error)
                raise ConnectionLost(known_popups.server_error_note(error))
            return ""
        height, width = frame.shape[:2]
        sign = loading_sign(boxes, width, height)
        if sign:
            return sign
        # The ring's percent is often too small for a whole-frame read
        # (frozen_screen.LOADING_RING_ROI): read the ring by itself too.
        try:
            ring = list(self.ocr(frame=ring_crop(frame), name="卡住前看载入圈", reread=False) or [])
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            return ""
        return ring_percent(ring)

    def press_dismiss(self, x: float, y: float, after_sleep: float = 1.0, label: str = "") -> bool:
        """Press a popup's closing spot (relative x, y).  False, without a
        press, when a closing press hit the same spot moments ago: the popup
        read now may be that one fading out (DISMISS_REPRESS_SECONDS)."""
        now = time.monotonic()
        last = getattr(self, "_last_dismiss", None)
        if (
            last is not None
            and now - last[2] < DISMISS_REPRESS_SECONDS
            and abs(x - last[0]) <= DISMISS_SAME_SPOT
            and abs(y - last[1]) <= DISMISS_SAME_SPOT
        ):
            self.info_set("关闭弹窗", f"{label or '弹窗'}刚按过同一处，等它关完再看")
            self.sleep(max(0.0, DISMISS_REPRESS_SECONDS - (now - last[2])))
            return False
        self.operate_click(x, y, after_sleep=after_sleep)
        self._last_dismiss = (x, y, time.monotonic())
        return True

    def close_known_popup(self, label: str = "", *, info_only: bool = False) -> bool:
        """Close a popup that covers the page with its harmless press
        (src/utils/known_popups; never 取消 mid-task, never a spend).  True
        when one was pressed."""
        try:
            frame = self.capture_frame()
            if frame is None:
                return False
            boxes = list(self.ocr(frame=frame, name="共用弹窗", reread=False) or [])
        except (TaskDisabledException, FinishedException, ConnectionLost):
            raise
        except Exception as exc:  # a popup look must never break the step
            self.log_info(f"{label}：查看弹窗失败：{exc}")
            return False
        press = known_popups.pick(boxes)
        if info_only and press is not None and not press.stray and press.label in (
            known_popups.CLOSE_TEXT,
            known_popups.CANCEL_TEXT,
        ):
            press = None
        if press is not None and press.key == known_popups.NOTICE_BLANK_KEY:
            return self.close_notice_list(label)
        center = self._ocr_box_center(press.box) if press is not None else None
        if center is None:
            return False
        height, width = frame.shape[:2]
        if not self.press_dismiss(center[0] / width, center[1] / height, 1.0, press.label):  # 不用确认：调用方接着重看页面，弹窗还在会再关
            return False  # 刚按过：调用方接着重看页面
        self.log_info(f"{label}：画面被弹窗挡住，点击「{press.label}」关闭后再看。")
        return True

    def close_notice_list(self, label: str = "") -> bool:
        """The game's 公告 list is on screen (known_popups.is_notice_list): tap
        the blank spot beside it, the way every login notice closes.  Still
        open after NOTICE_LIST_TAPS_BEFORE_ESC taps: one Esc, then taps again
        (back and forth).  True when something was pressed."""
        now = time.monotonic()
        taps = [
            at
            for at in getattr(self, "_notice_list_taps", ())
            if now - at < POPUP_PRESS_UNANSWERED_SECONDS
        ]
        if len(taps) >= NOTICE_LIST_TAPS_BEFORE_ESC:
            self._notice_list_taps = []
            self.log_info(
                f"{label}：点了公告旁边空白处公告列表还在，这次按一次 Esc。"
            )
            return bool(self.tap_escape(after_sleep=1.0))
        x, y = HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT
        self.log_info(f"{label}：画面被公告列表挡住，点公告旁边空白处关闭后再看。")
        self._sleep_after_recognition()
        self.operate_click(x, y, after_sleep=1.0)  # 不用确认：公告旁边空白处，调用方接着重看
        self._notice_list_taps = taps + [time.monotonic()]
        return True

    def close_popup_or_tap_blank(self, label: str, tap_blank: Callable[[], None]) -> str:
        """A popup over 主页: its own harmless press (close_known_popup), else
        ``tap_blank`` (the blank spot beside every popup).  "popup" or "blank".

        A popup press that did not close it is never made twice in a row: the
        next call taps the blank spot instead, then the popup press gets its
        turn again.  Player reports 2026-11-23 (v0.4.12): 自动登录 stayed on
        「清理公告」, the popup's own press repeated without end and the blank
        spot beside it was never tapped."""
        now = time.monotonic()
        pressed_at = getattr(self, "_popup_pressed_at", None)
        unanswered = pressed_at is not None and now - pressed_at < POPUP_PRESS_UNANSWERED_SECONDS
        self._popup_pressed_at = None
        if not unanswered and self.close_known_popup(label):
            self._popup_pressed_at = time.monotonic()
            return "popup"
        if unanswered:
            self.log_info(f"{label}：上一下按了弹窗自己的关法，弹窗还挡着，这次改点旁边空白处。")
        tap_blank()
        return "blank"

    # Only 每周跑图 runs away from a battle (Leo 2026-10-23 「撞怪逃跑這個機制
    # 只能在跑圖的時候」「其他都不要亂用」): elsewhere a battle is the task's
    # own (活动每日战斗's auto battle got Esc, which ends the game's auto).
    # 每周偷窃 walks the same maps and runs away too (Leo 2026-12-22, #169).
    FIELD_BATTLE_ESCAPE = False

    def leave_field_battle(self, label: str, boxes=None) -> str:
        """A field battle on screen (src/utils/field_battle): run away from
        it, or press 「离开」 (lost: 「返回」) on its result.  "none" (no battle here, or a task
        that never runs away), "left" (back on the field) or why it could not
        be left.

        Leo 2026-10-22 「判定進戰鬥 就直接按esc 1秒按一下 最多按4下 看到有逃跑就
        不按」 (with auto battle on, the first Esc ends it, the next opens the
        menu)."""
        if not getattr(self, "FIELD_BATTLE_ESCAPE", False):
            return "none"
        # Set when the battle had already ended (its result's 「离开」 was
        # pressed): nothing was run from, the monster is gone.
        self.field_battle_ended_by_result = False
        if boxes is None:
            boxes = self._battle_boxes()
        button = field_battle.end_button(boxes)
        if button is not None:
            self.field_battle_ended_by_result = True
            return self._press_battle_leave(label, button)
        if field_battle.flee_confirm_button(boxes) is not None:
            # The run-away dialog already open (a press before this look).
            self.log_info(f"{label}：逃跑确认框开着，按「逃跑」。")
            return self._confirm_flee(label, boxes)
        if not field_battle.battle_shown(boxes):
            return "none"
        if field_battle.pause_menu(boxes):
            # The menu already open (an Esc pressed for another reason met
            # the battle, player summary v0.4.19 2026-11-27): its 逃跑 now.
            self.log_info(f"{label}：战斗的暂停选单开着，直接按「逃跑」。")
        else:
            self.log_info(f"{label}：撞到怪进了战斗，按 Esc 叫出选单逃跑。")
        self.info_set("野外战斗", "逃跑")
        menu = boxes
        esc_sent = True
        for _press in range(field_battle.ESC_PRESSES_MAX):
            if field_battle.flee_button(menu) is not None or field_battle.end_button(menu) is not None:
                break
            if not self.tap_escape(after_sleep=field_battle.ESC_EVERY_SECONDS):
                esc_sent = False
                break
            menu = self._battle_boxes()
        paused_by_mouse = False
        if (
            field_battle.flee_button(menu) is None
            and field_battle.end_button(menu) is None
            and (not esc_sent or field_battle.in_battle(menu))
        ):
            # Esc needs the game in front, a mouse press does not (player
            # summary v0.3.20 2026-11-17: the run sat on a battle and every
            # later item of the daily was skipped).  The pause button opens
            # the same menu; pressed only while the battle itself still
            # shows (never over an open menu).
            why = "Esc 没有送到游戏（游戏窗口不在最前面）" if not esc_sent else "Esc 没叫出选单"
            self.log_info(f"{label}：{why}，改用鼠标点右上角的暂停键。")
            self.operate_click(*field_battle.PAUSE_RELATIVE_POINT, after_sleep=field_battle.ESC_EVERY_SECONDS * 1.5)  # 不用确认：下面读选单，没有「逃跑」就照原来报原因
            paused_by_mouse = True
            menu = self._battle_boxes()
        button = field_battle.end_button(menu)
        if button is not None:  # it ended while we pressed
            return self._press_battle_leave(label, button)
        flee = field_battle.flee_button(menu)
        if flee is None:
            seen = "、".join(str(getattr(box, "name", "")) for box in menu[:8]) or "没读到字"
            pressed = (
                f"按了{field_battle.ESC_PRESSES_MAX}次 Esc" if esc_sent else "Esc 送不到游戏（游戏窗口不在最前面）"
            )
            if paused_by_mouse:
                pressed += "，也点了右上角暂停键"
            return f"{pressed}，都没看到「逃跑」（读到：{seen}）"
        self._click_battle_box(flee, after_sleep=1.5)  # 不用确认：_confirm_flee 没见确认框会再点逃跑
        return self._confirm_flee(label, self._battle_boxes())

    def field_battle_on_screen(self) -> bool:
        """每周跑图 only: a field battle shows in any of its states (fought,
        its 暂停 menu or run-away dialog open, its result).  Asked before an
        Esc meant for "another page": in a battle Esc opens the 暂停 menu
        (player summary v0.4.19 2026-11-27, 第14章战斗区域2)."""
        if not getattr(self, "FIELD_BATTLE_ESCAPE", False):
            return False
        return field_battle.battle_shown(self._battle_boxes())

    def _confirm_flee(self, label: str, boxes) -> str:
        """After 「逃跑」: press the dialog's 逃跑 and wait for the map.

        A press the game dropped (the dialog, or the menu's 逃跑, still there
        FLEE_REPRESS_SECONDS later) is pressed once more; both are harmless
        (Leo 2026-11-02 「說了10次以上」)."""
        end_at = monotonic() + STUCK_SECONDS
        confirms = 0
        flee_repressed = False
        last_press = monotonic()
        while True:
            confirm = field_battle.flee_confirm_button(boxes)
            waited = monotonic() - last_press >= FLEE_REPRESS_SECONDS
            if confirm is not None and (confirms == 0 or (confirms < 2 and waited)):
                confirms += 1
                last_press = monotonic()
                again = "还在，再" if confirms > 1 else ""
                self.log_info(f"{label}：逃跑确认框{again}按「{getattr(confirm, 'name', '')}」。")
                self._click_battle_box(confirm, after_sleep=1.5)  # 不用确认：确认框还在会再按一次
                boxes = self._battle_boxes()
                continue
            if not field_battle.in_battle(boxes) and field_battle.flee_button(boxes) is None:
                self.log_info(f"{label}：已逃跑，回到地图继续。")
                return "left"
            flee = field_battle.flee_button(boxes)
            if confirm is None and flee is not None and not flee_repressed and waited:
                flee_repressed = True
                last_press = monotonic()
                self.log_info(f"{label}：点了「逃跑」没出确认框，再点一次。")
                self._click_battle_box(flee, after_sleep=1.5)  # 不用确认：只补这一次
                boxes = self._battle_boxes()
                continue
            if monotonic() >= end_at:
                return f"按了「逃跑」{STUCK_SECONDS:.0f}秒还在战斗画面"
            self.sleep(0.5)
            boxes = self._battle_boxes()

    def _battle_boxes(self):
        return list(self.ocr(frame=self.capture_frame(), name="野外战斗", reread=False) or [])

    def _click_battle_box(self, box, after_sleep: float) -> bool:
        center = self._ocr_box_center(box)
        if center is None:
            return False
        frame = self.capture_frame()
        height, width = frame.shape[:2]
        with click_jitter.area(self, click_jitter.relative_box(box, width, height)):
            self.operate_click(center[0] / width, center[1] / height, after_sleep=after_sleep)  # 不用确认：调用方接着看画面
        return True

    def _press_battle_leave(self, label: str, button) -> str:  # 会补点：离开还在再按一次
        word = "返回" if "返回" in str(getattr(button, "name", "")) else "离开"
        self.log_info(f"{label}：野外战斗已结束，点击「{word}」回到地图。")
        if not self._click_battle_box(button, after_sleep=2.0):  # 不用确认：下面看离开还在不在
            return f"战斗结算的「{word}」位置读不到"
        still = {"button": None}

        def gone() -> bool:
            still["button"] = field_battle.end_button(self._battle_boxes())
            return still["button"] is None

        if wait_for(gone, SLOW_PC_GRACE_SECONDS, sleep=self.sleep, poll=0.5):
            return "left"
        self.log_info(f"{label}：点了「{word}」结算还在，再点一次。")
        if not self._click_battle_box(still["button"], after_sleep=2.0):  # 不用确认：只补这一次，下面再看
            return f"战斗结算的「{word}」位置读不到"
        if wait_for(gone, SLOW_PC_GRACE_SECONDS, sleep=self.sleep, poll=0.5):
            return "left"
        return f"点了两次「{word}」，战斗结算还在"

    def _close_popup_in_wait(self) -> bool:
        """A page wait (wait_limits.load_wait) that has not seen its page:
        close a popup covering it.  Info popups only (never 关闭/取消, which
        could belong to a dialog the step opened itself)."""
        if getattr(self, "_closing_popup_in_wait", False):
            return False
        self._closing_popup_in_wait = True
        try:
            return self.close_known_popup(getattr(self, "name", "") or "等待页面", info_only=True)
        finally:
            self._closing_popup_in_wait = False

    @staticmethod
    def _click_log_message(x, y, width: int, height: int, action_name: str) -> str:
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            if 0 < x < 1 or 0 < y < 1:
                client_x = int(width * x)
                client_y = int(height * y)
                return (
                    f"{action_name}: client=({client_x},{client_y}), "
                    f"relative=({float(x):.6f},{float(y):.6f})"
                )
            return f"{action_name}: client=({int(x)},{int(y)})"

        if isinstance(x, Box):
            return f"{action_name}: box={x.name or '-'} {x.box}"
        if isinstance(x, list):
            return f"{action_name}: boxes={len(x)}"
        return f"{action_name}: target={x!r},{y!r}"

    def drag_client(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration: float = 0.7,
        after_sleep: float = 0.0,
    ) -> bool:
        """Drag with the real mouse, only onto the game in the foreground.

        The drag presses the user's real left button, so it is only pressed
        when the game is the foreground window and the start point is on it;
        otherwise it could drag in another program.  Then the drag is posted
        to the game window instead (:meth:`_post_drag`, the way clicks reach a
        game behind other windows).  False only when neither could be made;
        :attr:`drag_refused_why` then says what kept the game from the front.

        Player v0.3.20 2026-11-17 (2560x1440 at 150%, no clone): every sale
        drag was refused while clicks went on, each 卖 failed, went home and
        came back the same, so 单独运行 每日跑商 went round for 23 minutes and
        the report never said which window was in the way.
        """

        dragged = []
        refused: list[str] = []

        def action():
            import win32api
            import win32con

            if not self._bring_game_to_foreground():
                refused.append(
                    "游戏窗口没能换到最前面"
                    + (f"（{why}）" if (why := getattr(self, "_foreground_why", "")) else "")
                )
                return
            interaction = getattr(self.executor, "interaction", None)
            if interaction is not None and hasattr(interaction, "force_activate"):
                interaction.force_activate()
            elif interaction is not None and hasattr(interaction, "try_activate"):
                interaction.try_activate()
            capture = getattr(interaction, "capture", None)

            def to_screen(point: tuple[int, int]) -> tuple[int, int]:
                if capture is not None and hasattr(capture, "get_abs_cords"):
                    return capture.get_abs_cords(point[0], point[1])
                return point

            start_abs = to_screen(start)
            end_abs = to_screen(end)
            if not self._point_on_game(start_abs):
                refused.append(
                    f"游戏画面被{_window_at_words(start_abs)}盖住（屏幕位置 {start_abs[0]},{start_abs[1]}）"
                )
                return
            dragged.append(True)
            steps = max(6, round(duration / 0.03))
            win32api.SetCursorPos(start_abs)
            time.sleep(0.03)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            try:
                for index in range(1, steps + 1):
                    ratio = index / steps
                    x = round(start_abs[0] + (end_abs[0] - start_abs[0]) * ratio)
                    y = round(start_abs[1] + (end_abs[1] - start_abs[1]) * ratio)
                    win32api.SetCursorPos((x, y))
                    time.sleep(duration / steps)
            finally:
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

        from src.utils import game_status_bar

        # A real press: the in-game status bar's buttons let it through.
        with game_status_bar.hold_clicks():
            self.operate(_front_given_back(self, action, pin=False), block=True, restore_cursor=True)
        if not dragged:
            why = refused[0] if refused else "游戏窗口不在最前面或被其他窗口盖住"
            if self._post_drag(start, end, duration):
                self.drag_refused_why = ""
                self.info_set("拖动", f"后台拖动（{why}）")
                if why != getattr(self, "_post_drag_logged", ""):
                    # Once per cause, so a report says what was in front.
                    self._post_drag_logged = why
                    self.log_info(f"拖动：{why}，不用真滑鼠，改用后台方式拖动。")
                self.sleep(after_sleep)
                return True
            self.drag_refused_why = why
            self.info_set("拖动", f"未拖动：{why}")
            self.log_warning(
                f"没法拖动：{why}。已停止拖动，避免操作到其他窗口。"
                "运行需要拖动的任务时请让游戏留在最前面，不要被其他窗口盖住。"
            )
            return False
        self.drag_refused_why = ""
        self.sleep(after_sleep)
        return True

    def _post_drag(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration: float,
        right_clicks: int = 0,
        before_drop=None,
        stay: bool = False,
    ) -> bool:
        """The drag posted to the game window (``BD2Interaction.post_swipe``),
        no real button: it can only reach the game, wherever the game sits.
        False when there is no such way or the game is minimized."""

        interaction = getattr(self.executor, "interaction", None)
        swipe = getattr(interaction, "post_swipe", None)
        if swipe is None:
            return False
        handles = self._game_window_handles()
        if not handles:
            return False
        try:
            import win32gui

            if any(win32gui.IsIconic(handle) for handle in handles):
                return False  # nothing to drag on a minimized game
        except Exception:
            pass
        try:
            swipe(
                int(start[0]),
                int(start[1]),
                int(end[0]),
                int(end[1]),
                duration=max(0.2, float(duration)),
                **({"right_clicks": right_clicks} if right_clicks else {}),
                **({"before_drop": before_drop} if before_drop else {}),
                **({"stay": True} if stay else {}),
            )
        except Exception as exc:
            self.log_info(f"后台拖动没做成：{exc!r}")
            return False
        return True

    def no_redo(self, why: str) -> None:
        """This run failed for a reason going home and doing it again would
        meet the same way (a window kept in front of the game): the redo
        from 主页, here and in the task's own phases, is not made, and
        ``why`` is the run's reason on the report."""

        self._no_redo_why = str(why)
        if not str(getattr(self, "_why", "") or ""):
            self._why = str(why)

    def wheel_client_real(
        self,
        relative_point: tuple[float, float],
        notches: int,
        interval: float = 0.12,
        after_sleep: float = 0.0,
    ) -> bool:
        """Turn the real mouse wheel over a relative client point.

        塔洛斯战术教材's top-down zoom ignores the posted WM_MOUSEWHEEL that
        scroll_client sends (4K PC clone 2026-10-31: six posted notches left
        the grid at 1.21 and no 「N%」 bar showed; one real notch turned it at
        once).  Like drag_client, only onto the game in the foreground; the
        cursor goes back afterwards and the takeover monitor ignores it
        (injected input).  False when nothing was turned.
        """

        turned = []
        frame = self.capture_frame()
        height, width = frame.shape[:2]
        x = round(max(0.0, min(1.0, relative_point[0])) * width)
        y = round(max(0.0, min(1.0, relative_point[1])) * height)

        def action():
            import win32api
            import win32con

            if not self._bring_game_to_foreground():
                return
            interaction = getattr(self.executor, "interaction", None)
            if interaction is not None and hasattr(interaction, "force_activate"):
                interaction.force_activate()
            elif interaction is not None and hasattr(interaction, "try_activate"):
                interaction.try_activate()
            capture = getattr(interaction, "capture", None)
            if capture is None or not hasattr(capture, "get_abs_cords"):
                return
            point = capture.get_abs_cords(x, y)
            if not self._point_on_game(point):
                return
            win32api.SetCursorPos(point)
            time.sleep(SCROLL_POINTER_SETTLE_SECONDS)
            delta = win32con.WHEEL_DELTA if notches > 0 else -win32con.WHEEL_DELTA
            for index in range(abs(int(notches))):
                win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
                turned.append(True)
                if index + 1 < abs(int(notches)):
                    time.sleep(max(0.0, float(interval)))
            time.sleep(SCROLL_POINTER_SETTLE_SECONDS)

        self.operate(_front_given_back(self, action, pin=False), block=True, restore_cursor=True)
        if turned:
            self.sleep(after_sleep)
        return bool(turned)

    def _point_on_game(self, point: tuple[int, int]) -> bool:
        """The top-level window under a screen point is the game."""

        import win32gui

        handles = self._game_window_handles()
        try:
            from src.utils import game_status_bar

            # Through the in-game status bar: it never counts as covering.
            hwnd = game_status_bar.window_at(tuple(int(value) for value in point))
            root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT
        except Exception:
            return False
        if hwnd in handles or root in handles:
            return True
        # Another window of the game's own program (not the one the tool
        # captures) is still the game: the drag cannot land in another
        # program there.
        try:
            import win32process

            ours = {win32process.GetWindowThreadProcessId(handle)[1] for handle in handles}
            return bool(root) and win32process.GetWindowThreadProcessId(root)[1] in ours
        except Exception:
            return False

    def _game_window_handles(self) -> set[int]:
        interaction = getattr(self.executor, "interaction", None)
        window = getattr(interaction, "hwnd_window", None)
        handles = {getattr(window, "hwnd", None), getattr(window, "top_hwnd", None)}
        handles.update(info[0] for info in (getattr(window, "hwnds", None) or []) if info)
        return {handle for handle in handles if handle}

    def say_why_presses_did_nothing(
        self, label: str, relative_point: tuple[float, float] | None = None
    ) -> str:
        """Log, once per run and cause, what Windows says about the game when
        presses and Esc all left the screen as it was: is the game answering
        (Windows' 「没有响应」), is it in front, and is the pressed spot on a
        screen and not under another window.  A player's 问题摘要 then says
        why on its own (player v0.4.6 2026-11-20: 41 minutes on the 跑商 出售
        page, the back press, 补按 and Esc ignored, no reason in the report).
        Returns the line ("" when nothing could be asked, e.g. not Windows)."""

        facts = _game_input_facts(self, relative_point)
        if not facts:
            return ""
        line = f"{label}、补按和 Esc 都没反应，Windows 那边看到：{'；'.join(facts)}。"
        logged = getattr(self, "_presses_did_nothing_logged", None)
        if logged is None:
            logged = set()
            self._presses_did_nothing_logged = logged
        if line not in logged:
            logged.add(line)
            self.log_warning(line)
        return line

    def game_input_facts_words(self, relative_point: tuple[float, float] | None = None) -> str:
        """What Windows says about the game taking input, one line ("" when
        nothing could be asked), for a stop reason of its own."""
        return "；".join(_game_input_facts(self, relative_point))

    def real_mouse_click(self, relative_point: tuple[float, float], label: str) -> bool:
        """Press a harmless button (a back) with the real mouse, once, after
        the posted clicks, their 补按 and Esc all left the screen as it was.

        Clicks normally reach the game as posted messages (they work with
        the game behind other windows).  After a remote stream ends the game
        may take none of them while the player's own mouse still works
        (player v0.4.26 2026-12-02, 简中, 1920x1080 at 125%: 跑商's shop
        back, 补按 and Esc ignored, 「我远程串流退出串流之后就会有问题」).
        A real press goes the player's own way: keys and buttons Windows
        still holds from the stream are let go first, the game is brought to
        the front, and the point must show the game (nothing over it).
        The cursor goes back where it was.  False when it was not pressed."""

        pressed: list[tuple[int, int]] = []
        refused: list[str] = []
        released: list[tuple[int, str, int]] = []

        def action():
            import win32api
            import win32con

            released.extend(_release_held_inputs())
            if not self._bring_game_to_foreground():
                why = getattr(self, "_foreground_why", "")
                refused.append("游戏窗口没能换到最前面" + (f"（{why}）" if why else ""))
                return
            interaction = getattr(self.executor, "interaction", None)
            capture = getattr(interaction, "capture", None)
            x = round(float(relative_point[0]) * int(self.width))
            y = round(float(relative_point[1]) * int(self.height))
            point = tuple(int(value) for value in capture.get_abs_cords(x, y))
            if not self._point_on_game(point):
                refused.append(f"要点的地方被{_window_at_words(point)}盖住（屏幕 {point[0]},{point[1]}）")
                return
            win32api.SetCursorPos(point)
            time.sleep(0.03)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            try:
                time.sleep(REAL_CLICK_DOWN_SECONDS)
            finally:
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.05)
            pressed.append(point)

        from src.utils import game_status_bar

        # A real press: the in-game status bar's buttons let it through.
        with game_status_bar.hold_clicks():
            self.operate(_front_given_back(self, action, pin=False), block=True, restore_cursor=True)
        if released:
            self.log_info(
                f"{label}：Windows 认为 {_held_words(released)} 还按着"
                "（串流或远程断开时可能没放开），已放开。"
            )
        if not pressed:
            self.log_info(f"{label}：没用真鼠标点：{refused[0] if refused else '看不到游戏窗口'}。")
            return False
        self.log_info(
            f"{label}：送给游戏的点击、补按和 Esc 都没反应，改用真鼠标点一下"
            "（串流或远程结束后游戏可能只认真鼠标）。"
        )
        self.info_set("鼠标点击", f"{label}：真鼠标 {pressed[0][0]},{pressed[0][1]}")
        return True

    def _game_in_foreground(self) -> bool:
        import win32gui

        return win32gui.GetForegroundWindow() in self._game_window_handles()

    def _bring_game_to_foreground(self) -> bool:
        """Keys only reach the foreground window: make sure it is the game.

        Clicks are posted to the game window and never raise it, so the game
        can sit behind another window (live 2026-09-26: 25 D presses went
        elsewhere while the user typed in another app).  Windows may refuse
        SetForegroundWindow while the user is active in another program.
        """
        import win32gui

        self._foreground_why = ""
        if self._game_in_foreground():
            return True
        interaction = getattr(self.executor, "interaction", None)
        window = getattr(interaction, "hwnd_window", None)
        target = getattr(window, "top_hwnd", None) or getattr(window, "hwnd", None)
        if not target:
            return False
        if not _input_desktop_open():
            self._foreground_why = _what_is_in_front()
            return False
        for attempt in range(FOREGROUND_ATTEMPTS):
            try:
                if attempt == 0:
                    win32gui.SetForegroundWindow(target)
                else:
                    way = _set_foreground_attached(target)
                    if way in FOREGROUND_WAY_WORDS and way != getattr(self, "_foreground_way_logged", ""):
                        self._foreground_way_logged = way
                        self.log_info(
                            f"游戏窗口被 Windows 挡着不让换到前面，{FOREGROUND_WAY_WORDS[way]}才换到前面。"
                        )
            except Exception:
                pass
            time.sleep(0.4)
            if self._game_in_foreground():
                return True
        self._foreground_why = _what_is_in_front()
        return False

    def hold_key(
        self, key: str, seconds: float, after_sleep: float = 0.0, until: Callable[[], object] | None = None
    ) -> bool:
        """Hold one movement key (w/a/s/d) with the game in the foreground.
        ``until``: looked at while walking, a truthy answer stops at once.

        Exception to the project's mouse-only rule, approved by the user for
        WASD movement (click-to-move off): the PC client read these reliably
        in live tests on 2026-09-26.  Only used where a task opts in.  Nothing
        is sent unless the game is the foreground window (returns False), so
        a key can never land in another program.
        """
        codes = {"w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44}
        sent = self._send_game_key(codes[key], seconds, until=until) if until else self._send_game_key(codes[key], seconds)
        if not sent:
            self.info_set("按键移动", f"{key} 未发送：游戏窗口不在最前面")
            self.log_warning(
                "游戏窗口不在最前面，已停止键盘移动，避免按键打到其他窗口。"
                "运行需要走位的任务时请不要操作其他窗口。"
            )
            return False
        self.info_set("按键移动", f"{key} {seconds:.2f}s")
        self.sleep(after_sleep)
        return True

    def hold_keys(self, steps, after_sleep: float = 0.0) -> bool:
        """Hold movement keys together, each for its own time (W+D walks
        diagonally; Leo 11-18).  One step goes through hold_key."""
        steps = tuple(steps)
        if len(steps) == 1:
            return self.hold_key(steps[0].key, steps[0].seconds, after_sleep=after_sleep)
        codes = {"w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44}
        text = "+".join(f"{step.key}{step.seconds:.2f}" for step in steps)
        if not self._send_game_keys([(codes[step.key], step.seconds) for step in steps]):
            self.info_set("按键移动", f"{text} 未发送：游戏窗口不在最前面")
            self.log_warning(
                "游戏窗口不在最前面，已停止键盘移动，避免按键打到其他窗口。"
                "运行需要走位的任务时请不要操作其他窗口。"
            )
            return False
        self.info_set("按键移动", f"{text}s")
        self.sleep(after_sleep)
        return True

    def _send_game_keys(self, presses) -> bool:
        """Press every (code, seconds) at once and let each go after its own
        time, with the game in the foreground (see _send_game_key)."""
        self._wait_unlocked()
        presses = sorted(((code, max(0.0, float(seconds))) for code, seconds in presses), key=lambda p: p[1])
        sent = []

        def action():
            import win32api
            import win32con

            for _round in range(KEY_FRONT_ROUNDS):  # 不是重试点击：按键途中游戏被换下去才再按一次
                if _round:
                    self._wait_player_mouse()  # the player clicked their window meanwhile: never snatch it back
                if not self._bring_game_to_foreground():
                    return
                scans = {code: win32api.MapVirtualKey(code, 0) for code, _seconds in presses}
                down = []
                try:
                    for code, _seconds in presses:
                        win32api.keybd_event(code, scans[code], 0, 0)
                        down.append(code)
                    elapsed = 0.0
                    for code, seconds in presses:
                        time.sleep(max(0.0, seconds - elapsed))
                        elapsed = seconds
                        win32api.keybd_event(code, scans[code], win32con.KEYEVENTF_KEYUP, 0)
                        down.remove(code)
                    held = self._game_in_foreground()
                finally:
                    for code in down:
                        win32api.keybd_event(code, scans[code], win32con.KEYEVENTF_KEYUP, 0)
                if held:
                    sent.append(True)
                    return
                self.log_info("按键途中游戏窗口被换到后面，这一下可能没收到，重新按一次。")
            sent.append(True)

        # Keys only: the player's mouse is never held and the cursor never
        # put back (player 2026-12-08 v0.5.31 每周偷窃: 「人物在移动的时候
        # 我的鼠标会卡住」, each 0.3 s walk step held it; 推剧情 keys never did).
        self.operate(_front_given_back(self, action, pin=True), **KEY_PRESS_OPERATE)
        return bool(sent)

    def tap_key(self, key: str, after_sleep: float = 0.0) -> bool:
        """Tap one of the game's own shortcut keys (one letter, as the game
        shows it under a button, e.g. H 主页 / P 卡带) as the fallback when a
        mouse press or a read failed (Leo 2026-10-11 「不可以說認不到辨識不到就
        卡住 你可以用快捷鍵」).  Sent only with the game in the foreground."""
        letter = key.strip().upper()
        function = re.fullmatch(r"F([1-9]|1[0-2])", letter)
        if function:
            # F1-F12, as the game shows them under field buttons (F2 商店).
            code = 0x6F + int(function.group(1))
        elif len(letter) == 1 and letter.isalnum():
            code = ord(letter)
        else:
            raise ValueError(f"not a single shortcut key: {key!r}")
        if not self._send_game_key(code, KEY_TAP_SECONDS):
            self.info_set("快捷键", f"{letter} 未发送：游戏窗口不在最前面")
            self.log_warning(f"游戏窗口不在最前面，快捷键 {letter} 没有发送。")
            return False
        self.info_set("快捷键", letter)
        self.sleep(after_sleep)
        return True

    def release_move_keys(self, after_sleep: float = 0.0) -> bool:
        """Tap each movement key (WASD and the arrows) once, so one the game
        still holds as pressed is let go.  A movement key the game holds keeps
        the field's top-right 主页/H and bottom P/Q row hidden and H does
        nothing, even with the character blocked and standing still; one tap
        of that key brings them back (4K live test 2026-11-04,
        tmp/square-hud-1104).  The character may take a step."""
        sent = False
        for code in MOVE_KEY_CODES:
            sent = self._send_game_key(code, KEY_TAP_SECONDS) or sent
        if not sent:
            self.log_warning("游戏窗口不在最前面，移动键没有发送。")
            return False
        self.info_set("快捷键", "移动键各按一下")
        self.sleep(after_sleep)
        return True

    def tap_escape(self, after_sleep: float = 0.0) -> bool:
        """Esc as the last way to close a popup that its ✕ and a blank-space
        tap did not close (Leo 2026-10-12 「關不掉 就按ESC做備案」).  Callers
        send it only while that popup is confirmed open."""
        if not self._send_game_key(ESCAPE_KEY_CODE, KEY_TAP_SECONDS):
            self.info_set("快捷键", "Esc 未发送：游戏窗口不在最前面")
            self.log_warning("游戏窗口不在最前面，Esc 没有发送。")
            return False
        self.info_set("快捷键", "Esc")
        self.sleep(after_sleep)
        return True

    def home_by_key(
        self,
        wait_home: Callable[[float], object],
        label: str,
        timeout: float = HOME_KEY_WAIT_SECONDS,
    ) -> bool:
        """Last resort once the usual way home did not confirm 主页: the
        game's H shortcut, then look again (Leo 2026-10-11 「在餐廳也可以按H回
        主頁」「凡事總要有備用方案 不要失敗就卡死」)."""
        self.log_info(f"{label}：没确认回到主页，改按快捷键 {HOME_KEY}。")
        if not self.tap_key(HOME_KEY, after_sleep=1.0):
            return False
        return bool(wait_home(timeout))

    def _wait_unlocked(self, what: str = "按键") -> bool:
        """A locked PC takes no key and no cursor move at all: wait for the
        player to unlock it (up to LOCKED_WAIT_SECONDS), then press.  The run
        keeps the screen on (keep_awake), so only a PC locked before the run,
        or by the player meanwhile, gets here."""
        if _input_desktop_open():
            return True
        # A 桌面分身 that is just reconnecting takes no input either; 「锁屏」
        # sent the player to a lock screen that was not there (4K 2026-12-25,
        # 2K 12-28).
        dropped = _clone_reconnecting()
        self.info_set(
            "快捷键" if what == "按键" else what,
            "桌面分身断线中，等重新连上再按" if dropped else "电脑锁屏中，等解锁再按",
        )
        self.log_warning(
            f"桌面分身断线了，正在重新连接，{what}暂时送不到游戏。连上后接着跑"
            f"（最多等 {LOCKED_WAIT_SECONDS // 60} 分钟）。"
            if dropped
            else f"电脑锁屏了（或在 UAC/登录画面），Windows 不让{what}送到游戏。"
            f"解锁后接着跑（最多等 {LOCKED_WAIT_SECONDS // 60} 分钟）。",
            notify=True,
        )
        # Waiting for the player is not a stuck screen: the stuck-screen
        # watch (15 s with the same picture) rests meanwhile.
        watch = getattr(self, "_frozen_watch", None)
        if watch is not None:
            watch.paused += 1
        try:
            unlocked = wait_for(
                lambda: _input_desktop_open(),
                LOCKED_WAIT_SECONDS,
                sleep=self.sleep,
                poll=LOCKED_LOOK_SECONDS,
                clock=lambda: time.monotonic(),
            )
        finally:
            if watch is not None:
                watch.paused -= 1
                watch.pressed()
        if not unlocked:
            return False
        self.log_info("桌面分身重新连上了，接着按键。" if dropped else "电脑已解锁，接着按键。")
        self.sleep(1.0)
        return True

    def _send_game_key(self, code: int, seconds: float, until: Callable[[], object] | None = None) -> bool:
        """Press ``code`` for ``seconds`` with the game in the foreground; the
        key is injected, so the takeover guard ignores it.  ``until``: looked
        at while the key is down, a truthy answer lets it up early (自动钓鱼
        绿区: up when the cursor is in the far square); ``seconds`` is then
        the longest the key stays down."""
        self._wait_unlocked()
        sent = []

        def action():
            import win32api
            import win32con

            for _round in range(KEY_FRONT_ROUNDS):  # 不是重试点击：按键途中游戏被换下去才再按一次
                if _round:
                    self._wait_player_mouse()  # the player clicked their window meanwhile: never snatch it back
                if not self._bring_game_to_foreground():
                    return
                scan = win32api.MapVirtualKey(code, 0)
                win32api.keybd_event(code, scan, 0, 0)
                self._key_down_at = time.monotonic()
                try:
                    if until is None:
                        time.sleep(max(0.0, float(seconds)))
                    else:
                        # until() takes its own screenshot each time, no extra sleep.
                        wait_for(until, float(seconds), sleep=lambda _s: None, poll=0.0)
                    # Still in front at key-up: the game had the whole press.
                    held = self._game_in_foreground()
                finally:
                    win32api.keybd_event(code, scan, win32con.KEYEVENTF_KEYUP, 0)
                    self._key_up_at = time.monotonic()
                if held or getattr(self, "_timed_press", False):
                    sent.append(True)
                    return
                self.log_info("按键途中游戏窗口被换到后面，这一下可能没收到，重新按一次。")
            sent.append(True)  # pressed twice with the game in front at key-down

        # Keys only: the player's mouse is never held and the cursor never
        # put back (player 2026-12-08 v0.5.31 每周偷窃: 「人物在移动的时候
        # 我的鼠标会卡住」, each 0.3 s walk step held it; 推剧情 keys never did).
        self.operate(_front_given_back(self, action, pin=True), **KEY_PRESS_OPERATE)
        if not sent:
            why = getattr(self, "_foreground_why", "")
            if why and why != getattr(self, "_foreground_why_logged", ""):
                # Once per cause: what Windows kept in front, so a report
                # says why the key could not go (player v0.3.2 2026-11-08).
                self._foreground_why_logged = why
                self.log_info(f"游戏窗口没能叫到最前面：{why}")
        return bool(sent)

    def scroll_client(
        self,
        relative_point: tuple[float, float],
        scroll_amount: int,
        count: int = 1,
        interval: float = 0.1,
        after_sleep: float = 0.0,
    ) -> None:
        """Send mouse-wheel events at a relative client point.

        The wheel is posted to the game window.  With the game covered by the
        player's window it is posted as it is, the game left behind: measured
        on the 4K 2026-12-04, character list, 5 of 5 moved 600 px each, the same
        as with the game in front (Leo 「盡量能後台 少被干擾」).  A posted drag
        did NOT move the list while covered (0 of 5), so drags still borrow the
        front (drag_client)."""

        frame = self.capture_frame()
        height, width = frame.shape[:2]
        x = round(max(0.0, min(1.0, relative_point[0])) * width)
        y = round(max(0.0, min(1.0, relative_point[1])) * height)
        wheel_count = max(1, int(count))
        wheel_interval = max(0.0, float(interval))
        interaction = getattr(self.executor, "interaction", None)
        if interaction is None or not hasattr(interaction, "scroll"):
            raise RuntimeError("当前交互对象不支持鼠标滚轮")

        covered = not self._game_in_foreground()

        def action():
            import win32api

            if covered:
                pass  # posted to the window behind: no front taken from the player
            elif hasattr(interaction, "force_activate"):
                interaction.force_activate()
            elif hasattr(interaction, "try_activate"):
                interaction.try_activate()
            capture = getattr(interaction, "capture", None)
            pointed = capture is not None and hasattr(capture, "get_abs_cords")
            if pointed:
                win32api.SetCursorPos(capture.get_abs_cords(x, y))
                time.sleep(SCROLL_POINTER_SETTLE_SECONDS)
            for index in range(wheel_count):
                interaction.scroll(x, y, int(scroll_amount))
                if index + 1 < wheel_count:
                    time.sleep(wheel_interval)
            if pointed:
                time.sleep(SCROLL_POINTER_SETTLE_SECONDS)

        self.operate(
            action if covered else _front_given_back(self, action, pin=False),
            block=True,
            restore_cursor=True,
        )
        self.sleep(after_sleep)

    def _sleep_after_recognition(self) -> None:
        seconds = float(self.config.get(RECOGNITION_SETTLE_KEY, RECOGNITION_SETTLE_SECONDS))
        if seconds > 0:
            self.sleep(seconds)

    def clear_temporary_home_announcement_if_needed(
        self,
        *,
        left_hits: int,
        required_left_hits: int,
        brightness: float,
        brightness_threshold: float,
        gacha_ocr_text: object,
        context: str,
    ) -> bool:
        """Clear a dimming announcement only when the other two home signals pass."""
        if not home_temporary_announcement_detected(
            left_hits=left_hits,
            required_left_hits=required_left_hits,
            brightness=brightness,
            brightness_threshold=brightness_threshold,
            gacha_ocr_text=gacha_ocr_text,
        ):
            return False
        title = self._page_title_over_home()
        if title:
            # A page drawn over the dimmed 主页 (通行证), not a notice: its
            # blank spot does nothing there, its back arrow goes home.
            if title != getattr(self, "_page_over_home_logged", ""):
                self._page_over_home_logged = title
                self.log_info(
                    f"{context}：主页字样透过暗下来的画面读得到，但左上角是「{title}」页面，"
                    "不是公告，不点公告空白处。"
                )
            return False

        now = monotonic()
        last_click_at = float(
            getattr(self, "_last_home_announcement_clear_at", 0.0)
        )
        if now - last_click_at < 1.0:
            return True
        self._last_home_announcement_clear_at = now

        clear_x, clear_y = HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT
        self.info_set(
            "主页临时公告",
            f"{context}：亮度 {brightness:.3f}/{brightness_threshold:.3f}",
        )
        self.log_info(
            f"{context}：左列关键词和抽抽乐 OCR 已命中但亮度不足，"
            f"按登录公告流程点击清理位置，brightness={brightness:.3f}, "
            f"x={clear_x:.2%}, y={clear_y:.2%}。"
        )
        self._sleep_after_recognition()
        self.operate_click(clear_x, clear_y, after_sleep=0.2)
        return True

    def _page_title_over_home(self) -> str:
        """The page title read at the top left now ("" when none)."""
        try:
            from src.tasks.map_trade.vision import Vision

            vision = getattr(self, "_page_title_vision", None)
            if vision is None:
                vision = self._page_title_vision = Vision(self)
            frame = self.capture_frame()
            text = vision.ocr_text(frame, "主页上的页面标题", relative_roi=PAGE_TITLE_RELATIVE_ROI)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # no title read: the notice check stands as before
            self.info_set("主页上的页面标题 OCR 错误", str(exc))
            return ""
        if not page_title_shown(text):
            return ""
        title = str(text).strip()
        brightness = page_title_brightness(frame)
        self.info_set("主页上的页面标题亮度", f"{brightness:.0f}/{PAGE_TITLE_BRIGHT_MIN:.0f}")
        if page_title_over_home(frame, text):
            return title
        # Dimmed with 主页: the player's own name on 主页 (YES-BD2 #111).
        if title != getattr(self, "_nameplate_logged", ""):
            self._nameplate_logged = title
            self.log_info(
                f"左上角读到「{title}」但跟主页一起变暗（亮度 {brightness:.0f}），"
                "是主页上的玩家名字，不是页面标题，照公告处理。"
            )
        return ""

    def open_cartridge_quick_switcher(
        self,
        ensure_home: Callable[[], bool],
        click_quick_switch: Callable[[], bool],
        confirm_quick_switch_page: Callable[[], bool],
        *,
        quick_switch_page_shown: Callable[[float], bool] | None = None,
        repress_quick_switch: Callable[[], bool] | None = None,
        home_shown: Callable[[], bool] | None = None,
    ) -> bool:
        """Open the recent cartridge, click quick-switch, and confirm its page.

        ``quick_switch_page_shown(seconds)`` looks for the page that long,
        ``repress_quick_switch`` presses the button only while it still reads
        and ``home_shown`` is a short 主页 look; with them a dropped press is
        made again at once instead of after the full page wait."""
        if not ensure_home():
            return False

        # 主页's 镜中之战 重复战斗 (背景模式) covers the recent card: finished,
        # its result is closed first; running, the card is not pressed at all
        # (it asks to stop the battles) and 梦幻广场 is entered through 游戏卡
        # 珍藏集 (2K 桌面分身 2026-12-10, diag/home-stuck-1210).
        by_collection = False
        if _recent_card_busy(self, "进卡带"):
            if not self._square_by_collection("进卡带", home_shown or ensure_home):
                self._save_flow_diagnostic("cartridge_quick_switch_failed")
                return False
            by_collection = True
            recent_cartridge_is_pvp = False
        else:
            try:
                recent_cartridge_is_pvp = self._recent_cartridge_is_pvp()
            except RuntimeError as exc:
                self.info_set("最近卡带 PVP 模板错误", str(exc))
                self.log_warning(str(exc), notify=True)
                return False

            self._sleep_after_recognition()
            self.info_set("当前阶段", "点击最近卡带")
            self.operate_click(*CARTRIDGE_RECENT_ENTRY_POINT, after_sleep=0.0)
            special_pages = self._handle_recent_cartridge_special_pages(
                allow_pvp_pages=recent_cartridge_is_pvp,
            )
            if special_pages is CartridgeSpecialPageResult.BLOCKED:
                self._save_flow_diagnostic("cartridge_quick_switch_failed")
                return False
        self.info_set("当前阶段", "寻找快速切换按钮")
        quick_switch_opened = click_quick_switch()
        if (
            not quick_switch_opened
            and not by_collection
            and home_shown is not None
            and callable(getattr(self, "_gameplay_lobby", None))
            and self._gameplay_lobby()
        ):
            return self._quick_switch_from_lobby(
                home_shown, click_quick_switch, confirm_quick_switch_page
            )
        if not quick_switch_opened and self._press_field_quick_switch_by_keycaps():  # 不用确认：本身就是补救（按键打开快速切换）
            quick_switch_opened = True
        if not quick_switch_opened:
            special_pages = self._handle_recent_cartridge_special_pages(
                allow_pvp_pages=recent_cartridge_is_pvp,
            )
            if special_pages is CartridgeSpecialPageResult.BLOCKED:
                self._save_flow_diagnostic("cartridge_quick_switch_failed")
                return False
            if special_pages is CartridgeSpecialPageResult.HANDLED:
                self.info_set("当前阶段", "特殊页面后重试快速切换按钮")
                quick_switch_opened = click_quick_switch()
            elif not recent_cartridge_is_pvp and not by_collection:
                quick_switch_opened = self._retry_recent_cartridge_entry(
                    ensure_home=ensure_home,
                    click_quick_switch=click_quick_switch,
                    home_shown=home_shown,
                )
        if (
            quick_switch_opened
            and quick_switch_page_shown is not None
            and repress_quick_switch is not None
            and not quick_switch_page_shown(QUICK_SWITCH_REPRESS_AFTER_SECONDS)
        ):
            self.info_set("当前阶段", "快速切换没反应，补点一次")
            if repress_quick_switch():
                self.log_info("点了快速切换按钮没看到卡带选择页，按钮还在，补点一次。")
        # Pressed but the page never showed (the game did not take the
        # click, YES-BD2 #23): the keys get their turn too.
        if quick_switch_opened and confirm_quick_switch_page():
            return True
        # A page the cartridge put up after the first look (镜中之战 恭喜晋级
        # once its field had loaded, live 4K 2026-12-05) hides the button and
        # takes every P: closed with its own harmless press (known_popups:
        # info-only 确认, tap-to-return lines, never 关闭/取消), then the
        # button once more and the keys after it.
        close_known = getattr(self, "close_known_popup", None)

        def close_popup() -> bool:
            return bool(close_known is not None and close_known("进入卡带后", info_only=True))

        if close_popup():
            self.info_set("当前阶段", "关掉卡带里的弹窗后重试快速切换按钮")
            if click_quick_switch() and confirm_quick_switch_page():
                return True
        if (
            home_shown is not None
            and not by_collection
            and callable(getattr(self, "_recent_cartridge_left_no_field", None))
            and self._recent_cartridge_left_no_field(home_shown)
        ):
            # The recent card opened a page with no field and no quick switch
            # (FISHING VOYAGE → 码头, 2K 2026-12-10; 魔兽 lobby likely the
            # same): its keys would only go round there.  Home the generic
            # way, then 梦幻广场 through 游戏卡珍藏集; after that the recent
            # card is the square.
            return self._quick_switch_from_collection(
                "进卡带", home_shown, click_quick_switch, confirm_quick_switch_page
            )
        return self._quick_switch_by_key(
            ensure_home,
            confirm_quick_switch_page,
            home_shown=home_shown,
            close_popup=close_popup,
        )

    def _quick_switch_by_key(
        self,
        ensure_home: Callable[[], bool],
        confirm_quick_switch_page: Callable[[], bool],
        home_shown: Callable[[], bool] | None = None,
        close_popup: Callable[[], bool] | None = None,
    ) -> bool:
        """Last resort when the quick-switch button never read: the game's own
        keys (Leo 2026-10-11 「主頁進卡帶右下角那個P 也是快捷鍵」).  Still on 主页:
        F into the recent cartridge first.  Then P in the field, twice at most;
        P is never sent while 主页 shows (there it opens the collection).
        ``close_popup`` closes a page over the cartridge before each P (a
        popup takes the key and the page never opens)."""
        home_now = home_shown or ensure_home
        if home_now():
            if _recent_card_busy(self, "快捷键进卡带"):
                # F is the recent card too: it would ask to stop the battles.
                if not self._square_by_collection("快捷键进卡带", home_now):
                    self._save_flow_diagnostic("cartridge_quick_switch_failed")
                    return False
                home_now = lambda: False  # 梦幻广场: P below opens its quick switch
            else:
                self.log_info(f"还在主页，改按快捷键 {RECENT_CARTRIDGE_KEY} 进最近的卡带。")
                if not self.tap_key(RECENT_CARTRIDGE_KEY, after_sleep=2.0) or home_now():
                    self._save_flow_diagnostic("cartridge_quick_switch_failed")
                    return False
        for press in (1, 2):
            if press > 1 and home_now():
                break
            if close_popup is not None and close_popup():
                self.log_info("进卡带后有弹窗挡住，已先关掉再按快捷键。")
            self.log_info(f"没认出快速切换按钮，第{press}次改按快捷键 {QUICK_SWITCH_KEY}。")
            if not self.tap_key(QUICK_SWITCH_KEY, after_sleep=1.5):
                break
            if confirm_quick_switch_page():
                return True
        self._save_flow_diagnostic("cartridge_quick_switch_failed")
        return False

    def _press_field_quick_switch_by_keycaps(self) -> bool:
        """Press the field P button at its place when only the key caps prove the field.

        The see-through P button fails its template on snow (1080p ch13 town,
        live 2026-09-30), so every task switching cards from there - PVP,
        goddess, map runs - stopped.  The opaque C/H key caps still show the
        field HUD; the quick-switch page check after this press decides.
        """
        from types import SimpleNamespace

        from src.tasks.map_trade.navigator_constants import (
            FIELD_ALL_KEYCAP_TEMPLATES,
            FIELD_KEYCAP_MIN_PASSES,
        )
        from src.tasks.map_trade.vision import Vision

        vision = Vision(
            SimpleNamespace(
                config=getattr(self, "config", None) or {},
                info_set=getattr(self, "info_set", lambda *_args, **_kwargs: None),
            )
        )
        try:
            frame = self.capture_frame()
        except AttributeError:  # no executor yet (bare test doubles)
            return False
        # Any two of the C / H / M / Q caps (bright sand hides C, live 4K
        # 2026-10-09).
        if (
            frame is None
            or sum(
                vision.passes(vision.match(frame, spec), spec)
                for spec in FIELD_ALL_KEYCAP_TEMPLATES
            )
            < FIELD_KEYCAP_MIN_PASSES
        ):
            return False
        self.info_set("快速切换按钮", "模板未命中，按键确认在箱庭，点击标定位置")
        x, y = FIELD_QUICK_SWITCH_POINT
        self.operate_click(x / 1920, y / 1080, after_sleep=1.0)
        return True

    def clear_field_followers(self) -> str:
        """The square, 末日之书, 救赎之塔 and the 跑商/跑图 entry: a quick look
        for the F "!" and a press when it shows, falling back to the F key.
        No more 5 s look + 5 s gather when 派遣 was not claimed today: it comes
        from 每日结算 since the 2026-12-03 game update (Leo 12-04 「現在都不
        需要派遣了 已經包含在一鍵裡面」)."""
        from src.utils.field_followers import FOLLOWERS_DISMISSED

        outcome = self.dismiss_field_followers(
            appear_seconds=FIELD_FOLLOWERS_QUICK_LOOK_SECONDS,
            use_key=True,
            even_if_done_today=True,
        )
        if outcome == FOLLOWERS_DISMISSED:
            # 「點掉也要等個1.5秒 才走」 (Leo 2026-10-20).
            self.sleep(FIELD_FOLLOWERS_SETTLE_SECONDS)
        return outcome

    def dismiss_field_followers(
        self,
        appear_seconds: float = 3.0,
        *,
        gather_seconds: float = 0.0,
        use_key: bool = False,
        even_if_done_today: bool = False,
    ) -> str:
        """Send away the "!" characters that follow the player after login.

        Presses the field F button while it shows the "!" icon; see
        ``src/utils/field_followers.py``.  Never fails the task: a crowd that
        stays only gets logged, the caller carries on as before.
        """
        from src.utils import task_vision
        from src.utils.field_followers import (
            FIELD_TALK_ICON_TEMPLATE,
            FOLLOWERS_ABSENT,
            FOLLOWERS_DISMISSED,
            FOLLOWERS_DONE_TODAY,
            FOLLOWERS_STILL_VISIBLE,
            TalkIconSighting,
            dismiss_field_followers,
            dismissed_today,
            is_exclamation_glyph,
            mark_dismissed,
        )

        if dismissed_today() and not even_if_done_today:
            self.info_set("跟随角色按钮", "今日已赶走")
            return FOLLOWERS_DONE_TODAY

        cache = getattr(self, "_field_follower_templates", None)
        if cache is None:
            cache = self._field_follower_templates = {}
        config = getattr(self, "config", None) or {}

        def observe() -> TalkIconSighting:
            frame = self.capture_frame()
            if frame is None:
                return TalkIconSighting(False)
            result = task_vision.match_template(
                frame, FIELD_TALK_ICON_TEMPLATE, config, TEMPLATE_DIR, cache, min_size=5
            )
            passed = task_vision.passes_match(result, FIELD_TALK_ICON_TEMPLATE, config)
            self.info_set("跟随角色按钮", f"{result.score:.3f}/{result.pixel_score:.3f}")
            if not passed:
                return TalkIconSighting(False, result.score)
            x, y = result.position
            box = frame[y : y + result.size[1], x : x + result.size[0]]
            if not is_exclamation_glyph(box):
                # The talk "…" or the circle's hand in the F slot.
                self.info_set("跟随角色按钮", f"{result.score:.3f}/{result.pixel_score:.3f} 非感叹号")
                return TalkIconSighting(False, result.score)
            height, width = frame.shape[:2]
            center = (
                (result.position[0] + result.size[0] / 2) / width,
                (result.position[1] + result.size[1] / 2) / height,
            )
            return TalkIconSighting(True, result.score, center)

        def click(x: float, y: float) -> None:
            self.info_set("当前阶段", "点击F键感叹号，赶走跟随角色")
            self.operate_click(x, y, after_sleep=0.0, name="跟随角色按钮")

        def press_key() -> None:
            self.info_set("当前阶段", "点击没赶走跟随角色，改按F键")
            self.log_info("箱庭：点了感叹号没赶走跟随角色，改按快捷键 F。")
            self.tap_key(FIELD_FOLLOWERS_KEY)

        if gather_seconds > 0:
            self.info_set("跟随角色按钮", "等待跟随角色靠过来")
        def crowd() -> bool:
            from src.utils.follower_balloons import find_balloons, MIN_CROWD

            frame = self.capture_frame()
            seen = len(find_balloons(frame)) if frame is not None else 0
            self.info_set("派遣头上感叹号", str(seen))
            return seen >= MIN_CROWD

        # A crowd still walking over is no longer waited for (派遣 comes from
        # 每日结算 since 2026-12-03); only the after-press check uses it.
        started = monotonic()
        outcome = dismiss_field_followers(
            observe,
            click,
            self.sleep,
            appear_seconds=appear_seconds,
            gather_seconds=gather_seconds,
            press_key=press_key if use_key else None,
            crowd=crowd,
            crowd_wait_seconds=0.0,
        )
        waited = monotonic() - started
        where = str(getattr(self, "name", "") or "箱庭")
        if outcome == FOLLOWERS_DISMISSED:
            mark_dismissed()
            self.log_info(f"派遣：{where}按F键感叹号，跟随角色已领走（找了 {waited:.1f} 秒）。")
        elif outcome == FOLLOWERS_STILL_VISIBLE:
            self.log_info(f"派遣：{where}按了F键感叹号，图标仍在，没领到，继续原流程。")
            self._save_flow_diagnostic("field_followers_still_visible")
        elif outcome == FOLLOWERS_ABSENT:
            self.log_info(f"派遣：{where}找了 {waited:.1f} 秒，F键上没出现感叹号。")
        self.note_dispatch(outcome, waited)
        if outcome in (FOLLOWERS_DISMISSED, FOLLOWERS_STILL_VISIBLE):
            self.close_npc_panel_after_f()  # 有备案：F 打开了旁边 NPC 的天赋技能就按 Esc 关掉
        return outcome

    def note_dispatch(self, outcome: str, waited: float = 0.0) -> None:
        """Keep what this look at 派遣 found for today's record and say it on
        the run's row (Leo 2026-11-09 「當天有沒有派遣 要記錄下來」)."""
        from src.utils import field_followers

        where = str(getattr(self, "name", "") or "箱庭")
        record = field_followers.note_look(outcome, where, waited=waited)
        if record is None:
            return
        # No 派遣 row on the status page any more (Leo 12-04 「最下面的派遣提示
        # 不需要了」); the record stays for the log only.
        if outcome == field_followers.FOLLOWERS_DISMISSED:
            note = "派遣已领"
        elif outcome == field_followers.FOLLOWERS_STILL_VISIBLE:
            note = "派遣按了没消失"
        else:
            return  # nothing seen here: the day's record says it, the row stays quiet
        try:
            from src.tasks import run_report

            if outcome == field_followers.FOLLOWERS_STILL_VISIBLE:
                run_report.add_skip_note(note)
            else:
                run_report.add_current_note(note)
        except Exception:
            pass

    def clear_followers_in_way(self) -> bool:
        """Send away a 派遣 crowd that is in the way now, without the entry's
        5 s wait.  True when something was pressed (look again after it).

        The entry look can miss the crowd: it comes a moment after the field
        loads (slow PC or network), or the look ran out first.  The crowd then
        stands in front of what the task looks for, and its "!" takes the F
        slot (player via Leo 2026-11-27 「派遣没领取挡住入口的标志就会不动了」).
        Pressed only on what is seen: the F "!" (field_followers), else a
        crowd of head balloons (follower_balloons) gets the F key once.
        """
        from src.utils.field_followers import (
            FOLLOWERS_DISMISSED,
            FOLLOWERS_STILL_VISIBLE,
            KEY_PRESSED_BLIND,
        )
        from src.utils.follower_balloons import crowd_seen

        outcome = self.dismiss_field_followers(
            appear_seconds=FIELD_FOLLOWERS_QUICK_LOOK_SECONDS,
            use_key=True,
            even_if_done_today=True,
        )
        if outcome in (FOLLOWERS_DISMISSED, FOLLOWERS_STILL_VISIBLE):
            self.sleep(FIELD_FOLLOWERS_SETTLE_SECONDS)
            return True
        if not crowd_seen(self.capture_frame()):  # 有备案：上面已先看过 F 键的「!」，这里是第二种看法
            return False
        self.log_info("派遣：画面上有一群头顶「!」的跟随角色挡着，F 键上没认到「!」，按一次 F 领掉。")
        self.tap_key(FIELD_FOLLOWERS_KEY, after_sleep=FIELD_FOLLOWERS_SETTLE_SECONDS)
        self.note_dispatch(KEY_PRESSED_BLIND)
        self.close_npc_panel_after_f()  # 有备案：盲按的 F 打开了旁边 NPC 的天赋技能就按 Esc 关掉
        return True

    def close_npc_panel_after_f(self) -> bool:
        """After an F meant for 派遣: when it opened the 天赋技能 panel of an
        NPC standing next to the character, close it with Esc.  True when no
        panel is left open."""
        return self.close_open_npc_panel("派遣：按 F 后打开了旁边 NPC 的天赋技能面板")

    def npc_panel_open(self) -> bool:
        """An NPC's 天赋技能 panel is read on screen now (one OCR of its
        corner).  False when it is not, or the read failed."""
        from src.utils import npc_panel

        try:
            frame = self.capture_frame()
            if frame is None:
                return False
            boxes = self.ocr(frame=npc_panel.crop(frame), name="NPC天赋技能面板", reread=False)
            return npc_panel.talent_panel_shown(npc_panel.texts_of(boxes))
        except PlayerSteppedIn:
            raise
        except Exception as exc:  # 只是备案：读不到就当没开着
            reraise_if_stopping()
            self.log_info(f"看 NPC 天赋技能面板时出错（{exc}），当作没开着。")
            return False

    def close_open_npc_panel(self, why: str = "NPC 的天赋技能面板还开着") -> bool:
        """An NPC's 天赋技能 panel left open on the field: close it with Esc.
        True when no panel is left open.

        4K live 2026-12-06 (偷窃 then 跑图 ch5): the F went to 坠入爱河的青年;
        his panel hid C/H/M/Q, so the minimap, ≡ and the way home all failed
        and ch5-7 were lost.  Esc only while the panel is read on screen, one
        look after each press (two Esc in a row go from the field to 主页).
        """
        from src.utils import npc_panel

        def shown() -> bool:
            frame = self.capture_frame()
            if frame is None:
                return False
            boxes = self.ocr(frame=npc_panel.crop(frame), name="NPC天赋技能面板", reread=False)
            return npc_panel.talent_panel_shown(npc_panel.texts_of(boxes))

        try:
            if not shown():
                return True
            for press in range(npc_panel.CLOSE_PRESSES):
                self.log_info(f"{why}，按 Esc 关掉（第 {press + 1} 次）。")
                self.info_set("当前阶段", "NPC 天赋技能开着，按 Esc 关掉")
                if not self.tap_escape(after_sleep=npc_panel.CLOSE_SETTLE_SECONDS):
                    return False
                if not shown():  # 每按一次 Esc 都先看一眼，不连按
                    return True
            self.log_warning(f"{why}，按了 Esc 还开着。")
            self._save_flow_diagnostic("npc_panel_still_open")
            return False
        except PlayerSteppedIn:
            raise
        except Exception as exc:  # 只是备案：读不到就照原流程走
            self.log_info(f"看 NPC 天赋技能面板时出错（{exc}），照原流程继续。")
            return False

    def _retry_recent_cartridge_entry(
        self,
        ensure_home: Callable[[], bool],
        click_quick_switch: Callable[[], bool],
        home_shown: Callable[[], bool] | None = None,
    ) -> bool:
        """Re-click the recent cartridge once after a lost confirmed-home click.

        The first click can be dropped game-side without opening the panel
        (BUG-20260829-07: three identical clicks timed out for 10s each, the
        same click worked right after an app restart). Guarded by a fresh home
        confirmation so the entry point is never pressed over an open panel.
        """
        self.info_set("当前阶段", "重试点击最近卡带")
        if not ensure_home():
            return False
        if _recent_card_busy(self, "重试进卡带"):
            # Read late (the icon came after the first look): not pressed.
            if not self._square_by_collection("重试进卡带", home_shown or ensure_home):
                return False
            return click_quick_switch()
        # The first verdict may have been read through a panel over 主页 (live
        # 4K 2026-12-05: 镜中之战 「反复战斗结果」 over it, p95 57, 「非 PVP」
        # m=0.800; 0.989 PVP once it was gone): judged again on this 主页.
        try:
            recent_cartridge_is_pvp = self._recent_cartridge_is_pvp()
        except RuntimeError:
            recent_cartridge_is_pvp = False
        self._sleep_after_recognition()
        self.info_set("当前阶段", "点击最近卡带")
        self.operate_click(*CARTRIDGE_RECENT_ENTRY_POINT, after_sleep=0.0)
        if self._handle_recent_cartridge_special_pages(
            allow_pvp_pages=recent_cartridge_is_pvp,
        ) is CartridgeSpecialPageResult.BLOCKED:
            return False
        return click_quick_switch()

    def _recent_cartridge_guard(self, label: str) -> str:
        """Before a press on 主页's recent card (or F): RECENT_CARTRIDGE_BUSY
        while a 镜中之战 重复战斗 runs in the background, else free (a
        finished one's result is opened and closed first).  See
        src/tasks/home_cartridge_guard.py."""
        from src.tasks import home_cartridge_guard

        try:
            return home_cartridge_guard.before_recent_cartridge(self, label)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # 只是先看一眼：出错照原流程点最近卡带
            reraise_if_stopping()
            self.log_info(f"{label}：看主页的镜中之战重复战斗时出错（{exc!r}），照原流程。")
            return home_cartridge_guard.FREE

    def _square_by_collection(self, label: str, home_shown: Callable[[], bool]) -> bool:
        """From 主页 into 梦幻广场 through 游戏卡珍藏集 (no recent card)."""
        from src.tasks import home_cartridge_guard

        return home_cartridge_guard.enter_square_by_collection(self, label, home_shown)

    def _recent_cartridge_left_no_field(self, home_shown: Callable[[], bool]) -> bool:
        """After the recent card, no quick switch: True when the screen is a
        settled page that is neither 主页 nor a field (码头, 魔兽 lobby...),
        two looks a second apart.  A loading or dark screen is not one."""
        from src.tasks.recovery import field_shown
        from src.utils.wait_limits import is_loading_dark

        try:
            for look in range(2):
                if look:
                    self.sleep(1.0)
                frame = self.capture_frame()
                if frame is None or is_loading_dark(frame):
                    return False
                if home_shown() or (field_shown(self) and not BaseBD2Task._gameplay_lobby(self)):
                    return False
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # 只是备案：看不出来就照原流程按快捷键
            reraise_if_stopping()
            self.log_info(f"看最近卡带进了哪里时出错（{exc!r}），照原流程按快捷键。")
            return False
        return True

    def _gameplay_lobby(self) -> str:
        """The lobby of 魂之盘 or 黄金竞技场 on screen, or "".  Its C / H key caps
        are the field's, so ``field_shown`` says yes there too."""
        from src.tasks.map_trade.vision import Vision
        from src.tasks.recovery import special_page
        from src.utils.special_pages import LOBBIES

        try:
            frame = self.capture_frame()
            page = special_page(Vision(self), frame) if frame is not None else ""
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # 只是多看一眼：看不出来就照原流程
            reraise_if_stopping()
            self.log_info(f"看最近卡带是不是进了特殊玩法时出错（{exc!r}），照原流程。")
            return ""
        return page if page in LOBBIES else ""

    def _quick_switch_from_lobby(
        self,
        home_shown: Callable[[], bool],
        click_quick_switch: Callable[[], bool],
        confirm_quick_switch_page: Callable[[], bool],
    ) -> bool:
        """The recent card opened a gameplay lobby (魂之盘 played last) and its
        quick-switch button did not read: the P written on that button once,
        else home and 梦幻广场 through 游戏卡珍藏集."""
        self.log_info(f"最近卡带是特殊玩法，进了大厅，没认出切换按钮，按快捷键 {QUICK_SWITCH_KEY}。")
        if self.tap_key(QUICK_SWITCH_KEY, after_sleep=1.5) and confirm_quick_switch_page():
            return True
        return self._quick_switch_from_collection(
            "进卡带", home_shown, click_quick_switch, confirm_quick_switch_page
        )

    def _quick_switch_from_collection(
        self,
        label: str,
        home_shown: Callable[[], bool],
        click_quick_switch: Callable[[], bool],
        confirm_quick_switch_page: Callable[[], bool],
    ) -> bool:
        """The recent card led off the fields: the generic way home, then
        梦幻广场 through 游戏卡珍藏集, then its quick switch."""
        from src.tasks.recovery import recover_to_home

        self.log_info(
            f"{label}：最近卡带进了一个没有快速切换的页面（不是箱庭，例如钓鱼的码头），"
            "回主页后改从游戏卡珍藏集进梦幻广场。"
        )
        self.info_set("当前阶段", "最近卡带不是箱庭，回主页改走游戏卡珍藏集")
        if not recover_to_home(self):
            self._save_flow_diagnostic("cartridge_quick_switch_failed")
            return False
        if not self._square_by_collection(label, home_shown):
            self._save_flow_diagnostic("cartridge_quick_switch_failed")
            return False
        self.info_set("当前阶段", "梦幻广场里找快速切换按钮")
        if click_quick_switch() and confirm_quick_switch_page():
            return True
        self.log_info(f"{label}：梦幻广场里没认出快速切换按钮，改按快捷键 {QUICK_SWITCH_KEY}。")
        if self.tap_key(QUICK_SWITCH_KEY, after_sleep=1.5) and confirm_quick_switch_page():
            return True
        self._save_flow_diagnostic("cartridge_quick_switch_failed")
        return False

    def _save_flow_diagnostic(self, name: str) -> None:
        """Persist a failure frame; report bundles pick up *_failed/_error stems.

        The frame is also what the 问题摘要 shows if this run fails.
        """
        try:
            frame = self.diagnostic_frame()
            problem_report.note_give_up(self, frame)
            self.save_frame(name, frame)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_warning(f"诊断截图保存失败：{exc}")

    def _recent_cartridge_is_pvp(self) -> bool:
        """Detect whether clicking the recent cartridge may open a PVP page."""
        frame = self.capture_frame()
        result = self._match_recent_pvp_cartridge(frame)
        verdict = "PVP" if result.passed else "非 PVP"
        self.info_set(
            "最近卡带 PVP 模板",
            (
                f"{verdict} m={result.score:.3f} p={result.pixel_score:.3f} "
                f"z={result.zncc_score:.3f} box={result.position}+{result.size}"
            ),
        )
        return result.passed

    def _match_recent_pvp_cartridge(
        self,
        frame: np.ndarray,
    ) -> RecentPvpCartridgeMatch:
        template, mask = self._load_recent_pvp_cartridge_template()
        frame_gray = to_gray(frame)
        frame_height, frame_width = frame_gray.shape[:2]
        scale = offline_template_scale(
            RECENT_PVP_CARTRIDGE_TEMPLATE_FILE,
            frame_width,
            frame_height,
        )
        scaled_template = resize_template(template, scale)
        scaled_mask = resize_mask(mask, scale)
        height, width = scaled_template.shape[:2]
        if (
            height < 5
            or width < 5
            or height > frame_height
            or width > frame_width
        ):
            return RecentPvpCartridgeMatch(size=(width, height))

        try:
            response = template_match_response(
                frame_gray,
                scaled_template,
                scaled_mask,
            )
        except cv2.error as exc:
            raise RuntimeError(f"最近卡带 PVP 模板匹配失败：{exc}") from exc

        candidate = best_pixel_valid_match(
            response,
            frame_gray,
            scaled_template,
            scaled_mask,
            template_threshold=RECENT_PVP_CARTRIDGE_TEMPLATE_THRESHOLD,
            pixel_threshold=RECENT_PVP_CARTRIDGE_PIXEL_THRESHOLD,
            zncc_threshold=RECENT_PVP_CARTRIDGE_ZNCC_THRESHOLD,
        )
        if candidate is not None:
            return RecentPvpCartridgeMatch(
                score=candidate.score,
                pixel_score=candidate.pixel_score,
                zncc_score=candidate.zncc_score,
                position=candidate.location,
                size=(width, height),
            )

        _minimum, score, _minimum_location, location = cv2.minMaxLoc(response)
        x, y = location
        region = frame_gray[y : y + height, x : x + width]
        return RecentPvpCartridgeMatch(
            score=float(score),
            pixel_score=pixel_similarity(region, scaled_template, scaled_mask),
            zncc_score=masked_zncc(region, scaled_template, scaled_mask),
            position=(int(x), int(y)),
            size=(width, height),
        )

    def _load_recent_pvp_cartridge_template(
        self,
    ) -> tuple[np.ndarray, np.ndarray]:
        cached = getattr(self, "_recent_pvp_cartridge_template_cache", None)
        if cached is not None:
            return cached

        path = TEMPLATE_DIR / RECENT_PVP_CARTRIDGE_TEMPLATE_FILE
        raw = image_io.read(path, cv2.IMREAD_UNCHANGED)
        if raw is None:
            raise RuntimeError(f"最近卡带 PVP 模板不存在或无法读取：{path}")
        if raw.ndim != 3 or raw.shape[2] < 4:
            raise RuntimeError(f"最近卡带 PVP 模板缺少 Alpha 通道：{path}")

        mask = np.where(raw[:, :, 3] > 0, 255, 0).astype(np.uint8)
        active_pixels = int(np.count_nonzero(mask))
        if active_pixels <= 0 or active_pixels >= mask.size:
            raise RuntimeError(f"最近卡带 PVP 模板 Alpha 遮罩无效：{path}")

        cached = (to_gray(raw), mask)
        self._recent_pvp_cartridge_template_cache = cached
        return cached

    def _handle_recent_cartridge_special_pages(
        self,
        timeout: float = RECENT_CARTRIDGE_SPECIAL_PAGE_SECONDS,
        interval: float = 0.25,
        allow_season_reward: bool = True,
        *,
        allow_pvp_pages: bool = True,
    ) -> CartridgeSpecialPageResult:
        """Dismiss shared reward pages and PVP pages when enabled.

        The PVP season reward page (strict 赛季奖励 + 点击画面即可返回 pair) is
        dismissed on any weekday: a player who first enters PVP after Monday
        would otherwise stay stuck behind it.
        """
        end_at = monotonic() + max(0.0, float(timeout))
        handled: set[str] = set()
        # A page still there after its press gets one more (the game dropped
        # it; Leo 2026-11-02 「說了10次以上」), not counted as a new page.
        presses: dict[str, int] = {}
        # When each page was pressed, stamped by the loop's own clock read.
        pressed_at: dict[str, float | None] = {}
        last_now: float | None = None
        action_count = 0
        reward_pending: str | None = None
        reward_clear_frames = 0

        while True:
            boxes = self._recent_cartridge_ocr_boxes()
            text = " ".join(
                str(getattr(box, "name", "")) for box in boxes
            )
            normalized = normalize_ocr_text(text)
            action_name, target_box = "", None
            for title, dismiss_text in (
                (FIEND_HUNT_REWARD_TITLE, FIEND_HUNT_REWARD_DISMISS_TEXT),
                (GOLDEN_ARENA_REWARD_TITLE, GOLDEN_ARENA_REWARD_DISMISS_TEXT),
            ):
                if title in normalized or dismiss_text in normalized:
                    reward_pending = title
                    reward_clear_frames = 0
                    if title in normalized or (
                        title == FIEND_HUNT_REWARD_TITLE
                        and SEASON_REWARD_TITLE in normalized
                        and dismiss_text in normalized
                    ):
                        action_name = title
                        target_box = self._find_ocr_box(boxes, dismiss_text)
                    break
            else:
                if reward_pending:
                    # An empty OCR result cannot prove that the overlay closed.
                    reward_clear_frames = reward_clear_frames + 1 if normalized else 0
                    if reward_clear_frames >= 2:
                        self.info_set(reward_pending, "已确认关闭")
                        reward_pending = None
            if not reward_pending:
                # 恭喜晋级 / 段位下滑 + 确认 on one frame prove themselves (an
                # info-only page, known_popups.CONFIRM_ONLY_TITLES): the
                # recent-cartridge picture check (0.95) is no gate for them.
                # Live 4K 2026-12-05: 「恭喜晋级。 确认」 was read here on the
                # retry press (allow_pvp_pages=False) and left alone; 每周跑图
                # waited a minute behind it and reported 「第1章进不去」.
                text, action_name, target_box = self._pvp_special_page_action(
                    boxes,
                    allow_season_reward=allow_season_reward and allow_pvp_pages,
                )
            self.info_set("最近卡带特殊页面 OCR", text or "-")

            if (
                action_name
                and (
                    action_name not in presses
                    or (
                        presses[action_name] < 2
                        and last_now is not None
                        and pressed_at.get(action_name) is not None
                        and last_now - pressed_at[action_name] >= DISMISS_REPRESS_SECONDS
                    )
                )
                and target_box is not None
                and (
                    action_name in handled
                    or action_count < RECENT_CARTRIDGE_SPECIAL_PAGE_MAX_ACTIONS
                )
            ):
                point = self._ocr_box_center(target_box)
                if point is not None:
                    frame_width = max(1, int(self.width))
                    frame_height = max(1, int(self.height))
                    self.info_set("当前阶段", f"处理最近卡带{action_name}")
                    if presses.get(action_name):
                        # press_dismiss waits out the page's fade first.
                        self.info_set("最近卡带特殊页面", f"{action_name}点了还在，再点一次")
                    pressed = self.press_dismiss(  # 不用确认：页面还在会再点一次（最多两次）
                        max(0.0, min(1.0, point[0] / frame_width)),
                        max(0.0, min(1.0, point[1] / frame_height)),
                        0.5,
                        action_name,
                    )
                if point is not None and pressed:
                    presses[action_name] = presses.get(action_name, 0) + 1
                    pressed_at[action_name] = None
                    if action_name not in handled:
                        action_count += 1
                    handled.add(action_name)
                    if action_name in (FIEND_HUNT_REWARD_TITLE, GOLDEN_ARENA_REWARD_TITLE):
                        end_at = max(end_at, monotonic() + max(0.0, float(timeout)))

            last_now = monotonic()
            for name, at in pressed_at.items():
                if at is None:
                    pressed_at[name] = last_now
            if (
                last_now >= end_at
                or (
                    action_count >= RECENT_CARTRIDGE_SPECIAL_PAGE_MAX_ACTIONS
                    and not reward_pending
                )
            ):
                break
            self.sleep(max(0.0, float(interval)))

        if reward_pending:
            self.info_set(reward_pending, "关闭未确认，停止卡带切换")
            return CartridgeSpecialPageResult.BLOCKED
        return (
            CartridgeSpecialPageResult.HANDLED
            if handled else CartridgeSpecialPageResult.ABSENT
        )

    @classmethod
    def _pvp_special_page_action(
        cls,
        boxes: list,
        *,
        allow_season_reward: bool = True,
    ) -> tuple[str, str, object | None]:
        """Return a strict paired PVP special-page action from one OCR frame."""
        text = " ".join(
            str(getattr(box, "name", ""))
            for box in boxes
            if getattr(box, "name", "")
        )
        normalized = normalize_ocr_text(text)
        if (
            SEASON_REWARD_TITLE in normalized  # 魔兽追踪者赛季奖励, or 赛季奖励 alone
            and FIEND_HUNT_REWARD_DISMISS_TEXT in normalized
        ):
            return (
                text,
                FIEND_HUNT_REWARD_TITLE,
                cls._find_ocr_box(boxes, FIEND_HUNT_REWARD_DISMISS_TEXT),
            )
        if (
            allow_season_reward
            and "赛季奖励" in normalized
            and "点击画面即可返回" in normalized
        ):
            return text, "赛季奖励", cls._find_ocr_box(boxes, "点击画面即可返回")
        if "恭喜晋级" in normalized and "确认" in normalized:
            return text, "恭喜晋级", cls._find_ocr_box(boxes, "确认")
        if "段位下滑" in normalized and "确认" in normalized:
            return text, "段位下滑", cls._find_ocr_box(boxes, "确认")
        return text, "", None

    @staticmethod
    def _is_beijing_monday(now: datetime | None = None) -> bool:
        if now is None:
            now = datetime.now(timezone.utc)
        game_day = now.astimezone(BEIJING_TIMEZONE) - timedelta(hours=DAILY_REFRESH_HOUR)
        return game_day.weekday() == 0

    def _pvp_special_page_ocr_boxes(
        self,
        frame: np.ndarray | None = None,
        *,
        name: str = "PVP 特殊页面",
    ) -> list:
        try:
            if frame is None:
                frame = self.capture_frame()
            config = getattr(self, "config", {})
            threshold = next(
                (
                    float(config[key])
                    for key in (
                        "PVP OCR 阈值",
                        "广场 OCR 阈值",
                        "跑商 OCR 阈值",
                        "跑图 OCR 阈值",
                    )
                    if key in config
                ),
                0.2,
            )
            boxes = self.ocr(
                frame=frame,
                threshold=threshold,
                target_height=ocr_size.READ_HEIGHT,
                log=False,
                name=name,
            )
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.info_set(f"{name} OCR 错误", str(exc))
            return []
        return list(boxes)

    def _recent_cartridge_ocr_boxes(self) -> list:
        return self._pvp_special_page_ocr_boxes(name="最近卡带特殊页面")

    @staticmethod
    def _find_ocr_box(boxes: list, keyword: str):
        normalized_keyword = normalize_ocr_text(keyword)
        for box in boxes:
            if normalized_keyword in normalize_ocr_text(getattr(box, "name", "")):
                return box
        return None

    @staticmethod
    def _ocr_box_center(box) -> tuple[float, float] | None:
        values = tuple(getattr(box, key, None) for key in ("x", "y", "width", "height"))
        if any(value is None for value in values):
            raw_box = getattr(box, "box", None)
            if raw_box is None or len(raw_box) < 4:
                return None
            values = tuple(raw_box[:4])
        x, y, width, height = (float(value) for value in values)
        return x + width / 2, y + height / 2

    def _check_action_interval(self, action_name: Any, interval: float) -> bool:
        if interval <= 0:
            return True
        with self._action_interval_lock:
            now = time.time()
            last_time = self._last_interval_action_time.get(action_name, 0)
            if now - last_time < interval:
                return False
            self._last_interval_action_time[action_name] = now
            return True

    def mark_logged_in(self) -> None:
        if self.scene is not None:
            self.scene.set_logged_in(True)


def task_info_snapshot(task) -> dict:
    """Best-effort thread-safe copy of ``task.info`` for any task object.

    ``BaseBD2Task`` (and subclasses) expose a locked ``info_snapshot``; tasks
    outside that hierarchy — ok-framework trigger tasks or
    plain stubs — only get an unlocked ``dict`` copy.  For those, a concurrent
    mutation can still surface as ``RuntimeError`` mid-copy, which is swallowed
    into an empty snapshot so UI/diagnostics readers stay alive.
    Callers that must know about snapshot failures (diagnostics) perform their
    own strict copy instead of relying on this fallback.
    """
    snapshot = getattr(task, "info_snapshot", None)
    if callable(snapshot):
        return snapshot()
    try:
        return dict(getattr(task, "info", None) or {})
    except RuntimeError:
        return {}
