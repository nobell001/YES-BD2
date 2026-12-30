"""特别无限抽抽乐: draw again until the result is what the player wants.

Leo 2026-12-04: the 3.5 anniversary 「特別無限抽抽樂」 can be redrawn for free
until the player buys a result.  「無限刷取 直到達到兩個條件之一 1用戶在角色庫設
定好想要的服裝…即停止 2用戶選擇最少的SSR數量…也可以多重設定」: the player picks
costumes and/or a least number of SSR on the 无限抽抽乐 page; both set =
both must hold.  Player 2026-12-06 (Leo 「做」): or a 范围 of many costumes
and how many cards of the page must be from it (「选择一个想要的范围(几十套
服装)，再限制至少抽到多少件才停止」); Leo: one OR the other (「二選一」),
SSR 至少 only with the five.

The player opens the pull and draws once; the task starts on its result
page (it is not a 主页 task and never leaves the page).  Each round:

1. read the ten cards (src/tasks/infinite_gacha.py) twice, the same both
   times (cards still flipping in are never judged);
2. what the player asked for → stop, keep the picture, call the player
   (sound + card, also out of the 桌面分身).  Never anything more:
   **确定结果 / 购买 is a real payment and is never pressed** — every click
   of this task goes through ``_click_safe``, which refuses the buy corner;
3. else 再抽一次 → the 「特別無限抽抽樂」 dialog's 確認 (it only redraws,
   Leo 2026-12-04) → skip the animation (top right, like 白嫖抽抽乐) →
   the new result page.

A result page that cannot be read whole is never drawn away: after a few
looks the run stops and calls the player.  A close but not sure costume is
looked at on a few more frames, then its card is opened and its name read
(Leo 2026-12-05); only a name nobody matches still stops for the player (a
good result drawn away is gone for good).
"""

from __future__ import annotations

from dataclasses import replace
from time import monotonic

import numpy as np
from qfluentwidgets import FluentIcon

from src.tasks import infinite_gacha as gacha
from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.task_vision_mixin import TaskVisionMixin
from src.utils import player_call, server_wait
from src.utils.ocr_utils import keyword_match_count
from src.utils.wait_limits import MOVING_MAX_SECONDS, STUCK_SECONDS, StillTimer
from src.utils.stop_exc import reraise_if_stopping

LABEL = "无限抽抽乐"
WANTED_KEY = "想要的服装"
MIN_SSR_KEY = "最少SSR数量"
MAX_DRAWS_KEY = "最多重抽次数"
POOL_KEY = "范围服装"
POOL_MIN_KEY = "范围至少几张"
# Leo 2026-12-06 「改成二選一 第一個是舊版的指定最多五件服裝 第二個是剛剛說的」:
# the five wanted costumes OR the 范围, never both.  SSR 至少 belongs to the
# five only (Leo 「ssr最少幾張應該只限上面那種模式」: the 范围 is all 5★).
MODE_KEY = "停止方式"
MODE_WANTED = "指定服装"
MODE_POOL = "范围"
DEFAULT_MAX_DRAWS = 1000
MAX_DRAWS_LIMIT = 9999

# 1920x1080 reference (Leo's 2K frames 2026-12-04).
BUTTONS_ROI = (1320, 940, 600, 140)  # 再抽一次 + 确定结果/购买
DIALOG_ROI = (680, 360, 560, 400)  # 「特別無限抽抽樂」 … 取消 / 確認
REROLL_POINT = (1462, 1000)  # measured centre, 2K clone 2026-12-04
DIALOG_OK_POINT = (1044, 674)  # measured centre (取消 874,674)
DIALOG_CANCEL_MIRROR = 874 + 1044  # 取消's x + 確認's x: one from the other
SKIP_POINT = (1770, 60)  # the animation's ⏭ (白嫖抽抽乐's skip spot)
# A card's detail (Leo 2026-12-05 「點開該服裝看服裝名稱」), 4K 桌面分身 简中:
# tap the face (bar y - 150, e.g. 416,517), the popup's first lines are the
# costume and character names, then 「服装」; ✕ top right closes it and
# the same ten cards are back.
DETAIL_TAP_ABOVE = 150  # px above the star bar (1080p)
DETAIL_NAME_ROI = (480, 320, 560, 140)  # costume name, character, 「服装」
DETAIL_CLOSE_POINT = (1420, 323)  # the popup's ✕
DETAIL_WORDS = ("服装",)
DETAIL_WAIT = 2.0  # s for the popup to open, and again to close
# The 确定结果/购买 button and everything right of 再抽一次 below it: no
# click of this task may land here, whatever any read says.
BUY_BOX = (1575, 940, 1920, 1080)  # x0, y0, x1, y1

REROLL_WORDS = ("再抽一次",)
BUY_WORDS = ("确定结果", "购买")
DIALOG_TITLE_WORDS = ("无限抽抽乐",)
DIALOG_OK_WORDS = ("确认",)
# A dialog with these is not ours (a shop, a payment): nothing is pressed.
SPEND_WORDS = ("充值", "储值", "钻石", "结帐", "结账", "支付")

# Leo 2026-12-04 「這個速度要快 因為要重複一直刷…我希望可以做到按鈕秒點」:
# no fixed waits, a button is pressed the moment it shows.
LOOK_GAP = 0.05
STABLE_GAP = 0.12  # the second read of a result page
PRESS_AGAIN_AFTER = 1.2  # the same screen still there: press once more
OLD_PAGE_AFTER_OK = 3.0  # after 確認 the old page may show this long
PRESSES_MAX = 3  # per button per round
RING_CHECKED_FOR = 1.0  # s: no server-wait ring seen, so the next press may go
SKIP_GAP = 0.2
# Fast looks: once OCR has found 再抽一次 and the dialog's title/確認, their
# pixels are kept and later looks compare pixels only (a few ms, no OCR).
SNAP_ALIKE = 0.92  # zero-mean correlation of a kept button and the frame
SNAP_BRIGHTNESS = 0.15  # and its brightness within 15% (a dimmed page is not it)
# The whole button and a rim around it, not just the words: sparkles drift
# over 再抽一次 (2K clone 2026-12-04, its words alone matched 0.86-0.90 page
# to page, so most fast looks missed); with the rim and a median blur that
# wipes the sparkles it matches 0.99, and the dimmed dialog is 150 darker.
SNAP_PAD_X = 0.8  # of the box width, each side
SNAP_PAD_Y = 0.8  # of the box height, each side
SNAP_BLUR = 9  # px median at 1080p (sparkles are a few px)
OCR_EVERY = 0.6  # s: an unknown screen is OCR-read at most this often
RELOOK_GAP = 0.25  # seconds between the extra looks at a 「not sure」 page
UNREADABLE_SECONDS = 3.0  # result buttons shown, cards not readable this long: stop
# The same page or a new one (YES-BD2 #197 #198 #199, 2026-12-28): the light
# that sweeps over 5★ AND 4★ cards changed their raw picture (0.85-0.97 alike),
# and only two such cards were allowed for, so a page with three or more was
# taken for the next result while the 「再抽一次」 dialog was still opening.  On
# the faces' lines (gacha.detail) the light hardly counts: 4K clone 2026-12-05,
# 25 pages x 6 frames, 375 pairs: the same card 0.59-1.00 (old rule wrong on 45
# pairs, this one on none), another costume 0.25 at most.  All ten must be
# alike: pages with the same costume in up to four places do come.
SAME_FACES = 0.40
NEW_PAGE_STEADY = 0.5  # s: another page without our 確認 counts only when it stays
STRAY_AFTER = 1.0  # s: a popup of the game's still up this long is closed


def max_draws(value) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = DEFAULT_MAX_DRAWS
    return max(1, min(MAX_DRAWS_LIMIT, count))


def min_ssr(value) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = 0
    return max(0, min(gacha.CARD_COUNT, count))


def _costume_list(value) -> list[str]:
    if isinstance(value, str):
        value = [part for part in value.replace("，", ",").split(",")]
    if not isinstance(value, (list, tuple)):
        return []
    seen: list[str] = []
    for item in value:
        item = str(item or "").strip()
        if item and item not in seen and not gacha.left_out(item):
            seen.append(item)
    return seen


def wanted_costumes(value) -> tuple[str, ...]:
    return tuple(_costume_list(value)[: gacha.MAX_WANTED])


def pool_costumes(value) -> tuple[str, ...]:
    """The 范围: as many costumes as the player ticks (no five cap)."""
    return tuple(_costume_list(value))


def stop_mode(value) -> str:
    return MODE_POOL if value == MODE_POOL else MODE_WANTED  # old settings: the five


def pool_min(value) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = 0
    return max(0, min(gacha.CARD_COUNT, count))


def in_buy_box(x: float, y: float) -> bool:
    x0, y0, x1, y1 = BUY_BOX
    return x0 <= x <= x1 and y0 <= y <= y1


def crop_reference(frame, roi):
    """The part of ``frame`` a 1920x1080 ROI covers, and its offset (frame px)."""
    height, width = frame.shape[:2]
    sx, sy = width / gacha.REFERENCE_WIDTH, height / gacha.REFERENCE_HEIGHT
    x, y, w, h = roi
    left, top = int(x * sx), int(y * sy)
    right, bottom = min(width, int((x + w) * sx)), min(height, int((y + h) * sy))
    return frame[top:bottom, left:right], (left, top), (sx, sy)


def ok_point(box) -> tuple[float, float]:
    """Where to press 确认: the middle of the word the look found.

    YES-BD2 #144 (v0.5.55, 1080p 简中): 「按了确认框的确认没有反应」, the player
    「点击位置上调一点就行」.  The fixed point was measured on one 繁中
    dialog; the dialog is as tall as its text (the 「先前的10次抽抽乐结果将消失」
    line is not always there), so its buttons move up and down.  The word
    sits in the middle of its button (繁中 1080/1440: 1044,675 = the measured
    centre).  The fixed point only when no word box is known.
    """
    if box is None:
        return DIALOG_OK_POINT
    x = float(box.x) + float(box.width) / 2
    y = float(box.y) + float(box.height) / 2
    left, top, width, height = DIALOG_ROI
    if not (left <= x <= left + width and top <= y <= top + height):
        return DIALOG_OK_POINT
    return x, y


def snap_roi(box) -> tuple[int, int, int, int]:
    """A reference ROI around an OCR box (reference coordinates)."""
    pad_x = max(12, int(box.width * SNAP_PAD_X))
    pad_y = max(8, int(box.height * SNAP_PAD_Y))
    x = max(0, int(box.x) - pad_x)
    y = max(0, int(box.y) - pad_y)
    w = min(gacha.REFERENCE_WIDTH - x, int(box.width) + 2 * pad_x)
    h = min(gacha.REFERENCE_HEIGHT - y, int(box.height) + 2 * pad_y)
    return x, y, max(1, w), max(1, h)


def snap(frame, roi) -> np.ndarray | None:
    """Grey pixels of a reference ROI at reference size (any window size),
    median-blurred so drifting sparkles don't count."""
    import cv2

    part, _offset, (sx, _sy) = crop_reference(frame, roi)
    if part.size == 0:
        return None
    grey = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY) if part.ndim == 3 else part
    kernel = max(3, int(round(SNAP_BLUR * sx)) | 1)
    if min(grey.shape[:2]) > kernel:
        grey = cv2.medianBlur(np.ascontiguousarray(grey), kernel)
    size = (max(1, roi[2] // 2), max(1, roi[3] // 2))
    return cv2.resize(grey, size, interpolation=cv2.INTER_AREA).astype(np.float32)


def snap_alike(kept: np.ndarray | None, seen: np.ndarray | None) -> bool:
    """The kept button is there: same shape (correlation) and brightness."""
    if kept is None or seen is None or kept.shape != seen.shape:
        return False
    kept_mean, seen_mean = float(kept.mean()), float(seen.mean())
    if abs(seen_mean - kept_mean) > SNAP_BRIGHTNESS * max(kept_mean, 1.0):
        return False
    a, b = kept - kept_mean, seen - seen_mean
    norm = float(np.sqrt((a * a).sum() * (b * b).sum()))
    if norm <= 1e-6:
        return False
    return float((a * b).sum()) / norm >= SNAP_ALIKE


def faces_signature(frame, page: gacha.Page) -> list[np.ndarray]:
    import cv2

    small = gacha.work_image(frame)
    size = (gacha.FACE_HALF, (gacha.FACE_TOP - gacha.FACE_BOTTOM) // 2)
    return [cv2.resize(gacha.detail(gacha.face(small, card)), size) for card in page.cards]


def same_faces(a: list[np.ndarray] | None, b: list[np.ndarray] | None) -> bool:
    """The same result page: every card shows the same costume's lines, the
    light sweeping over it or not."""
    if not a or not b or len(a) != len(b):
        return False
    for x, y in zip(a, b):
        x, y = x - x.mean(), y - y.mean()
        norm = float(np.sqrt((x * x).sum() * (y * y).sum()))
        if norm <= 1e-6 or float((x * y).sum()) / norm < SAME_FACES:
            return False
    return True


def cancel_point(ok_box) -> tuple[float, float]:
    """取消, the mirror of 確認 in the dialog (measured 874 and 1044)."""
    x, y = ok_point(ok_box)
    return DIALOG_CANCEL_MIRROR - x, y


class InfiniteGachaTask(TaskVisionMixin, BaseBD2Task):
    recover_home_on_failure = False
    start_from_home = False
    # The capsule on the game, like 推剧情's (Leo 2026-12-04 「和過劇情類似的懸
    # 浮視窗 但狀態欄只要有抽取中以及抽取完成 然後一樣可以隱藏 設定頁打開」 +
    # 「抽到想要的才顯示抽取完成」): its own eye hides it, the 无限抽抽乐 page
    # shows it again; 「抽取完成」 stays until the player moves on.
    status_bar_always = True
    status_bar_plain = True
    status_bar_key = "gacha_shown"  # game_status_bar.GACHA_KEY
    status_bar_linger = 1800.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = LABEL
        self.description = "特别无限抽抽乐：一直再抽一次，抽到想要的服装或 SSR 数量就停下叫你，绝不按购买。"
        self.icon = FluentIcon.GAME
        self.group_name = "活动"
        self.group_icon = FluentIcon.CALENDAR
        self.visible = False  # run from its own page
        self._init_vision_state()
        self.default_config.update(
            {
                WANTED_KEY: [],
                MIN_SSR_KEY: 0,
                MAX_DRAWS_KEY: DEFAULT_MAX_DRAWS,
                POOL_KEY: [],
                POOL_MIN_KEY: 0,
                MODE_KEY: MODE_WANTED,
            }
        )
        self.config_description.update(
            {
                WANTED_KEY: "在无限抽抽乐页选的服装；结果里全部都有才停。",
                MIN_SSR_KEY: "结果里至少几张 SSR（5★）才停；0 = 不看 SSR。",
                MAX_DRAWS_KEY: "最多再抽几次，到了就停下。",
                POOL_KEY: "在无限抽抽乐页选的范围（几套都行）。",
                POOL_MIN_KEY: "结果里至少几张是范围里的服装才停；0 = 不看范围。",
                MODE_KEY: "指定服装（最多 5 套全部都有）或范围（抽到其中几张），二选一。",
            }
        )
        self.config_type.update({MAX_DRAWS_KEY: {"min": 1, "max": MAX_DRAWS_LIMIT, "step": 1}})
        self.draws = 0
        self.last_page_line = ""
        self.got_it = False
        self._forget_buttons()

    def status_bar_step(self) -> str:
        return "抽取中"

    def status_bar_end(self) -> str | None:
        """「抽取完成」 only when the result is what the player asked for."""
        return "抽取完成" if self.got_it else None

    def _forget_buttons(self) -> None:
        self.kept = {}  # name -> (roi, pixels): 再抽一次, dialog title, 確認
        self.last_ocr = -1e9
        self.ocr_looks = 0

    # ---- settings -------------------------------------------------------

    def goal(self) -> gacha.Goal:
        ssr = min_ssr(self.config.get(MIN_SSR_KEY))
        if stop_mode(self.config.get(MODE_KEY)) == MODE_POOL:
            return gacha.Goal((), 0, pool_costumes(self.config.get(POOL_KEY)), pool_min(self.config.get(POOL_MIN_KEY)))
        return gacha.Goal(wanted_costumes(self.config.get(WANTED_KEY)), ssr)

    # ---- reading --------------------------------------------------------

    def _words(self, frame, roi, name: str):
        """OCR boxes of a reference ROI, in 1920x1080 reference coordinates."""
        from types import SimpleNamespace

        part, (left, top), (sx, sy) = crop_reference(frame, roi)
        if part.size == 0:
            return []
        try:
            boxes = self.ocr(frame=part, threshold=0.2, log=False, name=name)
        except Exception as exc:
            reraise_if_stopping()
            self.info_set("OCR 错误", str(exc))
            return []
        return [
            SimpleNamespace(
                name=str(getattr(box, "name", "") or ""),
                x=(left + float(box.x)) / sx,
                y=(top + float(box.y)) / sy,
                width=float(box.width) / sx,
                height=float(box.height) / sy,
            )
            for box in boxes
            if getattr(box, "name", "")
        ]

    @staticmethod
    def _text(boxes) -> str:
        return " ".join(box.name for box in boxes)

    @staticmethod
    def _box_with(boxes, words):
        for box in boxes:
            if keyword_match_count(box.name, words, fuzzy_ratio=0.8):
                return box
        return None

    def _keep(self, name: str, frame, box) -> None:
        if name in self.kept or box is None:
            return
        roi = snap_roi(box)
        pixels = snap(frame, roi)
        if pixels is not None:
            self.kept[name] = (roi, pixels)

    def _kept_there(self, name: str, frame) -> bool:
        if name not in self.kept:
            return False
        roi, pixels = self.kept[name]
        return snap_alike(pixels, snap(frame, roi))

    @staticmethod
    def _kept_box(roi):
        from types import SimpleNamespace

        x, y, w, h = roi
        return SimpleNamespace(name="", x=x, y=y, width=w, height=h)

    def _fast_look(self, frame, page):
        """By kept pixels only; None when they don't settle it."""
        if self._kept_there("dialog_title", frame) and self._kept_there("dialog_ok", frame):
            return {"kind": "dialog", "ok": self._kept_box(self.kept["dialog_ok"][0])}
        if self._kept_there("reroll", frame):
            reroll = self._kept_box(self.kept["reroll"][0])
            if page.complete:
                # The button is back at full brightness only after every card
                # has landed (2K clone 2026-12-04: cards 1.2 s, buttons fade in
                # at 1.5 s), so one read is enough ("settled").
                return {"kind": "result", "page": page, "reroll": reroll, "settled": True}
            return {"kind": "result_unread", "page": page, "reroll": reroll}
        return None

    def _see(self):
        """Capture and look, timed (the round line says where time goes)."""
        started = monotonic()
        frame = self.capture_frame()
        captured = monotonic()
        seen = self._look(frame)
        timing = self.__dict__.setdefault("timing", {"looks": 0, "capture": 0.0, "look": 0.0})
        timing["looks"] += 1
        timing["capture"] += captured - started
        timing["look"] += monotonic() - captured
        return frame, seen

    def _round_line(self, seconds: float) -> str:
        timing = self.__dict__.pop("timing", None) or {"looks": 0, "capture": 0.0, "look": 0.0}
        looks = max(1, timing["looks"])
        return (
            f"{LABEL}：这一轮 {seconds:.1f} 秒，看画面 {timing['looks']} 次，"
            f"截图平均 {timing['capture'] * 1000 / looks:.0f} 毫秒，判断平均 {timing['look'] * 1000 / looks:.0f} 毫秒"
        )

    def _look(self, frame) -> dict:
        """What the frame is: result / dialog / spend / other, with its parts.

        Kept button pixels answer first (fast); OCR reads the rest, and on a
        known run an unknown screen at most every OCR_EVERY seconds (in
        between it is "other": the animation, which only gets ⏭)."""
        page = gacha.read_page(frame)
        fast = self._fast_look(frame, page)
        if fast is not None:
            return fast
        now = monotonic()
        if len(self.kept) == 3 and now - self.last_ocr < OCR_EVERY:
            # Not read (OCR rests): not known to be another screen either, so
            # a result read just before still counts (2K clone 2026-12-04:
            # these looks reset the 「read twice」 and a new page went unread
            # 10-17 s).
            return {"kind": "unknown"}
        self.last_ocr = now
        self.ocr_looks += 1
        return self._read_look(frame, page)

    def _read_look(self, frame, page) -> dict:
        """The OCR look; learns the buttons' pixels when it finds them."""
        buttons = self._words(frame, BUTTONS_ROI, "无限抽抽乐按钮")
        reroll = self._box_with(buttons, REROLL_WORDS)
        buy = keyword_match_count(self._text(buttons), BUY_WORDS, fuzzy_ratio=0.8)
        if reroll is not None and page.complete:
            self._keep("reroll", frame, reroll)
            return {"kind": "result", "page": page, "reroll": reroll}
        dialog = self._words(frame, DIALOG_ROI, "无限抽抽乐确认框")
        dialog_text = self._text(dialog)
        ok = self._box_with(dialog, DIALOG_OK_WORDS)
        if (
            ok is not None
            and keyword_match_count(dialog_text, DIALOG_TITLE_WORDS, fuzzy_ratio=0.8)
            and not keyword_match_count(dialog_text, SPEND_WORDS, fuzzy_ratio=0.9)
        ):
            self._keep("dialog_title", frame, self._box_with(dialog, DIALOG_TITLE_WORDS))
            self._keep("dialog_ok", frame, ok)
            return {"kind": "dialog", "ok": ok}
        if keyword_match_count(dialog_text, SPEND_WORDS, fuzzy_ratio=0.9):
            return {"kind": "spend", "text": dialog_text}
        if reroll is not None or buy:
            return {"kind": "result_unread", "page": page, "reroll": reroll}
        return {"kind": "other"}

    # ---- pressing -------------------------------------------------------

    def _click_safe(self, x: float, y: float, label: str) -> bool:
        """Every press of this task: never inside the buy corner."""
        if in_buy_box(x, y):
            self.log_warning(f"{LABEL}：{label} 的位置在「确定结果/购买」上，不按。")
            return False
        self._click_reference(int(round(x)), int(round(y)), after_sleep=0.0)  # 不用确认：调用处每次重看画面，没变才补按
        self.info_set("按下", label)
        return True


    # ---- the run --------------------------------------------------------

    def run(self):
        goal = self.goal()
        if goal.empty:
            message = "无限抽抽乐：还没设置要抽到什么（想要的服装、最少 SSR 数量或范围），没有开始。"
            self.info_set("状态", message)
            self.log_warning(message, notify=True)
            return False
        total = max_draws(self.config.get(MAX_DRAWS_KEY))
        self.draws = 0
        self.got_it = False
        self.handed = None
        self._forget_buttons()  # the window may have moved or resized since last run
        self.info_set("状态", f"{LABEL}：开始，最多再抽 {total} 次。")
        self.info_set("目标", self._goal_line(goal))
        self.info_set("已重抽", f"0/{total}")
        round_started = None
        while True:
            result = self._read_result()
            if result is None:
                return self._stop_unread()
            frame, page = result
            if round_started is not None:
                self.log_info(self._round_line(monotonic() - round_started))
            self.__dict__.pop("timing", None)
            round_started = monotonic()
            verdict = gacha.judge(frame, page, goal, gacha.every_costume)
            if verdict.maybe:
                # Not sure: the 5★ shimmer moves on; the same page on a few
                # more frames, each card's best look counts (player
                # 2026-12-05 「两三分钟就会有1次无法确认角色」).
                more = self._relook(page)
                if more:
                    verdict = gacha.judge(frame, page, goal, gacha.every_costume, more=more)
                    self.log_info(f"{LABEL}：服装不够确定，多看 {len(more)} 张画面后：{self._verdict_word(verdict)}")
            if verdict.maybe:
                # Still not sure: open the card and read its name (Leo).
                verdict = self._read_names(page, verdict, goal)
                if verdict is None:
                    return self._stop_stuck("服装详情没关掉，结果页没回来，没有再抽")
            self._note_page(page, verdict, goal)
            if verdict.met:
                return self._stop_met(frame, page, verdict, goal)
            if verdict.maybe:
                return self._stop_maybe(frame, verdict)
            if self.draws >= total:
                message = f"{LABEL}：已经再抽 {self.draws} 次（设置的上限），还没抽到想要的，停下。"
                self.info_set("状态", message)
                self.log_warning(message, notify=True)
                return True
            if not self._draw_again(faces_signature(frame, page)):
                return False
            self.draws += 1
            self.info_set("已重抽", f"{self.draws}/{total}")

    def _read_result(self):
        """A result page read twice the same; None when it can't be read."""
        handed = self.__dict__.pop("handed", None)
        if handed is not None:
            return handed
        unread_since = None
        last = None
        started = monotonic()
        stray = self._new_stray(started)
        while monotonic() - started <= MOVING_MAX_SECONDS:
            frame, seen = self._see()
            kind = seen["kind"]
            now = monotonic()
            if kind == "dialog":
                stray["dialog"] = now if stray["dialog"] is None else stray["dialog"]
            elif kind != "unknown":
                stray["dialog"] = None
            if self._close_stray(frame, seen, stray, now, dialog_too=True):
                # Its time starts anew: the page comes back after it.
                unread_since, last, started = None, None, monotonic()
                self.sleep(LOOK_GAP)
                continue
            if kind == "result":
                page = seen["page"]
                if seen.get("settled") or (last is not None and page.same_cards(last)):
                    return frame, page
                last = page
                self.sleep(STABLE_GAP)
                continue
            if kind == "unknown":
                self.sleep(LOOK_GAP)  # not read this time; the last read still counts
                continue
            last = None
            if kind == "result_unread":
                unread_since = now if unread_since is None else unread_since
                if now - unread_since >= UNREADABLE_SECONDS:
                    return None
            elif unread_since is None and now - started > STUCK_SECONDS:
                return None
            self.sleep(LOOK_GAP)
        return None

    @staticmethod
    def _new_stray(now: float) -> dict:
        return {"since": now, "dialog": None, "looked": now, "closed": 0}

    def _close_stray(self, frame, seen, stray: dict, now: float, dialog_too: bool = False) -> bool:
        """A popup that keeps the result page covered: the 「再抽一次」 dialog
        nobody answers (取消: the page under it is not judged yet) or a card's
        detail (✕; YES-BD2 #199 stood under one for 45 s).  True when closed."""
        if stray["closed"] >= PRESSES_MAX:
            return False
        kind = seen["kind"]
        if kind == "dialog":
            if not dialog_too or stray["dialog"] is None or now - stray["dialog"] < STRAY_AFTER:
                return False
            self.log_info(f"{LABEL}：再抽一次的确认框还开着，先取消，看清楚这一页再说。")
            self._click_safe(*cancel_point(seen.get("ok")), "取消")  # 不用确认：调用处每次重看，确认框还在才再按
        else:
            if kind not in ("other", "result_unread") or now - stray["looked"] < STRAY_AFTER:
                return False
            stray["looked"] = now
            if not self._detail_open(frame):
                return False
            self.log_info(f"{LABEL}：一张卡的服装详情开着，先关掉。")
            self._click_safe(*DETAIL_CLOSE_POINT, "关闭服装详情")  # 不用确认：调用处每次重看，详情框还在才再按
        stray["closed"] += 1
        stray["dialog"], stray["looked"] = None, monotonic()
        return True

    def _draw_again(self, old_faces) -> bool:
        """再抽一次 → 確認 → skip the animation, until a NEW result page shows
        (its faces differ from ``old_faces``: the old page showing a moment
        after 確認 is never taken for the new one)."""
        started = monotonic()
        presses = {"reroll": 0, "ok": 0}
        last_press = {"reroll": -1e9, "ok": -1e9}
        confirmed = False  # 確認 pressed; the animation is on its way
        still = StillTimer()
        skip_at = 0.0
        other = {"faces": None, "since": 0.0}  # another page seen before our 確認
        stray = self._new_stray(started)
        ring = {"up": -1e9, "clear": -1e9}  # last seen turning / not there

        def server_busy() -> bool:
            """Before a repeat or a give-up: the press was taken and the game
            waits for its server (its ring turns; YES-BD2 #182: three presses
            of 確認 in 5 s under the ring, then the run ended).  Looking takes
            0.5 s, so the screen is looked at anew after it (True)."""
            if monotonic() - ring["clear"] <= RING_CHECKED_FOR:
                return False
            if self._server_ring_up(quick=True):
                if ring["up"] < 0:
                    self.log_info(f"{LABEL}：游戏在转圈等服务器，等它的结果，先不补按。")
                ring["up"] = monotonic()
                still.reset()
            else:
                ring["clear"] = monotonic()
                self._last_press = None  # just looked for: operate_click need not again
            return True

        # The result page was just read: 再抽一次 at once, no look first.
        if not self._click_safe(*REROLL_POINT, "再抽一次"):  # 不用确认：下面的循环每次重看，结果页还在就补按
            return self._stop_stuck("再抽一次的位置不对")
        presses["reroll"] = 1
        last_press["reroll"] = monotonic()
        while True:
            now = monotonic()
            if now - started > MOVING_MAX_SECONDS:
                if now - ring["up"] <= 2 * RING_CHECKED_FOR:
                    return self._stop_stuck(server_wait.GIVE_UP_NOTE.format(seconds=now - started))
                return self._stop_stuck(f"再抽一次后 {MOVING_MAX_SECONDS:.0f} 秒还没看到新的结果页")
            frame, seen = self._see()
            kind = seen["kind"]
            if kind == "spend":
                return self._stop_stuck(f"出现了不是无限抽抽乐的付费画面（{seen['text'][:30]}），不按")
            if kind == "result":
                faces = faces_signature(frame, seen["page"])
                if not same_faces(old_faces, faces):
                    if not confirmed:
                        # Nothing was drawn yet: the old page with the dialog
                        # opening over it (#197-#199), or the player drew.
                        if not same_faces(other["faces"], faces):
                            other = {"faces": faces, "since": now}
                        if now - other["since"] < NEW_PAGE_STEADY:
                            self.sleep(LOOK_GAP)
                            continue
                    # The new result; a settled one is judged as it is (one
                    # look less a round), else the caller reads it again.
                    self.handed = (frame, seen["page"]) if seen.get("settled") else None
                    return True
                other["faces"] = None  # the old page is back: the other did not stay
                if confirmed and now - last_press["ok"] < OLD_PAGE_AFTER_OK:
                    self.sleep(LOOK_GAP)  # the old page a moment before the animation
                    continue
                if now - last_press["reroll"] >= PRESS_AGAIN_AFTER:
                    if server_busy():
                        continue
                    confirmed = False
                    if presses["reroll"] >= PRESSES_MAX:
                        return self._stop_stuck("按了再抽一次没有反应")
                    if presses["reroll"]:
                        self.log_info(f"{LABEL}：结果页还是同一页，再按一次再抽一次。")
                    # The button's measured centre (2K clone 1080p: 1462,1000), not
                    # the OCR box: the box of 「確認」 sat 24 px low and one press
                    # hit the button's edge and did nothing.
                    if not self._click_safe(*REROLL_POINT, "再抽一次"):  # 不用确认：这个循环每次重看，结果页还在就补按
                        return self._stop_stuck("再抽一次的位置不对")
                    presses["reroll"] += 1
                    last_press["reroll"] = monotonic()
                self.sleep(LOOK_GAP)
                continue
            if kind == "dialog":
                if now - last_press["ok"] >= PRESS_AGAIN_AFTER:
                    if presses["ok"] and server_busy():
                        continue
                    if presses["ok"] >= PRESSES_MAX:
                        return self._stop_stuck("按了确认框的确认没有反应")
                    if presses["ok"]:
                        self.log_info(f"{LABEL}：确认框还在，再按一次确认。")
                    self._click_safe(*ok_point(seen.get("ok")), "确认")  # 不用确认：这个循环每次重看，确认框还在就补按
                    presses["ok"] += 1
                    last_press["ok"] = monotonic()
                    confirmed = True
                    still.reset()
                self.sleep(LOOK_GAP)
                continue
            if not confirmed or now - last_press["ok"] >= PRESS_AGAIN_AFTER:
                # Also when our 確認 fell through the closing dialog on a card.
                if self._close_stray(frame, seen, stray, now):
                    still.reset()
                    self.sleep(LOOK_GAP)
                    continue
            if kind == "result_unread" or not confirmed:
                # Cards still flipping in, or the dialog on its way: just look.
                self.sleep(LOOK_GAP)
                continue
            # The animation (or a 5★ reveal): its ⏭ top right.
            if still.still_for(frame, now) >= STUCK_SECONDS:
                if server_busy():
                    continue
                return self._stop_stuck(f"抽卡动画后的画面 {STUCK_SECONDS:.0f} 秒没有变化，也不是结果页")
            if now >= skip_at:
                self._click_safe(*SKIP_POINT, "跳过动画")  # 不用确认：动画还在就一直点跳过
                skip_at = monotonic() + SKIP_GAP  # 自己等：两次点跳过的间隔，不是等画面
            self.sleep(LOOK_GAP)

    # ---- endings --------------------------------------------------------

    def _traditional(self) -> bool:
        try:
            from src.utils import game_language

            return bool(game_language.client_is_traditional())
        except Exception:
            return True

    def _goal_line(self, goal: gacha.Goal) -> str:
        parts = []
        if goal.wanted:
            parts.append("、".join(gacha.costume_label(c, self._traditional()) for c in goal.wanted))
        if goal.min_ssr:
            parts.append(f"SSR 至少 {goal.min_ssr} 张")
        if goal.pool_on:
            parts.append(f"范围 {len(goal.pool)} 套里至少 {goal.pool_need} 张")
        return " + ".join(parts)

    def _relook(self, page: gacha.Page) -> list:
        """The same result page on up to RELOOK_FRAMES more frames."""
        frames = []
        for _ in range(gacha.RELOOK_FRAMES):
            self.sleep(RELOOK_GAP)
            frame = self.capture_frame()
            if frame is not None and gacha.read_page(frame).same_cards(page):
                frames.append(frame)
        return frames

    def _read_names(self, page: gacha.Page, verdict: gacha.Verdict, goal: gacha.Goal):
        """Each 「not sure」 card's name read off its detail; None when the
        result page did not come back (nothing more is pressed then)."""
        lists = [list(verdict.found), list(verdict.pool_found)]
        read: dict[int, str] = {}  # a card opened once is not opened again
        for which, found in enumerate(lists):
            for index, f in enumerate(found):
                if not f.maybe or not 0 <= f.card < len(page.cards):
                    continue
                if f.card not in read:
                    text = self._card_text(page, f.card)
                    if text is None:
                        return None
                    read[f.card] = text
                text = read[f.card]
                says = gacha.name_says(text, f.costume)
                label = gacha.costume_label(f.costume, self._traditional())
                word = {True: "是想要的", False: "不是想要的"}.get(says, "没读懂，还是不确定")
                self.log_info(f"{LABEL}：点开第 {f.card + 1} 张看名称「{text}」，对 {label}：{word}")
                if says is False and which == 1:
                    # A 范围 card counts when it names any costume of the range,
                    # not only the closest guess (Codex on #744).
                    other = next((c for c in goal.pool if c != f.costume and gacha.name_says(text, c) is True), "")
                    if other:
                        named = gacha.costume_label(other, self._traditional())
                        self.log_info(f"{LABEL}：第 {f.card + 1} 张是范围里的 {named}，也算")
                        found[index] = replace(f, costume=other, sure=True, maybe=False)
                        continue
                if says is True:
                    found[index] = replace(f, sure=True, maybe=False)
                elif says is False:
                    found[index] = replace(f, maybe=False)
        return gacha.verdict_of(lists[0], verdict.ssr, goal, lists[1])

    def _card_text(self, page: gacha.Page, index: int) -> str | None:
        """Tap card ``index``, read its detail, close it.  "" when nothing
        opened; None when the result page is not back after closing."""
        card = page.cards[index]
        text, opened, frame = "", False, None
        for _tap in range(2):  # a swallowed tap is tapped once more
            if not self._click_safe(card.x, card.y - DETAIL_TAP_ABOVE, f"第 {index + 1} 张卡片（看服装名称）"):  # 不用确认：下面等详情框，没开再点一次
                return ""
            started = monotonic()
            while monotonic() - started < DETAIL_WAIT:
                self.sleep(SKIP_GAP)
                frame = self.capture_frame()
                if frame is None:
                    continue
                words = self._text(self._words(frame, DETAIL_NAME_ROI, "gacha_card_name"))
                if keyword_match_count(words, DETAIL_WORDS):
                    text, opened = words, True
                    break
            if opened or frame is None or not gacha.read_page(frame).same_cards(page):
                break
        if not opened:
            if frame is not None and gacha.read_page(frame).same_cards(page):
                return ""  # the tap opened nothing; the page is as it was
            # Something else is up: never press ✕ blind (it is over card 9).
            return None
        for attempt in range(PRESSES_MAX):
            if attempt and not (frame is not None and self._detail_open(frame)):
                # The popup is gone but the page reads otherwise: another ✕
                # would land on card 9, so wait instead.
                self.sleep(PRESS_AGAIN_AFTER)
                frame = self.capture_frame()
                if frame is not None and gacha.read_page(frame).same_cards(page):
                    return text
                continue
            self._click_safe(*DETAIL_CLOSE_POINT, "关闭服装详情")  # 不用确认：下面等结果页回来，详情框还在才再按
            started = monotonic()
            while monotonic() - started < PRESS_AGAIN_AFTER:
                self.sleep(SKIP_GAP)
                frame = self.capture_frame()
                if frame is not None and gacha.read_page(frame).same_cards(page):
                    return text
        return None

    def _detail_open(self, frame) -> bool:
        return bool(keyword_match_count(self._text(self._words(frame, DETAIL_NAME_ROI, "gacha_card_name")), DETAIL_WORDS))

    @staticmethod
    def _verdict_word(verdict: gacha.Verdict) -> str:
        if verdict.met:
            return "确定抽到"
        if verdict.maybe:
            return "还是不确定"
        return "不是想要的，继续抽"

    def _note_page(self, page: gacha.Page, verdict: gacha.Verdict, goal: gacha.Goal) -> None:
        got = sum(1 for f in verdict.found if f.sure)
        line = f"第 {self.draws + 1} 次结果：SSR {verdict.ssr} 张（{page.stars_line()}）"
        if goal.wanted:
            line += f"，想要的服装 {got}/{len(goal.wanted)}" if verdict.found else "，SSR 不够没比服装"
        if goal.pool_on:
            line += f"，范围 {verdict.pool_sure}/{goal.pool_need} 张"
        self.last_page_line = line
        self.info_set("上次结果", line)
        scores = self._scores_line(verdict)
        self.log_info(f"{LABEL}：{line}" + (f"；分数 {scores}" if scores else ""))

    @staticmethod
    def _scores_line(verdict: gacha.Verdict) -> str:
        """Each wanted costume's score, for a player's log (why 「不够确定」)."""
        parts = []
        for f in verdict.found + tuple(replace(f, costume=f"范围 {f.costume}") for f in verdict.pool_found):
            if f.card < 0:
                parts.append(f"{f.costume} 最高 {f.score:.2f}")
                continue
            if not f.strict:
                parts.append(f"{f.costume} 第 {f.card + 1} 张 {f.score:.2f}（条件不够，没细比）")
                continue
            state = "确定" if f.sure else ("不够确定" if f.maybe else "不是")
            rival = f"，次像 {f.runner_up} {f.runner_up_score:.2f}" if f.runner_up else ""
            parts.append(f"{f.costume} 第 {f.card + 1} 张 {f.score:.2f} {state}{rival}")
        return "；".join(parts)

    def _save(self, frame) -> None:
        try:
            from src.tasks import run_report

            run_report.save_picture(frame, "gacha")
        except Exception as exc:
            self.log_info(f"{LABEL}：结果截图没存下（{exc}）。")

    def _stop_met(self, frame, page, verdict, goal) -> bool:
        self._save(frame)
        where = [
            f"第 {f.card + 1} 张 {gacha.costume_label(f.costume, self._traditional())}"
            for f in sorted(self._sure_cards(verdict).values(), key=lambda f: f.card)
        ]
        detail = f"SSR {verdict.ssr} 张" + (f"，{'、'.join(where)}" if where else "")
        message = f"无限抽抽乐抽到了（再抽 {self.draws} 次）：{detail}。请自己确认结果，要买就自己按购买。"
        self.got_it = True  # the capsule says 「抽取完成」
        self.info_set("状态", message)
        player_call.call(self, message)
        return True

    @staticmethod
    def _sure_cards(verdict: gacha.Verdict) -> dict:
        """Each sure card once (a card can be wanted and in the 范围)."""
        cards = {}
        for f in verdict.found + verdict.pool_found:
            if f.sure and f.card >= 0:
                cards.setdefault(f.card, f)
        return cards

    def _stop_maybe(self, frame, verdict) -> bool:
        self._save(frame)
        close = [
            f"第 {f.card + 1} 张像 {gacha.costume_label(f.costume, self._traditional())}"
            for f in verdict.found + verdict.pool_found
            if f.maybe
        ]
        message = f"无限抽抽乐：{'、'.join(close)}，但不够确定，先停下请你看一下。要继续就再按开始。"
        self.info_set("状态", message)
        player_call.call(self, message)
        return True

    def _stop_unread(self) -> bool:
        frame = self.capture_frame()
        self._save(frame)
        message = (
            "无限抽抽乐：没认出结果页的 10 张卡，没有再抽（怕把好结果抽掉）。"
            "请停在特别无限抽抽乐的结果页再开始。"
        )
        self.info_set("状态", message)
        player_call.call(self, message)
        return False

    def _stop_stuck(self, why: str) -> bool:
        message = f"无限抽抽乐：{why}，停下了（已再抽 {self.draws} 次）。"
        self.info_set("状态", message)
        player_call.call(self, message)
        return False
