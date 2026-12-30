"""亲密度谈心 (Leo 2026-10-21): talk to costumes on the 亲密度 page.

主页 → 亲密度 → list of costumes.  LV20 costumes are talked up to 谈心记录
15/15 (no daily limit at LV20) and remembered by name once full, so they
are never opened again.  Below LV20 each costume can be talked once a day,
three talks in all (「今日剩余谈心次数」).  At LV20 the first answer is
pressed without reading (the answer no longer matters); below LV20 the
answer comes from the souseha bank (affinity/data/counseling.json).
The plan is in affinity/plan.py, the page reading in affinity/screen.py.
A panel opened whose 故事 polaroid carries the red ◆「!」 has its new
episode watched (skipped through) first (Leo 2026-12-03, affinity/story.py),
and the panel is looked at again after each talk: a level up opens the next
episode (Leo 2026-12-08).

Keyboard first (Leo 2026-10-21 「鍵盤操作為優先… 可以點快捷鍵 就用快捷鍵」,
a keyboard stability test): back is Esc, the talk lines F2 (skip) or
Space, the answers 1 / 2.  Each key is checked by the screen it should
change; when it changed nothing the mouse does the step, and a key that
never worked is left alone for the rest of the run (the run report says
which keys worked).  The 主页 entry, the cards, the 谈心 button and its
「进行谈心」 dialog show no key and are clicked.  Esc when a talk screen
stays unchanged (STUCK_SECONDS).
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import cv2
from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import run_report
from src.tasks.affinity import answers, plan, record, screen, story
from src.tasks.BaseBD2Task import KEY_TAP_SECONDS, PROBE_OUTPUT_DIR
from src.tasks.claim_page import (
    BACK_BUTTON_POINT,
    OVERLAY_DISMISS_KEYWORDS,
    REWARD_DIALOG_TITLES,
)
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.utils.frozen_screen import resting
from src.utils.known_popups import CONFIRM_TEXT
from src.utils.ocr_utils import keyword_match_count, normalize_ocr_text
from src.utils.press_confirm import PATIENCE_SECONDS
from src.utils.wait_limits import STUCK_SECONDS

LABEL = "亲密度谈心"
ENTRY_POINT = (361, 257)  # 主页 left column, under 公会 (2K 2026-10-21)
HOME_ENTRY_ROI = (60, 80, 520, 320)
HOME_ICON_ABOVE_LABEL = 40  # label 「亲密度」 at y 300, its icon at 257
# Game keys, filled in from the live frames (None: the game shows no key).
ENTRY_KEY: str | None = None
TALK_KEY: str | None = None
# Keys tried before the mouse (Windows virtual-key codes).  The talk scene
# shows F1 log / F2 skip / F3 auto top right (F2 hidden on the answer
# screen) and 1 / 2 on the answers (4K clone 2026-10-21).
BACK_KEY = "Esc"
# The 「进行谈心」 dialog shows no key and Enter did nothing there (4K clone
# 2026-10-21, 0 of 2): it is clicked.
CONFIRM_KEY: str | None = None
SKIP_KEY = "F2"
ADVANCE_KEY = "Space"
ADVANCE_KEYS = (SKIP_KEY, ADVANCE_KEY)  # skip to the answers / the end, else line by line
CHOICE_KEYS = ("1", "2")
KEY_CODES = {
    "Esc": 0x1B,
    "Enter": 0x0D,
    "Space": 0x20,
    "F2": 0x71,
    "1": 0x31,
    "2": 0x32,
}
SKIP_WORD = ("跳过",)
# A key that changed nothing this many times, and never worked, is dropped.
KEY_GIVE_UP_MISSES = 2
# A talk key pressed and the screen still unchanged this long: the next way.
ADVANCE_KEY_SECONDS = 3.0
# The talk scene: lines are tapped on; the choice buttons sit in the middle.
# Calibrate on the live probe frames.
TALK_ADVANCE_POINT = (960, 1000)
CHOICE_ROI = (360, 200, 1200, 640)
CHOICE_MIN_CHARS = 3
# Short answers (「不。」「是的。」, 4K clone 10-21 使徒) count when centred on
# the buttons' column and ending like a sentence: a lone glyph read off the
# art (「漆」 on 明月's hat) is neither.
CHOICE_SHORT_CENTRE = 960
CHOICE_SHORT_SLACK = 120
CHOICE_SENTENCE_ENDS = "。！？…!?.~～"
# Answers of one or two characters with no ending (「山莓」 of 提尔「澄心无邪兔女郎」
# question 1, and many 繁中 ones: 「葡萄」「有」「紅茶」) count when centred and
# the talked costume's bank has that exact answer (player v0.2.31 2026-11-05:
# 「山莓」 was not a choice, only one button read, the talk ran 120 s).
# Answer screen never read (a new costume with such answers): after this long
# without an answer, or when the talk screen stood still STUCK_SECONDS, the
# first answer's key is pressed once before Esc.
CHOICE_KEY_FALLBACK_SECONDS = 30.0
# Answer buttons still up this long after a press: the press missed, answer again.
CHOICE_RETRY_SECONDS = 2.5
CHOICE_COLUMN_SLACK = 160
CHOICE_GAP = (40, 260)
TALK_MAX_SECONDS = 120.0
# A talk that did not end on the panel: that costume is tried once more.
TALK_UNFINISHED = "谈心没完成"
TALK_TAP_INTERVAL = 0.8
# A LV20 costume never gets more than this many talks in one run (15 is full).
FINISH_MAX_TALKS = screen.RECORD_FULL
GRID_SCROLL_POINT = (960 / 1920, 600 / 1080)
GRID_SCROLL_ROUNDS = 4
PROBE_MAX_FRAMES = 1500
# Between the two reads of a panel that must agree.
DETAIL_CONFIRM_SECONDS = 0.3
# A card pressed that shows no 谈心 panel, the list then back: most likely a
# costume the player does not own (greyed on the list, YES-BD2 #58).  Skipped
# and told, not a failure; it is tried again the next day.
NO_PANEL = "no_panel"



def no_panel_note(costumes: list[str], other_names: dict[str, str] | None = None) -> str:
    """Why costumes on the list were left alone (YES-BD2 #58).  ``other_names``:
    costumes whose press did open a panel, with the name read on it (player
    2026-12-25: an owned costume was told as 「可能还没拥有」)."""
    other_names = other_names or {}
    costumes = list(dict.fromkeys(costumes))
    said = [
        f"点了「{name}」，打开的谈心面板上读到的名字是「{other_names[name]}」，两个名字对不上"
        for name in costumes
        if name in other_names
    ]
    unseen = "、".join(f"「{name}」" for name in costumes if name not in other_names)
    if unseen:
        said.append(f"点了{unseen}没出现谈心面板（可能还没拥有这件服装）")
    return "；".join(said) + "，跳过了，其他服装照常谈心。"


def unowned_note(costumes: list[str]) -> str:
    """The costumes the list marks 「未拥有」: never pressed."""
    names = "、".join(dict.fromkeys(costumes))
    return f"列表上标着「未拥有」的服装不点：{names}。"


UNLOCKED_SAY = "已经解锁（觉醒或潜力释放完成），以后按一般服装谈心。"


class AffinityTalkTask(_ClaimTaskBase):
    claim_log_name = "affinity"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "亲密度谈心"
        self.description = (
            "主页 → 亲密度。LV20 的服装谈到 15/15，谈满后不再打开；"
            "未满 LV20 的每天谈 3 次，按题库选答案。"
        )
        self.icon = FluentIcon.HEART
        # Hidden: the first live look (Leo 2026-10-21 「你自己錄 自己測」): one
        # LV20 talk only, every frame of it saved.
        self.default_config["_试跑只谈一次"] = False
        # Hidden: keep every frame of a full test run too (Leo 「做完整測試 找錯誤」).
        self.default_config["_存每个画面"] = False

    # -- flow -----------------------------------------------------------------------

    def run_claim(self) -> bool:
        self._record = record.load()
        self._today = record.game_day()
        self._keys: dict[str, list[int]] = {}  # key -> [worked, missed]
        if not self._open_list():
            return self._claim_fail("打开亲密度")
        cards, talks_left = self._read_list()
        if not cards:
            self._note_why("亲密度列表上没读到任何服装")
            self._save_flow_diagnostic("affinity_list_unread")
            self._go_home()
            return self._claim_fail("读取服装列表")
        for card in plan.unlocked_on_list(cards, self._record):
            # Gained affinity since it was seen locked: the lock is gone
            # (player via Leo 2026-12-04), told by the list, no panel opened.
            self._record.unlock(card.key)
            self.log_info(f"{LABEL}：「{card.costume}」{UNLOCKED_SAY}")
        work = plan.make_plan(cards, self._record, self._today, talks_left)
        unowned = [c.costume for c in cards if not c.owned]
        if unowned:
            # Leo 2026-10-28 「看到未擁有就不要點 純浪費時間」.
            self.log_info(f"{LABEL}：{unowned_note(unowned)}")
        self._probe = bool(self.config.get("_试跑只谈一次", False))
        self._probe_frames = 0
        self._keep_frames = self._probe or bool(self.config.get("_存每个画面", False))
        if self._keep_frames:
            self._keep_probe_frame("list", self.capture_frame())
        if self._probe:
            work = plan.Plan(work.finish, [], work.talks_left)
        self.info_set("服装数量", len(cards))
        self.info_set("待谈满", "、".join(c.costume for c in work.finish) or "-")
        self.info_set("今日剩余谈心次数", "-" if talks_left is None else talks_left)
        problems: list[str] = []
        no_panel: list[str] = []
        self._other_names: dict[str, str] = {}  # costume pressed -> name on its panel
        opened = 0
        self._talks = 0
        self._list_lost = False
        for card in work.finish:
            why = self._finish_costume(card)
            if why == TALK_UNFINISHED and not self._list_lost:
                self.log_info(f"{LABEL}：「{card.costume}」谈心没完成，再试一次。")
                why = self._finish_costume(card)
            if why == NO_PANEL:
                no_panel.append(card.costume)
            elif why:
                problems.append(f"{card.costume}：{why}")
            else:
                opened += 1
            if self._list_lost or (self._probe and self._talks):
                break
        left = talks_left
        # Below LV20, best talk first (plan.daily_order); a costume found
        # locked, or locked at 谈心记录 15/15, only now waits once behind the
        # costumes whose talk is worth more (player via Leo 2026-11-30).
        # A costume remembered locked whose panel is not seen yet this run may
        # have been unlocked by hand since (觉醒 / 潜力释放): it counts as
        # worth a full talk, so the still-locked ones wait until each of
        # them is opened, and an unlocked one gets the talk and is forgotten
        # as locked (Leo 2026-12-04 「剩下都是鎖起來的 那就一個一個點開 點開到
        # 可以消耗的 狀態有改變的 那就去消耗 同時解鎖」).  Which ones stay
        # locked is only kept in the record, never told (Leo 2026-12-04).
        self._looked_run: set[str] = set()
        pending = list(work.daily)
        waited: set[str] = set()
        while pending:
            if self._list_lost:
                # Every further costume would be looked for on another screen.
                self.log_info(f"{LABEL}：回不到服装列表，剩下的服装不再一个个找。")
                break
            if left is not None and left <= 0:
                break
            card = pending.pop(0)
            outcome = self._daily_talk(card, self._best_waiting(pending))
            if outcome == TALK_UNFINISHED and not self._list_lost:
                # Once more: the panel then tells whether today's talk went.
                self.log_info(f"{LABEL}：「{card.costume}」谈心没完成，再试一次。")
                outcome = self._daily_talk(card, self._best_waiting(pending))
                if outcome == "used":
                    outcome = "talked"  # the first try spent today's talk
            if outcome == NO_PANEL:
                no_panel.append(card.costume)
                continue
            if outcome == "talked":
                left = None if left is None else left - 1
            elif outcome == "locked":
                if card.key not in waited:
                    waited.add(card.key)
                    pending = plan.daily_order(pending + [card], self._record, self._looked_run)
                    self.log_info(f"{LABEL}：「{card.costume}」{self._locked_why(card)}，先谈别的服装。")
                    continue
            elif outcome not in ("used", "maxed"):
                problems.append(f"{card.costume}：{outcome}")
                continue
            opened += 1
        if no_panel:
            note = no_panel_note(no_panel, self._other_names)
            self.log_info(f"{LABEL}：{note}")
            if opened:
                run_report.add_skip_note(note)
            else:
                # Not one panel opened: the presses are what fails, not the costumes.
                problems.append(note)
        record.save(self._record)
        self._report_keys()
        if not self._go_home():
            return self._claim_fail("亲密度返回主页")
        if problems or self._list_lost:
            self._note_why("；".join(problems[:3]) or "从服装面板回不到亲密度列表")
            return self._claim_fail("谈心")
        return True

    def _go_home(self) -> bool:
        """Esc; the back arrow; then the usual way home (back moves, H, Esc)."""
        if self._key(BACK_KEY, after_sleep=1.0):
            home = self._wait_for_home_confirmation(f"{LABEL} Esc 返回主页", timeout=5.0)
            self._key_result(BACK_KEY, home)
            if home:
                return True
            self.log_info(f"{LABEL}：Esc 没回到主页，改点返回箭头。")
        if self._leave_to_home(LABEL, screen.LIST_TITLE):
            return True
        from src.tasks.recovery import recover_to_home

        self.log_info(f"{LABEL}：返回箭头没回到主页，改用通用回主页。")
        return bool(recover_to_home(self))

    # -- keys -------------------------------------------------------------------------

    def _key_usable(self, name: str) -> bool:
        worked, missed = self._keys.get(name, [0, 0])
        return bool(worked) or missed < KEY_GIVE_UP_MISSES

    def _key(self, name: str, after_sleep: float = 0.0) -> bool:
        """Press one of the keys tried before the mouse; False when it is
        dropped for this run or the game is not in front (nothing sent)."""
        if not hasattr(self, "_keys"):
            self._keys = {}
        if not self._key_usable(name):
            return False
        if not self._send_game_key(KEY_CODES[name], KEY_TAP_SECONDS):
            self.info_set("快捷键", f"{name} 未发送：游戏窗口不在最前面")
            self.log_warning(f"游戏窗口不在最前面，{name} 没有发送，改用鼠标。")
            return False
        self.info_set("快捷键", name)
        self.sleep(after_sleep)
        return True

    def _key_result(self, name: str, worked: bool, drop: bool = False) -> None:
        """What the key did; ``drop`` when it did harm (stop using it)."""
        counts = self._keys.setdefault(name, [0, 0])
        if worked:
            counts[0] += 1
            return
        counts[1] += 1
        if drop:
            counts[0] = 0
            counts[1] = max(counts[1], KEY_GIVE_UP_MISSES)
        if not self._key_usable(name):
            self.log_info(f"{LABEL}：{name} 键没有作用，这次改用鼠标。")

    def _report_keys(self) -> None:
        if not getattr(self, "_keys", None):
            return
        summary = "、".join(
            f"{name} {'有用' if worked else '没用'}（{worked} 次成功，{missed} 次没反应）"
            for name, (worked, missed) in self._keys.items()
        )
        self.info_set("快捷键结果", summary)
        self.log_info(f"{LABEL}：快捷键结果：{summary}")

    def _best_waiting(self, pending) -> int | None:
        """The worth (plan.tier) of the best talk still waiting; None: none.
        A remembered lock not seen on its panel this run counts as OPEN: the
        player may have lifted it by hand (Leo 2026-12-04)."""
        looked = getattr(self, "_looked_run", set())
        return min(
            (
                plan.OPEN if c.key not in looked else plan.tier(c.key, self._record)
                for c in pending
            ),
            default=None,
        )

    def _locked_why(self, card) -> str:
        if plan.tier(card.key, self._record) == plan.LOCKED_FULL:
            return "还没释放潜力而且谈心记录已满 15/15，谈了也没有收获"
        return "还没释放潜力，谈心只加谈心记录"

    # -- list page --------------------------------------------------------------------

    def _list_visible(self, frame) -> bool:
        if not self._title_visible(frame, screen.LIST_TITLE, LABEL):
            return False
        # The detail page keeps the 亲密度 title: the grid is told by its cards.
        boxes = self._reference_boxes(frame, screen.LIST_GRID_ROI, "亲密度列表")
        cards = screen.parse_cards(boxes)
        # Where each card is on the list just seen: the next press uses them.
        self._seen_cards = cards
        return bool(cards)

    def _open_list(self) -> bool:
        if ENTRY_KEY and self._wait_for_home_confirmation(f"{LABEL}入口前主页确认", timeout=3.0):
            self.info_set("当前阶段", f"打开{LABEL}（快捷键 {ENTRY_KEY}）")
            if self.tap_key(ENTRY_KEY, after_sleep=0.8) and self._wait_for_title(
                LABEL, screen.LIST_TITLE, timeout=4.0, quiet=True
            ):
                return True
            self.log_info(f"{LABEL}：快捷键 {ENTRY_KEY} 没打开亲密度，改用鼠标。")
        if self._open_page_from_home(LABEL, ENTRY_POINT, screen.LIST_TITLE):
            return True
        # Fallbacks (Leo 2026-10-21 「都要有備用方案 包含進卡帶這些」): the
        # 亲密度 label read on 主页 (the icon may have moved), then once more
        # from a fresh 主页.
        label = self._home_entry_label()
        if label is not None:
            self.log_info(f"{LABEL}：固定位置没打开，改点主页上读到的「亲密度」字。")
            self._click_reference(*label, after_sleep=0.8)  # 不用确认：下一行等标题
            if self._wait_for_title(LABEL, screen.LIST_TITLE, quiet=True):
                return True
        from src.tasks.recovery import recover_to_home

        self.log_info(f"{LABEL}：没进到亲密度，回主页再试一次。")
        if recover_to_home(self):
            return self._open_page_from_home(LABEL, ENTRY_POINT, screen.LIST_TITLE)
        return False

    def _home_entry_label(self) -> tuple[int, int] | None:
        """Where 主页 shows the word 亲密度 (reference px), the icon above it."""
        boxes = self._reference_boxes(self.capture_frame(), HOME_ENTRY_ROI, "主页亲密度入口")
        box = self._box_with(boxes, screen.LIST_TITLE)
        if box is None:
            return None
        return round(box.x + box.width / 2), round(box.y - HOME_ICON_ABOVE_LABEL)

    def _grid_cards(self) -> list:
        boxes = self._wait_boxes(
            screen.LIST_GRID_ROI,
            "亲密度列表",
            lambda found: bool(screen.parse_cards(found)),
            timeout=4.0,
            reference=True,
        )
        cards = screen.parse_cards(boxes)
        self._seen_cards = cards
        return cards

    def _read_list(self) -> tuple[list, int | None]:
        """Every card (scrolling while new ones show) and the talks left today."""
        read = self.look_again(self._remaining_read, "今日剩余谈心次数")
        talks_left = read[0] if read else None
        if talks_left is None:
            # Unread: each costume's own 1/1 still decides, so nothing is pressed blind.
            self.log_info(f"{LABEL}：没读到今日剩余谈心次数，改看每件服装的 1/1。")
        cards = self._grid_cards()
        # A card whose Lv line went unread on one frame is missing from that
        # read: a second read, the fuller one counts.
        again = self._grid_cards()
        if len(again) > len(cards):
            self.log_info(f"{LABEL}：第二次读列表多读到 {len(again) - len(cards)} 件。")
            cards, again = again, cards
        # 「未拥有」 read on either frame counts.
        unowned = {c.key for c in cards + again if not c.owned}
        cards = [replace(c, owned=False) if c.key in unowned else c for c in cards]
        self._scrolled = 0
        known = {c.key for c in cards}
        for _round in range(GRID_SCROLL_ROUNDS):
            if len(cards) < 3 * 13:  # three full rows fit; fewer never scroll
                break
            self.scroll_client(GRID_SCROLL_POINT, -1, count=5, interval=0.05, after_sleep=0.8)
            self._scrolled += 1
            more = [c for c in self._grid_cards() if c.key not in known]
            if not more:
                break
            known.update(c.key for c in more)
            cards += more
        self.info_set("服装列表", "、".join(f"{c.costume}Lv{c.level}" for c in cards)[:300])
        return cards, talks_left

    def _remaining_read(self) -> tuple[int] | None:
        """(talks left today,) — a tuple, so 0 counts as read."""
        boxes = self._roi_boxes(self.capture_frame(), screen.LIST_REMAINING_ROI, "剩余谈心次数")
        left = screen.read_remaining(self._boxes_text(boxes))
        return None if left is None else (left,)

    def _back_to_list(self) -> bool:
        """Esc, then the back arrow (3 tries), then 主页 and 亲密度 again.
        False: the list is nowhere (``_list_lost``), no costume can be opened."""
        self._list_lost = False
        arrow_tries = 3
        if self._key(BACK_KEY, after_sleep=1.0):
            back = self._poll(lambda: self._list_visible(self.capture_frame()), 3.0)
            if back:
                self._key_result(BACK_KEY, True)
                return True
            if self._wait_for_home_confirmation(f"{LABEL} Esc 后", timeout=1.5):
                # Esc left 亲密度 altogether: the arrow from now on.
                self.log_info(f"{LABEL}：Esc 退回了主页，重新打开亲密度，之后改点返回箭头。")
                self._key_result(BACK_KEY, False, drop=True)
                self._scrolled = 0
                if self._open_list():
                    return True
                arrow_tries = 0  # on 主页: the arrow is no way back
            else:
                self._key_result(BACK_KEY, False)
                self.log_info(f"{LABEL}：Esc 没回到列表，改点返回箭头。")
        for _attempt in range(arrow_tries):
            self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下一行看列表
            if self._poll(lambda: self._list_visible(self.capture_frame()), 4.0):
                return True
        from src.tasks.recovery import recover_to_home

        self.log_info(f"{LABEL}：没回到服装列表，回主页重新打开亲密度。")
        self._scrolled = 0
        if recover_to_home(self) and self._open_list():
            return self._list_visible(self.capture_frame()) or bool(self._grid_cards())
        self._note_why("从服装面板回不到亲密度列表")
        self._list_lost = True
        return False

    def _open_card(self, card) -> screen.Detail | str | None:
        """Press a card on the list (found again by name: the list may have
        moved) and read its detail panel; NO_PANEL when none shows and the
        list is back (a costume not owned, YES-BD2 #58)."""
        # The list was just read (back on it, or the first read): its card
        # positions are used at once.  Reading the whole grid again before
        # each costume cost ~2-3.5 s (Leo's 2K run 2026-12-04, 5 costumes).
        seen = getattr(self, "_seen_cards", None) or []
        self._seen_cards = None
        target = next((c for c in seen if c.key == card.key), None)
        from_seen = target is not None
        if target is None:
            target = next((c for c in self._grid_cards() if c.key == card.key), None)
        if target is None and not self._list_visible(self.capture_frame()):
            # Not on the list at all: looking for the card there would only
            # scroll another screen (YES-BD2 #208: 33 s for each of 16).
            self.log_info(f"{LABEL}：现在不在服装列表，先回列表再找「{card.costume}」。")
            if not self._back_to_list():
                return None
            target = next((c for c in self._grid_cards() if c.key == card.key), None)
        if target is None and self._scrolled:
            self.scroll_client(GRID_SCROLL_POINT, 1, count=5 * self._scrolled, interval=0.05)
            self._scrolled = 0
            target = next((c for c in self._grid_cards() if c.key == card.key), None)
        if target is None:
            for _round in range(GRID_SCROLL_ROUNDS):
                self.scroll_client(GRID_SCROLL_POINT, -1, count=5, interval=0.05, after_sleep=0.8)
                self._scrolled += 1
                target = next((c for c in self._grid_cards() if c.key == card.key), None)
                if target is not None:
                    break
        if target is None:
            self.log_info(f"{LABEL}：列表上找不到「{card.costume}」。")
            return None
        self.info_set("当前阶段", f"打开 {card.costume}（{card.character}）")
        detail = None
        self._other_panel = ""
        for attempt in range(2):
            self._click_reference(*target.press, after_sleep=1.0)  # 不用确认：下一行读面板
            if self._unowned_toast():
                # 「未拥有」 unread on the list, the game says it: no second press.
                self.log_info(f"{LABEL}：游戏提示还没拥有「{card.costume}」，跳过。")
                return NO_PANEL
            detail = self._settled_detail(card.key, f"{card.costume}详情")
            if detail:
                break
            on_list = self._list_visible(self.capture_frame())
            if from_seen and attempt == 0:
                # The position came from the list read before: find the card
                # again on a full read (back on the list first if another
                # costume opened) and press that.
                from_seen = False
                if not on_list and not self._back_to_list():
                    return None
                again = next((c for c in self._grid_cards() if c.key == card.key), None)
                if again is None:
                    break
                self.log_info(f"{LABEL}：「{card.costume}」没打开，重新读列表再点一次。")
                target = again
                continue
            if not on_list:
                break
            # Still on the list: the press was lost; once more.
            self.log_info(f"{LABEL}：点了「{card.costume}」还在列表，再点一次。")
        if not detail:
            self.log_info(f"{LABEL}：点了「{card.costume}」，没读到它的谈心面板。")
            if self._other_panel and hasattr(self, "_other_names"):
                self._other_names[card.costume] = self._other_panel
            # Back on the list: skip this one and go on with the others.
            return NO_PANEL if self._back_to_list() else None
        return self._read_new_story(card, detail)

    # -- 故事 (Leo 2026-12-03) ------------------------------------------------------

    def _read_new_story(self, card, detail: screen.Detail) -> screen.Detail | None:
        """The panel just opened shows the red ◆「!」 on its 故事 polaroid: watch
        the new episodes (skipped through), then read the panel again.  Only
        here, on a costume the talk opens anyway (Leo 「觸發時間只有打開該角色有
        剛好看到筆記處有紅色驚嘆號 就把他解掉」).  A story that will not play is
        told and left for another day; it never fails the talk."""
        if not story.card_badge(self.capture_frame()):
            return detail
        self.log_info(f"{LABEL}：「{card.costume}」的故事有红色惊叹号（有新的一集），先看掉。")
        watched = 0
        why = ""
        for _episode in range(story.MAX_EPISODES):
            why = self._watch_one_story(card)
            if why:
                break
            watched += 1
            if not story.card_badge(self.capture_frame()):
                break
        if watched:
            self.log_info(f"{LABEL}：「{card.costume}」的新故事看了 {watched} 集。")
            self.info_add("看故事集数", watched)
        if why:
            note = f"「{card.costume}」的新故事没看成（{why}），下次打开再看。"
            self.log_info(f"{LABEL}：{note}")
            self._save_flow_diagnostic("affinity_story_unread")
            run_report.add_skip_note(note)
        if not self._back_to_panel(card):
            return None
        return self._settled_detail(card.key, f"{card.costume}详情") or detail

    def _story_after_talk(self, card, level_before: int, after) -> screen.Detail | None:
        """The panel again after a talk: the talk's level up opens the next
        episode (「达成亲密度等级N即开放」) and its red ◆「!」 shows right then,
        on the panel the talk is on anyway (Leo's 4K clone 2026-12-08: 印鉴掠夺者
        LV9→10 and 奇迹圣诞 LV6→7 talked, the badge left for the next day,
        「談心完後沒有點畫面右上方的故事」).  Looked at once on every panel
        after a talk; after a level up the badge gets a moment to come."""
        if after is None:
            # The panel's numbers were not read twice the same: the badge is
            # still looked at, on the panel the talk left.
            after = self._read_detail(card.key)
            if after is None:
                return None
        if after.level > level_before:
            self._poll(lambda: story.card_badge(self.capture_frame()), story.AFTER_LEVEL_UP_SECONDS)
        return self._read_new_story(card, after)

    def _watch_one_story(self, card) -> str:
        """Open the 故事 popup, play the badged episode, skip it, back on the
        popup and Esc to the panel.  "" when done, else why not."""
        name = card.costume
        self.info_set("当前阶段", f"{name}：看新故事")
        if not self.press_and_confirm(
            f"{name}故事卡片",
            lambda: self._click_reference(*story.STORY_CARD_POINT, after_sleep=1.0),  # 不用确认：press_and_confirm 内
            self._story_popup_open,
            still_before=lambda: not self._story_popup_open(),
        ):
            return "故事窗口没打开"
        frame = self.capture_frame()
        badges = story.popup_badges(frame)
        if not badges:
            self._leave_story_popup()
            return "故事窗口里没看到有红色惊叹号的一集"
        boxes = self._reference_boxes(frame, story.POPUP_BADGE_ROI, "故事列表")
        point = story.play_point(badges[0], boxes)
        self.log_info(f"{LABEL}：「{name}」按新的一集的播放 {point}。")
        if not self.press_and_confirm(
            f"{name}故事播放",
            lambda: self._click_reference(*point, after_sleep=1.0),  # 不用确认：press_and_confirm 内
            lambda: not self._story_popup_open(),
            still_before=self._story_popup_open,
            timeout=story.STORY_START_SECONDS,
        ):
            self._leave_story_popup()
            return "按了播放没开始"
        if not self._skip_story(name):
            return "故事没跳过、没回到故事窗口"
        self._leave_story_popup()
        return ""

    def _skip_story(self, name: str) -> bool:
        """F2 (else its button) → 「跳过对话」 → Enter (else 确认) → back on the
        故事 popup; a reward overlay on the way is closed."""
        asked_at = None  # when F2 or the skip button was last tried
        asks = 0
        started = monotonic()
        while monotonic() - started < story.STORY_END_SECONDS:  # 自己等：每轮看故事窗口、跳过框、奖励，各自处理
            frame = self.capture_frame()
            if self._close_story_reward(frame):
                continue
            if self._story_popup_open(frame):
                return True
            confirm = self._skip_dialog(frame)
            if confirm is not None:
                if self._send_game_key(KEY_CODES["Enter"], KEY_TAP_SECONDS) and self._poll(
                    lambda: self._skip_dialog() is None, 2.0
                ):
                    continue
                self.log_info(f"{LABEL}：「{name}」Enter 没按掉跳过框，改点确认。")
                self._click_reference(  # 不用确认：下一轮看跳过框还在不在
                    round(confirm.x + confirm.width / 2),
                    round(confirm.y + confirm.height / 2),
                    after_sleep=1.0,
                )
                continue
            boxes = self._roi_boxes(frame, None, "故事画面")
            if self._close_reward(frame, boxes, self._boxes_text(boxes)):
                continue
            if asked_at is not None and monotonic() - asked_at < story.SKIP_DIALOG_SECONDS:
                self.sleep(0.4)
                continue
            # The story itself (Esc does nothing there): F2, then its button.
            if asks % 2 == 0 and self._send_game_key(KEY_CODES[SKIP_KEY], KEY_TAP_SECONDS):
                self.log_info(f"{LABEL}：「{name}」故事播放中，按 {SKIP_KEY} 跳过。")
            else:
                self.log_info(f"{LABEL}：「{name}」点右上的跳过。")
                self._click_reference(*story.SKIP_BUTTON_POINT, after_sleep=0.4)  # 不用确认：下一轮看跳过框
            asks += 1
            asked_at = monotonic()
        self._save_flow_diagnostic("affinity_story_skip")
        return False

    def _close_story_reward(self, frame=None) -> bool:
        """The first-watch 「REWARD」 banner over the 故事 popup (钻石 80, 4K
        clone 2026-12-04): Esc closes it (live), a tap on its line when Esc
        did nothing.  True when one was up."""
        frame = self.capture_frame() if frame is None else frame
        line = self._story_reward(frame)
        if line is None:
            return False
        self._save_reward_picture(frame)
        self.log_info(f"{LABEL}：关闭看故事的奖励弹窗。")
        self.tap_escape(after_sleep=1.0)
        if self._poll(lambda: self._story_reward(self.capture_frame()) is None, 2.0):
            return True
        word = self._box_with(line, story.REWARD_LINE_WORDS)
        point = story.REWARD_LINE_POINT
        if word is not None:
            point = (round(word.x + word.width / 2), round(word.y + word.height / 2))
        self._click_reference(*point, after_sleep=1.0)  # 不用确认：调用处循环，还在下一轮再关
        return True

    def _story_reward(self, frame) -> list | None:
        """The reward banner's bottom-line boxes when it is up, else None."""
        if frame is None:
            return None
        title = self._reference_boxes(frame, story.REWARD_ROI, "故事奖励")
        line = self._reference_boxes(frame, story.REWARD_LINE_ROI, "故事奖励说明")
        if not story.is_reward(self._boxes_text(title), self._boxes_text(line)):
            return None
        return line

    def _story_popup_open(self, frame=None) -> bool:
        frame = self.capture_frame() if frame is None else frame
        if frame is None:
            return False
        boxes = self._reference_boxes(frame, story.STORY_TITLE_ROI, "故事窗口")
        return story.is_story_title(self._boxes_text(boxes))

    def _skip_dialog(self, frame=None):
        """The 确认 of the 「跳过对话」 box, or None."""
        frame = self.capture_frame() if frame is None else frame
        if frame is None:
            return None
        boxes = self._reference_boxes(frame, story.SKIP_DIALOG_ROI, "跳过对话框")
        if not story.is_skip_dialog(self._boxes_text(boxes)):
            return None
        return self._box_with(boxes, (CONFIRM_TEXT,)) or SimpleNamespace(
            name=CONFIRM_TEXT, x=story.SKIP_CONFIRM_POINT[0] - 1, y=story.SKIP_CONFIRM_POINT[1] - 1,
            width=2, height=2,
        )

    def _leave_story_popup(self) -> None:
        """Esc from the 故事 popup (the panel shows again); its ✕ when Esc did nothing."""
        self._close_story_reward()  # a reward still on top would take the Esc
        if not self._story_popup_open():
            return
        self.tap_escape(after_sleep=1.0)
        if self._poll(lambda: not self._story_popup_open(), 2.0):
            return
        self._click_reference(*story.STORY_CLOSE_POINT, after_sleep=1.0)  # 不用确认：之后读面板

    def _back_to_panel(self, card) -> bool:
        """The costume's panel again after the story (Esc once more when a
        popup is still up)."""
        for _attempt in range(3):
            if self._poll(lambda: self._read_detail(card.key) is not None, 3.0):
                return True
            if self._story_popup_open():
                self._leave_story_popup()
            elif self._list_visible(self.capture_frame()):
                # Esc went one step too far: open the card again.
                target = next((c for c in self._grid_cards() if c.key == card.key), None)
                if target is None:
                    break
                self._click_reference(*target.press, after_sleep=1.0)  # 不用确认：下一轮读面板
            else:
                self.tap_escape(after_sleep=1.0)
        self.log_info(f"{LABEL}：看完故事没回到「{card.costume}」的面板。")
        return False

    def _unowned_toast(self) -> bool:
        """The game's 「未拥有穿戴该服装的角色…」 after a press, still on the list."""
        boxes = self._roi_boxes(self.capture_frame(), screen.UNOWNED_TOAST_ROI, "未拥有提示")
        return screen.unowned_toast(self._boxes_text(boxes))

    # -- detail page --------------------------------------------------------------------

    def _read_detail(self, expected_key: str | None = None, frame=None) -> screen.Detail | None:
        frame = self.capture_frame() if frame is None else frame
        # The 谈心 button first: on a talk screen the header box holds only
        # the F1/F2/F3 badges, which cost an empty read and its 2x/3x rereads
        # on every look (4K clone 2026-10-21); the panel itself reads at once.
        button = self._boxes_text(self._roi_boxes(frame, screen.DETAIL_TALK_BUTTON_ROI, "谈心按钮"))
        if keyword_match_count(button, screen.TALK_WORD) < 1:
            return None
        header = self._reference_boxes(frame, screen.DETAIL_HEADER_ROI, "谈心面板")
        detail = screen.parse_detail(header, button)
        if detail.level is None or detail.record is None:
            return None
        if detail.record[1] != screen.RECORD_FULL or detail.record[0] > screen.RECORD_FULL:
            return None  # 谈心记录 is n/15: anything else is a misread
        if expected_key and not screen.same_costume(detail, expected_key):
            self.log_info(f"{LABEL}：打开的是「{detail.key}」，不是「{expected_key}」。")
            self._other_panel = detail.costume or detail.character
            return None
        self.info_set(
            "谈心面板",
            f"{detail.costume} Lv{detail.level} 记录{detail.record[0]}/{detail.record[1]}"
            + ("" if detail.daily is None else f" 今日{detail.daily}/1")
            + (" 未释放潜力" if detail.locked else ""),
        )
        return detail

    def _settled_detail(self, key: str, label: str) -> screen.Detail | None:
        """The panel read on two frames that agree on its numbers (Lv, 谈心记录,
        today's talk): one misread 15/15 would retire a costume for good, a
        misread 1/1 would press 谈心 with no talk left.  A third read breaks
        a disagreement; still none: nothing is trusted (None)."""
        first = self.look_again(lambda: self._read_detail(key), label)
        if first is None:
            return None
        for _attempt in range(2):
            self.sleep(DETAIL_CONFIRM_SECONDS)
            again = self._read_detail(key)
            if again is not None and _numbers(again) == _numbers(first):
                return again
            if again is not None:
                first = again
        self.log_info(f"{LABEL}：{label}的数字两次读得不一样，不采用。")
        return None

    def _finish_costume(self, card) -> str:
        """Talk a LV20 costume up to 15/15; "" when full (remembered)."""
        detail = self._open_card(card)
        if detail is None or detail == NO_PANEL:
            return detail or "没打开"
        talks = 0
        stalls = 0
        if getattr(self, "_keep_frames", False):
            self._keep_probe_frame(f"detail_{card.costume}", self.capture_frame())
        talk_limit = 1 if getattr(self, "_probe", False) else FINISH_MAX_TALKS
        while detail.record[0] < screen.RECORD_FULL and talks < talk_limit:
            before = detail.record[0]
            if not self._talk_once(card, first_answer=True):
                self._back_to_list()
                return TALK_UNFINISHED
            talks += 1
            self._talks = getattr(self, "_talks", 0) + 1
            detail = self._settled_detail(card.key, "谈心后面板") or detail
            if detail.record[0] <= before:
                stalls += 1
                if stalls >= 2:
                    self._back_to_list()
                    return f"谈了两次，谈心记录还是 {detail.record[0]}/15"
        if talks:
            detail = self._story_after_talk(card, detail.level, detail) or detail
        if detail.level >= screen.MAX_LEVEL and detail.record[0] >= screen.RECORD_FULL:
            self._record.done.add(card.key)
            record.save(self._record)
            self.log_info(f"{LABEL}：「{card.costume}」已谈满 15/15，记下来以后不再打开。")
        self.info_add("谈心次数", talks)
        self._back_to_list()
        return ""

    def _daily_talk(self, card, best_waiting: int | None = None) -> str:
        """One talk on a costume below LV20: talked / used / locked / maxed / why.

        ``best_waiting`` is the worth (plan.tier) of the best costume still
        waiting: a locked costume whose talk is worth less is not talked
        now ("locked"), it waits behind it."""
        detail = self._open_card(card)
        if detail is None or detail == NO_PANEL:
            return detail or "没打开"
        if getattr(self, "_keep_frames", False):
            self._keep_probe_frame(f"detail_{card.costume}", self.capture_frame())
        if detail.level >= screen.MAX_LEVEL:
            # Reached LV20 since the list was read: finished another day.
            self._record.unlock(card.key)
            self._back_to_list()
            return "maxed"
        self._remember_lock(card, detail)
        if detail.daily == 0:
            self._record.mark_talked(card.key, self._today)
            self._back_to_list()
            return "used"
        if (
            detail.locked
            and best_waiting is not None
            and plan.tier(card.key, self._record) > best_waiting
        ):
            self._back_to_list()
            return "locked"
        before = detail.record[0]
        if not self._talk_once(card, first_answer=False):
            self._back_to_list()
            return TALK_UNFINISHED
        self._record.mark_talked(card.key, self._today)
        record.save(self._record)
        after = self._settled_detail(card.key, "谈心后面板")
        if after:
            self._record.records[card.key] = after.record[0]
        if after and after.record[0] <= before and after.daily != 0:
            self.log_info(f"{LABEL}：「{card.costume}」谈完记录没变。")
        self._story_after_talk(card, detail.level, after)
        self.info_add("谈心次数", 1)
        self._back_to_list()
        return "talked"

    def _remember_lock(self, card, detail) -> None:
        """Keep what the panel shows: the panel wins over the record (a
        lock can be lifted by hand at any time: 觉醒 at LV10, 潜力释放 at LV15)."""
        if detail.locked:
            self._record.locked.add(card.key)
            self._record.locked_level[card.key] = detail.level
        elif card.key in self._record.locked:
            self._record.unlock(card.key)
            self.log_info(f"{LABEL}：「{card.costume}」{UNLOCKED_SAY}")
        self._record.records[card.key] = detail.record[0]
        if hasattr(self, "_looked_run"):
            self._looked_run.add(card.key)

    # -- one talk ------------------------------------------------------------------------

    def _press_talk(self, card) -> bool:  # 会补点：快捷键没反应改按钮，再按确认
        """谈心 by its key first, then the button, then 确认 on the dialog it
        opens (「将与 X 进行谈心」, 取消 / 确认; 2K clone 2026-10-21); True
        once the talk has started (the panel left)."""

        def started() -> bool:
            return self._talk_dialog() is not None or self._read_detail() is None

        pressed = False
        if TALK_KEY and self.tap_key(TALK_KEY, after_sleep=0.8):
            pressed = self._poll(started, 2.0)
            if not pressed:
                self.log_info(f"{LABEL}：快捷键 {TALK_KEY} 没开始谈心，改用鼠标。")
        if not pressed:
            self.info_set("当前阶段", f"{card.costume}：按谈心")

            def press() -> None:
                # The 谈心 word read on the button; its usual place when unread.
                boxes = self._reference_boxes(
                    self.capture_frame(), screen.DETAIL_TALK_BUTTON_ROI, "谈心按钮"
                )
                word = self._box_with(boxes, screen.TALK_WORD)
                if word is not None:
                    point = (round(word.x + word.width / 2), round(word.y + word.height / 2))
                else:
                    point = screen.DETAIL_TALK_BUTTON_POINT
                self._click_reference(*point, after_sleep=0.8)  # 不用确认：press_and_confirm 内

            pressed = bool(
                self.press_and_confirm(
                    f"{card.costume}谈心", press, started, still_before=lambda: not started()
                )
            )
        if not pressed:
            return False
        return self._confirm_talk(card)

    def _talk_dialog(self, frame=None):
        """The 确认 box of the 「进行谈心」 dialog, or None when it is not up."""
        frame = self.capture_frame() if frame is None else frame
        boxes = self._reference_boxes(frame, screen.TALK_DIALOG_ROI, "谈心确认框")
        text = normalize_ocr_text(self._boxes_text(boxes))
        confirm = self._box_with(boxes, (CONFIRM_TEXT,))
        if confirm is None:
            return None
        if "进行谈心" in text or "谈心记录" in text or self._box_with(boxes, ("取消",)):
            return confirm
        return None

    def _confirm_talk(self, card) -> bool:
        """CONFIRM_KEY when set, then 确认 (read, else its place) until the
        dialog and panel are gone."""
        if (
            CONFIRM_KEY
            and self._talk_dialog() is not None
            and self._key(CONFIRM_KEY, after_sleep=1.0)
        ):
            if self._talk_dialog() is None:
                if self._read_detail() is None:
                    self._key_result(CONFIRM_KEY, True)
                    return True
                # Enter closed the dialog without a talk (it is 取消): press
                # 谈心 again, this time clicking 确认.
                self.log_info(f"{LABEL}：Enter 关掉了确认框却没开始谈心，改点确认。")
                self._key_result(CONFIRM_KEY, False, drop=True)
                return self._press_talk(card)
            self._key_result(CONFIRM_KEY, False)
            self.log_info(f"{LABEL}：Enter 没按掉确认框，改点确认。")

        def dialog_up() -> bool:
            return self._talk_dialog() is not None

        def talk_open() -> bool:
            return not dialog_up() and self._read_detail() is None

        presses = 0

        def press() -> None:
            nonlocal presses
            presses += 1
            confirm = self._talk_dialog()
            if confirm is None and presses > 1:
                return  # gone since it was looked at: the talk is on its way
            self.info_set("当前阶段", f"{card.costume}：确认谈心")
            point = screen.TALK_DIALOG_CONFIRM_POINT
            if confirm is not None and presses < 3:
                point = (round(confirm.x + confirm.width / 2), round(confirm.y + confirm.height / 2))
            elif presses >= 3:
                self.log_info(f"{LABEL}：确认没按到，改点确认的固定位置。")
            self._click_reference(*point, after_sleep=1.0)  # 不用确认：press_and_confirm 内

        self._poll(lambda: dialog_up() or self._read_detail() is None, 2.0)
        if dialog_up():
            self.press_and_confirm(
                f"{card.costume}确认谈心", press, talk_open, still_before=dialog_up, retries=2
            )
        if talk_open() or (not dialog_up() and self._wait_talk_open(card, talk_open)):
            return True
        if dialog_up():
            self._talk_why = "谈心的确认框按了确认也没关掉"
            self.log_info(f"{LABEL}：「{card.costume}」谈心确认框没按掉。")
            self._save_flow_diagnostic("affinity_talk_confirm_failed")
            self.tap_escape(after_sleep=1.0)
        else:
            self._talk_why = f"确认谈心后等了 {PATIENCE_SECONDS:.0f} 秒以上，谈心画面还没打开"
            self.log_info(f"{LABEL}：「{card.costume}」{self._talk_why}。")
            self._save_flow_diagnostic("affinity_talk_not_open")
        return False

    def _wait_talk_open(self, card, talk_open) -> bool:
        """确认 was taken (its dialog is gone) and the panel still shows: the
        game is getting the talk.  YES-BD2 #208: it came more than 2 s later,
        two evenings in a row, and was left for 「没有反应」 with the talk
        opening behind it.  Its server ring's time does not count (the clock)."""
        self.log_info(f"{LABEL}：「{card.costume}」确认框关了，谈心画面还没出来，等它打开。")
        since = monotonic()
        with resting(self):
            opened = self._poll(talk_open, PATIENCE_SECONDS)
        if opened:
            self.log_info(f"{LABEL}：「{card.costume}」又等了 {monotonic() - since:.0f} 秒，谈心打开了。")
        return opened

    def _poll(self, check, seconds: float) -> bool:
        end_at = monotonic() + seconds
        while True:
            if check():
                return True
            if monotonic() >= end_at:
                return False
            self.sleep(0.3)

    def _talk_once(self, card, first_answer: bool) -> bool:
        """Press 谈心, tap through the lines, answer, and settle back on the panel."""
        self._talk_why = "按了谈心没有反应"
        if not self._press_talk(card):
            self._note_why(f"「{card.costume}」{self._talk_why}")
            return False
        talked = answers.find_costume(card.costume, card.character)
        bank_costume = None if first_answer else talked
        known = answers.short_answers(talked)
        fallback_step = 0  # unread answer screen remedies done (key 1, the read line)
        answered = False
        answered_at = 0.0
        answered_by_key: str | None = None
        advance = [k for k in ADVANCE_KEYS if self._key_usable(k)]
        current = advance.pop(0) if advance else None  # the key moving the talk on
        presses = taps = 0  # key presses since the screen last moved / mouse taps
        started = monotonic()
        last_thumb, same_since = None, monotonic()
        while monotonic() - started < TALK_MAX_SECONDS:
            frame = self.capture_frame()
            if getattr(self, "_keep_frames", False):
                self._keep_probe_frame(f"talk_{card.costume}", frame)
            boxes = self._roi_boxes(frame, None, "谈心画面")
            text = self._boxes_text(boxes)
            if self._close_reward(frame, boxes, text):
                same_since = monotonic()
                continue
            if self._read_detail(frame=frame) is not None:
                if not answered:
                    self.log_info(f"{LABEL}：「{card.costume}」回到面板，没看到选项。")
                if answered_by_key:
                    self._key_result(answered_by_key, True)
                if current and not taps:
                    if current == SKIP_KEY and not answered:
                        # Skipped past the answers: never again this run.
                        self.log_info(f"{LABEL}：{SKIP_KEY} 跳过了选项，之后不用它。")
                        self._key_result(SKIP_KEY, False, drop=True)
                    else:
                        self._key_result(current, True)
                return True
            thumb = self._region_thumbs(frame, ((0, 0, 1920, 1080),))
            stood = last_thumb is not None and not self._thumbs_changed(last_thumb, thumb)
            if (
                not answered
                and fallback_step < 2
                and (
                    (stood and monotonic() - same_since >= STUCK_SECONDS)
                    or monotonic() - started
                    >= CHOICE_KEY_FALLBACK_SECONDS + STUCK_SECONDS * fallback_step
                )
            ):
                # Maybe answer buttons that were not read (Esc and H do nothing
                # there): the first answer's key, then the one line read there.
                fallback_step += 1
                if fallback_step == 1:
                    self._save_flow_diagnostic("affinity_talk_choice_unread")
                if fallback_step == 1 and CHOICE_KEYS and self._key(CHOICE_KEYS[0], after_sleep=1.0):
                    self.log_info(
                        f"{LABEL}：「{card.costume}」一直没认出选项，按 {CHOICE_KEYS[0]} 选第一个。"
                    )
                else:
                    fallback_step = 2
                    line = self._lone_choice(frame, known)
                    if line is not None:
                        self.log_info(
                            f"{LABEL}：「{card.costume}」只认出一个选项「{line.name}」，点它。"
                        )
                        self._click_reference(  # 不用确认：之后看面板
                            round(line.x + line.width / 2),
                            round(line.y + line.height / 2),
                            after_sleep=1.0,
                        )
                same_since = monotonic()
                continue
            if stood:
                if monotonic() - same_since >= STUCK_SECONDS:
                    self.log_info(f"{LABEL}：谈心画面 {STUCK_SECONDS:.0f} 秒没变化，按 Esc。")
                    self._save_flow_diagnostic("affinity_talk_stuck")
                    self.tap_escape(after_sleep=1.0)
                    same_since = monotonic()
            else:
                last_thumb, same_since = thumb, monotonic()
                presses = 0
            if keyword_match_count(text, SKIP_WORD) >= 1 and self._box_with(boxes, (CONFIRM_TEXT,)):
                # A 「跳过」 question after F2: 确认.
                self.log_info(f"{LABEL}：跳过要确认，按确认。")
                self._click_box(self._box_with(boxes, (CONFIRM_TEXT,)), after_sleep=0.8)  # 不用确认：循环里还在就再按
                continue
            choices = self._choices(frame, known)
            retry = False
            if answered and (monotonic() - answered_at < CHOICE_RETRY_SECONDS or len(choices) < 2):
                choices = []
            elif answered:
                retry = True
                self.log_info(f"{LABEL}：「{card.costume}」选完选项还在，再选一次。")
                if answered_by_key:
                    self._key_result(answered_by_key, False)
                    answered_by_key = None
            if len(choices) >= 2:
                pick = (
                    answers.Pick(0, False, "LV20 直接选第一个")
                    if first_answer
                    else answers.pick_answer([as_read(c) for c in choices], bank_costume, " ".join(as_read(b) for b in boxes))
                )
                chosen = choices[pick.index]
                self.info_set("谈心选项", " / ".join(c.name for c in choices))
                self.log_info(f"{LABEL}：「{card.costume}」选「{chosen.name}」（{pick.why}）。")
                key = CHOICE_KEYS[pick.index] if pick.index < len(CHOICE_KEYS) else None
                if not retry and key and self._key(key, after_sleep=1.0):
                    answered_by_key = key
                else:
                    self._click_reference(  # 不用确认：选项还在会再选
                        round(chosen.x + chosen.width / 2),
                        round(chosen.y + chosen.height / 2),
                        after_sleep=1.0,
                    )
                answered, answered_at = True, monotonic()
                continue
            self.info_set("谈心画面 OCR", text[:120] or "-")
            if current and presses and monotonic() - same_since >= ADVANCE_KEY_SECONDS:
                # The key pressed and nothing moved: the next way for this talk.
                nxt = advance.pop(0) if advance else None
                self.log_info(
                    f"{LABEL}：{current} {ADVANCE_KEY_SECONDS:.0f} 秒没让对话往下，"
                    f"改{'按 ' + nxt if nxt else '点画面'}。"
                )
                self._key_result(current, False)
                current, presses = nxt, 0
                same_since = monotonic()
            if current and self._key(current, after_sleep=TALK_TAP_INTERVAL):
                presses += 1
            else:
                taps += 1
                self._click_reference(
                    *TALK_ADVANCE_POINT, after_sleep=TALK_TAP_INTERVAL
                )  # 不用确认：每轮看画面
        self._note_why(f"「{card.costume}」谈心 {TALK_MAX_SECONDS:.0f} 秒没回到面板")
        self._save_flow_diagnostic("affinity_talk_timeout")
        return False

    def _close_reward(self, frame, boxes: list, text: str) -> bool:
        """The 15/15 diamond reward (like the mail's): its 点击画面 line, or
        确认 under a reward title.  True when something was pressed."""
        press = self._box_with(boxes, OVERLAY_DISMISS_KEYWORDS)
        if press is None and keyword_match_count(text, REWARD_DIALOG_TITLES) >= 1:
            press = self._box_with(boxes, (CONFIRM_TEXT,))
        if press is None:
            return False
        self._save_reward_picture(frame)
        self.log_info(f"{LABEL}：关闭奖励弹窗（{getattr(press, 'name', '')}）。")
        self._click_box(press, after_sleep=0.8)  # 不用确认：调用处循环，弹窗还在下一轮再关
        return True

    def _keep_probe_frame(self, name: str, frame) -> None:
        """Test runs: each new screen, numbered, as a small jpg
        (probe_outputs/affinity_probe_*); the same screen again is not kept."""
        if frame is None or getattr(self, "_probe_frames", 0) >= PROBE_MAX_FRAMES:
            return
        thumb = self._region_thumbs(frame, ((0, 0, 1920, 1080),))
        last = getattr(self, "_probe_thumb", None)
        if last is not None and not self._thumbs_changed(last, thumb):
            return
        self._probe_thumb = thumb
        self._probe_frames = getattr(self, "_probe_frames", 0) + 1
        try:
            PROBE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            small = cv2.resize(frame[:, :, :3], (1600, 900), interpolation=cv2.INTER_AREA)
            path = PROBE_OUTPUT_DIR / f"affinity_probe_{self._probe_frames:04d}_{name}.jpg"
            ok, data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok:
                path.write_bytes(data.tobytes())
        except (OSError, cv2.error):
            pass

    def _lone_choice(self, frame, known: frozenset = frozenset()):
        """The one answer-like line on the buttons' column when two were not
        read (「山莓」 missed, 「葡萄。」 read): pressing it ends the question."""
        lines = [
            b
            for b in self._reference_boxes(frame, CHOICE_ROI, "谈心选项")
            if choice_line(b, known)
            and abs(float(b.x) + float(b.width) / 2 - CHOICE_SHORT_CENTRE) <= CHOICE_COLUMN_SLACK
        ]
        return lines[0] if len(lines) == 1 else None

    def _choices(self, frame, known: frozenset = frozenset()) -> list:
        """The answer buttons: two or more lines stacked in one column in
        CHOICE_ROI (reference boxes, top first).  ``known``: the talked
        costume's short answers (answers.short_answers)."""
        boxes = [
            b for b in self._reference_boxes(frame, CHOICE_ROI, "谈心选项") if choice_line(b, known)
        ]
        return stacked_choices(boxes)


def _numbers(detail: screen.Detail) -> tuple:
    return detail.level, detail.record, detail.daily, detail.locked


def as_read(box) -> str:
    """An answer or line as the game shows it: on the English client the word
    table rewrites single names inside a sentence, the bank has it whole."""
    return str(getattr(box, "game_raw", "") or getattr(box, "name", "") or "")


def choice_line(box, known: frozenset = frozenset()) -> bool:
    """A line that can be an answer: long enough, or short but centred and
    ending like a sentence or one of the talked costume's ``known`` answers."""
    chars = len(normalize_ocr_text(box.name))
    if chars >= CHOICE_MIN_CHARS:
        return True
    raw = str(box.name).strip()
    centre = float(box.x) + float(box.width) / 2
    if chars < 1 or abs(centre - CHOICE_SHORT_CENTRE) > CHOICE_SHORT_SLACK:
        return False
    return raw[-1:] in CHOICE_SENTENCE_ENDS or answers.normalize(raw) in known


def stacked_choices(boxes: list) -> list:
    """Lines centred in one column, one below the other at a button's spacing."""
    boxes = sorted(boxes, key=lambda b: float(b.y))
    best: list = []
    for anchor in boxes:
        centre = float(anchor.x) + float(anchor.width) / 2
        column = [anchor]
        for other in boxes:
            if other is anchor or float(other.y) <= float(column[-1].y):
                continue
            gap = float(other.y) - float(column[-1].y)
            other_centre = float(other.x) + float(other.width) / 2
            if (
                abs(other_centre - centre) <= CHOICE_COLUMN_SLACK
                and CHOICE_GAP[0] <= gap <= CHOICE_GAP[1]
            ):
                column.append(other)
        if len(column) > len(best):
            best = column
    return best if len(best) >= 2 else []
