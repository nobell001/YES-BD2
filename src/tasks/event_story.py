"""活动每日战斗: watch the 活动 page's new 剧情 first (Leo 2027-01-01).

「開發一下活動頁面如果有劇情 就把他點完 模式有點像好感度的」, 「是否自動過劇情開關
就加在活動每日裡面」, 「預設打開」: on the event page the run opens anyway, when the
「剧情」 button carries the game's red ◆「!」, its episodes are played and skipped
one after the other (an episode opens when the one before is watched), each
first watch paying event currency and 钻石.  Then the battles as usual.

Event page (Leo's 4K 简中, 2027-01-01, places at 1080p): 「剧情」 (490,958) is the
button left of 普通战斗 (678,958) / 挑战战斗 (865,958), its badge at (521,816).
剧情 page: 「剧情」 top left; one row an episode, 112 px apart from y 175.
Watched: reward ✓ and two icons.  Ready: a white 「▶ 查看」 (1682,286) with the
badge 44 px above it at (1765,242).  Locked: 「完成先前剧情后解锁」 and a dark
「查看」.  繁中 (2K clone, same day): 「故事」 for 「剧情」, 「完成前一個故事後開啟」,
everything else in the same places.  So the row to play is told by its badge, or by a lit 「查看」.

Whatever does not work out never stops the event battles: it is told, with a
picture, and the battles go on.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

from src.tasks import run_report, story_skip
from src.tasks.claim_page import BACK_BUTTON_POINT, PAGE_TITLE_ROI, find_red_badges
from src.tasks.story_reward import StoryRewardMixin
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import CHANGED_LOAD_SECONDS, is_loading_dark

LABEL = "活动每日战斗"

STORY_ON_KEY = "自动过剧情"
STORY_ON_TEXT = (
    "活动页的「剧情」有红色惊叹号时，先把能看的剧情一集一集跳过看完（拿首次奖励），再去战斗。"
)

# -- the event page -------------------------------------------------------------
STORY_NAMES = ("剧情", "故事")
# The badge above the button's name: x beside its middle, y above it.  Events
# draw the buttons at different heights (names at y 958 and 997 so far).
HUB_BADGE_X = (-90, 90)
HUB_BADGE_Y = (-250, -25)
HUB_LOOK_SECONDS = 1.0
# -- the 剧情 page ----------------------------------------------------------------
TITLE_EXTRA = re.compile(r"[^\w]|[?？]")
ROWS_ROI = (740, 100, 1060, 850)
PLAY_BADGE_ROI = (1560, 100, 240, 850)
PLAY_COLUMN_X = (1560, 1770)
PLAY_WORDS = ("查看", "播放")
PLAY_X = 1682
PLAY_BELOW_BADGE = 44
ROW_HALF = 56  # half the distance between two rows
EPISODE_PATTERN = re.compile(r"episode\W*(\d+)", re.IGNORECASE)
# More rows than the panel shows at once: look further down as well.
ROWS_SHOWN = 7
LIST_SCROLL_POINT = (1000 / 1920, 560 / 1080)
LIST_SCROLL_NOTCHES = 3
LIST_SCROLLS = 6
LIST_SETTLE_SECONDS = 1.5
# A badge or the next row's 「查看」 fades in a moment after the page.
FIRST_ROW_SECONDS = 4.0
NEXT_ROW_SECONDS = 3.0
STORY_START_SECONDS = 8.0
MAX_EPISODES = 30
# Stories left and rewards closed for one episode: 1 of each live (2K
# 2027-01-01).  Every one starts the wait for the list over, so a reward that
# will not close must not go round for good.
SKIP_STEPS = 8
# The first-watch reward comes about 1 s after the list is back (亲密度, 4K).
REWARD_SECONDS = 3.0
BACK_PRESSES = 3
BACK_SECONDS = 5.0


def hub_story_button(frame, boxes: list, modes: list) -> tuple[int, int] | None:
    """(x, y) of the event page's 「剧情」 when it carries the red ◆「!」.

    ``boxes``: the button row read at 1080p; ``modes``: the 普通 and 挑战 boxes
    (or None each), the second way to its place: one step left of 普通."""
    at = None
    for box in boxes:
        if normalize_ocr_text(getattr(box, "name", "")) in STORY_NAMES:
            at = _center(box)
            break
    if at is None and len(modes) == 2 and all(box is not None for box in modes):
        (x, y), (next_x, _y) = _center(modes[0]), _center(modes[1])
        if next_x > x and x - (next_x - x) > -HUB_BADGE_X[0]:
            at = (x - (next_x - x), y)
    if at is None or frame is None:
        return None
    strip = (
        at[0] + HUB_BADGE_X[0],
        max(0, at[1] + HUB_BADGE_Y[0]),
        HUB_BADGE_X[1] - HUB_BADGE_X[0],
        HUB_BADGE_Y[1] - HUB_BADGE_Y[0],
    )
    return at if find_red_badges(frame, strip) else None


def is_list_title(boxes: list) -> bool:
    """The 剧情 page's title, a box of its own (its 「?」 may be read with it)."""
    return any(TITLE_EXTRA.sub("", str(getattr(box, "name", ""))) in STORY_NAMES for box in boxes)


def ready_row(frame, boxes: list, lit) -> tuple[int, int] | None:
    """Where to press the first episode that can be watched: the 「查看」 under
    a red badge, else a lit 「查看」 (``lit(box)``); None when there is none."""
    words = [
        _center(box) + (box,)
        for box in boxes
        if any(word in str(getattr(box, "name", "")) for word in PLAY_WORDS)
    ]
    words = [w for w in words if PLAY_COLUMN_X[0] <= w[0] <= PLAY_COLUMN_X[1]]
    badges = find_red_badges(frame, PLAY_BADGE_ROI)
    if badges:
        want = badges[0] + PLAY_BELOW_BADGE
        near = [(x, y) for x, y, _box in words if abs(y - want) < ROW_HALF / 2]
        return near[0] if near else (PLAY_X, want)
    return next(((x, y) for x, y, box in sorted(words, key=lambda w: w[1]) if lit(box)), None)


def episode_at(boxes: list, y: int) -> int | None:
    """The number of the episode whose row holds ``y``."""
    for box in boxes:
        match = EPISODE_PATTERN.search(str(getattr(box, "name", "")))
        if match and abs(_center(box)[1] - y) < ROW_HALF:
            return int(match.group(1))
    return None


def _row_key(row) -> int:
    (_x, y), number = row
    return number or y


def _center(box) -> tuple[int, int]:
    return round(float(box.x) + float(box.width) / 2), round(float(box.y) + float(box.height) / 2)


class EventStoryMixin(StoryRewardMixin):
    """The 剧情 part of EventBattleTask."""

    story_label = LABEL

    def _reset_story(self) -> None:
        self._story_tried = False
        self._stories_seen = 0

    def _watch_event_stories(self) -> bool:
        """On the event page: watch its new episodes, back on the event page.
        False only when the event page did not come back."""
        if getattr(self, "_story_tried", True) or not bool(self.config.get(STORY_ON_KEY, True)):
            return True
        self._story_tried = True  # once a run, whatever comes of it
        self._let_new_hub_settle()
        button = wait_for(self._event_story_button, HUB_LOOK_SECONDS, sleep=self.sleep, poll=0.5)
        if button is None:
            return True
        self.info_set("当前阶段", "看活动剧情")
        self.log_info(f"{LABEL}：活动页的「剧情」有红色惊叹号（有新的一集），先看完再战斗。")
        self._pause_guard()  # a story has its own limits
        try:
            why = self._watch_all(button)
            if self._stories_seen:
                self.log_info(f"{LABEL}：活动剧情看了 {self._stories_seen} 集。")
                self.info_set("看活动剧情集数", self._stories_seen)
            if why:
                note = f"活动剧情没看完（{why}），下次再看"
                self.log_info(f"{LABEL}：{note}。")
                run_report.add_skip_note(note, self.capture_frame())
            return self._back_to_event_page()
        finally:
            self._resume_guard()

    def _watch_all(self, button: tuple[int, int]) -> str:
        """Every episode that can be watched; "" when none is left, else why not."""
        if not self.press_and_confirm(
            "活动剧情",
            lambda: self._click_reference(*button, after_sleep=1.0),  # 不用确认：press_and_confirm 内
            self._story_list_open,
            still_before=lambda: self._wait_for_hub(timeout=0.0),
        ):
            return "点了「剧情」没打开剧情页"
        last = None
        for _episode in range(MAX_EPISODES):
            row = self._next_episode(FIRST_ROW_SECONDS if last is None else NEXT_ROW_SECONDS, last)
            if row is None:
                return "" if last is not None else "剧情页里没看到可以看的一集"
            point, number = row
            name = f"第 {number} 集" if number else "新的一集"
            if last == _row_key(row):
                return f"{name}看了一次还是没算看完"
            last = _row_key(row)
            self.info_set("当前阶段", f"看活动剧情：{name}")
            self.log_info(f"{LABEL}：看活动剧情{name}，按「查看」{point}。")
            if not self.press_and_confirm(
                f"活动剧情{name}查看",
                lambda at=point: self._click_reference(*at, after_sleep=1.0),  # 不用确认：press_and_confirm 内
                lambda: not self._story_list_open(),
                still_before=self._story_list_open,
                timeout=STORY_START_SECONDS,
            ):
                return f"{name}按了「查看」没开始"
            if not self._skip_to_list():
                self._save_flow_diagnostic("event_story_skip")
                return f"{name}没跳过、没回到剧情页"
            self._stories_seen += 1
        return ""

    def _skip_to_list(self) -> bool:
        """The story that plays is skipped (F2 → 「跳过对话」 → Enter), its first
        watch's reward closed, and the 剧情 page is back."""
        vision = self._quick_vision()
        wait = self._page_wait(CHANGED_LOAD_SECONDS)
        stuck = 0
        rewarded = False
        played = False  # a story was really seen: the list alone may be a lost press
        steps = 0
        while steps < SKIP_STEPS:
            frame = self.capture_frame()
            if not is_loading_dark(frame):
                if self._close_story_reward(frame):
                    played = rewarded = True
                    steps += 1
                    wait = self._page_wait(CHANGED_LOAD_SECONDS)
                    continue
                if self._story_list_open(frame):
                    if played and not rewarded:
                        rewarded = self._poll(self._close_story_reward, REWARD_SECONDS)
                    if played:
                        return True
                    left = "none"
                else:
                    left = story_skip.leave_story(self, vision, "活动剧情", then="等剧情页")
                if left == "left":
                    played = True
                    steps += 1
                    wait = self._page_wait(CHANGED_LOAD_SECONDS)
                    continue
                if left == "stuck":
                    stuck += 1
                    if stuck >= 2:
                        return False
            if self._page_wait_over(wait, frame):
                return False
            self.sleep(0.4)
        self.log_info(f"{LABEL}：跳过剧情、关奖励一共做了 {steps} 次还没回到剧情页，先不看了。")
        return False

    # -- what the screen shows ------------------------------------------------

    def _event_story_button(self) -> tuple[int, int] | None:
        from src.tasks.EventBattleTask import HUB_BUTTON_ROI, MODES, mode_name_in

        frame = self.capture_frame()
        boxes = self._reference_boxes(frame, HUB_BUTTON_ROI, "活动页")
        modes = [next((b for b in boxes if mode_name_in(b.name, mode)), None) for mode in MODES]
        return hub_story_button(frame, boxes, modes)

    def _story_list_open(self, frame=None) -> bool:
        frame = self.capture_frame() if frame is None else frame
        if frame is None or is_loading_dark(frame):
            return False
        return is_list_title(self._reference_boxes(frame, PAGE_TITLE_ROI, "活动剧情页标题"))

    def _ready_episode(self):
        """((x, y), episode number or None) of the first one to watch on screen."""
        from src.tasks.EventRewardTask import button_lit

        frame = self.capture_frame()
        boxes = self._reference_boxes(frame, ROWS_ROI, "活动剧情列表")
        self._story_rows = sum(1 for box in boxes if EPISODE_PATTERN.search(str(box.name)))
        scale = frame.shape[0] / 1080

        def lit(box) -> bool:
            return button_lit(
                frame,
                SimpleNamespace(
                    x=box.x * scale, y=box.y * scale, width=box.width * scale, height=box.height * scale
                ),
            )

        point = ready_row(frame, boxes, lit)
        return None if point is None else (point, episode_at(boxes, point[1]))

    def _next_episode(self, seconds: float, last=None):
        """The next one to watch; further down the list when it is longer than
        the page.  ``last``: the one just watched, which may still look new for
        a moment after its story."""

        def another():
            row = self._ready_episode()
            return row if row is not None and _row_key(row) != last else None

        row = wait_for(another, seconds, sleep=self.sleep, poll=0.5) or self._ready_episode()
        if row is not None or self._story_rows < ROWS_SHOWN:
            return row
        self.log_info(f"{LABEL}：剧情列表这一屏都看过了，往下找。")
        for _scroll in range(LIST_SCROLLS):
            self.scroll_client(LIST_SCROLL_POINT, -LIST_SCROLL_NOTCHES, after_sleep=LIST_SETTLE_SECONDS)
            row = self._ready_episode()
            if row is not None:
                return row
        return None

    def _back_to_event_page(self) -> bool:
        """The back arrow until the event page shows, looked for before every
        press; only from the 剧情 page (elsewhere the way home takes over)."""
        for _attempt in range(BACK_PRESSES):
            self._close_story_reward()
            if self._wait_for_hub(timeout=0.0):
                return True
            if not self._story_list_open():
                break
            self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下一行等活动页，没回来再按
            if self._wait_for_hub(timeout=BACK_SECONDS):
                return True
        if self._wait_for_hub(timeout=BACK_SECONDS):
            return True
        self.log_info(f"{LABEL}：看完剧情没回到活动页，从主页重新进。")
        return False
