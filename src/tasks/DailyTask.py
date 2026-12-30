
import cv2
import numpy as np
from ok.task.exceptions import FinishedException, TaskDisabledException
from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import daily_settle, my_house, run_report
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.map_trade.models import TemplateSpec
from src.tasks.quick_hunt import QuickHuntConfigMixin
from src.tasks.recovery import recover_to_home
from src.tasks.task_vision_mixin import REFERENCE_HEIGHT, REFERENCE_WIDTH
from src.utils.home_confirmation import (
    HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT,
    HOME_DIMMED_P95_THRESHOLD_DEFAULT,
)
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import LOADING_MAX_SECONDS, is_loading_dark, load_wait, scene_at_press

GUILD_TEMPLATE = TemplateSpec(
    name="guild",
    file_name="guild.png",
    threshold_key="公会入口阈值",
    default_threshold=0.78,
)

GUILD_MAIN_ACTIVE_TEMPLATE = TemplateSpec(
    name="guild_main_active",
    file_name="image/green/MainBotmUnionAcGE.png",
    threshold_key="公会入口阈值",
    default_threshold=0.78,
    green_mask=True,
)

GUILD_FINISHED_TEMPLATE = TemplateSpec(
    name="guild_finished",
    file_name="guild-finished.png",
    threshold_key="公会入口阈值",
    default_threshold=0.78,
)

GUILD_MAIN_FINISHED_TEMPLATE = TemplateSpec(
    name="guild_main_finished",
    file_name="image/green/MainBotmUnionGE.png",
    threshold_key="公会入口阈值",
    default_threshold=0.78,
    green_mask=True,
)

GUILD_ENTRY_TEMPLATES = (
    GUILD_TEMPLATE,
    GUILD_MAIN_ACTIVE_TEMPLATE,
    GUILD_FINISHED_TEMPLATE,
    GUILD_MAIN_FINISHED_TEMPLATE,
)

GUILD_SIGNUP_SUCCESS_TEMPLATE = TemplateSpec(
    name="guild_signup_success",
    file_name="guild-singup-success.png",
    threshold_key="公会签到成功阈值",
    default_threshold=0.76,
)

# OCR 只识别简体中文（2026-08-29 用户决策，取消繁体识别），关键字按国服
# 简体客户端实际文案书写。公会签到第二词国服实测为「奖励已发放至邮箱」。
GUILD_SUCCESS_KEYWORDS = ["签到成功", "奖励已发放至邮箱"]

# 公会页面固定文案（左侧公告/按钮与右上商店，RPT-20260901-233554 实测整页
# OCR 均可读到），用于返回主页失败时判断是否仍滞留公会页。
GUILD_PAGE_KEYWORDS = ["公告事项", "进入公会联合战", "公会商店"]

# 以下点击点均为 1920×1080 参考（_click_reference 按当前客户区归一）。
GUILD_SIGN_IN_ENTRY_REFERENCE_POINT = (370, 155)
GUILD_SIGN_IN_SUCCESS_ACKNOWLEDGE_REFERENCE_POINT = (450, 650)
BACK_BUTTON_REFERENCE_POINT = (100, 50)
GUILD_BACK_ATTEMPTS = 4
GUILD_BACK_LOOK_SECONDS = 2.0
GUILD_BACK_LAST_LOOK_SECONDS = 4.0
# The guild entry is looked for on a few frames (about 2 s, slow PCs) before
# it counts as absent; a match ends the looks at once.
GUILD_ENTRY_LOOKS = 5
GUILD_ENTRY_LOOK_SECONDS = 0.5
# A swallowed entry click leaves home up: only then is it pressed again.
GUILD_ENTRY_RETRY_SECONDS = 4.0
# Leo 2026-10-15: a 1080p run pressed the entry twice and home never changed
# (the player's second run went in; a lag, likely).  「先做補按加長 然後 多給一次
# 機會」: re-presses are held longer and there is one more of them.
GUILD_ENTRY_RETRIES = 2
GUILD_ENTRY_LONG_PRESS_SECONDS = 0.15
# A sub-step that clicked nothing on a confirmed home (no guild entry) is
# skipped, not failed.
STEP_SKIPPED = "skipped"
# The guild entry on home carries a red 「!」 at its top-right corner until the
# day's sign-in is done (guild.png / MainBotmUnionAcGE.png; the *finished*
# templates have none).  Player 2026-10-21 (v0.2.3/v0.2.4): with many popups
# on entry the guild was never entered yet the step said done, so a 「!」 still
# on home after the visit sends the step in once more.  Box share of the corner, and
# the share of red pixels there that counts as the mark (6% in guild.png,
# 25% in MainBotmUnionAcGE.png, 0 in both finished templates).
GUILD_MARK_CORNER = (0.55, 0.0, 1.0, 0.45)
GUILD_MARK_MIN_RED_SHARE = 0.03
# The 「!」 can clear a moment after home shows again.
GUILD_MARK_CLEAR_SECONDS = 3.0
# The sign-in reward panel can show a moment after the guild page: a marked
# entry stays on the page this long for it before going back.
GUILD_TOAST_LINGER_SECONDS = 3.0
# Sign-in words over a screen that is not the guild page belong to another
# popup (event login rewards say the same): tapped away, never taken as the
# sign-in, at most this often.
GUILD_POPUP_TAP_SECONDS = 1.5


# The 每日结算 steps (一键收菜, 游戏内容奖励): kept for tests, never run any more.
SETTLE_STEP_KEYS = ("执行一键收菜", "执行游戏内容奖励")


class DailyTask(daily_settle.DailySettleMixin, QuickHuntConfigMixin, BaseBD2Task):
    recover_home_on_failure = True
    start_from_home = True
    frozen_retry = True
    include_quick_hunt_config = False

    vision_threshold_key = "快速狩猎模板阈值"

    ocr_threshold_key = "日常 OCR 阈值"

    status_keys = [
        "状态",
        "当前任务",
        "执行公会签到",
        "公会判断",
        "公会入口",
        "公会入口模板",
        "公会入口红点",
        "公会入口阈值",
        "公会签到 loading 状态",
        "公会签到_loading_appear",
        "公会签到_loading_gone",
        "guild_sign_in_early 模板",
        "guild_sign_in 模板",
        "公会签到成功",
        "公会签到成功阈值",
        "公会签到 OCR",
        "公会签到返回主页 小屋按钮",
        "公会签到返回主页 亮度",
        "公会签到返回主页 抽抽乐 OCR",
        "公会签到返回主页结果",
        "执行我的小屋",
        "执行一键收菜",
        "一键收菜结果",
        "执行游戏内容奖励",
        "游戏内容奖励结果",
        "加载页面阈值",
        "主页压暗阈值",
        "日常 OCR 阈值",
        "loading 出现等待秒数",
        "loading 消失等待秒数",
        "公会签到成功等待秒数",
        "主页确认等待秒数",
        "完成",
        "失败",
        "跳过",
        "匹配错误",
        "Log",
        "Warning",
        "Error",
    ]

    status_key_labels = {
        "公会签到_loading_appear": "公会 loading 出现",
        "公会签到_loading_gone": "公会 loading 消失",
        "guild_sign_in_early 模板": "公会签到成功早期模板",
        "guild_sign_in 模板": "公会签到成功模板",
    }
    # Per sub-step: why it failed, and whether home was lost after it was done.
    _step_why = ""
    _home_lost_after_done = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "公会、小屋、酒馆"
        self.description = "进入公会领取每日签到奖励，再进一次我的小屋（有的活动任务要去）。"
        self.icon = FluentIcon.CAR
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True
        self._init_vision_state()
        self._install_quick_hunt_config()
        self.default_config.update(
            {
                '执行公会签到': True,
                '执行我的小屋': True,
                '执行一键收菜': False,
                '执行游戏内容奖励': False,
                '公会入口阈值': 0.78,
                '公会签到成功阈值': 0.76,
                '加载页面阈值': 0.72,
                '主页压暗阈值': HOME_DIMMED_P95_THRESHOLD_DEFAULT,
                '日常 OCR 阈值': 0.2,
                'loading 出现等待秒数': 6.0,
                'loading 消失等待秒数': LOADING_MAX_SECONDS,
                '公会签到成功等待秒数': 8.0,
                '主页确认等待秒数': 10.0,
            }
        )
        self.config_description.update(
            {
                '执行公会签到': "从主页进入公会，领取每日签到奖励。",
                '执行我的小屋': "从主页进一次我的小屋再回来，有的活动任务要去。",
                '执行一键收菜': "打开每日结算，按「餐馆营业额」的结算和「渔笼」的回收。",
                '执行游戏内容奖励': (
                    "打开每日结算，按「游戏内容奖励」的完成：派遣、末日之书、恶魔城、"
                    "广场女神像的奖励一次领完（12/3 游戏更新）。"
                ),
            }
        )
        # The card is only 公会签到 now: 每日结算's 一键进行 does 收菜 and 内容
        # 奖励 (Leo 2026-12-03 「裡面的 公會酒館 常客 已經可以都拿掉了」), so no
        # switches are shown; the card's own switch is the one.
        for key in ("执行公会签到", "执行我的小屋", *SETTLE_STEP_KEYS):
            self.config_type[key] = {**(self.config_type.get(key) or {}), "hidden": True}

    def load_config(self):
        super().load_config()
        # 公会签到 only, 每日结算 is a different thing (Leo 2026-12-03 「把工會
        # 簽到拆出來一個小卡 預設打開」「不要跑在裡面每日結算裡面」): 一键进行
        # does 收菜 and 内容奖励, so a saved True from before is dropped.
        for key in SETTLE_STEP_KEYS:
            self.config[key] = False
        # Their switches are hidden too (the card's own is the one): never
        # stuck off.
        self.config["执行公会签到"] = True
        self.config["执行我的小屋"] = True

    def run(self):
        self.info_set("状态", "公会、小屋、酒馆启动。")
        self._why = ""
        steps = [
            ("公会签到", "执行公会签到", self.run_guild_sign_in),
            ("我的小屋", "执行我的小屋", self.run_house_visit),
            ("一键收菜", "执行一键收菜", self.run_business_collect),
            ("游戏内容奖励", "执行游戏内容奖励", self.run_content_rewards),
        ]

        enabled = [name for name, key, _func in steps if bool(self.config.get(key, True))]
        success = []
        failed = []
        skipped = []
        # Why each failed step failed, for the 问题摘要: without it the
        # summary took the run's last log line, which belonged to a later
        # step (player 2026-10-17: 「失败：一键收菜：关闭经营管理弹窗」 while
        # 一键收菜 was done and 公会签到 had failed).
        reasons = {}
        stuck_after = ""
        stop_remaining = False
        for name, config_key, func in steps:
            if name not in enabled:
                skipped.append(name)
                continue
            if stop_remaining:
                skipped.append(name)
                continue

            self.info_set("当前任务", name)
            self.log_info(f"开始日常子任务：{name}")
            self._step_why = ""
            self._home_lost_after_done = False
            result = self._run_step(name, func)
            # A failed step is tried once more from home (player 2026-10-12,
            # v0.1.24: right after 08:00 the game's announcement board
            # covered home under 公会/小屋 and all three steps failed).
            home_lost = False
            if not result:
                if self._wait_for_home_confirmation(f"{name}失败后主页确认", timeout=3.0):
                    self.log_info(f"{name}：没成功，已回到主页，再试一次。")
                    self._step_why = ""
                    self._home_lost_after_done = False
                    result = self._run_step(name, func)
                else:
                    home_lost = True
            if result == STEP_SKIPPED:
                skipped.append(name)
            elif result:
                success.append(name)
                if self._home_lost_after_done:
                    stop_remaining = True
                    stuck_after = name
                    self.log_info(f"{name} 完成后未能确认回到主页，停止剩余子任务。")
            else:
                failed.append(name)
                reasons[name] = self._step_why or "原因没有记录到，请看摘要里的游戏画面"
                # The steps are independent: only a game that is not back
                # on home stops the rest (finding 24).
                if name == enabled[-1]:
                    continue
                back_home = (
                    self._recover_home_after_failed_step(name)
                    if home_lost
                    else self._home_after_failed_step(name)
                )
                if not back_home:
                    stop_remaining = True
                    self.log_info(f"{name} 失败后未能确认回到主页，停止剩余子任务。")

        self.info_set("完成", str(success))
        self.info_set("失败", str(failed))
        self.info_set("跳过", str(skipped))
        whys = [f"{name}：{reasons[name]}" for name in failed]
        if stuck_after:
            whys.append(f"{stuck_after}做完后没能回到主页，后面的没做")
        if whys:
            self._why = "；".join(whys)
            self.info_set("状态", f"公会、小屋、酒馆失败：{self._why}。")
        else:
            self.info_set("状态", "公会、小屋、酒馆结束。")
        self.log_completion(
            f"公会、小屋、酒馆结束：完成={success}, 失败={failed}, 跳过={skipped}"
        )
        return not whys

    def _run_step(self, name: str, func):
        try:
            return func()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as exc:
            self.log_error(f"日常子任务失败：{name}", exc)
            return self._step_failed(f"程序出错（{exc}）")

    def _step_failed(self, why: str) -> bool:
        """Note why the running sub-step failed; the first reason wins."""
        if not getattr(self, "_step_why", ""):
            self._step_why = why
        return False

    def _home_after_done(self, name: str) -> bool:
        """The step's work is done but the back press did not show home.

        A step is judged on its own work (2K 桌面分身 2026-10-16 and a player
        2026-10-17: the sign-in had worked, then an event popup over home
        failed the home check and 公会签到 was reported failed).  Home is
        reached through the recovery flow, which closes popups; only when
        that fails too do the remaining steps stop.
        """
        if not self.home_after_done(name):
            self._home_lost_after_done = True
        return True

    def _home_after_failed_step(self, name: str) -> bool:
        """True once home is confirmed again after a failed sub-step.

        A step that clicked nothing left home up; one that ended on another
        page (a player without a guild lands on a join page) goes home first.
        """
        if self._wait_for_home_confirmation(f"{name}失败后主页确认", timeout=3.0):
            return True
        return self._recover_home_after_failed_step(name)

    def _recover_home_after_failed_step(self, name: str) -> bool:
        self.log_info(f"{name}：失败后不在主页，先返回主页再继续。")
        return bool(recover_to_home(self))

    def run_house_visit(self) -> bool | str:
        """Leo 2026-12-29 「那就把進小屋加進日常裡面」 (YES-BD2 #203).

        Not opened = skipped, not failed: the guild sign-in is done, and
        领取活动奖励 goes once more when an event task still asks for it."""
        opened, home = my_house.visit(self)
        if opened:
            return True if home else self._home_after_done("我的小屋")
        run_report.add_skip_note("我的小屋没打开，跳过")
        recover_to_home(self)
        return STEP_SKIPPED

    def _find_guild_entry(self):
        """Best guild entry match, looked for on a few frames."""
        for look in range(GUILD_ENTRY_LOOKS):
            if look:
                self.sleep(GUILD_ENTRY_LOOK_SECONDS)
            frame = self.capture_frame()
            guild, guild_spec = self._match_best(frame, GUILD_ENTRY_TEMPLATES)
            self.info_set("公会入口", f"{guild.score:.3f}")
            self.info_set("公会入口模板", guild_spec.file_name)
            if self._passes(guild, guild_spec):
                return True, frame
        return False, frame

    def run_guild_sign_in(self) -> bool | str:
        if not self._wait_for_home_confirmation("公会签到入口前主页确认"):
            return self._step_failed("开始前不在主页（可能被弹窗挡住）")

        guild_ready, frame = self._find_guild_entry()
        if not guild_ready:
            self._status_set("公会判断", "未识别到公会入口")
            self._status_set("公会签到成功", "否")
            if self._frame_confirms_home(frame, "公会入口"):
                self.log_info("公会签到：未找到公会入口（可能未加入公会），跳过公会签到。")
                run_report.add_skip_note("没找到公会入口（可能还没加入公会），公会签到跳过", frame)
                return STEP_SKIPPED
            self.log_info("公会签到：未检测到公会入口模板，且画面已不是主页，不点击公会按钮。")
            return self._step_failed("没认出公会入口，画面也不是主页")

        marked = self._guild_entry_marked(frame)
        self._status_set("公会入口红点", "有" if marked else "无")
        result = self._visit_guild(linger=bool(marked))
        if result is not True or not marked or self._home_lost_after_done:
            return result
        # Entering the guild page is the sign-in (Leo 2026-10-21 「進到公會就會
        # 算簽到成功」).  The 「!」 still on home after the visit means the page
        # was not really reached (popups): the guild is entered once more,
        # and the step stands on that visit seeing the guild page.
        if not self._guild_mark_stays():
            self.log_info("公会签到：主页公会图标的红色「!」已消失，签到完成。")
            return True
        self.log_info("公会签到：回到主页后公会图标的红色「!」还在，再进一次公会。")
        if not self._find_guild_entry()[0]:
            return self._step_failed("回到主页后公会图标的红色「!」还在，也没认出公会入口")
        return self._visit_guild(linger=True)

    def _guild_entry_marked(self, frame) -> bool | None:
        """Whether the guild entry shows its red 「!」; None when not seen."""
        if getattr(frame, "ndim", 0) < 3:
            return None
        match, spec = self._match_best(frame, GUILD_ENTRY_TEMPLATES)
        if not self._passes(match, spec):
            return None
        (x, y), (w, h) = match.position, match.size
        left, top, right, bottom = GUILD_MARK_CORNER
        height, width = frame.shape[:2]
        x0, x1 = max(0, int(x + w * left)), min(width, int(x + w * right))
        y0, y1 = max(0, int(y + h * top)), min(height, int(y + h * bottom))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return False
        hsv = cv2.cvtColor(np.ascontiguousarray(frame[y0:y1, x0:x1, :3]), cv2.COLOR_BGR2HSV)
        red = ((hsv[..., 0] <= 8) | (hsv[..., 0] >= 172)) & (hsv[..., 1] >= 150) & (
            hsv[..., 2] >= 150
        )
        return float(red.mean()) >= GUILD_MARK_MIN_RED_SHARE

    def _guild_mark_stays(self) -> bool:
        """True while home's guild entry still shows the 「!」 (or is not seen)."""
        end_at = monotonic() + GUILD_MARK_CLEAR_SECONDS
        while True:
            marked = self._guild_entry_marked(self.capture_frame())
            if marked is False:
                return False
            if monotonic() >= end_at:
                if marked is None:
                    self.log_info("公会签到：回到主页后没认出公会图标，无法确认签到。")
                return True
            self.sleep(0.5)

    def _visit_guild(self, linger: bool) -> bool:
        """Enter the guild page from home and come back.

        ``linger``: the entry was marked, so the sign-in panel is waited for
        briefly when the page shows first."""
        self._status_set("公会判断", "已识别入口，进入公会")
        self._sleep_after_recognition()
        seen = [None, ""]

        def on_guild_page():
            seen[:] = self._wait_guild_page(0.0)
            return seen[0]

        presses = []

        def press_entry():
            if presses:  # a re-press, held longer: a short click can be lost
                x, y = GUILD_SIGN_IN_ENTRY_REFERENCE_POINT
                self.operate_click(  # 不用确认：press_and_confirm 看公会页面
                    x / REFERENCE_WIDTH,
                    y / REFERENCE_HEIGHT,
                    down_time=GUILD_ENTRY_LONG_PRESS_SECONDS,
                    after_sleep=0.5,
                )
            else:
                self._click_reference(*GUILD_SIGN_IN_ENTRY_REFERENCE_POINT, after_sleep=0.5)  # 不用确认：同上
            presses.append(1)

        # A click the game swallowed leaves home up: only then press again.
        entered = self.press_and_confirm(
            "公会签到：公会入口",
            press_entry,
            on_guild_page,
            still_before=self._home_still_showing,
            timeout=GUILD_ENTRY_RETRY_SECONDS,
            retries=GUILD_ENTRY_RETRIES,
        )
        # Entering the guild page is the sign-in (user, 2026-09-27); the
        # 签到成功 toast only shows on the day's first visit, so waiting for it
        # cost ~15 s on every later run.  The page's fixed UI is the proof.
        state, text = seen if entered else self._wait_guild_page(
            float(self.config.get("loading 出现等待秒数", 6.0))
            + float(self.config.get("公会签到成功等待秒数", 8.0)),
            load=True,
        )
        self.info_set("公会签到 OCR", text or "-")
        self._status_set("公会签到成功", "是" if state else "否")
        if state is None:
            self.log_info(
                f"公会签到：公会入口按了{len(presses)}次都没看到公会页面"
                "（游戏没反应或可能未加入公会），未签到。"
            )
            return self._step_failed(f"公会入口按了{len(presses)}次都没进入公会页面")
        if state == "toast":
            self.log_info("公会签到：检测到签到成功提示。")
            self._sleep_after_recognition()
            self._click_reference(  # 不用确认：关签到提示，下面回主页会再确认
                *GUILD_SIGN_IN_SUCCESS_ACKNOWLEDGE_REFERENCE_POINT, after_sleep=0.5
            )
        elif linger and self._wait_guild_toast(GUILD_TOAST_LINGER_SECONDS):
            self.log_info("公会签到：进入公会页面后出现签到成功提示。")
        else:
            self.log_info("公会签到：已进入公会页面（今日签到提示已出现过或未弹出）。")
        # Entering the guild page is the sign-in: a popup over home on the
        # way back does not undo it.
        if not self._return_home_from_guild():
            return self._home_after_done("公会签到")
        return True

    def _wait_guild_toast(self, timeout: float) -> bool:
        """Wait on the guild page for the sign-in panel; tap it away when shown."""
        if not wait_for(
            lambda: self._wait_guild_page(0.0)[0] == "toast", timeout, sleep=self.sleep, poll=0.5
        ):
            return False
        self._sleep_after_recognition()
        self._click_reference(  # 不用确认：之后返回主页并看公会图标的「!」
            *GUILD_SIGN_IN_SUCCESS_ACKNOWLEDGE_REFERENCE_POINT, after_sleep=0.5
        )
        return True

    def _wait_guild_page(self, timeout: float, load: bool = False) -> tuple[str | None, str]:
        """"toast" (签到成功 shown), "page" (guild page UI) or None.

        The sign-in words count only over the guild page itself: event login
        popups use the same words (player 2026-10-21, many popups on entry:
        the step said done and the guild was never entered).  Such a popup
        is tapped away on a blank spot.

        ``load``: the page comes after the guild loading screen (load_wait)."""
        end_at = monotonic() + timeout
        wait = load_wait(monotonic(), timeout, before=scene_at_press(self)) if load else None
        text = ""
        while True:
            frame = self.capture_frame()
            text = self._ocr_text(frame, name="公会页面")
            page_hits = self._keyword_match_count(text, GUILD_PAGE_KEYWORDS)
            toast = self._keyword_match_count(text, GUILD_SUCCESS_KEYWORDS) >= 1
            if toast and page_hits >= 1:
                return "toast", text
            if page_hits >= 2:
                return "page", text
            if toast:
                self._tap_away_popup()  # 不用确认：循环里弹窗还在会再点（同处 2 秒内不重点）
            if wait is not None:
                if wait.over(frame, monotonic(), loading=is_loading_dark(frame)):
                    return None, text
            elif monotonic() >= end_at:
                return None, text
            self.sleep(0.5)

    def _tap_away_popup(self) -> None:
        """Tap the blank spot under a popup that is not the guild page."""
        now = monotonic()
        last = getattr(self, "_popup_tapped_at", None)
        if last is not None and now - last < GUILD_POPUP_TAP_SECONDS:
            return
        self._popup_tapped_at = now
        # A popup the shared closer knows first (live 2K 2026-10-22: the
        # 公告 list over 主页 carries 签到 words; the blank spot is outside it
        # and the run stood still until stopped).
        if self.close_known_popup("公会签到", info_only=True):
            return
        self.log_info("公会签到：看到「签到成功」类文字但不是公会页面（别的弹窗），点空白处关掉。")
        self.operate_click(  # 不用确认：调用方接着看公会页面或主页
            *HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT, after_sleep=0.5
        )

    def _return_home_from_guild(self) -> bool:
        """Leave the guild page with bounded back-click retries.

        返回键点击可能被切页动画吞掉（BUG-20260901-02：单击定胜负让游戏
        滞留公会页面，本批与后续批次的公会任务全部失败）；主页确认失败且
        全帧 OCR 仍能读到公会页面关键字时才补点返回键，最多 4 次。

        桌面分身 1080p 2026-10-18: the first two presses right after the
        sign-in were both swallowed and each waited 4 s for home (11 s in
        all).  Home shows within 2 s once a press works, so the look after
        a press is 2 s; the last press keeps the 4 s look.
        """
        home_ok = False
        for attempt in range(1, GUILD_BACK_ATTEMPTS + 1):
            self._click_reference(*BACK_BUTTON_REFERENCE_POINT, after_sleep=1.0)  # 不用确认：循环里没回主页再按（最多 4 次）
            last = attempt >= GUILD_BACK_ATTEMPTS
            look = GUILD_BACK_LAST_LOOK_SECONDS if last else GUILD_BACK_LOOK_SECONDS
            if self._wait_for_home_confirmation("公会签到返回主页", timeout=look):
                home_ok = True
                break
            if last:
                break
            text = self._ocr_text(self.capture_frame(), name="公会签到返回页面")
            if self._keyword_match_count(text, GUILD_PAGE_KEYWORDS) < 1:
                # Off the guild page but home not confirmed: an event popup
                # dims home (2K 桌面分身 2026-10-16: 万圣节每日钻石通行证 7-day
                # login popup covered the left column; the sign-in itself
                # had worked).  Tap the blank spot once, as for the login
                # notices, and look again.
                if not self.close_known_popup("公会签到返回主页", info_only=True):
                    self.log_info("公会签到：已离开公会页面，但主页被弹窗挡住，点空白处关掉再确认。")
                    self.operate_click(  # 不用确认：下一行看主页
                        *HOME_ANNOUNCEMENT_CLEAR_RELATIVE_POINT, after_sleep=1.0
                    )
                home_ok = self._wait_for_home_confirmation("公会签到返回主页", timeout=4.0)
                break
            self.log_info(
                f"公会签到：第{attempt}次返回未生效（仍在公会页面），补点返回键。"
            )
        self._status_set("公会签到返回主页结果", "通过" if home_ok else "失败")
        return home_ok

    def run_business_collect(self) -> bool:
        """一键收菜 on the 每日结算 page (game update 2026-12-03): the
        餐馆营业额 row's 结算 and the 渔笼 row's 回收 (src/tasks/daily_settle)."""
        if not self._wait_for_home_confirmation("一键收菜入口前主页确认"):
            return self._step_failed("开始前不在主页（可能被弹窗挡住）")
        rows = (daily_settle.RESTAURANT_SALES, daily_settle.FISH_TRAP)
        results = self._settle_rows(rows)
        self._status_set("一键收菜结果", daily_settle.results_text(results) or "没进到每日结算")
        if not results:
            return self._step_failed("没进到「每日结算」页面")
        row_results = [results.get(row.label) for row in rows]
        if daily_settle.ROW_FAILED in row_results:
            return self._step_failed("每日结算里按了收菜，没确认领到")
        if all(result == daily_settle.ROW_MISSING for result in row_results):
            return self._step_failed("每日结算页面上没找到「餐馆营业额」和「渔笼」两行")
        if results.get(daily_settle.HOME_KEY) == daily_settle.ROW_FAILED:
            return self._home_after_done("一键收菜")
        return True

    def run_content_rewards(self) -> bool:
        """每日结算's 游戏内容奖励 row (game update 2026-12-03): its 完成 hands
        out the day's 派遣, 末日之书, 恶魔城 and 广场·众女神像 rewards at once
        (Leo 12-03 「所以以後不用等小精靈派遣 也不用去領女神像了」)."""
        if not self._wait_for_home_confirmation("游戏内容奖励入口前主页确认"):
            return self._step_failed("开始前不在主页（可能被弹窗挡住）")
        row = daily_settle.CONTENT_REWARDS
        results = self._settle_rows((row,))
        self._status_set("游戏内容奖励结果", daily_settle.results_text(results) or "没进到每日结算")
        if not results:
            return self._step_failed("没进到「每日结算」页面")
        result = results.get(row.label)
        if result == daily_settle.ROW_FAILED:
            return self._step_failed("每日结算里按了「游戏内容奖励」的完成，没确认领到")
        if result == daily_settle.ROW_MISSING:
            return self._step_failed("每日结算页面上没找到「游戏内容奖励」这一行")
        if results.get(daily_settle.HOME_KEY) == daily_settle.ROW_FAILED:
            return self._home_after_done("游戏内容奖励")
        return True

    def _note_why(self, why: str) -> None:
        """The shared page helpers (claim_page) note why into this step."""
        self._step_failed(why)

    def _home_still_showing(self, looks: int = 2) -> bool:
        """Home on ``looks`` frames in a row, read only (never clicks)."""
        for look in range(looks):
            if look:
                self.sleep(0.35)
            if not self._home_confirmation_signals(self.capture_frame(), "入口重试 抽抽乐")[0]:
                return False
        return True
