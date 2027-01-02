import re
from datetime import datetime
from pathlib import Path
from time import monotonic
from time import time as wall_time

import cv2
import numpy as np
from ok.task.exceptions import FinishedException, TaskDisabledException
from qfluentwidgets import FluentIcon

from src.utils import click_jitter
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade.models import MatchResult, TemplateSpec
from src.utils import (
    game_day_login,
    game_no_picture,
    game_process,
    known_popups,
    login_waiters,
    maintenance_notice,
    scheduled_start,
    sign_in_page,
    task_vision,
    terms_dialog,
    title_screen,
    wait_settings,
)
from src.utils.calibration import FHD_1080
from src.utils.game_day import GAME_TZ
from src.utils.game_process import game_running
from src.utils.colour_check import (
    check_settled,
    distorted_colour_warning,
    last_check,
    remember,
)
from src.utils.home_confirmation import (
    HOME_GACHA_OCR_RELATIVE_ROI,
    grey_picture_gain,
    home_confirmation_passes,
    home_gacha_ocr_with_fallback,
    home_temporary_announcement_detected,
    screen_whitest,
)
from src.utils.image_utils import (
    crop_relative,
)
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.wait_limits import HeldFor
from src.utils import ocr_size, relogin_guard
from src.utils.stop_exc import reraise_if_stopping

REFERENCE_WIDTH = FHD_1080.width
REFERENCE_HEIGHT = FHD_1080.height
PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = PROJECT_ROOT / "recognition-assets" / "template-assets"
# Clear clicks without reaching home before checking whether the game is already in.
CLEAR_CLICKS_BEFORE_RECOVERY = 5
PRELOGIN_STATES = frozenset(
    {"waiting", "browndustx", "waiting_update", "downloading", "terms"}
)
# The game's 「同意《棕色尘埃2》使用条款」 dialog (全部同意 → 开始游戏): the
# player's own agreement, never pressed for them.  Live 10-10 on the 4K PC the
# tool sat 10 minutes on it logging only "state=browndustx".  One frame with it
# already stops every press; two in a row tell the player.
# Words and message live in src/utils/terms_dialog.py (recovery asks too).
TERMS_WORDS = terms_dialog.TERMS_WORDS
AGREE_WORDS = terms_dialog.AGREE_WORDS
AGREE_ALL_WORDS = terms_dialog.AGREE_ALL_WORDS
TERMS_HITS_NEEDED = 2
TERMS_MESSAGE = terms_dialog.TERMS_MESSAGE
# The account sign-in page (sign_in_page.py): said once it stood this long (a
# page passing by says nothing), sent to the phone once nobody came, and a
# run waiting for the login is called off after the last (YES-BD2 PR #142).
SIGN_IN_TELL_SECONDS = 5.0
SIGN_IN_PHONE_SECONDS = 60.0
SIGN_IN_GIVE_UP_SECONDS = 600.0
SIGN_IN_GIVE_UP_NOTE = (
    "一键日常/周常已取消：游戏停在登录账号的画面，等了 {m} 分钟没人登录。"
    "请在游戏里自己登录账号，再按开始。"
)
# A swallowed TOUCH TO START press sat in waiting_loading until the 5-min
# budget ran out: the title still showing this long after the press, on 2
# frames, is pressed again (at most this many presses per login).
LOGIN_RECLICK_AFTER_SECONDS = 5.0
# Home never showed after the login this many times in a row (5 min each):
# the waiting 一键日常/周常 is cancelled with the reason, and only the first
# timeout and the give-up notify (audit #39/#72: it waited and notified
# forever).  The login itself keeps trying.
LOGIN_TIMEOUTS_BEFORE_GIVING_UP = 3
LOGIN_RECLICK_HITS = 2
LOGIN_MAX_CLICKS = 3
# After a login timeout the task went back to 'waiting' and could sit there
# forever with a gated batch never released: no login-screen signal this long
# while a batch waits -> check whether the game is already in (once per span).
PRELOGIN_QUIET_RECOVERY_SECONDS = 180.0
SPECIAL_PAGE_RETRY_SECONDS = 20.0  # s between ways home from one (_already_in_special_page)
IN_GAME_LOOK_SECONDS = 5.0  # s between looks for any other page of the game (_already_in_game_page)
EARLY_HOME_TRIES = 3  # ways home begun by those looks; then only the 180 s check goes on
FISHING_LOOK_SECONDS = 5.0  # s between looks for the fishing boat / 码头 (_already_fishing)
# The check above found the game neither in nor at the login, and the run
# kept waiting with a warning every 3 minutes for as long as the tool stayed
# open (Leo's 4K 桌面分身 2026-12-14 00:53: 一键日常 started on the fishing
# scene, 16 minutes until the tool was closed).  The second quiet span tries
# the way home anyway (harmless presses only, recovery.recover_to_home); the
# third cancels the waiting run with the reason and a 结算 entry.
QUIET_SPANS_BEFORE_GOING_HOME = 2
QUIET_SPANS_BEFORE_GIVING_UP = 3
UNKNOWN_SCREEN_GIVE_UP_NOTE = (
    "一键日常/周常已取消：等了 {m} 分钟，游戏画面一直不是登录画面，也认不出是主页或游戏里的哪个画面，"
    "试着回主页也没回去。请把游戏切到主页再按开始。"
)
# A server notice (「与服务器断开连接。重新开始游戏(-6)」, 「…error:<code>」)
# with its lone 确认: nobody pressed it during the login, on the title or
# after the login press, so 一键日常 waited 36 minutes (Leo's 4K 桌面分身
# 2026-12-10 18:18-18:56).  Its 确认 is pressed (harmless: it only closes
# the notice, known_popups); the same notice this many times within
# SERVER_NOTICE_WINDOW_SECONDS (the account logged in on another PC or
# phone) cancels the waiting run with the reason and stops pressing.
SERVER_NOTICE_PRESSES_MAX = 3
SERVER_NOTICE_WINDOW_SECONDS = 600.0
SERVER_NOTICE_PRESS_GAP_SECONDS = 2.0
SERVER_NOTICE_GIVE_UP_NOTE = (
    "一键日常/周常已取消：{note}，{m} 分钟内按了 {n} 次「确认」重新登录还是一样。"
    "如果这个账号在别的电脑或手机上登录着，先退出那边，再按开始。"
)
# Dropped again soon after the login that followed a drop: the account is
# played somewhere else, and logging in once more throws that side out
# (relogin_guard.py).
ACCOUNT_ELSEWHERE_NOTE = (
    "重新登录后 {m} 分钟内又和服务器断线，多半是同一个账号在别的电脑或手机上登录了。"
    "工具不再抢登录，先停下来。请先退出那边的游戏，再按开始。"
)
# A player 2026-12-06 「全屏游戏打开工具会掉帧」: with nobody waiting for a
# login, the look went on every ~1.2 s for as long as the game stayed off the
# login screen and 主页 (the player playing), each look reading the WHOLE
# picture; on Leo's 4K PC (240 fps fullscreen) the game's 1% low fell to
# 48 fps and the PC's CPU went 26 % -> 59 %.  Leo 「沒在登入當然要停掉阿」:
# no run waiting, the game opened longer ago than its opening may take
# (_game_gone_limit) and no login screen this long -> stop looking until the
# game is opened again, a run waits for the login, or 开始 starts one over.
IDLE_REST_QUIET_SECONDS = 60.0
# A run waiting for the login while the game is gone (closed by the player,
# a crash, or it never opened): after the longest the game's opening may take
# plus this, the run is cancelled.  Before, it stayed waiting with the tool
# open, and the next time the player opened the game, hours later, the
# login released it and 一键日常 started by itself (YES-BD2 #70, 2026-11-04).
GAME_GONE_EXTRA_SECONDS = 60
# Leo's 4K 桌面分身 2026-11-20: the game ran but drew nothing (picture size
# 0, flat colours flashing), so no login page or 主页 ever showed and
# 一键日常 waited 21 minutes (game_no_picture.py).  Once proven, the game is
# closed and opened again, this many times for one waiting run; still no
# picture after that cancels the run with the reason.
NO_PICTURE_REOPENS_MAX = 1
NO_PICTURE_REOPEN_NOTE = (
    "游戏画不出画面（{proof}，已 {s} 秒），一键日常/周常在等登录，"
    "关掉游戏重开一次。"
)
NO_PICTURE_GIVE_UP_NOTE = (
    "一键日常/周常已取消：游戏重开后还是画不出画面（{proof}）。"
    "请关掉游戏自己重开，看得到画面后再按开始。"
)
GAME_GONE_NOTE = (
    "一键日常/周常已取消：在等游戏登录时，游戏关掉了，{m} 分钟都没再打开。"
    "下次打开游戏不会自己开始跑，要跑请再按开始。"
)
# YES-BD2 #75 (2026-11-09): the title up without its TOUCH TO START words
# (a player: after a slow load the title goes into a standby that hides them
# for good).  Once the spinner's 「啟動遊戲中」 is gone and the words are still
# missing this long (the 10 s stuck limit), the blank upper middle is tapped:
# any tap on the title logs in (live 2K 2026-11-09).  At most this many
# taps, this far apart; then the player is told and the look goes on.
TITLE_WAKE_AFTER_SECONDS = 10.0
TITLE_WAKE_TAP_GAP_SECONDS = 10.0
TITLE_WAKE_TAPS_MAX = 3
# The title gone this soon after a wake tap: that tap started the login.
# Gone means unseen this long (longer than the miss grace): a few misread
# looks are not a login.
TITLE_LEFT_AFTER_TAP_SECONDS = 30.0
TITLE_GONE_AFTER_TAP_SECONDS = 5.0
TITLE_WAKE_FAILED_MESSAGE = (
    "游戏开机画面一直没有出现「TOUCH TO START」（可能进了待机），"
    "工具点了 {n} 次画面上方空白处也没进去。请自己点一下游戏画面，点完工具会接着登录。"
)
# Two looks at the 公告事项 saying 维护 before the game is closed.
MAINTENANCE_HITS_NEEDED = 2
CONFIRM_WORDS = ("确认", "確認", "확인", "ok")
# 繁中 writes 「下載中 3.61%」: a 4.2 GB update passed for an unknown screen, the
# way home was tried on it, and in time the run would have been given up (2K
# clone 2026-12-31).  The English word is a guess, not seen yet.
DOWNLOADING_WORDS = ("正在下载", "下载中", "downloading")
DOWNLOAD_PROGRESS_PATTERN = re.compile(
    r"(?<!\d)(?:100(?:[.,]0+)?|\d{1,2}(?:[.,]\d+)?)\s*[%％]"
)



def login_gated_classes() -> tuple:
    """The runs that wait for this login and that it starts again when it is
    done: 一键日常/周常, and 自动钓鱼 that met the title screen (4K 12-19:
    fishing ended there, the login went on alone and the player had to press
    开始 again), 魂之盘 likewise."""
    classes = []
    try:
        from src.tasks.DailyBatchTask import DailyBatchTask, WeeklyBatchTask

        classes += [DailyBatchTask, WeeklyBatchTask]
    except ImportError:  # pragma: no cover - 任务注册表缺失时的极端场景
        pass
    try:
        from src.tasks.FishingTask import FishingTask

        classes.append(FishingTask)
    except ImportError:  # pragma: no cover
        pass
    try:
        from src.tasks.SoulWagerTask import SoulWagerTask

        classes.append(SoulWagerTask)
    except ImportError:  # pragma: no cover
        pass
    return tuple(classes)

class AutoLoginTask(BaseBD2Task):
    # Polled by the executor every second; keeps no 问题摘要 record.
    runs_by_itself = True

    status_keys = [
        "阶段",
        "内部状态",
        "最后动作",
        "状态",
        "BrownDustX",
        "BrownDustX 阈值",
        "BrownDustX 像素",
        "BrownDustX 像素阈值",
        "BrownDustX OCR",
        "BrownDustX Confirm",
        "BrownDustX Confirm 阈值",
        "BrownDustX Confirm 像素",
        "BrownDustX Confirm 像素阈值",
        "BrownDustX Confirm OCR",
        "BrownDustX Confirm 点击",
        "登录页 OCR",
        "更新下载",
        "下载进度",
        "更新下载点击",
        "TOUCH TO START",
        "TOUCH TO START 阈值",
        "加载页面",
        "加载页面阈值",
        "小屋按钮",
        "小屋按钮阈值",
        "小屋按钮遮挡阈值",
        "小屋亮度比例",
        "小屋亮度比例阈值",
        "主页抽抽乐 OCR",
        "主页 OCR 阈值",
        "主页 UI 等待宽限秒数",
        "主页连续确认秒数",
        "BDXConfirm 点击 X 百分比",
        "BDXConfirm 点击 Y 百分比",
        "登录按钮点击 X 百分比",
        "登录按钮点击 Y 百分比",
        "小屋按钮点击 X 百分比",
        "小屋按钮点击 Y 百分比",
        "公告清理点击 X 百分比",
        "公告清理点击 Y 百分比",
        "画面颜色",
        "画面",
        "匹配错误",
        "Log",
        "Warning",
        "Error",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "自动登录游戏"
        self.description = "游戏启动后自动登录游戏"
        self.icon = FluentIcon.ACCEPT
        self.visible = True
        self.trigger_interval = 1.0
        self.default_config.update(
            {
                "_enabled": True,
                "BrownDustX 阈值": 0.82,
                "BrownDustX 像素阈值": 0.86,
                "BrownDustX Confirm 阈值": 0.82,
                "BrownDustX Confirm 像素阈值": 0.86,
                "BrownDustX OCR 阈值": 0.2,
                "TOUCH TO START 阈值": 0.78,
                "加载页面阈值": 0.72,
                "小屋按钮阈值": 0.78,
                "小屋按钮遮挡阈值": 0.62,
                "小屋亮度比例阈值": 0.75,
                "主页 OCR 阈值": 0.2,
                "主页 UI 等待宽限秒数": 15.0,
                "主页连续确认秒数": 3.0,
                "登录后主页总等待秒数": 300.0,
                "登录超时重试间隔秒数": 60.0,
                "BDXConfirm 点击 X 百分比": 50.0,
                "BDXConfirm 点击 Y 百分比": 67.5926,
                "登录按钮点击 X 百分比": 72.2396,
                "登录按钮点击 Y 百分比": 65.0926,
                "小屋按钮点击 X 百分比": 8.6979,
                "小屋按钮点击 Y 百分比": 14.3519,
                "公告清理点击 X 百分比": 8.8020833333,
                "公告清理点击 Y 百分比": 56.9444444444,
            }
        )
        # 点击位置是脚本作者标定的固定值，不属于日常可调项；值保留、行隐藏。
        for key in self.default_config:
            if key.endswith("百分比"):
                self.config_type[key] = {"hidden": True}
        self._templates: dict[str, np.ndarray] = {}
        self._template_masks: dict[str, np.ndarray | None] = {}
        self._state = "waiting"
        self._home_bright_since: float | None = None
        self._login_clicked_at: float | None = None
        # The title screen's login pressed by this task.  _login_clicked_at is
        # only the start of the wait: clearing a popup on an open game sets it too.
        self._title_pressed_at: float | None = None
        self._waiting_home_since: float | None = None
        self._login_retry_not_before = 0.0
        self._login_timeouts = 0
        self._last_clear_click_at = 0.0
        self._clear_clicks = 0
        self._last_confirm_click_at = 0.0
        self._last_download_click_at = 0.0
        self._no_login_signal_since: float | None = None
        self._login_clicks = 0
        self._touch_still_hits = 0
        self._title_held = HeldFor()
        self._wake_taps = 0
        self._wake_tapped_at: float | None = None
        self._wake_failed_warned = False
        self._finished = False
        self._game_gone_since: float | None = None
        self._missing_template_names: set[str] = set()
        self._match_error_names: set[str] = set()
        self._match_pause_until = 0.0
        self._terms_hits = 0
        self._terms_warned = False
        self._forget_sign_in()
        self._maintenance_hits = 0
        self._maintenance_warned = False
        self._no_picture = game_no_picture.NoPictureWatch()
        self._no_picture_reopens = 0
        self._rest_pids: frozenset[int] | None = None

    def on_create(self):
        self._enabled = bool(self.config.get("_enabled", True))
        self._set_stage("等待登录页")
        self._set_action("自动登录已启用，等待启动游戏后的画面识别。")

    def enable(self):
        was_enabled = self._enabled
        super().enable()
        self.config["_enabled"] = True
        if not was_enabled and self._finished:
            self._reset_login_state("自动登录已重新启用，等待启动游戏后的画面识别。")

    def disable(self):
        super().disable()
        self.config["_enabled"] = False
        # 用户停用自动登录后不再有人放行挂起的批次，立即放行让其自行确认主页。
        self._release_login_gated_batch()

    def _release_login_gated_batch(self) -> None:
        """放行因等待自动登录而挂起的一键完成日常/周常，和在标题画面开始的单项任务。"""
        for batch_class in login_gated_classes():
            batch_class.release_after_login(self.executor)
        for task in single_runs_waiting(self.executor):
            type(task).release_after_login(self.executor, task)

    def should_trigger(self):
        # The base class first: it notes when the task last had its turn, and
        # ok-script sleeps until the next one from that.  With 「finished」
        # asked first the note stayed old, the sleep came out as 0 and the
        # tool looped ~860 times a second for as long as it stood open
        # (2026-12-22).
        if not super().should_trigger():
            return False
        if self._finished:
            return False
        if self._resting():
            return False
        return not self._game_closed()

    def _resting(self) -> bool:
        """Stopped looking (_rest_when_nobody_waits): True while it stays so.

        Looks again once a run waits for the login, or the game is not the
        same opening any more (closed, or closed and opened again).
        """
        rest = getattr(self, "_rest_pids", None)
        if rest is None:
            return False
        if self._run_waits_for_login():
            reason = "有任务在等登录，重新开始识别登录画面。"
        else:
            opened = game_process.game_opened()
            if (opened[0] if opened is not None else frozenset()) == rest:
                return True
            reason = "游戏重新打开了，重新开始识别登录画面。"
            relogin_guard.guard.start_over()
        self.wake_from_rest(reason)
        return False

    def wake_from_rest(self, reason: str = "按了开始，重新开始识别登录画面。") -> bool:
        """Look again after _rest_when_nobody_waits; True when it was resting.

        Also called on 开始 (actions.start), a 桌面分身 job and a run that saw
        the title screen (recovery), as the 「游戏重新打开或按开始跑任务时再看」
        the rest promises.
        """
        # A new start (开始, a 桌面分身 job) presses a server notice again.
        self._server_notice_presses = []
        if getattr(self, "_rest_pids", None) is None:
            return False
        self._rest_pids = None
        self._no_login_signal_since = None
        self._set_stage("等待登录页")
        self._set_action(reason)
        self.log_info(f"自动登录：{reason}")
        return True

    def _rest_when_nobody_waits(self) -> bool:
        """No run waits for a login and the game was opened long ago, with no
        login screen for IDLE_REST_QUIET_SECONDS: stop looking (True).

        The player is playing: every look read the whole picture about once a
        second and slowed a fullscreen game (IDLE_REST_QUIET_SECONDS).  A game
        still within its opening time is looked at as before, and so is a game
        whose opening time cannot be told.
        """
        since = getattr(self, "_no_login_signal_since", None)
        if since is None or monotonic() - since < IDLE_REST_QUIET_SECONDS:
            return False
        if self._run_waits_for_login():
            return False
        opened = game_process.game_opened()
        if opened is None:
            return False
        pids, started = opened
        if not pids or started is None:
            return False
        if wall_time() - started < self._game_gone_limit():
            return False
        self._rest_pids = pids
        self._set_stage("暂停识别")
        self._set_action(
            "没有任务在等登录，游戏也早就开着：先不看画面，"
            "游戏重新打开或按开始跑任务时再看。"
        )
        self.log_info(
            f"自动登录：{IDLE_REST_QUIET_SECONDS:.0f} 秒没看到登录画面，也没有任务在等登录，"
            "游戏早就开着：暂停识别，游戏重新打开或有任务等登录时再看。"
        )
        return True

    def _game_closed(self) -> bool:
        """The game is not running: nothing to log into, so no check at all.

        YES-BD2 issue #28 (2026-10-15): with the game closed every check sat
        4 s in ok-script's frame wait as the current task, so 首页 showed
        「正在跑：自动登录游戏」 over and over, and a 开始 pressed then was
        only queued behind it (ok-script's start skips opening the game while
        another task is current): the game never opened.
        """
        if game_running() is not False:  # running, or cannot tell
            self._game_gone_since = None
            return False
        watch = getattr(self, "_no_picture", None)
        if watch is not None:
            # A gone game drew nothing for that process only: the next
            # opening gets its own full time before it is closed again
            # (Codex P2 on #609).
            watch.reset()
        if self._state != "waiting":
            # Closed mid-login: the next opening logs in from the start.
            self._reset_login_state()
        self._set_stage("等待游戏启动")
        self._set_action("游戏没开，按开始会打开游戏并自动登录。")
        self._cancel_run_when_game_stays_gone()
        return True

    def _game_gone_limit(self) -> float:
        """The longest the game's opening may take (设置 → 网络慢时的等待),
        plus a minute: a run opening the game is never cancelled under it."""
        start = wait_settings.get(wait_settings.START_TIMEOUT)
        rounds = 1 + wait_settings.get(wait_settings.START_RETRIES)
        return float(start * rounds + GAME_GONE_EXTRA_SECONDS)

    def _cancel_run_when_game_stays_gone(self) -> None:
        """A run waiting for this login, with the game gone too long: cancel it.

        Nothing else ends that wait while the tool stays open, so the next
        opening of the game, by the player and maybe hours later, logged in
        and started the run with nobody pressing 开始 (YES-BD2 #70).
        """
        if not self._gated_batch_waiting():
            self._game_gone_since = None
            return
        now = monotonic()
        since = getattr(self, "_game_gone_since", None)
        if since is None:
            self._game_gone_since = now
            return
        limit = self._game_gone_limit()
        if now - since < limit:
            return
        self._game_gone_since = None
        if self._cancel_login_gated_batches():
            scheduled_start.mark_run_pending(False)
            if not bool(self.config.get("_enabled", False)):
                # It logged in for that run only (自动登录游戏 off): it must
                # not log in when the player opens the game later either.
                self._enabled = False
            self.log_warning(
                f"自动登录：{GAME_GONE_NOTE.format(m=max(1, round(limit / 60)))}",
                notify=True,
            )

    def run(self):
        if self._finished:
            return False

        if self._login_retry_not_before and monotonic() < self._login_retry_not_before:
            return False

        try:
            frame = self.capture_frame()
        except RuntimeError:
            if self._state == "waiting":
                self._set_stage("等待游戏启动")
                self._set_action("游戏窗口尚未就绪，等待脚本自动启动游戏。")
            return False

        if self._game_draws_nothing(frame):
            return False

        if self._state in PRELOGIN_STATES:
            confirmed, _button, _spec, _ratio, _gacha_text = (
                self._home_confirmation_signals(frame)
            )
            if confirmed:
                self._check_capture_colours(frame)
                self.mark_logged_in()
                self._finished = True
                self._state = "done"
                self._release_login_gated_batch()
                self._set_stage("已完成")
                self._set_action("主页三项信号已确认，跳过自动登录。")
                self.log_info(
                    "自动登录：已经在主页，不用再登录。",
                    notify=True,
                )
                return False
            if self._clear_covered_home_for_waiting_run(_button, _spec, _ratio, _gacha_text):
                return False

        if self._state in ("clearing", "waiting_loading", "loading", "waiting_home"):
            boxes, _text = self._login_page_ocr(frame)
            if self._terms_dialog_blocks(boxes):
                # Waiting on the player is not the game failing to load.
                if self._login_clicked_at is not None:
                    self._login_clicked_at = monotonic()
                return False
            if self._server_notice_blocks(boxes):
                return False
            if self._sign_in_blocks(boxes):
                return False
            if self._wordless_title_back(frame, boxes):
                return False

        if self._state == "clearing":
            # clearing 帧不经过 _wait_loading_then_home 的超时检查，必须
            # 在这里补上登录后总等待预算，超时走统一的重置+退避。
            now = monotonic()
            if self._login_wait_timed_out(now):
                self._handle_login_wait_timeout(now)
                return False
            return self._clear_popups_until_home(frame)
        if self._state in ("waiting_loading", "loading", "waiting_home"):
            return self._wait_loading_then_home(frame)

        return self._wait_browndustx_then_login(frame)

    def mark_logged_in(self) -> None:
        self._forget_sign_in()
        self._no_picture_reopens = 0
        self._server_notice_presses = []
        relogin_guard.guard.logged_in()
        clicked = getattr(self, "_title_pressed_at", None)
        if clicked is not None:
            # In from the title screen, not found already on 主页: the game
            # has the counts of the day this login was pressed on.
            game_day_login.note_login(wall_time() - (monotonic() - clicked))
        super().mark_logged_in()

    def _game_draws_nothing(self, frame) -> bool:
        """The game runs but draws nothing while a run waits for this login
        (game_no_picture.py): open it again once, then give the run up.
        True when this look was handled so.

        Only with 一键日常/周常 waiting: the tool owns the game then.  A
        player who just has 自动登录 on keeps their game untouched.
        """
        watch = getattr(self, "_no_picture", None)
        if watch is None:
            watch = self._no_picture = game_no_picture.NoPictureWatch()
        if not self._gated_batch_waiting():
            watch.reset()
            return False
        if watch.look(frame):
            return self._reopen_game_without_picture(watch)
        if watch.since is not None:
            self.info_set("画面", f"{watch.proof}（{watch.held_for():.0f} 秒）")
        return False

    def _reopen_game_without_picture(self, watch) -> bool:
        """Proven: close the game and open it again, or give the run up."""
        proof, held = watch.proof, watch.held_for()
        watch.reset()
        self.info_set("画面", f"游戏画不出画面：{proof}")
        if int(getattr(self, "_no_picture_reopens", 0) or 0) >= NO_PICTURE_REOPENS_MAX:
            self._no_picture_reopens = 0
            if self._cancel_login_gated_batches():
                scheduled_start.mark_run_pending(False)
            self._set_stage("游戏画不出画面")
            self._set_action("重开后还是画不出画面，已取消这次执行。")
            self.log_warning(
                f"自动登录：{NO_PICTURE_GIVE_UP_NOTE.format(proof=proof)}", notify=True
            )
            return True
        self._no_picture_reopens = int(getattr(self, "_no_picture_reopens", 0) or 0) + 1
        self.log_warning(
            f"自动登录：{NO_PICTURE_REOPEN_NOTE.format(proof=proof, s=round(held))}",
            notify=True,
        )
        if not game_process.close_game():
            self._no_picture_reopens = 0
            if self._cancel_login_gated_batches():
                scheduled_start.mark_run_pending(False)
            self._set_stage("游戏画不出画面")
            self._set_action("游戏关不掉，已取消这次执行。")
            self.log_warning(
                "自动登录：一键日常/周常已取消：游戏画不出画面，按 Alt+F4 也关不掉。"
                "请自己关掉游戏重开，看得到画面后再按开始。",
                notify=True,
            )
            return True
        self._reset_login_state("游戏画不出画面，已关掉重开，等待登录页。")
        self._set_stage("游戏画不出画面，重开中")
        self._open_game_again()
        return True

    def _open_game_again(self) -> None:
        """Open the game the way a start does when it is closed."""
        try:
            from ok import og

            og.app.start_controller.start(None)
        except Exception as exc:
            reraise_if_stopping()
            self.log_error("自动登录：重新打开游戏失败。", exc)

    def finish_in_game(self) -> bool:
        """Mark login done when the game is already inside (brought home by
        the batch that was waiting for it); True when it was pending."""
        if self._finished or self._state not in PRELOGIN_STATES:
            return False
        self.mark_logged_in()
        self._finished = True
        self._state = "done"
        self._set_stage("已完成")
        self._set_action("游戏已在游戏内，回到主页后跳过自动登录。")
        self.log_info("自动登录：游戏已在游戏内（不在主页），已回到主页，跳过登录流程。")
        return True

    def _wait_browndustx_then_login(self, frame) -> bool:
        if self._state not in ("waiting", "browndustx"):
            # A confirm / update / download step was seen: the login screen is up.
            self._no_login_signal_since = None
            self._quiet_spans = 0
            self._early_home_tries = 0
        boxes, login_text = self._login_page_ocr(frame)
        if self._maintenance_blocks(boxes, login_text):
            return False
        if self._terms_dialog_blocks(boxes):
            return False
        if self._server_notice_blocks(boxes):
            return False
        if self._leave_account_to_other_side():
            return False
        download_button = self._find_update_download_button(boxes)
        if download_button is not None:
            self._handle_update_download_prompt(download_button)
            return False

        progress = self._download_progress_text(boxes)
        if progress:
            self._state = "downloading"
            self.info_set("更新下载", "正在下载")
            self.info_set("下载进度", progress)
            self.info_set("BrownDustX", "-")
            self.info_set("BrownDustX 像素", "-")
            self.info_set("BrownDustX Confirm", "-")
            self.info_set("BrownDustX Confirm 像素", "-")
            self.info_set("BrownDustX Confirm OCR", "-")
            self.info_set("TOUCH TO START", "-")
            self._set_stage("更新下载中")
            self._set_action(f"检测到游戏数据正在下载，当前进度 {progress}，继续等待。")
            self.log_info(f"自动登录：游戏数据正在下载，progress={progress}")
            return False

        if self._sign_in_blocks(boxes):
            return False

        browndustx = self._match(frame, BROWNDUSTX_TEMPLATE)
        self.info_set("BrownDustX", f"{browndustx.score:.3f}")
        self.info_set("BrownDustX 像素", f"{browndustx.pixel_score:.3f}")

        # Confirm must be checked independently. The BrownDustX panel contains
        # version-dependent text, so its coarse template cannot gate the stable
        # Confirm button.
        confirm = self._match(frame, CONFIRM_TEMPLATE)
        self.info_set("BrownDustX Confirm", f"{confirm.score:.3f}")
        self.info_set("BrownDustX Confirm 像素", f"{confirm.pixel_score:.3f}")
        if self._is_browndustx_confirm(frame, confirm):
            self._handle_browndustx_confirm_match(confirm)
            return False

        confirm_box = self._find_browndustx_confirm_ocr_box(boxes)
        if confirm_box is not None:
            self.info_set("BrownDustX Confirm OCR", getattr(confirm_box, "name", "CONFIRM"))
            self._handle_browndustx_confirm_ocr(confirm_box)
            return False

        touch_to_start = self._match(frame, TOUCH_TO_START_TEMPLATE)
        self.info_set("TOUCH TO START", f"{touch_to_start.score:.3f}")
        self.info_set("加载页面", "-")
        self.info_set("小屋按钮", "-")
        if self._passes(touch_to_start, TOUCH_TO_START_TEMPLATE):
            self.info_set("更新下载", "-")
            self.info_set("下载进度", "-")
            self._click_login_after_touch(touch_to_start)  # 不用确认：登录轮询里画面还在会再点（_touch_to_start_still_shown）
            return False

        if self._title_without_touch(frame, boxes):
            return False

        if self._is_browndustx_present(browndustx):
            self._state = "browndustx"
            self.info_set("BrownDustX OCR", login_text or "-")
            self._set_stage("BrownDustX 加载")
            self._set_action("等待 BrownDustX Confirm、更新下载提示或 TOUCH TO START。")
        elif self._state == "downloading":
            self._set_stage("等待更新下载完成")
            self._set_action("当前帧未读取到下载进度，等待下载转场或 TOUCH TO START。")
        elif self._state == "waiting_update":
            self._set_stage("等待更新或登录页")
            self._set_action("Confirm 已处理，等待更新下载提示或 TOUCH TO START。")
        else:
            self._state = "waiting"
            self._set_stage("等待登录页")
            self._set_action("等待 BrownDustX、Confirm、更新下载提示或 TOUCH TO START。")
        if self._state == "waiting" and self._already_fishing(frame):
            return False
        # A dark fight can pass for the BrownDustX panel by its pixels.
        if self._state in ("waiting", "browndustx") and self._already_in_special_page(frame, boxes):
            return False
        if self._state in ("waiting", "browndustx") and self._already_in_game_page(login_text):
            return False
        if self._state in ("waiting", "browndustx") and (
            self._quiet_prelogin_recovery() or self._rest_when_nobody_waits()
        ):
            return False
        self.log_info(
            "自动登录：登录前等待中，"
            f"browndustx={browndustx.score:.3f}, confirm={confirm.score:.3f}, "
            f"touch={touch_to_start.score:.3f}, state={self._state}"
        )
        return False

    def _maintenance_blocks(self, boxes: list, text: str) -> bool:
        """The 公告事项 says 维护: True while it is handled here.

        Leo 2026-10-22 「看到這視窗 就直接關掉 送通知就好」 (重點字 維護):
        during the maintenance time a run waiting for this login is cancelled,
        the game closed and the player told.  The notice ahead of the day
        (now outside its time) is only closed with 确认, and the login goes on.
        A game the player opened with no run waiting is left open: one note.
        Only on the login screen (Leo 「只有登入畫面喔 不要點進去看到彈窗公告也判定」):
        a 公告 inside the game is never looked at here.
        """
        now = datetime.now(GAME_TZ)
        notice = maintenance_notice.read(text, now)
        if notice is None:
            self._maintenance_hits = 0
            return False
        if not notice.now_in(now):
            self._maintenance_hits = 0
            return self._press_notice_confirm(boxes)  # 不用确认：登录轮询里公告还在每 2 秒再按
        self._maintenance_hits = getattr(self, "_maintenance_hits", 0) + 1
        if self._maintenance_hits < MAINTENANCE_HITS_NEEDED:
            return True
        self._no_login_signal_since = None
        self._set_stage("游戏维护中")
        if not self._gated_batch_waiting():
            if not getattr(self, "_maintenance_warned", False):
                self._maintenance_warned = True
                self._set_action(maintenance_notice.waiting_message(notice))
                self.log_warning(
                    f"自动登录：{maintenance_notice.waiting_message(notice)}", notify=True
                )
            return True
        self._close_for_maintenance(notice)
        return True

    def _press_notice_confirm(self, boxes: list) -> bool:
        """A 公告 about a later maintenance: 确认 closes it (harmless).

        True when the 确认 is there (pressed, or pressed a moment ago).
        """
        button = next(
            (
                box
                for box in boxes
                if self._normalize_ocr_text(getattr(box, "name", "")) in CONFIRM_WORDS
            ),
            None,
        )
        if button is None:
            return False
        now = monotonic()
        if now - self._last_confirm_click_at < 2.0:
            return True
        self._set_stage("关闭维护预告")
        self._set_action("公告说的是之后的维护，按确认后接着登录。")
        self.log_info("自动登录：公告事项是之后的维护预告，按确认。")
        if self._click_ocr_box_center(button, status_key="公告确认点击", after_sleep=1.0):  # 不用确认：登录轮询里公告还在每 2 秒再按
            self._last_confirm_click_at = now
        return True

    def _close_for_maintenance(self, notice: "maintenance_notice.Notice") -> None:
        """Cancel the waiting run, close the game, and leave a report saying why."""
        from src.tasks import run_report

        label = self._gated_batch_label()
        scheduled = scheduled_start.take_run_pending()
        self._cancel_login_gated_batches()
        try:
            closed = game_process.close_game()
        except Exception as exc:  # pragma: no cover - never let closing hide the notice
            self.log_error("自动登录：维护中关闭游戏失败。", exc)
            closed = False
        note = maintenance_notice.message(notice, closed)
        self._set_action(note)
        if run_report.active() is None:
            # The 结算 page and the 跑完通知 read it like any run's result.
            run_report.begin(label, "游戏维护", [])
            if scheduled:
                run_report.mark("scheduled", True)
            run_report.mark("maintenance", True)
            run_report.set_notice(note)
            run_report.finish(run_report.ENDED_SETUP)
        self.log_warning(f"自动登录：{note}", notify=True)
        self._reset_login_state("游戏维护中，已取消这次执行。")
        self._maintenance_hits = 0

    def _gated_batch_label(self) -> str:
        for batch_class in login_gated_classes():
            batch = self.executor.get_task_by_class(batch_class)
            if batch is not None and getattr(batch, "_start_after_login", False):
                return str(
                    getattr(batch, "batch_label", "") or getattr(batch, "login_wait_label", "") or "一键完成日常"
                )
        singles = single_runs_waiting(self.executor)
        return str(singles[0].name) if singles else "一键完成日常"

    def _terms_dialog_blocks(self, boxes: list) -> bool:
        """The terms dialog is up: press nothing, and say why on 2 frames."""
        if not self._is_terms_dialog(boxes):
            if getattr(self, "_terms_hits", 0) and self._state == "terms":
                self._state = "waiting"
                self.log_info("自动登录：使用条款的窗口已经关掉，接着登录。")
            self._terms_hits = 0
            self._terms_warned = False
            return False
        self._terms_hits = getattr(self, "_terms_hits", 0) + 1
        if self._terms_hits < TERMS_HITS_NEEDED:
            return True
        if self._state in ("waiting", "browndustx", "waiting_update", "downloading"):
            self._state = "terms"
        self._no_login_signal_since = None
        self.info_set("状态", "等你同意使用条款")
        self._set_stage("等你同意使用条款")
        self._set_action(TERMS_MESSAGE)
        if not getattr(self, "_terms_warned", False):
            self._terms_warned = True
            self.log_warning(f"自动登录：{TERMS_MESSAGE}", notify=True)
            self._tell_waiting_batches(f"{TERMS_MESSAGE}按完自动开始。")
        return True

    def _is_terms_dialog(self, boxes: list) -> bool:
        return terms_dialog.shown(boxes)

    def waiting_on_terms(self) -> bool:
        """The terms dialog showed on the last looks (2 in a row) and the
        login waits for the player to agree.  A run waiting for this login
        must not start then: its way home presses Esc, which closes the game
        on that dialog (live 4K 桌面分身 2026-12-06)."""
        if getattr(self, "_finished", False):
            return False
        return int(getattr(self, "_terms_hits", 0) or 0) >= TERMS_HITS_NEEDED

    def _forget_sign_in(self) -> None:
        self._sign_in_since: float | None = None
        self._sign_in_run = self._sign_in_told = self._sign_in_phoned = self._sign_in_missed = False

    def _sign_in_blocks(self, boxes: list) -> bool:
        """The game asks for the account (sign_in_page.py): press nothing and
        say so; the login goes on by itself once the player signed in.

        Before, only the quiet checks spoke: a general line after 3 minutes,
        back, H and Esc after 6, the run called off after 9."""
        since = getattr(self, "_sign_in_since", None)
        if not sign_in_page.shown(boxes):
            if since is None:
                return False
            if not boxes and not self._sign_in_missed:
                self._sign_in_missed = True  # one look that read nothing
                return True
            told = self._sign_in_told
            self._forget_sign_in()
            if told:
                self.info_set("状态", "等待自动登录完成")
                self._tell_waiting_batches("等待自动登录完成")
                self.log_info("自动登录：登录账号的画面过去了，接着登录。")
            return False
        now = monotonic()
        waits = self._run_waits_for_login()
        if since is None or (waits and not self._sign_in_run):
            # First look, or 开始 pressed on a page that stood here before:
            # that run gets its own reminder and its own ten minutes.
            self._forget_sign_in()
            self._sign_in_since = since = now
        self._sign_in_run, self._sign_in_missed = waits, False
        # Waiting on the player is neither a quiet screen nor a slow loading.
        self._no_login_signal_since = None
        self._quiet_spans = 0
        if self._login_clicked_at is not None:
            self._login_clicked_at = now
        held = now - since
        if held < SIGN_IN_TELL_SECONDS:
            return True
        self.info_set("状态", "等你登录游戏账号")
        self._set_stage("等你登录游戏账号")
        self._set_action(sign_in_page.SIGN_IN_MESSAGE)
        if not self._sign_in_told:
            self._sign_in_told = True
            self.log_warning(f"自动登录：{sign_in_page.SIGN_IN_MESSAGE}", notify=True)
            self._tell_waiting_batches(sign_in_page.SIGN_IN_MESSAGE)
        if waits and held >= SIGN_IN_PHONE_SECONDS and not self._sign_in_phoned:
            # Nobody may be at the PC (定时启动).
            self._sign_in_phoned = True
            from src.utils import run_notify

            run_notify.after_problem(run_notify.SIGN_IN_NEEDED)
        if held >= SIGN_IN_GIVE_UP_SECONDS and self._gated_batch_waiting():
            self._cancel_with_report(
                "等你登录账号", SIGN_IN_GIVE_UP_NOTE.format(m=round(SIGN_IN_GIVE_UP_SECONDS / 60))
            )
        return True

    def waiting_on_sign_in(self) -> bool:
        """The sign-in page stands and the player was told: a run waiting for
        this login must not start on it (its way home would press Esc)."""
        return not getattr(self, "_finished", False) and bool(getattr(self, "_sign_in_told", False))

    def _tell_waiting_batches(self, status: str) -> None:
        for batch_class in login_gated_classes():
            batch = self.executor.get_task_by_class(batch_class)
            if batch is not None and getattr(batch, "_start_after_login", False):
                batch.info_set("状态", status)

    def _quiet_prelogin_recovery(self) -> bool:
        """No login screen for long while a batch waits: maybe already in game."""
        now = monotonic()
        since = getattr(self, "_no_login_signal_since", None)
        if since is None:
            self._no_login_signal_since = now
            return False
        if now - since < PRELOGIN_QUIET_RECOVERY_SECONDS or not self._run_waits_for_login():
            return False
        # Re-armed: at most one check per quiet span, never a loop of presses.
        self._no_login_signal_since = now
        self.log_info(
            f"自动登录：{PRELOGIN_QUIET_RECOVERY_SECONDS:.0f} 秒未识别到登录页，"
            "检查游戏是否已在游戏内。"
        )
        if self._finish_by_recovery():
            return True
        # Only with nothing of the login on screen at all: the BrownDustX
        # panel (state browndustx) is the login going on, however long.
        spans = getattr(self, "_quiet_spans", 0) + 1 if self._state == "waiting" else 0
        self._quiet_spans = spans
        if spans >= QUIET_SPANS_BEFORE_GIVING_UP:
            self._give_up_unknown_screen(spans * PRELOGIN_QUIET_RECOVERY_SECONDS)
            return True
        if spans >= QUIET_SPANS_BEFORE_GOING_HOME and self._go_home_anyway():
            return True
        self.log_warning(
            "自动登录：长时间未识别到登录页，也未确认在游戏内；"
            f"{self._waiting_run_name()}仍在等待登录完成，请检查游戏画面。",
            notify=True,
        )
        # Nobody may be at the PC (定时启动): the 跑完通知 says so too.
        from src.utils import run_notify

        run_notify.after_problem(run_notify.LOGIN_STUCK)
        return False

    def _already_fishing(self, frame) -> bool:
        """The game stands on the fishing boat or the 码头: long past login.

        Live 4K clone 2026-12-11 (自动钓鱼 round 10): the tool was opened
        again while the game stood on the boat; 自动钓鱼 waited the clone's
        full ten minutes for this login (twice).  Those screens have no login
        words, no page title and none of the navigator's pages, so only the
        180 s quiet check with a batch waiting ever looked.  Looked at every
        FISHING_LOOK_SECONDS; a waiting batch is taken home as before, a
        single task (自动钓鱼 starts right there) just goes on."""
        now = monotonic()
        if now < getattr(self, "_fishing_look_at", 0.0):
            return False
        self._fishing_look_at = now + FISHING_LOOK_SECONDS
        from src.tasks import recovery

        try:
            where = recovery.fishing_screen(recovery.Vision(self), frame)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            return False
        if not where:
            return False
        return self._past_login_at(f"钓鱼{'码头' if where == 'dock' else '场景'}")

    def _already_in_special_page(self, frame, boxes: list) -> bool:
        """The game stands on a special gameplay page (魂之盘, 塔洛斯, 魔兽,
        无限抽抽乐 ...): long past login, like the fishing boat above.

        Player 2026-12-29: 魂之盘 left on its page, the tool started the next
        day 「卡住…不会返回主页」.  A fight or its result has no page title,
        so the waiting run only got its first look after 180 s and was called
        off after nine minutes.  ``boxes`` is the whole-frame read this round
        made anyway.  Two reads in a row: one misread never ends the login."""
        from src.utils import special_pages

        where = special_pages.name(boxes, frame.shape[0]) if boxes else ""
        before, self._special_page_seen = getattr(self, "_special_page_seen", ""), where
        now = monotonic()
        if not where or not before or now < getattr(self, "_special_page_retry_at", 0.0):
            return False
        self._special_page_retry_at = now + SPECIAL_PAGE_RETRY_SECONDS
        return self._past_login_at(where)

    def _already_in_game_page(self, login_text: str) -> bool:
        """A run waits and the game stands on any page of its own (每日结算,
        活动, 通行证, 背包, a shop, a story ...): taken home now.

        2K clone 2026-12-30 13:42: the tool started on 每日结算 and only asked
        in_game_page, which knows that page, after the 180 s of the quiet
        check.  Two looks in a row, and _finish_by_recovery looks once more:
        a page passing by never ends the login.  A few tries only, each a way
        home of its own; the quiet check stays behind them."""
        now = monotonic()
        if (
            now < getattr(self, "_in_game_look_at", 0.0)
            or getattr(self, "_early_home_tries", 0) >= EARLY_HOME_TRIES
            or not self._run_waits_for_login()
        ):
            return False
        flat = self._normalize_ocr_text(login_text)
        if "browndustx" in flat or "bdx" in flat:
            return False  # the panel itself, over the login
        from src.tasks import recovery

        try:
            inside = recovery.in_game_page(self)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            inside = False
        before, self._in_game_seen = getattr(self, "_in_game_seen", False), inside
        self._in_game_look_at = monotonic() + (0.0 if inside and not before else IN_GAME_LOOK_SECONDS)  # 自己等：隔几秒再看一次，不是按完等画面
        if not inside or not before:
            return False
        self._in_game_seen = False
        self._early_home_tries = getattr(self, "_early_home_tries", 0) + 1
        self._in_game_look_at = monotonic() + SPECIAL_PAGE_RETRY_SECONDS  # 自己等：两次回主页之间隔开
        self.log_info("自动登录：画面不是登录页，游戏已经在里面的某一页，不等登录画面。")
        return self._finish_by_recovery()

    def _past_login_at(self, page: str) -> bool:
        """The game is on ``page``, so no login comes: a waiting run is taken
        home, with nobody waiting the login just ends (True when it ended)."""
        self.log_info(f"自动登录：游戏已经在{page}，不用登录。")
        if self._gated_batch_waiting():
            return self._finish_by_recovery()
        self.mark_logged_in()
        self._finished = True
        self._state = "done"
        self._release_login_gated_batch()
        self._login_retry_not_before = 0.0
        self._set_stage("已完成")
        self._set_action(f"游戏已经在{page}，结束自动登录。")
        return True

    def _go_home_anyway(self) -> bool:
        """The second quiet span: the picture is not known as in the game,
        but it is not the login either; the way home is tried all the same
        (harmless presses only).  True when home was reached."""
        from src.tasks import recovery

        self.log_info("自动登录：还是认不出画面，试着按回主页的方式回去（只按返回、关闭、Esc 这类不花东西的键）。")
        try:
            if not recovery.recover_to_home(self):
                return False
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_warning(f"自动登录：回主页失败：{exc}")
            return False
        self.log_info("自动登录：回到主页了，跳过登录流程。")
        self.mark_logged_in()
        self._finished = True
        self._state = "done"
        self._release_login_gated_batch()
        self._login_retry_not_before = 0.0
        self._set_stage("已完成")
        self._set_action("认不出的画面回到了主页，结束自动登录。")
        return True

    def _give_up_unknown_screen(self, waited: float) -> None:
        note = UNKNOWN_SCREEN_GIVE_UP_NOTE.format(m=max(1, round(waited / 60)))
        self._cancel_with_report("认不出游戏画面", note)
        self._quiet_spans = 0
        self._early_home_tries = 0
        self._no_login_signal_since = None

    def _leave_account_to_other_side(self) -> bool:
        """The second drop within minutes: no login any more (True), the run
        waiting for it ends with the reason.  Looks again on 开始 or when the
        game is opened anew."""
        guard = relogin_guard.guard
        if not guard.refused():
            return False
        note = ACCOUNT_ELSEWHERE_NOTE.format(m=round(relogin_guard.WINDOW_SECONDS / 60))
        if self._gated_batch_waiting():
            self._cancel_with_report("账号在别处登录", note)
        elif not guard.told:
            self.log_warning(f"自动登录：{note}", notify=True)
        guard.told = True
        self._set_stage("账号在别处登录")
        self._set_action(note)
        opened = game_process.game_opened()
        self._rest_pids = opened[0] if opened is not None else frozenset()
        return True

    def _server_notice_blocks(self, boxes: list) -> bool:
        """A server notice on screen: press its 确认 (True while it is
        handled here).  See SERVER_NOTICE_PRESSES_MAX."""
        error = known_popups.server_error(boxes)
        if error is None:
            return False
        relogin_guard.note(error)
        now = monotonic()
        presses = [
            at
            for at in getattr(self, "_server_notice_presses", [])
            if now - at < SERVER_NOTICE_WINDOW_SECONDS
        ]
        self._server_notice_presses = presses
        note = known_popups.server_error_note(error)
        if presses and now - presses[-1] < SERVER_NOTICE_PRESS_GAP_SECONDS:
            return True
        if len(presses) >= SERVER_NOTICE_PRESSES_MAX:
            # Given up: nothing more is pressed, and the login goes on as
            # without the notice (its timeouts, the rest when nobody waits).
            if self._gated_batch_waiting():
                waited = max(1, round((now - presses[0]) / 60))
                self._cancel_with_report(
                    "服务器断线" if error.disconnected else "游戏提示",
                    SERVER_NOTICE_GIVE_UP_NOTE.format(note=note, m=waited, n=len(presses)),
                )
            return False
        # Seen: the screen is known, the quiet clock starts over.
        self._no_login_signal_since = None
        presses.append(now)
        self._set_stage("关闭服务器提示")
        self._set_action(f"{note}，按确认后重新登录。")
        self.log_warning(f"自动登录：{note}，按「确认」后重新登录。", notify=len(presses) == 1)
        self._click_ocr_box_center(error.confirm, status_key="服务器提示确认点击", after_sleep=1.0)  # 不用确认：提示还在时下一轮再看，最多 3 次
        if self._state not in PRELOGIN_STATES:
            # 确认 sends the game back to its title: the login starts over.
            self._reset_login_state("关掉服务器提示，游戏回到标题画面，重新登录。")
            self._server_notice_presses = presses
        return True

    def _cancel_with_report(self, mode: str, note: str) -> None:
        """Cancel the run waiting for this login, with a 结算 entry and a
        notification saying why (like _close_for_maintenance, game left open)."""
        from src.tasks import run_report

        if not self._gated_batch_waiting():
            return
        label = self._gated_batch_label()
        scheduled = scheduled_start.take_run_pending()
        self._cancel_login_gated_batches()
        self._set_action(note)
        if run_report.active() is None:
            run_report.begin(label, mode, [])
            if scheduled:
                run_report.mark("scheduled", True)
            run_report.set_notice(note)
            run_report.finish(run_report.ENDED_SETUP)
        self.log_warning(f"自动登录：{note}", notify=True)

    def _gated_batch_waiting(self) -> bool:
        for batch_class in login_gated_classes():
            batch = self.executor.get_task_by_class(batch_class)
            if batch is not None and getattr(batch, "_start_after_login", False):
                return True
        return bool(single_runs_waiting(self.executor))

    def _run_waits_for_login(self) -> bool:
        """A run waits for this login: 一键日常/周常, or a single task sent to
        the 桌面分身 (clone_flow waits for the login before starting it).

        Only for looking on and going home (the rest, the quiet check, a
        covered 主页).  Cancelling and closing the game stay with the batches
        (_gated_batch_waiting): the 桌面分身 ends its own wait.
        """
        return self._gated_batch_waiting() or bool(login_waiters.waiting_task())

    def _waiting_run_name(self) -> str:
        """The single task waiting, else the batches as before."""
        job = login_waiters.waiting_task()
        if job:
            return job
        singles = single_runs_waiting(getattr(self, "_executor", None))
        return str(singles[0].name) if singles else "一键日常/周常"

    def _clear_covered_home_for_waiting_run(self, button, spec, ratio, gacha_text) -> bool:
        """主页 is up but dimmed under a popup (the day's 登入活动 / 成长支援
        reward popups after a login done elsewhere), and a run waits: clear
        the popups now, the way it does after its own login (True).

        Live 2K 桌面分身 2026-12-18 12:26: 小屋按钮 0.912 and 抽抽乐 read, the
        brightness 0.413 under the 「成长支援30日」 popup; before the login only
        waited for a login screen that never comes, then stopped looking.
        Never with nobody waiting: the player may have that popup open.
        """
        if button is None or spec is None or not self._run_waits_for_login():
            return False
        if not home_temporary_announcement_detected(
            left_hits=int(bool(self._passes(button, spec))),
            required_left_hits=1,
            brightness=ratio,
            brightness_threshold=self._home_ratio_threshold(),
            gacha_ocr_text=gacha_text,
        ):
            return False
        title = self._page_title_over_home()
        if title:
            # A page over the dimmed 主页 (通行证): no popup to clear; the
            # quiet check goes home the recovery way.
            return False
        self._no_login_signal_since = None
        self.log_info(
            f"自动登录：游戏已经在主页，但被弹窗盖住变暗（亮度 {ratio:.3f}），"
            f"「{self._waiting_run_name()}」在等登录：直接关弹窗回主页，不等登录画面。"
        )
        self._clear_home_popup(ratio)
        return True

    def _handle_browndustx_confirm_match(self, confirm: MatchResult) -> None:
        self._state = "waiting_update"
        self._set_stage("BrownDustX 异常确认")
        self._set_action("检测到 BrownDustX Confirm，点击确认按钮。")
        self.log_info(f"自动登录：检测到 BrownDustX Confirm，score={confirm.score:.3f}")
        now = monotonic()
        if now - self._last_confirm_click_at < 2.0:
            return
        self._sleep_after_recognition()
        self._click_match_center(confirm, after_sleep=1.0)  # 不用确认：登录轮询里确认页还在每 2 秒再按
        self._last_confirm_click_at = now

    def _handle_browndustx_confirm_ocr(self, confirm_box) -> None:
        self._state = "waiting_update"
        self._set_stage("BrownDustX 异常确认")
        self._set_action("模板未命中，但 OCR 检测到 BrownDustX Confirm，点击文字中心。")
        now = monotonic()
        if now - self._last_confirm_click_at < 2.0:
            return
        self.log_info("自动登录：通过 BrownDustX 上下文与精确 CONFIRM OCR 处理确认页。")
        self._sleep_after_recognition()
        if self._click_ocr_box_center(  # 不用确认：登录轮询里确认页还在每 2 秒再按
            confirm_box,
            status_key="BrownDustX Confirm 点击",
            after_sleep=1.0,
        ):
            self._last_confirm_click_at = now

    def _handle_update_download_prompt(self, download_button) -> None:
        self._state = "downloading"
        self.info_set("更新下载", "等待确认")
        self.info_set("下载进度", "-")
        self._set_stage("确认更新下载")
        self._set_action("检测到游戏数据下载确认页，点击右侧“下载”按钮。")
        now = monotonic()
        if now - self._last_download_click_at < 3.0:
            return
        self.log_info("自动登录：检测到游戏数据下载确认页，点击 OCR 下载按钮中心。")
        self._sleep_after_recognition()
        if self._click_ocr_box_center(  # 不用确认：登录轮询里下载页还在每 3 秒再按
            download_button,
            status_key="更新下载点击",
            after_sleep=1.0,
        ):
            self._last_download_click_at = now
            self.info_set("更新下载", "已点击下载")

    def _login_page_ocr(self, frame) -> tuple[list, str]:
        try:
            boxes = list(
                self.ocr(
                    frame=frame,
                    threshold=float(self.config.get("BrownDustX OCR 阈值", 0.2)),
                    target_height=ocr_size.READ_HEIGHT,
                    log=False,
                    name="自动登录页面",
                )
            )
        except Exception as exc:
            reraise_if_stopping()
            self.info_set("登录页 OCR", f"错误：{exc}")
            self.info_set("更新下载", "-")
            self.info_set("下载进度", "-")
            return [], ""

        text = " ".join(
            str(getattr(box, "name", ""))
            for box in boxes
            if getattr(box, "name", "")
        )
        self.info_set("登录页 OCR", text or "-")
        self.info_set("更新下载", "-")
        self.info_set("下载进度", "-")
        return boxes, text

    def _find_browndustx_confirm_ocr_box(self, boxes: list):
        combined = self._normalize_ocr_text(
            " ".join(str(getattr(box, "name", "")) for box in boxes)
        )
        if "browndustx" not in combined and "bdx" not in combined:
            return None
        return next(
            (
                box
                for box in boxes
                if self._normalize_ocr_text(getattr(box, "name", "")) == "confirm"
            ),
            None,
        )

    def _find_update_download_button(self, boxes: list):
        combined = self._normalize_ocr_text(
            " ".join(str(getattr(box, "name", "")) for box in boxes)
        )
        if "下载容量" not in combined or "可用空间" not in combined:
            return None

        cancel_box = next(
            (
                box
                for box in boxes
                if self._normalize_ocr_text(getattr(box, "name", "")) == "取消"
            ),
            None,
        )
        if cancel_box is None:
            return None
        cancel_center = self._ocr_box_center(cancel_box)
        if cancel_center is None:
            return None

        candidates = []
        for box in boxes:
            if self._normalize_ocr_text(getattr(box, "name", "")) != "下载":
                continue
            center = self._ocr_box_center(box)
            if center is None or center[0] <= cancel_center[0]:
                continue
            row_tolerance = 1.5 * max(
                12.0,
                float(getattr(cancel_box, "height", 0) or 0),
                float(getattr(box, "height", 0) or 0),
            )
            if abs(center[1] - cancel_center[1]) > row_tolerance:
                continue
            candidates.append((abs(center[1] - cancel_center[1]), center[0], box))
        if not candidates:
            return None
        return min(candidates, key=lambda candidate: (candidate[0], candidate[1]))[2]

    def _download_progress_text(self, boxes: list) -> str:
        combined = self._normalize_ocr_text(
            " ".join(str(getattr(box, "name", "")) for box in boxes)
        )
        if not any(word in combined.lower() for word in DOWNLOADING_WORDS):
            return ""
        match = DOWNLOAD_PROGRESS_PATTERN.search(combined)
        return match.group(0) if match else ""

    def _click_ocr_box_center(
        self,
        box,
        *,
        status_key: str,
        after_sleep: float,
    ) -> bool:
        point = self._ocr_box_center(box)
        if point is None:
            return False
        x, y = round(point[0]), round(point[1])
        self.info_set(status_key, f"{x},{y}")
        area = None
        if click_jitter.enabled():
            try:
                area = click_jitter.relative_box(box, float(self.width or 0), float(self.height or 0))
            except Exception:
                area = None  # size unknown: the offset stays small, unclamped
        with click_jitter.area(self, area):
            self.operate_click(x, y, after_sleep=after_sleep)
        return True

    def _title_held_for(self) -> HeldFor:
        held = getattr(self, "_title_held", None)
        if held is None:
            held = self._title_held = HeldFor()
        return held

    def _title_without_touch(self, frame, boxes: list) -> bool:
        """The title up without TOUCH TO START: wait, then tap it awake (#75).

        True while this look was about the title (nothing else to do now).
        One misread look does not start the wait over (#528 live 4K: only
        99 of 148 looks read both corner lines; the tap came after 2 min 20 s
        instead of 10 s): the title counts as up until unseen MISS_GRACE_SECONDS.
        """
        now = monotonic()
        held = self._title_held_for()
        shown = title_screen.shown(boxes, frame.shape)
        if shown and title_screen.still_starting(boxes):
            # 「启动游戏中」 read: still starting, the count begins after it.
            held.reset()
            self._no_login_signal_since = None
            self._set_stage("游戏启动中")
            self._set_action("开机画面还在「启动游戏中」，等它载入完。")
            return True
        waited = held.look(shown, now)
        if not held.showing(now):
            tapped_at = getattr(self, "_wake_tapped_at", None)
            gone_for = now - (held.last_seen or now)
            if (
                tapped_at is not None
                and now - tapped_at <= TITLE_LEFT_AFTER_TAP_SECONDS
                and gone_for >= TITLE_GONE_AFTER_TAP_SECONDS
            ):
                # The tap itself started the login (live 2K: black screen,
                # loading logo, home): wait as after a login press.
                self._wake_tapped_at = None
                self.log_info(
                    f"自动登录：点了开机画面后，开机画面已 {gone_for:.0f} 秒没出现，"
                    "开始等待加载和主页。"
                )
                self._enter_login_wait()
                return True
            return False
        # The title is up (or was a moment ago): the game is not already in.
        self._no_login_signal_since = None
        self.info_set("TOUCH TO START", "开机画面没有这几个字")
        if waited < TITLE_WAKE_AFTER_SECONDS:
            self._set_stage("等待登录页")
            self._set_action(
                f"开机画面已载入，但没看到 TOUCH TO START，再看 {waited:.0f}/"
                f"{TITLE_WAKE_AFTER_SECONDS:.0f} 秒。"
            )
            return True
        taps = getattr(self, "_wake_taps", 0)
        if taps >= TITLE_WAKE_TAPS_MAX:
            if not getattr(self, "_wake_failed_warned", False):
                self._wake_failed_warned = True
                self.log_warning(
                    f"自动登录：{TITLE_WAKE_FAILED_MESSAGE.format(n=taps)}", notify=True
                )
            self._set_stage("等待登录页")
            self._set_action(TITLE_WAKE_FAILED_MESSAGE.format(n=taps))
            return True
        tapped_at = getattr(self, "_wake_tapped_at", None)
        if tapped_at is not None and now - tapped_at < TITLE_WAKE_TAP_GAP_SECONDS:
            return True
        self._wake_taps = taps + 1
        self._wake_tapped_at = now
        self._set_stage("叫醒开机画面")
        self._set_action(
            f"开机画面 {waited:.0f} 秒没出现 TOUCH TO START（可能进了待机），"
            f"点画面上方空白处（第 {taps + 1}/{TITLE_WAKE_TAPS_MAX} 次）。"
        )
        self.log_info(
            "自动登录：开机画面没有 TOUCH TO START、也不在「启动游戏中」，"
            f"已等 {waited:.0f} 秒，点上方空白处叫醒（第 {taps + 1} 次）。"
        )
        self._sleep_after_recognition()
        # Checked by the next look: the words back → the usual login press;
        # the title gone → wait for loading; still wordless → again in 10 s.
        self.operate_click(  # 不用确认：下一次看画面会判断
            title_screen.WAKE_TAP_X, title_screen.WAKE_TAP_Y, after_sleep=1.0
        )
        return True

    def _wordless_title_back(self, frame, boxes: list) -> bool:
        """After a login press, the title without its words still up for
        MISS_GRACE_SECONDS: the press (or tap) did not log in, so back to the
        title's wake taps instead of waiting minutes for a home that never
        comes.  The title with TOUCH TO START is _touch_to_start_still_shown's.
        """
        now = monotonic()
        held = self._title_held_for()
        wordless = title_screen.shown(boxes, frame.shape) and not (
            title_screen.touch_text_read(boxes) or title_screen.still_starting(boxes)
        )
        if held.look(wordless, now) < held.grace:
            return False
        self.log_info("自动登录：点了以后开机画面还在、也没有 TOUCH TO START，回到叫醒开机画面。")
        self._state = "waiting"
        self._login_clicked_at = self._title_pressed_at = None
        self._waiting_home_since = None
        return True

    def _click_login_after_touch(self, touch_to_start: MatchResult, *, retry: bool = False) -> None:
        self._login_clicks = getattr(self, "_login_clicks", 0) + 1 if retry else 1
        self._touch_still_hits = 0
        self._set_stage("点击登录")
        self._set_action("检测到 TOUCH TO START，点击登录按钮。")
        self.log_info(f"自动登录：检测到 TOUCH TO START，score={touch_to_start.score:.3f}")
        self._sleep_after_recognition()
        self.operate_click(
            self._percent_config("登录按钮点击 X 百分比"),
            self._percent_config("登录按钮点击 Y 百分比"),
            after_sleep=2.0,
        )
        self._enter_login_wait()

    def _enter_login_wait(self) -> None:
        """The login was pressed: wait for the loading and then home."""
        relogin_guard.guard.login_pressed()
        self._title_held_for().reset()
        self._state = "waiting_loading"
        self._home_bright_since = None
        self._login_clicked_at = self._title_pressed_at = monotonic()
        self._waiting_home_since = monotonic()
        self._last_clear_click_at = 0.0
        self._login_retry_not_before = 0.0

    def _wait_loading_then_home(self, frame) -> bool:
        now = monotonic()
        if self._login_wait_timed_out(now):
            self._handle_login_wait_timeout(now)
            return False

        self.info_set("TOUCH TO START", "-")

        home_button, home_spec = self._match_home_button(frame)
        self.info_set("小屋按钮", f"{home_button.score:.3f}")
        if self._passes(home_button, home_spec):
            self._state = "clearing"
            # 保留 _login_clicked_at：clearing 仍受登录后总等待预算约束，
            # 否则公告清理可以无界点击、主页永远确认不了（BUG-20260912-04）。
            self._waiting_home_since = None
            self.info_set("加载页面", "-")
            return self._clear_popups_until_home(frame, home_button, home_spec)

        loading = self._match(frame, LOADING_TEMPLATE)
        self.info_set("加载页面", f"{loading.score:.3f}")

        if self._passes(loading, LOADING_TEMPLATE):
            self._state = "loading"
            self._home_bright_since = None
            self._set_stage("登录加载中")
            self._set_action("检测到 UI_loading_black.png，同时等待 home.png 出现。")
            self.log_info(
                "自动登录：登录加载中，"
                f"loading={loading.score:.3f}, home={home_button.score:.3f}"
            )
            return False

        if self._touch_to_start_still_shown(frame, now):
            self.log_info("自动登录：点击登录后 TOUCH TO START 仍在，再点一次。")
            return False

        if self._state in ("waiting_loading", "loading"):
            self._state = "waiting_home"

        self._home_bright_since = None
        if self._waiting_home_since is None:
            self._waiting_home_since = now

        grace_seconds = float(self.config.get("主页 UI 等待宽限秒数", 15.0))
        elapsed = now - self._waiting_home_since

        if elapsed >= grace_seconds and self._passes_dimmed_home(home_button):
            self._state = "clearing"
            self._waiting_home_since = None
            self.info_set("加载页面", "-")
            self._set_stage("清理公告")
            self._set_action(
                f"疑似主页被公告遮挡，home={home_button.score:.3f}，尝试关闭公告。"
            )
            self.log_info(
                "自动登录：疑似主页被公告遮挡，"
                f"home={home_button.score:.3f}, threshold={self._home_dimmed_threshold():.3f}"
            )
            return self._clear_popups_until_home(
                frame,
                home_button,
                home_spec,
                allow_dimmed=True,
            )

        self._set_stage("等待主页 UI")
        self._set_action(f"登录后等待 home.png 出现 {elapsed:.1f}/{grace_seconds:.1f} 秒。")
        self.log_info(f"自动登录：登录后等待小屋按钮出现，home={home_button.score:.3f}")
        return False

    def _touch_to_start_still_shown(self, frame, now: float) -> bool:
        """Re-press login when the title is still up on 2 frames (swallowed press).

        Frames come one per trigger tick (~1 s apart), so 2 hits in a row are
        two separate looks.
        """
        clicked_at = self._login_clicked_at
        if (
            clicked_at is None
            or now - clicked_at <= LOGIN_RECLICK_AFTER_SECONDS
            or getattr(self, "_login_clicks", 1) >= LOGIN_MAX_CLICKS
        ):
            return False
        touch = self._match(frame, TOUCH_TO_START_TEMPLATE)
        if not self._passes(touch, TOUCH_TO_START_TEMPLATE):
            self._touch_still_hits = 0
            return False
        self._touch_still_hits = getattr(self, "_touch_still_hits", 0) + 1
        if self._touch_still_hits < LOGIN_RECLICK_HITS:
            return False
        self._click_login_after_touch(touch, retry=True)  # 不用确认：这就是补点
        return True

    def _login_wait_timed_out(self, now: float) -> bool:
        if self._login_clicked_at is None:
            return False
        total_seconds = wait_settings.saved(wait_settings.LOGIN_HOME_WAIT)
        if total_seconds is None:
            total_seconds = float(self.config.get("登录后主页总等待秒数", 300.0))
        return now - self._login_clicked_at > total_seconds

    def _handle_login_wait_timeout(self, now: float) -> None:
        waited = now - (self._login_clicked_at or 0.0)
        retry_delay = float(self.config.get("登录超时重试间隔秒数", 60.0))
        timeouts = getattr(self, "_login_timeouts", 0) + 1
        self._login_timeouts = timeouts
        self.log_warning(
            f"自动登录：登录后等待主页 UI 超时（第 {timeouts} 次），已等待 {waited:.0f} 秒，"
            f"重置登录流程并延后 {retry_delay:.0f} 秒重试。",
            notify=timeouts == 1,
        )
        self.info_set("状态", "登录后等待主页超时")
        give_up = (
            wait_settings.saved(wait_settings.LOGIN_GIVE_UP) or LOGIN_TIMEOUTS_BEFORE_GIVING_UP
        )
        if timeouts >= give_up and self._cancel_login_gated_batches():
            self.log_warning(
                f"一键日常/周常失败：登录后连续 {timeouts} 次没有等到主页，已取消这次执行。"
                "请看一下游戏画面，进到主页后再按开始。",
                notify=True,
            )
        self._reset_login_state()
        self._login_retry_not_before = now + retry_delay

    def _cancel_login_gated_batches(self) -> bool:
        """Cancel the 一键日常/周常 still waiting for this login; True when one was."""
        cancelled = False
        for batch_class in login_gated_classes():
            batch = self.executor.get_task_by_class(batch_class)
            if batch is None or not getattr(batch, "_start_after_login", False):
                continue
            batch.cancel_resume()
            batch.disable()
            cancelled = True
        for task in single_runs_waiting(self.executor):
            task.cancel_resume()
            task.disable()
            # The warnings that follow speak of 一键日常/周常.
            task.info_set("状态", "没等到登录进主页，这次没有执行。")
            self.log_info(f"自动登录：「{task.name}」也在等登录，这次没有执行。")
            cancelled = True
        return cancelled

    def _clear_popups_until_home(
        self,
        frame,
        home_button: MatchResult | None = None,
        home_spec: TemplateSpec | None = None,
        allow_dimmed: bool = False,
    ) -> bool:
        if home_button is None:
            home_button, home_spec = self._match_home_button(frame)
        elif home_spec is None:
            home_spec = HOME_BUTTON_TEMPLATE
        assert home_spec is not None
        self.info_set("小屋按钮", f"{home_button.score:.3f}")
        home_found = self._passes(home_button, home_spec)
        dimmed_home_found = (
            (allow_dimmed or self._state == "clearing") and self._passes_dimmed_home(home_button)
        )
        if not home_found and not dimmed_home_found:
            if self._state == "clearing":
                ratio = self._home_brightness_ratio(frame)
                self.info_set("小屋亮度比例", f"{ratio:.3f}")
                if ratio < self._home_ratio_threshold():
                    self._clear_home_popup(ratio)
                    return False

            self._home_bright_since = None
            self._state = "waiting_home"
            self._set_stage("等待主页 UI")
            self._set_action("home.png 尚未出现，继续等待。")
            self.log_info(f"自动登录：小屋按钮尚未出现，score={home_button.score:.3f}")
            return False

        ratio = self._home_brightness_ratio(frame)
        self.info_set("小屋亮度比例", f"{ratio:.3f}")
        gacha_text = self._home_gacha_ocr_text(frame)
        self.info_set("主页抽抽乐 OCR", gacha_text or "-")

        confirmed = home_confirmation_passes(
            # 模板锚点兼容桥接：登录状态机仍依赖 home 模板出现/压暗语义，
            # 折算为 1 票锚点 + 模板相对亮度（0-1），待后续单独迁移 OCR 三信号。
            left_hits=int(bool(home_found)),
            required_left_hits=1,
            brightness=ratio,
            brightness_threshold=self._home_ratio_threshold(),
            gacha_ocr_text=gacha_text,
        )
        if confirmed:
            now = monotonic()
            if self._home_bright_since is None:
                self._home_bright_since = now
                self._set_stage("主页确认中")
                self._set_action("主页三项信号已命中，开始连续确认。")
                return False

            stable_seconds = float(self.config.get("主页连续确认秒数", 3.0))
            elapsed = now - self._home_bright_since
            self._set_stage("主页确认中")
            self._set_action(f"主页三项信号持续正常 {elapsed:.1f}/{stable_seconds:.1f} 秒。")
            if now - self._home_bright_since >= stable_seconds:
                self._check_capture_colours(frame)
                self.mark_logged_in()
                self._finished = True
                self._state = "done"
                self._release_login_gated_batch()
                self._login_retry_not_before = 0.0
                self._login_timeouts = 0
                self._set_stage("已完成")
                self._set_action("主页三项信号已连续确认，自动登录流程结束。")
                self.log_info(
                    "自动登录：主页按钮、亮度和抽抽乐 OCR 已连续确认，流程结束。",
                    notify=True,
                )
            return False

        self._home_bright_since = None
        self._clear_home_popup(ratio)
        return False

    def _check_capture_colours(self, frame) -> None:
        """Once per run on the confirmed home screen: warn when the capture's
        colours are off (RTX HDR, Auto HDR, a driver filter), which would make
        colour-based judgements unreliable (Leo 2026-09-30)."""

        if last_check() is not None:
            return
        try:
            check = check_settled(frame, self.next_frame, self.sleep)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:  # a diagnostic must never stop the login flow
            self.info_set("画面颜色", f"检查失败：{exc}")
            return
        remember(check)
        self.info_set("画面颜色", check.detail)
        if check.distorted:
            self.log_warning(f"画面检查：{distorted_colour_warning(check)}", notify=True)

    def _home_confirmation_signals(
        self,
        frame,
    ) -> tuple[bool, MatchResult, TemplateSpec, float, str]:
        home_button, home_spec = self._match_home_button(frame)
        ratio = self._home_brightness_ratio(frame)
        gacha_text = self._home_gacha_ocr_text(frame)
        self.info_set("小屋按钮", f"{home_button.score:.3f}")
        self.info_set("小屋亮度比例", f"{ratio:.3f}")
        self.info_set("主页抽抽乐 OCR", gacha_text or "-")
        confirmed = home_confirmation_passes(
            # 模板锚点兼容桥接：见上方同款注释。
            left_hits=int(bool(self._passes(home_button, home_spec))),
            required_left_hits=1,
            brightness=ratio,
            brightness_threshold=self._home_ratio_threshold(),
            gacha_ocr_text=gacha_text,
        )
        return confirmed, home_button, home_spec, ratio, gacha_text

    def _home_gacha_ocr_text(self, frame) -> str:
        crop = self._crop_relative(frame, HOME_GACHA_OCR_RELATIVE_ROI)
        if crop.size == 0:
            return ""

        def read_text(scale: float) -> str:
            target = crop
            if scale != 1.0:
                target = cv2.resize(
                    crop,
                    None,
                    fx=scale,
                    fy=scale,
                    interpolation=cv2.INTER_CUBIC,
                )
            try:
                boxes = self.ocr(
                    frame=target,
                    threshold=float(self.config.get("主页 OCR 阈值", 0.2)),
                    target_height=ocr_size.READ_HEIGHT,
                    log=False,
                    name=f"主页抽抽乐 x{scale:g}",
                    reread=scale == 1.0,
                )
            except Exception as exc:
                reraise_if_stopping()
                self.info_set(f"主页抽抽乐 x{scale:g} OCR 错误", str(exc))
                return ""
            return " ".join(box.name for box in boxes if getattr(box, "name", ""))

        result = home_gacha_ocr_with_fallback(read_text)
        self.info_set("主页抽抽乐 OCR 尝试", result.trace)
        return result.text

    def _clear_home_popup(self, ratio: float) -> None:
        self._home_bright_since = None
        now = monotonic()
        if now - self._last_clear_click_at < 1.0:
            return

        self._state = "clearing"
        if self._login_clicked_at is None:
            # Entered without a login click (the game was already open): the
            # total wait budget must still end the clearing.
            self._login_clicked_at = now
        self._clear_clicks = getattr(self, "_clear_clicks", 0) + 1
        # Every few rounds, before any press: already inside the game but not
        # on 主页 goes home the recovery way (a popup press that kept
        # answering used to keep this from ever being tried).
        # The field showing goes home at once: live 4K clone 2026-12-06
        # 09:05, the field was up after a card's loading screen and the clear
        # spot was still pressed three times there before the fifth round.
        due = self._clear_clicks % CLEAR_CLICKS_BEFORE_RECOVERY == 0 or self._field_shown()
        if due and self._finish_by_recovery():
            return
        self._set_stage("清理公告")

        def tap_clear_spot() -> None:
            clear_x = self._percent_config("公告清理点击 X 百分比")
            clear_y = self._percent_config("公告清理点击 Y 百分比")
            self._set_action(f"主页三项信号未齐全，点击公告清理位置，ratio={ratio:.3f}。")
            self.log_info(
                "自动登录：主页三项信号未齐全，点击公告清理位置，"
                f"ratio={ratio:.3f}, x={clear_x:.2%}, y={clear_y:.2%}"
            )
            self._sleep_after_recognition()
            self.operate_click(clear_x, clear_y, after_sleep=0.2)

        # A dialog with its own button (镜中之战 恭喜晋级 … 确认, live 4K
        # 2026-10-14) ignores the clear spot: 29 clicks until Leo closed it.
        # The other way round too: a popup press that does not close it is
        # followed by the clear spot (player reports 2026-11-23, v0.4.12:
        # 「清理公告」 forever, the spot beside the notice never clicked).
        if self.close_popup_or_tap_blank("自动登录", tap_clear_spot) == "popup":
            self._set_action("画面被弹窗挡住，已按弹窗自己的关法，下一次没关掉就点旁边空白处。")
            self._last_clear_click_at = monotonic()
            return
        self._last_clear_click_at = now

    def _field_shown(self) -> bool:
        from src.tasks import recovery

        try:
            return recovery.field_shown(self)
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            return False

    def _finish_by_recovery(self) -> bool:
        """Clearing is not reaching home: if the game is already in, go home that way.

        Live 2026-10-03 (桌面分身): standing in the 广场 sandbox, the H button
        passed as the 小屋 button and the brightness passed, but 抽抽乐 never
        read, so the clear click hit the open plaza every 1.5 s without end.
        """
        from src.tasks import recovery

        try:
            if not recovery.in_game_page(self):
                return False
            self.log_info("自动登录：游戏已在游戏内但不在主页，改用回主页流程。")
            if not recovery.recover_to_home(self):
                return False
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_warning(f"自动登录：回主页失败：{exc}")
            return False
        self.mark_logged_in()
        self._finished = True
        self._state = "done"
        self._release_login_gated_batch()
        self._login_retry_not_before = 0.0
        self._set_stage("已完成")
        self._set_action("游戏已在游戏内，回到主页后结束自动登录。")
        return True

    def _home_brightness_ratio(self, frame) -> float:
        # A grey picture (HDR, a dim filter) is no notice over home: same rule
        # as the left-column check (home_confirmation.relative_to_whitest).
        gain = grey_picture_gain(screen_whitest(frame))
        return gain * max(
            self._home_brightness_ratio_for_template(frame, spec) for spec in HOME_TEMPLATES
        )

    def _home_brightness_ratio_for_template(
        self,
        frame,
        spec: TemplateSpec,
    ) -> float:
        return task_vision.brightness_ratio(
            frame,
            spec,
            (
                self._percent_config("小屋按钮点击 X 百分比"),
                self._percent_config("小屋按钮点击 Y 百分比"),
            ),
            TEMPLATE_DIR,
            cache=self._templates,
        )

    @staticmethod
    def _empty_match() -> MatchResult:
        return MatchResult(-1.0, (0, 0), (0, 0))

    def _match_best(
        self,
        frame,
        specs: tuple[TemplateSpec, ...],
    ) -> tuple[MatchResult, TemplateSpec]:
        best = self._empty_match()
        best_spec = specs[0]
        for spec in specs:
            result = self._match(frame, spec)
            if result.score > best.score:
                best = result
                best_spec = spec
        return best, best_spec

    def _match_home_button(self, frame) -> tuple[MatchResult, TemplateSpec]:
        return self._match_best(frame, HOME_BUTTON_TEMPLATES)

    def _match(self, frame, spec: TemplateSpec) -> MatchResult:
        empty = self._empty_match()
        if monotonic() < self._match_pause_until:
            return empty

        try:
            return task_vision.match_template(
                frame,
                spec,
                self.config,
                TEMPLATE_DIR,
                cache=self._templates,
                min_size=8,
                loader=lambda _template_dir, spec: (
                    self._load_template(spec),
                    self._load_template_mask(spec),
                ),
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

    def _load_template(self, spec: TemplateSpec) -> np.ndarray:
        return task_vision.load_template(TEMPLATE_DIR, spec, cache=self._templates)[0]

    def _load_template_mask(self, spec: TemplateSpec) -> np.ndarray | None:
        return task_vision.load_template(TEMPLATE_DIR, spec, cache=self._templates)[1]

    def _passes(self, result: MatchResult, spec: TemplateSpec) -> bool:
        return task_vision.passes_match(result, spec, self.config)

    def _passes_strict(self, result: MatchResult, spec: TemplateSpec) -> bool:
        if not self._passes(result, spec):
            return False
        pixel_key = f"{spec.threshold_key.removesuffix('阈值')}像素阈值"
        pixel_threshold = self.config.get(pixel_key)
        if pixel_threshold is None:
            return True
        return result.pixel_score >= float(pixel_threshold)

    def _is_browndustx_present(self, browndustx: MatchResult) -> bool:
        if self._passes_strict(browndustx, BROWNDUSTX_TEMPLATE):
            return True
        pixel_threshold = float(self.config.get("BrownDustX 像素阈值", 0.86))
        return browndustx.pixel_score >= pixel_threshold

    def _is_browndustx_confirm(
        self,
        frame,
        confirm: MatchResult,
    ) -> bool:
        if not self._passes_strict(confirm, CONFIRM_TEMPLATE):
            self.info_set("BrownDustX Confirm OCR", "-")
            return False

        button_text = self._ocr_match_region_text(frame, confirm, name="browndustx_confirm_ocr")
        self.info_set("BrownDustX Confirm OCR", button_text or "-")
        return "confirm" in self._normalize_ocr_text(button_text)

    def _home_ratio_threshold(self) -> float:
        return float(self.config.get("小屋亮度比例阈值", 0.75))

    def _home_dimmed_threshold(self) -> float:
        return float(self.config.get("小屋按钮遮挡阈值", 0.62))

    def _passes_dimmed_home(self, home_button: MatchResult) -> bool:
        return home_button.score >= self._home_dimmed_threshold()

    def _percent_config(self, key: str) -> float:
        return max(0.0, min(1.0, float(self.config[key]) / 100.0))

    def _click_match_center(self, result: MatchResult, after_sleep: float = 0.0) -> None:
        x = round(result.position[0] + result.size[0] / 2)
        y = round(result.position[1] + result.size[1] / 2)
        self.info_set("BrownDustX Confirm 点击", f"{x},{y}")
        self.operate_click(x, y, after_sleep=after_sleep)

    def _reset_login_state(self, action: str = "重新进入自动登录识别。"):
        self._state = "waiting"
        self._home_bright_since = None
        self._login_clicked_at = self._title_pressed_at = None
        self._waiting_home_since = None
        self._last_clear_click_at = 0.0
        self._clear_clicks = 0
        self._last_confirm_click_at = 0.0
        self._last_download_click_at = 0.0
        self._no_login_signal_since = None
        self._forget_sign_in()
        self._quiet_spans = 0
        self._early_home_tries = 0
        self._in_game_seen = False
        self._rest_pids = None
        self._title_held_for().reset()
        self._wake_taps = 0
        self._wake_tapped_at = None
        self._wake_failed_warned = False
        self._finished = False
        self._set_stage("等待登录页")
        self._set_action(action)

    def _set_stage(self, stage: str) -> None:
        self.info_set("阶段", stage)
        self.info_set("内部状态", self._state)

    def _set_action(self, action: str) -> None:
        self.info_set("最后动作", action)

    def _ocr_match_region_text(self, frame, result: MatchResult, name: str) -> str:
        x, y = result.position
        width, height = result.size
        if width <= 0 or height <= 0:
            return ""

        frame_height, frame_width = frame.shape[:2]
        left = max(0, x)
        top = max(0, y)
        right = min(frame_width, x + width)
        bottom = min(frame_height, y + height)
        if right <= left or bottom <= top:
            return ""

        crop = frame[top:bottom, left:right]
        try:
            boxes = self.ocr(
                frame=crop,
                threshold=float(self.config.get("BrownDustX OCR 阈值", 0.2)),
                target_height=ocr_size.READ_HEIGHT,
                log=False,
                name=name,
            )
        except Exception as exc:
            reraise_if_stopping()
            self.info_set(f"{name} 错误", str(exc))
            return ""

        return " ".join(box.name for box in boxes if getattr(box, "name", ""))

    _normalize_ocr_text = staticmethod(normalize_ocr_text)
    _crop_relative = staticmethod(crop_relative)


def single_runs_waiting(executor) -> list:
    """The other tasks that met the title screen and wait for the login
    (BaseBD2Task.wait_for_login)."""
    gated = login_gated_classes()
    return [
        task
        for task in list(getattr(executor, "onetime_tasks", None) or ())
        if type(task) not in gated and getattr(task, "_start_after_login", False) is True
    ]


BROWNDUSTX_TEMPLATE = TemplateSpec(
    name="browndustx",
    file_name="browndustx.png",
    threshold_key="BrownDustX 阈值",
    default_threshold=0.82,
    candidate_threshold=0.0,
)

CONFIRM_TEMPLATE = TemplateSpec(
    name="browndustx_confirm",
    file_name="browndustx-confirm.png",
    threshold_key="BrownDustX Confirm 阈值",
    default_threshold=0.82,
)

TOUCH_TO_START_TEMPLATE = TemplateSpec(
    name="touch_to_start",
    file_name="touch-to-start.png",
    threshold_key="TOUCH TO START 阈值",
    default_threshold=0.78,
)

LOADING_TEMPLATE = TemplateSpec(
    name="ui_loading_black",
    file_name="image/UI_loading_black.png",
    threshold_key="加载页面阈值",
    default_threshold=0.72,
)

HOME_BUTTON_TEMPLATE = TemplateSpec(
    name="home_button",
    file_name="home.png",
    threshold_key="小屋按钮阈值",
    default_threshold=0.78,
)

HOME_BUTTON_ICE_TEMPLATE = TemplateSpec(
    name="home_button_ice",
    file_name="image/green/MainHomeIceGE.png",
    threshold_key="小屋按钮阈值",
    default_threshold=0.78,
    green_mask=True,
)

HOME_BUTTON_RICE_TEMPLATE = TemplateSpec(
    name="home_button_rice",
    file_name="image/green/MainHomeRIceGE.png",
    threshold_key="小屋按钮阈值",
    default_threshold=0.78,
    green_mask=True,
)

HOME_BUTTON_TEMPLATES = (
    HOME_BUTTON_TEMPLATE,
    HOME_BUTTON_ICE_TEMPLATE,
    HOME_BUTTON_RICE_TEMPLATE,
)

HOME_TEMPLATE = TemplateSpec(
    name="home",
    file_name="home.png",
    threshold_key="小屋亮度比例阈值",
    default_threshold=0.75,
)

HOME_TEMPLATES = (
    HOME_TEMPLATE,
    HOME_BUTTON_ICE_TEMPLATE,
    HOME_BUTTON_RICE_TEMPLATE,
)
