from pathlib import Path

from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.task_vision_mixin import BACK_LOOK_SECONDS, LOADING_TEMPLATE, TaskVisionMixin, loading_gone_seconds
from src.utils import day_record
from src.utils.ocr_count import count_values
from src.utils.ocr_utils import keyword_match_count
from src.utils.press_confirm import SECOND_PRESS_SECONDS, SLOW_PC_GRACE_SECONDS
from src.utils.press_next import Next, per_frame, press_next
from src.utils.wait_limits import LOADING_MAX_SECONDS, STUCK_SECONDS, StillTimer, is_loading_dark, load_wait, scene_at_press
from src.utils import ocr_size
from src.utils.stop_exc import reraise_if_stopping

KEYWORD_MATCH_RATIO = 0.9

# 免费入口重试前对同一新帧的状态判定结果（BUG-20260913-01）。
FREE_ENTRY_RETRY_READY = "ready"
FREE_ENTRY_RETRY_DIALOG = "dialog"
FREE_ENTRY_RETRY_LOADING = "loading"
FREE_ENTRY_RETRY_CHANGED = "changed"

# 以下点击点均为 1920×1080 参考（_click_reference 按当前客户区归一）。
GACHA_ENTRY_REFERENCE_POINT = (162, 986)
EQUIPMENT_TAB_REFERENCE_POINT = (175, 432)
# The 服装 tab above it (2K clone recording 2026-11-03, 繁中 and 简中: the
# tab icons stand at about (170, 328) and (170, 432) in 1080p terms).
CLOTHING_TAB_REFERENCE_POINT = (175, 328)
# A short look for the 服装抽抽乐 title before the tab is pressed: the
# gacha page itself was already confirmed, so no loading is waited out here.
CLOTHING_FIRST_LOOK_SECONDS = 3.0
BACK_BUTTON_REFERENCE_POINT = (105, 51)
FREE_GACHA_BUTTON_REFERENCE_POINT = (347, 973)
CONFIRM_DIALOG_OK_REFERENCE_POINT = (1045, 649)
RESULT_PAGE_CLOSE_REFERENCE_POINT = (1420, 326)
SKIP_BUTTON_REFERENCE_POINT = (1770, 60)
# Presses of the home entry after the first while home still shows.
ENTRY_REPRESSES = 2
# How long the result page's skip button is clicked before waiting for the
# 抽抽乐券 popup. 3 s sometimes ended before the result animation did (user
# request 2026-09-27), so the burst is 4 s.
RESULT_SKIP_BURST_KEY = "结果跳过连续点击秒数"
RESULT_SKIP_BURST_SECONDS = 4.0
CONFIRM_GONE_RECHECK_SECONDS = 0.5
# Saved configs still hold the old default; a stored 3.0 is that default, not
# a user choice, so it is raised to the new one when the config loads.
LEGACY_RESULT_SKIP_BURST_SECONDS = 3.0
# On a slow PC the result animation outlasted burst + OCR wait and the run
# failed after the free pull was spent: past the OCR wait, skip is pressed
# again with a ticket-popup check before every press, up to this long while
# the animation keeps moving; a screen still for STUCK_SECONDS ends it sooner.
RESULT_TOTAL_SECONDS = 30.0
# The skip corner is only pressed on an unknown (animation) screen: never on
# the gacha page (currency bar), the confirm dialog, or anything that sells.
SKIP_UNSAFE_KEYWORDS = ["购买", "充值"]
# Both pools' free draws done this game day (Leo 2026-10-31 「都已經成功抽了
# 工具應該要紀錄起來吧」): kept the moment the draws end, however the run ends.
DRAWN_RECORD_PATH = Path("configs") / "free_gacha_drawn.json"


class FreeGachaTask(TaskVisionMixin, BaseBD2Task):
    recover_home_on_failure = True
    start_from_home = True
    frozen_retry = True
    vision_threshold_key = "加载页面阈值"
    ocr_threshold_key = "抽卡 OCR 阈值"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "白嫖抽抽乐"
        self.description = "领取服装和装备的所有免费抽抽乐。"
        self.icon = FluentIcon.GAME
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True
        self._init_vision_state()
        self.default_config.update(
            {
                "加载页面阈值": 0.72,
                "主页压暗阈值": 185.0,
                "抽卡 OCR 阈值": 0.2,
                "loading 出现等待秒数": 6.0,
                "loading 消失等待秒数": LOADING_MAX_SECONDS,
                "抽卡页面等待秒数": LOADING_MAX_SECONDS,
                "免费抽按钮等待秒数": 3.0,
                "确认弹窗等待秒数": 8.0,
                "确认弹窗重试次数": 2,
                "确认提交重试次数": 2,
                RESULT_SKIP_BURST_KEY: RESULT_SKIP_BURST_SECONDS,
                "结果页 OCR 等待秒数": 5.0,
                "结果页 OCR 间隔秒数": 0.1,
                "主页确认等待秒数": 10.0,
                "跳过点击间隔秒数": 0.2,
                "结果页关闭前等待秒数": 1.0,
                "结果页返回前等待秒数": 1.0,
                "抽卡页面关键词最低命中数": 3,
                "确认弹窗关键词最低命中数": 2,
                "结果页关键词最低命中数": 3,
            }
        )
        self.config_description.update(
            {
                "主页压暗阈值": "主页左列灰度 p99 低于该值视为被公告压暗（0-255）。",
                "抽卡页面关键词最低命中数": "确认已进入抽卡页所需的 OCR 关键词数量。",
                "确认弹窗关键词最低命中数": "确认抽抽乐弹窗所需的 OCR 关键词数量。",
                "确认弹窗重试次数": "免费入口点击后确认弹窗未出现时的额外重试次数。",
                "确认提交重试次数": "确认弹窗点击提交后弹窗仍未关闭时的额外重试次数。",
                RESULT_SKIP_BURST_KEY: "抽卡结果页连续点击跳过按钮的最长时间。",
                "结果页 OCR 等待秒数": (
                    "连续点击结束后，只识别不点击地等待抽抽乐券详情页的时间；"
                    "之后边识别边点跳过，总共最多 30 秒。"
                ),
                "结果页 OCR 间隔秒数": "等待抽抽乐券详情页时的 OCR 识别间隔。",
                "结果页关闭前等待秒数": "识别到抽抽乐券结果页后，点击右上角关闭前等待的时间。",
                "结果页返回前等待秒数": "点击右上角关闭后，再点击左上角返回前等待的时间。",
                "结果页关键词最低命中数": "结果页返回确认使用 3 个固定 OCR 关键词。",
            }
        )

    def load_config(self):
        super().load_config()
        try:
            stored = float(self.config.get(RESULT_SKIP_BURST_KEY, RESULT_SKIP_BURST_SECONDS))
        except (TypeError, ValueError):
            return
        if stored == LEGACY_RESULT_SKIP_BURST_SECONDS:
            self.config[RESULT_SKIP_BURST_KEY] = RESULT_SKIP_BURST_SECONDS

    def run(self):
        if day_record.done_today(DRAWN_RECORD_PATH):
            self.done_already("今天已经抽过")
            self.info_set("状态", "白嫖抽抽乐今天已经抽过。")
            self.log_info("白嫖抽抽乐：今天已经抽完免费抽抽乐，跳过。")
            return True

        self.info_set("状态", "启动白嫖抽抽乐。")
        if not self._wait_for_home_confirmation("白嫖抽抽乐入口前主页确认"):
            self.info_set("状态", "白嫖抽抽乐入口前主页确认失败。")
            self.log_info("白嫖抽抽乐：入口前还没认出主页（左边按钮字样、画面亮度、抽抽乐字样没有同时对上），不点击抽抽乐入口。")
            return False
        if not self._enter_gacha_page():
            return self._fail_run("进入抽卡页")

        # 通用抽卡页关键词在装备页同样能命中，无法证明首段处于服装池
        # （BUG-20260913-01 合并前 review）：没看到服装抽抽乐就点服装页签再看。
        if not self._ensure_clothing_pool("确认服装池"):  # 有备案：先看标题，再点服装页签、补点
            return self._fail_run("确认服装池")

        if not self._run_free_section(
            "服装抽抽乐",
            verify_finished=True,
        ):
            return self._fail_run("服装抽抽乐")

        self._sleep_after_recognition()
        # 换池必须验证目标池标题：通用抽卡页关键词在服装页同样能命中，
        # 无法证明实际换池（BUG-20260913-01）。
        if not self._switch_to_equipment_pool("切换装备抽卡"):
            return self._fail_run("切换装备抽卡")

        if not self._run_free_section(
            "装备抽抽乐",
            verify_finished=True,
        ):
            return self._fail_run("装备抽抽乐")
        day_record.record_today(DRAWN_RECORD_PATH)

        self._sleep_after_recognition()
        if not self._return_home("抽抽乐返回主页"):
            # Both pools' free draws are done: the chore is judged on that,
            # not on the way home (player 2026-10-31: done draw shown 失败).
            self.home_after_done("白嫖抽抽乐")

        self.info_set("状态", "白嫖抽抽乐完成。")
        self.log_completion("白嫖抽抽乐：流程完成。")
        return True

    def _enter_gacha_page(self) -> bool:
        """The 抽抽乐 entry on home → the gacha page.

        A press the game dropped leaves home up; the wait then gave up and the
        whole chore failed (same class as the result-page back, player
        2026-11-02).  While home still shows, the entry is pressed again."""
        name = "进入抽卡页"
        from_home_again = True
        attempt = 0
        while attempt <= ENTRY_REPRESSES:
            if attempt:
                self.log_info(f"{name}：点了抽抽乐入口还在主页，补点一次（{attempt}/{ENTRY_REPRESSES}）。")
            self._click_reference(*GACHA_ENTRY_REFERENCE_POINT, after_sleep=0.5)  # 不用确认：下面等抽卡页，还在主页补点，别的画面回主页再点
            attempt += 1
            loading_state, gacha_found, _ = self._wait_loading_or_gacha_page(name)
            if loading_state == "stuck":
                return False
            if gacha_found:
                return True
            if self._home_confirmation_ok(self.capture_frame(), name):
                continue
            if self._wait_for_gacha_page(name):
                return True
            # Neither home nor the gacha page: the press opened something
            # else, or the page did not read.  Leo 2026-10-31 「總之最少都要補按」:
            # back to 主页 and press the entry once more, once.
            if not from_home_again:
                return False
            from_home_again = False
            self.log_info(f"{name}：点了抽抽乐入口后不在主页也不是抽卡页，回主页再点一次。")
            if not self._home_for_entry_retry(name):
                self.log_info(f"{name}：回不到主页，不再点入口。")
                return False
            attempt = 0
        self.log_info(f"{name}：补点 {ENTRY_REPRESSES} 次后还在主页。")
        return False

    def _home_for_entry_retry(self, name: str) -> bool:
        from src.tasks.recovery import recover_to_home

        return bool(recover_to_home(self)) and self._home_confirmation_ok(self.capture_frame(), name)

    def _pool_seen(self, frame, keywords: list[str], name: str) -> bool:
        return self._ocr_keywords_in_frame(frame, keywords, 1, name)[0]

    def _ensure_clothing_pool(self, name: str) -> bool:
        """The first pool must be 服装抽抽乐 before its free entry is pressed.

        The game opens on 服装 (2K clone 2026-11-03, 繁中 and 简中), but a
        title read badly once, or a page left on 装备, used to end the whole
        chore here with no remedy (Leo 2026-11-05 「一個地方沒辨識到就出錯」).
        Now: a short look for the title; else press the 服装 tab (a tab,
        harmless) and expect 服装抽抽乐, re-press while 装备抽抽乐 still
        shows; then the long wait; then one more press on any screen.  The
        free entry is still only pressed once 服装抽抽乐 was read.
        """
        found, _text = self._wait_for_ocr_keywords(
            CLOTHING_POOL_KEYWORDS,
            timeout=CLOTHING_FIRST_LOOK_SECONDS,
            minimum_matches=1,
            name=f"{name}_clothing_pool",
        )
        if found:
            self.log_info(f"{name}：已确认服装抽抽乐页面。")
            return True
        self.log_info(f"{name}：没马上看到服装抽抽乐，点服装页签再看。")
        outcome = press_next(
            name,
            lambda: self._click_reference(*CLOTHING_TAB_REFERENCE_POINT, after_sleep=0.8),
            [
                Next("服装抽抽乐", lambda f: self._pool_seen(f, CLOTHING_POOL_KEYWORDS, f"{name}_clothing_pool"), goal=True),
                Next("加载画面", is_loading_dark, loading=True),
                Next("装备抽抽乐", lambda f: self._pool_seen(f, EQUIPMENT_POOL_KEYWORDS, f"{name}_equipment_pool"), before=True),
            ],
            capture=self.capture_frame,
            sleep=self.sleep,
            log=self.log_info,
            timeout=BACK_LOOK_SECONDS,
            retry_after=0.5,
        )
        if outcome.reached:
            self.log_info(f"{name}：点了服装页签，已确认服装抽抽乐页面。")
            return True
        if outcome.screen == "装备抽抽乐":
            self.log_info(f"{name}：点了服装页签又补点一次，还是装备抽抽乐，不点免费入口。")
            return False
        if self._wait_for_clothing_pool_page(name):
            return True
        # Leo 2026-10-31 「總之最少都要補按」: one more press on any screen.
        self.log_info(f"{name}：点了服装页签没看到服装抽抽乐（{outcome.screen}），补点一次。")
        self._click_reference(*CLOTHING_TAB_REFERENCE_POINT, after_sleep=0.8)  # 不用确认：下面等服装抽抽乐标题
        return self._wait_for_clothing_pool_page(name)

    def _switch_to_equipment_pool(self, name: str) -> bool:
        """Press the 装备 tab, expect 装备抽抽乐; still 服装抽抽乐 → press again.

        The shop behind the pools keeps panning, so a swallowed tab press
        never looked stuck and was waited out to 45 s (same as the back press,
        player 2026-10-31; Leo 「其他地方也要套用」).
        """
        outcome = press_next(
            name,
            lambda: self._click_reference(*EQUIPMENT_TAB_REFERENCE_POINT, after_sleep=0.8),
            [
                Next("装备抽抽乐", lambda f: self._pool_seen(f, EQUIPMENT_POOL_KEYWORDS, f"{name}_equipment_pool"), goal=True),
                Next("加载画面", is_loading_dark, loading=True),
                Next("服装抽抽乐", lambda f: self._pool_seen(f, CLOTHING_POOL_KEYWORDS, f"{name}_clothing_pool"), before=True),
            ],
            capture=self.capture_frame,
            sleep=self.sleep,
            log=self.log_info,
            timeout=BACK_LOOK_SECONDS,
            retry_after=0.5,
        )
        if outcome.reached:
            self.log_info(f"{name}：已确认装备抽抽乐页面。")
            return True
        if outcome.screen == "服装抽抽乐":
            self.log_info(f"{name}：点了装备页签又补点一次，还是服装抽抽乐，不点免费入口。")
            return False
        if self._wait_for_equipment_pool_page(name):
            return True
        # Leo 2026-10-31 「總之最少都要補按」: one more press on any screen.
        self.log_info(f"{name}：点了装备页签没看到装备抽抽乐（{outcome.screen}），补点一次。")
        self._click_reference(*EQUIPMENT_TAB_REFERENCE_POINT, after_sleep=0.8)
        return self._wait_for_equipment_pool_page(name)

    def _return_home(self, name: str) -> bool:
        return self._back_to_home(
            name,
            BACK_BUTTON_REFERENCE_POINT,
            "抽卡页",
            lambda frame: self._ocr_keywords_in_frame(
                frame,
                GACHA_PAGE_KEYWORDS,
                int(self.config.get("抽卡页面关键词最低命中数", 3)),
                f"{name}_gacha_page",
            )[0],
        )

    def _fail_run(self, stage: str) -> bool:
        # 失败路径必须把"失败"写进状态，否则 run_history 会把本次运行
        # 记成成功，调度账本当天不再补跑（BUG-20260912-01）。
        self.info_set("状态", f"白嫖抽抽乐{stage}失败。")
        return False

    def _run_free_section(
        self,
        section_name: str,
        verify_finished: bool,
    ) -> bool:
        available, _text, judged = self._wait_for_free_gacha(section_name)
        if not available and judged:
            # A slow PC can draw the free entry after the wait: look again
            # before 「跳过」, which marks the day's free pull done.
            available, _text, judged_again = self._wait_for_free_gacha(
                section_name, timeout=SLOW_PC_GRACE_SECONDS
            )
            judged = judged or judged_again
        self.info_set(
            f"{section_name} 免费抽",
            "可领取" if available else ("无" if judged else "无法判断"),
        )
        if not available:
            if judged:
                self.log_info(f"{section_name}：未检测到所有免费抽抽乐，跳过。")
                return True
            # OCR 全程无文本时不能当作"无免费"成功跳过（BUG-20260913-01）。
            self.log_info(
                f"{section_name}：免费入口等待期间 OCR 未产出任何文本，无法判断是否有免费抽。"
            )
            return self._fail_run(f"{section_name}免费入口判断")

        if not self._open_confirm_dialog_with_retry(section_name):
            return self._fail_run(f"{section_name}确认弹窗")

        if not self._confirm_dialog_submission(section_name):
            return self._fail_run(f"{section_name}确认提交")

        if not self._handle_result_until_back(section_name):
            return self._fail_run(f"{section_name}结果处理")

        if verify_finished:
            still_available, _recheck_text, _recheck_judged = self._wait_for_free_gacha(
                section_name,
                timeout=1.5,
            )
            if still_available:
                self.log_info(f"{section_name}：返回后仍检测到所有免费抽抽乐。")
                return self._fail_run(f"{section_name}领取复核")
            self.log_info(f"{section_name}：免费抽已结束。")

        return True

    def _wait_loading_or_gacha_page(
        self,
        name: str,
        interval: float = 0.5,
    ) -> tuple[str, bool, str]:
        return self._wait_loading_or_ocr_keywords(
            name,
            GACHA_PAGE_KEYWORDS,
            minimum_matches=int(self.config.get("抽卡页面关键词最低命中数", 3)),
            ocr_name=f"{name}_gacha_page",
            interval=interval,
        )

    def _wait_loading_or_ocr_keywords(
        self,
        task_name: str,
        keywords: list[str],
        minimum_matches: int,
        ocr_name: str,
        interval: float = 0.5,
    ) -> tuple[str, bool, str]:
        # The caller presses the entry again after this: not sooner than a slow page comes.
        seconds = max(float(self.config.get("loading 出现等待秒数", 6.0)), SECOND_PRESS_SECONDS)
        end_at = monotonic() + seconds
        last_text = ""
        while monotonic() <= end_at:
            frame = self.capture_frame()
            found, text = self._ocr_keywords_in_frame(
                frame,
                keywords,
                minimum_matches,
                ocr_name,
            )
            last_text = text
            if found:
                self.log_info(f"{task_name}：已检测到下一阶段页面。")
                return "target", True, text

            loading = self._match(frame, LOADING_TEMPLATE)
            self.info_set(f"{task_name}_loading_appear", f"{loading.score:.3f}")
            if self._passes(loading, LOADING_TEMPLATE):
                return self._wait_loading_gone_or_ocr_keywords(
                    task_name,
                    keywords,
                    minimum_matches,
                    ocr_name,
                    last_text=last_text,
                    interval=interval,
                )
            self.sleep(interval)

        return "none", False, last_text

    def _wait_loading_gone_or_ocr_keywords(
        self,
        task_name: str,
        keywords: list[str],
        minimum_matches: int,
        ocr_name: str,
        last_text: str = "",
        interval: float = 0.5,
    ) -> tuple[str, bool, str]:
        end_at = monotonic() + loading_gone_seconds(self.config)  # Leo 2026-10-15
        while monotonic() <= end_at:
            frame = self.capture_frame()
            found, text = self._ocr_keywords_in_frame(
                frame,
                keywords,
                minimum_matches,
                ocr_name,
            )
            last_text = text
            if found:
                self.log_info(f"{task_name}：loading 期间已检测到下一阶段页面。")
                return "target", True, text

            loading = self._match(frame, LOADING_TEMPLATE)
            self.info_set(f"{task_name}_loading_gone", f"{loading.score:.3f}")
            if not self._passes(loading, LOADING_TEMPLATE):
                return "loading", False, last_text
            self.sleep(interval)

        self.log_info(f"{task_name}：UI_loading_black.png 未在限定时间内消失。")
        return "stuck", False, last_text

    def _wait_loading_or_home_confirmation(
        self,
        name: str,
        interval: float = 0.35,
    ) -> bool:
        end_at = monotonic() + float(self.config.get("loading 出现等待秒数", 6.0))
        while monotonic() <= end_at:
            frame = self.capture_frame()
            if self._home_confirmation_ok(frame, name):
                return True

            loading = self._match(frame, LOADING_TEMPLATE)
            self.info_set(f"{name}_loading_appear", f"{loading.score:.3f}")
            if self._passes(loading, LOADING_TEMPLATE):
                return self._wait_loading_gone_or_home_confirmation(name, interval=interval)
            self.sleep(interval)

        self.log_info(f"{name}：未检测到 UI_loading_black.png，继续确认主页。")
        return self._wait_for_home_confirmation(name, interval=interval)

    def _wait_loading_gone_or_home_confirmation(
        self,
        name: str,
        interval: float = 0.35,
    ) -> bool:
        end_at = monotonic() + loading_gone_seconds(self.config)  # Leo 2026-10-15
        while monotonic() <= end_at:
            frame = self.capture_frame()
            if self._home_confirmation_ok(frame, name):
                return True

            loading = self._match(frame, LOADING_TEMPLATE)
            self.info_set(f"{name}_loading_gone", f"{loading.score:.3f}")
            if not self._passes(loading, LOADING_TEMPLATE):
                return self._wait_for_home_confirmation(name, interval=interval)
            self.sleep(interval)

        self.log_info(f"{name}：UI_loading_black.png 未在限定时间内消失。")
        return False

    def _gacha_page_seconds(self) -> float:
        # A page after the gacha loading: a load wait, at least
        # LOADING_MAX_SECONDS while the screen loads or moves (Leo 2026-10-15
        # 「你單純等載入怎麼可以改成只等10秒」); see load_wait.
        try:
            return float(self.config.get("抽卡页面等待秒数", LOADING_MAX_SECONDS))
        except (TypeError, ValueError):
            return LOADING_MAX_SECONDS

    def _wait_for_gacha_page(self, name: str) -> bool:
        found, text = self._wait_for_ocr_keywords(
            GACHA_PAGE_KEYWORDS,
            timeout=self._gacha_page_seconds(),
            minimum_matches=int(self.config.get("抽卡页面关键词最低命中数", 3)),
            name=f"{name}_gacha_page",
            loading_extends=True,
        )
        self.info_set(f"{name} OCR", text or "-")
        if found:
            self.log_info(f"{name}：已确认抽卡页面。")
            return True
        self.log_info(f"{name}：未确认抽卡页面。")
        return False

    def _wait_for_free_gacha(
        self,
        section_name: str,
        timeout: float | None = None,
    ) -> tuple[bool, str, bool]:
        """等待免费入口关键词。

        返回是否命中、最后一次 OCR 文本，以及等待期间 OCR 是否产出过
        任何文本；全程空文本不得读作"无免费"（BUG-20260913-01）。
        """
        name = f"{section_name}_free_gacha"
        end_at = monotonic() + (
            float(timeout)
            if timeout is not None
            else float(self.config.get("免费抽按钮等待秒数", 3.0))
        )
        last_text = ""
        saw_text = False
        while monotonic() <= end_at:
            frame = self.capture_frame()
            found, text = self._ocr_keywords_in_frame(
                frame,
                FREE_GACHA_KEYWORDS,
                1,
                name,
            )
            last_text = text
            saw_text = saw_text or bool(text.strip())
            if found:
                self.info_set(f"{section_name} 免费抽 OCR", text or "-")
                return True, text, True
            self.sleep(0.5)
        self.info_set(f"{section_name} 免费抽 OCR", last_text or "-")
        return False, last_text, saw_text

    def _wait_for_confirm_dialog(self, section_name: str) -> bool:
        found, text = self._wait_for_ocr_keywords(
            CONFIRM_DIALOG_KEYWORDS,
            timeout=float(self.config.get("确认弹窗等待秒数", 8.0)),
            minimum_matches=int(self.config.get("确认弹窗关键词最低命中数", 2)),
            name=f"{section_name}_confirm",
        )
        self.info_set(f"{section_name} 确认 OCR", text or "-")
        if found:
            self.log_info(f"{section_name}：检测到确认抽抽乐弹窗。")
            return True
        self.log_info(f"{section_name}：未检测到确认抽抽乐弹窗。")
        return False

    def _open_confirm_dialog_with_retry(self, section_name: str) -> bool:
        """点击免费入口并等待确认弹窗；首击被吞时仅按同帧门禁有界重试。"""
        retries = max(0, int(self.config.get("确认弹窗重试次数", 2)))
        for attempt in range(1, retries + 2):
            if attempt > 1:
                state = self._free_entry_retry_state(section_name)
                if state == FREE_ENTRY_RETRY_DIALOG:
                    self.log_info(f"{section_name}：重试前已检测到确认抽抽乐弹窗，直接确认。")
                    return True
                if state != FREE_ENTRY_RETRY_READY:
                    self.log_info(
                        f"{section_name}：第 {attempt - 1} 次点击后未回到原池免费入口"
                        f"（状态 {state}），停止重试。"
                    )
                    return False
                self.log_info(
                    f"{section_name}：确认弹窗未出现且免费入口仍可见，"
                    f"重试免费入口点击（{attempt - 1}/{retries}）。"
                )
            self._sleep_after_recognition()
            self._click_reference(*FREE_GACHA_BUTTON_REFERENCE_POINT, after_sleep=0.5)
            if self._wait_for_confirm_dialog(section_name):
                return True
        return False

    def _confirm_dialog_submission(self, section_name: str) -> bool:
        """点击确认提交并在弹窗仍停留时有界重点；弹窗消失或进入加载即停。"""
        retries = max(0, int(self.config.get("确认提交重试次数", 2)))
        for attempt in range(1, retries + 2):
            self._sleep_after_recognition()
            self._click_reference(*CONFIRM_DIALOG_OK_REFERENCE_POINT, after_sleep=1.0)
            if not self._confirm_dialog_still_open(section_name):
                return True
            self.log_info(
                f"{section_name}：确认弹窗未关闭，重试确认点击（{attempt}/{retries}）。"
            )
        self.log_info(f"{section_name}：多次确认点击后弹窗仍未关闭。")
        return False

    def _confirm_dialog_still_open(self, section_name: str) -> bool:
        """确认弹窗是否仍在；loading 视为提交已生效进入转场。

        没看到弹窗时隔 0.5 秒再看一帧：慢电脑重绘中的一帧会漏读弹窗，接着的
        跳过连点就会点在弹窗上（Leo 2026-10-10「都可以適當加個1~2秒等看看」）。
        看到 loading 或弹窗就立刻下结论。
        """
        for look in range(2):
            if look:
                self.sleep(CONFIRM_GONE_RECHECK_SECONDS)
            state = self._confirm_dialog_frame_state(section_name)
            if state != "gone":
                return state == "open"
        return False

    def _confirm_dialog_frame_state(self, section_name: str) -> str:
        """同一新帧：loading / open / gone。"""
        frame = self.capture_frame()
        loading = self._match(frame, LOADING_TEMPLATE)
        self.info_set(f"{section_name}_submit_loading", f"{loading.score:.3f}")
        if self._passes(loading, LOADING_TEMPLATE):
            return "loading"
        text = self._ocr_text(frame, name=f"{section_name}_submit")
        dialog_hits = self._keyword_match_count(text, CONFIRM_DIALOG_KEYWORDS)
        self.info_set(f"{section_name}_submit 关键字", f"弹窗{dialog_hits}")
        if dialog_hits >= int(self.config.get("确认弹窗关键词最低命中数", 2)):
            return "open"
        return "gone"

    def _free_entry_retry_state(self, section_name: str) -> str:
        """同一新帧判定能否重试免费入口，四路信号不得跨帧拼接。"""
        frame = self.capture_frame()
        loading = self._match(frame, LOADING_TEMPLATE)
        self.info_set(f"{section_name}_retry_loading", f"{loading.score:.3f}")
        if self._passes(loading, LOADING_TEMPLATE):
            return FREE_ENTRY_RETRY_LOADING
        text = self._ocr_text(frame, name=f"{section_name}_retry")
        page_hits = self._keyword_match_count(text, GACHA_PAGE_KEYWORDS)
        pool_hits = self._keyword_match_count(text, (section_name,))
        free_hits = self._keyword_match_count(text, FREE_GACHA_KEYWORDS)
        dialog_hits = self._keyword_match_count(text, CONFIRM_DIALOG_KEYWORDS)
        self.info_set(
            f"{section_name}_retry 关键字",
            f"页面{page_hits} 池{pool_hits} 免费{free_hits} 弹窗{dialog_hits}",
        )
        if dialog_hits >= int(self.config.get("确认弹窗关键词最低命中数", 2)):
            return FREE_ENTRY_RETRY_DIALOG
        if (
            page_hits >= int(self.config.get("抽卡页面关键词最低命中数", 3))
            and pool_hits >= 1
            and free_hits >= 1
        ):
            return FREE_ENTRY_RETRY_READY
        return FREE_ENTRY_RETRY_CHANGED

    def _wait_for_equipment_pool_page(self, name: str) -> bool:
        found, text = self._wait_for_ocr_keywords(
            EQUIPMENT_POOL_KEYWORDS,
            timeout=self._gacha_page_seconds(),
            minimum_matches=1,
            name=f"{name}_equipment_pool",
            loading_extends=True,
        )
        self.info_set(f"{name} OCR", text or "-")
        if found:
            self.log_info(f"{name}：已确认装备抽抽乐页面。")
            return True
        self.log_info(f"{name}：未确认装备抽抽乐页面，可能仍停留在服装池。")
        return False

    def _wait_for_clothing_pool_page(self, name: str) -> bool:
        found, text = self._wait_for_ocr_keywords(
            CLOTHING_POOL_KEYWORDS,
            timeout=self._gacha_page_seconds(),
            minimum_matches=1,
            name=f"{name}_clothing_pool",
            loading_extends=True,
        )
        self.info_set(f"{name} OCR", text or "-")
        if found:
            self.log_info(f"{name}：已确认服装抽抽乐页面。")
            return True
        self.log_info(f"{name}：未确认服装抽抽乐页面，可能停留在装备池，不点击免费入口。")
        return False

    def _handle_result_until_back(self, section_name: str) -> bool:
        found, text = self._click_skip_until_back_page(section_name)
        self.info_set(f"{section_name} 结果 OCR", text or "-")
        if not found:
            self.log_info(f"{section_name}：连续点击跳过并持续 OCR 后未检测到抽抽乐券详情页。")
            return False

        self.log_info(f"{section_name}：已确认抽抽乐券详情页，等待后关闭并返回抽卡页面。")
        self.sleep(max(0.0, float(self.config.get("结果页关闭前等待秒数", 1.0))))
        self._click_reference(
            *RESULT_PAGE_CLOSE_REFERENCE_POINT,
            after_sleep=max(0.0, float(self.config.get("结果页返回前等待秒数", 1.0))),
        )
        # With the ticket popup closed the result page shows what was drawn;
        # it goes to the 跑完的结算 page's 抽到的 (Leo 2026-10-04).
        self._save_result_picture(section_name)
        return self._back_to_gacha_page(f"{section_name} 返回抽卡页")

    def _back_to_gacha_page(self, name: str) -> bool:
        """Back from the draw result to the gacha page, re-pressed if swallowed.

        Player 2026-11-02 (1080p window on 4K 150%): the one back press after
        the 抽抽乐券 popup closed did nothing, the result page stood still and
        the draw that was done ended as 失败 after 14 s.  Same shared back step
        as the way home: re-press, Esc, the arrow itself.
        """
        page_hits = int(self.config.get("抽卡页面关键词最低命中数", 3))
        ticket_hits = TICKET_POPUP_MIN_HITS
        read = per_frame(lambda frame: self._ocr_text(frame, name=f"{name}_back"))

        def gacha(frame) -> bool:
            return self._keyword_match_count(read(frame), GACHA_PAGE_KEYWORDS) >= page_hits

        def ticket(frame) -> bool:
            return self._keyword_match_count(read(frame), BACK_PAGE_KEYWORDS) >= ticket_hits

        def close_ticket(_frame) -> None:
            self._click_reference(*RESULT_PAGE_CLOSE_REFERENCE_POINT, after_sleep=0.5)

        return self._back_until(
            name,
            BACK_BUTTON_REFERENCE_POINT,
            "抽卡页",
            gacha,
            "抽卡结果页",
            lambda frame: gacha_result_page(read(frame)),
            lambda: self._wait_for_gacha_page(name),
            popups=(Next("抽抽乐券弹窗", ticket, then=close_ticket),),
        )

    def _save_result_picture(self, section_name: str) -> None:
        try:
            frame = self.capture_frame()
        except Exception as exc:
            reraise_if_stopping()
            self.log_info(f"{section_name}：结果画面截图失败（{exc}），不影响领取。")
            return
        from src.tasks import run_report

        run_report.save_picture(frame, "gacha")

    def _click_skip_until_back_page(self, section_name: str) -> tuple[bool, str]:  # 会补点：连续点跳过
        duration = max(
            0.0, float(self.config.get(RESULT_SKIP_BURST_KEY, RESULT_SKIP_BURST_SECONDS))
        )
        interval = max(0.05, float(self.config.get("跳过点击间隔秒数", 0.2)))
        minimum_matches = max(
            1,
            min(
                len(BACK_PAGE_KEYWORDS),
                int(self.config.get("结果页关键词最低命中数", len(BACK_PAGE_KEYWORDS))),
            ),
        )
        started = monotonic()
        end_at = started + duration

        while monotonic() < end_at:
            self._click_reference(*SKIP_BUTTON_REFERENCE_POINT, after_sleep=0.0)
            remaining = end_at - monotonic()
            if remaining <= 0:
                break
            self.sleep(min(interval, remaining))

        ocr_wait = max(0.0, float(self.config.get("结果页 OCR 等待秒数", 5.0)))
        ocr_interval = max(0.05, float(self.config.get("结果页 OCR 间隔秒数", 0.1)))
        # First only watch (as before), so a popup that is about to show is
        # never pressed on; then watch and press skip in turn.
        watch_until = monotonic() + ocr_wait
        deadline = max(watch_until, started + RESULT_TOTAL_SECONDS)
        pressing = True
        text = ""
        # Skip keeps being pressed, so only a screen that stopped moving tells
        # a stuck result from a long animation (Leo 2026-10-14 「頂多等8秒到10秒」).
        still = StillTimer()
        while True:
            frame = self.capture_frame()
            found, text = self._ocr_keywords_in_frame(
                frame, BACK_PAGE_KEYWORDS, minimum_matches, f"{section_name}_result"
            )
            if found:
                return True, text
            now = monotonic()
            if now > deadline:
                return False, text
            if still.still_for(frame, now) >= STUCK_SECONDS:
                self.log_info(
                    f"{section_name}：结果画面 {STUCK_SECONDS:.0f} 秒没有变化，也没认出结果页。"
                )
                return False, text
            if now <= watch_until:
                self.sleep(ocr_interval)
                continue
            if pressing and self._skip_press_unsafe(text):
                pressing = False
                self.log_info(f"{section_name}：画面不是抽卡动画，停止点击跳过，只等待结果页。")
            if pressing:
                self._click_reference(*SKIP_BUTTON_REFERENCE_POINT, after_sleep=0.0)
            self.sleep(interval)

    def _skip_press_unsafe(self, text: str) -> bool:
        return (
            self._keyword_match_count(text, GACHA_PAGE_KEYWORDS)
            >= int(self.config.get("抽卡页面关键词最低命中数", 3))
            or self._keyword_match_count(text, CONFIRM_DIALOG_KEYWORDS)
            >= int(self.config.get("确认弹窗关键词最低命中数", 2))
            or self._keyword_match_count(text, SKIP_UNSAFE_KEYWORDS) >= 1
        )

    def _wait_for_ocr_keywords(
        self,
        keywords: list[str],
        timeout: float,
        minimum_matches: int,
        name: str,
        interval: float = 0.5,
        loading_extends: bool = False,
    ) -> tuple[bool, str]:
        """``loading_extends``: the page comes after the gacha loading (Leo
        2026-10-15 「你單純等載入怎麼可以改成只等10秒」): see load_wait."""
        end_at = monotonic() + max(0.0, timeout)
        wait = load_wait(monotonic(), timeout, before=scene_at_press(self)) if loading_extends else None
        last_text = ""
        while True:
            frame = self.capture_frame()
            found, text = self._ocr_keywords_in_frame(
                frame,
                keywords,
                minimum_matches,
                name,
            )
            last_text = text
            if found:
                return True, text
            if wait is not None:
                if wait.over(frame, monotonic(), loading=is_loading_dark(frame)):
                    return False, last_text
            elif monotonic() > end_at:
                return False, last_text
            self.sleep(interval)

    def _ocr_keywords_in_frame(
        self,
        frame,
        keywords: list[str],
        minimum_matches: int,
        name: str,
    ) -> tuple[bool, str]:
        text = self._ocr_text(frame, name=name)
        count = self._keyword_match_count(text, keywords)
        self.info_set(f"{name} 关键字", f"{count}/{len(keywords)}")
        return count >= minimum_matches, text

    def _ocr_text(self, frame, name: str) -> str:
        try:
            boxes = self.ocr(
                frame=frame,
                threshold=float(self.config.get("抽卡 OCR 阈值", 0.2)),
                target_height=ocr_size.READ_HEIGHT,
                log=False,
                name=name,
            )
        except Exception as exc:
            reraise_if_stopping()
            self.info_set(f"{name} OCR 错误", str(exc))
            return ""

        return " ".join(box.name for box in boxes if getattr(box, "name", ""))

    @staticmethod
    def _keyword_match_count(
        text: str,
        keywords: list[str] | tuple[str, ...],
    ) -> int:
        return keyword_match_count(text, keywords, fuzzy_ratio=KEYWORD_MATCH_RATIO)

# The two disclaimer lines render in Traditional characters on some accounts
# (e.g. Taiwan: "本抽抽樂的Pickup對象..."), and 服装抽抽乐 is absent on the
# equipment pool, so the equipment page could only reach 2/5 and the return
# check failed every day (2026-09-26).  查看概率 / 抽抽乐记录 / 装备抽抽乐 are
# on the gacha pages regardless of region.
GACHA_PAGE_KEYWORDS = [
    "服装抽抽乐",
    "装备抽抽乐",
    "服装",
    "装备",
    "查看概率",
    "抽抽乐记录",
    "本抽抽乐的Pickup对象及日程可能会在后续有所变动",
    "角色和装备在未来可能会通过其他方式重新贩售或发放",
]

FREE_GACHA_KEYWORDS = ["所有免费抽抽乐"]
CLOTHING_POOL_KEYWORDS = ["服装抽抽乐"]
EQUIPMENT_POOL_KEYWORDS = ["装备抽抽乐"]
CONFIRM_DIALOG_KEYWORDS = ["确认抽抽乐", "是否全部进行"]
BACK_PAGE_KEYWORDS = ["抽抽乐券", "可免费抽1次的抽抽乐券", "查看获取途径"]


# The draw result page after the 抽抽乐券 popup closed (player frame
# 2026-11-02): only the currency bar (付费 / 免费) and the pity counter
# 「23/100」 carry text; the gacha page's titles are gone.  Both cues together,
# and none of the gacha page's keywords (checked first by the caller).
RESULT_CURRENCY_KEYWORDS = ["付费", "免费"]
# Two of the 抽抽乐券 popup's lines: it is still up, close it (✕) first.
TICKET_POPUP_MIN_HITS = 2


# 主页's bottom button 「付费商店」 is no 「付费」 currency: under the 通行证
# page (drawn over a dimmed 主页) it read with the pass's 「20/24」 as a result
# page (player 4K v0.4.1 2026-11-19, tests/test_page_lookalikes.py).
NOT_CURRENCY_WORDS = ("付费商店", "付費商店")


def result_page_text(text: str) -> bool:
    currency_text = str(text)
    for word in NOT_CURRENCY_WORDS:
        currency_text = currency_text.replace(word, " ")
    return bool(count_values(text)) and (
        keyword_match_count(currency_text, RESULT_CURRENCY_KEYWORDS) >= 1
    )


def gacha_result_page(text: str) -> bool:
    """The result page on one OCR text: not the gacha page, not the popup."""
    return (
        result_page_text(text)
        and keyword_match_count(text, GACHA_PAGE_KEYWORDS, fuzzy_ratio=KEYWORD_MATCH_RATIO) < 3
        and keyword_match_count(text, BACK_PAGE_KEYWORDS, fuzzy_ratio=KEYWORD_MATCH_RATIO) < TICKET_POPUP_MIN_HITS
    )
