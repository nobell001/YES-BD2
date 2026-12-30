"""Press a game button and only count it once the screen shows it worked.

Lost presses were the most common kind of failure: a slow or busy game drops
a click, the tool moves on as if it had worked, and either records a false
success or stops later somewhere unrelated.  Every press that matters goes
through ``press_and_confirm``:

1. press, then wait for ``confirmed()`` (always looked at at least once);
2. not confirmed: keep looking for ``retry_after`` (Leo: 1.5 s) more, and
   press once more when the screen from before the press is still shown;
3. still not confirmed: report it as not confirmed and let the caller decide
   (retry from home, stop, mark the item unfinished).

While the game waits for its server it takes no click, and the result comes
when the server answers (YES-BD2 #171): ``waiting`` looks for that and waits
it out before any second press.

A step that shows no answer at all is looked at for PATIENCE_SECONDS in all
(``keep_looking``, Leo 2026-12-30 「觸發補按的時間可以短一點 整體等待時間長一點」).
``eager`` presses again sooner and more often on the way, only for a press the
game answers by itself, without its server, and that does no harm twice (✕, a
tab, a row in a list).  A page that has to load may come 5-7 s after a press
that was taken, so a press that opens one, claims, spends or flips a switch
keeps its one re-press, made after SECOND_PRESS_SECONDS, and is only looked at
longer.

A second press is only made while ``still_before()`` says the screen has not
moved on, so a press that did work late is never repeated.  Presses that can
spend something (purchases, stamina, battles) pass ``retries=0``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, TypeVar

from src.utils.mouse_guard import clock as monotonic  # 等玩家鼠标停下的时间不算

RETRY_AFTER_SECONDS = 1.5
CONFIRM_TIMEOUT_SECONDS = 3.0
POLL_SECONDS = 0.25
# A cue not seen yet gets this much more looking before it counts as absent:
# slow PCs draw late (Leo 2026-10-10 「都可以適當加個1~2秒等看看」「但不要有
# 已經判斷到 又空等的情況」).  A cue that is read ends the wait at once.
# Leo 2026-10-12 「2秒改5秒」: slow PCs get 5 s.
SLOW_PC_GRACE_SECONDS = 5.0

# From the first press on, a press without any answer is looked at this long
# before it counts as failed (Leo 2026-12-30 「10秒是有點太短 改25秒以上」).
PATIENCE_SECONDS = 25.0
# A press that was taken may show its page 5-7 s late (2K 2026-12-23, slow PCs):
# the second press comes no sooner than this after the one before it, or it
# would switch back, or land on the page that comes.
SECOND_PRESS_SECONDS = 8.0
# ``eager``: the first look, then the further presses, seconds after the first.
EAGER_FIRST_SECONDS = 3.0
EAGER_PRESSES_AT = (8.0, 15.0)

T = TypeVar("T")


def wait_for(
    check: Callable[[], T],
    timeout: float,
    *,
    sleep: Callable[[float], object],
    poll: float = POLL_SECONDS,
    clock: Callable[[], float] = monotonic,
) -> T | None:
    """First truthy ``check()`` within ``timeout`` seconds, else None.

    The check always runs at least once, also with ``timeout=0`` or when the
    previous step overran: a wait that never looks would report "not there"
    without having looked.
    """
    end_at = clock() + max(0.0, timeout)
    while True:
        result = check()
        if result:
            return result
        if clock() >= end_at:
            return None
        sleep(poll)


SERVER_WAIT = "server-wait"


@dataclass(frozen=True)
class PressOutcome:
    confirmed: bool
    presses: int
    # confirmed | confirmed-after-retry | late | moved-on | not-confirmed
    # | server-wait (the game still waited for its server: SERVER_WAIT)
    reason: str

    def __bool__(self) -> bool:
        return self.confirmed


def press_and_confirm(
    label: str,
    press: Callable[[], object],
    confirmed: Callable[[], object],
    *,
    sleep: Callable[[float], object],
    log: Callable[[str], object],
    still_before: Callable[[], object] | None = None,
    timeout: float = CONFIRM_TIMEOUT_SECONDS,
    retry_after: float = RETRY_AFTER_SECONDS,
    retries: int = 1,
    poll: float = POLL_SECONDS,
    clock: Callable[[], float] = monotonic,
    waiting: Callable[[Callable[[], object]], str] | None = None,
    eager: bool = False,
    resting: Callable[[], object] | None = None,
    second_at: float = SECOND_PRESS_SECONDS,
) -> PressOutcome:
    """Press, confirm on screen, re-press once while nothing changed.

    ``still_before`` must say whether the screen from before the press is
    still shown; without it no second press is made.

    ``waiting(confirmed)``: "none" (the game waits for nothing), "done"
    (confirmed while waiting), "gone" (it stopped waiting) or "stuck" (still
    waiting after its limit: a press would be ignored, so none is made).

    ``eager``: the second press comes after EAGER_FIRST_SECONDS at the latest
    (see the module's note; ``keep_looking`` makes the further ones).

    ``second_at``: seconds between a press and the next one at least (a page
    may come late, SECOND_PRESS_SECONDS); 0 only where a second press does no
    harm and "nothing changed" has another way out at once.

    ``resting``: no answer and the screen as it was, then ``keep_looking`` goes
    on inside this context manager (frozen_screen.resting: its own end counts).
    The tasks' own ``press_and_confirm`` does that itself.
    """
    since = clock()
    if eager:
        timeout, retry_after = min(timeout, EAGER_FIRST_SECONDS), 0.0
    elif still_before is not None:
        retry_after = max(retry_after, second_at - timeout)
    presses = 0
    for attempt in range(max(0, retries) + 1):
        if attempt:
            if still_before is None:
                break
            # A slow page may still come (2K 2026-12-23: the guild page took
            # 5 to 7 s instead of under 3).  The log used to announce a second
            # press here that was then never made.
            if retry_after:
                log(f"{label}：还没看到结果，再看{retry_after:g}秒。")
            if wait_for(confirmed, retry_after, sleep=sleep, poll=poll, clock=clock):
                log(f"{label}：画面出来得比较慢，按{presses}次就有反应，不用补按。")
                return PressOutcome(True, presses, "late")
            if not still_before():
                log(f"{label}：画面已经不是按之前的样子，不再补按（未确认）。")
                return PressOutcome(False, presses, "moved-on")
            log(f"{label}：画面没变，补按一次。")
        press()
        presses += 1
        if wait_for(confirmed, timeout, sleep=sleep, poll=poll, clock=clock):
            reason = "confirmed" if presses == 1 else "confirmed-after-retry"
            return PressOutcome(True, presses, reason)
        state = waiting(confirmed) if waiting is not None else "none"
        if state == "done" or (
            state == "gone" and wait_for(confirmed, timeout, sleep=sleep, poll=poll, clock=clock)
        ):
            return PressOutcome(True, presses, "late")
        if state == "stuck":
            return PressOutcome(False, presses, SERVER_WAIT)
    log(f"{label}：按了{presses}次都没看到结果（未确认）。")
    outcome = PressOutcome(False, presses, "not-confirmed")
    if resting is None or still_before is None or retries <= 0:
        return outcome
    with resting():
        return keep_looking(
            label,
            press,
            confirmed,
            still_before,
            outcome,
            since=since,
            sleep=sleep,
            log=log,
            poll=poll,
            clock=clock,
            waiting=waiting,
            eager=eager,
        )


def keep_looking(
    label: str,
    press: Callable[[], object],
    confirmed: Callable[[], object],
    still_before: Callable[[], object],
    outcome: PressOutcome,
    *,
    since: float,
    sleep: Callable[[float], object],
    log: Callable[[str], object],
    poll: float = POLL_SECONDS,
    clock: Callable[[], float] = monotonic,
    waiting: Callable[[Callable[[], object]], str] | None = None,
    eager: bool = False,
) -> PressOutcome:
    """The rest of PATIENCE_SECONDS (counted from ``since``, the first press)
    after ``outcome`` came to nothing with the screen as it was: a late answer
    still counts.  ``eager`` presses again at EAGER_PRESSES_AT, each only while
    the screen from before is still shown and the game is not waiting for its
    server."""
    presses, marks = outcome.presses, list(EAGER_PRESSES_AT) if eager else []
    if clock() - since >= PATIENCE_SECONDS:
        return outcome
    log(f"{label}：还是没反应，继续看到满{PATIENCE_SECONDS:g}秒。")
    while clock() - since < PATIENCE_SECONDS:
        if confirmed():
            log(f"{label}：等了{clock() - since:.0f}秒才有反应。")
            return PressOutcome(True, presses, "late")
        if marks and clock() - since >= marks[0]:
            marks.pop(0)
            state = waiting(confirmed) if waiting is not None else "none"
            if state == "done":
                return PressOutcome(True, presses, "late")
            if state == "stuck":
                return PressOutcome(False, presses, SERVER_WAIT)
            if state == "gone":
                continue  # the answer comes now: look first
            if still_before():
                log(f"{label}：画面没变，第{presses}次补按。")
                press()
                presses += 1
            else:
                marks = []  # it moved on: no more presses
        sleep(poll)
    log(f"{label}：{PATIENCE_SECONDS:g}秒内按了{presses}次都没看到结果（未确认）。")
    return PressOutcome(False, presses, "not-confirmed")
