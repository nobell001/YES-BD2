"""See the next screen, let it stand still, then go on.

Leo 2026-12-12 (跑商 fixed waits, 36.5 of 62.5 s on the 4K clone):
「固定等待 修掉有關係嗎 因為考量到有人本來網路就會較慢」
「應該改成 看到下一個畫面後 在等待0.1~0.3秒 再走 比較穩」
「但會不會按鈕還沒確定 就急著按 導致失敗」 → 「好 那就改」.

So a fixed sleep after a press becomes:

1. look every SETTLE_POLL_SECONDS for the screen that comes next;
2. it counts once two looks in a row show it on the same picture (nothing
   still sliding in or fading: ``scene_moved`` under SCENE_MOVE_MIN_DIFF), or
   on MOVING_HITS looks in a row when the page itself keeps moving (an idle
   portrait, sparkles), so a moving page is never waited out;
3. then a random SETTLE_MIN_SECONDS-SETTLE_MAX_SECONDS pause, and on.

Every wait is given at least the old fixed sleep plus the look that followed
it, and when the screen has not settled by then the caller goes on exactly as
the old code did after its sleep: a slow PC or network never gets less time.

Fewer reads (Leo 2026-12-14 「跑商能不能優化 讀字不要那麼頻繁」): the check is
mostly an OCR read (~0.1-0.3 s of CPU each), and it ran on every look.  Now
the cheap picture compare goes first:

- while the picture keeps moving, the check runs only every MOVING_CHECK_EVERY
  looks (a page sliding in is not ready; an animated page still passes, on
  MOVING_CHECK_HITS checks in a row, as soon as before);
- once it stands still, one check decides: shown on a picture that equals the
  look before is settled at once;
- a still picture the check said no to is not read again on the very next
  look (the same picture reads the same); every STILL_RECHECK_LOOKS looks it
  is, for a change too small for the picture compare;
- the last look before giving up is always checked.
"""

from __future__ import annotations

import random
from typing import Callable, Generic, TypeVar

from src.utils.mouse_guard import clock as monotonic
from src.utils.wait_limits import scene, scene_moved

SETTLE_MIN_SECONDS = 0.1
SETTLE_MAX_SECONDS = 0.3
SETTLE_POLL_SECONDS = 0.15
SETTLE_HITS = 2
# A page that keeps moving (an animated portrait) counts after this many
# looks in a row that all show it.
MOVING_HITS = 4
# While the picture moves, the check runs on every this-many-th look; it
# counts after MOVING_CHECK_HITS such checks in a row (= MOVING_HITS looks).
MOVING_CHECK_EVERY = 2
MOVING_CHECK_HITS = MOVING_HITS // MOVING_CHECK_EVERY
# A still picture the check said no to is read again on every this-many-th look.
STILL_RECHECK_LOOKS = 2

T = TypeVar("T")


def settle_pause(
    sleep: Callable[[float], object],
    rand: Callable[[float, float], float] = random.uniform,
) -> float:
    """The 0.1-0.3 s pause after the next screen stood still."""
    pause = float(rand(SETTLE_MIN_SECONDS, SETTLE_MAX_SECONDS))
    pause = min(SETTLE_MAX_SECONDS, max(SETTLE_MIN_SECONDS, pause))
    sleep(pause)
    return pause


class Settled(Generic[T]):
    """A look that is true only once the screen it checks has settled.

    ``capture()`` takes a picture, ``check(frame)`` says whether it shows the
    next screen (any truthy value, returned as is).  Each call is one look;
    the check runs only on the looks that need it (module notes).
    """

    def __init__(
        self,
        capture: Callable[[], object],
        check: Callable[[object], T],
        *,
        hits: int = SETTLE_HITS,
        moving_hits: int = MOVING_HITS,
    ):
        self.capture = capture
        self.check = check
        self.hits = max(1, hits)
        self.moving_hits = max(self.hits, moving_hits)
        self.checks = 0
        self.reset()

    def reset(self) -> None:
        self.picture = None
        self.result = None
        self.frame = None
        self.moving = 0
        self.moving_shown = 0
        # Looks since a still picture was checked and said no (None: none).
        self.still_no = None
        self.last_checked = False

    def _check(self, frame) -> T:
        self.checks += 1
        self.last_checked = True
        return self.check(frame)

    def __call__(self) -> T | None:
        frame = self.capture()
        picture = scene(frame)
        still = self.picture is not None and picture is not None and not scene_moved(
            self.picture, picture
        )
        self.picture = picture
        self.frame = frame
        self.last_checked = False
        if still:
            self.moving = 0
            self.moving_shown = 0
            if self.still_no is not None and self.still_no + 1 < STILL_RECHECK_LOOKS:
                self.still_no += 1
                return None  # the same still picture read no a look ago
            result = self._check(frame)
            if result:
                self.result = result
                return result  # shown on a picture equal to the look before
            self.still_no = 0
            return None
        self.still_no = None
        self.moving += 1
        if self.moving % MOVING_CHECK_EVERY:
            return None
        result = self._check(frame)
        if not result:
            self.moving_shown = 0
            return None
        self.moving_shown += 1
        self.result = result
        if self.moving_shown * MOVING_CHECK_EVERY >= self.moving_hits:
            return result  # an animated page that keeps showing it
        return None

    def last_look(self) -> T | None:
        """Before giving up: the last picture, checked if its look did not."""
        if self.last_checked or self.frame is None:
            return None
        return self._check(self.frame) or None


def wait_settled(
    capture: Callable[[], object],
    check: Callable[[object], T],
    timeout: float,
    *,
    sleep: Callable[[float], object],
    poll: float = SETTLE_POLL_SECONDS,
    clock: Callable[[], float] = monotonic,
    rand: Callable[[float, float], float] = random.uniform,
    pause: bool = True,
) -> T | None:
    """``check``'s result once the next screen settled (then the 0.1-0.3 s
    pause), else None after ``timeout``.  Looks at least twice."""
    look = Settled(capture, check)
    end_at = clock() + max(0.0, timeout)
    looks = 0
    while True:
        result = look()
        looks += 1
        if result:
            if pause:
                settle_pause(sleep, rand)
            return result
        if looks >= 2 and clock() >= end_at:
            result = look.last_look()
            if result and pause:
                settle_pause(sleep, rand)
            return result
        sleep(poll)


class ReadWhenMoved(Generic[T]):
    """``read(frame)`` again only when the picture moved since the last read
    (Leo 2026-12-14 「讀字不要那麼頻繁」): a still screen reads the same, so the
    last result stands for one look; the look after it reads again anyway,
    for a change too small for the picture compare."""

    def __init__(
        self,
        read: Callable[[object], T],
        reuse: int = STILL_RECHECK_LOOKS - 1,
        reuse_if: Callable[[T], bool] | None = None,
    ):
        """``reuse_if(value)``: only such a last result stands for a look
        (say, the page still shown); any other is read again every look."""
        self.read = read
        self.reuse = max(0, reuse)
        self.reuse_if = reuse_if
        self.reads = 0
        self.picture = None
        self.value: T | None = None
        self.skipped = 0
        self.has = False

    def __call__(self, frame) -> T:
        picture = scene(frame)
        if (
            self.has
            and self.skipped < self.reuse
            and (self.reuse_if is None or self.reuse_if(self.value))
            and picture is not None
            and self.picture is not None
            and not scene_moved(self.picture, picture)
        ):
            self.skipped += 1
            return self.value
        self.value = self.read(frame)
        self.reads += 1
        self.picture = picture
        self.skipped = 0
        self.has = True
        return self.value
