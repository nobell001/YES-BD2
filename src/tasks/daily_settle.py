"""The 主页 每日结算 page (game update 2026-12-03).

The update replaced the 经营管理 popup with a 每日结算 page behind the same
主页 icon (Leo 12-03 「以後很多操作都在每日結算這邊就可以做了」).  One list,
one row per thing to collect, each row with its own button on the right:

    狩猎场 / 哥布林遗迹 / 史莱姆王国 / 圣石洞穴   MIN -10 +10 MAX  狩猎
    餐厅营业额现状 (繁中; 简中 table word 餐馆营业额现状)        结算
    格鲁菲餐厅  熟客                                             结算
    鱼笼捕获现状 (繁中; 简中 table word 渔笼收获情况)            回收
    免费抽抽乐 - 服装                                            …
    任务奖励  每日任务·每周任务                                  领取
    游戏内容奖励  天赋技能·派遣 / 末日之书 / 恶魔城 / 广场·众女神像  完成
    助手工作现况 (locked until 领地 helpers are set)

Read off Leo's 4K 繁中 frames, 12-03: the row title sits on the left
(x ≈ 260-560 at 1920x1080), its button on the right (x ≈ 1725-1805) about
40 px below the title.  A lit button reads ~218 grey, a done one ~50 (the
REWARD overlay dims a lit one to ~74, a done one to ~17).  Rows below 鱼笼
need the list scrolled.  Pressing a lit button shows 「REWARD 获得N种」 with
「点击画面将回到上一个画面」 (read as 点击画面即可返回 through the word
table), closed by a tap.

The bottom 一键进行 runs every row at once.  It is free (live 解放版 12-03,
the old 15-paid-currency belief was wrong).  快速狩猎 presses it first
(src/tasks/settle_quick_hunt.py), 领取任务奖励 again at the end of 一键日常;
the other items press their own row's button.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import problem_report
from src.tasks.claim_page import (
    CLAIM_GREY,
    claim_button_dimmed,
    CLAIM_NO_BUTTON,
    ClaimButton,
    ClaimPageMixin,
)
from src.utils.list_end import ListEnd
from src.utils.ocr_utils import normalize_ocr_text, title_word_read
from src.utils.stop_exc import reraise_if_stopping

LABEL = "每日结算"
TITLE_KEYWORDS = ("每日结算",)
# 1920x1080 reference.  The old 经营管理 icon's spot (docs/dev-notes/bd2-ui-map.md
# 165,265) and the word under it (y≈300); 12-03 home frame: 每日結算 there.
ENTRY_POINT = (165, 262)
LABEL_POINT = (165, 300)
# The list between the title bar and the 一键进行 bar (which starts at y≈995).
LIST_ROI = (240, 95, 1600, 885)
LIST_BOTTOM = 975
# Row titles start at x≈260; the right half (stage counters, fish, mission
# counts at x≈900) never counts as a title.
TITLE_MAX_X = 700
# The button sits ~40 px under its row's title: this band holds it and stops
# above the next row's title (rows are 120 px apart).
BUTTON_X, BUTTON_WIDTH = 1690, 150
BUTTON_ABOVE_TITLE = 20
BUTTON_BAND_HEIGHT = 110
# Each row's own word is checked for, but any of these in the row's button
# band is its button (the 简中 client's words are not seen yet).
BUTTON_WORDS = ("结算", "回收", "领取", "完成", "获得")
SCROLL_POINT = (1000 / 1920, 560 / 1080)
SCROLL_NOTCHES = 3
SCROLL_SETTLE_SECONDS = 0.8
MAX_SCROLLS = 4
LIST_READ_SECONDS = 2.0

# Row results.
ROW_CLAIMED = "claimed"
ROW_DONE = "done"  # button grey: nothing to collect now
ROW_MISSING = "missing"  # no such row (locked, or this account does not have it)
ROW_FAILED = "failed"
# _settle_rows_at_a_glance only: a lit button, pressed row by row afterwards.
ROW_LIT = "lit"
# Looks at each screen of the list after 一键进行, this far apart.
GLANCE_LOOKS = 2
GLANCE_LOOK_SECONDS = 0.6
# Key of _settle_rows' result for the way back to 主页.
HOME_KEY = "返回主页"
RESULT_WORDS = {
    ROW_CLAIMED: "已领取",
    ROW_DONE: "没有可领的",
    ROW_MISSING: "没有这一行",
    ROW_FAILED: "没确认领到",
}

# The bottom 一键进行 bar (live 解放版 简中 4K, 12-03 06:15Z): free, no
# confirm dialog, ~20 s of 「正在进行每日结算。进行中（n/5）」, then 「REWARD
# 获得N种」 closed by a tap.  快速狩猎 presses it first thing in 一键日常 and
# 领取任务奖励 once more at the end (Leo 12-03 「你一開始就要按一鍵進行」,
# 「可以在結尾的時候 你再打開一次每日結算來確認」).
REFERENCE_SIZE = (1920, 1080)
ONE_CLICK_POINT = (1613, 1025)
ONE_CLICK_BOX = (1450, 1010, 330, 30)
ONE_CLICK_LIT_MIN = 150  # lit ≈ 205, grey ≈ 82
PROGRESS_WORDS = ("正在进行每日结算", "进行中")
REWARD_TITLE = ("reward",)
REWARD_WORDS = ("点击画面即可返回", "点击画面将回到")
REWARD_COUNT = re.compile(r"获得(\d+)种")
REWARD_ROI = (560, 140, 800, 860)
REWARD_WAIT_SECONDS = 60.0
# Anything that asks for money closes with 取消 (Leo 12-03 「可以」 to
# 「有付費貨幣就取消」); the button itself never showed one.
PAID_WORDS = ("钻石", "购买", "付费", "花费")
# 取消 is pressed where it is read: a window's height (and so its buttons)
# follows what it holds (the 快速狩猎 ☰ windows: 取消 at y 821 or 616).
# The point is the tall window's, used only when 取消 is not read.
PAID_CANCEL_POINT = (848, 821)
CANCEL_WORDS = ("取消",)
# Key of _settle_rows' result for the 一键进行 pressed first.
# 跑完的结算 page: 「一键进行领到的」 pictures.
SETTLE_PICTURE_KIND = "settle"
# The REWARD item row (Leo 12-03 4K 繁中, 「獲得24種」 = two screens): ~16 items
# a screen; dragged right to left on its middle line.
REWARD_ROW_BAND = (0, 500, 1920, 100)  # x, y, w, h in REFERENCE_SIZE
REWARD_DRAG_FROM = (1700, 550)
REWARD_DRAG_TO = (260, 550)
REWARD_DRAG_SECONDS = 0.6
REWARD_DRAG_SETTLE_SECONDS = 1.0
# The row's background has blue chevrons that slide by themselves (Leo 12-04
# 2K: 「获得3种」 saved 5 times, chevrons moved, items did not), so only the
# item pixels are compared: anything clearly blue is background.
REWARD_ROW_BLUE_MARGIN = 25  # blue minus max(red, green) at or above this: background
REWARD_ROW_ITEM_MIN_SHARE = 0.01  # fewer item pixels than this: nothing to compare
REWARD_ROW_END_DIFF = 8.0  # mean grey change on the item pixels below this: the row did not move
REWARD_MAX_PAGES = 5
# 「获得N种」 (N kinds): 16 fit one 4K/2K screen and a drag brings ~12 new
# ones (12-03 4K 「獲得24種」 = 2 pages); both counted low so a page is never
# missed.  No N read: only the item check above stops the drags.
REWARD_KINDS_ONE_SCREEN = 14
REWARD_KINDS_PER_DRAG = 10
# The REWARD row opens with a reveal effect: tiles flash pure white one after
# another (Leo 12-10 简中 「获得33种」 picture: tiles 11-14 still white, 「可能要等個
# 一秒 在截圖 因為太快 他特效還沒跑完」).  Wait at least REVEAL_MIN, then until
# two looks REVEAL_LOOK apart show the items still and no white tiles; at
# REVEAL_MAX the picture is saved anyway.  White share of the row band: 0.16
# with 4 flashing tiles, at most 0.008 on revealed rows (12-10 4K pictures).
REWARD_REVEAL_MIN_SECONDS = 1.0
REWARD_REVEAL_LOOK_SECONDS = 0.3
REWARD_REVEAL_MAX_SECONDS = 4.0
REWARD_FLASH_WHITE_MIN = 235  # every channel at or above this: a flashing tile
REWARD_FLASH_SHARE = 0.03  # white share of the row band at or above this: still revealing
ONE_CLICK_KEY = "一键进行"


def reference_to_client(point: tuple[int, int], size: tuple[int, int]) -> tuple[int, int]:
    return round(point[0] * size[0] / REFERENCE_SIZE[0]), round(point[1] * size[1] / REFERENCE_SIZE[1])


def reward_row(frame) -> np.ndarray:
    """The REWARD item row, colour, at REFERENCE_SIZE (to see if a drag moved it)."""
    height, width = frame.shape[:2]
    if (width, height) != REFERENCE_SIZE:
        frame = cv2.resize(frame, REFERENCE_SIZE, interpolation=cv2.INTER_AREA)
    x, y, w, h = REWARD_ROW_BAND
    band = frame[y : y + h, x : x + w]
    if band.ndim == 2:
        band = cv2.cvtColor(band, cv2.COLOR_GRAY2BGR)
    return band.astype(np.int16)


def reward_item_mask(row: np.ndarray) -> np.ndarray:
    """Pixels of ``reward_row`` that are not the blue background (items, their tiles)."""
    blue, green, red = row[..., 0], row[..., 1], row[..., 2]
    return (blue - np.maximum(green, red)) < REWARD_ROW_BLUE_MARGIN


def reward_row_moved(before: np.ndarray, after: np.ndarray) -> bool:
    """Did a drag move the items?  The sliding chevrons behind them do not count."""
    items = reward_item_mask(before) | reward_item_mask(after)
    if float(np.mean(items)) < REWARD_ROW_ITEM_MIN_SHARE:
        return False
    grey = np.abs(np.mean(before, axis=2) - np.mean(after, axis=2))
    return float(np.mean(grey[items])) >= REWARD_ROW_END_DIFF


def reward_flashing(row: np.ndarray) -> bool:
    """Are tiles of ``reward_row`` still flashing white (the reveal effect)?"""
    white = np.min(row, axis=2) >= REWARD_FLASH_WHITE_MIN
    return float(np.mean(white)) >= REWARD_FLASH_SHARE


def wait_reward_revealed(task, label: str):
    """Let the REWARD reveal effect finish; returns the frame to save.

    ``task`` needs ``capture_frame``, ``sleep`` and ``log_info``.  Done when
    two looks in a row show the item row still and no flashing tile, after
    at least REWARD_REVEAL_MIN_SECONDS; at REWARD_REVEAL_MAX_SECONDS the last
    frame is used (a picture mid-effect beats no picture)."""
    started = monotonic()
    task.sleep(REWARD_REVEAL_MIN_SECONDS)
    frame = task.capture_frame()
    before = reward_row(frame)
    while True:
        if monotonic() - started >= REWARD_REVEAL_MAX_SECONDS:  # 自己等：特效最多等这么久，到了照样截图
            why = "还有物品在闪白光" if reward_flashing(before) else "物品还在动"
            task.log_info(f"{label}：奖励特效等了{REWARD_REVEAL_MAX_SECONDS:g}秒还没停（{why}），照样截图。")
            return frame
        task.sleep(REWARD_REVEAL_LOOK_SECONDS)
        frame = task.capture_frame()
        row = reward_row(frame)
        if not reward_flashing(row) and not reward_flashing(before) and not reward_row_moved(before, row):
            return frame
        before = row


def reward_kinds(text: str) -> int | None:
    """N of 「获得N种」 on the REWARD screen, None when it was not read."""
    match = REWARD_COUNT.search(normalize_ocr_text(text or ""))
    return int(match.group(1)) if match else None


def reward_pages(kinds: int | None) -> int:
    """At most this many REWARD pictures for N kinds (a short row: one, no drag)."""
    if kinds is None:
        return REWARD_MAX_PAGES
    extra = max(0, kinds - REWARD_KINDS_ONE_SCREEN)
    return min(REWARD_MAX_PAGES, 1 + -(-extra // REWARD_KINDS_PER_DRAG))


def one_click_lit(frame) -> bool:
    height, width = frame.shape[:2]
    ref = frame
    if (width, height) != REFERENCE_SIZE:
        ref = cv2.resize(frame, REFERENCE_SIZE, interpolation=cv2.INTER_AREA)
    x, y, w, h = ONE_CLICK_BOX
    return float(ref[y : y + h, x : x + w].mean()) >= ONE_CLICK_LIT_MIN



@dataclass(frozen=True)
class SettleRow:
    """One row of the page, found by its title (or the line under it)."""

    label: str
    titles: tuple[str, ...]
    # Words of the grey line under the title, ~40 px lower.
    subtitles: tuple[str, ...] = ()


# 繁中 reads pass through src/utils/game_text first: 餐廳營業額現狀 becomes the
# old popup's 餐馆营业额现状, 魚籠捕獲現狀 becomes 渔笼收获情况.
RESTAURANT_SALES = SettleRow("餐馆营业额", ("餐馆营业额", "餐厅营业额", "营业额现状"))
REGULARS = SettleRow("格鲁菲餐厅常客", ("格鲁菲餐厅",), ("熟客", "常客"))
# 4K 繁中 12-19: the whole-list read gave 魚龍捕獲現狀 (籠 read as 龍) about
# half the time, which no 繁中 phrase turns back, and the row was missed.
FISH_TRAP = SettleRow("渔笼", ("渔笼收获", "鱼笼捕获", "渔笼", "鱼笼", "鱼龙捕获", "渔龙收获"))
MISSION_REWARDS = SettleRow("任务奖励", ("任务奖励",), ("每日任务·每周任务", "每周任务"))
# 简中 解放版 12-03 calls the row 玩法奖励 (live read at (257,767)).
CONTENT_REWARDS = SettleRow("游戏内容奖励", ("游戏内容奖励", "内容奖励", "玩法奖励", "玩法獎勵"))
SUBTITLE_OFFSET = 40


def row_title_y(boxes: list, row: SettleRow) -> float | None:
    """The row's title top (reference y), from boxes in reference coordinates."""
    best = None
    for words, offset in ((row.titles, 0.0), (row.subtitles, SUBTITLE_OFFSET)):
        for box in boxes:
            if float(getattr(box, "x", 1e9)) > TITLE_MAX_X:
                continue
            text = normalize_ocr_text(getattr(box, "name", ""))
            if any(normalize_ocr_text(word) in text for word in words if word):
                y = float(box.y) - offset
                best = y if best is None else min(best, y)
        if best is not None:
            return best
    return None


def button_roi(title_y: float) -> tuple[int, int, int, int]:
    top = max(0, round(title_y - BUTTON_ABOVE_TITLE))
    return (BUTTON_X, top, BUTTON_WIDTH, BUTTON_BAND_HEIGHT)


def results_text(results: dict[str, str]) -> str:
    """「餐馆营业额：已领取，渔笼：没有可领的」 for the status line."""
    parts = []
    for name, result in results.items():
        if name == HOME_KEY:
            if result == ROW_FAILED:
                parts.append("没认出回到主页")
            continue
        parts.append(f"{name}：{RESULT_WORDS.get(result, result)}")
    return "，".join(parts)


class DailySettleMixin(ClaimPageMixin):
    """Open 每日结算 and press one row's button; requires a BaseBD2Task host."""

    def _open_daily_settle(self) -> bool:
        presses = [0]

        def entry() -> tuple[int, int]:
            # The icon twice, then the word under it: another part of the
            # same button (player summary v0.2.26 2026-11-01, six presses on
            # the old 经营管理 icon left 主页 up).
            presses[0] += 1
            return LABEL_POINT if presses[0] >= 3 else ENTRY_POINT

        return self._open_page_from_home(LABEL, entry, TITLE_KEYWORDS)

    def _settle_list_boxes(self) -> list:
        return self._wait_boxes(
            LIST_ROI,
            f"{LABEL}列表",
            ready=lambda boxes: bool(boxes),
            timeout=LIST_READ_SECONDS,
            reference=True,
        )

    def _find_settle_row(self, row: SettleRow) -> float | None:
        """The row's title y with its button in view, scrolling down for it.

        The page opens at the top every time; a list that reads the same
        after two scrolls in a row is at its end (one wheel can be dropped).
        """
        end = ListEnd()
        for scroll in range(MAX_SCROLLS + 2):  # +1: a dropped wheel tried again
            boxes = self._settle_list_boxes()
            title_y = row_title_y(boxes, row)
            if title_y is not None and title_y + BUTTON_BAND_HEIGHT <= LIST_BOTTOM:
                return title_y
            if end.reached(self._boxes_text(boxes)):
                break
            if scroll < MAX_SCROLLS + 1:
                self.log_info(f"{LABEL}：这一屏没看到「{row.label}」，往下滚。")
                self.scroll_client(SCROLL_POINT, -SCROLL_NOTCHES, after_sleep=SCROLL_SETTLE_SECONDS)
        return None

    def _settle_row(self, row: SettleRow) -> str:
        """Press ``row``'s button on the open 每日结算 page."""
        label = f"{LABEL}·{row.label}"
        self.info_set("当前阶段", f"{LABEL}：找「{row.label}」")
        title_y = self._find_settle_row(row)
        if title_y is None:
            self.info_set(f"{row.label}结果", "页面上没有这一行")
            self.log_info(f"{label}：页面上没找到这一行（可能还没解锁），跳过。")
            problem_report.keep_skip_frame(f"每日结算没有「{row.label}」这一行（可能还没解锁）", own=True)
            return ROW_MISSING
        button = ClaimButton(button_roi(title_y), BUTTON_WORDS)
        if not self._claim_all(label, button, TITLE_KEYWORDS):
            return ROW_FAILED
        outcome = getattr(self, "_claim_outcome", "")
        if outcome == CLAIM_GREY:
            return ROW_DONE
        if outcome == CLAIM_NO_BUTTON:
            # The title was read but no button word under it: count it as
            # nothing to do, the way a grey button is, and say so.
            self.log_info(f"{label}：这一行没读到按钮，当作没有可领的。")
            return ROW_DONE
        return ROW_CLAIMED

    def _settle_rows(
        self, rows: tuple[SettleRow, ...], one_click_first: str = ""
    ) -> dict[str, str]:
        """Open the page, press each row in turn (top to bottom), go home.

        ``one_click_first``: who presses 一键进行 before the rows (result under
        ONE_CLICK_KEY); the rows then press only what it left lit.  Returns
        each row's result; a page that never opened gives {}.  A row (or the
        一键进行) that failed leaves the rest unpressed (page state unknown).
        """
        if not self._open_daily_settle():
            return {}
        results: dict[str, str] = {}
        order = rows
        if one_click_first:
            ran = self._settle_one_click([], who=one_click_first)
            # A grey 一键进行 (nothing left) is not pressed: 「没有可领的」, not
            # 「已领取」 (Leo's 4K daily 2026-12-05 12:59:02 said 按钮是灰的，没按
            # and the summary still read 一键进行：已领取).
            pressed = getattr(self, "_one_click_pressed", True)
            results[ONE_CLICK_KEY] = (ROW_CLAIMED if pressed else ROW_DONE) if ran else ROW_FAILED
            if not ran:
                rows = order = ()
            else:
                # 一键进行 leaves almost every row grey: one look down the
                # list settles those, only a row still lit goes through the
                # row-by-row press below.  Row by row, a row with no button
                # word waited CLAIM_BUTTON_WAIT and every row scrolled back
                # to the top: 42 s for five 「没有可领的」 (Leo's 2K run
                # 2026-12-04 08:40:20-08:41:02).
                glance = self._settle_rows_at_a_glance(rows)
                results.update({label: why for label, why in glance.items() if why != ROW_LIT})
                rows = tuple(row for row in rows if glance.get(row.label) == ROW_LIT)
                if rows:
                    self._settle_list_to_top()
        for row in rows:
            results[row.label] = self._settle_row(row)
            if results[row.label] == ROW_FAILED:
                break
            if row is not rows[-1]:
                # A claim may have scrolled or redrawn the list: start the
                # next row from the top again.
                self._settle_list_to_top()
        # Rows in the page's order (the status line reads top to bottom).
        ordered = {key: results[key] for key in (ONE_CLICK_KEY,) if key in results}
        ordered.update({row.label: results[row.label] for row in order if row.label in results})
        ordered.update({key: value for key, value in results.items() if key not in ordered})
        results = ordered
        if not self._leave_to_home(LABEL, TITLE_KEYWORDS):
            results[HOME_KEY] = ROW_FAILED
        return results

    def _settle_rows_at_a_glance(self, rows: tuple[SettleRow, ...]) -> dict[str, str]:
        """Each row's button judged in one pass down the list (no presses).

        ROW_LIT: lit on either of GLANCE_LOOKS looks (pressed row by row
        afterwards, with its own waits).  ROW_DONE: grey, or no button word,
        on every look (a button fading in reads grey, so it is looked at
        twice).  ROW_MISSING: the title never showed down to the list's end.
        """
        verdicts: dict[str, str] = {}
        end = ListEnd()
        for scroll in range(MAX_SCROLLS + 2):  # +1: a dropped wheel tried again
            boxes = self._settle_list_boxes()
            in_view = []
            for row in rows:
                if row.label in verdicts:
                    continue
                title_y = row_title_y(boxes, row)
                if title_y is not None and title_y + BUTTON_BAND_HEIGHT <= LIST_BOTTOM:
                    in_view.append((row, title_y))
            lit: set[str] = set()
            words: set[str] = set()
            for look in range(GLANCE_LOOKS if in_view else 0):
                if look:
                    self.sleep(GLANCE_LOOK_SECONDS)
                frame = self.capture_frame()
                for row, title_y in in_view:
                    found = self._settle_button(frame, row, title_y)
                    if found is not None:
                        words.add(row.label)
                        if not claim_button_dimmed(frame, found):
                            lit.add(row.label)
            for row, _title_y in in_view:
                verdicts[row.label] = ROW_LIT if row.label in lit else ROW_DONE
                label = f"{LABEL}·{row.label}"
                if row.label in lit:
                    self.info_set(f"{row.label}结果", "按钮亮着，去领")
                elif row.label in words:
                    self.info_set(f"{row.label}结果", "按钮未亮起，无可领取")
                    self.log_info(f"{label}：按钮未亮起，无可领取，跳过。")
                else:
                    self.info_set(f"{row.label}结果", "没读到按钮")
                    self.log_info(f"{label}：这一行没读到按钮，当作没有可领的。")
            if len(verdicts) == len(rows):
                break
            if end.reached(self._boxes_text(boxes)):
                break
            if scroll < MAX_SCROLLS + 1:
                self.log_info(f"{LABEL}：这一屏没看完要看的行，往下滚。")
                self.scroll_client(SCROLL_POINT, -SCROLL_NOTCHES, after_sleep=SCROLL_SETTLE_SECONDS)
        for row in rows:
            if row.label not in verdicts:
                verdicts[row.label] = ROW_MISSING
                self.info_set(f"{row.label}结果", "页面上没有这一行")
                self.log_info(f"{LABEL}·{row.label}：页面上没找到这一行（可能还没解锁），跳过。")
        absent = "、".join(f"「{row.label}」" for row in rows if verdicts[row.label] == ROW_MISSING)
        if absent:
            problem_report.keep_skip_frame(f"每日结算没有{absent}这一行（可能还没解锁）", own=True)
        return verdicts

    def _settle_button(self, frame, row: SettleRow, title_y: float):
        """The button word box under ``row``'s title on ``frame``, or None."""
        boxes = self._roi_boxes(frame, button_roi(title_y), f"{LABEL}·{row.label}按钮")
        return self._box_with(boxes, BUTTON_WORDS)

    def _settle_one_click(self, rows: list[str], who: str = "快速狩猎") -> bool:
        """Press 一键进行 and close its REWARD.  ``rows``: the hunts it should
        run; with none, a grey button only means nothing is left (True)."""
        label = f"{who}·一键进行"
        self._status_set(f"{who}当前阶段", f"一键进行（{'、'.join(rows) or '领其他几行'}）")
        self._one_click_pressed = False
        if not one_click_lit(self.capture_frame()):
            self.log_info(f"{label}：按钮是灰的，没按。")
            if not rows:
                return True  # every row already done
            self._note_why("每日结算的一键进行是灰的")
            self._save_flow_diagnostic("settle_quick_hunt_one_click_grey")
            return False
        pressed = self.press_and_confirm(
            label,
            lambda: self._click_reference(*ONE_CLICK_POINT, after_sleep=1.0),
            lambda: not one_click_lit(self.capture_frame()) or self._settle_reward_seen()[0],
            still_before=lambda: one_click_lit(self.capture_frame()),
            timeout=3.0,
        )
        self._one_click_pressed = bool(pressed)
        if not pressed:
            self._note_why("按了一键进行，画面没变")
            self._save_flow_diagnostic("settle_quick_hunt_one_click_unconfirmed")
            return False
        end_at = monotonic() + REWARD_WAIT_SECONDS  # 自己等：每一眼都要看有没有要花钱的画面（有就取消），~20 s 的进行中
        while True:
            reward, paid, text = self._settle_reward_seen()
            if paid:
                self.log_info(f"{label}：出现要花钱的画面（{text}），按取消。")
                self._note_why("一键进行后出现要花钱的画面，已取消")
                self._settle_press_cancel()  # 不用确认：取消后回到每日结算由下面的标题检查
                return False
            if reward:
                break
            if monotonic() >= end_at:
                self.log_info(f"{label}：等了{REWARD_WAIT_SECONDS:g}秒没看到 REWARD。")
                self._note_why("一键进行后没看到奖励画面")
                self._save_flow_diagnostic("settle_quick_hunt_no_reward")
                return False
            self.sleep(1.0)
        self._save_settle_pictures(label, text)  # waits for the reveal effect itself
        # A drag the game took as a tap already closed it: nothing to press.
        closed = not self._settle_reward_seen()[0] or self.press_and_confirm(
            f"{label}：关掉奖励",
            lambda: self._click_reference(960, 1000, after_sleep=0.8),
            lambda: not self._settle_reward_seen()[0],
            eager=True,
            still_before=lambda: self._settle_reward_seen()[0],
            timeout=3.0,
        )
        if not closed:
            self._note_why("一键进行的奖励画面没关掉")
            return False
        self.log_info(f"{label}：完成（{'、'.join(rows)}）。")
        if who == "快速狩猎":
            self._status_set("快速狩猎米饭", "已一键进行")
        return True

    def _save_settle_pictures(self, label: str, text: str = "") -> None:
        """What 一键进行 gave (抽抽乐 too) goes to the 跑完的结算 page, like
        the old free gacha's result (Leo 2026-12-03 「一鍵運行獲得的物品也要
        截圖起來 和舊版抽抽樂同理」).

        The row shows ~16 items; more (3.5 周年 gacha + 圣石 …, 「獲得24種」
        Leo 12-03 「要往右滑 才可以截圖到所有獲得的物品」) are dragged into
        view and saved page by page, until the items stop moving.  ``text``:
        the REWARD screen's words; 「获得N种」 caps the pages (a short row
        fits one screen and is not dragged at all)."""
        from src.tasks import run_report

        kinds = reward_kinds(text)
        pages = reward_pages(kinds)
        before = None
        size = REFERENCE_SIZE
        for page in range(pages):
            if page:
                if not self.drag_client(
                    reference_to_client(REWARD_DRAG_FROM, size),
                    reference_to_client(REWARD_DRAG_TO, size),
                    duration=REWARD_DRAG_SECONDS,
                    after_sleep=REWARD_DRAG_SETTLE_SECONDS,
                ):
                    self.log_info(f"{label}：奖励列往右拉没拉成，只存了{page}张。")
                    return
            try:
                # The first page opens with the reveal effect (Leo 12-10
                # 「特效還沒跑完」); a dragged page is only waited on by the drag.
                frame = self.capture_frame() if page else wait_reward_revealed(self, label)
            except Exception as exc:
                reraise_if_stopping()
                self.log_info(f"{label}：奖励画面截图失败（{exc}），不影响领取。")
                return
            if page and not self._settle_reward_seen()[0]:
                self.log_info(f"{label}：往右拉后奖励画面关掉了，存了{page}张。")
                return
            size = (frame.shape[1], frame.shape[0])
            row = reward_row(frame)
            if before is not None and not reward_row_moved(before, row):
                self.log_info(f"{label}：奖励列到底了（物品没动），存了{page}张。")
                return
            run_report.save_picture(frame, SETTLE_PICTURE_KIND)
            before = row
        if kinds is not None and pages < REWARD_MAX_PAGES:
            self.log_info(f"{label}：奖励共{kinds}种，{pages}张就拍全了，不再往右拉。")
        else:
            self.log_info(f"{label}：奖励列存满{pages}张，不再往右拉。")

    def _settle_press_cancel(self) -> None:
        boxes = self._reference_boxes(self.capture_frame(), REWARD_ROI, "取消按钮")
        box = self._box_with(boxes, CANCEL_WORDS)
        if box is not None:
            self._click_reference_box(box, after_sleep=1.0)  # 不用确认：调用处回到每日结算由标题检查
        else:
            self._click_reference(*PAID_CANCEL_POINT, after_sleep=1.0)  # 不用确认：同上

    def _settle_reward_seen(self) -> tuple[bool, bool, str]:
        boxes = self._reference_boxes(self.capture_frame(), REWARD_ROI, "一键进行结果")
        text = normalize_ocr_text(self._boxes_text(boxes))
        shown = (
            title_word_read(boxes, REWARD_TITLE)
            or any(word in text for word in REWARD_WORDS)
            or bool(REWARD_COUNT.search(text))
        )
        reward = shown and not any(word in text for word in PROGRESS_WORDS)
        paid = any(word in text for word in PAID_WORDS)
        return reward, paid, text

    def _settle_list_to_top(self) -> None:
        self.scroll_client(
            SCROLL_POINT,
            SCROLL_NOTCHES,
            count=MAX_SCROLLS + 1,
            interval=0.15,
            after_sleep=SCROLL_SETTLE_SECONDS,
        )
