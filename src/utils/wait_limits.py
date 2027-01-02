"""No step waits longer than STUCK_SECONDS for a screen that does not come.

Leo 2026-10-14: 「還有沒有任何地方萬一卡住或者等待的地方要等很久例如20 30秒的
都把它改掉改成頂多等8秒到10秒」「卡住了按按鈕也返回不回去或者說一直沒有識別到
那就按esc 而且要跟用戶說明是哪裡卡住觸發了這個」.

Every wait for a page, a dialog, a loading screen to end or a result to show
gives up after at most STUCK_SECONDS.  Only waits whose screen keeps moving
on its own because the game is working (a battle being fought, an auto-walk)
may run longer, and those still stop once nothing changes for STUCK_SECONDS.
Waits read from the saved settings go through ``capped`` too: an older
config may still hold the old 20-35 s values.
"""

from __future__ import annotations

STUCK_SECONDS = 10.0

# Leo 2026-10-15 「我說的10秒是卡死 或者辨識不到」「一定會超過10秒甚至15秒」:
# a loading screen or a picture that keeps moving is the game working and
# does not count towards STUCK_SECONDS; it is still not waited for past this.
# Leo 2026-10-20 「改成45秒」 (was 30 s: a 1080p player's 「MIRROR WARS」
# loading screen was still at 94% when the wait gave up).
# Leo 2026-12-30 「45秒改80秒」「總之各種加載都要久一點」, then 100 s: players'
# loads of 84 s (YES-BD2 #180, standing at 0%) and 96 s (#189) are in it.
LOADING_MAX_SECONDS = 100.0

# A picture that only keeps moving and shows no loading screen (the fishing
# dock, a square with people walking) is waited for this long, as before
# 2026-12-30: Leo wants loading waited for longer, and a page that is not
# loading does not turn into another one.  2K clone 2026-12-30: 每日跑商 stood
# at the dock for the whole 100 s before it went on another way.
MOVING_MAX_SECONDS = 45.0

# Leo 2026-10-19 「可以20秒」 (after the 2K clone's bright 「FANTASIA SQUARE」
# splash was cut at 10 s): the 10 s is for 判断不出来 / 按了没反应 / 不知道要做
# 什么, not for loading.  A screen that a press changed and that then stands
# still is loading, whatever it looks like: waited for up to this long.  Only a
# screen the press left as it was counts as stuck after STUCK_SECONDS.
# Leo 2026-12-30 「改25秒以上」 (was 20 s).
CHANGED_LOAD_SECONDS = 25.0

# A loading ring whose percent still climbs when LOADING_MAX_SECONDS end is
# waited for that long again, at most this many times (YES-BD2 #189, a slow
# PC: 「MIRROR WARS」 0% -> 50% in 45 s was given up on, the hall came at 96 s).
# A percent that stands still gets no more time.  Once (200 s in all; it was
# twice 45 s more, 135 s).
LOADING_MORE_ROUNDS = 1
# How often a longer wait reads the percent, to know later whether it moved.
LOADING_PERCENT_LOOK_SECONDS = 15.0

# 95th-percentile brightness under which a frame is the black loading screen
# (2K 10-15: 22 while loading story cartridge 1).
LOADING_DARK_P95 = 40
# Median brightness under which a frame showing the BROWN DUST logo word is
# its loading screen (logo_loading_dark).  Loading frames 0-22; a bright page
# with the word in its art (人气投票, 241) is not one.
LOADING_LOGO_MEDIAN_MAX = 90
# ...and has almost nothing bright: share of pixels with grey above
# LOADING_LOGO_BRIGHT_GREY.  Loading frames 0-0.4%, also washed out (x0.7 +
# 60); the 人气投票 page dimmed under its 投票券任务 popup has a median of 55
# but its white popup is 17% of the frame (2K 桌面分身 2026-12-14 18:23: the
# dimmed marquee still read 「BROWNDUST」, 94 looks of 「loading」).
LOADING_LOGO_BRIGHT_GREY = 150
LOADING_LOGO_BRIGHT_SHARE_MAX = 0.05


def capped(seconds, limit: float = STUCK_SECONDS) -> float:
    """``seconds`` as a float, never above ``limit``."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return limit
    return min(value, limit)


def moving_limit(seconds: float) -> float:
    """How long a wait of ``seconds`` for a page lasts while no loading screen
    shows: MOVING_MAX_SECONDS at most, or what the player set above
    LOADING_MAX_SECONDS."""
    return seconds if seconds > LOADING_MAX_SECONDS else min(seconds, MOVING_MAX_SECONDS)


# Mean grey change (0-255, on a 1/8 thumbnail) between two looks that counts
# as the scene moving: a walk pans the whole field, idle sparkles and a
# blinking character stay well under it.
SCENE_MOVE_MIN_DIFF = 3.0


def _thumb(frame):
    if frame is None or getattr(frame, "size", 0) == 0 or getattr(frame, "ndim", 0) < 2:
        return None
    small = frame[::8, ::8]
    if small.ndim == 3:
        small = small[..., :3].mean(axis=2)
    return small.astype("float32")


def scene(frame):
    """A small picture of ``frame`` for ``scene_moved`` (None when empty)."""
    return _thumb(frame)


def scene_moved(before, picture, min_diff: float = SCENE_MOVE_MIN_DIFF) -> bool:
    """``picture`` differs from ``before`` as much as a moving scene does."""
    if before is None or picture is None:
        return False
    if before.shape != picture.shape:
        return True
    return float(abs(picture.astype("float32") - before.astype("float32")).mean()) >= min_diff


# Fire and sparks brighten a picture that stands still: the 救赎之塔 altar read
# 3.05-3.7 between two clicks while nothing shifted (0.6 px at most, 4K clone
# 12-27), a walk shifts it by 10 px and more.
FLICKER_MAX_DIFF = 6.0
FLICKER_MAX_SHIFT = 4.0  # 1080 px
# The play area on the thumbnail (share of width and height): the HUD stands
# still in a walk too and would win over the whole picture.
PLAY_AREA = (0.21, 0.26, 0.79, 0.87)


def only_flickers(before, picture) -> bool:
    """The two small pictures differ a little but show the same view: light
    that flickers, not a walk."""
    if before is None or picture is None or before.shape != picture.shape:
        return False
    if float(abs(picture.astype("float32") - before.astype("float32")).mean()) >= FLICKER_MAX_DIFF:
        return False
    import cv2

    height, width = before.shape[:2]
    x0, y0, x1, y1 = (
        round(share * side) for share, side in zip(PLAY_AREA, (width, height, width, height))
    )
    window = cv2.createHanningWindow((x1 - x0, y1 - y0), cv2.CV_32F)
    old, new = (part[y0:y1, x0:x1].astype("float32").copy() for part in (before, picture))
    (dx, dy), response = cv2.phaseCorrelate(old, new, window)
    scale = 1080 / max(1, height)
    return response >= 0.3 and (dx * dx + dy * dy) ** 0.5 * scale <= FLICKER_MAX_SHIFT


def scene_at_press(task):
    """The screen the task saw right before its last press (None if unknown)."""
    return getattr(task, "_scene_at_press", None)


class StillTimer:
    """How long the scene has stood still: a walk or a battle that keeps the
    screen moving is the game working; one that stopped moving is stuck."""

    def __init__(self, min_diff: float = SCENE_MOVE_MIN_DIFF):
        self.min_diff = min_diff
        self.picture = None
        self.since = None

    def reset(self) -> None:
        self.picture = None
        self.since = None

    def still_for(self, frame, now: float) -> float:
        """Seconds since the scene last moved, counting this look."""
        picture = _thumb(frame)
        if picture is None:  # nothing to compare: no sign of movement
            if self.since is None:
                self.since = now
            return now - self.since
        if (
            self.picture is None
            or self.picture.shape != picture.shape
            or float(abs(picture - self.picture).mean()) >= self.min_diff
        ):
            self.picture, self.since = picture, now
        return now - self.since


# One look that misreads (OCR 「v2.38.11」 as 「2.38.11」, 「UID」 as 「JID」)
# must not start a "shown for N s" count over: live 4K 2026-11-09 (#528) only
# 99 of 148 title looks read both corner lines, and a wake tap meant after
# 10 s came after 2 min 20 s.  Gone this long counts as gone.
MISS_GRACE_SECONDS = 3.0


class HeldFor:
    """How long something has kept showing, forgiving short misreads.

    ``look(shown, now)`` returns the seconds it has shown, counted from the
    first look of this showing; a miss shorter than ``grace`` does not end
    the showing (Leo 2026-11-09: one unread look never starts a wait over).
    """

    def __init__(self, grace: float = MISS_GRACE_SECONDS):
        self.grace = grace
        self.since: float | None = None
        self.last_seen: float | None = None

    def reset(self) -> None:
        self.since = None
        self.last_seen = None

    def _lapsed(self, now: float) -> bool:
        return self.last_seen is None or now - self.last_seen > self.grace

    def look(self, shown: bool, now: float) -> float:
        if shown:
            if self.since is None or self._lapsed(now):
                self.since = now
            self.last_seen = now
            return now - self.since
        if self._lapsed(now):
            self.since = None  # last_seen stays: how long it has been gone
        return self.held(now)

    def held(self, now: float) -> float:
        """Seconds shown so far (0 when not showing)."""
        if self.since is None or self._lapsed(now):
            return 0.0
        return now - self.since

    def showing(self, now: float) -> bool:
        """Seen within the grace."""
        return not self._lapsed(now)


# A walk pans the field by far more than the stuck check's threshold: live
# 4K clone 2026-10-27, walking 39-81 a look, standing still at most 2.1, the
# followers and camera settling after arrival 3.1 then 2.3.  Above that
# settling, so the wait ends when the walk does.
WALK_PAN_MIN_DIFF = 8.0


class MotionWatch:
    """Whether the scene keeps moving look after look: a walk pans the whole
    field even when its 「自动移动中」 banner goes unread (YES-BD2 #62, 4K at
    150% with a 1080p window: the walk to the goddess was under way, the
    banner never read, so the tool called it 没开始走 and pressed elsewhere)."""

    def __init__(self, looks: int = 2, min_diff: float = WALK_PAN_MIN_DIFF):
        self.looks = max(1, int(looks))
        self.min_diff = min_diff
        self.picture = None
        self.moves = 0

    def reset(self) -> None:
        self.picture = None
        self.moves = 0

    def moving(self, frame) -> bool:
        """True once the last ``looks`` looks each differed from the one before."""
        picture = _thumb(frame)
        if picture is None:
            self.reset()
            return False
        if scene_moved(self.picture, picture, self.min_diff):
            self.moves += 1
        else:
            self.moves = 0
        self.picture = picture
        return self.moves >= self.looks


def logo_loading_dark(frame) -> bool:
    """The BROWN DUST logo screen is mostly black: the logo word alone is
    no loading screen.  The 人气投票 page (4K 桌面分身 2026-12-14) runs a
    「BROWNDUST2 CHARACTER VOTE」 marquee along its white top edge; read as
    loading, the way home only waited there, 20 minutes, never pressing back.
    Median grey: every saved loading frame 0-22, that page 241.  Dimmed
    under a popup the page is dark too, but the popup is bright: a loading
    screen has almost no bright pixels.  An all-black frame counts (the word
    is the cue, this only rules it out)."""
    try:
        if frame is None:
            return False
        import numpy as np

        pixels = frame[..., :3]
        grey = pixels.mean(axis=2) if pixels.ndim == 3 else pixels
        return (
            float(np.median(grey)) < LOADING_LOGO_MEDIAN_MAX
            and float((grey > LOADING_LOGO_BRIGHT_GREY).mean()) < LOADING_LOGO_BRIGHT_SHARE_MAX
        )
    except (AttributeError, TypeError, IndexError, ValueError):
        return False


def is_loading_dark(frame) -> bool:
    """The black loading screen; an all-zero frame is a blank test frame."""
    try:
        if frame is None or not frame.any():
            return False
        import numpy as np

        from src.utils.server_notice import box_shown  # it reads dialogs: not at import

        if float(np.percentile(frame[..., :3], 95)) >= LOADING_DARK_P95:
            return False
        return not box_shown(frame)  # the game's notice over the black: it waits for a press
    except (AttributeError, TypeError, IndexError, ValueError):
        return False


# Reads a frame and says what marks it as a loading screen ("94%", "加载"),
# "" when nothing does.  The running task sets it (BaseBD2Task.capture_frame)
# so every wait asks it before giving up, without an OCR on every look.
_loading_reader = None


def set_loading_reader(reader) -> None:
    global _loading_reader
    _loading_reader = reader


def read_loading_sign(frame) -> str:
    reader = _loading_reader
    if reader is None or frame is None:
        return ""
    try:
        return str(reader(frame) or "")
    except Exception as exc:
        # The task being stopped must still stop the wait.
        if type(exc).__name__ in ("TaskDisabledException", "FinishedException"):
            raise
        return ""


# Reads a frame's screen for a known popup (src/utils/known_popups: a season
# reward overlay, the 公告 list...) and closes it with its harmless press;
# True when one was closed.  The running task sets it, like the loading
# reader, so every page wait closes a popup that covers the page it waits
# for (live 2K 2026-10-22: 魔兽追踪者赛季奖励 over 餐厅 stopped 一键日常 for
# 45 s; only the next run's recovery closed it).
_popup_closer = None
# A page wait looks for such a popup once it has waited this long without its
# page, and again after each further stretch; at most POPUP_CLOSES_MAX closes.
POPUP_LOOK_SECONDS = 4.0
POPUP_CLOSES_MAX = 3


def set_popup_closer(closer) -> None:
    global _popup_closer
    _popup_closer = closer


def close_popup() -> bool:
    closer = _popup_closer
    if closer is None:
        return False
    try:
        return bool(closer())
    except Exception as exc:
        if type(exc).__name__ in ("TaskDisabledException", "FinishedException"):
            raise
        return False


def _percent(sign: str) -> int | None:
    """The number of a loading sign like "94%", None for a word or nothing."""
    digits = sign[:-1] if sign.endswith("%") else ""
    return int(digits) if digits.isdigit() else None


def loads_on(check, capture, sleep, poll: float = 0.5):
    """MOVING_MAX_SECONDS brought nothing: a loading screen that shows now is
    waited for up to LOADING_MAX_SECONDS in all.  What ``check`` gives first,
    None at once when nothing loads."""
    from src.utils.mouse_guard import clock

    end_at = clock() + LOADING_MAX_SECONDS - MOVING_MAX_SECONDS
    loading_at = None
    while clock() < end_at:  # 自己等：只等加载画面，不在加载就马上停
        frame = capture()
        now = clock()
        if is_loading_dark(frame) or read_loading_sign(frame):
            loading_at = now
        elif loading_at is None or now - loading_at >= STUCK_SECONDS:
            return None
        sleep(poll)
        found = check()
        if found:
            return found
    return None


class ProgressWait:
    """A wait that ends after STUCK_SECONDS without progress, or after
    LOADING_MAX_SECONDS in all (longer while a loading ring's percent still
    moves, LOADING_MORE_ROUNDS).  A loading screen or a moving picture is
    progress; a still screen that is not the target is not (卡死／辨識不到).
    One that only moves, and shows no loading screen, ends after
    MOVING_MAX_SECONDS (after ``cap`` when the player set a longer one).

    With ``before`` (the screen right before the press, ``scene_at_press``),
    a still screen that the press changed is loading and stops only after
    CHANGED_LOAD_SECONDS; one the press left as it was (按了没反应) after
    ``stuck``.

    With ``popups``, a popup covering the page (``close_popup``) is closed
    every POPUP_LOOK_SECONDS the page has not come, and the wait goes on."""

    def __init__(
        self,
        now: float,
        stuck: float = STUCK_SECONDS,
        cap: float = LOADING_MAX_SECONDS,
        before=None,
        popups: bool = False,
    ):
        self.still = StillTimer()
        self.stuck = stuck
        self.cap_at = now + cap
        self.moving_until = now + max(moving_limit(cap), stuck)
        self.sign_missed = False
        self.before = before
        self.rounds_left = LOADING_MORE_ROUNDS
        self.percent: int | None = None  # the ring's percent at an earlier look
        self.percent_look_at = now + LOADING_PERCENT_LOOK_SECONDS
        self.popup_look_at = now + POPUP_LOOK_SECONDS if popups else None
        self.popup_closes = 0

    def over(self, frame, now: float, loading: bool = False) -> bool:
        if now >= self.cap_at:
            if not self._percent_moved(frame, loading):
                return True
            self.rounds_left -= 1
            self.cap_at = now + LOADING_MAX_SECONDS
            self.still.reset()
            return False
        if now >= self.percent_look_at:
            self.percent_look_at = now + LOADING_PERCENT_LOOK_SECONDS
            if self.percent is None and not loading:
                self.percent = _percent(read_loading_sign(frame))
        if loading:
            self._seen_loading(now)
            self.still.reset()
            return False
        if now >= self.moving_until and self._only_moves(frame, now):
            return True
        if self._closed_popup(now):
            self.still.reset()
            return False
        limit = self.stuck
        if self.before is not None and scene_moved(self.before, _thumb(frame)):
            limit = max(limit, CHANGED_LOAD_SECONDS)
        if self.still.still_for(frame, now) < limit:
            return False
        # Leo 2026-10-20 「10秒限制 不該在這種時候」: a still screen that shows
        # the loading ring's percent or a loading word is loading, not stuck.
        if read_loading_sign(frame):
            self._seen_loading(now)
            self.still.reset()
            return False
        return True

    def _seen_loading(self, now: float) -> None:
        """Loading: the page it ends in gets its STUCK_SECONDS to show."""
        self.moving_until = max(self.moving_until, now + STUCK_SECONDS)
        self.sign_missed = False

    def _only_moves(self, frame, now: float) -> bool:
        """MOVING_MAX_SECONDS are over: no loading percent or word is on the
        screen either, in two looks (one may be misread)."""
        if read_loading_sign(frame):
            self._seen_loading(now)
            return False
        if self.sign_missed:
            return True
        self.sign_missed = True
        self.moving_until = now + MISS_GRACE_SECONDS
        return False

    def _percent_moved(self, frame, loading: bool) -> bool:
        """The time is up: has the loading ring's percent moved since it was
        last read?  The black screen that follows the ring counts as moved."""
        if self.rounds_left <= 0 or self.percent is None:
            return False
        before, self.percent = self.percent, _percent(read_loading_sign(frame))
        if self.percent is None:
            return loading
        return self.percent != before

    def _closed_popup(self, now: float) -> bool:
        if self.popup_look_at is None or now < self.popup_look_at:
            return False
        if self.popup_closes >= POPUP_CLOSES_MAX:
            return False
        closed = close_popup()
        self.popup_look_at = now + POPUP_LOOK_SECONDS
        if closed:
            self.popup_closes += 1
        return closed


def load_wait(now: float, seconds, before=None, popups: bool = True) -> ProgressWait:
    """A wait for a page that comes after a loading screen (Leo 2026-10-15
    「你單純等載入怎麼可以改成只等10秒」): ``seconds`` (a saved setting) or
    LOADING_MAX_SECONDS in all, whichever is longer; it gives up sooner only
    on a screen that only moves (MOVING_MAX_SECONDS) or stands still, not
    loading, for STUCK_SECONDS (or the shorter ``seconds``), or CHANGED_LOAD_SECONDS when ``before`` shows the
    press changed the screen.  A popup covering the page is closed on the
    way (``popups``; off for a wait whose page is itself a result overlay)."""
    seconds = max(0.0, float(seconds))
    return ProgressWait(
        now,
        stuck=min(seconds, STUCK_SECONDS),
        cap=max(seconds, LOADING_MAX_SECONDS),
        before=before,
        popups=popups,
    )
