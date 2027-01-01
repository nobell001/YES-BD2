"""Mail, mission-reward and pass-reward claim tasks (日常收尾).

Entry points and page layouts were calibrated on the 简体 client, 2026-09-25;
see ``claim_page`` for the shared page flow.
"""

from __future__ import annotations

from qfluentwidgets import FluentIcon

from src.tasks import run_report
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks import daily_settle
from src.tasks.claim_page import (
    CLAIM_GREY,
    CLAIM_NO_BUTTON,
    CLAIM_PRESSED,
    ClaimButton,
    ClaimPageMixin,
    find_red_badges,
)
from src.tasks.task_vision_mixin import REFERENCE_HEIGHT
from src.utils.chinese import to_simplified
from src.utils.ocr_utils import keyword_match_count, normalize_ocr_text

# Shared left-hand tab positions on the mail and mission pages.
FIRST_TAB_POINT = (285, 151)
SECOND_TAB_POINT = (285, 221)
BOTTOM_CLAIM_ROI = (1200, 930, 720, 150)

MAIL_ENTRY_POINT = (1606, 57)
MAIL_TITLE_KEYWORDS = ("邮箱",)
MAIL_CLAIM_BUTTON = ClaimButton(BOTTOM_CLAIM_ROI, ("全部领取",))
# Both mail tabs keep the 邮箱 title, so the switch is confirmed by the
# second tab's highlight (or the claim button) changing.
MAIL_SECOND_TAB_ROI = (155, 186, 260, 70)

MISSION_ENTRY_POINT = (681, 985)
MISSION_TITLE_KEYWORDS = ("任务",)
DAILY_MISSION_TITLE = ("每日任务",)
WEEKLY_MISSION_TITLE = ("每周任务",)
MISSION_CLAIM_BUTTON = ClaimButton(BOTTOM_CLAIM_ROI, ("全部获得", "全部领取"))

PASS_ENTRY_POINT = (1659, 262)
PASS_TITLE_KEYWORDS = ("通行证",)
# Left column listing every active pass card (each caption ends in 通行证);
# three show at once, a fourth sits below them or after scrolling.
# A fifth card (five passes on, YES-BD2 #171) has its caption at y 775.
PASS_LIST_EXTENDED_ROI = (315, 265, 220, 535)
PASS_LIST_SCROLL_POINT = (425 / 1920, 430 / 1080)
PASS_LIST_SCROLL_ROUNDS = 2
# A caption containing this is a purchase control, never a pass card.
PASS_PURCHASE_KEYWORDS = ("购买",)
# Leo 2026-10-19: like 活动, a pass to claim carries a red ◆「!」 at its card's
# top-right corner.  The pass list is the 活动 list's widget (same x, ~107 px
# a card); the strip is a little wider and starts higher until a 4K frame of
# a badged pass pins it.
PASS_BADGE_STRIP = (490, 225, 50, 520)
PASS_BADGE_TO_CARD_CENTER = 34
PASS_CARD_X = 425
# Around the pressed card: its highlight changes when it is selected.
PASS_CARD_HALF_SIZE = (110, 50)
# Only the right half of the panel: the purchase button sits at (729, 765).
PASS_CLAIM_BUTTON = ClaimButton((1150, 700, 450, 130), ("全部获得", "全部领取"))
# Fallbacks for a badged pass whose 全部获得 was missing or grey (player
# 2026-10-26: 角色通行证 never claimed, the task still 完成): the panel right
# of 购买等级 (580-880), then the tabs on the panel's right edge that carry a
# red ◆!.  Tab badge measured on the 10-13 live 1080p pass page: y 658 over
# the 任务 tab (1593, 680).
PASS_CLAIM_BUTTON_WIDE = ClaimButton((930, 560, 700, 300), ("全部获得", "全部领取"))
PASS_TAB_BADGE_STRIP = (1596, 240, 44, 540)
PASS_TAB_POINTS = ((1593, 403), (1593, 680))
PASS_MISS_REASONS = {
    CLAIM_NO_BUTTON: "打开后没看到「全部获得」按钮",
    CLAIM_GREY: "「全部获得」是灰的，游戏里没有可领的",
}
PASS_MAX_CARDS = 6
# A pass opened this many times and still badged is left (its badge is for
# something 全部获得 does not claim).
PASS_MAX_VISITS = 2


class _ClaimTaskBase(ClaimPageMixin, BaseBD2Task):
    recover_home_on_failure = True
    frozen_retry = True
    start_from_home = True
    vision_threshold_key = "加载页面阈值"
    ocr_threshold_key = "日常 OCR 阈值"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.group_name = "日常/周常"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = True
        self._init_vision_state()
        self.default_config.update(self._claim_default_config())
        self.config_description.update(self._claim_config_description())

    def run(self):
        self.info_set("状态", f"启动{self.name}。")
        if not self.run_claim():
            return False
        self.info_set("状态", f"{self.name}完成。")
        self.log_completion(f"{self.name}：流程完成。")
        return True

    def run_claim(self) -> bool:
        raise NotImplementedError


class MailRewardTask(_ClaimTaskBase):
    claim_log_name = "mail"
    # The reward popups go to the 跑完的结算 page's 邮件领到的.
    report_picture_kind = "mail"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取邮件"
        self.description = "打开邮箱，一键领取普通邮箱（可选商品邮箱）的全部邮件。"
        self.icon = FluentIcon.MAIL
        self.default_config["领取商品邮箱"] = True
        self.config_description["领取商品邮箱"] = (
            "同时领取商品邮箱（购买的礼包等）。"
        )

    def run_claim(self) -> bool:
        if not self._open_page_from_home("邮箱", MAIL_ENTRY_POINT, MAIL_TITLE_KEYWORDS):
            return self._claim_fail("打开邮箱")
        if not self._claim_all("普通邮箱", MAIL_CLAIM_BUTTON, MAIL_TITLE_KEYWORDS):
            return self._claim_fail("领取普通邮箱")
        if bool(self.config.get("领取商品邮箱", True)):
            switched = self._click_until_changed(
                "商品邮箱",
                lambda: self._click_reference(*SECOND_TAB_POINT, after_sleep=0.2),  # 不用确认：_click_until_changed 画面没变会再点
                (MAIL_SECOND_TAB_ROI, MAIL_CLAIM_BUTTON.roi),
                wait=1.5,
            )
            if not switched:
                self.log_info("商品邮箱：分页点击后画面一直未变化，按已在商品邮箱处理。")
            if not self._claim_all("商品邮箱", MAIL_CLAIM_BUTTON, MAIL_TITLE_KEYWORDS):
                return self._claim_fail("领取商品邮箱")
        if not self._leave_to_home("邮箱", MAIL_TITLE_KEYWORDS):
            return self._claim_fail("邮箱返回主页")
        return True


# Leo 2026-12-03 「可以在結尾的時候 你再打開一次每日結算來確認」, 「任務獎勵也
# 包含在每日結算的一鍵領取裡面」: 任务奖励 runs last in 一键日常, so its visit
# to 每日结算 presses 一键进行 once more (what lit up during the run: missions,
# more 营业额, the 末日之书 / 恶魔城 battles' 游戏内容奖励), then any of these
# rows still lit.  The hunts have no count set by then, so nothing is spent.
SETTLE_AGAIN_KEY = "最后再看一次每日结算"
SETTLE_AGAIN_TEXT = "一键日常最后领任务奖励时，在每日结算再按一次一键进行，还亮着的收菜、常客圣石、游戏内容奖励也一起领。"
SETTLE_AGAIN_ROWS = (
    daily_settle.RESTAURANT_SALES,
    daily_settle.FISH_TRAP,
    daily_settle.REGULARS,
    daily_settle.CONTENT_REWARDS,
)


class MissionRewardTask(daily_settle.DailySettleMixin, _ClaimTaskBase):
    """每日结算's 任务奖励 row (game update 2026-12-03, Leo 「任務獎勵也可以在每日
    結算裡面領吧」): one 领取 there takes the daily and weekly mission rewards.
    The old 任务 page is the way back when that row is not on the page."""

    claim_log_name = "mission"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取任务奖励"
        self.description = "在每日结算按「任务奖励」的领取，每日和每周任务奖励一起领。"
        self.icon = FluentIcon.ACCEPT
        self.default_config["领取每周任务"] = True
        self.config_description["领取每周任务"] = "领完每日任务后切到每周任务页再领取一次。"
        self.default_config[SETTLE_AGAIN_KEY] = True
        self.config_description[SETTLE_AGAIN_KEY] = SETTLE_AGAIN_TEXT

    def _settle_rows_to_press(self) -> tuple:
        if not bool(self.config.get(SETTLE_AGAIN_KEY, True)):
            return (daily_settle.MISSION_REWARDS,)
        return (daily_settle.MISSION_REWARDS,) + SETTLE_AGAIN_ROWS

    def run_claim(self) -> bool:
        again = bool(self.config.get(SETTLE_AGAIN_KEY, True))
        results = self._settle_rows(
            self._settle_rows_to_press(), one_click_first="任务奖励" if again else ""
        )
        row = results.get(daily_settle.MISSION_REWARDS.label)
        if row in (daily_settle.ROW_CLAIMED, daily_settle.ROW_DONE):
            self.info_set("任务奖励结果", daily_settle.results_text(results))
            for extra in SETTLE_AGAIN_ROWS:
                if results.get(extra.label) == daily_settle.ROW_FAILED:
                    # 任务奖励 is in; the extra row stays for tomorrow's look.
                    run_report.add_skip_note(f"每日结算「{extra.label}」按了没确认领到")
            if results.get(daily_settle.HOME_KEY) == daily_settle.ROW_FAILED:
                return self._claim_fail("每日结算返回主页")
            return True
        if row == daily_settle.ROW_FAILED:
            return self._claim_fail("每日结算领取任务奖励")
        # Page not opened, or no 任务奖励 row on it: the old 任务 page.
        self.log_info("领取任务奖励：每日结算上没找到任务奖励，改走任务页。")
        if results and not self._wait_for_home_confirmation("任务奖励回主页", timeout=5.0):
            return self._claim_fail("每日结算返回主页")
        return self._claim_on_mission_page()

    def _claim_on_mission_page(self) -> bool:
        if not self._open_page_from_home("任务", MISSION_ENTRY_POINT, MISSION_TITLE_KEYWORDS):
            return self._claim_fail("打开任务页")
        if not self._switch_tab("每日任务", FIRST_TAB_POINT, DAILY_MISSION_TITLE):
            return self._claim_fail("切换每日任务")
        if not self._claim_all("每日任务", MISSION_CLAIM_BUTTON, DAILY_MISSION_TITLE):
            return self._claim_fail("领取每日任务")
        if bool(self.config.get("领取每周任务", True)):
            if not self._switch_tab("每周任务", SECOND_TAB_POINT, WEEKLY_MISSION_TITLE):
                return self._claim_fail("切换每周任务")
            if not self._claim_all("每周任务", MISSION_CLAIM_BUTTON, WEEKLY_MISSION_TITLE):
                return self._claim_fail("领取每周任务")
        if not self._leave_to_home("任务", MISSION_TITLE_KEYWORDS):
            return self._claim_fail("任务页返回主页")
        return True


class PassRewardTask(_ClaimTaskBase):
    """Leo 2026-10-19: open only the passes with a red 「!」 on the left, press
    全部获得 once on each (one press now claims mission experience and level
    rewards together), and look at the list again after every claim.  No
    second round from the top like 活动."""

    claim_log_name = "pass"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取通行证"
        self.description = "依次打开左侧有红点的通行证，每张点一次全部获得（绝不点购买）。"
        self.icon = FluentIcon.TAG

    def run_claim(self) -> bool:
        if not self._open_page_from_home("通行证", PASS_ENTRY_POINT, PASS_TITLE_KEYWORDS):
            return self._claim_fail("打开通行证")
        self._pass_cards()  # the captions go to the run info
        skipped: dict[str, str] = {}
        visits: dict[str, int] = {}
        self._pass_misses: dict[str, str] = {}
        claimed = 0
        scrolls = 0
        rechecked: set[str] = set()
        last_look = False
        for _step in range(
            PASS_MAX_CARDS * (PASS_MAX_VISITS + 2) + 2 * PASS_LIST_SCROLL_ROUNDS + 2
        ):
            frame = self.capture_frame()
            target = self._next_pass_badge(frame, skipped)
            if target is None:
                if scrolls >= PASS_LIST_SCROLL_ROUNDS and not last_look:
                    last_look = True
                    if self._recheck_skipped(None, skipped, visits, rechecked):
                        # Passes left grey with their red ◆! still on: one
                        # last look from the top of the list, in case the
                        # press on the card was not taken and the button
                        # read was the pass shown before (YES-BD2 #89).
                        for _ in range(scrolls):
                            self.scroll_client(
                                PASS_LIST_SCROLL_POINT, 1, count=3, interval=0.05, after_sleep=0.8
                            )
                        scrolls = PASS_LIST_SCROLL_ROUNDS
                        continue
                if scrolls >= PASS_LIST_SCROLL_ROUNDS:
                    break
                scrolls += 1
                self.info_set("当前阶段", "通行证：向下滚动列表查找更多红点")
                self.scroll_client(
                    PASS_LIST_SCROLL_POINT, -1, count=3, interval=0.05, after_sleep=0.8
                )
                continue
            badge_y, caption = target
            key = caption or f"y{badge_y}"
            visits[key] = visits.get(key, 0) + 1
            if visits[key] > PASS_MAX_VISITS:
                skipped[key] = self._pass_misses.get(key, "点了两次「全部获得」红点还在")
                self.log_info(f"通行证「{key}」：{skipped[key]}，跳过。")
                continue
            if not self._claim_badged_pass(key, badge_y):
                return self._claim_fail(f"领取{key}")
            claimed += 1
            if key not in self._pass_misses:
                self._recheck_skipped(key, skipped, visits, rechecked)
        self.info_set("通行证数量", claimed)
        if not claimed and not skipped:
            # Said in the run report too: a pass the game shows as claimable
            # but read without a badge is told, not a silent 完成.
            self.log_info("通行证：左侧通行证都没有红点（没有可领的）。")
            run_report.add_current_note("左侧通行证都没有红点，没有可领的")
        if skipped:
            left = "、".join(f"「{key}」{why}" for key, why in skipped.items())
            self.log_warning(f"通行证：这些有红点但没领到：{left}。")
            run_report.add_skip_note(f"有红点但没领到：{left}")
        if not self._leave_to_home("通行证", PASS_TITLE_KEYWORDS):
            return self._claim_fail("通行证返回主页")
        return True

    def _recheck_skipped(
        self, key: str | None, skipped: dict[str, str], visits: dict[str, int], rechecked: set[str]
    ) -> bool:
        """A claim can make another pass claimable: one more look at the
        passes left as having nothing to claim (grey or no 全部获得).

        YES-BD2 #89 (player 2560x1440, 简中, 2026-11-20 10:43): Blood Royale
        赛季通行证 kept its red ◆! with 全部获得 grey and no badged tab, was
        left after two looks; then 沙漠之花席比雅角色通行证's 任务 tab was
        claimed (「完成任务4/4完成！」), and afterwards Blood Royale's 任务
        tab carried a red ◆! (the player's picture): never looked at again.
        Once per pass, so a badge for something 全部获得 cannot claim does
        not loop.  ``key`` None: the end of the list (no claim to name).
        True when a pass is looked at again."""
        again = [
            other
            for other, why in skipped.items()
            if other != key and other not in rechecked and why in PASS_MISS_REASONS.values()
        ]
        for other in again:
            del skipped[other]
            visits[other] = PASS_MAX_VISITS - 1
            rechecked.add(other)
        if again:
            names = "、".join(f"「{other}」" for other in again)
            if key is None:
                self.log_info(f"通行证：{names} 红点还在但读到灰的，最后再打开看一次。")
            else:
                self.log_info(
                    f"通行证「{key}」领到了，之前没东西可领的 {names} 再看一次（领完可能有新的）。"
                )
        return bool(again)

    @staticmethod
    def _pass_caption_boxes(boxes: list) -> list:
        return [
            box
            for box in boxes
            if keyword_match_count(getattr(box, "name", ""), PASS_TITLE_KEYWORDS) >= 1
            and keyword_match_count(getattr(box, "name", ""), PASS_PURCHASE_KEYWORDS) == 0
        ]

    def _pass_cards(
        self, roi: tuple[int, int, int, int] = PASS_LIST_EXTENDED_ROI, wait: float = 4.0
    ) -> list[str]:
        boxes = self._wait_boxes(
            roi, "通行证列表", lambda found: bool(self._pass_caption_boxes(found)), timeout=wait
        )
        captions = [str(getattr(box, "name", "")) for box in self._pass_caption_boxes(boxes)]
        self.info_set("通行证列表", "、".join(captions) or "-")
        return captions[:PASS_MAX_CARDS]

    def _next_pass_badge(self, frame, skipped: dict[str, str]):
        """(badge y, caption) of the first badged pass not skipped, or None."""
        badges = find_red_badges(frame, PASS_BADGE_STRIP)
        self.info_set("通行证红点", ",".join(str(y) for y in badges) or "-")
        if not badges:
            return None
        boxes = self._pass_caption_boxes(
            self._roi_boxes(frame, PASS_LIST_EXTENDED_ROI, "通行证列表")
        )
        for badge_y in badges:
            caption = self._pass_caption_near(frame, boxes, badge_y)
            if (caption or f"y{badge_y}") not in skipped:
                return badge_y, caption
        return None

    @staticmethod
    def _pass_caption_near(frame, boxes: list, badge_y: int) -> str:
        """Simplified caption of the card under the badge (its nearest below)."""
        height = frame.shape[0] if frame is not None else REFERENCE_HEIGHT
        sy = REFERENCE_HEIGHT / max(1, height)
        best, best_gap = "", None
        for box in boxes:
            center = (float(box.y) + float(box.height) / 2) * sy
            gap = center - badge_y
            if 0 <= gap <= 100 and (best_gap is None or gap < best_gap):
                best, best_gap = to_simplified(str(getattr(box, "name", ""))), gap
        return best

    def _claim_badged_pass(self, key: str, badge_y: int) -> bool:
        self.info_set("当前阶段", f"打开通行证：{key}")
        card_y = badge_y + PASS_BADGE_TO_CARD_CENTER
        half_w, half_h = PASS_CARD_HALF_SIZE
        card_roi = (PASS_CARD_X - half_w, max(0, card_y - half_h), 2 * half_w, 2 * half_h)
        changed = self._click_until_changed(
            f"通行证 {key}",
            lambda: self._click_reference(PASS_CARD_X, card_y, after_sleep=0.2),  # 不用确认：_click_until_changed 画面没变会再点
            (card_roi, PASS_CLAIM_BUTTON.roi),
            attempts=2,
            wait=1.2,
        )
        if not changed:
            # The selected card (the top one on entry) changes nothing when
            # pressed.  If the press was lost instead, the previous pass's
            # button is grey and nothing is pressed; the badge stays and the
            # card is opened again on the next look.
            self.log_info(f"通行证「{key}」：点了画面没变化，按已打开处理。")
        self._claim_outcome = None
        if not self._claim_all(key, PASS_CLAIM_BUTTON, PASS_TITLE_KEYWORDS):
            return False
        return self._claim_pass_elsewhere(key)

    def _claim_pass_elsewhere(self, key: str) -> bool:
        """The badged pass's 全部获得 was missing or grey: look on the whole
        panel, then open each red-badged tab on its right and claim there.
        What still was not claimed is kept for the run's 没领到 line."""
        first = getattr(self, "_claim_outcome", None)
        if first in (None, CLAIM_PRESSED):
            return True
        if first == CLAIM_NO_BUTTON:
            claimed = self._claim_pass_at(key, ((PASS_CLAIM_BUTTON_WIDE, "整块面板"),), first)
            if claimed is not None:
                return claimed
        for tab in self._badged_pass_tabs(self.capture_frame()):
            self.info_set("当前阶段", f"通行证「{key}」：打开右侧有红点的分页")
            self._click_reference(*tab, after_sleep=1.0)  # 不用确认：分页，下面的按钮会再读
            claimed = self._claim_pass_at(
                key,
                ((PASS_CLAIM_BUTTON, "右侧分页"), (PASS_CLAIM_BUTTON_WIDE, "右侧分页整块面板")),
                first,
            )
            if claimed is not None:
                return claimed
        self._pass_misses[key] = PASS_MISS_REASONS[first]
        return True

    def _claim_pass_at(self, key: str, buttons, first: str) -> bool | None:
        """True = claimed, False = the claim failed, None = nothing to press here."""
        for button, where in buttons:
            self.log_info(f"通行证「{key}」：{PASS_MISS_REASONS[first]}，改在{where}找。")
            if not self._claim_all(f"{key}（{where}）", button, PASS_TITLE_KEYWORDS):
                return False
            if self._claim_outcome == CLAIM_PRESSED:
                self._pass_misses.pop(key, None)
                return True
            if self._claim_outcome == CLAIM_GREY:
                break  # found it, grey: the wider look adds nothing
        return None

    @staticmethod
    def _badged_pass_tabs(frame) -> list[tuple[int, int]]:
        """The tabs on the panel's right edge under a red ◆!, top first."""
        tabs: list[tuple[int, int]] = []
        for badge_y in find_red_badges(frame, PASS_TAB_BADGE_STRIP):
            tab = min(PASS_TAB_POINTS, key=lambda point: abs(point[1] - badge_y))
            if tab not in tabs:
                tabs.append(tab)
        return tabs


# 人气投票 (5th anniversary character vote, 2026-12-03 to about 12-30): Leo
# 12-03 「多一個限時日常 … 只要點領取就好」.  Home right column icon → vote
# page → 投票券任务 → 全部领取.  Measured on Leo's 4K 繁中 frames (12-03),
# in 1080p reference coordinates.
VOTE_ENTRY_ROI = (1430, 220, 470, 280)
VOTE_ENTRY_KEYWORDS = ("人气投票", "人氣投票")
# The icon sits above its label.
VOTE_ICON_ABOVE_LABEL = 40
# The vote page has no title top-left (only 帮助): its four buttons along the
# bottom say it is open.
VOTE_PAGE_BUTTONS_ROI = (540, 945, 840, 100)
VOTE_PAGE_KEYWORDS = ("投票券任务", "总排名", "荣誉殿堂")
VOTE_MISSIONS_KEYWORDS = ("投票券任务", "投票券任務")
# The 投票券任务 popup: title, then 取消 / 全部领取 at its foot.
VOTE_POPUP_TITLE_ROI = (680, 205, 560, 75)
VOTE_POPUP_FOOT_ROI = (700, 775, 620, 80)
VOTE_CLAIM_BUTTON = ClaimButton((960, 775, 360, 80), ("全部领取", "全部領取"))
VOTE_CANCEL_KEYWORDS = ("取消",)
VOTE_BACK_POINT = (130, 72)
# The red ◆「!」 at the 投票券任务 button's top right (4K 简中 12-14: the
# 人气投票 button's own badge at (915, 848), 60 px right of its word's middle;
# 投票券任务's word sits at 1275).  The popup's 全部领取 stays lit with nothing
# left to claim (4K 桌面分身 2026-12-14, 01:14, the game day's tickets taken
# by the 12-13 run: two presses, no change, 20 minutes of retries): no badge
# here, before and after, says so.
VOTE_MISSIONS_BADGE_STRIP = (1290, 810, 95, 75)
# Leo 2026-12-14 「有東西可以領會有紅點啊」: no ◆ there = nothing to claim, so
# the popup is not opened.  Its 全部领取 does grey then, but only to a median
# of ~183 (2K 18:23 frame), over the shared grey line (152, CLAIM_BUTTON_GREY_MAX)
# and so read as lit: two presses and ~10 s for nothing (4K live 12-14).
# Looks for the badge, 0.4 s apart, while the page settles after opening.
VOTE_BADGE_LOOKS = 3
VOTE_BADGE_LOOK_SECONDS = 0.4
# The 投票券任务 button's word, when OCR misses it.
VOTE_MISSIONS_POINT = (1275, 973)


def vote_entry_point(boxes: list) -> tuple[int, int] | None:
    """The 人气投票 icon above its label, from reference boxes; None when no label."""
    for box in boxes:
        text = to_simplified(str(getattr(box, "name", "")))
        if any(to_simplified(word) in text for word in VOTE_ENTRY_KEYWORDS):
            x = round(float(box.x) + float(box.width) / 2)
            y = round(float(box.y) - VOTE_ICON_ABOVE_LABEL)
            return x, max(0, y)
    return None


# Over, the icon stays a while: the tag above it (a 「D-13」 while it runs) says
# 「已结束」 and it opens the final ranking, a page with none of the buttons
# above (game update 2026-12-31, YES-BD2 #211's home picture and the 2K clone:
# 50 s of waiting, twice, then a failure).  Tag 85 px above the label.
VOTE_ENDED_TAG_ABOVE = (40, 130)
VOTE_ENDED_TAG_DX = 60
VOTE_ENDED_WORDS = ("已结束", "己结束", "巳结束", "ended")
# The page an ended vote opens, for a tag that did not read.
VOTE_FINAL_PAGE_WORDS = ("最终排名", "投票排名")
VOTE_ENDED_NOTE = "人气投票活动已经结束，没有可领的"
WHOLE_PAGE_ROI = (0, 0, 1920, 1080)


def vote_entry_ended(boxes: list) -> bool:
    """The tag over the 人气投票 icon says 「已结束」 (reference boxes)."""
    point = vote_entry_point(boxes)
    if point is None:
        return False
    label_y = point[1] + VOTE_ICON_ABOVE_LABEL
    for box in boxes:
        text = normalize_ocr_text(to_simplified(str(getattr(box, "name", "")))).lower()
        if not any(word in text for word in VOTE_ENDED_WORDS):
            continue
        beside = abs(float(box.x) + float(box.width) / 2 - point[0]) <= VOTE_ENDED_TAG_DX
        if beside and VOTE_ENDED_TAG_ABOVE[0] <= label_y - float(box.y) <= VOTE_ENDED_TAG_ABOVE[1]:
            return True
    return False


# The event runs about 28 days from 2026-12-03 (Leo).  Its card goes away by
# itself once it is over (Leo 12-03 「123可以做」): when the home screen had
# no 人气投票 icon (or an ended one) on two game days from VOTE_SURELY_ON_UNTIL
# on, or at the latest on VOTE_HIDE_BY (Leo 2027-01-01 「今天人氣投票沒了 可以
# 關掉了」: for everybody from that game day on; a next vote needs new dates
# here).  Before that a missed icon (a popup over it) never hides it.
VOTE_MISSED_KEY = "_人气投票没入口的日子"
VOTE_SURELY_ON_UNTIL = "2026-12-25"
VOTE_HIDE_BY = "2027-01-01"
VOTE_MISSED_DAYS = 2


def vote_event_over(config, now: float | None = None) -> bool:
    """The 人气投票 event is over: its card is hidden and 一键日常 skips it."""
    import time

    from src.tasks.run_history import game_day_key

    today = game_day_key(time.time() if now is None else now)
    if today >= VOTE_HIDE_BY:
        return True
    days = [day for day in str((config or {}).get(VOTE_MISSED_KEY, "") or "").split(",") if day]
    late = [day for day in days if day >= VOTE_SURELY_ON_UNTIL]
    return len(set(late)) >= VOTE_MISSED_DAYS


def note_vote_entry(config, seen: bool, now: float | None = None) -> None:
    """Keep the game days the icon was missing; seeing it clears them."""
    import time

    from src.tasks.run_history import game_day_key

    if seen:
        config[VOTE_MISSED_KEY] = ""
        return
    today = game_day_key(time.time() if now is None else now)
    days = [day for day in str(config.get(VOTE_MISSED_KEY, "") or "").split(",") if day]
    if today not in days:
        days.append(today)
    config[VOTE_MISSED_KEY] = ",".join(days[-5:])


class VoteRewardTask(_ClaimTaskBase):
    """Leo 2026-12-03: the 人气投票 voting-ticket missions, claimed with one
    全部领取.  Time-limited: when the home screen has no 人气投票 icon the
    event is over and the task ends without pressing anything."""

    claim_log_name = "vote"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "领取人气投票"
        self.description = "人气投票活动期间：打开人气投票的投票券任务，点全部领取（活动结束就跳过）。"
        self.icon = FluentIcon.HEART
        self.default_config[VOTE_MISSED_KEY] = ""

    def event_over(self) -> bool:
        return vote_event_over(self.config)

    # The pages here have no title top-left: the vote page is told by its
    # bottom buttons, the popup by its own title.
    def _page_title_text(self, frame, name: str) -> str:
        rois = (VOTE_POPUP_TITLE_ROI, VOTE_PAGE_BUTTONS_ROI) if name.startswith("投票券任务") else (VOTE_PAGE_BUTTONS_ROI,)
        text = " ".join(self._boxes_text(self._roi_boxes(frame, roi, f"{name}标题")) for roi in rois).strip()
        self.info_set(f"{name}标题 OCR", text or "-")
        return text

    def _missions_badged(self) -> bool:
        """The 投票券任务 button carries its red ◆「!」 (tickets left to claim)."""
        frame = self.capture_frame()
        return frame is not None and bool(find_red_badges(frame, VOTE_MISSIONS_BADGE_STRIP))

    def _missions_badge_shown(self) -> bool:
        """The ◆ in any of VOTE_BADGE_LOOKS looks (it may draw a moment
        after the page)."""
        for look in range(VOTE_BADGE_LOOKS):
            if look:
                self.sleep(VOTE_BADGE_LOOK_SECONDS)
            if self._missions_badged():
                return True
        return False

    def _on_final_ranking(self) -> bool:
        text = to_simplified(self._boxes_text(self._roi_boxes(self.capture_frame(), WHOLE_PAGE_ROI, "人气投票排名页")))
        return any(word in text for word in VOTE_FINAL_PAGE_WORDS)

    def _close_vote_popup(self) -> None:
        """The 投票券任务 popup's 取消, while the popup is open."""
        if not self._popup_open():
            return
        foot = self._reference_boxes(self.capture_frame(), VOTE_POPUP_FOOT_ROI, "投票券任务取消")
        cancel = self._box_with(foot, VOTE_CANCEL_KEYWORDS)
        if cancel is not None:
            self.press_and_confirm(
                "关闭投票券任务",
                lambda: self._click_reference_box(cancel, after_sleep=0.6),
                lambda: not self._popup_open(),
                patient=False,
                second_at=0.0,
                still_before=self._popup_open,
            )
        if self._popup_open():
            # 取消 unread or not taken: Esc closes a popup (never a spend here).
            self.tap_escape(after_sleep=0.6)

    def _fail_on_vote_page(self, stage: str) -> bool:
        """Give up from the vote page by its own way out first: the popup's
        取消, then the back arrow.  Left there, the redo's way home read the
        page as a loading screen and only waited (4K 桌面分身 2026-12-14)."""
        self._close_vote_popup()
        self._leave_vote_page()
        return self._claim_fail(stage)

    def _popup_open(self) -> bool:
        boxes = self._roi_boxes(self.capture_frame(), VOTE_POPUP_FOOT_ROI, "投票券任务弹窗")
        return self._box_with(boxes, VOTE_CLAIM_BUTTON.keywords) is not None or (
            self._box_with(boxes, VOTE_CANCEL_KEYWORDS) is not None
        )

    def run_claim(self) -> bool:
        if not self._wait_for_home_confirmation("人气投票入口前主页确认", timeout=3.0):  # 有备案：不在主页先回主页再确认
            from src.tasks.recovery import recover_to_home

            if not recover_to_home(self) or not self._wait_for_home_confirmation(
                "人气投票入口前主页确认", timeout=3.0
            ):
                self._note_why("不在主页，也没能回到主页，所以没点「人气投票」入口")
                return self._claim_fail("打开人气投票")
        boxes = self._wait_boxes(
            VOTE_ENTRY_ROI,
            "人气投票入口",
            lambda found: vote_entry_point(found) is not None,
            timeout=2.0,
            reference=True,
        )
        point = vote_entry_point(boxes)
        if point is None:
            # A login popup may cover the icon while home still reads as home
            # (the 公告 / 礼包 banners): close it and look once more.
            self._clear_home_popup("人气投票")
            boxes = self._wait_boxes(
                VOTE_ENTRY_ROI,
                "人气投票入口",
                lambda found: vote_entry_point(found) is not None,
                timeout=2.0,
                reference=True,
            )
            point = vote_entry_point(boxes)
        ended = vote_entry_ended(boxes)
        note_vote_entry(self.config, point is not None and not ended)
        if ended:
            self.info_set("人气投票", "已结束")
            self.log_info("人气投票：图示上写着「已结束」，不打开，跳过。")
            run_report.add_current_note(VOTE_ENDED_NOTE)
            return True
        if point is None:
            self.info_set("人气投票", "主页没有入口")
            self.log_info("人气投票：主页右边没有「人气投票」入口（活动已结束或还没开），跳过。")
            run_report.add_current_note("主页没有人气投票入口，活动已结束或还没开")
            return True
        if not self._open_page_from_home("人气投票", point, VOTE_PAGE_KEYWORDS):
            if self._on_final_ranking():
                note_vote_entry(self.config, False)
                self._why = ""
                self.log_info("人气投票：打开的是最终排名，投票已经结束，跳过。")
                run_report.add_current_note(VOTE_ENDED_NOTE)
                return self._leave_vote_page()
            return self._claim_fail("打开人气投票")
        page = self._wait_boxes(
            VOTE_PAGE_BUTTONS_ROI,
            "人气投票按钮",
            lambda found: self._box_with(found, VOTE_MISSIONS_KEYWORDS) is not None,
            timeout=3.0,
            reference=True,
        )
        badged_before = self._missions_badge_shown()
        self.info_set("投票券任务红点", "有" if badged_before else "没有")
        if not badged_before:
            self.info_set("投票券任务结果", "没有可领的")
            self.log_info("人气投票：「投票券任务」按钮上没有红点，游戏里没有可领的投票券，不打开，跳过。")
            run_report.add_current_note("投票券任务没有可领的（按钮上没有红点）")
            return self._leave_vote_page()
        missions = self._box_with(page, VOTE_MISSIONS_KEYWORDS)
        if missions is None:
            # Not read: the button where it was measured (4K 12-03), and the
            # popup it opens confirms the press either way.
            self.log_info("人气投票：没读到「投票券任务」字样，按量到的位置。")
            press = lambda: self._click_reference(*VOTE_MISSIONS_POINT, after_sleep=0.8)  # noqa: E731  # 不用确认：press_and_confirm 看弹窗
        else:
            press = lambda: self._click_reference_box(missions, after_sleep=0.8)  # noqa: E731  # 不用确认：press_and_confirm 看弹窗
        opened = self.press_and_confirm(
            "投票券任务",
            press,
            self._popup_open,
            still_before=lambda: not self._popup_open(),
        )
        if not opened:
            self._note_why("按了「投票券任务」，没看到任务弹窗")
            self._save_flow_diagnostic("vote_popup_not_opened")
            return self._fail_on_vote_page("打开投票券任务")
        if not self._claim_all("投票券任务", VOTE_CLAIM_BUTTON, VOTE_MISSIONS_KEYWORDS):
            self._close_vote_popup()
            if not self._missions_badge_shown():
                # The press showed nothing, yet the ◆ is gone: what was left
                # got claimed (or a ticket that had just run out).
                self._why = ""
                self.info_set("投票券任务结果", "红点已消失")
                self.log_info("人气投票：按了「全部领取」没看到变化，但投票券任务的红点已经没了，算领完。")
                return self._leave_vote_page()
            return self._fail_on_vote_page("领取投票券任务")
        self._close_vote_popup()
        return self._leave_vote_page()

    def _leave_vote_page(self) -> bool:
        for attempt in range(1, 4):
            self.info_set("当前阶段", "人气投票：返回主页")
            self._click_reference(*VOTE_BACK_POINT, after_sleep=1.0)  # 不用确认：循环三次，没回主页再按
            if self._wait_for_home_confirmation("人气投票返回主页", timeout=5.0):
                return True
            self.log_info(f"人气投票：第{attempt}次返回未生效，重试。")
        # The back arrow did nothing three times: Esc, then the tool's own
        # way home.
        if self.tap_escape(after_sleep=1.0) and self._wait_for_home_confirmation("人气投票返回主页", timeout=5.0):
            return True
        from src.tasks.recovery import recover_to_home

        if recover_to_home(self) and self._wait_for_home_confirmation("人气投票返回主页", timeout=5.0):
            return True
        self._note_why("从「人气投票」按了返回，没认出主页")
        self._save_flow_diagnostic("vote_home_failed")
        return self._claim_fail("人气投票返回主页")
