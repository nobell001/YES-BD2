"""「＋」 of 格鲁Talk: more 相遇 for 装饰币, never for 钻石.

Leo 2026-12-28 「格魯talk加一個用家具幣補充次數的功能」「讓玩家選擇要不要補充」
「預設三次」「絕對不要按到鑽石」.  The dialog has two buttons that differ only by
the little picture of the money on them.  What has to hold before a press:

* the dialog reads as 今日相遇次数补充 with its own 「N/3」;
* exactly two buttons, one clearly 钻石 and the other clearly 装饰币
  (screen.refill_buttons); one unclear picture and nothing is pressed;
* 「1次」 is chosen, the 装饰币 button's price and both balances read;
* a second picture says exactly the same.

The press is made once and never repeated.  Afterwards both balances are read
again: 钻石 lower than before stops the task with that as its reason.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.tasks import run_report
from src.tasks.glu_talk import screen
from src.utils import game_day_login

LABEL = "格鲁Talk"
REFILL_ON_KEY = "用装饰币补充次数"
REFILL_COUNT_KEY = "每天补充几次"
REFILL_OPTIONS = ("1", "2", "3")
DIALOG_SECONDS = 4.0
CONTACT_SCROLLS = 12
# The numbers count up or down for a moment after a purchase.
SETTLE_SECONDS = 1.5


@dataclass(frozen=True)
class RefillView:
    """One picture of the dialog, everything on it read."""

    used: int
    limit: int
    number: int
    price: int
    coins: int
    diamonds: int
    button: tuple[int, int]

    def same_as(self, other: RefillView | None) -> bool:
        return (
            other is not None
            and (self.used, self.limit, self.number, self.price, self.coins, self.diamonds)
            == (other.used, other.limit, other.number, other.price, other.coins, other.diamonds)
            and max(abs(a - b) for a, b in zip(self.button, other.button)) <= 4
        )


class RefillMixin:
    def _start_refills(self) -> None:
        self._refilled = 0
        self._refill_over = False  # nothing more to buy in this run
        self._no_times: list[str] = []  # left out only because 0 相遇 were left

    def _refill_wanted(self) -> int:
        """相遇 a day the player wants to buy, 0: switched off."""
        if self.config.get(REFILL_ON_KEY) is not True:
            return 0
        value = str(self.config.get(REFILL_COUNT_KEY, REFILL_OPTIONS[-1]))
        return int(value) if value in REFILL_OPTIONS else 0

    # -- flow -----------------------------------------------------------------------

    def _refill(self) -> bool | None:
        """Buy one 相遇 with 装饰币.  True: bought; None: none bought, a
        normal end; False: 钻石 went down."""
        wanted = self._refill_wanted()
        if not wanted or self._refill_over:
            return None
        self._refill_over = True  # until this one is bought
        if game_day_login.on_old_day():
            return None  # the game still shows yesterday's count
        self.info_set("当前阶段", f"{LABEL}：看要不要用装饰币补充次数")
        names = self._half_way_names()
        names += [name for name in self._no_times if not screen.name_in(name, names)]
        if not names:
            return self._no_refill("认识的角色都聊完了，补充了也用不到")
        if self._open_refill():
            result = self._buy_one(wanted, names)
        else:
            self._save_flow_diagnostic("glu_talk_refill_open_failed")
            result = self._no_refill("点了「＋」没看到补充次数的窗口")
        if not self._close_refill():
            self._note_why("补充次数的窗口关不掉")
            self._save_flow_diagnostic("glu_talk_refill_close_failed")
            return False
        return result

    def _no_refill(self, why: str) -> None:
        self.log_info(f"{LABEL}：没有用装饰币补充次数，{why}。")
        self.info_set("装饰币补充次数", f"{self._refilled} 次，{why}")
        run_report.add_skip_note(f"没有用装饰币补充次数：{why}")

    def _buy_one(self, wanted: int, names: list[str]) -> bool | None:
        used = screen.refill_used(self._refill_head())
        if used is None:
            return self._no_refill("没读到今天补充了几次")
        if used[0] >= min(wanted, used[1]):
            self.log_info(f"{LABEL}：今天已经补充 {used[0]} 次（设置 {wanted} 次），不再补充。")
            self.info_set("装饰币补充次数", f"今天已经补充 {used[0]} 次")
            return None
        note = screen.joined(self._reference_boxes(self.capture_frame(), screen.REFILL_NOTE_ROI, "补充次数说明"))
        useful = [name for name in names if not screen.named_in(name, note)]
        if not useful:
            return self._no_refill(f"只剩「{names[0]}」能聊，游戏规定补充的次数不能用在这套服装")
        before = self._chosen_one()
        if before is None:
            self._save_flow_diagnostic("glu_talk_refill_unclear")
            return self._no_refill("补充窗口的数量、价格或按钮上的图示认不清楚，怕按到钻石")
        if before.coins < before.price:
            return self._no_refill(f"装饰币不够（有 {before.coins}，要 {before.price}）")
        self.log_info(
            f"{LABEL}：用 {before.price} 装饰币补充 1 次（今天第 {before.used + 1} 次，"
            f"装饰币 {before.coins}，钻石 {before.diamonds}）。"
        )
        # Spends 装饰币: pressed once, never again.
        self._click_reference(*before.button, after_sleep=SETTLE_SECONDS)  # 不用确认：下面重读次数和两种余额
        return self._check_bought(before)

    def _chosen_one(self) -> RefillView | None:
        """「1次」 chosen and two pictures that say the same."""
        for _attempt in range(2):
            self._click_reference(*screen.REFILL_MIN_POINT, after_sleep=0.5)  # 不用确认：下面读「1次」
            first = self._wait(self._refill_view, 2.0)
            if first is None or first.number != 1:
                continue
            self.sleep(0.4)
            if first.same_as(self._refill_view()):
                return first
        return None

    def _check_bought(self, before: RefillView) -> bool | None:
        """What the press did, from the dialog itself (opened again when the
        purchase closed it)."""
        if not self._refill_shown():
            if not self._window_open():
                # Something unknown came up: never answered, only closed.
                text = self._boxes_text(self._dialog_boxes())
                self.log_info(f"{LABEL}：按了补充后出现没见过的画面（{text[:80] or '没读到字'}），只关掉。")
                self._save_flow_diagnostic("glu_talk_refill_unknown_page")
                self.tap_escape(after_sleep=1.0)
            if not self._refill_shown() and not self._open_refill():
                return self._no_refill("按了补充后看不到补充窗口，不确定有没有补到，不再补充")
        money = self._wait(self._money, 3.0)
        used = screen.refill_used(self._refill_head())
        if money is not None and money[1] < before.diamonds:
            self._note_why(f"用装饰币补充次数后，钻石从 {before.diamonds} 变成 {money[1]}，已经停止")
            self._save_flow_diagnostic("glu_talk_refill_diamonds_fell")
            return False
        if used is None or used[0] <= before.used:
            self._save_flow_diagnostic("glu_talk_refill_not_bought")
            return self._no_refill("按了补充，次数没有增加，不再补充")
        self._refilled += 1
        self.info_set("装饰币补充次数", f"{self._refilled} 次")
        # Balances unread: this one counts, but no further one is bought.
        self._refill_over = money is None
        self.log_info(
            f"{LABEL}：补充好了（今天 {used[0]}/{used[1]}），"
            + ("没读到余额，之后不再补充。" if money is None else f"装饰币剩 {money[0]}，钻石 {money[1]} 没变少。")
        )
        return True

    # -- the dialog -----------------------------------------------------------------

    def _refill_head(self) -> list:
        return self._reference_boxes(self.capture_frame(), screen.REFILL_HEAD_ROI, "今日相遇次数补充")

    def _refill_shown(self) -> bool:
        return not self._window_open() and screen.refill_used(self._refill_head()) is not None

    def _open_refill(self) -> bool:
        return self._refill_shown() or bool(
            self.press_and_confirm(
                "补充次数「＋」",
                lambda: self._click_reference(*screen.REFILL_POINT, after_sleep=0.8),
                self._refill_shown,
                still_before=self._window_open,
                timeout=DIALOG_SECONDS,
            )
        )

    def _close_refill(self) -> bool:
        if self._window_open():
            return True
        if self._refill_shown():
            self.press_and_confirm(
                "关闭补充次数",
                lambda: self._click_reference(*screen.REFILL_CLOSE_POINT, after_sleep=0.6),
                self._window_open,
                patient=False,
                second_at=0.0,
                still_before=self._refill_shown,
            )
        if not self._window_open():
            self.tap_escape(after_sleep=1.0)
        return self._window_open()

    def _refill_view(self) -> RefillView | None:
        """Everything the dialog says, None when any part is not clear."""
        frame = self.capture_frame()
        if screen.window_lit(frame):
            return None
        buttons = screen.refill_buttons(frame)
        if set(buttons) != {screen.COIN, screen.DIAMOND}:
            return None
        used = screen.refill_used(self._reference_boxes(frame, screen.REFILL_HEAD_ROI, "今日相遇次数补充"))
        number = screen.refill_number(self._reference_boxes(frame, screen.REFILL_NUMBER_ROI, "补充数量"))
        where = screen.price_box(frame, buttons[screen.COIN])
        price = None if where is None else screen.whole_number(self._reference_boxes(frame, where, "装饰币价格"))
        money = self._money(frame)
        if used is None or number is None or not price or money is None:
            return None
        x, y, w, h = buttons[screen.COIN]
        return RefillView(*used, number, price, *money, (x + w // 2, y + h // 2))

    def _money(self, frame=None) -> tuple[int, int] | None:
        """(装饰币, 钻石) at the top right, each told by its own picture."""
        frame = self.capture_frame() if frame is None else frame
        places = screen.money_places(frame)
        if set(places) != {screen.COIN, screen.DIAMOND}:
            return None
        values = [
            screen.whole_number(self._reference_boxes(frame, places[kind], f"{kind}余额"))
            for kind in (screen.COIN, screen.DIAMOND)
        ]
        return None if None in values else (values[0], values[1])

    # -- who can still talk -------------------------------------------------------------

    def _half_way_names(self) -> list[str]:
        """Contacts met and not yet MAX, the whole list from its top."""
        if not self._show_tab("联络人", screen.CONTACTS_TAB_POINT, self._contacts_shown):
            self.log_info(f"{LABEL}：没切到联络人分页，看不到谁还没聊完。")
            return []
        self.scroll_client(screen.LIST_SCROLL_POINT, 1, count=30, interval=0.05, after_sleep=0.8)
        names: list[str] = []
        for _step in range(CONTACT_SCROLLS):
            frame = self.capture_frame()
            for row in screen.half_way_rows(frame):
                name = self._row_name(frame, row)
                if not screen.name_in(name, names):
                    names.append(name)
            before = self._region_thumbs(frame, (screen.CONTACTS_ROI,))
            self.scroll_client(screen.LIST_SCROLL_POINT, -1, count=2, interval=0.05, after_sleep=0.8)
            if not self._thumbs_changed(before, self._region_thumbs(self.capture_frame(), (screen.CONTACTS_ROI,))):
                break
        self.info_set("还没聊完的角色", "、".join(names) or "没有")
        return names
