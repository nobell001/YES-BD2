from __future__ import annotations

import os
import re
from dataclasses import replace
from difflib import SequenceMatcher
from types import SimpleNamespace

import cv2
import numpy as np

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.utils import click_jitter, game_language
from src.tasks import run_report
from src.tasks.map_trade import trade_detail
from src.tasks.map_trade.asset_keep import (
    CONTRACT_ALIASES,
    CONTRACT_SHOP,
    CONTRACT_TIERS,
    SLIME_ALIASES,
    SLIME_SHOP,
    contract_plan,
    contract_recruits,
    slime_keep_range,
    slime_sale_plan,
)
from src.tasks.map_trade.calendar import (
    SALE_PRICE_REFRESH_HOUR,
    sale_price_calendar_date,
)
from src.tasks.map_trade.data import (
    ITEM_ALIASES,
    SHOP_CARTRIDGE_ORDER,
    SHOP_CARTRIDGE_ROW_INDEX,
    shop_purchase_reference,
)
from src.tasks.map_trade.models import (
    KNOWN_SHOPS,
    CalendarEntry,
    ScreenState,
)
from src.tasks.map_trade.phase_ledger import PhaseDeferred
from src.tasks.map_trade.sale_days import (
    apply_sale_checklist,
    bundled_sale_days,
    carry_checklists_over,
    describe_entry,
    every_bundled_entry,
    price_list_items,
)
from src.tasks.map_trade.sold_today import SoldToday
from src.tasks.map_trade.trader_constants import (
    OWNED_NAME_FUZZY_MIN_CHARS,
    OWNED_NAME_FUZZY_RATIO,
    SALE_120_PERCENT_MARKER_MAX_RESULTS,
    SALE_120_PERCENT_MARKER_PEAK_RADIUS,
    SALE_120_PERCENT_MARKER_TEMPLATE,
    SALE_AVAILABLE_PATTERN,
    SALE_CANDIDATE_SETTLE_RETRIES,
    SALE_CANDIDATE_STILL_MIN,
    SALE_CARD_STOCK_BOTTOM_LINES,
    SALE_CARD_STOCK_LEFT_LINES,
    SALE_CARD_STOCK_RIGHT_SLACK_LINES,
    SALE_CARD_STOCK_TOP_LINES,
    SALE_CLOSE_POINT,
    SALE_COMPLETION_INTERVAL,
    SALE_COMPLETION_STABLE_HITS,
    SALE_COMPLETION_TIMEOUT,
    SALE_COIN_HSV_HIGH,
    SALE_COIN_HSV_LOW,
    SALE_COIN_MIN_SIZE,
    SALE_CONFIRM_POINT,
    SALE_COUNT_LINE_REGION,
    SALE_DIALOG_OPEN_MAX_CLICKS,
    SALE_DIALOG_REGION,
    SALE_DIALOG_TIMEOUT,
    SALE_DIALOG_TITLE_REGION,
    SALE_DIALOG_TITLE_STABLE_HITS,
    SALE_EMPTY_NAME_STABLE_HITS,
    SALE_FULL_PAGE_OCR_LOOKS,
    SALE_GOLD_PATTERN,
    SALE_GOLD_REGION,
    SALE_ITEM_LIST_REGION,
    SALE_LIST_DRAG_BOTTOM,
    SALE_LIST_DRAG_SECONDS,
    SALE_LIST_DRAG_TOP,
    SALE_LIST_DRAG_X,
    SALE_LIST_END_DIFF,
    SALE_LIST_MAX_SCROLLS,
    SALE_LIST_PULL_FROM_Y,
    SALE_LIST_PULL_TO_Y,
    SALE_LIST_PULL_X,
    SALE_LIST_SCROLL_WAIT_TIMEOUT,
    SALE_LIST_SETTLE_SECONDS,
    SALE_LIST_TOP_ATTEMPTS,
    SALE_MARKER_CROP_OCR_SCALES,
    SALE_MARKER_MIN_MARGIN,
    SALE_MARKER_OCR_DIGITS,
    SALE_MARKER_RELAXED_PIXEL_SCORE,
    SALE_MARKER_SEARCH_WIDTH,
    SALE_MARKER_VERTICAL_PADDING,
    SALE_MAX_POINT,
    SALE_MIN_POINT,
    SALE_MINUS_ONE_POINT,
    SALE_MINUS_TEN_POINT,
    SALE_NAME_FRAGMENT_MIN_CHARS,
    SALE_OCR_INTERVAL,
    SALE_ONE_UNIT_POINT,
    SALE_OWNED_PATTERN,
    SALE_PLUS_ONE_POINT,
    SALE_PLUS_TEN_POINT,
    SALE_RESERVE_ADJUST_ATTEMPTS,
    SALE_RESERVE_MIN_SLACK,
    SALE_RESERVE_SLACK_RATIO,
    SALE_SLIDER_REGION,
    SALE_STEP_MAX_DELTA,
    SALE_STEP_ROUNDS,
    SALE_TOAST_ID_PATTERN,
    SELL_MODE_POINT,
    SHOP_MODE_INTERVAL,
    SHOP_MODE_SWITCH_MAX_CLICKS,
    SHOP_MODE_TIMEOUT,
    SHOP_MODE_TITLE_REGION,
    SHOP_MODE_TITLE_WIDER_REGION,
    SaleItemCandidate,
)
from src.tasks.map_trade.vision import normalize_text
from src.utils.calibration import FHD_1080
from src.utils.image_utils import relative_roi_frame, template_match_response, to_gray
from src.utils.press_confirm import SLOW_PC_GRACE_SECONDS, press_and_confirm, wait_for
from src.utils.wait_limits import STUCK_SECONDS

# Equal reads in a row before the running gold count is taken as final.
GOLD_STILL_READS = 3
# A gold count ending this near its area's right edge (1920 wide) is cut off.
GOLD_CUT_EDGE_PX = 5

# 等待单个日历条目全部可售卡片 OCR 确认的总时长与轮询间隔。
SALE_ITEM_CANDIDATES_WAIT_TIMEOUT = 8.0
SALE_ITEM_CANDIDATES_POLL_INTERVAL = 0.5

# The reason a planned item is left unsold because its marker went unread.
UNCONFIRMED_MARKER_REASON = "未确认↑120%标志"
SALE_LIST_BLANK_REASON = "出售清单一片空白（游戏没载入这张卡带的清单）"


def _with_one_extra_digit(longer: int, shorter: int) -> bool:
    """``longer`` reads as ``shorter`` with one digit added (40245 -> 140245)."""

    a, b = str(longer), str(shorter)
    return len(a) == len(b) + 1 and any(a[:i] + a[i + 1 :] == b for i in range(len(a)))


def owned_name_score(owned_name: str, names: tuple[str, ...]) -> float:
    """How loosely a 价目表 name read by OCR fits one good's names (0.0 is
    no fit).  It fits when it holds a name, is a fragment of at least half a
    name, or (4+ characters) is one character off; the score is similarity,
    so the closest good wins."""

    if not owned_name:
        return 0.0
    best = 0.0
    for name in names:
        if not name:
            continue
        if name == owned_name:
            return 1.0
        ratio = SequenceMatcher(None, name, owned_name).ratio()
        if (
            (len(name) >= SALE_NAME_FRAGMENT_MIN_CHARS and name in owned_name)
            or (
                len(owned_name) >= max(SALE_NAME_FRAGMENT_MIN_CHARS, (len(name) + 1) // 2)
                and owned_name in name
            )
            or (
                min(len(name), len(owned_name)) >= OWNED_NAME_FUZZY_MIN_CHARS
                and ratio >= OWNED_NAME_FUZZY_RATIO
            )
        ):
            best = max(best, ratio)
    return best


def confusable_goods(goods: dict[str, tuple[str, ...]]) -> frozenset[str]:
    """Goods whose own name loosely fits another good (铜块 and 黄铜块,
    巧克力 and 巧克力鸡尾酒, 三文鱼 and 炸三文鱼便当...): only an exact read
    may name them."""

    confusable = set()
    for good, names in goods.items():
        for other, other_names in goods.items():
            if other != good and any(owned_name_score(name, other_names) for name in names):
                confusable.update((good, other))
    return frozenset(confusable)


def owned_name_owner(
    owned_name: str,
    goods: dict[str, tuple[str, ...]],
    exact_only: frozenset[str] = frozenset(),
    others: frozenset[str] = frozenset(),
) -> str | None:
    """The one known good a 价目表 name stands for, or None.  An exact name
    always wins.  A loose read (OCR slip or cut name) counts only for its
    single closest good, and never when it also fits a confusable good:
    dropping it leaves a 120% item unsold, a wrong keep costs one shop visit
    that sells nothing (the shop still checks the name, the ↑120% mark and
    the sale dialog title).

    ``others`` are the whole names of the game's other 价目表 items: such a
    read is that item, never a cut name of a good (橄榄油 is not 橄榄油意面)."""

    if not owned_name:
        return None
    for good, names in goods.items():
        if owned_name in names:
            return good
    if owned_name in others:
        return None
    scores = sorted(
        (
            (score, good)
            for good, names in goods.items()
            if (score := owned_name_score(owned_name, names)) > 0.0
        ),
        reverse=True,
    )
    if not scores or any(good in exact_only for _score, good in scores):
        return None
    if len(scores) > 1 and scores[1][0] >= scores[0][0]:
        return None
    return scores[0][1]


def count_left_of_coin(frame: np.ndarray) -> np.ndarray | None:
    """The part of the sale dialog's count line left of its gold coin.

    The line is centred, so the coin moves with the length of the count."""
    left, top, line = relative_roi_frame(frame, SALE_COUNT_LINE_REGION)
    if line.size == 0:
        return None
    hsv = cv2.cvtColor(line, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, np.array(SALE_COIN_HSV_LOW), np.array(SALE_COIN_HSV_HIGH))
    # The coin has shading and an outline: closed into one blob.
    gold = cv2.morphologyEx(gold, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _count, _labels, stats, _centres = cv2.connectedComponentsWithStats(gold)
    size = SALE_COIN_MIN_SIZE * frame.shape[0] / FHD_1080.height
    coins = [
        int(stat[cv2.CC_STAT_LEFT])
        for stat in stats[1:]
        if stat[cv2.CC_STAT_WIDTH] >= size and stat[cv2.CC_STAT_HEIGHT] >= size
    ]
    if not coins or min(coins) < size:
        return None
    return np.ascontiguousarray(line[:, : min(coins)])


class SellFlowMixin:
    # 以下实例状态由 Trader.__init__ 初始化；类级默认值保证裸构造的 mixin（含测试）
    # 也能直接属性访问，替代原先散落的 getattr 兜底。
    _buy_completed_in_current_shop = False
    _last_sale_unavailable = False
    _last_sale_reason = ""
    _last_sale_name_seen = False
    _last_sale_ocr_output = False
    # The sell list was re-opened (another cartridge and back) on this visit.
    _sale_cartridge_reopened = False
    # That re-open could not come back to the item's cartridge.
    _sale_cartridge_lost = False
    _last_sale_page_empty = False
    _sale_entries_override: list[CalendarEntry] | None = None
    _last_sale_toast_id: int | None = None
    _sale_title_entries: tuple[CalendarEntry, ...] = ()
    _sale_dialog_rejected = False
    _sale_title_catalog_cache: dict[str, set[str]] | None = None

    def run_sell(self) -> bool | PhaseDeferred:
        entries = self._resolve_sale_entries()
        if entries is None:
            self._buy_completed_in_current_shop = False
            return False
        if not entries:
            self._buy_completed_in_current_shop = False
            self._status("未出售商品", "无（当前价表没有可出售商品）")
            self.task.log_info("卖：当前价表没有可出售商品，跳过进入出售页面。")
            return True

        if self._buy_completed_in_current_shop:
            self.task.log_info("卖：买卖同时执行，继续使用当前商店并等待购买结果。")
            if not self._switch_from_completed_buy_to_sell():
                return False
        else:
            # Selling needs no discount: no 砍价 (user, 2026-09-27).
            entered = self.navigator.enter_q_sp6_buy_flow(bargain=False)
            if not entered.success:
                self.task.log_warning(f"卖：{entered.message}")
                return False
            if entered.state != ScreenState.SHOP:
                self.task.log_warning(
                    f"卖：进入商店后状态为{entered.state.value}，未确认商店页，停止出售。"
                )
                return False
            if not self._ensure_sell_page():
                return False
        self._buy_completed_in_current_shop = False
        entries = self._keep_owned_at_max_rate(entries)
        if getattr(self, "_price_list_left_open", False):
            return False  # the 价目表 is still over the shop: from home once more
        if not entries:
            self._status("未出售商品", "无（背包里没有今天120%的清单商品）")
            self.task.log_info("卖：价目表显示背包里没有今天120%的清单商品，直接结束出售。")
            return True
        self._sale_entries_override = entries
        try:
            return self.sell_max_price_items()
        finally:
            self._sale_entries_override = None

    def _keep_owned_at_max_rate(self, entries: list[CalendarEntry]) -> list[CalendarEntry]:
        """Drop planned items the 价目表 does not show at ↑120% in the bag."""

        # 史莱姆 / 招募契约书 are decided in their shop, from the sale dialog:
        # the 价目表 misread their rows (frames 2026-11-10: 一般契約書 read as
        # 「一」), and a misread there must not keep them from being sold.
        all_assets = [entry for entry in entries if entry.asset]
        assets = self._drop_sold_today(all_assets)
        entries = [entry for entry in entries if not entry.asset]
        if not entries:
            return assets
        owned = self.owned_items_at_max_rate()
        if owned is None:
            # Unreadable list: search the shops as before, minus what this
            # price day already sold (YES-BD2 #60).
            return [*self._drop_sold_today(entries), *assets]
        owned_names = {self._normal(name) for name in owned}
        goods = self._known_goods(entries)
        exact_only = confusable_goods(goods)
        others = self._other_price_list_names(goods)
        owners = {
            name: owned_name_owner(name, goods, exact_only, others) for name in owned_names
        }
        planned = {self._normal(entry.item) for entry in entries}
        keep, missing = [], []
        for entry in entries:
            if self._normal(entry.item) in owners.values():
                keep.append(entry)
            else:
                missing.append(entry.item)
        if missing:
            self._status("价目表未见", "、".join(missing))
            self.task.log_info(f"卖：背包里没有今天120%的{'、'.join(missing)}，不去它们的商店。")
            self._say_why_price_list_dropped(missing, goods, exact_only, others)
        # The assets are on today's list too (live 4K 2026-11-10: the three
        # slimes were logged as 「不卖」 and then sold).
        listed = planned | {self._normal(entry.item) for entry in all_assets}
        extra = sorted(
            name for name, owner in owners.items() if owner not in listed and name not in listed
        )
        if extra:
            self.task.log_info(f"卖：价目表另有120%但不在今日清单的：{'、'.join(extra)}（不卖）。")
        self._say_calendar_day_mismatch(goods)
        return [*keep, *assets]

    def _other_price_list_names(self, goods: dict[str, tuple[str, ...]]) -> frozenset[str]:
        """Whole names of the game's 价目表 items that are none of ``goods``."""

        known = {name for names in goods.values() for name in names}
        others = set()
        for entry in price_list_items():
            names = {self._normal(name) for name in (entry.item, *entry.aliases)} - {""}
            if names & known:
                continue  # one of our goods under its own name
            others.update(names)
        return frozenset(others)

    def _say_calendar_day_mismatch(self, goods: dict[str, tuple[str, ...]]) -> None:
        """Report a good whose 每月N日 in the game's 价目表 is not its date in
        the bundled sale calendar.

        The sheet the calendar was copied from had 土豆汤 under 8号 while the
        game pays ↑120% on the 11th (Leo 2026-12-08 「为啥8号买土豆汤 不应该是11号吗」
        「不要再犯這種錯誤」): the game's own date shows such a slip on the
        first run that reads the row.  Only said, never used to sell.

        Only a row whose name reads as a good's whole name is compared: a
        player's 橄榄油 row (每月9日) was taken for 橄榄油意面 (3号) and the
        report asked them to tell the author of a slip that was not there
        (2026-12-09).  A name read loosely is a guess, too weak for that line.
        """

        peaks = getattr(self, "_price_list_peak_days", None) or {}
        if not peaks or not bool(self.task.config.get("使用程序默认价表", True)):
            return
        day = getattr(self, "_sale_calendar_date", None)
        try:
            table = bundled_sale_days(day)
        except Exception:  # never let a report line stop the sale
            return
        calendar_days: dict[str, set[int]] = {}
        shown: dict[str, str] = {}
        for date_of_month, entries in table.items():
            for entry in entries:
                good = self._normal(entry.item)
                calendar_days.setdefault(good, set()).add(int(date_of_month))
                shown.setdefault(good, entry.item)
        said = set()
        for name, game_day in peaks.items():
            normal = self._normal(name)
            owner = next((good for good, names in goods.items() if normal in names), None)
            if owner is None or owner in said or owner not in calendar_days:
                continue
            if game_day in calendar_days[owner]:
                continue
            said.add(owner)
            ours = "、".join(f"{d}号" for d in sorted(calendar_days[owner]))
            text = (
                f"出售日历和游戏不一致：游戏价目表写{shown[owner]}每月{game_day}日↑120%，"
                f"程序的出售日历写{ours}，请回报给作者"
            )
            self.task.log_warning(f"卖：{text}。")
            run_report.add_current_note(f"卖：{text}")

    def _say_why_price_list_dropped(
        self,
        missing: list[str],
        goods: dict[str, tuple[str, ...]],
        exact_only: frozenset[str],
        others: frozenset[str] = frozenset(),
    ) -> None:
        """Put on the report why a planned item was not sold.

        A player's run ended 「完成」 for half a month with nothing sold
        (B站 2026-12-04: 「进商店看一眼已拥有的可售物品就退出了」): the
        价目表 dropped every planned item and only the log said so.
        """

        rates = getattr(self, "_price_list_rates", None) or {}
        shown: dict[str, str] = {}
        for name, at_max in rates.items():
            owner = owned_name_owner(self._normal(name), goods, exact_only, others)
            if owner is not None:
                shown.setdefault(owner, str(name))
        day = getattr(self, "_sale_calendar_date", None)
        table = f"{day.month}月{day.day}号出售日历" if day is not None else "今天的出售日历"
        lower = [item for item in missing if self._normal(item) in shown]
        absent = [item for item in missing if self._normal(item) not in shown]
        if lower:
            run_report.add_current_note(
                f"卖：{table}上的{'、'.join(lower)}，价目表显示今天不是↑120%，所以没卖"
            )
        if absent:
            run_report.add_current_note(
                f"卖：{table}上的{'、'.join(absent)}，价目表（仅显示已拥有）里没看到，所以没卖"
            )
        if rates:
            listed = "、".join(
                f"{name}{'↑120' if at_max else ('↑?' if at_max is None else '')}"
                for name, at_max in rates.items()
            )
            self.task.log_info(f"卖：价目表读到的已拥有道具：{listed}。")

    def _sale_day_key(self) -> str:
        day = getattr(self, "_sale_calendar_date", None)
        return day.isoformat() if day is not None else ""

    def _sold_record(self) -> SoldToday:
        record = getattr(self, "_sold_today", None)
        if record is None:
            record = self._sold_today = SoldToday()
        return record

    def _drop_sold_today(self, entries: list[CalendarEntry]) -> list[CalendarEntry]:
        day = self._sale_day_key()
        sold = self._sold_record().items(day) if day else set()
        done = [entry.item for entry in entries if entry.item in sold]
        if not done:
            return entries
        self._status("今天已卖过", "、".join(done))
        self.task.log_info(
            f"卖：价目表没读到，{'、'.join(done)}今天已经卖过，不再去它们的商店。"
        )
        return [entry for entry in entries if entry.item not in sold]

    def _known_goods(self, entries: list[CalendarEntry]) -> dict[str, tuple[str, ...]]:
        """Every good's names (bundled 价表, aliases, today's plan), so a
        价目表 name is matched against all goods, not only the planned ones."""

        sources = every_bundled_entry()
        sources.extend(CalendarEntry(item, "") for item in ITEM_ALIASES)
        sources.extend(self._sale_title_entries)
        sources.extend(entries)
        goods: dict[str, set[str]] = {}
        for item in sources:
            names = goods.setdefault(self._normal(item.item), set())
            for name in (item.item, *item.aliases, *ITEM_ALIASES.get(item.item, ())):
                normalized = self._normal(name)
                if normalized:
                    names.add(normalized)
        return {good: tuple(sorted(names)) for good, names in goods.items() if good}

    def _shop_mode_title(self, frame) -> str:
        """The shop's 购买 / 出售 title, read again with more room when unread."""
        text = self.vision.ocr_text(
            frame,
            "商店买卖页标题",
            relative_roi=SHOP_MODE_TITLE_REGION,
        )
        normalized = normalize_text(self.vision.simplify(text))
        if "出售" in normalized or "购买" in normalized:
            return text
        wider = self.vision.ocr_text(
            frame,
            "商店买卖页标题（放宽范围）",
            relative_roi=SHOP_MODE_TITLE_WIDER_REGION,
        )
        return wider or text

    def _ensure_sell_page(
        self,
        timeout: float = SHOP_MODE_TIMEOUT,
    ) -> bool:
        end_at = monotonic() + max(0.0, timeout)
        switch_clicks = 0
        last_text = ""
        while True:
            frame = self.vision.capture()
            text = self._shop_mode_title(frame)
            last_text = text or last_text
            normalized = normalize_text(self.vision.simplify(text))
            if "出售" in normalized:
                self._status("商店页面", "出售")
                return True
            if (
                "购买" in normalized
                and switch_clicks < SHOP_MODE_SWITCH_MAX_CLICKS
            ):
                switch_clicks += 1
                self._status(
                    "商店页面",
                    f"购买→出售 {switch_clicks}/{SHOP_MODE_SWITCH_MAX_CLICKS}",
                )
                self.task.operate_click(*SELL_MODE_POINT, after_sleep=0.5)
                continue
            if monotonic() >= end_at:
                break
            self.task.sleep(SHOP_MODE_INTERVAL)
        self.task.log_warning(
            f"卖：未能通过标题区域确认已切换到出售页面，OCR={last_text or '-'}。"
        )
        return False

    def sell_max_price_items(self) -> bool | PhaseDeferred:
        entries = self._sale_entries_override
        if entries is None:
            entries = self._resolve_sale_entries()
        if entries is None:
            return False
        if not entries:
            self._status("未出售商品", "无（当前价表没有可出售商品）")
            self.task.log_info("卖：当前价表没有可出售商品，跳过出售。")
            return True
        result = self._sell_resolved_entries(entries)
        self._read_gold_after_selling()
        return result

    def _resolve_sale_entries(self) -> list[CalendarEntry] | None:
        try:
            market_now = self._current_market_time()
            calendar_date = sale_price_calendar_date(market_now)
            # The game's 2026-11-19 update has its own bundled table.
            pick_table = getattr(self.calendar_client, "use_table_for", None)
            if callable(pick_table):
                pick_table(calendar_date)
            calendar = self.calendar_client.load(
                use_bundled=bool(
                    self.task.config.get("使用程序默认价表", True)
                ),
                use_online=bool(self.task.config.get("使用在线价表", True)),
                manual_text=str(self.task.config.get("自定义最高价表", "")),
            )
            self._status("价表来源", calendar.source)
            self._status("出售价表日期", calendar_date.isoformat())
            self.task.log_info(
                f"卖：当前北京时间{market_now.strftime('%Y-%m-%d %H:%M:%S')}，"
                f"按{calendar_date.isoformat()}最高价表执行（每日"
                f"{SALE_PRICE_REFRESH_HOUR:02d}:00刷新）。"
            )
            entries = list(calendar.entries_for(calendar_date.day))
            self._sale_calendar_date = calendar_date
            self._sale_title_entries = tuple(entries)
            self._sale_title_catalog_cache = None
        except Exception as exc:
            self.task.log_warning(f"价表加载失败，为避免误卖已停止出售：{exc}")
            return None

        sellable = []
        for entry in entries:
            if not entry.sell:
                self.task.log_info(f"卖：{entry.item}标记为不出售，跳过。")
                continue
            sellable.append(entry)

        use_whitelist = bool(self.task.config.get("使用出售白名单", False))
        self._status("出售白名单", "开启" if use_whitelist else "关闭")
        if use_whitelist:
            whitelist = self._sale_whitelist()
            entries = [entry for entry in sellable if self._entry_allowed(entry, whitelist)]
        else:
            entries = sellable
            self.task.log_info("卖：出售白名单已关闭，执行价表中全部允许出售的商品。")

        use_blacklist = bool(self.task.config.get("使用出售黑名单", False))
        self._status("出售黑名单", "开启" if use_blacklist else "关闭")
        if use_blacklist:
            blacklist = self._sale_blacklist()
            allowed_entries = []
            for entry in entries:
                if self._entry_allowed(entry, blacklist):
                    self.task.log_info(f"卖：{entry.item}命中出售黑名单，跳过。")
                    continue
                allowed_entries.append(entry)
            entries = allowed_entries
        entries = self._apply_day_checklist(calendar_date.day, entries)
        assets = self._asset_sale_entries(calendar_date.day)
        if assets:
            # Not on the price table: their own switch and keep amounts decide.
            self._sale_title_entries = (*self._sale_title_entries, *assets)
            self._sale_title_catalog_cache = None
            return [*entries, *assets]
        if not entries:
            # Said on the report, so a run that sold nothing says why
            # (Leo 2026-10-28 「29 30 31 沒有東西賣 報表要寫清楚 例如 29號不販售」).
            if sellable:
                run_report.add_current_note(
                    f"卖：{calendar_date.day}号价表上的商品都被出售设置（白名单、黑名单或出售清单）排除了，所以没卖"
                )
            else:
                run_report.add_current_note(f"卖：{calendar_date.day}号不贩售")
            if use_blacklist:
                self.task.log_info("跑商：筛选后没有可出售的最高价物品。")
            elif use_whitelist:
                self.task.log_info("跑商：今天没有白名单内的最高价物品。")
            else:
                self.task.log_info("跑商：今天没有允许出售的最高价物品。")
            return []

        return entries

    def _asset_sale_entries(self, day: int) -> list[CalendarEntry]:
        """史莱姆 the player switched on, each with what must be left of it.

        Leo 2026-11-10: an account asset, so nothing is sold unless the
        player turned the switch on AND typed how many to keep; what is left
        after the slider may be 5% under to 10% over that amount.
        """

        plan, skipped = slime_sale_plan(self.task.config, day)
        for detail in skipped:
            self.task.log_info(f"卖：{detail}，不卖。")
            run_report.add_current_note(f"卖：{detail}，所以没卖")
        entries = []
        for item, keep in plan:
            low, high = slime_keep_range(keep)
            entries.append(
                CalendarEntry(
                    item=item,
                    shop=KNOWN_SHOPS[SLIME_SHOP],
                    aliases=SLIME_ALIASES.get(item, ()),
                    reserve=keep,
                    keep_low=low,
                    keep_high=high,
                    asset=True,
                )
            )
            if keep == 0:
                # The page warns 「填 0 代表全賣，請謹慎設置」 when 0 is typed.
                self.task.log_info(f"卖：{item}保留数量填了0，全部卖出。")
            else:
                self.task.log_info(
                    f"卖：{item}要留{keep}个（剩{low}～{high}个都算对），多的才卖。"
                )
        self._contract_recruits, why = contract_recruits(self.task.config, day)
        self._contract_plan = None
        if why:
            self.task.log_info(f"卖：{why}，不卖。")
            run_report.add_current_note(f"卖：{why}，所以没卖")
        if self._contract_recruits is not None:
            # How many of each tier is decided in the shop, after all three
            # were counted (_planned_contract).
            entries.extend(self._contract_entry(item) for item in CONTRACT_TIERS)
            self.task.log_info(
                f"卖：招募契约书要留到至少能招募{self._contract_recruits}个5星，"
                "先数三种各有几本再决定卖哪些。"
            )
        return entries

    @staticmethod
    def _contract_entry(item: str) -> CalendarEntry:
        return CalendarEntry(
            item=item,
            shop=KNOWN_SHOPS[CONTRACT_SHOP],
            aliases=CONTRACT_ALIASES.get(item, ()),
            asset=True,
        )

    def _planned_contract(self, entry: CalendarEntry) -> CalendarEntry | None:
        """The tier with its exact keep amount; None when none of it is sold.

        Leo 2026-11-10: keep enough to recruit N 5-star characters, the top
        tier first, then the middle, then the lowest; when everything together
        is worth fewer than N, not one book is sold.  All three tiers are
        counted (and each count checked against MAX) before anything is sold.
        """

        if getattr(self, "_contract_plan", None) is None:
            self._contract_plan = self._count_contracts_and_plan()
        planned = self._contract_plan.get(entry.item)
        if planned is None:
            return None
        owned, keep = planned
        return replace(
            entry, reserve=keep, keep_low=keep, keep_high=keep, expect_owned=owned
        )

    def _count_contracts_and_plan(self) -> dict[str, tuple[int, int]]:
        recruits = int(getattr(self, "_contract_recruits", 0) or 0)
        counted: dict[str, int] = {}
        self._contract_counting = counted
        try:
            for item in CONTRACT_TIERS:
                self._sell_entry_with_retry(self._contract_entry(item))
                if getattr(self, "_sale_drag_refused", False) or self._sale_dialog_shown():
                    # The list cannot be moved, or a dialog is still up: the
                    # counts cannot be trusted, so no book is sold.
                    self.task.log_warning("卖：招募契约书没能数完三种的数量，这次一本都不卖。")
                    run_report.add_current_note("卖：招募契约书没能数完数量，所以没卖")
                    return {}
        finally:
            self._contract_counting = None
            self._last_sale_unavailable = False
            self._last_sale_reason = ""
        plan, owned, keep = contract_plan(counted, recruits)
        unread = [item for item in CONTRACT_TIERS if item not in counted]
        names = ("顶级", "高级", "普通")
        counts = (owned.top, owned.middle, owned.low)
        have = "、".join(
            f"{name}{'没读到' if item in unread else f'{count}本'}"
            for name, item, count in zip(names, CONTRACT_TIERS, counts)
        )
        if unread:
            self.task.log_info(
                f"卖：{'、'.join(unread)}没在出售列表里读到，当作0本，也不会卖它。"
            )
        if not plan:
            short = owned.worth < recruits * 100
            why = (
                f"加起来不够招募{recruits}个5星，一本都不卖"
                if short
                else f"刚好够招募{recruits}个5星，没有多的可卖"
            )
            self.task.log_info(f"卖：招募契约书 {have}，{why}。")
            run_report.add_current_note(f"卖：招募契约书（{have}）{why}")
            return {}
        stay = "、".join(
            f"{name}{count}本"
            for name, count in zip(names, (keep.top, keep.middle, keep.low))
            if count
        ) or "0本"
        sell = "、".join(
            f"{name}{plan[item][0] - plan[item][1]}本"
            for name, item in zip(names, CONTRACT_TIERS)
            if item in plan
        )
        self.task.log_info(
            f"卖：招募契约书 {have}；要留到能招募{recruits}个5星：留{stay}，卖{sell}。"
        )
        return plan

    def _kept_range(self, entry: CalendarEntry) -> tuple[int, int]:
        """What may be left of an entry with a reserve: (fewest, most)."""

        low = entry.reserve if entry.keep_low is None else entry.keep_low
        high = (
            entry.reserve + self._reserve_slack(entry.reserve)
            if entry.keep_high is None
            else entry.keep_high
        )
        return low, max(low, high)

    def _apply_day_checklist(
        self, day: int, entries: list[CalendarEntry]
    ) -> list[CalendarEntry]:
        """Drop what the user unticked for this date and say what will be sold."""

        sale_date = getattr(self, "_sale_calendar_date", None)
        # The app may have been open since before the table changed.
        for key in carry_checklists_over(self.task.config, sale_date):
            self.task.log_info(f"卖：出售日历换成新的了，{key}的勾选已经跟着更新。")
        bundled = bundled_sale_days(sale_date).get(day, ())
        keep, dropped = apply_sale_checklist(self.task.config, day, entries, bundled)
        for entry in dropped:
            self.task.log_info(f"卖：{entry.item}在{day}号出售清单中未勾选，不卖。")
        planned = "、".join(describe_entry(entry) for entry in keep) or "无"
        self._status("今日出售", planned)
        self.task.log_info(f"卖：{day}号要卖：{planned}。")
        return keep

    @staticmethod
    def _sell_entry_cartridge_order(entry: CalendarEntry) -> int:
        try:
            return SHOP_CARTRIDGE_ROW_INDEX[
                shop_purchase_reference(entry.shop).shop_id
            ]
        except KeyError:
            return len(SHOP_CARTRIDGE_ROW_INDEX)

    def _sell_resolved_entries(self, entries: list[CalendarEntry]) -> bool | PhaseDeferred:

        failed = []
        unavailable: list[str] = []
        not_sold_details: list[str] = []
        selected_shop = ""
        # 出售会话内卡带列表只向下滚：按卡带全局顺序排序，不依赖价表书写顺序。
        entries = sorted(entries, key=self._sell_entry_cartridge_order)
        self._sell_cartridge_page = None
        for index, entry in enumerate(entries):
            if self._sale_date_changed():
                # Prices refresh daily: later items would use the wrong day's
                # reserve, so they are left for the new day's run.
                rest = "、".join(later.item for later in entries[index:])
                not_sold_details.append(f"{rest}（价表日期已变更）")
                self._status("未出售商品", "、".join(not_sold_details))
                self.task.log_warning(f"卖：出售途中价表已刷新，剩余商品不再出售：{rest}。")
                break
            if entry.shop != selected_shop:
                if not self._select_sale_cartridge(entry):
                    # A cartridge the player has not unlocked is never in the
                    # shop (player v0.3.16 2026-11-14: 芥末 in 剧情游戏卡16).
                    # Counted as a failure it sent the whole 卖 home and back
                    # to search every item again, the same way, so the
                    # player watched the shop open, think and close over and
                    # over.  It is skipped with the reason instead, the rest
                    # are still sold.
                    detail = f"{entry.item}（{self._cartridge_missing_reason(entry)}）"
                    unavailable.append(detail)
                    not_sold_details.append(detail)
                    self._status("未出售商品", "、".join(not_sold_details))
                    selected_shop = ""
                    continue
                selected_shop = entry.shop
                # A new cartridge visit: its list may be re-opened once
                # (twice while the game shows it blank).
                self._sale_cartridge_reopened = False
                self._sale_cartridge_blank_retried = False
            if entry.asset and entry.item in CONTRACT_TIERS:
                entry = self._planned_contract(entry)
                if entry is None:
                    continue  # nothing of this tier to sell (the plan said why)
            sold_ok = self._sell_entry_with_retry(entry)
            if getattr(self, "_sale_cartridge_lost", False):
                # The re-open could not come back to this cartridge: the next
                # item picks its own cartridge again instead of selling from
                # whatever is selected now.
                self._sale_cartridge_lost = False
                selected_shop = ""
                self._sell_cartridge_page = None
            if sold_ok:
                if self._sale_day_key() and not self._sale_is_a_test():
                    self._sold_record().add(self._sale_day_key(), entry.item)
            else:
                if self._last_sale_unavailable:
                    detail = f"{entry.item}（{self._last_sale_reason}）"
                    unavailable.append(detail)
                    not_sold_details.append(detail)
                    self._status("未出售商品", "、".join(not_sold_details))
                    continue
                failed.append(entry)
                not_sold_details.append(f"{entry.item}（出售执行失败）")
                self._status("未出售商品", "、".join(not_sold_details))
                self.task.log_warning(
                    f"卖：{entry.item}执行过程中断，停止继续处理后续价表商品。"
                )
                break
        if unavailable:
            message = "未出售商品：" + "、".join(unavailable)
            if not failed and len(unavailable) == len(entries):
                # Nothing sold at all is worth a notification: the list, the
                # marker check or the calendar may need attention.
                self.task.log_warning(message, notify=True)
            else:
                self.task.log_warning(message)
        if not not_sold_details:
            self._status("未出售商品", "无")
        if failed:
            self.task.log_warning("最高价出售失败：" + "、".join(entry.item for entry in failed))
            return False
        if self._sale_is_a_test():
            return PhaseDeferred("只看不卖的测试，不记为今日已卖")
        unconfirmed = [
            detail for detail in unavailable if UNCONFIRMED_MARKER_REASON in detail
        ]
        if unconfirmed:
            # Audit #18: an unread ↑120% marker sold nothing for that item;
            # recorded as sold, it waited for the next day.  Not recorded, the
            # next run tries again (the 价目表 drops what was sold meanwhile).
            return PhaseDeferred(
                "未确认↑120%标志，不记为今日已卖，下次再试：" + "、".join(unconfirmed)
            )
        blank = [detail for detail in unavailable if SALE_LIST_BLANK_REASON in detail]
        if blank:
            # The game never showed the list: the item is still owned at
            # ↑120% (价目表), so the next run of the day tries again.
            return PhaseDeferred(
                "出售清单没载入，不记为今日已卖，下次再试：" + "、".join(blank)
            )
        return True

    def _select_sale_cartridge(self, entry: CalendarEntry) -> bool:
        """Pick the item's cartridge; once more from the top of the list.

        The step's own start is the top of the cartridge list: a scroll that
        landed wrong is fixed there, in the shop, instead of from home.
        """

        if self.select_shop_tab(entry.shop):
            return True
        self.task.log_info(f"卖：{entry.item}的商店卡带没选到，回卡带清单最上面再找一次。")
        # Where the list stands is not known after a miss.
        self._sell_cartridge_page = None
        if self.select_shop_tab(entry.shop):
            return True
        self._sell_cartridge_page = None
        self.task.log_warning(
            f"卖：{entry.item}：{self._cartridge_missing_reason(entry)}，跳过它，继续卖下一项。"
        )
        return False

    @staticmethod
    def _cartridge_missing_reason(entry: CalendarEntry) -> str:
        try:
            label = shop_purchase_reference(entry.shop).label
        except KeyError:
            label = str(entry.shop)
        return f"商店左边的卡带清单里找不到「{label}」，可能还没解锁"

    def _sell_entry_with_retry(self, entry: CalendarEntry) -> bool:
        """Sell one entry; after a failure, retry it once on the spot.

        A hiccup (a swallowed click, a slow dialog) should cost seconds, not
        the whole day's selling.  No retry when the list cannot be dragged or
        a dialog cannot be proven closed.
        """

        self._unconfirmed_sale = None
        self._unconfirmed_clear_all = None
        if self._sell_selected_entry(entry):
            return True
        if self._last_sale_unavailable or getattr(self, "_sale_drag_refused", False):
            return False  # skipped, or the retry could not move the list either
        if self._sale_dialog_shown():
            if not self._close_sale_dialog():  # 有备案：✕按两次，再按 Esc
                return False
            self.task.log_info(f"卖：{entry.item}出错，已关闭弹窗，当场重试一次。")
        elif getattr(self, "_unconfirmed_sale", None):
            self.task.log_info(
                f"卖：{entry.item}按了出售但没确认到成交，当场再找一次，"
                "看它还在不在、还剩多少。"
            )
        else:
            self.task.log_info(f"卖：{entry.item}出错，当场重试一次。")
        return self._sell_selected_entry(entry)

    def _sell_selected_entry(self, entry: CalendarEntry) -> bool:
        return self._sell_selected_entry_here(entry)

    def _reopen_sale_cartridge(self, entry: CalendarEntry) -> bool:
        """Select a neighbouring cartridge and this one again; True when done.

        The first time a cartridge's sell list opens, the game sometimes shows
        only the 食物 section, without 料理食材 and the rest, and the pull
        down does not bring them (player via Leo 2026-11-24: the item was
        taken as not owned and skipped; clicking another cartridge and back
        showed the full list).  The tool does the same, once per cartridge
        visit, before it calls an item missing.  Harmless presses only: a
        cartridge click sells nothing.
        """

        if getattr(self, "_sale_cartridge_reopened", False):
            # A blank list is the game's own fault, never "not owned": one
            # more switch for it in this cartridge visit.
            if not getattr(self, "_last_sale_list_blank", False) or getattr(
                self, "_sale_cartridge_blank_retried", False
            ):
                return False
            self._sale_cartridge_blank_retried = True
        self._sale_cartridge_reopened = True
        try:
            target = shop_purchase_reference(entry.shop).shop_id
        except KeyError:
            return False
        frame = self.vision.capture()
        confirmed = self._confirmed_shop_cartridge_detections(frame)
        others = []
        if target in confirmed:
            target_y = confirmed[target].best.result.center[1]
            others = sorted(
                (shop_id for shop_id in confirmed if shop_id != target),
                key=lambda shop_id: abs(confirmed[shop_id].best.result.center[1] - target_y),
            )
        if not others:
            # The cartridge half out of view at the list's edge (2K 繁中
            # 2026-12-21: 角色游戏卡2 at the top, name read 0.5) or alone on
            # screen: the click-and-back above had nothing to work with and
            # 香草牛排/小麦 were skipped unsold.  Go by the list instead.
            return self._reopen_sale_cartridge_by_list(entry, target)
        other = others[0]
        self.task.log_info(
            f"卖：{entry.item}{self._sale_list_missing_words()}；"
            "先点别的卡带再点回来，重新找一遍。"
        )
        self._status("重开卡带", f"{entry.item}：切到{other}再切回{target}")
        self._recent_shop_scan = (monotonic(), frame, confirmed)
        if not self._select_purchase_cartridge(other):
            # Still on this cartridge (the click did nothing): nothing to redo.
            self._status("重开卡带", f"{entry.item}：别的卡带没点上，照旧判断")
            return False
        if self._select_purchase_cartridge(target):
            return True
        # Away from the item's cartridge: find it again from the list top.
        self._sell_cartridge_page = None
        if self.select_shop_tab(entry.shop):
            return True
        self._sale_cartridge_lost = True
        self._last_sale_unavailable = True
        self._last_sale_reason = "切换卡带重新载入清单后没切回本卡带"
        self.task.log_warning(
            f"卖：{entry.item}切到别的卡带后没切回「{self._cartridge_label(entry)}」，跳过它。"
        )
        return False

    def _reopen_sale_cartridge_by_list(self, entry: CalendarEntry, target: str) -> bool:
        """Select the neighbouring cartridge of the list, then this one, both
        found the way a sale finds its cartridge (scrolled into view)."""

        index = SHOP_CARTRIDGE_ORDER.index(target) if target in SHOP_CARTRIDGE_ORDER else -1
        neighbours = [
            SHOP_CARTRIDGE_ORDER[i]
            for i in (index + 1, index - 1)
            if index >= 0 and 0 <= i < len(SHOP_CARTRIDGE_ORDER)
        ]
        if not neighbours:
            self._status("重开卡带", f"{entry.item}：没有相邻的卡带可切换")
            return False
        self.task.log_info(
            f"卖：{entry.item}{self._sale_list_missing_words()}，本卡带在画面边上认不全；"
            "照卡带清单先选相邻的卡带再选回来，重新找一遍。"
        )
        for other in neighbours:
            self._status("重开卡带", f"{entry.item}：照卡带清单切到{other}再切回{target}")
            if self.select_shop_tab(other):
                break
        else:
            # Neither neighbour could be selected (not unlocked, or not
            # found): still on this cartridge or lost, so select it again.
            self._status("重开卡带", f"{entry.item}：相邻的卡带都没选上，照旧判断")
            self._sell_cartridge_page = None
            if self.select_shop_tab(entry.shop):
                return False
            self._sale_cartridge_lost = True
            self._last_sale_unavailable = True
            self._last_sale_reason = "切换卡带重新载入清单后没切回本卡带"
            return False
        if self.select_shop_tab(entry.shop):
            return True
        self._sell_cartridge_page = None
        if self.select_shop_tab(entry.shop):
            return True
        self._sale_cartridge_lost = True
        self._last_sale_unavailable = True
        self._last_sale_reason = "切换卡带重新载入清单后没切回本卡带"
        self.task.log_warning(
            f"卖：{entry.item}切到别的卡带后没切回「{self._cartridge_label(entry)}」，跳过它。"
        )
        return False

    def _sale_list_missing_words(self) -> str:
        if getattr(self, "_last_sale_list_blank", False):
            return "：出售清单一片空白（游戏没载入这张卡带的清单）"
        return "在出售清单里没找到，清单可能没载入完整"

    @staticmethod
    def _cartridge_label(entry: CalendarEntry) -> str:
        try:
            return shop_purchase_reference(entry.shop).label
        except KeyError:
            return str(entry.shop)

    def _start_sale_search(self, entry: CalendarEntry) -> int:
        """Put the list where this item's search starts; returns the direction.

        Normal goods: from where the list opened, dragging down (pulled to
        the top only when not found that way).  史莱姆 / 招募契约书 sit at
        the end of their shop's list (Leo 2026-11-10): from the bottom,
        dragging up.  The game puts the list back at the top after every sale
        (Leo by hand, every item), so from the top each slime cost ~30 s.
        """

        if getattr(entry, "asset", False):
            self._scroll_sale_list_to_end(-1, SALE_LIST_MAX_SCROLLS)
            self._status("出售列表", f"{entry.item}：先滑到清单最底，再往上找")
            return 1
        # No pull first.  Since the game's 2026-12-17 update a pull at the
        # top of the list often empties the whole list until another
        # cartridge is chosen (2K 繁中 clone 2026-12-21, 11 opens: the list
        # was there for 2.3 s after every click, already at the top, and
        # blank right after the pull; waiting, the wheel and more drags never
        # brought it back).  Today's ↑120% goods sort to the top of
        # 料理／食材, so the list is searched as it opened; the pull to the
        # top is owed and made only when the item was not found that way
        # (a list left part way down by the previous cartridge).
        self._sale_top_pull_owed = True
        return -1

    def _sell_selected_entry_here(self, entry: CalendarEntry) -> bool:
        self._last_sale_unavailable = False
        self._last_sale_reason = ""
        self._last_sale_page_empty = False
        sold_count = 0
        settle_retries = 0
        previous_owned: int | None = None
        # Cards whose dialog showed another item; skipped until a sale reflows the list.
        wrong_cards: list[tuple[int, int]] = []
        self._sale_drag_refused = False
        self._sale_cartridge_lost = False
        reopened_here = False
        self._sale_top_pull_owed = False
        from_bottom = self._start_sale_search(entry) > 0
        while True:
            if self._sale_drag_refused:
                located = None
            elif from_bottom:
                located = self._find_sale_item_candidates(entry, direction=1, settled=True)
            else:
                located = self._find_sale_item_candidates(entry)
            if (
                located is None
                and from_bottom
                and not sold_count
                and not self._sale_drag_refused
                and not getattr(self, "_last_sale_name_seen", False)
            ):
                # 有备案：最底往上没找到，再照旧从最上面往下找一遍
                self._status("出售列表", f"{entry.item}：从最底往上没找到，改从最上面往下找")
                self._scroll_sale_list_to_top()
                from_bottom = False
                continue
            if (
                located is None
                and not from_bottom
                and getattr(self, "_sale_top_pull_owed", False)
                and not sold_count
                and not self._sale_drag_refused
                and not getattr(self, "_last_sale_name_seen", False)
                and not getattr(self, "_last_sale_list_blank", False)
            ):
                # 有备案：照点开时的位置没找到，清单可能停在上一张卡带的位置，拉到最上面再找一遍
                self._sale_top_pull_owed = False
                self._status("出售列表", f"{entry.item}：照点开的位置没找到，拉到最上面再找一遍")
                self._scroll_sale_list_to_top()
                continue
            if located is None and self._sale_drag_refused:
                # Not "item missing": the list could not be moved, and every
                # later item needs it too, so the sell stops as a failure.
                # Going home and coming back finds the same window in the
                # way (player v0.3.20 2026-11-17: 单独运行 went round for 23
                # minutes), so it is not redone: the run ends saying why.
                why = str(getattr(self.task, "drag_refused_why", "") or "游戏窗口不在最前面")
                self._last_sale_unavailable = False
                self._last_sale_reason = f"出售列表拖不动（{why}）"
                self.task.log_warning(
                    f"卖：{entry.item}要拖动出售列表才找得到，但拖不动：{why}。"
                    "停止出售，请让游戏留在最前面、不要被其他窗口盖住后再跑一次。",
                    notify=True,
                )
                no_redo = getattr(self.task, "no_redo", None)
                if callable(no_redo):
                    no_redo(f"卖：出售列表拖不动（{why}）")
                return False
            if located is None:
                if sold_count and self._last_sale_page_empty:
                    self._last_sale_unavailable = False
                    self._last_sale_reason = ""
                    self._status(
                        "出售完成确认",
                        f"{entry.item}:已出售{sold_count}组，商品名连续消失",
                    )
                    self.task.log_info(
                        f"卖：{entry.item}商品名连续{SALE_EMPTY_NAME_STABLE_HITS}次未识别到，"
                        f"当前商店页已无剩余可出售组，共出售{sold_count}组。"
                    )
                    return True
                if sold_count:
                    # Already sold at ↑120%; a leftover name without the marker
                    # is never sold at a worse rate, so move on (live
                    # 2026-09-26: a name read right after a drag stopped the day).
                    self.task.log_warning(
                        f"卖：{entry.item}出售后仍可见商品名但120%标志未确认"
                        f"（{self._last_sale_reason or '未知原因'}），"
                        f"已出售{sold_count}组，继续下一项。"
                    )
                    return True
                if self._earlier_clear_all_went_through(entry):
                    return True
                if not getattr(self, "_last_sale_name_seen", False) and (
                    self._reopen_sale_cartridge(entry)
                ):
                    # The list read without this name marks the item
                    # unavailable (_locate_sale_items), so that flag must not
                    # gate the re-open: it did, and the re-open of v0.4.16
                    # never ran after a real read (found 2026-11-25).
                    # 有备案：清单可能没载入（一片空白或只有一部分），切别的卡带再切回来后重找一遍
                    from_bottom = self._start_sale_search(entry) > 0
                    wrong_cards.clear()
                    reopened_here = True
                    continue
                if getattr(self, "_sale_cartridge_lost", False):
                    return False  # skipped with the reason the re-open gave
                if not self._last_sale_unavailable:
                    self.task.log_warning(
                        f"卖：{entry.item}商品名与左侧120%局部定位失败："
                        f"{self._last_sale_reason or '未知原因'}，跳过此项。"
                    )
                    # Nothing was clicked for this item: skip it instead of
                    # stopping every later sale.
                    self._last_sale_unavailable = True
                    self._last_sale_reason = (
                        f"{UNCONFIRMED_MARKER_REASON}：{self._last_sale_reason or '未知原因'}"
                    )
                if reopened_here:
                    self._last_sale_reason += "（已切别的卡带再切回来重找过）"
                return False

            candidates, frame = located
            candidates = [
                item
                for item in candidates
                if not self._near_any_point(item.center, wrong_cards, frame.shape)
            ]
            if not candidates:
                self.task.log_warning(
                    f"卖：{entry.item}可见的卡片点开都是别的商品，跳过此项。"
                )
                if sold_count:
                    return True
                self._last_sale_unavailable = True
                self._last_sale_reason = "点开的出售窗口是别的商品"
                return False
            candidate = candidates[0]
            if not self._candidate_unmoved(candidate, frame):
                settle_retries += 1
                if settle_retries > SALE_CANDIDATE_SETTLE_RETRIES:
                    self.task.log_warning(f"卖：{entry.item}的位置一直在变化，停止出售。")
                    return False
                self.task.sleep(SALE_LIST_SETTLE_SECONDS)
                continue
            settle_retries = 0
            outcome = self._sell_one_candidate(
                entry,
                candidate,
                frame,
                previous_owned=previous_owned,
            )
            if outcome is None:
                if not self._sale_dialog_rejected:
                    return False
                # Nothing was sold: the dialog title was another item's.  Close
                # it and try the next card with the name instead of stopping.
                if self._sale_dialog_shown() and not self._close_sale_dialog():
                    self.task.log_warning(f"卖：{entry.item}点到别的商品，弹窗无法关闭，停止出售。")
                    return False
                self._sale_dialog_rejected = False
                wrong_cards.append(candidate.center)
                self.task.log_info(
                    f"卖：{entry.item}点到别的商品{candidate.center}，已关闭弹窗，试下一张卡片。"
                )
                continue
            owned, sold = outcome
            if not sold:
                return True
            sold_count += 1
            previous_owned = owned
            wrong_cards.clear()
            if getattr(self, "_reserve_reached", False):
                # The slider sold down to the reserve: this item is done.
                self._status("出售完成确认", f"{entry.item}:已出售{sold_count}组，留到保留量")
                self.task.log_info(
                    f"卖：{entry.item}已卖到保留量{entry.reserve}附近，共出售{sold_count}组。"
                )
                return True
            if getattr(self, "_last_sale_cleared", False) and not bool(
                self.task.config.get("出售保险", False)
            ):
                self._status("出售完成确认", f"{entry.item}:已出售{sold_count}组，库存已全部卖出")
                self.task.log_info(f"卖：{entry.item}库存已全部卖出，共出售{sold_count}组。")
                return True
            if entry.reserve <= 0 and bool(self.task.config.get("出售保险", False)):
                # 出售保险 sells the minimum once; looping would sell one
                # unit at a time for hours.
                self.task.log_info(f"卖：出售保险开启，{entry.item}只出售一次。")
                return True
            if from_bottom:
                # More of this item to sell, and the sale put the list back at
                # the top: down to the bottom again (only now, when the item is
                # not done: live 2026-11-10 the drags ran after the last sale).
                self._start_sale_search(entry)

    @staticmethod
    def _near_any_point(
        point: tuple[int, int],
        others: list[tuple[int, int]],
        frame_shape: tuple[int, ...],
    ) -> bool:
        height, width = frame_shape[:2]
        reach_x, reach_y = width * 0.02, height * 0.02
        return any(
            abs(point[0] - x) <= reach_x and abs(point[1] - y) <= reach_y for x, y in others
        )

    def _sell_one_candidate(
        self,
        entry: CalendarEntry,
        candidate: SaleItemCandidate,
        frame: np.ndarray,
        *,
        previous_owned: int | None,
    ) -> tuple[int, bool] | None:
        """Sell one currently visible card and verify that the page advanced."""

        before_signature = self._sale_name_signature(entry, frame)
        before_toast_id = self._sale_toast_id(frame)
        before_gold = self._settled_gold(frame)
        book = self._gold_book()
        if book is not None:
            book.about_to_sell(before_gold)
        known_toast_id = self._last_sale_toast_id
        if known_toast_id is not None:
            before_toast_id = max(before_toast_id or 0, known_toast_id)
        dialog_opened = False
        self._sale_dialog_rejected = False
        self._last_sale_cleared = False
        for click_number in range(1, SALE_DIALOG_OPEN_MAX_CLICKS + 1):
            if click_number > 1 and self._sale_dialog_shown():
                # A dialog is up without a confirmed title: the list point may
                # now sit on 出售/MAX, so close it before clicking again.
                if not self._close_sale_dialog():
                    self.task.log_warning(f"卖：{entry.item}出售弹窗无法关闭，停止出售。")
                    return None
            self.vision.click_client(candidate.center, frame.shape, after_sleep=0.5)
            if self._wait_sale_dialog_item(entry):
                dialog_opened = True
                break
            if self._sale_dialog_rejected:
                return None
            if click_number < SALE_DIALOG_OPEN_MAX_CLICKS:
                self.task.log_info(
                    f"卖：{entry.item}第{click_number}次点击后等待"
                    f"{SALE_DIALOG_TIMEOUT:g}秒仍未确认出售弹窗，补点重试。"
                )
        if not dialog_opened:
            self.task.log_warning(f"卖：{entry.item}出售弹窗商品标题未确认。")
            if self._sale_dialog_shown():
                self._close_sale_dialog()
            return None
        owned = self._wait_owned_quantity()
        if owned is None:
            self.task.log_warning(f"卖：{entry.item}出售弹窗未识别到拥有数量。")
            return None
        available = self._wait_available_quantity()
        if available is None:
            self.task.log_warning(f"卖：{entry.item}出售弹窗未识别到可购买数量。")
            return None
        self._settle_unconfirmed_sale(entry, owned)
        if previous_owned is not None and owned >= previous_owned:
            self.task.log_warning(
                f"卖：{entry.item}出售后拥有数量未下降（当前{owned}，上次{previous_owned}），停止以避免重复出售。"
            )
            return None

        self._status("出售弹窗库存", f"{entry.item}:{owned}")
        self._status("出售当前组上限", f"{entry.item}:{available}")
        self.task.log_info(
            f"卖：{entry.item}出售弹窗记录库存{owned}个，当前组可购买{available}个。"
        )
        self._reserve_reached = False
        counting = getattr(self, "_contract_counting", None)
        if counting is not None:
            # Counting the books before the plan: MAX must select what was
            # read as owned, then the dialog is closed without selling.
            verified = self._owned_matches_sale_max(entry, owned, available)
            if not self._close_sale_dialog():  # 有备案：✕按两次，再按 Esc
                self.task.log_warning(f"卖：{entry.item}出售弹窗关闭失败，停止出售。")
                return None
            if verified:
                counting[entry.item] = owned
                self.task.log_info(f"卖：{entry.item}数到{owned}本。")
            return owned, False
        if entry.reserve and owned <= self._kept_range(entry)[1]:
            # Within the slack the slider would sell one at a time, over and
            # over (live 2026-10-07: 10137 -> 10136 -> 10135 ... of 兽肉).
            self.task.log_info(
                f"卖：{entry.item}弹窗库存{owned}已在保留量{entry.reserve}附近，关闭弹窗并跳过。"
            )
            if not self._close_sale_dialog():
                self.task.log_warning(f"卖：{entry.item}出售弹窗关闭失败，停止出售。")
                return None
            return owned, False
        if (
            entry.expect_owned is not None
            and previous_owned is None
            and owned != entry.expect_owned
        ):
            self.task.log_warning(
                f"卖：{entry.item}现在是{owned}本，和刚才数到的{entry.expect_owned}本不一样，"
                "为了不卖错，这次不卖它。"
            )
            self._close_sale_dialog()
            self._last_sale_unavailable = True
            self._last_sale_reason = "数量和刚才数到的不一样"
            return None
        if not self._choose_sale_quantity(entry, owned, available):
            return None
        expected_selected = None
        if entry.reserve <= 0:
            expected_selected = (
                1
                if bool(self.task.config.get("出售保险", False))
                else available
            )
        elif owned - available >= entry.reserve:
            expected_selected = available
        if not self._wait_selected_sale_quantity(expected_selected):
            self.task.log_warning(
                f"卖：{entry.item}出售数量未确认（期望{expected_selected or '正数'}，"
                f"当前组上限{available}），停止确认。"
            )
            return None
        if entry.asset:
            # Last check before the press: never leave fewer than may be kept.
            chosen = getattr(self, "_last_selected_sale_quantity", None)
            lowest = self._kept_range(entry)[0]
            if chosen is None or owned - chosen < lowest:
                self.task.log_warning(
                    f"卖：{entry.item}已选{chosen}个会剩不到{lowest}个，不出售。"
                )
                self._close_sale_dialog()
                return None
        one_unit_items = self._sale_one_unit_items()
        if self._sale_look_only() or (one_unit_items and entry.item not in one_unit_items):
            chosen = getattr(self, "_last_selected_sale_quantity", None)
            self.task.log_info(
                f"卖：【只看不卖】{entry.item}拥有{owned}个，已选{chosen}个，"
                f"会剩{owned - chosen if chosen is not None else '?'}个；不按出售，关闭弹窗。"
            )
            self._status("只看不卖", f"{entry.item}:拥有{owned} 已选{chosen}")
            if not self._close_sale_dialog():  # 有备案：✕按两次，再按 Esc
                self.task.log_warning(f"卖：{entry.item}出售弹窗关闭失败，停止出售。")
                return None
            return owned, False
        if one_unit_items:
            # Developer test: the amount above was chosen and checked the real
            # way, then only ONE is sold, once.
            only_one = False
            for _press in range(2):  # a dropped MIN press is pressed once more
                self.task.operate_click(*SALE_ONE_UNIT_POINT, after_sleep=0.5)  # 不用确认：读回
                if self._wait_selected_sale_quantity(1):
                    only_one = True
                    break
            if not only_one:
                self.task.log_warning(
                    f"卖：【只卖1个的测试】{entry.item}按MIN后没读到已选1个，不出售。"
                )
                self._close_sale_dialog()
                return None
            self.task.log_info(
                f"卖：【只卖1个的测试】{entry.item}拥有{owned}个，只出售1个。"
            )
        self.task.operate_click(*SALE_CONFIRM_POINT, after_sleep=0.5)
        if one_unit_items:
            self._reserve_reached = True  # one unit, once: never loop on this item
        # MAX of a group that covers everything owned leaves nothing to sell;
        # searching the list for more cost ~25 s of drags (live 2026-09-27).
        self._last_sale_cleared = (
            not one_unit_items and expected_selected == available and available >= owned > 0
        )
        self.task.log_info(
            f"卖：{entry.item}已点击出售，本组最大可出售{available}个，等待交易完成。"
        )
        selected_quantity = getattr(self, "_last_selected_sale_quantity", None)
        if not self._wait_sale_completion(
            entry,
            frame,
            before_signature,
            before_toast_id=before_toast_id,
            owned=owned,
            selected=selected_quantity,
            name_box=getattr(candidate, "name_box", None),
            before_gold=before_gold,
        ):
            # The sale may still have gone through (a partial sale leaves the
            # card in place); the retry's dialog count settles it.
            self._unconfirmed_sale = (entry.item, owned, selected_quantity)
            if self._last_sale_cleared and getattr(
                self, "_sale_dialog_closed_after_press", False
            ):
                # Everything owned was chosen and the dialog went away after
                # 出售: if it went through, the card is gone and the retry
                # finds no dialog to read; the empty list settles it instead.
                self._unconfirmed_clear_all = (entry.item, selected_quantity)
            return None
        confirmed = getattr(self, "_confirmed_sale_quantity", None)
        trade_detail.note_sale(
            self,
            entry.item,
            confirmed
            if confirmed is not None
            else getattr(self, "_last_selected_sale_quantity", None),
        )
        return owned, True

    @staticmethod
    def _sale_look_only() -> bool:
        """Developer test switch: do everything but the 出售 press.

        Leo 2026-11-10 「測試不要賣我的東西喔」.  Set only from a test shell
        (YES_BD2_SELL_LOOK_ONLY=1); it can only stop a sale, never cause one.
        """

        return os.environ.get("YES_BD2_SELL_LOOK_ONLY", "") == "1"

    @staticmethod
    def _sale_one_unit_items() -> frozenset[str]:
        """Developer test switch: really sell ONE unit of each named item.

        Leo 2026-11-10 「史萊姆…你可以賣很小量」「你史萊姆測試用一隻一隻賣沒關係的」.
        YES_BD2_SELL_ONE_UNIT=<item>[,<item>...] sells one unit of each named
        item once and treats every other item as look only, so it can only make
        a sale smaller, never bigger.
        """

        raw = os.environ.get("YES_BD2_SELL_ONE_UNIT", "")
        return frozenset(part.strip() for part in raw.replace("，", ",").split(",") if part.strip())

    def _sale_is_a_test(self) -> bool:
        """A look-only or one-unit run is not the day's real sale."""

        return self._sale_look_only() or bool(self._sale_one_unit_items())

    @staticmethod
    def _in_sale_item_list(box, frame_shape) -> bool:
        attrs = tuple(getattr(box, key, None) for key in ("x", "y", "width", "height"))
        if any(value is None for value in attrs):
            return True
        x, y, width, height = (float(value) for value in attrs)
        frame_height, frame_width = frame_shape[:2]
        cx = (x + width / 2) / max(1, frame_width)
        cy = (y + height / 2) / max(1, frame_height)
        left, top, right, bottom = SALE_ITEM_LIST_REGION
        return left <= cx <= right and top <= cy <= bottom

    def _sale_list_view(self) -> np.ndarray:
        frame = self.vision.capture()
        height, width = frame.shape[:2]
        left, top, right, bottom = SALE_ITEM_LIST_REGION
        crop = frame[
            round(top * height) : round(bottom * height),
            round(left * width) : round(right * width),
        ]
        grey = cv2.cvtColor(crop[:, :, :3], cv2.COLOR_BGR2GRAY)
        return cv2.resize(grey, (96, 64), interpolation=cv2.INTER_AREA).astype(np.int16)

    def _move_sale_list(self, direction: int, *, from_first_card: bool = False) -> bool:
        """Drag the list: direction < 0 shows lower items, > 0 higher ones.

        ``from_first_card``: pressed in the left column of item cards instead
        (the pull down on the first card, see SALE_LIST_PULL_X).  The drag
        uses the real mouse, so it only happens with the game in front
        (returns False otherwise).
        """

        frame = self.vision.capture()
        height, width = frame.shape[:2]
        if from_first_card and direction > 0:
            x = round(SALE_LIST_PULL_X * width)
            start = (x, round(SALE_LIST_PULL_FROM_Y * height))
            end = (x, round(SALE_LIST_PULL_TO_Y * height))
        else:
            # The left column: every row of cards fills it first.
            x = round((SALE_LIST_PULL_X if from_first_card else SALE_LIST_DRAG_X) * width)
            top = round(SALE_LIST_DRAG_TOP * height)
            bottom = round(SALE_LIST_DRAG_BOTTOM * height)
            start, end = ((x, bottom), (x, top)) if direction < 0 else ((x, top), (x, bottom))
        if self.task.drag_client(
            start,
            end,
            duration=SALE_LIST_DRAG_SECONDS,
            after_sleep=SALE_LIST_SETTLE_SECONDS,
        ):
            return True
        self._sale_drag_refused = True
        why = str(getattr(self.task, "drag_refused_why", "") or "游戏窗口不在最前面")
        self._status("出售列表滚动", f"未拖动列表：{why}")
        return False

    def _scroll_sale_list_to_top(self) -> None:
        """Scroll up until the list stops moving.

        A freshly selected shop tab keeps the previous tab's offset (live
        2026-09-26: the next shop was searched from the bottom).
        """

        self._scroll_sale_list_to_end(1, SALE_LIST_TOP_ATTEMPTS)

    def _drag_sale_list(self, direction: int) -> float | None:
        """Drag the list once; how much it moved (None: the drag was refused).

        The usual drag stays first (it works for nearly every player, Leo
        2026-11-15).  When it did not move the list at all, it is made once
        more from the first item card: the usual spot can be empty space, in
        a shop of a few cards (葡萄 never shown, player v0.3.16 2026-11-15)
        or in a row of two or three cards met half way down the list (咖啡豆
        missed, Leo's 4K 2026-11-15).  Only both still means an end.
        """

        before = self._sale_list_view()
        if not self._move_sale_list(direction):
            return None
        moved = float(np.mean(np.abs(self._sale_list_view() - before)))
        if moved >= SALE_LIST_END_DIFF:
            return moved
        way = "下拉" if direction > 0 else "上拉"
        self._status("出售列表滚动", f"{way}没动，改从第一列商品卡再拉一次")
        before = self._sale_list_view()
        if not self._move_sale_list(direction, from_first_card=True):
            return None
        moved = float(np.mean(np.abs(self._sale_list_view() - before)))
        self._status("出售列表滚动", f"从第一列商品卡{way}，变化={moved:.1f}")
        return moved

    def _scroll_sale_list_to_end(self, direction: int, attempts: int) -> None:
        """Drag without reading names until the list stops moving
        (direction > 0: to the top, < 0: to the bottom)."""

        for _attempt in range(attempts):
            moved = self._drag_sale_list(direction)
            if moved is None or moved < SALE_LIST_END_DIFF:
                return

    def _find_sale_item_candidates(
        self, entry: CalendarEntry, direction: int = -1, settled: bool = False
    ) -> tuple[list[SaleItemCandidate], np.ndarray] | None:
        """Look for the item on the current view, then scroll the list on
        (direction < 0: down, > 0: up).

        The name only counts as absent once the list stops moving; a name that
        is on screen but fails the marker check stays a recognition failure.
        ``settled``: the list was just dragged and has stopped, so one read
        without the name is enough, as on every later page.
        """

        if settled:
            located = self._wait_sale_item_candidates(
                entry, timeout=SALE_LIST_SCROLL_WAIT_TIMEOUT, empty_hits=1
            )
        else:
            located = self._wait_sale_item_candidates(entry)
        if located is not None or self._last_sale_name_seen or not self._last_sale_ocr_output:
            return located
        if getattr(self, "_last_sale_list_blank", False):
            # Nothing to drag: a blank list does not move (变化=0.0 both
            # ways, 2K 2026-12-21).  The caller re-opens the cartridge.
            self._status("出售列表", f"{entry.item}：出售清单一片空白，先不拖")
            return None
        for page in range(1, SALE_LIST_MAX_SCROLLS + 1):
            moved = self._drag_sale_list(direction)
            if moved is None:
                break
            way = "往上" if direction > 0 else "往下"
            self._status("出售列表滚动", f"{entry.item}：{way}第{page}次，变化={moved:.1f}")
            if moved < SALE_LIST_END_DIFF:
                break
            # After a drag the list has settled: one read without the name is
            # enough to move on (two cost ~6.5 s a page, live 2K 2026-10-01).
            located = self._wait_sale_item_candidates(
                entry, timeout=SALE_LIST_SCROLL_WAIT_TIMEOUT, empty_hits=1
            )
            if located is not None or self._last_sale_name_seen:
                return located
        return None

    def _wait_sale_item_candidates(
        self,
        entry: CalendarEntry,
        timeout: float = SALE_ITEM_CANDIDATES_WAIT_TIMEOUT,
        interval: float = SALE_ITEM_CANDIDATES_POLL_INTERVAL,
        empty_hits: int = SALE_EMPTY_NAME_STABLE_HITS,
    ) -> tuple[list[SaleItemCandidate], np.ndarray] | None:
        """Wait for all OCR-confirmed sale cards for one calendar entry."""

        end_at = monotonic() + max(0.0, timeout)
        last_reason = ""
        empty_name_hits = 0
        while True:
            frame = self.vision.capture()
            candidates = self._locate_sale_items(entry, frame)
            if candidates:
                self._last_sale_page_empty = False
                return candidates, frame
            last_reason = self._last_sale_reason or ""
            if self._last_sale_name_seen:
                empty_name_hits = 0
            elif self._last_sale_ocr_output:
                empty_name_hits += 1
            else:
                empty_name_hits = 0
            if empty_name_hits >= empty_hits:
                self._last_sale_page_empty = True
                self._last_sale_reason = last_reason
                return None
            if monotonic() >= end_at:
                break
            self.task.sleep(interval)
        self._last_sale_page_empty = empty_name_hits >= empty_hits
        self._last_sale_reason = last_reason
        return None

    def _is_another_goods_name(self, entry: CalendarEntry, normalized: str) -> bool:
        """The card text names a different good, or could be one.

        Player 2026-11-12 (v0.3.11): selling 巧克力, the card 巧克力鸡尾酒 held
        the name and was clicked first; the dialog check then stopped the whole
        sale.  A text counts as another good when it is exactly another good's
        name, when the longest known name inside it is another good's
        (巧克力鸡尾酒, 土豆汤 for 土豆), or when it is a cut piece of another,
        longer name (巧克力鸡尾 for 巧克力).
        """

        if not normalized:
            return False
        try:
            catalog = self._sale_title_catalog(entry)
        except (AttributeError, OSError, ValueError):
            return False
        expected = self._normal(entry.item)
        owners = catalog.get(normalized)
        if owners:
            return expected not in owners
        own_names = [name for name, ids in catalog.items() if expected in ids]
        own_inside = [name for name in own_names if name in normalized]
        longest = 0
        longest_owners: set[str] = set()
        for name, ids in catalog.items():
            if len(name) < 2:
                continue
            if (
                own_inside
                and expected not in ids
                and any(own in name and own != name for own in own_inside)
                and (
                    SequenceMatcher(None, normalized, name).ratio()
                    > max(SequenceMatcher(None, normalized, own).ratio() for own in own_inside)
                    or (
                        # One Chinese character off; a stray digit or mark
                        # in front of this good's own name is noise, not that.
                        len(normalized) == len(name)
                        and [
                            "\u4e00" <= a <= "\u9fff"
                            for a, b in zip(normalized, name)
                            if a != b
                        ] == [True]
                    )
                )
            ):
                # One character of the longer name misread (巧克力鸡尾洒): the
                # text is still closer to it than to this good.
                return True
            if name in normalized:
                if len(name) > longest:
                    longest, longest_owners = len(name), set(ids)
                elif len(name) == longest:
                    longest_owners |= ids
            elif (
                expected not in ids
                and len(normalized) >= SALE_NAME_FRAGMENT_MIN_CHARS
                and normalized in name
            ):
                return True
        return bool(longest_owners) and expected not in longest_owners

    @staticmethod
    def _sale_name_matches(
        normalized: str,
        normalized_names: tuple[str, ...],
    ) -> bool:
        if not normalized:
            return False
        return any(
            name
            and (
                # A one-character name (繁中 糖 for 白糖) only as the whole box,
                # never inside another name (红糖, 棉花糖).
                (name in normalized if len(name) > 1 else name == normalized)
                or (
                    len(normalized) >= SALE_NAME_FRAGMENT_MIN_CHARS
                    and normalized in name
                )
            )
            for name in normalized_names
        )

    @classmethod
    def _sale_marker_search_roi(
        cls,
        name_box: object,
        frame_shape: tuple[int, ...],
    ) -> tuple[int, int, int, int] | None:
        geometry = cls._ocr_box_geometry(name_box)
        if geometry is None:
            return None
        x, y, width, height = geometry
        frame_height, frame_width = frame_shape[:2]
        scale_x = frame_width / FHD_1080.width
        scale_y = frame_height / FHD_1080.height
        search_width = round(SALE_MARKER_SEARCH_WIDTH * scale_x)
        padding = round(SALE_MARKER_VERTICAL_PADDING * scale_y)
        left = max(0, round(x) - search_width)
        top = max(0, round(y) - padding)
        right = min(frame_width, round(x))
        bottom = min(frame_height, round(y + height) + padding)
        if right <= left or bottom <= top:
            return None
        return left, top, right - left, bottom - top

    @staticmethod
    def _sale_roi_overlap_ratio(
        first: tuple[int, int, int, int],
        second: tuple[int, int, int, int],
    ) -> float:
        first_left, first_top, first_width, first_height = first
        second_left, second_top, second_width, second_height = second
        intersection_width = max(
            0,
            min(first_left + first_width, second_left + second_width)
            - max(first_left, second_left),
        )
        intersection_height = max(
            0,
            min(first_top + first_height, second_top + second_height)
            - max(first_top, second_top),
        )
        smaller_area = min(
            first_width * first_height,
            second_width * second_height,
        )
        if smaller_area <= 0:
            return 0.0
        return (intersection_width * intersection_height) / smaller_area

    def _sale_template_percent_boxes(
        self,
        frame: np.ndarray,
        search_roi: tuple[int, int, int, int],
        gray_frame: np.ndarray,
        ocr_boxes: list[object] = (),
    ) -> list[object]:
        """Return ↑120% markers only from one item-name-driven ROI."""

        matches = self.vision.match_all(
            frame,
            SALE_120_PERCENT_MARKER_TEMPLATE,
            minimum_score=self.vision.threshold_for(SALE_120_PERCENT_MARKER_TEMPLATE),
            peak_radius=SALE_120_PERCENT_MARKER_PEAK_RADIUS,
            max_results=SALE_120_PERCENT_MARKER_MAX_RESULTS,
            search_roi=search_roi,
            gray_frame=gray_frame,
        )
        if matches and ocr_boxes:
            # The digit-free template also fits ↑110% (player 2026-11-12:
            # 巧克力鸡尾酒 ↑110% counted as ↑120%).  A badge the page OCR reads
            # clearly as another rate needs the badge alone to read 120.
            matches = tuple(
                result
                for result in matches
                if not self._marker_reads_other_rate(result, ocr_boxes)
                or self._badge_crop_reads_120(frame, result)
            )
        elif not matches and ocr_boxes:
            relaxed = replace(
                SALE_120_PERCENT_MARKER_TEMPLATE,
                min_pixel_score=SALE_MARKER_RELAXED_PIXEL_SCORE,
            )
            matches = tuple(
                result
                for result in self.vision.match_all(
                    frame,
                    relaxed,
                    minimum_score=self.vision.threshold_for(SALE_120_PERCENT_MARKER_TEMPLATE),
                    peak_radius=SALE_120_PERCENT_MARKER_PEAK_RADIUS,
                    max_results=SALE_120_PERCENT_MARKER_MAX_RESULTS,
                    search_roi=search_roi,
                    gray_frame=gray_frame,
                )
                if self._marker_reads_120(result, ocr_boxes)
                or (
                    not any(self._marker_digits(result, ocr_boxes))
                    and self._badge_crop_reads_120(frame, result)
                )
            )
        boxes = [
            SimpleNamespace(
                name="↑120%",
                confidence=result.score,
                x=result.position[0],
                y=result.position[1],
                width=result.size[0],
                height=result.size[1],
            )
            for result in matches
        ]
        boxes.sort(key=lambda box: float(box.confidence), reverse=True)
        return boxes

    @classmethod
    def _marker_digits(cls, result, ocr_boxes) -> list[str]:
        """Digits of every OCR box centred on the matched badge."""

        x, y = result.position
        width, height = result.size
        found = []
        for box in ocr_boxes or ():
            center = cls._ocr_box_center(box)
            if center is None:
                continue
            if x <= center[0] <= x + width and y <= center[1] <= y + height:
                found.append(re.sub(r"\D", "", str(getattr(box, "name", ""))))
        return found

    def _badge_crop_reads_120(self, frame: np.ndarray, result) -> bool:
        """OCR of the badge alone, enlarged, contains the digits 120.

        Leo's 2K PC (2026-10-12): 卢戈山参烤串's ↑120% badge sat 8 px lower than
        usual, scored pixel 0.923 (floor 0.93) and the page OCR put no box on
        it, so the item was passed over until a later run.  The page OCR is
        a whole-frame read; the badge alone, enlarged, is read on its own.
        A badge the page OCR did read (as another rate) is not read again.
        """

        x, y = (round(value) for value in result.position)
        width, height = (round(value) for value in result.size)
        pad = max(4, height // 2)
        frame_height, frame_width = frame.shape[:2]
        left, top = max(0, x - pad), max(0, y - pad)
        right, bottom = min(frame_width, x + width + pad), min(frame_height, y + height + pad)
        crop = frame[top:bottom, left:right]
        if crop.size == 0:
            return False
        for scale in SALE_MARKER_CROP_OCR_SCALES:
            boxes = self.vision.ocr_boxes(
                crop, "出售↑120%标志", target_height=0, ocr_scale=scale
            )
            digits = [re.sub(r"\D", "", str(getattr(box, "name", ""))) for box in boxes]
            if any(SALE_MARKER_OCR_DIGITS in value for value in digits):
                return True
            if any(digits):
                # A clear read of another rate (116, 117…): not 120.
                return False
        return False

    @classmethod
    def _marker_reads_other_rate(cls, result, ocr_boxes) -> bool:
        """OCR over the badge reads a clear rate from 100 to 119 and no 120.

        The arrow reads as a stray 1 or 4 (4117%), so the last three digits
        are the rate; above 120 (4129) is a misread, not another rate.
        """

        digits = [value for value in cls._marker_digits(result, ocr_boxes) if value]
        if any(SALE_MARKER_OCR_DIGITS in value for value in digits):
            return False
        return any(len(value) >= 3 and 100 <= int(value[-3:]) < 120 for value in digits)

    @classmethod
    def _marker_reads_120(cls, result, ocr_boxes) -> bool:
        """OCR over the matched badge contains the digits 120."""

        return any(
            SALE_MARKER_OCR_DIGITS in digits for digits in cls._marker_digits(result, ocr_boxes)
        )

    def _candidate_unmoved(self, candidate: SaleItemCandidate, frame: np.ndarray) -> bool:
        """The name and badge still look as read, just before the click."""

        current = self.vision.capture()
        if current.shape != frame.shape:
            return False
        for box in (candidate.name_box, candidate.percent_box):
            geometry = self._ocr_box_geometry(box)
            if geometry is None:
                return False
            x, y, width, height = (max(0, round(value)) for value in geometry)
            before = to_gray(frame[y : y + height, x : x + width])
            after = to_gray(current[y : y + height, x : x + width])
            if before.size == 0 or before.shape != after.shape:
                return False
            if float(template_match_response(after, before)[0][0]) < SALE_CANDIDATE_STILL_MIN:
                return False
        return True

    def _sale_dialog_text(self, frame: np.ndarray | None = None) -> str:
        if frame is None:
            frame = self.vision.capture()
        return normalize_text(self.vision.simplify(
            self.vision.ocr_text(frame, "出售弹窗", relative_roi=SALE_DIALOG_REGION)
        ))

    def _sale_dialog_shown(self, frame: np.ndarray | None = None) -> bool:
        text = self._sale_dialog_text(frame)
        return "拥有" in text or "可购买" in text

    def _close_sale_dialog(self) -> bool:
        """Close the quantity dialog and prove it closed on two reads.

        A dropped ✕ used to stop the day's selling.  The remedies are steps 3
        and 4 of docs/dev-notes/bug-prevention.md: ✕ once more, then Esc,
        each only while the dialog still reads, so no press lands on the
        shop list under it.
        """

        if press_and_confirm(
            "卖：关闭出售弹窗",
            lambda: self.task.operate_click(*SALE_CLOSE_POINT, after_sleep=0.5),
            self._sale_dialog_closed_check(),
            sleep=self.task.sleep,
            log=self.task.log_info,
            still_before=self._sale_dialog_shown,
            timeout=SALE_DIALOG_TIMEOUT,
            poll=SALE_OCR_INTERVAL,
            clock=monotonic,
        ):
            return True
        tap_escape = getattr(self.task, "tap_escape", None)
        if not callable(tap_escape) or not self._sale_dialog_shown():
            return False
        # Leo 「關不掉 就按ESC做備案」: Esc closes only the dialog on top.
        self.task.log_info("卖：出售弹窗按了两次✕还在，改按 Esc。")
        if not tap_escape(after_sleep=0.5):
            return False
        if not wait_for(
            self._sale_dialog_closed_check(),
            SALE_DIALOG_TIMEOUT,
            sleep=self.task.sleep,
            poll=SALE_OCR_INTERVAL,
            clock=monotonic,
        ):
            return False
        # Esc must not have left the shop as well: the next presses are on its list.
        title = normalize_text(self.vision.simplify(self._shop_mode_title(self.vision.capture())))
        if "出售" not in title:
            self.task.log_warning("卖：按 Esc 关掉出售弹窗后，没看到出售页的标题。")
            return False
        return True

    def _sale_dialog_closed_check(self):
        """A check that is true on the second read in a row without the dialog."""

        hits = [0]

        def closed() -> bool:
            text = self._sale_dialog_text()
            gone = bool(text) and "拥有" not in text and "可购买" not in text
            hits[0] = hits[0] + 1 if gone else 0
            return hits[0] >= 2

        return closed

    def _sale_date_changed(self) -> bool:
        started = getattr(self, "_sale_calendar_date", None)
        if started is None:
            return False
        return sale_price_calendar_date(self._current_market_time()) != started

    def _locate_sale_items(
        self,
        entry: CalendarEntry,
        frame: np.ndarray,
    ) -> list[SaleItemCandidate]:
        """Return sale cards confirmed by OCR names and marker templates.

        OCR is used only to find candidate item names. The left-side ↑120%
        marker must come from the real rendered template and is paired
        one-to-one with that name. This avoids treating a corrupted numeric OCR
        string such as ``4120%`` as a premium marker.
        """

        names = (entry.item, *entry.aliases, *ITEM_ALIASES.get(entry.item, ()))
        normalized_names = tuple(self._normal(value) for value in names if value)
        saw_item_name = False
        saw_ocr_output = False
        specific_local_failure = False
        last_reason = ""
        gray_frame: np.ndarray | None = None
        searched_roi_results: list[
            tuple[tuple[int, int, int, int], list[object]]
        ] = []
        roi_searches = 0
        reused_rois = 0
        marker_hits = 0
        self._last_sale_name_seen = False
        self._last_sale_ocr_output = False
        self._last_sale_list_blank = False
        saw_list_text = False

        for look_number, look in enumerate(SALE_FULL_PAGE_OCR_LOOKS):
            name_boxes: list[object] = []
            ocr_boxes = self.vision.ocr_boxes(frame, "出售商品列表", **look)
            if look_number == 0:
                self._sale_page_boxes_cache = (frame, list(ocr_boxes))
            saw_ocr_output = saw_ocr_output or bool(ocr_boxes)
            for box in ocr_boxes:
                if not self._in_sale_item_list(box, frame.shape):
                    continue
                text = str(getattr(box, "name", ""))
                normalized = self._normal(text)
                saw_list_text = saw_list_text or bool(normalized)
                if self._sale_name_matches(normalized, normalized_names):
                    if self._is_another_goods_name(entry, normalized):
                        continue
                    name_boxes.append(box)

            if not name_boxes:
                if not saw_item_name:
                    last_reason = "全画面OCR未识别到商品名"
                if saw_ocr_output and not saw_list_text and look_number == 0:
                    # The page read (cartridges, keeper's line, buttons) but
                    # not one word right of the cartridges: the game showed
                    # this cartridge's list blank (2K 繁中 2026-12-21, after
                    # the 价目表; switching cartridges and back loads it).
                    # Every other look of a blank list is blank too.
                    break
                continue
            saw_item_name = True

            name_boxes = self._deduplicate_ocr_boxes(name_boxes)
            if not name_boxes:
                last_reason = "全画面OCR商品名框几何无效"
                specific_local_failure = True
                continue

            ordered_names = sorted(
                name_boxes,
                key=lambda box: (
                    self._ocr_box_center(box) or (10**9, 10**9)
                )[1:],
            )
            candidates: list[SaleItemCandidate] = []
            for name_box in ordered_names:
                center = self._ocr_box_center(name_box)
                if center is None:
                    continue
                search_roi = self._sale_marker_search_roi(name_box, frame.shape)
                if search_roi is None:
                    last_reason = "商品名或局部模板框几何无效"
                    specific_local_failure = True
                    continue

                cached_boxes = next(
                    (
                        boxes
                        for searched_roi, boxes in searched_roi_results
                        if self._sale_roi_overlap_ratio(search_roi, searched_roi) >= 0.90
                    ),
                    None,
                )
                if cached_boxes is None:
                    if gray_frame is None:
                        gray_frame = to_gray(frame)
                    percent_boxes = self._deduplicate_ocr_boxes(
                        self._sale_template_percent_boxes(
                            frame,
                            search_roi,
                            gray_frame,
                            ocr_boxes,
                        )
                    )
                    searched_roi_results.append((search_roi, percent_boxes))
                    roi_searches += 1
                    marker_hits += len(percent_boxes)
                else:
                    roi_left, roi_top, roi_width, roi_height = search_roi
                    roi_right = roi_left + roi_width
                    roi_bottom = roi_top + roi_height
                    percent_boxes = [
                        box
                        for box in cached_boxes
                        if roi_left <= box.x
                        and roi_top <= box.y
                        and box.x + box.width <= roi_right
                        and box.y + box.height <= roi_bottom
                    ]
                    reused_rois += 1

                if not percent_boxes:
                    if not specific_local_failure:
                        last_reason = "商品名左侧局部ROI未命中↑120%模板"
                    continue
                if len(percent_boxes) > 1 and (
                    percent_boxes[0].confidence - percent_boxes[1].confidence
                    < SALE_MARKER_MIN_MARGIN
                ):
                    last_reason = "商品名左侧局部ROI模板候选不唯一"
                    specific_local_failure = True
                    continue

                percent_box = percent_boxes[0]
                _, name_y, _, name_height = self._ocr_box_geometry(name_box)
                _, marker_y, _, marker_height = self._ocr_box_geometry(percent_box)
                vertical_overlap = min(
                    name_y + name_height,
                    marker_y + marker_height,
                ) - max(name_y, marker_y)
                # At non-16:9 sizes independent axis scaling can leave a marker
                # inside the padded ROI without overlapping the item-name row.
                if vertical_overlap <= 0:
                    last_reason = "局部↑120%模板与商品名框几何关系非法"
                    specific_local_failure = True
                    continue
                candidates.append(
                    SaleItemCandidate(
                        center=center,
                        name_box=name_box,
                        percent_box=percent_box,
                    )
                )

            if candidates:
                self._last_sale_name_seen = True
                self._last_sale_ocr_output = saw_ocr_output
                self._last_sale_page_empty = False
                self._last_sale_unavailable = False
                self._last_sale_reason = ""
                candidates.sort(
                    key=lambda candidate: (candidate.center[1], candidate.center[0])
                )
                self._status(
                    "出售120%局部模板",
                    f"{entry.item}搜索{roi_searches}个ROI，复用{reused_rois}个，"
                    f"命中{marker_hits}个模板。",
                )
                self._status(
                    "出售商品定位",
                    f"{entry.item}候选{len(candidates)}组："
                    + "、".join(str(candidate.center) for candidate in candidates),
                )
                return candidates

        self._status(
            "出售120%局部模板",
            f"{entry.item}搜索{roi_searches}个ROI，复用{reused_rois}个，"
            f"命中{marker_hits}个模板。",
        )
        self._last_sale_name_seen = saw_item_name
        self._last_sale_ocr_output = saw_ocr_output
        self._last_sale_page_empty = False
        self._last_sale_list_blank = saw_ocr_output and not saw_list_text
        if self._last_sale_list_blank:
            last_reason = SALE_LIST_BLANK_REASON
        if not saw_ocr_output:
            self._last_sale_unavailable = False
            self._last_sale_reason = "全画面OCR未返回任何文本"
        else:
            # OCR returned page text, but every height missed this item name: the
            # caller may treat the entry as unavailable. Once the name is seen,
            # any local template or geometry miss remains a recognition failure.
            self._last_sale_unavailable = not saw_item_name
            self._last_sale_reason = last_reason or "全画面OCR未形成可用商品候选"
        return []

    def _sale_page_boxes(self, frame: np.ndarray) -> list[object]:
        """Full-page OCR of the sale list, read once per frame.

        The name signature and the transaction toast both come from this one
        read (Leo 2026-10-05: each sale waited ~9 s on three full-page OCRs
        per poll; the list locator's read of the same frame is reused too).
        """

        cached = getattr(self, "_sale_page_boxes_cache", None)
        if cached is not None and cached[0] is frame:
            return cached[1]
        boxes = list(
            self.vision.ocr_boxes(frame, "出售商品列表")
        )
        self._sale_page_boxes_cache = (frame, boxes)
        return boxes

    def _sale_name_signature(
        self,
        entry: CalendarEntry,
        frame: np.ndarray,
    ) -> tuple[tuple[str, int, int, int, int], ...]:
        """Return a page signature independent of 120% OCR success.

        The card list can reflow after a sale.  Including all matching name
        boxes lets completion detection notice that a card disappeared even
        when OCR temporarily misses one or more 120% markers.  Only boxes in
        the item list count, as for the locator (SALE_ITEM_LIST_REGION).
        """

        names = (entry.item, *entry.aliases, *ITEM_ALIASES.get(entry.item, ()))
        normalized_names = tuple(self._normal(value) for value in names if value)
        signature = []
        matching_boxes = []
        for box in self._sale_page_boxes(frame):
            if not self._in_sale_item_list(box, frame.shape):
                # The shop keeper's line above the list names the item too
                # (「这里好像正在购入巧克力面包」) and OCR cuts it differently
                # on every read; counted, two reads in a row never matched
                # and a sale that went through was taken as failed (player
                # v0.4.16 2026-11-25).  Only the cards say what was sold.
                continue
            text = str(getattr(box, "name", ""))
            normalized = self._normal(text)
            if not self._sale_name_matches(normalized, normalized_names):
                continue
            if self._is_another_goods_name(entry, normalized):
                continue
            matching_boxes.append(box)
        for box in self._deduplicate_ocr_boxes(matching_boxes):
            normalized = self._normal(str(getattr(box, "name", "")))
            geometry = self._ocr_box_geometry(box)
            if geometry is None:
                continue
            x, y, box_width, box_height = geometry
            signature.append(
                (
                    normalized,
                    round(x),
                    round(y),
                    round(box_width),
                    round(box_height),
                )
            )
        return tuple(sorted(signature, key=lambda value: value[1:]))

    def _wait_sale_completion(
        self,
        entry: CalendarEntry,
        before_frame: np.ndarray,
        before_signature: tuple[tuple[str, int, int, int, int], ...],
        timeout: float = SALE_COMPLETION_TIMEOUT,
        *,
        before_toast_id: int | None = None,
        owned: int | None = None,
        selected: int | None = None,
        name_box=None,
        before_gold: int | None = None,
    ) -> bool:
        """Wait until the sale dialog closes and the page advances.

        First, and fastest: the gold count at the top right higher than
        before the press, on two reads in a row (it counts up, never down).
        Only a sale raises it in the shop, and the small area reads in a few
        hundredths of a second (Leo's own 2K run 2026-12-04: every sale
        waited ~8 s on whole-page reads, ~3 s each, so the second card of
        an item and leaving the shop came ~10 s late).  Gold unread: the
        page cues below, as before.

        Three page cues, any one confirms: the transaction toast; two consecutive
        post-sale OCR signatures that differ from the pre-sale page (the card
        moved or vanished); or, for a partial sale that leaves the card in
        place, the card's own stock number dropping below owned into the
        range this sale can reach (owned - selected .. owned - 1), the same
        value twice in a row (live 4K 2026-11-05: 甜椒 2640 -> 2287 sold, yet
        the page never reflowed and no toast was read).  Leo 11-05: any
        result in that range counts, not only the exact sum; the report
        then takes the real drop.  A still-open sale dialog
        never counts as completion.
        """

        if before_toast_id is None:
            before_toast_id = self._sale_toast_id(before_frame)
        end_at = monotonic() + max(0.0, timeout)
        changed_signature: tuple[tuple[str, int, int, int, int], ...] | None = None
        stable_hits = 0
        last_text = ""
        dialog_closed = False
        self._confirmed_sale_quantity = None
        lowest_left = (
            (owned - selected if selected is not None and 0 < selected < owned else 0)
            if owned is not None and owned > 1
            else None
        )
        stock_hits = 0
        last_stock: int | None = None
        stock_candidate: int | None = None
        gold_hits = 0
        last_gold: int | None = None
        self._sale_dialog_closed_after_press = False
        while True:
            frame = self.vision.capture()
            if before_gold is not None:
                gold = self._sale_gold(frame)
                if self._gold_shows_sale(before_gold, gold, last_gold):
                    gold_hits += 1
                    last_gold = gold
                    if gold_hits >= SALE_COMPLETION_STABLE_HITS:
                        # The game closes the dialog with the sale.
                        self._sale_dialog_closed_after_press = True
                        self._status(
                            "出售完成确认",
                            f"{entry.item}:金币{before_gold}→{gold}",
                        )
                        return True
                    if monotonic() >= end_at:
                        break
                    # One more small read settles it: no page read meanwhile.
                    self.task.sleep(SALE_COMPLETION_INTERVAL)
                    continue
                gold_hits = 0
                last_gold = None
            if not dialog_closed:
                # The dialog never reopens by itself, so once it is gone only
                # the page needs reading.
                dialog_text = self.vision.ocr_text(
                    frame,
                    "出售弹窗完成确认",
                    relative_roi=SALE_DIALOG_REGION,
                )
                normalized_dialog = self._normal(dialog_text)
                last_text = dialog_text or last_text
                dialog_closed = (
                    "拥有" not in normalized_dialog and "可购买" not in normalized_dialog
                )
                self._sale_dialog_closed_after_press = dialog_closed
            if dialog_closed:
                full_text = self._sale_page_text(frame)
                normalized_full = self._normal(full_text)
                last_text = full_text or last_text
                toast_match = SALE_TOAST_ID_PATTERN.search(normalized_full)
                if toast_match is not None:
                    toast_id = self._quantity_from_text(toast_match.group(1))
                    if before_toast_id is None or (
                        toast_id is not None and toast_id > before_toast_id
                    ):
                        self._last_sale_toast_id = toast_id
                        self._status(
                            "出售完成确认",
                            f"{entry.item}:交易提示{toast_id or '-'}",
                        )
                        return True
                current_signature = self._sale_name_signature(entry, frame)
                if current_signature != before_signature:
                    if current_signature == changed_signature:
                        stable_hits += 1
                    else:
                        changed_signature = current_signature
                        stable_hits = 1
                    if stable_hits >= SALE_COMPLETION_STABLE_HITS:
                        self._status("出售完成确认", f"{entry.item}:页面重排")
                        return True
                if lowest_left is not None and name_box is not None:
                    stock = self._sale_card_stock(frame, name_box)
                    if stock is not None:
                        last_stock = stock
                    if self._stock_shows_sale(owned, stock, lowest_left):
                        stock_hits = stock_hits + 1 if stock == stock_candidate else 1
                        stock_candidate = stock
                    else:
                        stock_hits = 0
                        stock_candidate = None
                    if stock_hits >= SALE_COMPLETION_STABLE_HITS:
                        sold = owned - stock
                        self._confirmed_sale_quantity = sold
                        self._status(
                            "出售完成确认",
                            f"{entry.item}:库存{owned}→{stock}",
                        )
                        self.task.log_info(
                            f"卖：{entry.item}商品卡库存由{owned}变为{stock}，"
                            f"确认已卖出{sold}个。"
                        )
                        return True
            if monotonic() >= end_at:
                break
            self.task.sleep(SALE_COMPLETION_INTERVAL)
        stock_note = ""
        if lowest_left is not None:
            stock_note = (
                f"，商品卡库存读到{last_stock if last_stock is not None else '-'}"
                f"（应在{lowest_left}到{owned - 1}之间）"
            )
        self.task.log_warning(
            f"卖：{entry.item}点击出售后未确认交易完成{stock_note}，"
            f"OCR={last_text or '-'}。"
        )
        return False

    def _sale_gold(self, frame: np.ndarray, region=SALE_GOLD_REGION) -> int | None:
        """The gold count at the shop's top right, None when unread.

        A 「+N」 popup of the sale beside it is not the count: a box with the
        plus is left out, and one that lost it is smaller than the count
        (the larger number is kept).  Digits only, so 简中 and 繁中 alike.
        A count that runs into the area's right edge is cut (「313,046,」 of
        313,046,665, read as 313046 on Windows): unread, never a number.
        """

        try:
            boxes = self.vision.ocr_boxes(frame, "出售金币", relative_roi=region)
        except (AttributeError, TypeError):
            return None  # test stand-ins without a reader
        values = []
        for box in boxes or ():
            text = re.sub(r"\s", "", str(getattr(box, "name", "")))
            if not SALE_GOLD_PATTERN.fullmatch(text):
                continue
            values.append((int(re.sub(r"\D", "", text)), self._runs_into_edge(box, frame, region)))
        gold, cut = max(values) if values else (None, False)
        if cut:
            gold = None
        self._status("出售金币", "-" if gold is None else str(gold))
        return gold

    @staticmethod
    def _runs_into_edge(box, frame: np.ndarray, region) -> bool:
        """The box ends at the right edge of the area it was read in.  A whole
        count ends 12 px (购买) or 32 px (出售) before it at 1920 wide."""

        x, width = getattr(box, "x", None), getattr(box, "width", None)
        if x is None or width is None:
            return False  # test stand-ins without a place
        frame_width = frame.shape[1]
        return x + width >= region[2] * frame_width - GOLD_CUT_EDGE_PX * frame_width / FHD_1080.width

    def _settled_gold(
        self,
        frame: np.ndarray,
        timeout: float = SLOW_PC_GRACE_SECONDS,
        region=SALE_GOLD_REGION,
    ) -> int | None:
        """The gold count before a sale, once it stands still; None if unread.

        The count climbs for a few seconds after a sale (2K 2026-12-04:
        219,579,631 -> 219,624,252 -> ... 220,686,807).  Taken while the last
        sale's climb runs, that climb would pass for this sale's, so the
        count must read the same twice in a row: on the list frame the card
        was found on, then on a fresh one.  Not settled: the page cues only.
        """

        reads = [self._sale_gold(frame, region)]
        if reads[0] is None:
            return None

        def still() -> bool:
            reads.append(self._sale_gold(self.vision.capture(), region))
            return reads[-1] is not None and reads[-1] == reads[-2]

        if wait_for(
            still,
            timeout,
            sleep=self.task.sleep,
            poll=SALE_OCR_INTERVAL,
            clock=monotonic,
        ):
            return reads[-1]
        return None

    def _gold_book(self):
        """The run's gold counts for 今日报表; None in test stand-ins."""

        return getattr(getattr(self, "trade_detail", None), "gold", None)

    def _gold_moved_from(
        self, before: int | None, *, or_still: bool = False, region=SALE_GOLD_REGION
    ) -> int | None:
        """The gold count once it left ``before`` and stands still again.

        Only for the report, so it never holds the run up for long: nothing
        new read for ``SLOW_PC_GRACE_SECONDS`` ends it with None.  The count
        runs for ~3 s after a sale (2K 2026-12-04) and slows down at its end,
        hence three equal reads.  ``or_still``: a count that was read all
        along and never left ``before`` is the answer too.
        """

        if before is None:
            return None  # nothing to compare the new count with
        reads: list[int] = []
        unmoved = 0
        news_at = [monotonic()]
        self._note_progress()

        def settled() -> str:
            nonlocal unmoved
            gold = self._sale_gold(self.vision.capture(), region)
            unmoved += gold == before
            if gold is not None and gold != before:
                if not reads or gold != reads[-1]:
                    news_at[0] = monotonic()
                    self._note_progress()
                reads.append(gold)
                if len(reads) >= GOLD_STILL_READS and len(set(reads[-GOLD_STILL_READS:])) == 1:
                    return "still"
            return "gave up" if monotonic() - news_at[0] >= SLOW_PC_GRACE_SECONDS else ""

        ended = wait_for(
            settled, STUCK_SECONDS, sleep=self.task.sleep, poll=SALE_OCR_INTERVAL, clock=monotonic
        )
        if ended == "still":
            return reads[-1]
        return before if or_still and not reads and unmoved >= GOLD_STILL_READS else None

    def _read_gold_after_selling(self) -> None:
        """The count after the last sale, still on the shop page."""

        book = self._gold_book()
        if book is None or not book.needs_last_read:
            return
        known = [gold for gold in (book.after_buy, *book.sale_reads) if gold is not None]
        # Unmoved: the last count was taken after a sale that was confirmed
        # late (_settle_unconfirmed_sale) and holds its gold already.
        gold = self._gold_moved_from(known[-1] if known else None, or_still=True)
        book.done_selling(gold)
        if gold is None:
            self.task.log_info("卖：右上角的金币数没读到，今日报表不写这次卖了多少金币。")

    @staticmethod
    def _gold_shows_sale(before: int, gold: int | None, last: int | None) -> bool:
        """Gold above the count before the press, and not below the last read.

        A read with one digit too many (219483995 -> 2194839950) is no sale.
        """

        if gold is None or gold <= before or _with_one_extra_digit(gold, before):
            return False
        return last is None or gold >= last

    @staticmethod
    def _stock_shows_sale(owned: int, stock: int | None, lowest_left: int) -> bool:
        """The card's stock is lower than before, by no more than was chosen.

        A read with one digit lost (2287 -> 228) falls below the range, and
        one equal to the old count is not a sale.
        """

        if stock is None or not lowest_left <= stock < owned:
            return False
        return not _with_one_extra_digit(owned, stock)

    def _earlier_clear_all_went_through(self, entry: CalendarEntry) -> bool:
        """An unconfirmed sale of everything owned, and now the item is gone.

        Player v0.4.16 2026-11-25: 巧克力面包 400 of 400 sold, the tool missed
        the result, and the retry searched the list up and down for a card
        that no longer existed, then left the item as 「未出售」.  The dialog closed after 出售 and the whole list, read to its end,
        has no card with the name: the earlier press sold it all.
        """

        pending = getattr(self, "_unconfirmed_clear_all", None)
        if not pending or pending[0] != entry.item:
            return False
        if (
            getattr(self, "_last_sale_name_seen", False)
            or not getattr(self, "_last_sale_ocr_output", False)
            or getattr(self, "_sale_drag_refused", False)
        ):
            return False  # the list was not read: absence proves nothing
        self._unconfirmed_clear_all = None
        self._unconfirmed_sale = None
        _, selected = pending
        self._last_sale_unavailable = False
        self._last_sale_reason = ""
        self._status("出售完成确认", f"{entry.item}:重试时清单里已没有这项")
        self.task.log_info(
            f"卖：{entry.item}重试时整个出售清单都找不到它了，"
            f"上次按出售已全部卖出{f'（{selected}个）' if selected else ''}，记入报表，继续下一项。"
        )
        trade_detail.note_sale(self, entry.item, selected)
        return True

    def _settle_unconfirmed_sale(self, entry: CalendarEntry, owned: int) -> None:
        """Count an earlier unconfirmed sale once the dialog shows fewer owned.

        The dialog's 拥有 count is read independently of the page cues, so a
        lower count on the retry proves the earlier press sold (and how many).
        """

        pending = getattr(self, "_unconfirmed_sale", None)
        if not pending or pending[0] != entry.item:
            return
        self._unconfirmed_sale = None
        self._unconfirmed_clear_all = None
        _, owned_before, selected = pending
        if owned_before is None or owned >= owned_before:
            self.task.log_info(
                f"卖：{entry.item}重试时弹窗库存{owned}未少于之前的{owned_before}，"
                "上次出售确实没有成交。"
            )
            return
        sold = owned_before - owned
        if selected is not None and sold != selected:
            self.task.log_info(
                f"卖：{entry.item}弹窗库存减少{sold}个，与上次选择的{selected}个不同，"
                "按实际减少记入。"
            )
        self.task.log_info(
            f"卖：{entry.item}重试时弹窗库存由{owned_before}降到{owned}，"
            f"确认上次已卖出{sold}个，记入报表。"
        )
        self._status("出售完成确认", f"{entry.item}:重试时库存{owned_before}→{owned}")
        trade_detail.note_sale(self, entry.item, sold)

    def _sale_card_stock(self, frame: np.ndarray, name_box) -> int | None:
        """Read the stock number printed on the card whose name is name_box.

        The number sits at the icon's lower right, left of and about two
        lines below the name.  The page OCR of this frame is tried first;
        if it has no number there, that small area is read on its own.
        """

        geometry = self._ocr_box_geometry(name_box)
        if geometry is None:
            return None
        name_x, name_y, _, name_height = geometry
        line = max(1.0, name_height)
        left = name_x - SALE_CARD_STOCK_LEFT_LINES * line
        right = name_x + SALE_CARD_STOCK_RIGHT_SLACK_LINES * line
        top = name_y + SALE_CARD_STOCK_TOP_LINES * line
        bottom = name_y + SALE_CARD_STOCK_BOTTOM_LINES * line

        def in_area(box) -> bool:
            box_geometry = self._ocr_box_geometry(box)
            if box_geometry is None:
                return False
            x, y, width, height = box_geometry
            center_y = y + height / 2
            return x >= left and x + width <= right and top <= center_y <= bottom

        values = [
            self._card_stock_value(str(getattr(box, "name", "")))
            for box in self._sale_page_boxes(frame)
            if in_area(box)
        ]
        values = [value for value in values if value is not None]
        if len(values) == 1:
            return values[0]
        if values:
            return None  # two numbers there: not sure which one is the stock
        height, width = frame.shape[:2]
        x0 = max(0, int(left))
        y0 = max(0, int(name_y + SALE_CARD_STOCK_TOP_LINES * line - line))
        x1 = min(width, int(right))
        y1 = min(height, int(bottom + line))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        crop_values = [
            self._card_stock_value(str(getattr(box, "name", "")))
            for box in self.vision.ocr_boxes(
                frame,
                "出售商品卡库存",
                relative_roi=(x0 / width, y0 / height, (x1 - x0) / width, (y1 - y0) / height),
            )
        ]
        crop_values = [value for value in crop_values if value is not None]
        return crop_values[0] if len(crop_values) == 1 else None

    @staticmethod
    def _card_stock_value(text: str) -> int | None:
        compact = re.sub(r"\s", "", str(text))
        if not re.fullmatch(r"[0-9][0-9,，.]*", compact):
            return None
        return int(re.sub(r"\D", "", compact))

    def _sale_page_text(self, frame: np.ndarray) -> str:
        text = " ".join(
            str(getattr(box, "name", ""))
            for box in self._sale_page_boxes(frame)
            if getattr(box, "name", "")
        )
        self._status("出售交易完成 OCR", text or "-")
        return text

    def _sale_toast_id(self, frame: np.ndarray) -> int | None:
        """Read the currently visible transaction toast sequence number."""

        try:
            text = self._sale_page_text(frame)
        except AttributeError:
            return None
        normalized = self._normal(text)
        matched = SALE_TOAST_ID_PATTERN.search(normalized)
        if matched is None:
            return None
        return self._quantity_from_text(matched.group(1))

    @staticmethod
    def _ocr_box_geometry(box) -> tuple[float, float, float, float] | None:
        x = getattr(box, "x", None)
        y = getattr(box, "y", None)
        width = getattr(box, "width", None)
        height = getattr(box, "height", None)
        if any(value is None for value in (x, y, width, height)):
            raw_box = getattr(box, "box", None)
            if raw_box is not None and len(raw_box) >= 4:
                x, y, width, height = raw_box[:4]
        if any(value is None for value in (x, y, width, height)):
            return None
        return float(x), float(y), float(width), float(height)

    @classmethod
    def _ocr_box_center(cls, box) -> tuple[int, int] | None:
        geometry = cls._ocr_box_geometry(box)
        if geometry is None:
            return None
        x, y, width, height = geometry
        return round(x + width / 2), round(y + height / 2)

    @classmethod
    def _deduplicate_ocr_boxes(cls, boxes: list[object]) -> list[object]:
        unique = []
        seen: set[tuple[int, int, int, int]] = set()
        for box in boxes:
            geometry = cls._ocr_box_geometry(box)
            if geometry is None:
                continue
            x, y, width, height = geometry
            if width <= 0 or height <= 0:
                continue
            key = round(x), round(y), round(width), round(height)
            if key in seen:
                continue
            seen.add(key)
            unique.append(box)
        return unique

    def _sale_title_catalog(self, entry: CalendarEntry) -> dict[str, set[str]]:
        if self._sale_title_catalog_cache is not None:
            return self._sale_title_catalog_cache
        entries = every_bundled_entry()
        entries.extend(CalendarEntry(item, "") for item in ITEM_ALIASES)
        entries.extend(self._sale_title_entries)
        entries.append(entry)
        catalog: dict[str, set[str]] = {}
        for item in entries:
            identity = self._normal(item.item)
            for name in (item.item, *item.aliases, *ITEM_ALIASES.get(item.item, ())):
                normalized = self._normal(name)
                if normalized:
                    catalog.setdefault(normalized, set()).add(identity)
        self._sale_title_catalog_cache = catalog
        return catalog

    def _sale_dialog_title_identity(
        self, frame: np.ndarray, catalog: dict[str, set[str]], expected: str,
    ) -> bool | None:
        """Resolve one complete title; None is unknown, False is a conflicting item."""
        _left, _top, original = relative_roi_frame(frame, SALE_DIALOG_TITLE_REGION)
        if original.size == 0:
            return None
        for mode in ("原图", "灰度", "CLAHE"):
            target = original
            if mode != "原图":
                gray = cv2.cvtColor(original, cv2.COLOR_BGR2GRAY)
                if mode == "CLAHE":
                    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
                target = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            boxes = self.vision.ocr_boxes(
                target, f"出售弹窗商品标题/{mode}", target_height=0,
            )
            texts = [str(box.name) for box in boxes]
            self._status(
                f"出售弹窗商品标题/{mode}",
                [(box.name, box.confidence) for box in boxes],
            )
            full_name = self._normal(" ".join(texts))
            full_ids = catalog.get(full_name, set())
            seen_ids = set(full_ids)
            for text in texts:
                seen_ids.update(catalog.get(self._normal(text), set()))
            if seen_ids - {expected}:
                self.task.log_warning(
                    f"卖：弹窗标题识别到其他或歧义商品：{' '.join(texts)}，停止出售。"
                )
                return False
            if full_ids == {expected}:
                return True
        return None

    def _wait_sale_dialog_item(
        self,
        entry: CalendarEntry,
        timeout: float = SALE_DIALOG_TIMEOUT,
    ) -> bool:
        catalog = self._sale_title_catalog(entry)
        expected = self._normal(entry.item)
        stable_hits = 0
        end_at = monotonic() + max(0.0, timeout)
        while True:
            frame = self.vision.capture()
            # Before the dialog draws, the title area shows the item list, and
            # a card there would read as "another item" (review 2026-09-26).
            matched = (
                self._sale_dialog_title_identity(frame, catalog, expected)
                if self._sale_dialog_shown(frame)
                else None
            )
            if matched is False:
                self._sale_dialog_rejected = True
                return False
            stable_hits = stable_hits + 1 if matched else 0
            if stable_hits >= SALE_DIALOG_TITLE_STABLE_HITS:
                return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(SALE_OCR_INTERVAL)

    def _wait_owned_quantity(self, timeout: float = SALE_DIALOG_TIMEOUT) -> int | None:
        """The owned count once two reads agree.

        The kept amount is worked out from it: one read with an extra digit
        (40245 read as 140245) would make selling everything look like
        keeping the reserve.
        """
        previous = None
        end_at = monotonic() + max(0.0, timeout)
        while True:
            text = self.vision.ocr_text(
                self.vision.capture(),
                "出售弹窗库存",
                relative_roi=SALE_DIALOG_REGION,
            )
            normalized = self.vision.simplify(text)
            matched = SALE_OWNED_PATTERN.search(normalized)
            quantity = None
            if matched is not None:
                quantity = self._quantity_from_text(matched.group(1))
                if quantity is not None and quantity == previous:
                    return quantity
            if monotonic() >= end_at and previous is not None:
                return None
            previous = -1 if quantity is None else quantity
            self.task.sleep(SALE_OCR_INTERVAL)

    def _wait_available_quantity(
        self,
        timeout: float = SALE_DIALOG_TIMEOUT,
    ) -> int | None:
        previous = None
        end_at = monotonic() + max(0.0, timeout)
        while True:
            text = self.vision.ocr_text(
                self.vision.capture(),
                "出售弹窗可购买数量",
                relative_roi=SALE_DIALOG_REGION,
            )
            normalized = self.vision.simplify(text)
            matched = SALE_AVAILABLE_PATTERN.search(normalized)
            quantity = None
            if matched is not None:
                quantity = self._quantity_from_text(matched.group(1))
                if quantity is not None and quantity > 0 and quantity == previous:
                    return quantity
            if monotonic() >= end_at and previous is not None:
                return None
            previous = -1 if quantity is None else quantity
            self.task.sleep(SALE_OCR_INTERVAL)

    def _wait_selected_sale_quantity(
        self,
        expected: int | None,
        timeout: float = SALE_DIALOG_TIMEOUT,
    ) -> bool:
        end_at = monotonic() + max(0.0, timeout)
        # How many this sale sells, for the run's 卖了 line (YES-BD2 #6).
        self._last_selected_sale_quantity = None
        while True:
            selected = self._selected_quantity(self.vision.capture())
            if selected is not None and selected > 0:
                if expected is None or selected == expected:
                    self._status("出售已选数量", str(selected))
                    self._last_selected_sale_quantity = selected
                    return True
            if monotonic() >= end_at:
                return False
            self.task.sleep(SALE_OCR_INTERVAL)

    def _selected_quantity(self, frame: np.ndarray) -> int | None:
        """The count this sale sells, as the dialog shows it."""
        if game_language.client_is_english():
            # 「1 (coin) 55 62」: no 个 after the count, so it is the number
            # left of the coin, read alone (2K 2026-12-22).
            strip = count_left_of_coin(frame)
            if strip is None:
                return None
            # Enlarged: a lone 「1」 at its own size is not found at all.
            scale = 3.0 * FHD_1080.height / frame.shape[0]
            text = self.vision.ocr_text(
                strip, "出售弹窗已选数量", ocr_scale=scale, bordered=True
            )
            return self._quantity_from_text(text) if re.fullmatch(r"[\d,，.\s]+", text) else None
        text = self.vision.ocr_text(
            frame, "出售弹窗已选数量", relative_roi=SALE_DIALOG_REGION
        )
        return self._selected_quantity_from_text(text)

    @staticmethod
    def _selected_quantity_from_text(text: str) -> int | None:
        normalized = str(text).replace("，", ",")
        values = []
        for matched in re.finditer(r"([0-9][0-9,.]*)\s*个", normalized):
            prefix = normalized[max(0, matched.start() - 4) : matched.start()]
            if "拥有" in prefix or "可购买" in prefix:
                continue
            quantity = SellFlowMixin._quantity_from_text(matched.group(1))
            if quantity is not None:
                values.append(quantity)
        return max(values, default=None)

    @staticmethod
    def _quantity_from_text(text: str) -> int | None:
        values = []
        for matched in re.findall(r"[0-9][0-9,，.]*", str(text)):
            digits = re.sub(r"\D", "", matched)
            if digits:
                values.append(int(digits))
        return max(values, default=None)

    def _choose_sale_quantity(
        self, entry: CalendarEntry, owned: int, available: int | None = None
    ) -> bool:
        if entry.reserve > 0 or entry.asset:
            # An asset sold completely (keep 0) still has its count checked.
            if not self._owned_matches_sale_max(entry, owned, available):
                return False
            if available is not None and owned - available >= entry.reserve:
                # A whole group still keeps the reserve: MAX (pressed by the
                # check above), not the slider (live 2026-10-07: 兽肉 684771,
                # keep 10000, groups of 99999 - seven slider clicks per group,
                # every one clamped at 99999).
                self.task.log_info(
                    f"卖：{entry.item}拥有{owned}个，这组最多{available}个，按MAX后"
                    f"还保留{owned - available}个（目标至少{entry.reserve}个）。"
                )
                return True
            # MAX is selected now (the count check pressed it and read it back).
            most = min(owned, available) if available else owned
            return self._choose_reserved_quantity(entry, owned, available, selected_now=most)
        if bool(self.task.config.get("出售保险", False)):
            self.task.operate_click(*SALE_MIN_POINT, after_sleep=0.5)
        else:
            self.task.operate_click(*SALE_MAX_POINT, after_sleep=0.5)
        return True

    def _owned_matches_sale_max(
        self, entry: CalendarEntry, owned: int, available: int | None
    ) -> bool:
        """MAX selects what the slider really reaches, min(owned, group).

        The kept amount is worked out from the owned count alone: a count read
        with an extra digit every time (40245 as 140245) sold the whole stock
        while the log said the reserve was kept (review #15).  MAX selecting
        another count, or the owned count minus one digit, means owned was
        misread, and nothing is sold.
        """

        most = min(owned, available) if available else owned
        self.task.operate_click(*SALE_MAX_POINT, after_sleep=0.5)  # 不用确认：下面读回已选数量
        selected = self._read_selected_quantity()
        if selected == most and not _with_one_extra_digit(owned, selected):
            return True
        self.task.log_warning(
            f"卖：{entry.item}按MAX选到{'?' if selected is None else selected}个，"
            f"和认到的拥有{owned}个（这组最多{available}个）对不上，可能把拥有数量认错了，"
            f"这一组不出售，以免卖掉要保留的{entry.reserve}个。"
        )
        return False

    def _step_to_quantity(self, selected: int, target: int) -> int | None:
        """Press -10/+10 and −/+ until ``target`` is selected; what is selected
        afterwards (read back), or None when it cannot be read.

        The slider's pixels cannot hit every count; 招募契约书 are sold by exact
        counts (Leo 2026-11-10), and a slime slider a few off is corrected the
        same way.  Only for the last few (SALE_STEP_MAX_DELTA).
        """

        for _round in range(SALE_STEP_ROUNDS):
            delta = target - selected
            if delta == 0 or abs(delta) > SALE_STEP_MAX_DELTA:
                break
            tens, ones = divmod(abs(delta), 10)
            ten = SALE_PLUS_TEN_POINT if delta > 0 else SALE_MINUS_TEN_POINT
            one = SALE_PLUS_ONE_POINT if delta > 0 else SALE_MINUS_ONE_POINT
            # The presses are not confirmed one by one: the amount is read
            # back below and the difference pressed again (SALE_STEP_ROUNDS).
            for _press in range(tens):
                self.task.operate_click(*ten, after_sleep=0.2)  # 不用确认：按完读回已选数量
            for _press in range(ones):
                self.task.operate_click(*one, after_sleep=0.2)  # 不用确认：按完读回已选数量
            read = self._read_selected_quantity()
            if read is None:
                return None
            selected = read
        return selected

    def _choose_reserved_quantity(
        self,
        entry: CalendarEntry,
        owned: int,
        available: int | None = None,
        selected_now: int | None = None,
    ) -> bool:
        """Sell all but about ``entry.reserve``, never keeping fewer.

        One slider click landed 1634 short of the target (40245 owned, keep
        2000: 39879 were sold and 366 kept, Leo 2026-10-05).  The selected
        count is read back after each click and the next click corrected
        from the clicks so far, until the kept amount lies in
        [reserve, reserve + slack] (or the entry's own keep_low..keep_high);
        otherwise nothing is sold.
        """

        reserve = entry.reserve
        low, high = self._kept_range(entry)
        if owned <= low:
            return False
        target = max(1, owned - (low + high) // 2)  # amount to sell
        left, top, right, bottom = SALE_SLIDER_REGION
        y = (top + bottom) / 2
        # (x, selected) pairs; the right end sells the whole group.
        most = min(owned, available) if available else owned
        observed: list[tuple[float, int]] = [(right, most)]
        x = left + (right - left) * max(0.0, min(1.0, (target - 1) / max(1, most - 1)))
        self._status("出售保留量", f"{entry.item}:约{reserve}")

        def stepped_into_range(selected: int) -> bool:
            """A few off: the dialog's ± buttons finish it exactly."""
            if abs(target - selected) > SALE_STEP_MAX_DELTA:
                return False
            after = self._step_to_quantity(selected, target)
            if after is None or not low <= owned - after <= high:
                return False
            self.task.log_info(
                f"卖：{entry.item}拥有{owned}个，用加减按钮选到出售{after}个，"
                f"保留{owned - after}个（目标{reserve}个，{low}～{high}都算对）。"
            )
            self._status("出售已选数量", f"{after}（保留{owned - after}）")
            self._reserve_reached = True
            return True

        if selected_now is not None and stepped_into_range(selected_now):
            return True
        for attempt in range(1, SALE_RESERVE_ADJUST_ATTEMPTS + 1):
            # Where on the slider is how many: never offset (click_jitter).
            with click_jitter.exact(self.task):
                self.task.operate_click(x, y, after_sleep=0.4)
            selected = self._read_selected_quantity()
            if selected is None:
                self.task.log_warning(f"卖：{entry.item}滑条点击后读不到已选数量，不出售。")
                return False
            kept = owned - selected
            self._status("出售已选数量", f"{selected}（保留{kept}）")
            if not low <= kept <= high and stepped_into_range(selected):
                return True
            if low <= kept <= high:
                self.task.log_info(
                    f"卖：{entry.item}拥有{owned}个，选择出售{selected}个，"
                    f"保留{kept}个（目标{reserve}个，{low}～{high}都算对）。"
                )
                self._reserve_reached = True
                return True
            observed.append((x, selected))
            x = self._next_slider_x(observed, target, left, right)
            self.task.log_info(
                f"卖：{entry.item}第{attempt}次滑条选了{selected}个（保留{kept}个），修正位置再选。"
            )
        # Not within the slack: the click that kept the least, still at
        # least the reserve, is good enough (keeping more is safe).
        safe = [(x_, s_) for x_, s_ in observed[1:] if owned - s_ >= low]
        if safe:
            best_x, _best = max(safe, key=lambda point: point[1])
            with click_jitter.exact(self.task):
                self.task.operate_click(best_x, y, after_sleep=0.4)
            selected = self._read_selected_quantity()
            if selected is not None and owned - selected >= low:
                self.task.log_info(
                    f"卖：{entry.item}拥有{owned}个，选择出售{selected}个，"
                    f"保留{owned - selected}个（目标{reserve}个，比它多留一些）。"
                )
                self._reserve_reached = True
                return True
        self.task.log_warning(
            f"卖：{entry.item}滑条{SALE_RESERVE_ADJUST_ATTEMPTS}次都没能保留约{reserve}个，"
            "这一组不出售。"
        )
        return False

    @staticmethod
    def _reserve_slack(reserve: int) -> int:
        """How much more than the reserve may be kept."""
        return max(SALE_RESERVE_MIN_SLACK, round(reserve * SALE_RESERVE_SLACK_RATIO))

    @staticmethod
    def _next_slider_x(
        observed: list[tuple[float, int]], target: int, left: float, right: float
    ) -> float:
        """Where ``target`` lies: between the closest clicks on either side of
        it when there are both, else from the two closest (secant)."""

        below = [point for point in observed if point[1] < target]
        above = [point for point in observed if point[1] >= target]
        if below and above:
            nearest = [
                max(below, key=lambda point: point[1]),
                min(above, key=lambda point: point[1]),
            ]
        else:
            nearest = sorted(observed, key=lambda point: abs(point[1] - target))[:2]
        (x1, s1), (x2, s2) = nearest if len(nearest) == 2 else (nearest[0], (left, 1))
        if s1 == s2:
            # Flat (the clamped right end): step left until the count moves.
            flat_x = min(x for x, value in observed if value == s1)
            return max(left, min(right, flat_x - (right - left) * 0.03))
        x = x1 + (target - s1) * (x2 - x1) / (s2 - s1)
        return max(left, min(right, x))

    def _read_selected_quantity(self, timeout: float = SALE_DIALOG_TIMEOUT) -> int | None:
        """The dialog's selected count once two reads agree."""

        previous = None
        end_at = monotonic() + max(0.0, timeout)
        while True:
            selected = self._selected_quantity(self.vision.capture())
            if selected is not None and selected > 0 and selected == previous:
                return selected
            if monotonic() >= end_at:
                return None
            previous = selected
            self.task.sleep(SALE_OCR_INTERVAL)

    @staticmethod
    def _sale_slider_point(
        owned: int, reserve: int
    ) -> tuple[float, float] | None:
        """Map the desired sale amount onto the one-to-all sale slider."""

        if owned <= reserve or owned <= 0:
            return None
        amount = owned - reserve
        ratio = 0.0 if owned == 1 else (amount - 1) / (owned - 1)
        ratio = max(0.0, min(1.0, ratio))
        left, top, right, bottom = SALE_SLIDER_REGION
        return left + ((right - left) * ratio), (top + bottom) / 2
