"""循环砍价: find the chapter-1 merchant, 砍价, close the shop, again.

Leo (2026-10-11): the daily trade's pre-buy steps on a loop, with the number
of rounds set on the 跑商 page.  Nothing is bought.  Leo (2026-12-05): the
game now keeps the experience, so the loop runs the full count: no stop at
传说 or at the star-up prompt.
"""

from __future__ import annotations

from ok.task.exceptions import FinishedException, TaskDisabledException
from qfluentwidgets import FluentIcon

from src.tasks.BaseBD2Task import stuck_reason
from src.tasks.MapTradeTask import (
    TRADE_OCR_THRESHOLD_KEY,
    TRADE_VISION_THRESHOLD_KEY,
    MapAutomationTaskBase,
)
from src.tasks.map_trade.models import NavigationResult, ScreenState
from src.tasks.map_trade.navigator import Navigator
from src.tasks.map_trade.navigator_trade import (
    BARGAIN_PAID_MESSAGE,
    BARGAIN_UPGRADE_MESSAGE,
    NO_BARGAIN_TALENT_MESSAGE,
)
from src.tasks.map_trade.vision import Vision
from src.utils.frozen_screen import ConnectionLost, FrozenScreen, FrozenWatch
from src.utils.wait_limits import LOADING_MAX_SECONDS

LOOP_COUNT_KEY = "循环次数"
DEFAULT_LOOPS = 10
MAX_LOOPS = 200  # Leo 2026-10-11: at most 200 rounds
# The game still refusing with 可以强化砍价了 (Leo 2026-12-05: it keeps the
# experience now, so this should not show): redone once, then said.
FULL_SKILL_MESSAGE = "游戏提示要先升星才能继续砍价"
# Player 2026-12-05 「经常次数没完成就断了」: one unread screen ended the
# whole loop.  A round that does not finish is redone once from the merchant
# menu (or from finding him again); the loop stops only when the same round
# fails twice in a row (Leo: cheap steps retry once, then say why).
ROUND_TRIES = 2


def loop_count(value) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = DEFAULT_LOOPS
    return max(1, min(MAX_LOOPS, count))


class BargainLoopTask(MapAutomationTaskBase):
    """Bargain with 无聊收集狂大叔 a set number of times, buying nothing."""

    recover_home_on_failure = True
    start_from_home = True
    goes_on_after_login = True  # the rounds done are kept (run)
    _done = 0

    vision_threshold_key = TRADE_VISION_THRESHOLD_KEY
    ocr_threshold_key = TRADE_OCR_THRESHOLD_KEY
    task_log_name = "循环砍价"
    diagnostic_prefix = "bargain_loop"
    status_keys = [
        "状态",
        "当前阶段",
        "导航状态",
        "已砍价次数",
        "Log",
        "Warning",
        "Error",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "循环砍价"
        self.description = "到第一章商人处：砍价 → 关闭商店，重复设置的次数，不买东西。"
        self.icon = FluentIcon.SHOPPING_CART
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = False  # run from the 跑商 page
        self.default_config.update(
            {
                LOOP_COUNT_KEY: DEFAULT_LOOPS,
                TRADE_VISION_THRESHOLD_KEY: 0.72,
                TRADE_OCR_THRESHOLD_KEY: 0.20,
                "加载页面等待秒数": LOADING_MAX_SECONDS,
            }
        )
        self.config_description.update(
            {
                LOOP_COUNT_KEY: "找商人 → 砍价 → 关闭商店 算一次；会跑完设置的次数。",
            }
        )
        self.config_type.update(
            {
                LOOP_COUNT_KEY: {"min": 1, "max": MAX_LOOPS, "step": 1},
                "加载页面等待秒数": {"min": 10.0, "max": 120.0, "step": 1.0},
            }
        )

    def _go_home_before_run(self) -> None:
        # Leo 2026-10-11: a player already standing at 无聊收集狂大叔 (or in
        # his menu) starts bargaining right there, no 主页 and no cartridge.
        self._start_spot = self._merchant_spot()
        if self._start_spot:
            where = "商人菜单" if self._start_spot == "menu" else "商人旁"
            self.log_info(f"循环砍价：已经在{where}，直接开始砍价。")
            return
        super()._go_home_before_run()

    def _merchant_spot(self) -> str:
        """menu / prompt / "" — read before anything is pressed."""
        try:
            navigator = Navigator(self, Vision(self))
            if navigator._merchant_menu_shown() and navigator._menu_bargain_readable(1.0):
                return "menu"
            if navigator._wait_for_merchant_prompt(1.0):
                return "prompt"
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:
            pass  # not read: the usual route from 主页
        return ""

    def run(self):
        total = loop_count(self.config.get(LOOP_COUNT_KEY, DEFAULT_LOOPS))
        navigator = Navigator(self, Vision(self))
        # Back after a new login: the rounds before it count.
        self._done = self._done if self.__dict__.pop("_going_on", False) else 0
        self.info_set("已砍价次数", f"{self._done}/{total}")
        self.info_set("状态", f"循环砍价启动，共 {total} 次。")
        home = False
        try:
            ok, message = self._loop(navigator, total)
        except ConnectionLost:
            raise
        except FrozenScreen as exc:
            # Said here, before the trip home rewrites 当前阶段: the summary
            # of a v0.5.16 player run named 「返回章节主页」 and the start line
            # 「启动，共 200 次」 instead of the round it stuck on.
            ok, message = False, self._stuck_here(stuck_reason(self, exc))
            self._note_phase_problem("fail", message)
        finally:
            home = self._return_home_after_phases(navigator)
        if not home:
            ok = False
            message = f"{message}；砍完后回不到主页" if message else "砍完后回不到主页"
        done = self._done
        summary = f"循环砍价：完成 {done}/{total} 次。"
        if ok:
            self.info_set("状态", f"{summary}{message}")
            self.log_completion(f"{summary}{message}")
            return True
        self.info_set("状态", f"{summary}停下原因：{message}")
        self.log_warning(f"{summary}停下原因：{message}", notify=True)
        return False

    def _loop(self, navigator, total: int) -> tuple[bool, str]:
        # Started in his menu: the first 砍价 is pressed right there.  Started
        # beside him: the buy flow presses his prompt first.
        in_menu = getattr(self, "_start_spot", "") == "menu"
        round_no = self._done + 1
        tries = 0
        while round_no <= total:
            tries += 1
            # Leo 2026-10-11: after closing the discount shop the merchant
            # menu is still up; bargain again there, no leaving and re-talking.
            # Leo 2026-12-05 「不用升星 也不用停止 因為現在會存經驗 就是把
            # 指定的目標次數跑完就對了」: 传说 is no reason to stop.
            if in_menu:
                self.info_set("当前阶段", f"第 {round_no}/{total} 次：在商人菜单砍价")
                entered = self._guarded(
                    lambda: navigator.bargain_in_menu(refuse_paid=True, stop_at_legend=False)
                )
            else:
                self.info_set("当前阶段", f"第 {round_no}/{total} 次：找商人并砍价")
                entered = self._guarded(
                    lambda: navigator.enter_q_sp6_buy_flow(
                        bargain=True, refuse_paid=True, stop_at_legend=False
                    )
                )
            if not entered.success and entered.message == BARGAIN_PAID_MESSAGE:
                # Never retried: a paid currency is never spent.
                return self._stop_here("enter", f"第 {round_no} 次砍价没按：{entered.message}")
            if not entered.success and entered.message == NO_BARGAIN_TALENT_MESSAGE:
                # Never retried: no 席比雅, no 砍价 card (player 2026-12-12).
                return self._stop_here("enter", f"第 {round_no} 次砍价没按：{entered.message}")
            failed = ""
            if not entered.success and entered.message == BARGAIN_UPGRADE_MESSAGE:
                failed = f"第 {round_no} 次砍价没成功：{FULL_SKILL_MESSAGE}"
            elif not entered.success:
                failed = f"第 {round_no} 次砍价没成功：{entered.message}"
            elif entered.state != ScreenState.SHOP:
                failed = f"第 {round_no} 次砍价后没看到商店页（{entered.state.value}）"
            if failed:
                if tries >= ROUND_TRIES:
                    return self._stop_here("enter", f"{failed}（已重做 {tries - 1} 次）")
                in_menu = self._redo_round(navigator, failed)
                continue
            self.info_set("当前阶段", f"第 {round_no}/{total} 次：关闭商店")
            closed = self._guarded(navigator.close_discount_shop_to_menu)
            # The bargain already counted once the shop opened.
            self._done = round_no
            self.info_set("已砍价次数", f"{round_no}/{total}")
            round_no += 1
            tries = 0
            if closed.success:
                in_menu = True
                continue
            # The shop is gone, or still up: look at what is left before the
            # next round (a shop that did not close is closed again there).
            self.log_info(f"循环砍价：{closed.message}，先回到商人菜单再砍下一次。")
            in_menu = self._back_to_menu(navigator)
            if not in_menu and closed.state == ScreenState.SHOP and self._shop_still_up(navigator):
                return self._stop_here(
                    "close", f"第 {round_no - 1} 次关闭商店没成功：{closed.message}"
                )
        return True, ""

    def _redo_round(self, navigator, failed: str) -> bool:
        """Keep the 问题摘要 frame of the miss, then get back to the merchant
        menu for the same round; False = find the merchant again."""
        self.log_info(f"循环砍价：{failed}，回到商人菜单重做这一次。")
        self._save_diagnostic(f"{self.diagnostic_prefix}_round_redo")
        return self._back_to_menu(navigator)

    def _back_to_menu(self, navigator) -> bool:
        back = getattr(navigator, "back_to_bargain_menu", None)
        if not callable(back):
            return False
        try:
            return bool(back())
        except ConnectionLost:
            raise
        except FrozenScreen as exc:
            self._stuck_here(stuck_reason(self, exc))
            return False  # find the merchant again

    def _guarded(self, step) -> NavigationResult:
        """One step of a round; the stuck watch firing inside it is that
        round's miss, redone like any other.

        v0.5.16 player 2026-12-05 「还是会没到设定次数就退」: the watch (same
        screen 10 s) fired inside a round, the exception left the loop past
        the redo, and the run ended after going home.
        """
        try:
            return step()
        except ConnectionLost:
            raise
        except FrozenScreen as exc:
            return NavigationResult(False, ScreenState.UNKNOWN, self._stuck_here(stuck_reason(self, exc)))

    def _stuck_here(self, why: str) -> str:
        """``why`` (stuck_reason: the round it fired in) is logged, the frame
        kept and the watch started over, or every later look fails at once."""
        self.log_warning(f"循环砍价：{why}。")
        self._save_diagnostic(f"{self.diagnostic_prefix}_round_frozen")
        if getattr(self, "_frozen_watch", None) is not None:
            self._frozen_watch = FrozenWatch()
        return why

    def _shop_still_up(self, navigator) -> bool:
        classify = getattr(navigator, "classify_trade", None)
        if not callable(classify):
            return False
        try:
            return classify() == ScreenState.SHOP
        except ConnectionLost:
            raise
        except FrozenScreen as exc:
            self._stuck_here(stuck_reason(self, exc))
            return True  # not read: the shop may still be up, stop and say so

    def _stop_here(self, step: str, message: str) -> tuple[bool, str]:
        """Keep the 问题摘要 frame before going home: the step, why, the screen."""
        self._note_phase_problem("fail", message)
        self._save_diagnostic(f"{self.diagnostic_prefix}_{step}_failed")
        return False, message
