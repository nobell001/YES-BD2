"""Game sizes the tool is built and tested for, and what happens on others.

A player on 2026-10-09 ran the game in a smaller window: the tool started
anyway (ok-script accepts any 16:9 size from 1280x720 up), the shrunken
cartridge numbers and buttons were never recognised, and 跑图 slid the
cartridge bar and clicked the map's back button for minutes on end.  Leo
(2026-10-09) chose 「提醒但照跑」, then asked for it to be solved, not only
warned about (the player's window was 1467x824).  So a run first sets the
game to 1920x1080 itself, the way 首页「游戏窗口大小」「调整」 does, and
warns only when that cannot be done (a screen smaller than 1920x1080).

A player on 2026-11-27: 「开自动会自己把窗口变成全屏，能不能窗口」.  On a
1920x1080 screen a framed 1920x1080 window does not fit above the taskbar,
so the resize takes the title bar off and the game covers the whole screen
(a maximised game window there is 1920x1009 or so, also too small).  The
size is still needed for the run, so when the run ends the window is put
back exactly as it was (``fixed_for_run``), and the notice says so.

A player on 2026-12-04: 「自选分辨率能加一个记忆功能吗」.  They keep the game
at 2K in a window and had to pick 2K and press 「调整」 again and again: the
tool kept no choice (the list started at 1080p each time) and a game opened
again comes up at its own size.  So a size set with 「调整」 is saved here
(``remember_size``) and the 首页 card sets each newly opened game window to
it once (``SavedSizeWatch``).

A player on 2026-12-05: 「我现在用那个系统镜像，怎么会把我游戏搞全屏，怎么设置都换不回来
窗口化」.  In 桌面分身 the tool pressed Alt+Enter on a windowed game (a framed
1920x1080 window does not fit the 1920x1080 clone screen), and again after
the player put 画面模式 back to 窗口模式.  Alt+Enter changes the game's own
setting, most likely kept on the normal desktop too (same Windows user).
Now nothing presses Alt+Enter: in the clone a run lays such a window over
the clone's screen without a title bar and gives it back when the run ends
(``cover_clone_screen``), the same way as the 1080p case above.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import time
from pathlib import Path

from src.compat.safe_json import write_text_atomic
from src.utils import player_fix

SUPPORTED_SIZES = ((1920, 1080), (2560, 1440), (3840, 2160))
# The smallest supported size: the one most screens fit, and it takes the
# least of the screen from a player who wanted a small window.
FIX_SIZE = (1920, 1080)
# The picture the tool captures follows the new window size within a frame
# or two; give it this long before the run starts.
FIX_SETTLE_SECONDS = 3.0
# A capture follows a window whose size stays the same but whose edges change
# after 0.7-0.8 s (#227's log); looked at every 0.2 s.
HALF_MAXIMISED_LOOKS = 6
# A window sized by hand can be a pixel or two off.  Close enough not to warn,
# not close enough to leave (``near_size``).
TOLERANCE = 2
# One notice is enough while the batch's children and the scheduler's
# retries each start on the same window.
NOTIFY_GAP_SECONDS = 600.0

_last_notified = {"at": 0.0}
# A resize that failed is not tried again for each child of the same batch,
# while the window stays the size it failed at (``_failed_lately``).
_last_failed_fix = {"at": 0.0}
# The same for a window only a pixel or two off (``_square_up``).
_last_failed_square = {"at": 0.0}
# The last resize a run made: what to put back when that run ends.
_to_restore: dict = {}
_restore_ids = itertools.count(1)

# The size the player last set with 首页「游戏窗口大小」「调整」; a PC setting,
# shared by every game account.
SAVED_SIZE_FILE = Path(__file__).resolve().parents[2] / "configs" / "game_window_size.json"


def saved_size() -> tuple[int, int] | None:
    """The size last set with 「调整」, None when none was (or the file is broken)."""
    try:
        saved = json.loads(SAVED_SIZE_FILE.read_text(encoding="utf-8"))
        width, height = (int(value) for value in saved["size"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return (width, height) if supported(width, height) else None


def remember_size(size: tuple[int, int]) -> None:
    """Keep ``size`` for the next game window and the next tool start."""
    width, height = int(size[0]), int(size[1])
    if not supported(width, height) or saved_size() == (width, height):
        return
    try:
        SAVED_SIZE_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SAVED_SIZE_FILE, json.dumps({"size": [width, height]}))
    except OSError:
        pass


class SavedSizeWatch:
    """When to set a game window to the saved size: once per window, after it
    has been open ``SETTLE_SECONDS`` (the game sets its own size while it
    starts) and kept one size ``STEADY_SECONDS``, and only while nothing runs.

    Once a window has had its turn it is left alone, so a size the player
    sets by hand afterwards stays.
    """

    SETTLE_SECONDS = 10.0
    STEADY_SECONDS = 3.0

    def __init__(self):
        self._hwnd = 0
        self._seen_at = 0.0
        self._size: tuple[int, int] | None = None
        self._size_at = 0.0
        self._done_hwnd = 0

    def done(self, hwnd: int) -> None:
        """This window has had its turn (set by hand or by the watch)."""
        self._done_hwnd = int(hwnd or 0)

    def due(
        self,
        hwnd: int,
        size: tuple[int, int] | None,
        saved: tuple[int, int] | None,
        idle: bool,
        now: float,
        fullscreen: bool = False,
    ) -> bool:
        hwnd = int(hwnd or 0)
        if not hwnd or size is None:
            self._hwnd = 0
            return False
        if hwnd != self._hwnd:
            self._hwnd, self._seen_at = hwnd, now
            self._size, self._size_at = size, now
        elif size != self._size:
            self._size, self._size_at = size, now
        if hwnd == self._done_hwnd or saved is None:
            return False
        if now - self._seen_at < self.SETTLE_SECONDS or now - self._size_at < self.STEADY_SECONDS:
            return False
        if (
            abs(size[0] - saved[0]) <= TOLERANCE and abs(size[1] - saved[1]) <= TOLERANCE
        ):
            # Already the saved size: nothing to do for this window.
            self._done_hwnd = hwnd
            return False
        if fullscreen:
            # The game's own 全屏: the player chose it for this window, and
            # resizing it only makes the game jump back (live 4K 2026-12-06).
            self._done_hwnd = hwnd
            return False
        return idle


def supported(width: int, height: int) -> bool:
    return any(
        abs(int(width) - w) <= TOLERANCE and abs(int(height) - h) <= TOLERANCE
        for w, h in SUPPORTED_SIZES
    )


def near_size(size: tuple[int, int] | None) -> tuple[int, int] | None:
    """The supported size ``size`` misses by a pixel or two, else None.

    YES-BD2 #171's player, 2026-12-21: a 1918x1078 window counted as 1080p and
    was left as it was.  Every icon is then drawn a hair smaller and between
    pixels, and the 传送页's own icon was missed 807 times out of 807 (at
    1920x1080 the same day: 76 of 76 found), so 每周跑图 failed in chapters
    1 and 4-10 with 「没确认到传送阵」.
    """
    if size is None or tuple(size) in SUPPORTED_SIZES:
        return None
    return next(
        (
            (w, h) for w, h in SUPPORTED_SIZES
            if abs(size[0] - w) <= TOLERANCE and abs(size[1] - h) <= TOLERANCE
        ),
        None,
    )


def current_size(executor) -> tuple[int, int] | None:
    """The game's client size, None while no game window is known."""
    manager = getattr(executor, "device_manager", None)
    # The captured picture's size first: what every recognition works on
    # (ok's own 16:9 check reads the same).
    method = getattr(manager, "capture_method", None)
    try:
        connected = method is not None and (
            not hasattr(method, "connected") or method.connected()
        )
    except Exception:
        connected = False
    if connected:
        width = int(getattr(method, "width", 0) or 0)
        height = int(getattr(method, "height", 0) or 0)
        if width > 0 and height > 0:
            return width, height
    window = getattr(manager, "hwnd_window", None)
    if window is None or not getattr(window, "exists", False):
        return None
    width = int(getattr(window, "width", 0) or 0)
    height = int(getattr(window, "height", 0) or 0)
    if width <= 0 or height <= 0:
        return None
    return width, height


def window_size(executor) -> tuple[int, int] | None:
    """The game window's own size: ``current_size`` plus the black bars that
    are cut off every picture (src/compat/letterbox_capture.py)."""
    size = current_size(executor)
    if size is None:
        return None
    from src.compat import letterbox_capture

    method = getattr(getattr(executor, "device_manager", None), "capture_method", None)
    whole = letterbox_capture.window_size(method)
    # Bars only ever add to the picture; anything else is an old frame's.
    if whole is None or whole[0] < size[0] or whole[1] < size[1]:
        return size
    return whole


def fills_screen(executor) -> bool:
    """The game covers its whole monitor (its own 全屏)."""
    try:
        from src.ui.manual_resolution import fills_monitor
    except Exception:  # pragma: no cover - Windows-only imports
        return False
    window = getattr(getattr(executor, "device_manager", None), "hwnd_window", None)
    return fills_monitor(int(getattr(window, "hwnd", 0) or 0))


def unsupported_size(executor) -> tuple[int, int] | None:
    """The game's size when it is one the tool does not support, else None."""
    size = current_size(executor)
    if size is None or supported(*size):
        return None
    return size


def stream_hint(size: tuple[int, int]) -> str:
    """For a game that is not 16:9: a stream to a tablet or phone turns the
    PC screen into that device's shape, and the game with it (player v0.4.26
    2026-12-02: Sunshine 基地版 to an iPad, game 1296×972 = 4:3, then 跑商's
    shop back did nothing).  "" for a 16:9 size."""
    width, height = size
    if not width or not height or abs(width / height - 16 / 9) <= 0.02:
        return ""
    return (
        "画面不是 16:9：如果正在用 Sunshine、Moonlight 之类串流到 iPad 或手机，"
        "串流会把电脑屏幕改成那台设备的比例，请在串流软件里把分辨率设成 16:9"
        "（例如 1920×1080），或结束串流后再跑。"
    )


def screen_message(size: tuple[int, int], jumped_back: bool = False) -> str:
    """The game covers a screen of a size the tool cannot use, and stays that
    way: what is wrong and which Windows setting to change.

    Players 2026-12-24 (16:10 screens) only saw the game shrink and the tool
    press back on 主页; Leo: 「工具不會提示嗎」「好幾個跟我反映了」.
    """
    width, height = size
    wide = abs(width / height - 16 / 9) <= 0.02 if height else True
    what = f"电脑屏幕是 {width}×{height}，"
    if not wide:
        what += "不是 16:9，游戏四周会有黑边，"
    what += "工具只支持 1920×1080、2560×1440、3840×2160，很容易认不准、一直点错"
    if jumped_back:
        what += "。已试过把游戏改成 1920×1080，游戏又自己变回全屏"
    fits = [f"{w}×{h}" for w, h in SUPPORTED_SIZES if w <= width and h <= height]
    if fits:
        todo = (
            "请在桌面空白处按右键，打开「显示设置」，把分辨率改成 "
            + " 或 ".join(reversed(fits))
            + "；或在游戏的 设置 → 图像 → 画面模式 改成「窗口模式」，再重新开始"
        )
    else:
        todo = "这个屏幕放不下 1920×1080，请换到 1920×1080 以上的屏幕再跑"
    # 16:10 and 3:2 are PC screens; only squarer ones are a tablet's stream.
    stream = stream_hint(size) if width < 1.45 * height else ""
    return player_fix.text(what, todo) + stream + "这次照常执行。"


def message(size: tuple[int, int], reason: str = "") -> str:
    head = (
        f"游戏画面是 {size[0]}×{size[1]}，不是 1920×1080、2560×1440、3840×2160，"
        "很容易认不准、卡住，任务很可能失败。"
    )
    if "16 : 9" in reason:  # in every language of the tool
        # The game's own 4 : 3 option: 「调整」 fails the same way, and it is
        # no stream's doing.  The reason says what to choose.
        return f"{head}没能自动调成 1920×1080：{reason}这次照常执行。"
    head += stream_hint(size)
    if "窗口模式" in reason:
        # The game's own 全屏 keeps it at the screen's size (a 16:10 screen,
        # 2026-10-12): the reason already says what to change in the game,
        # and 「改成全屏」 would be the wrong advice.
        return f"{head}没能自动调成 1920×1080：{reason}这次照常执行。"
    why = f"没能自动调成 1920×1080（{reason}）。" if reason else ""
    return (
        f"{head}{why}建议把游戏改成全屏，或在「设置」的「游戏窗口大小」"
        "按「调整」。这次照常执行。"
    )


def fixed_message(size: tuple[int, int], covers_screen: bool = False) -> str:
    text = (
        f"游戏画面原本是 {size[0]}×{size[1]}，这个大小容易认不准，"
        "已自动调成 1920×1080"
    )
    if covers_screen:
        text += "（屏幕放不下带标题栏的 1920×1080 窗口，跑的时候会铺满屏幕）"
    return text + "，跑完会改回原来的窗口。"


def restored_message() -> str:
    return "跑完了，游戏窗口已改回原来的大小。"


def set_again(executor) -> str:
    """The window taken out of 「maximised」 and given its size and frame once
    more, for a picture that is off (picture_check.py); "" when done."""
    size = window_size(executor)
    target = next((s for s in SUPPORTED_SIZES if s == size), None) or near_size(size) or FIX_SIZE
    before_run = dict(_to_restore)
    why = resize_to_fix(executor, target, again=True)
    if _in_run["depth"] > 0 and before_run:
        # What the run's end gives back stays the window from before the run.
        _to_restore.clear()
        _to_restore.update(before_run)
    return why


def resize_to_fix(
    executor,
    target: tuple[int, int] = FIX_SIZE,
    fit_screen: bool = False,
    again: bool = False,
) -> str:
    """Set the game window to ``target``; "" when done, else why not."""
    try:
        from src.ui.manual_resolution import resize_game_window
    except Exception as exc:  # pragma: no cover - Windows-only imports
        return str(exc) or type(exc).__name__
    manager = getattr(executor, "device_manager", None)
    if manager is None:
        return "没有连接游戏"
    try:
        # executor=None: this runs at the start of the run itself, before it
        # clicks anything, so the 「任务正在运行」 check does not apply.
        extra = {"fit_screen": True} if fit_screen else {}
        if again:
            extra["again"] = True
        result = resize_game_window(manager, target, executor=None, **extra)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    if getattr(result, "changed", False):
        _to_restore.clear()
        _to_restore.update(
            id=next(_restore_ids),
            manager=manager,
            result=result,
            borderless=bool(getattr(result, "borderless", False)),
        )
    return ""


def clone_window_off_screen(executor) -> bool:
    """In 桌面分身: the game is a framed window that does not fit the clone's
    screen (title bar off the top, the clone's taskbar over the bottom)."""
    try:
        from src.utils.clone_desktop import in_clone

        if not in_clone():
            return False
        from src.ui.manual_resolution import window_off_screen
    except Exception:  # pragma: no cover - Windows-only imports
        return False
    manager = getattr(executor, "device_manager", None)
    if manager is None:
        return False
    try:
        return bool(window_off_screen(manager))
    except Exception:
        return False


def half_maximised(executor) -> bool:
    """Windows still calls the game window maximised though it is smaller than
    that: every frame is shifted some pixels (YES-BD2 #227)."""
    manager = getattr(executor, "device_manager", None)
    if manager is None:
        return False
    try:
        from src.ui.manual_resolution import window_half_maximised

        return bool(window_half_maximised(manager))
    except Exception:
        return False


def cover_clone_screen(executor) -> str:
    """Lay the game window over the clone's screen for the run; "" when done.

    Never Alt+Enter: that changes the game's own 画面模式, which stays after
    the run (player 2026-12-05)."""
    size = current_size(executor)
    if size is None or not supported(*size):
        return "读不到游戏画面大小"
    return resize_to_fix(executor, near_size(size) or size, fit_screen=True)


def clone_cover_message() -> str:
    return (
        "桌面分身的画面放不下带标题栏的游戏窗口，跑的时候先让游戏铺满分身画面，"
        "跑完会改回原来的窗口（不会改游戏的画面模式）。"
    )


def put_back(entry: dict) -> str:
    """Give the window back the size and frame it had before ``entry``'s resize."""
    try:
        from src.ui.manual_resolution import restore_game_window
    except Exception as exc:  # pragma: no cover - Windows-only imports
        return str(exc) or type(exc).__name__
    try:
        return restore_game_window(entry["manager"], entry["result"])
    except Exception as exc:
        return str(exc) or type(exc).__name__


def _refresh_capture(executor) -> None:
    """The capture's size only follows the window on a new frame; nothing
    else captures before the run starts (audit #65: a resize that took was
    reported as failed and not tried again for ten minutes)."""
    method = getattr(getattr(executor, "device_manager", None), "capture_method", None)
    get_frame = getattr(method, "get_frame", None)
    if callable(get_frame):
        try:
            get_frame()
        except Exception:
            pass


def _wait_for_supported(executor, sleep, monotonic, exact=None) -> bool:
    """The picture is at a supported size (``exact``: at just this one)."""
    deadline = monotonic() + FIX_SETTLE_SECONDS
    while True:
        _refresh_capture(executor)
        size = current_size(executor)
        if size is not None and (supported(*size) if exact is None else tuple(size) == exact):
            return True
        if monotonic() >= deadline:
            return False
        sleep(0.2)


def should_notify(now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    if _last_notified["at"] and now - _last_notified["at"] < NOTIFY_GAP_SECONDS:
        return False
    _last_notified["at"] = now
    return True


def _failed_lately(failed: dict, size, now: float) -> bool:
    """This very window size could not be changed a moment ago.

    Another size is another try: a player who did what the notice says (16 : 9
    chosen in the game, 1445x885 -> 1550x871) and started again was told the
    old failure for ten minutes (2K live 2026-12-31)."""
    return bool(
        failed["at"] and now - failed["at"] < NOTIFY_GAP_SECONDS and failed.get("size") in (None, size)
    )


NOTICE_KEY = "画面大小提醒"


def fix_or_warn(
    task,
    *,
    resize=None,
    off_screen=None,
    cover=None,
    half=None,
    sleep=time.sleep,
    monotonic=time.monotonic,
) -> bool:
    """Before a run: set an untested game size to 1920x1080, else tell the user.

    True when the game is still at an untested size; the run goes on either way.
    """
    executor = getattr(task, "executor", None)
    size = unsupported_size(executor)
    if size is None:
        _size_is_fine()
        if (off_screen or clone_window_off_screen)(executor):
            why = (cover or cover_clone_screen)(executor)
            if not why:
                task.info_set(NOTICE_KEY, clone_cover_message())
                task.log_info(clone_cover_message())
            else:
                task.log_info(f"桌面分身里的游戏窗口没能铺满分身画面：{why}")
        elif (half or half_maximised)(executor):
            _leave_half_maximised(task, resize or resize_to_fix, sleep)
        else:
            _square_up(task, resize or resize_to_fix, sleep, monotonic)
        return False
    size = window_size(executor) or size
    if _jumps_back(executor):
        _tell(task, screen_message(size, jumped_back=True))
        return True
    full = fills_screen(executor)
    now = monotonic()
    failed_lately = _failed_lately(_last_failed_fix, size, now)
    if failed_lately:
        reason = _last_failed_fix.get("reason", "")
    else:
        reason = (resize or resize_to_fix)(executor)
    if not reason:
        if _wait_for_supported(executor, sleep, monotonic):
            _full_screen["tried"] = size if full else None
            _size_is_fine()
            text = fixed_message(size, bool(_to_restore.get("borderless")))
            task.info_set(NOTICE_KEY, text)
            task.log_info(text, notify=True)
            return False
        after = current_size(executor)
        reason = f"调整后画面是 {after[0]}×{after[1]}" if after else "调整后读不到画面大小"
    if not failed_lately:
        _last_failed_fix.update(at=now, reason=reason, size=size)
    _tell(task, screen_message(size) if full else player_fix.mark(message(size, reason)))
    return True


def squared_up_message(size: tuple[int, int], target: tuple[int, int]) -> str:
    return (
        f"游戏画面是 {size[0]}×{size[1]}，差一两个像素，有些小图标会认不出来，"
        f"已调成 {target[0]}×{target[1]}，跑完会改回原来的窗口。"
    )


def _square_up(task, resize, sleep, monotonic) -> None:
    """A window a pixel or two off a supported size → exactly that size.

    Nothing the player has to do: when it cannot be done the run goes on at
    the size it has, as it always did.
    """
    executor = getattr(task, "executor", None)
    size = window_size(executor)
    target = near_size(size)
    if target is None or fills_screen(executor):
        return
    now = monotonic()
    if _failed_lately(_last_failed_square, size, now):
        return
    why = resize(executor, target)
    if not why and not _wait_for_supported(executor, sleep, monotonic, exact=target):
        after = current_size(executor)
        why = f"调整后画面是 {after[0]}×{after[1]}" if after else "调整后读不到画面大小"
    if why:
        _last_failed_square.update(at=now, size=size)
        task.log_info(
            f"游戏画面是 {size[0]}×{size[1]}，没能调成 {target[0]}×{target[1]}：{why}。照常执行。"
        )
        return
    text = squared_up_message(size, target)
    task.info_set(NOTICE_KEY, text)
    task.log_info(text)


def _leave_half_maximised(task, resize, sleep) -> bool:
    """The half-maximised window → a normal one of the same size.

    Nothing the player has to do; when it cannot be done the run goes on.
    The size stays the same, so the capture gets a moment of new frames to
    follow the window's new edges."""
    executor = getattr(task, "executor", None)
    size = window_size(executor)
    if size is None:
        return False
    target = near_size(size) or size
    why = resize(executor, target)
    if why:
        task.log_info(f"游戏窗口没能退出最大化，截图可能会偏：{why}。照常执行。")
        return False
    for _ in range(HALF_MAXIMISED_LOOKS):
        sleep(0.2)
        _refresh_capture(executor)
    task.log_info(
        f"游戏窗口是最大化状态又被缩小，截图会偏，已改成 {target[0]}×{target[1]} 的普通窗口。"
    )
    return True


# Runs going on inside ``fixed_for_run``: while one does, a size the window
# drifts to is set back (``keep_fixed``).
# ``told``: the window size the player was last told to change.
_in_run: dict = {"depth": 0, "told": None}
# A drift is set back at most this often: a game that keeps jumping back is
# not resized on every frame.
REFIX_GAP_SECONDS = 20.0
_last_refix = {"at": float("-inf")}
# The game's own 全屏 puts itself back over the screen some seconds after a
# resize.  ``tried``: the full-screen size a run changed; ``back``: that size
# seen again, so it is not shrunk over and over (players 2026-12-24: 「画面会
# 缩小，然后点半天」), only said what to change.
_full_screen: dict = {"tried": None, "back": None}


def _jumps_back(executor) -> bool:
    """The game is over the whole screen again after a run resized it."""
    size = window_size(executor)
    tried = size is not None and size in (_full_screen["tried"], _full_screen["back"])
    undone = tried and fills_screen(executor)
    if undone:
        _full_screen["back"] = size
    return undone


def _tell(task, text: str) -> None:
    """The player's part: a pop-up (once in a while), the run's info and the
    first line of any 问题摘要 of this run."""
    from src.tasks import problem_report

    _in_run["told"] = window_size(getattr(task, "executor", None))
    task.info_set(NOTICE_KEY, player_fix.strip(text))
    task.log_warning(text, notify=should_notify())
    problem_report.keep_fix(text)


def _size_is_fine() -> None:
    from src.tasks import problem_report

    _in_run["told"] = None
    problem_report.keep_fix("")


def drifted_message(size: tuple[int, int]) -> str:
    return (
        f"跑到一半游戏窗口变成了 {size[0]}×{size[1]}（游戏会自己套回它设置里的分辨率），"
        "已重新调成 1920×1080，跑完照样改回原来的窗口。"
    )


def keep_fixed(
    task, *, resize=None, half=None, sleep=time.sleep, monotonic=time.monotonic
) -> bool:
    """During a run: the game window is at an untested size again → 1920x1080 again.

    A player on 2026-12-07 (v0.5.20, 塔洛斯战术教材, 150%): every capture of
    the run was 1980x1113 though the run starts by setting 1920x1080, and
    「读不到回合数」 followed.  On Leo's 4K PC the same start resize took and
    held; there the game itself was seen setting its window back to the
    resolution in its own settings (a maximised or 16:10 window jumped back
    to it within seconds).  So the size is not trusted to stay: each frame
    of a run is checked, and a drift is set back (Leo 「用戶沒有1920 1080就
    把它調好」).  True when it was set back (take a new frame).
    """
    if _in_run["depth"] <= 0:
        return False
    executor = getattr(task, "executor", None)
    size = unsupported_size(executor)
    if size is None:
        if _in_run["told"] and current_size(executor) is not None:
            _size_is_fine()
        now = monotonic()
        if now - _last_refix["at"] < REFIX_GAP_SECONDS or not (half or half_maximised)(executor):
            return False
        _last_refix["at"] = now
        before_run = dict(_to_restore)
        done = _leave_half_maximised(task, resize or resize_to_fix, sleep)
        _to_restore.clear()
        _to_restore.update(before_run)
        return done
    now = monotonic()
    if now - _last_refix["at"] < REFIX_GAP_SECONDS:
        return False
    size = window_size(executor) or size
    if _jumps_back(executor):
        _last_refix["at"] = now
        if _in_run.get("told") != size:
            _tell(task, screen_message(size, jumped_back=True))
        return False
    full = fills_screen(executor)
    if _failed_lately(_last_failed_fix, size, now):
        return False
    _last_refix["at"] = now
    before_run = dict(_to_restore)
    reason = (resize or resize_to_fix)(executor)
    # What the run's end gives back stays the window from before the run, not
    # the size the game jumped to; a run that started at a good size keeps it.
    _to_restore.clear()
    _to_restore.update(before_run)
    if not reason and _wait_for_supported(executor, sleep, monotonic):
        _full_screen["tried"] = size if full else None
        text = drifted_message(size)
        task.info_set(NOTICE_KEY, text)
        task.log_info(text)
        return True
    if not reason:
        after = current_size(executor)
        reason = f"调整后画面是 {after[0]}×{after[1]}" if after else "调整后读不到画面大小"
    _last_failed_fix.update(at=now, reason=reason, size=size)
    if full:
        _tell(task, screen_message(size))
        return False
    _tell(task, player_fix.mark(
        f"跑到一半游戏窗口变成了 {size[0]}×{size[1]}，没能调回 1920×1080（{reason}），"
        "很容易认不准、卡住。这次照常执行。"
    ))
    return False


@contextlib.contextmanager
def fixed_for_run(task, *, restore=None, **fix_kwargs):
    """``fix_or_warn`` before the run; the window put back when the run ends.

    Only the run that resized puts it back: 一键日常's children find the
    size already fixed and leave it to the batch.  The run's end includes a
    Stop and an error.
    """
    before = _to_restore.get("id")
    fix_or_warn(task, **fix_kwargs)
    mine = _to_restore.get("id")
    owner = mine is not None and mine != before
    _in_run["depth"] += 1
    try:
        yield
    finally:
        _in_run["depth"] -= 1
        if owner and _to_restore.get("id") == mine:
            give_back_now(task, restore=restore)


def give_back_now(task, *, restore=None) -> None:
    """Put a run's resized window back now, e.g. before 做完关闭游戏 closes
    the game, so the game keeps the player's own size for its next start."""
    if not _to_restore:
        return
    entry = dict(_to_restore)
    _to_restore.clear()
    why = (restore or put_back)(entry)
    if not why:
        _full_screen["tried"] = None  # full screen again because we put it back
    try:
        if not why:
            task.info_set(NOTICE_KEY, restored_message())
            task.log_info(restored_message())
        else:
            task.log_info(f"游戏窗口没有改回原来的大小：{why}")
    except Exception:
        pass
