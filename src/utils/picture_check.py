"""Before and during a run: the captured picture lies exactly over the game.

Five times the picture or the window was not what the tool took it for, each
time from another cause, and each fix covered that one only: the game put its
window back to its own size (#756), black bars (#788, #928), a window one or
two pixels short (YES-BD2 #171), a window that refuses its size (#214), a
maximised window made smaller (#227: everything 11 px too high).  Leo
2027-01-02: 「這種類似的感覺修很多次都修不好」.

So the result is looked at, not the causes: Windows draws the window's own
area into a second picture (bitblt_gdi.window_picture) and picture_shift says
how far the capture is off.  Looked at when a run starts, when the window or
the capture's size changed, and every few minutes.

* off: put right by itself (out of 「maximised」, size and frame set again,
  capture started anew), looking again after each;
* still off by STOP_LEAST or more, and the screen itself says the same: the
  run stops with the player's part and a picture.  Nothing is pressed any
  more, as every press would land beside its place;
* still off by less: logged, the run goes on, and the same small one is not
  repaired again.  A wrong stop would take the whole tool from a player;
* the screen says something else: the window's own picture is not to be
  trusted on this PC, no more looks until the tool is opened again;
* no answer (a dark or moving page, a PC where Windows does not draw the
  game): the run goes on as before.  Only a shift measured twice alike counts.
"""

from __future__ import annotations

import threading
import time

from ok.util.logger import Logger

from src.utils import player_fix
from src.utils.frozen_screen import PictureOff
from src.utils.picture_shift import Shift, find_shift

logger = Logger.get_logger(__name__)

# The capture follows a new window size after 0.8 s (ResizeStabilityGate).
SETTLE_SECONDS = 1.2
AGAIN_SECONDS = 300.0
# No answer on this page: another look this much later, a few times.
RETRY_SECONDS = 4.0
RETRIES = 8
# The run's start: looks before the first press.
START_LOOKS = 3
# The smallest shift that broke anything was 11 px (#227), 8 px on our own PC.
STOP_LEAST = 6
# A picture that is put right and goes off again and again is not run on.
REPAIRS_MOST = 3

_state: dict = {}
_repairs = {"count": 0}
# For as long as the tool is open: small shifts no repair helped against, and
# whether the two other pictures contradicted each other.
_learned: dict = {"small": set(), "doubted": False}
# A wait inside a look may take pictures itself: they are not looked at.
_busy = threading.Lock()


def _fresh(key=None, at: float = 0.0) -> None:
    _state.clear()
    _state.update(key=key, next=at, tries=0, stopped="")


_fresh()


def stopped() -> str:
    """Why the run was stopped here; "" when it was not."""
    return str(_state.get("stopped") or "")


def _parts(task):
    manager = getattr(getattr(task, "executor", None), "device_manager", None)
    return getattr(manager, "capture_method", None), getattr(manager, "hwnd_window", None)


def _maximised(hwnd: int) -> bool:
    """The same sizes can be right or off: it depends on this (2K 2027-01-02)."""
    try:
        from src.ui.manual_resolution import Win32WindowBackend

        return bool(Win32WindowBackend().is_maximized(hwnd))
    except Exception:
        return False


def _key(task) -> tuple | None:
    """What a shift can come from: another one is looked at anew.  None
    without a game window (a test's task, an emulator)."""
    capture, window = _parts(task)
    hwnd = getattr(window, "hwnd", 0)
    if capture is None or type(hwnd) is not int or hwnd <= 0:
        return None
    raw = getattr(capture, "last_size", None)
    return (
        hwnd,
        *(getattr(window, name, 0) for name in (
            "window_width", "window_height", "width", "height", "scaling"
        )),
        int(getattr(raw, "Width", 0) or 0),
        int(getattr(raw, "Height", 0) or 0),
        _maximised(hwnd),
    )


def measure(task, *, screen: bool = False) -> Shift | None:
    """One look.  The capture's own frame with its black bars cut is laid
    over the same part of the window's picture; ``screen``: of what the
    screen shows there."""
    from src.compat import bitblt_gdi, letterbox_capture

    draw = bitblt_gdi.screen_picture if screen else bitblt_gdi.window_picture

    capture, window = _parts(task)
    try:
        first = capture.get_frame()
        whole = letterbox_capture.window_size(capture)
        if first is None or whole is None:
            return None
        drawn = draw(int(window.hwnd), *whole)
        later = capture.get_frame()
        if drawn is None or later is None:
            return None
        left, top = letterbox_capture.to_client(capture, 0, 0)
        height, width = first.shape[:2]
        return find_shift(first, drawn[top : top + height, left : left + width], later)
    except Exception as exc:
        logger.info(f"picture check: no answer ({exc})")
        return None


def _from_screen(task) -> Shift | None:
    """The second witness before a stop: the game is brought to the front and
    the screen is read.  None when it can not be seen there."""
    front = getattr(task, "_bring_game_to_foreground", None)
    try:
        if callable(front):
            front()
    except Exception as exc:
        logger.info(f"picture check: the game does not come to the front ({exc})")
    return measure(task, screen=True)


def _size(shift: Shift) -> int:
    return max(abs(shift.dx), abs(shift.dy))


def _alike(one: Shift, other: Shift) -> bool:
    return abs(one.dx - other.dx) <= 1 and abs(one.dy - other.dy) <= 1


def _sure(task, look, sleep) -> Shift | None:
    """A shift counts only when the next look says the same."""
    shift = look(task)
    if shift is None or not shift.off:
        return shift
    sleep(0.3)
    again = look(task)
    if again is None or not again.off:
        return again
    return again if _alike(again, shift) else None


def _start_capture_anew(task) -> None:
    from src.compat.windows_graphics import start_again

    capture, _window = _parts(task)
    close = getattr(capture, "close", None)
    if callable(close):
        close()
        start_again(capture)


def _remedies():
    from src.utils import game_size

    return (
        ("重新调整游戏窗口", lambda task: game_size.set_again(getattr(task, "executor", None))),
        ("重新接游戏画面", _start_capture_anew),
    )


def _put_right(task, shift: Shift, look, sleep, remedies) -> Shift | None:
    """None: put right, or not to be seen right now; else how far it still is off."""
    now = shift
    for name, remedy in remedies:
        try:
            why = remedy(task)
        except Exception as exc:
            why = repr(exc)
        if why:
            task.log_info(f"{name}没有成功：{why}")
        sleep(SETTLE_SECONDS)
        seen = _sure(task, look, sleep)
        if seen is None:
            # Changed by the remedy and no answer: the next looks decide.
            task.log_info(f"{name}后还看不出画面有没有对齐，等一下再看。")
            return None
        if not seen.off:
            task.log_info(
                f"截图和游戏画面没有对齐（左右 {shift.dx}、上下 {shift.dy} 像素），"
                f"{name}后已经对齐，接着做。"
            )
            return None
        now = seen
        task.log_info(f"{name}后还是没有对齐（左右 {now.dx}、上下 {now.dy} 像素）。")
    return now


def _goes_on(task, shift: Shift, witness, sleep) -> bool:
    """A shift that stays: does the run go on all the same?"""
    if _size(shift) < STOP_LEAST:
        _learned["small"].add(shift)
        task.log_info(
            f"截图和游戏画面差 {_size(shift)} 个像素，调不掉；差得很少，照常做，不再调整。"
        )
        return True
    seen = witness(task)
    if seen is None:
        sleep(0.3)
        seen = witness(task)
    logger.info(f"picture check: window says {shift}, screen says {seen}")
    if seen is None or _alike(seen, shift):
        return False
    _learned["doubted"] = True
    task.log_info("两种对照画面的说法不一样，没办法确定截图有没有对齐，照常做，不再比对。")
    return True


def _stop(task, shift: Shift) -> None:
    picture = _picture(task)
    line = player_fix.say(
        task,
        f"截图和游戏画面没有对齐（差 {_size(shift)} 个像素），"
        "继续跑会点错地方，所以先停下来",
        "请先把游戏关掉，重新打开游戏，再按一次开始",
        no_redo=True,
        frame=picture,
    )
    _stopped_with(line)


def _stopped_with(line: str) -> None:
    from src.tasks import problem_report

    problem_report.keep_fix(line)
    _state["stopped"] = player_fix.strip(line)


def _picture(task):
    capture, _window = _parts(task)
    try:
        return capture.get_frame()
    except Exception as exc:
        logger.warning(f"picture check: no picture kept ({exc})")
        return None


def look(task, **how) -> bool:
    """On every picture of a run; almost always only a few comparisons.

    True when the window or the capture was just put right (take a new
    picture).  PictureOff when it could not be."""
    if not _busy.acquire(blocking=False):
        return False
    try:
        return _look(task, **how)
    finally:
        _busy.release()


def _look(
    task,
    *,
    measure=measure,
    sleep=None,
    monotonic=time.monotonic,
    remedies=None,
    witness=_from_screen,
) -> bool:
    from src.tasks import problem_report

    key = _key(task)
    if key is None or problem_report.is_trigger(task):
        return False
    now = monotonic()
    if key != _state["key"]:
        _fresh(key, now + SETTLE_SECONDS)
    if _state["stopped"]:
        raise PictureOff(_state["stopped"])
    if now < _state["next"] or _learned["doubted"]:
        return False
    sleep = sleep or task.sleep
    shift = _sure(task, measure, sleep)
    if shift is None:
        _state["tries"] += 1
        given_up = _state["tries"] >= RETRIES
        later = AGAIN_SECONDS if given_up else RETRY_SECONDS
        _state["next"] = monotonic() + later  # 自己等：no wait, when to look again
        if given_up:
            _state["tries"] = 0
        return False
    if not shift.off or any(_alike(shift, known) for known in _learned["small"]):
        _state.update(tries=0, next=monotonic() + AGAIN_SECONDS)
        return False
    _repairs["count"] += 1
    left: Shift | None = shift
    if _repairs["count"] <= REPAIRS_MOST:
        left = _put_right(task, shift, measure, sleep, remedies or _remedies())
    if left is None or _goes_on(task, left, witness, sleep):
        _fresh(_key(task), monotonic() + RETRY_SECONDS)
        return True
    _fresh(_key(task))
    _stop(task, left)
    raise PictureOff(_state["stopped"])


def before_run(task, *, sleep=None, monotonic=time.monotonic, **how) -> None:
    """Before the first press of a run.  A picture that stays off is raised
    by the run's first capture, where the run can end properly."""
    _repairs["count"] = 0
    if _key(task) is not None:
        _picture(task)  # the capture's own size is known after its first frame
    key = _key(task)
    _fresh(key)
    if key is None:
        return
    for attempt in range(START_LOOKS):
        try:
            look(task, sleep=sleep, monotonic=monotonic, **how)
        except PictureOff:
            return
        if not _state["tries"]:
            return
        if attempt + 1 < START_LOOKS:
            (sleep or task.sleep)(0.5)
            _state["next"] = monotonic()
